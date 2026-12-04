"""Scan, detect, propose, govern. Pure functions over a Snapshot (read from both systems)."""
import datetime as dt
import math
import re
from collections import defaultdict

from . import clock, harmonize
from .store import idem_key

ITEM_SELECT = "itemnum,description,status,commodity,itemmfr{manufacturer,modelnum}"
STOCK_SELECT = ("itemnum,siteid,location,status,minlevel,maxlevel,sstock,orderqty,deliverytime,abctype,avgcost,vendor,lastissuedate,"
                "curbaltotal,reservedqty,avblbalance,invbalances{binnum,curbal}")
WO_SELECT = "wonum,siteid,description,status,wopriority,targcompdate,schedstart,wpmaterial{itemnum,location,itemqty,requiredate,directreq}"


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _lst(vals):
    return "[" + ",".join(f'"{v}"' for v in vals) + "]"


def _date(s):
    return dt.date.fromisoformat(str(s)[:10]) if s else None


class Snapshot:
    """Everything the agent knows at one instant: Maximo inventory/reservations/work orders/shipments and SAP stock."""

    def __init__(self, cfg, maximo, sap):
        self.cfg, today = cfg, cfg.today
        self.today = today
        sites, pol = cfg.sites, cfg.policy
        self.items = {}
        scope = cfg.material_map if cfg.scope_to_map and cfg.material_map else None  # real SAP only knows the mapped materials
        for i in maximo.query("mxapiitem", select=ITEM_SELECT):
            if scope is not None and i["itemnum"] not in scope:
                continue
            m = (i.get("itemmfr") or [{}])[0]
            self.items[i["itemnum"]] = {"itemnum": i["itemnum"], "description": i.get("description", ""), "status": i.get("status", ""),
                                        "manufacturer": m.get("manufacturer", ""), "mpn": m.get("modelnum", ""), "commodity": i.get("commodity", "") or ""}
        wos = maximo.query("mxapiwodetail", where=f'siteid in {_lst(sites)} and status in {_lst(pol["active_wo_statuses"])}', select=WO_SELECT)
        shipped = maximo.query("mxapiinvuse", where='status="SHIPPED"')
        self.inbound = defaultdict(float)
        for u in shipped:
            for l in u.get("invuseline", []):
                self.inbound[(l["itemnum"], l["tostoreloc"])] += float(l["quantity"])
        self.demand = defaultdict(list)
        self.workorders = wos
        for w in wos:
            for m in w.get("wpmaterial", []):
                if m.get("directreq"):
                    continue
                due = _date(w.get("targcompdate") or m.get("requiredate") or w.get("schedstart"))
                self.demand[(m["itemnum"], m["location"])].append(
                    {"wonum": w["wonum"], "site": w["siteid"], "status": w["status"], "due_date": str(due), "days_to_due": (due - today).days if due else None,
                     "qty": m["itemqty"], "storeroom": m["location"], "description": w.get("description", "")})
        mat_to_item = {cfg.material(i): i for i in self.items}
        self.sap = {}
        for s in cfg.storerooms:
            for r in sap.stock(plant=s["plant"], sloc=s["sloc"]):
                item = mat_to_item.get(r["Material"])
                if item:
                    self.sap[(item, s["storeroom"])] = self.sap.get((item, s["storeroom"]), 0.0) + float(r["MatlWrhsStkQtyInMatBaseUnit"])
        self.inv = {}
        for r in maximo.query("mxapiinventory", where=f"siteid in {_lst(sites)}", select=STOCK_SELECT):
            item, sr = r["itemnum"], r["location"]
            if sr not in cfg.by_sr or item not in self.items:
                continue
            last = _date(r.get("lastissuedate"))
            cur = float(r.get("curbaltotal", 0))
            res = float(r.get("reservedqty", 0))
            self.inv[(item, sr)] = {
                "itemnum": item, "site": r["siteid"], "storeroom": sr, "curbal": cur, "reserved": res, "available": cur - res,
                "in_transit": self.inbound.get((item, sr), 0.0), "sstock": float(r.get("sstock", 0)), "minlevel": float(r.get("minlevel", 0)),
                "maxlevel": float(r.get("maxlevel", 0)), "orderqty": float(r.get("orderqty", 0)), "lead_time": int(r.get("deliverytime", 0) or 0),
                "criticality": r.get("abctype") or "C", "unit_cost": float(r.get("avgcost", 0)), "vendor": r.get("vendor", ""),
                "last_issue": str(last) if last else None, "idle_months": round((today - last).days / 30.4, 1) if last else None,
                "sap_qty": self.sap.get((item, sr))}

    def view(self, item, sr):
        return self.inv.get((item, sr))


