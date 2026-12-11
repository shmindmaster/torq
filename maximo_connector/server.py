#!/usr/bin/env python3
"""Mock IBM Maximo Manage (MAS) REST API, stdlib only. Default port 8701.

Emulates the *shape* of /maximo/api/os/<objectstructure>: apikey header auth, lean=1, oslc.select,
oslc.where (=, !=, >, <, >=, <=, in [..], joined by and), oslc.pageSize/pageno, POST create,
POST + x-method-override: PATCH for status changes, Maximo-style Error JSON.
Object structures: mxapiitem, mxapiinventory (child invbalances), mxapiwodetail (child wpmaterial),
mxapilocations, mxapiinvuse (child invuseline).
Business rules: an INVUSE TRANSFER is created ENTERED; status COMPLETE (or SHIPPED then COMPLETE) moves balances.
Reserved quantity = material lines (not direct requests) of active work orders.
Error codes other than BMXAA7901E/BMXAA2278E/BMXAA4195E are illustrative, not IBM's catalogue.
State persists to state.json; --reset regenerates data from lab/data/generate.py.

Run: python -I server.py [--port 8701] [--reset] [--apikey KEY]   (apikey default: env MAXIMO_APIKEY or 'lab-mock-apikey')
Master-data merge: POST mxapiinventory/<inventoryid>?action=wsmethod:adjustCurrentBalance {"adjustment": n} moves a balance (illustrative action name),
POST + x-method-override: PATCH on mxapiitem/<itemnum> {"status": "PENDOBS"} retires an item.
Admin (mock only, no auth): GET /_admin/health, POST /_admin/reset, POST /_admin/fail_next {"op":"create|complete|adjust|item_status","count":1}.
"""
import argparse
import copy
import datetime as dt
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(LAB, "data"))
import generate  # noqa: E402

ACTIVE_WO = {"APPR", "WMATL", "WSCH", "INPRG"}
COND = re.compile(r'\s*([A-Za-z_][\w.]*)\s*(!=|>=|<=|=|>|<|\bin\b)\s*(\[[^\]]*\]|"[^"]*"|[^\s"]+)\s*(?:\band\b|$)', re.I)


class MxError(Exception):
    def __init__(self, status, code, msg):
        self.status, self.code, self.msg = status, code, msg