def cluster_inputs(snap):
    """Items and per-storeroom stock positions in the shape harmonize.build_clusters expects."""
    stock = defaultdict(list)
    for (item, sr), v in sorted(snap.inv.items()):
        loc = snap.cfg.by_sr[sr]
        stock[item].append({"itemnum": item, "storeroom": sr, "site": v["site"], "plant": loc["plant"], "sloc": loc["sloc"], "qty": v["curbal"], "unit_cost": v["unit_cost"],
                            "sap_qty": v["sap_qty"], "in_transit": v["in_transit"], "reserved": v["reserved"]})
    return list(snap.items.values()), dict(stock)


def find_clusters(snap):
    """R1: harmonization clusters from the live snapshot (replaces the old exact-match duplicate groups)."""
    items, stock = cluster_inputs(snap)
    return harmonize.build_clusters(items, stock, policy=snap.cfg.policy.get("harmonize"))


def is_eo(v, pol):
    return bool(v["curbal"] > 0 and v["idle_months"] is not None and v["idle_months"] >= pol["eo_idle_months"])


def _num(x):
    return int(x) if float(x) == int(float(x)) else round(float(x), 2)


def _ev(v):
    return {k: (_num(v[k]) if isinstance(v.get(k), (int, float)) else v.get(k))
            for k in ("curbal", "reserved", "available", "in_transit", "sstock", "minlevel", "maxlevel", "sap_qty")} | {"storeroom": v["storeroom"], "site": v["site"]}


def risk(crit, days, pol, lead=None):
    w = pol["risk_weights"].get(crit, 1)
    score = w * (10.0 / max(days, 1)) if days is not None else float(w)
    if days is not None and lead is not None and lead > days:
        score *= 1.5
    lv = pol["risk_levels"]
    return round(score, 1), ("high" if score >= lv["high"] else "medium" if score >= lv["medium"] else "low")


def govern(p, pol):
    a = {"required": True, "auto_approvable": False, "reasons": []}
    if p["type"] not in ("transfer", "requisition", "duplicate_item", "reconciliation_drift") or not p.get("actionable", True):
        return {"required": False, "auto_approvable": False, "reasons": ["Informational: no write is proposed."]}
    mandatory = []
    if p["type"] == "reconciliation_drift":
        mandatory.append("An inventory adjustment (561/562) changes SAP stock and its value: the plant controller must approve it.")
    if p["type"] == "duplicate_item":
        mandatory.append("Merging item masters moves stock between material numbers in SAP and Maximo and retires items: human approval is always required.")
    if p["value"] > pol["approval_value_threshold"]:
        mandatory.append(f"Value ${p['value']:,.2f} is above the ${pol['approval_value_threshold']:,.0f} approval threshold.")
    if p["criticality"] in pol["always_approve_criticality"]:
        mandatory.append(f"Criticality {p['criticality']} item: human approval is always required.")
    if p["type"] == "requisition" and pol.get("requisition_requires_approval", True):
        mandatory.append("A purchase commits money: human approval is required.")
    ap = pol["auto_approve"]
    eligible = (ap["enabled"] and not mandatory and p["type"] in ap["types"] and p.get("scope") in ap["scopes"]
                and p["criticality"] in ap["criticality"] and p["value"] <= ap["max_value"])
    if mandatory:
        a["reasons"] = mandatory
    elif eligible:
        a.update(required=False, auto_approvable=True,
                 reasons=[f"Auto-approvable under policy: criticality {p['criticality']}, ${p['value']:,.2f} <= ${ap['max_value']:,.0f}, {p['scope'].replace('_', '-')}. Stays dry-run unless executed with --execute."])
    else:
        a["reasons"] = ["Default human-in-the-loop: not eligible for auto-approval (only low-value C items inside one plant are)."]
    return a


def _docs(p, cfg):
    pol = cfg.policy
    it, q, uom = p["item"], f"{p['qty']:g}", p["uom"]
    f, t = p.get("from"), p.get("to")
    if p["type"] == "duplicate_item":
        m = p["merge"]
        sap = [f"Material document 309 (material-to-material) {l['qty']:g} {cfg.uom(l['from_item'])} {cfg.material(l['from_item'])} -> {cfg.material(l['to_item'])} in {l['plant']}/{l['sloc']} "
               f"(OData A_MaterialDocumentHeader GoodsMovementCode 04 + IssgOrRcvgMaterial, or BAPI_GOODSMVT_CREATE MOVE_MAT); reversal is 310" for l in m["lines"]] or \
              ["No stock to move: the duplicate items hold none. SAP deletion flag stays a manual master-data step."]
        mx = [f"Adjust current balance in {l['storeroom']}: -{l['qty']:g} {l['from_item']}, +{l['qty']:g} {l['to_item']} (mxapiinventory)" for l in m["lines"]] + \
             [f"Item {d} status ACTIVE -> PENDOBS (mxapiitem), kept for history" for d in m["retire"]]
        return {"sap": sap, "maximo": mx}
    if p["type"] == "reconciliation_drift":
        d = p["evidence"]["drift"]
        mvt = "561" if d["delta"] < 0 else "562"
        return {"sap": [f"Material document {mvt} ({'initial entry' if mvt == '561' else 'initial entry reversal'}) {abs(d['delta']):g} {uom} {cfg.material(it)} in {t['plant']}/{t['sloc']} "
                        f"(BAPI_GOODSMVT_CREATE GM_CODE 05) so SAP unrestricted stock matches the Maximo count ({d['maximo']:g}); reversal is {'562' if mvt == '561' else '561'}"],
                "maximo": ["None: Maximo is the physical count of record; only SAP is adjusted."]}
    if p["type"] == "requisition":
        return {"sap": [f"Purchase requisition via BAPI_REQUISITION_CREATE: {q} {uom} {cfg.material(it)} for plant {t['plant']}/{t['sloc']}"],
                "maximo": ["None: the purchase requisition is raised in the procurement system of record (SAP) per policy; Maximo receives stock on receipt."]}
    if p["scope"] == "intra_plant":
        return {"sap": [f"Material document 311 (storage-location transfer) {q} {uom} {cfg.material(it)}: {f['plant']}/{f['sloc']} -> {t['sloc']} (OData A_MaterialDocumentHeader, GoodsMovementCode 04)"],
                "maximo": [f"INVUSE TRANSFER in {f['site']}: {q} x {it} {f['storeroom']} -> {t['storeroom']} (POST mxapiinvuse, ENTERED, then status COMPLETE)"]}
    sap = [f"Purchase order type UB {f['plant']} -> {t['plant']} for {q} {uom} (BAPI_PO_CREATE1 + commit)"]
    if pol["sto_mode"] == "one_step":
        sap.append("One-step transfer posting 647 against the PO (BAPI_GOODSMVT_CREATE, GM_CODE 04)")
    else:
        sap += ["Outbound delivery from the supplying plant (BAPI_OUTB_DELIVERY_CREATE_STO)", "Goods issue 641 (WS_DELIVERY_UPDATE_2), stock goes in transit",
                f"Goods receipt 101 into {t['plant']}/{t['sloc']} (BAPI_GOODSMVT_CREATE, GM_CODE 01)"]
    return {"sap": sap, "maximo": [f"Cross-site INVUSE TRANSFER {f['site']}/{f['storeroom']} -> {t['site']}/{t['storeroom']}: {q} x {it} (POST mxapiinvuse, then COMPLETE)"]}