def now_iso():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- state
class State:
    def __init__(self, path, data_dir, reset=False, regenerate=True):
        self.path, self.data_dir, self.lock = path, data_dir, threading.RLock()
        self.failures = {}
        if reset or not os.path.exists(path):
            self.reset(regenerate=regenerate)
        else:
            with open(path, encoding="utf-8") as f:
                self.d = json.load(f)

    def reset(self, episode=None, regenerate=True):
        with self.lock:
            if regenerate:
                generate.write(self.data_dir, episode=episode)
            self.failures = {}
            self.d = self.build(self.data_dir)
            self.save()

    @staticmethod
    def build(data_dir):
        def load(n):
            with open(os.path.join(data_dir, n + ".json"), encoding="utf-8") as f:
                return json.load(f)
        items, bal, wos, trans = load("items"), load("balances"), load("workorders"), load("in_transit")
        by_item = {i["itemnum"]: i for i in items}
        d = {"items": [], "inventory": [], "locations": [], "workorders": [], "invuse": [], "counter": 1000}
        for i in items:
            d["items"].append({"itemnum": i["itemnum"], "description": i["description"], "status": "ACTIVE",
                               "issueunit": i["uom"], "orderunit": i["uom"], "itemtype": "ITEM", "rotating": False,
                               "lottype": "NOLOT", "commoditygroup": i["category"].upper(), "commodity": i.get("unspsc", ""),
                               "itemmfr": [{"manufacturer": i["manufacturer"], "modelnum": i["mpn"]}]})
        seen = set()
        for b in bal:
            it = by_item[b["itemnum"]]
            d["counter"] += 1
            d["inventory"].append({
                "inventoryid": d["counter"], "itemnum": b["itemnum"], "siteid": b["site"], "orgid": "EAGLENA", "location": b["storeroom"], "status": "ACTIVE",
                "issueunit": it["uom"], "minlevel": b["minlevel"], "maxlevel": b["maxlevel"], "sstock": b["sstock"],
                "orderqty": b["orderqty"], "deliverytime": it["lead_time_days"], "abctype": it["criticality"],
                "avgcost": it["unit_cost"], "lastcost": it["unit_cost"], "vendor": it["supplier"],
                "lastissuedate": b["last_issue_date"] + "T10:00:00+00:00",
                "invbalances": [{"binnum": b["bin"], "lotnum": "", "conditioncode": "NEW", "curbal": b["curbal"]}]})
            if (b["site"], b["storeroom"]) not in seen:
                seen.add((b["site"], b["storeroom"]))
                d["locations"].append({"location": b["storeroom"], "siteid": b["site"], "orgid": "EAGLENA", "type": "STOREROOM",
                                       "status": "OPERATING", "description": f"{b['storeroom']} storeroom, {b['site']}"})
        for w in wos:
            due = w["due_date"] + "T17:00:00+00:00"
            d["workorders"].append({
                "wonum": w["wonum"], "siteid": w["site"], "orgid": "EAGLENA", "description": w["description"], "status": w["status"],
                "wopriority": w["priority"], "assetnum": w["asset"], "worktype": "CM", "targcompdate": due, "schedstart": due,
                "wpmaterial": [{"itemnum": m["itemnum"], "location": m["storeroom"], "siteid": w["site"], "itemqty": m["qty"],
                                "requiredate": due, "directreq": m["directreq"], "linetype": "ITEM"} for m in w["materials"]]})
        for t in trans:
            d["counter"] += 1
            d["invuse"].append({"invuseid": d["counter"], "invusenum": t["invusenum"], "siteid": t["from_site"], "orgid": "EAGLENA",
                                "usetype": "TRANSFER", "status": t["status"], "description": "Shipped transfer (seed)",
                                "fromstoreloc": t["from_storeroom"], "statusdate": now_iso(), "changeby": "SEED",
                                "invuseline": [{"invuselinenum": 1, "itemnum": t["itemnum"], "quantity": t["qty"], "fromstoreloc": t["from_storeroom"],
                                                "tostoreloc": t["to_storeroom"], "tositeid": t["to_site"], "linetype": "ITEM"}]})
        return d

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f, indent=1)
        os.replace(tmp, self.path)

    # ---- computed fields
    def reserved(self, site, loc, item):
        q = 0
        for w in self.d["workorders"]:
            if w["siteid"] == site and w["status"] in ACTIVE_WO:
                q += sum(m["itemqty"] for m in w["wpmaterial"]
                         if m["itemnum"] == item and m["location"] == loc and not m["directreq"])
        return q

    def inbound(self, site, loc, item):
        q = 0
        for u in self.d["invuse"]:
            if u["status"] == "SHIPPED":
                q += sum(l["quantity"] for l in u["invuseline"]
                         if l["itemnum"] == item and l["tostoreloc"] == loc and l.get("tositeid", u["siteid"]) == site)
        return q

    def inv_view(self, r):
        v = copy.deepcopy(r)
        cur = sum(b["curbal"] for b in r["invbalances"])
        res = self.reserved(r["siteid"], r["location"], r["itemnum"])
        v.update(curbaltotal=cur, reservedqty=res, avblbalance=cur - res,
                 intransitqty=self.inbound(r["siteid"], r["location"], r["itemnum"]))
        return v

    def find_inv(self, site, loc, item):
        return next((r for r in self.d["inventory"] if r["siteid"] == site and r["location"] == loc and r["itemnum"] == item), None)

    # ---- master-data merge support: balance adjustment and item status
    def adjust_balance(self, inv, body):
        if self.failures.get("adjust", 0) > 0:
            self.failures["adjust"] -= 1
            raise MxError(500, "BMXAA0003E", "BMXAA0003E - A system error occurred while adjusting the balance (injected failure).")
        try:
            adj = float(body.get("adjustment"))
        except (TypeError, ValueError):
            raise MxError(400, "BMXAA4214E", "BMXAA4214E - adjustment must be a number.")
        view = self.inv_view(inv)
        new = view["curbaltotal"] + adj
        if new < 0:
            raise MxError(400, "BMXAA2218E", f"BMXAA2218E - The adjustment would make the current balance of item {inv['itemnum']} negative ({new:g}).")
        if adj < 0 and new < view["reservedqty"] and not body.get("reversal"):  # an undo of our own adjustment may restore the earlier (already short) balance
            raise MxError(400, "BMXAA2217E", f"BMXAA2217E - Item {inv['itemnum']} in storeroom {inv['location']}: {view['reservedqty']:g} are reserved by work orders, the balance cannot go below that.")
        if adj < 0:
            self._take(inv, -adj, body.get("binnum"))
        else:
            self._put(inv, adj, body.get("binnum"))
        self.save()
        return self.inv_view(inv)

    def set_item_status(self, item, status):
        status = str(status or "").upper()
        allowed = {"ACTIVE": {"PENDOBS"}, "PENDOBS": {"ACTIVE", "OBSOLETE"}, "OBSOLETE": set()}
        if status == item["status"]:
            return item
        if self.failures.get("item_status", 0) > 0:
            self.failures["item_status"] -= 1
            raise MxError(500, "BMXAA0003E", "BMXAA0003E - A system error occurred while changing the item status (injected failure).")
        if status not in allowed.get(item["status"], set()):
            raise MxError(400, "BMXAA1801E", f"BMXAA1801E - Item status change from {item['status']} to {status or '(empty)'} is not allowed.")
        item["status"] = status
        self.save()
        return item

    # ---- INVUSE business logic
    def create_invuse(self, body):
        if self.failures.get("create", 0) > 0:
            self.failures["create"] -= 1
            raise MxError(500, "BMXAA0003E", "BMXAA0003E - A system error occurred while saving the record (injected failure).")
        if not isinstance(body, dict):
            raise MxError(400, "BMXAA4214E", "BMXAA4214E - The request body must be a JSON object.")
        usetype = str(body.get("usetype", "")).upper()
        if usetype != "TRANSFER":
            raise MxError(400, "BMXAA1785E", f"BMXAA1785E - Use type '{body.get('usetype')}' is not supported by this endpoint; only TRANSFER.")
        site = body.get("siteid")
        frm = body.get("fromstoreloc")
        lines = body.get("invuseline") or []
        if not site or not frm:
            raise MxError(400, "BMXAA4214E", "BMXAA4214E - siteid and fromstoreloc are required on an INVUSE transfer.")
        if not lines:
            raise MxError(400, "BMXAA1786E", "BMXAA1786E - An INVUSE transfer needs at least one invuseline.")
        out_lines = []
        for n, l in enumerate(lines, 1):
            item, qty = l.get("itemnum"), l.get("quantity")
            tosite, to = l.get("tositeid", site), l.get("tostoreloc")
            lfrom = l.get("fromstoreloc", frm)
            try:
                qty = float(qty)
            except (TypeError, ValueError):
                qty = 0
            if qty <= 0:
                raise MxError(400, "BMXAA1787E", f"BMXAA1787E - Line {n}: quantity must be greater than zero.")
            if not self.find_inv(site, lfrom, item):
                raise MxError(400, "BMXAA1789E", f"BMXAA1789E - Item {item} is not an inventory item in storeroom {lfrom}, site {site}.")
            if not self.find_inv(tosite, to, item):
                raise MxError(400, "BMXAA1790E", f"BMXAA1790E - Item {item} is not an inventory item in destination storeroom {to}, site {tosite}.")
            if (tosite, to) == (site, lfrom):
                raise MxError(400, "BMXAA1791E", f"BMXAA1791E - Line {n}: from and to storeroom are the same.")
            out_lines.append({"invuselinenum": n, "itemnum": item, "quantity": qty if qty != int(qty) else int(qty), "fromstoreloc": lfrom,
                              "tostoreloc": to, "tositeid": tosite, "frombin": l.get("frombin"), "tobin": l.get("tobin"), "linetype": "ITEM"})
        self.d["counter"] += 1
        rec = {"invuseid": self.d["counter"], "invusenum": body.get("invusenum") or f"T{self.d['counter']}", "siteid": site, "orgid": "EAGLENA",
               "usetype": "TRANSFER", "status": "ENTERED", "description": body.get("description", ""), "fromstoreloc": frm,
               "statusdate": now_iso(), "changeby": "TORQAGENT", "invuseline": out_lines}
        self.d["invuse"].append(rec)
        self.save()
        return rec

    def _take(self, inv, qty, bin_hint):
        bins = sorted(inv["invbalances"], key=lambda b: (b["binnum"] != bin_hint, -b["curbal"]))
        for b in bins:
            t = min(b["curbal"], qty)
            b["curbal"] -= t
            qty -= t
            if qty <= 0:
                break
        inv["invbalances"] = [b for b in inv["invbalances"] if b["curbal"] > 0] or inv["invbalances"][:1]

    def _put(self, inv, qty, bin_hint):
        binn = bin_hint or (inv["invbalances"][0]["binnum"] if inv["invbalances"] else "DEFAULT")
        for b in inv["invbalances"]:
            if b["binnum"] == binn:
                b["curbal"] += qty
                return
        inv["invbalances"].append({"binnum": binn, "lotnum": "", "conditioncode": "NEW", "curbal": qty})

    def change_status(self, rec, status):
        status = str(status or "").upper()
        cur = rec["status"]
        if status == cur:
            return rec
        allowed = {"ENTERED": {"SHIPPED", "COMPLETE", "CANCELLED", "STAGED"}, "STAGED": {"SHIPPED", "COMPLETE", "CANCELLED"},
                   "SHIPPED": {"COMPLETE"}, "COMPLETE": set(), "CANCELLED": set()}
        if status not in allowed.get(cur, set()):
            raise MxError(400, "BMXAA1801E", f"BMXAA1801E - Status change from {cur} to {status or '(empty)'} is not allowed.")
        if status == "COMPLETE" and self.failures.get("complete", 0) > 0:
            self.failures["complete"] -= 1
            raise MxError(500, "BMXAA0003E", "BMXAA0003E - A system error occurred while changing the status (injected failure).")
        site = rec["siteid"]
        if status in ("SHIPPED", "COMPLETE") and cur in ("ENTERED", "STAGED"):
            for l in rec["invuseline"]:  # validate everything before moving anything
                inv = self.find_inv(site, l["fromstoreloc"], l["itemnum"])
                avail = self.inv_view(inv)["avblbalance"]
                if l["quantity"] > avail:
                    raise MxError(400, "BMXAA2217E", f"BMXAA2217E - Line {l['invuselinenum']}: quantity {l['quantity']} exceeds the available balance "
                                  f"{avail} of item {l['itemnum']} in storeroom {l['fromstoreloc']} (current balance minus reservations).")
            for l in rec["invuseline"]:
                self._take(self.find_inv(site, l["fromstoreloc"], l["itemnum"]), l["quantity"], l.get("frombin"))
        if status == "COMPLETE":
            for l in rec["invuseline"]:
                self._put(self.find_inv(l.get("tositeid", site), l["tostoreloc"], l["itemnum"]), l["quantity"], l.get("tobin"))
        rec["status"], rec["statusdate"] = status, now_iso()
        self.save()
        return rec