def _base(snap, cfg, kind, item, scope=None, frm=None, to=None, qty=0.0, flags=None):
    it = snap.items.get(item, {})
    ref = snap.view(item, (to or frm)["storeroom"]) if (to or frm) else None
    cost = ref["unit_cost"] if ref else 0.0
    key = idem_key(kind, item, (frm or {}).get("storeroom"), (to or {}).get("storeroom"), qty, snap.today)
    return {"id": f"P-{key[:8]}", "key": key, "type": kind, "scope": scope, "actionable": kind in ("transfer", "requisition"), "status": "proposed",
            "created_at": clock.iso(), "as_of": str(snap.today), "item": item,
            "description": it.get("description", ""), "criticality": ref["criticality"] if ref else "C", "uom": cfg.uom(item), "unit_cost": cost,
            "manufacturer": it.get("manufacturer", ""), "mpn": it.get("mpn", ""), "qty": _num(qty), "value": round(qty * cost, 2),
            "from": frm, "to": to, "summary": "", "reasons": [], "flags": list(flags or []), "risk": {"score": 0, "level": "low", "days_to_due": None, "wonum": None, "lead_time_days": ref["lead_time"] if ref else None},
            "evidence": {"to": None, "from": None, "work_orders": [], "network": [], "duplicate": None, "eo": None, "drift": None},
            "cost": {"transfer_cost": 0.0, "value": round(qty * cost, 2), "note": ""}, "planned_documents": {"sap": [], "maximo": []},
            "approval": {"required": False, "auto_approvable": False, "reasons": []}, "decisions": [],
            "execution": {"status": "none", "dry_run": None, "started_at": None, "finished_at": None, "attempt": 0, "steps": [], "reconcile": None}}


def _merge_proposal(snap, cfg, c, withheld, pol):
    surv = c["survivor"]
    lines = c["merge_lines"]
    qty = sum(l["qty"] for l in lines)
    members = {m["itemnum"]: m for m in c["members"]}
    key = idem_key("merge", surv, *c["retire"], *[f"{l['from_item']}@{l['storeroom']}={l['qty']}" for l in lines], snap.today)
    p = _base(snap, cfg, "duplicate_item", surv, qty=qty)
    first = next((v for (i2, _), v in sorted(snap.inv.items()) if i2 == surv), None)
    p.update(id=f"P-{key[:8]}", key=key, scope="item_merge", actionable=bool(c["retire"]), status="proposed" if c["retire"] else "blocked", qty=_num(qty),
             criticality=first["criticality"] if first else "C", unit_cost=first["unit_cost"] if first else 0.0, value=c["duplicate_value"],
             description=members[surv]["description"], manufacturer=members[surv]["manufacturer"], mpn=members[surv]["mpn"], flags=["DUPLICATE_ITEM"])
    p["cost"] = {"transfer_cost": 0.0, "value": c["duplicate_value"], "note": f"{len(lines)} material document(s) 309; no purchase, stock value is consolidated onto {surv}."}
    names = ", ".join(c["retire"]) or "none"
    p["merge"] = {"cluster": c["id"], "survivor": surv, "retire": list(c["retire"]), "lines": lines, "review": list(c["review"]), "confidence": c["confidence"]}
    p["summary"] = (f"Merge {len(c['retire'])} duplicate item(s) into {surv} ({members[surv]['manufacturer']} {members[surv]['mpn']}): move {_num(qty)} on hand, retire {names}"
                    if c["retire"] else f"Cluster around {surv} cannot be merged yet: {'; '.join(c['warnings']) or 'nothing to retire'}")
    why = [f"{len(c['members']) - len(c['review'])} material numbers describe the same part; survivor {surv} holds the most stock ({members[surv]['on_hand']:g}).",
           f"Cluster confidence {c['confidence']:g}: the weakest confirmed link is {'normalized MPN' if c['confidence'] == 0.95 else 'the interchange table' if c['confidence'] == 0.9 else 'an exact MPN match'}.",
           "Transfers and purchases for items that are merged away are withheld so the agent does not split or double-count stock."]
    why += [f"{i}: {m['evidence'][0]['detail']}" for i, m in members.items() if m["role"] == "duplicate" and m["evidence"]]
    why += [f"{i} is a possible duplicate on attributes only ({members[i]['evidence'][0]['detail']}): listed for review, not merged." for i in c["review"]]
    why += c["warnings"] + [f"Withheld: {w['need']:g} needed at {w['storeroom']} for {i}." for i in c["retire"] for w in withheld.get(i, [])]
    p["reasons"] = why
    def _row(i, m):
        return {"itemnum": i, "description": m["description"], "manufacturer": m["manufacturer"], "mpn": m["mpn"], "on_hand": m["on_hand"], "role": m["role"],
                "value": m["value"], "evidence": m["evidence"], "stock": m["stock"]}
    p["evidence"]["duplicate"] = {"cluster": c["id"], "survivor": surv, "confidence": c["confidence"], "review": list(c["review"]), "warnings": c["warnings"],
                                  "items": [_row(i, m) for i, m in members.items() if m["role"] != "review"],
                                  "review_items": [_row(i, m) for i, m in members.items() if m["role"] == "review"],
                                  "withheld": {i: withheld.get(i, []) for i in members}}
    p["planned_documents"] = _docs(p, cfg)
    p["approval"] = govern(p, pol)
    return p


def analyze(snap, cfg):
    """Returns {"proposals": [...], "cells": {(item, sr): status}, "flags": {item: [...]}}."""
    pol, today = cfg.policy, snap.today
    clusters = [c for c in find_clusters(snap)]
    confirmed = [c for c in clusters if c["kind"] == "confirmed"]
    dup_items = {m["itemnum"] for c in confirmed for m in c["members"] if m["role"] == "duplicate"}  # merged away: no new demand on them
    flags = defaultdict(list)
    for c in confirmed:
        for m in c["members"]:
            flags[m["itemnum"]].append("DUPLICATE_ITEM" if m["role"] != "review" else "POSSIBLE_DUPLICATE")
    tol = pol["reconcile_tolerance"]
    drift = {k: v for k, v in snap.inv.items() if v["sap_qty"] is not None and abs(v["sap_qty"] - (v["curbal"] + v["in_transit"])) > tol}
    for (i, _), _v in drift.items():
        flags[i].append("DRIFT")
    eo = {k for k, v in snap.inv.items() if is_eo(v, pol)}
    for (i, _) in eo:
        flags[i].append("EXCESS_OBSOLETE")

    props, alloc, used_eo = [], defaultdict(float), set()
    withheld = defaultdict(list)
    for (item, sr), v in sorted(snap.inv.items()):
        if snap.items.get(item, {}).get("status", "ACTIVE") not in ("ACTIVE", ""):
            continue  # retired (pending obsolete) items are not replenished
        eff = v["available"] + v["in_transit"]
        target = max(v["minlevel"], v["sstock"])
        due = sorted(snap.demand.get((item, sr), []), key=lambda d: d["days_to_due"] if d["days_to_due"] is not None else 9999)
        days = due[0]["days_to_due"] if due else None
        trigger = None
        if v["available"] < v["sstock"]:
            trigger = "below_safety_stock"
        elif v["available"] < v["minlevel"] and days is not None and days < v["lead_time"]:
            trigger = "below_reorder_point_and_work_order_inside_lead_time"
        if not trigger:
            continue
        need = target - eff
        to = cfg.loc(sr)
        if need <= 0:
            p = _base(snap, cfg, "covered_by_in_transit", item, to=to, qty=v["in_transit"])
            p.update(actionable=False, status="info", summary=f"{item} at {sr} is below safety stock but {v['in_transit']:g} are already shipped to it: no new transfer.")
            p["reasons"] = [f"Available {v['available']:g} (current {v['curbal']:g} - reserved {v['reserved']:g}) is below safety stock {v['sstock']:g}.",
                            f"{v['in_transit']:g} units are in an INVUSE with status SHIPPED toward {sr}, which restores the level to {eff:g} (target {target:g})."]
            p["evidence"]["to"] = _ev(v)
            p["evidence"]["work_orders"] = due
            p["approval"] = govern(p, pol)
            props.append(p)
            continue
        if item in dup_items:
            withheld[item].append({"storeroom": sr, "need": _num(need), "available": _num(v["available"])})
            continue
        if (item, sr) in drift:
            continue  # reported once as drift; never move stock a system disagrees about
        # candidate sources
        cands = []
        for (i2, sr2), s in snap.inv.items():
            if i2 != item or sr2 == sr or (item, sr2) in drift:
                continue
            keep = 0.0 if (item, sr2) in eo else max(s["minlevel"], s["sstock"])
            sur = s["available"] - keep - alloc[(item, sr2)]
            if s["sap_qty"] is not None:
                sur = min(sur, s["sap_qty"] - alloc[(item, sr2)] - s["reserved"])
            if sur > 0:
                scope = "intra_plant" if cfg.by_sr[sr2]["plant"] == cfg.by_sr[sr]["plant"] else "cross_plant"
                cands.append({"sr": sr2, "surplus": sur, "scope": scope, "cost": pol["transfer_cost"][scope], "eo": (item, sr2) in eo})
        cands.sort(key=lambda c: (c["scope"] != "intra_plant", not c["eo"], c["cost"], -c["surplus"]))
        network = [{"site": s["site"], "storeroom": s["storeroom"], "curbal": _num(s["curbal"]), "reserved": _num(s["reserved"]),
                    "available": _num(s["available"]), "surplus": _num(max(0, next((c["surplus"] for c in cands if c["sr"] == s["storeroom"]), 0))),
                    "sap_qty": s["sap_qty"]} for (i2, _), s in sorted(snap.inv.items()) if i2 == item]
        remaining = need
        for c in cands:
            if remaining <= 0:
                break
            qty = float(min(remaining, math.floor(c["surplus"])))
            if qty <= 0:
                continue
            fv = snap.inv[(item, c["sr"])]
            frm = cfg.loc(c["sr"])
            p = _base(snap, cfg, "transfer", item, scope=c["scope"], frm=frm, to=to, qty=qty)
            tdays = pol["transfer_days"][c["scope"]]
            p["risk"].update(zip(("score", "level"), risk(v["criticality"], days, pol)))
            p["risk"].update(days_to_due=days, wonum=due[0]["wonum"] if due else None)
            p["flags"] += (["CROSS_PLANT"] if c["scope"] == "cross_plant" else []) + (["EXCESS_OBSOLETE"] if c["eo"] else []) \
                + (["CRITICAL_ITEM"] if v["criticality"] == "A" else []) + (["ARRIVES_AFTER_DUE"] if days is not None and tdays > days else [])
            p["cost"].update(transfer_cost=c["cost"], note=f"Avoids a purchase of ${qty * v['unit_cost']:,.2f}" + (" of stock that has not moved for 18+ months" if c["eo"] else "") + f"; transit {tdays} day(s).")
            p["reasons"] = [f"{sr}: current {v['curbal']:g}, reserved {v['reserved']:g} by active work orders, available {v['available']:g}"
                            f" (safety stock {v['sstock']:g}, reorder point {v['minlevel']:g})."]
            if v["in_transit"]:
                p["reasons"].append(f"{v['in_transit']:g} already shipped toward {sr}; remaining need {need:g}.")
            p["reasons"] += [f"{d['wonum']} ({d['status']}) needs {d['qty']:g} by {d['due_date']}, {d['days_to_due']} day(s) away." for d in due[:3]]
            p["reasons"].append(f"{c['sr']} holds a surplus of {c['surplus']:g} above its own reorder point (available {fv['available']:g}); "
                                + ("same plant, no inter-plant transfer." if c["scope"] == "intra_plant" else "different plant: stock transport order."))
            if c["eo"]:
                p["reasons"].append(f"Source stock has not been issued for {fv['idle_months']:g} months (E&O): redistribute it instead of buying.")
                used_eo.add((item, c["sr"]))
            p["evidence"].update(to=_ev(v), **{"from": _ev(fv)}, work_orders=due, network=network)
            p["evidence"]["trigger"] = trigger
            p["summary"] = (f"Move {_num(qty)} x {item} {c['sr']} -> {sr} ({'same plant' if c['scope'] == 'intra_plant' else 'cross-plant STO'})"
                            + (f", {due[0]['wonum']} due in {days} d" if due else ""))
            p["planned_documents"] = _docs(p, cfg)
            p["approval"] = govern(p, pol)
            if p["approval"]["auto_approvable"]:
                p["status"] = "auto_approvable"
            props.append(p)
            alloc[(item, c["sr"])] += qty
            remaining -= qty
        if remaining > 0:  # network is short: buy
            oq = v["orderqty"] or 1
            qty = math.ceil(remaining / oq) * oq
            p = _base(snap, cfg, "requisition", item, to=to, qty=qty, flags=["NO_SURPLUS_IN_NETWORK"])
            lead = v["lead_time"]
            p["risk"].update(zip(("score", "level"), risk(v["criticality"], days, pol, lead)))
            p["risk"].update(days_to_due=days, wonum=due[0]["wonum"] if due else None, lead_time_days=lead)
            if days is not None and lead > days:
                p["flags"].append("LEAD_TIME_EXCEEDS_DUE")
            if v["criticality"] == "A":
                p["flags"].append("CRITICAL_ITEM")
            p["reasons"] = [f"{sr}: current {v['curbal']:g}, reserved {v['reserved']:g}, available {v['available']:g} (safety stock {v['sstock']:g}, reorder point {v['minlevel']:g}).",
                            f"No other storeroom has stock above its own reorder point: network available {_num(sum(s['available'] for (i2, _), s in snap.inv.items() if i2 == item))} vs demand."]
            p["reasons"] += [f"{d['wonum']} ({d['status']}) needs {d['qty']:g} by {d['due_date']}, {d['days_to_due']} day(s) away." for d in due[:3]]
            if days is not None and lead > days:
                p["reasons"].append(f"Supplier lead time {lead} d exceeds the {days} d to the work order: expedite or reschedule.")
            p["reasons"].append(f"Quantity {_num(qty)} = need {_num(remaining)} rounded up to the order multiple {oq:g}.")
            p["evidence"].update(to=_ev(v), work_orders=due, network=network)
            p["evidence"]["trigger"] = trigger
            p["cost"]["note"] = f"Supplier {v['vendor']}, lead time {lead} d."
            p["summary"] = f"Buy {_num(qty)} x {item} for {sr} (network has no surplus)" + (f", {due[0]['wonum']} due in {days} d" if due else "")
            p["planned_documents"] = _docs(p, cfg)
            p["approval"] = govern(p, pol)
            props.append(p)

    for c in confirmed:  # one governed merge proposal per cluster
        props.append(_merge_proposal(snap, cfg, c, withheld, pol))
    for (item, sr), v in sorted(drift.items()):
        d = v["sap_qty"] - (v["curbal"] + v["in_transit"])
        p = _base(snap, cfg, "reconciliation_drift", item, to=cfg.loc(sr), qty=abs(d))
        p.update(actionable=True, summary=f"{item} at {sr}: Maximo {v['curbal'] + v['in_transit']:g} vs SAP {v['sap_qty']:g}. Reconcile SAP to the Maximo count before any movement.")
        p["flags"] = ["DRIFT"]
        p["reasons"] = [f"Maximo current balance {v['curbal']:g} (+{v['in_transit']:g} shipped) differs from SAP unrestricted stock {v['sap_qty']:g} by {d:+g}.",
                        "The agent will not propose or execute movements for a record whose two systems disagree; approving this posts the single adjustment that closes the gap."]
        p["evidence"]["drift"] = {"maximo": _num(v["curbal"]), "in_transit": _num(v["in_transit"]), "sap": _num(v["sap_qty"]), "delta": _num(d)}
        p["evidence"]["to"] = _ev(v)
        p["planned_documents"] = _docs(p, cfg)
        p["approval"] = govern(p, pol)
        props.append(p)
    for (item, sr) in sorted(eo - used_eo):
        v = snap.inv[(item, sr)]
        p = _base(snap, cfg, "eo_review", item, to=cfg.loc(sr), qty=v["curbal"])
        p.update(actionable=False, status="info", summary=f"{_num(v['curbal'])} x {item} at {sr} idle {v['idle_months']:g} months and no demand: redistribute or dispose, do not rebuy.")
        p["flags"] = ["EXCESS_OBSOLETE"]
        p["reasons"] = [f"No issue for {v['idle_months']:g} months (policy {pol['eo_idle_months']}), value ${p['value']:,.2f} tied up.",
                        "No other storeroom has a need for it today, so nothing is proposed to move. Keep it out of replenishment."]
        p["evidence"]["eo"] = {"last_issue": v["last_issue"], "idle_months": v["idle_months"], "on_hand": _num(v["curbal"]), "value": p["value"]}
        p["evidence"]["to"] = _ev(v)
        props.append(p)
    props.sort(key=lambda p: (-p["risk"]["score"], p["type"], p["item"]))

    cells = {}
    for k, v in snap.inv.items():
        cells[k] = ("short" if v["available"] < v["sstock"] else "low" if v["available"] < v["minlevel"] else "eo" if k in eo
                    else "excess" if v["available"] > v["maxlevel"] else "ok")
    for p in props:
        if p["type"] == "eo_review" or "EXCESS_OBSOLETE" in p["flags"]:
            flags[p["item"]].append("EXCESS_OBSOLETE")
        who = cfg.profile.approver_for(p, pol["approval_value_threshold"])  # who the roles say should decide; policy still decides whether approval is needed
        if who and p.get("approval"):
            p["approval"]["approver"] = {"name": who["name"], "role": who["role"], "title": who["title"], "email": cfg.profile.email(who)}
    return {"proposals": props, "cells": cells, "flags": {k: sorted(set(v)) for k, v in flags.items()}}