# ---------------------------------------------------------------- query helpers
def parse_where(s):
    conds, pos = [], 0
    s = s or ""
    while s[pos:].strip():
        m = COND.match(s, pos)
        if not m:
            raise MxError(400, "BMXAA9389E", f"BMXAA9389E - Cannot parse oslc.where near: {s[pos:pos + 30]!r}")
        f, op, v = m.group(1), m.group(2).lower(), m.group(3)
        if v.startswith("["):
            v = [x.strip().strip('"') for x in v[1:-1].split(",") if x.strip()]
        elif v.startswith('"'):
            v = v[1:-1]
        conds.append((f, op, v))
        pos = m.end()
    return conds


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def match(rec, conds):
    for f, op, v in conds:
        val = rec.get(f)
        if op == "in":
            if str(val) not in [str(x) for x in v]:
                return False
            continue
        a, b = _num(val), _num(v)
        if op in ("=", "!=") :
            eq = (a == b) if (a is not None and b is not None) else str(val) == str(v)
            if eq != (op == "="):
                return False
        else:
            if a is None or b is None:
                a, b = str(val), str(v)
            if not {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]:
                return False
    return True


def split_top(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += (ch == "{") - (ch == "}")
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + ([cur] if cur else [])


def apply_select(rec, sel):
    if not sel or sel.strip() == "*":
        return rec
    out = {}
    for tok in split_top(sel):
        tok = tok.strip()
        if tok == "*":
            return rec
        m = re.match(r"(\w+)\{(.*)\}$", tok)
        if m and isinstance(rec.get(m.group(1)), list):
            sub = m.group(2).strip()
            out[m.group(1)] = [r if sub == "*" else {k: r.get(k) for k in [x.strip() for x in sub.split(",")]} for r in rec[m.group(1)]]
        elif tok in rec:
            out[tok] = rec[tok]
    return out


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "MockMaximo/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        if getattr(self.server, "verbose", False):
            sys.stderr.write("[mock-maximo] " + (a[0] % a[1:]) + "\n")

    def send_json(self, status, obj, headers=None):
        raw = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def send_error_json(self, e):
        self.send_json(e.status, {"Error": {"extendedError": {"moreInfo": {"href": f"{self.base()}/maximo/api/error/messages/{e.code}"}},
                                            "reasonCode": e.code, "message": e.msg, "statusCode": str(e.status)}})

    def base(self):
        return f"http://{self.headers.get('Host', 'localhost')}"

    def body(self):
        raw = self._raw
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            raise MxError(400, "BMXAA4214E", "BMXAA4214E - The request body is not valid JSON.")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PATCH(self):
        self.route("PATCH")

    def route(self, method):
        self._raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        st = self.server.state
        try:
            if u.path.startswith("/_admin/"):
                return self.admin(method, u.path)
            if self.headers.get("apikey") != self.server.apikey:
                raise MxError(401, "BMXAA7901E", "BMXAA7901E - You cannot log in at this time. Contact the system administrator.")
            if u.path == "/maximo/oslc/whoami":
                return self.send_json(200, {"userName": "TORQAGENT", "defaultOrg": "EAGLENA", "defaultSite": "BEDFORD"})
            m = re.match(r"^/maximo/(?:api|oslc)/os/(\w+)(?:/([^/]+))?/?$", u.path)
            if not m:
                raise MxError(404, "BMXAA4195E", f"BMXAA4195E - The OSLC resource {u.path} was not found.")
            os_name, rid = m.group(1).lower(), m.group(2)
            with st.lock:
                self.dispatch(method, os_name, rid, q, st)
        except MxError as e:
            self.send_error_json(e)
        except BrokenPipeError:
            pass
        except Exception as e:  # noqa: BLE001
            self.send_error_json(MxError(500, "BMXAA0003E", f"BMXAA0003E - Unexpected server error: {type(e).__name__}: {e}"))

    def collection(self, os_name, st):
        d = st.d
        if os_name == "mxapiitem":
            return d["items"]
        if os_name == "mxapiinventory":
            return [st.inv_view(r) for r in d["inventory"]]
        if os_name == "mxapiwodetail":
            return d["workorders"]
        if os_name == "mxapilocations":
            return d["locations"]
        if os_name == "mxapiinvuse":
            return d["invuse"]
        raise MxError(404, "BMXAA4195E", f"BMXAA4195E - The OSLC resource {os_name} was not found.")

    def fmt(self, rec, lean):
        if lean:
            return rec
        return {**{f"spi:{k}": v for k, v in rec.items()}, "rdf:about": self.base() + "/maximo/api/os/record", "_rowstamp": "1"}

    def dispatch(self, method, os_name, rid, q, st):
        rows = self.collection(os_name, st)
        lean = q.get("lean", "0") in ("1", "true")
        override = (self.headers.get("x-method-override") or "").upper()
        if method == "POST" and not override and rid is not None and os_name == "mxapiinventory" and q.get("action") == "wsmethod:adjustCurrentBalance":
            inv = next((r for r in st.d["inventory"] if str(r.get("inventoryid")) == rid), None)
            if inv is None:
                raise MxError(404, "BMXAA4195E", f"BMXAA4195E - The OSLC resource {os_name}/{rid} was not found.")
            return self.send_json(200, self.fmt(st.adjust_balance(inv, self.body()), lean))
        if method == "POST" and not override:
            if os_name != "mxapiinvuse":
                raise MxError(403, "BMXAA2278E", f"BMXAA2278E - You do not have authorization to create records in {os_name} through this mock.")
            rec = st.create_invuse(self.body())
            return self.send_json(201, self.fmt(rec, lean),
                                  {"Location": f"{self.base()}/maximo/api/os/mxapiinvuse/{rec['invuseid']}"})
        if rid is not None:
            rec = next((r for r in rows if str(r.get("inventoryid", r.get("invuseid", r.get("wonum", r.get("itemnum"))))) == rid or r.get("invusenum") == rid), None)
            if rec is None:
                raise MxError(404, "BMXAA4195E", f"BMXAA4195E - The OSLC resource {os_name}/{rid} was not found.")
            if method == "GET":
                return self.send_json(200, self.fmt(apply_select(rec, q.get("oslc.select")), lean))
            if (method == "PATCH" or override == "PATCH") and os_name == "mxapiitem":
                body = self.body()
                if "status" not in body:
                    raise MxError(400, "BMXAA4214E", "BMXAA4214E - Only the status field can be changed on an item in this mock.")
                target = next(i for i in st.d["items"] if i["itemnum"] == rec["itemnum"])
                return self.send_json(200, self.fmt(st.set_item_status(target, body["status"]), lean))
            if method == "PATCH" or override == "PATCH":
                if os_name != "mxapiinvuse":
                    raise MxError(403, "BMXAA2278E", "BMXAA2278E - You do not have authorization to change this resource through this mock.")
                body = self.body()
                if "status" not in body:
                    raise MxError(400, "BMXAA4214E", "BMXAA4214E - Only the status field can be changed on an INVUSE in this mock.")
                return self.send_json(200, self.fmt(st.change_status(rec, body["status"]), lean))
            raise MxError(405, "BMXAA4214E", f"BMXAA4214E - Method {method} not supported.")
        if method != "GET":
            raise MxError(405, "BMXAA4214E", f"BMXAA4214E - Method {method} not supported on a collection.")
        conds = parse_where(q.get("oslc.where"))
        hits = [r for r in rows if match(r, conds)]
        size = int(q.get("oslc.pageSize", 100))
        page = int(q.get("pageno", 1))
        part = hits[(page - 1) * size: page * size]
        info = {"totalCount": len(hits), "pagenum": page, "href": self.base() + self.path}
        if page * size < len(hits):
            nxt = re.sub(r"[&?]pageno=\d+", "", self.path)
            info["nextPage"] = {"href": self.base() + nxt + ("&" if "?" in nxt else "?") + f"pageno={page + 1}"}
        self.send_json(200, {"member": [self.fmt(apply_select(r, q.get("oslc.select")), lean) for r in part], "responseInfo": info})

    def admin(self, method, path):
        st = self.server.state
        if path == "/_admin/health":
            return self.send_json(200, {"ok": True, "service": "mock-maximo", "invuse": len(st.d["invuse"])})
        if path == "/_admin/reset" and method == "POST":
            st.reset(self.body().get("episode"))
            return self.send_json(200, {"ok": True})
        if path == "/_admin/fail_next" and method == "POST":
            b = self.body()
            st.failures[b.get("op", "complete")] = int(b.get("count", 1))
            return self.send_json(200, {"ok": True, "failures": st.failures})
        raise MxError(404, "BMXAA4195E", "BMXAA4195E - admin resource not found.")


def make_server(port=8701, state_path=None, data_dir=None, apikey=None, host="127.0.0.1", reset=False, verbose=False, regenerate=True):
    state_path = state_path or os.path.join(HERE, "state.json")
    data_dir = data_dir or os.path.join(LAB, "data")
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.state = State(state_path, data_dir, reset=reset, regenerate=regenerate)
    srv.apikey = apikey or os.environ.get("MAXIMO_APIKEY") or "lab-mock-apikey"
    srv.verbose = verbose
    srv.daemon_threads = True
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8701)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--reset", action="store_true", help="regenerate data and discard state.json")
    ap.add_argument("--keep-data", action="store_true", help="with --reset: rebuild state from the current data files without regenerating them (run_lab.py generates once for both servers)")
    ap.add_argument("--apikey")
    ap.add_argument("--state")
    ap.add_argument("--data-dir")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    s = make_server(a.port, a.state, a.data_dir, a.apikey, a.host, a.reset, a.verbose, regenerate=not a.keep_data)
    print(f"mock Maximo on http://{a.host}:{a.port} (apikey header required)", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
