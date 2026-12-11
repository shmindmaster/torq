#!/usr/bin/env python3
"""Mock SAP S/4HANA (stdlib only). Default port 8702. Fallback for when the real appliance is down.

Same URLs, field names and call sequence as the real services, so the agent's code path is identical:
  OData v2   /sap/opu/odata/sap/API_MATERIAL_STOCK_SRV     A_MatlStkInAcctMod (Material, Plant, StorageLocation,
                                                           InventoryStockType, MatlWrhsStkQtyInMatBaseUnit, MaterialBaseUnit)
  OData v2   /sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV  A_MaterialDocumentHeader (POST with CSRF; 301/309/311/561;
                                                           309 = material to material in one plant/sloc, receiving material in IssgOrRcvgMaterial, reversal 310),
                                                           A_MaterialDocumentItem, Cancel
  SOAP RFC   /sap/bc/soap/rfc   BAPI_PO_CREATE1 (UB), BAPI_PO_GETDETAIL, BAPI_PO_CHANGE, BAPI_OUTB_DELIVERY_CREATE_STO,
             WS_DELIVERY_UPDATE_2 (post goods issue 641), WS_REVERSE_GOODS_ISSUE (642), BAPI_GOODSMVT_CREATE
             (04: 301/309/311/647, 01: 101, 05: 561), BAPI_GOODSMVT_CANCEL (102/312/...), BAPI_REQUISITION_CREATE,
             Z_STO_CREATE_COMMIT (local version of the custom create+commit wrapper), BAPI_TRANSACTION_COMMIT/ROLLBACK.
Only the mock was exercised for the delivery/PGI/cancel function modules: confirm their parameters in SE37 on the real system.
Rules mirrored: no negative stock (M7/021), POITEMX "X" flags needed, STO needs a supplying plant, goods receipt must be
reversed before the goods issue, uncommitted documents vanish on rollback (and with --isolated-sessions, when the HTTP request ends).

Run: python -I server.py [--port 8702] [--reset] [--bare] [--isolated-sessions] [--user U --password P]
Admin (mock only): GET /_admin/health, POST /_admin/reset, POST /_admin/fail_next {"op":"pgi|gr|matdoc|po","count":1}.
"""
import argparse
import base64
import copy
import datetime as dt
import json
import os
import re
import secrets
import sys
import threading
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(LAB, "data"))
import generate  # noqa: E402

RFC_NS = "urn:sap-com:document:sap:rfc:functions"
REVERSAL = {"301": "302", "311": "312", "309": "310", "561": "562", "562": "561", "641": "642", "101": "102", "647": "648"}


class SapError(Exception):
    def __init__(self, status, code, msg):
        self.status, self.code, self.msg = status, code, msg


class BapiError(Exception):
    def __init__(self, id_, number, msg):
        self.id, self.number, self.msg = id_, number, msg


def f(x):
    return float(str(x).strip() or 0)


class State:
    def __init__(self, path, data_dir, reset=False, bare=False, regenerate=True):
        self.path, self.data_dir, self.bare = path, data_dir, bare
        self.lock = threading.RLock()
        self.failures, self.tokens, self.pending = {}, {}, []
        if reset or not os.path.exists(path):
            self.reset(regenerate=regenerate)
        else:
            with open(path, encoding="utf-8") as fh:
                self.d = json.load(fh)

    def reset(self, episode=None, regenerate=True):
        with self.lock:
            if regenerate:
                generate.write(self.data_dir, episode=episode)
            self.failures, self.pending = {}, []
            self.d = self.build()
            self.save()

    def build(self):
        def load(n):
            with open(os.path.join(self.data_dir, n + ".json"), encoding="utf-8") as fh:
                return json.load(fh)
        with open(os.path.join(LAB, "config", "mapping.json"), encoding="utf-8") as fh:
            mapping = json.load(fh)
        plants = {}
        for s in mapping["storerooms"]:
            plants.setdefault(s["plant"], [])
            if s["sloc"] not in plants[s["plant"]]:
                plants[s["plant"]].append(s["sloc"])
        d = {"plants": plants, "company_code": mapping["company_code"], "materials": {}, "stock": {}, "transit": {}, "matdocs": [],
             "pos": {}, "deliveries": {}, "prs": {}, "n": {"matdoc": 4900000000, "po": 4500000100, "delivery": 80000000, "pr": 10000000}}
        for it in load("items"):  # every material is extended to every plant (MARC), like the demo trading goods
            d["materials"][it["itemnum"]] = {"uom": it["uom"], "plants": sorted(plants)}
        for r in load("sap_stock"):
            d["stock"][f"{r['material']}|{r['plant']}|{r['sloc']}"] = 0.0 if self.bare else float(r["qty"])
        return d

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.d, fh, indent=1)
        os.replace(tmp, self.path)

    def next(self, kind):
        self.d["n"][kind] += 1
        return str(self.d["n"][kind])

    # ---- stock effects with rollback on negative stock
    def effects(self, mvt, it, sign):
        s, tr = self.d["stock"], self.d["transit"]
        m, q = it["Material"], f(it["Qty"]) * sign
        k = lambda p, l: f"{m}|{p}|{l}"  # noqa: E731
        p, l, ip, il = it["Plant"], it["Sloc"], it.get("IPlant") or it["Plant"], it.get("ISloc") or ""
        if mvt == "301" or mvt == "647":
            s[k(p, l)] = s.get(k(p, l), 0) - q
            s[k(ip, il)] = s.get(k(ip, il), 0) + q
        elif mvt == "311":
            s[k(p, l)] = s.get(k(p, l), 0) - q
            s[k(p, il)] = s.get(k(p, il), 0) + q
        elif mvt == "309":  # material-to-material in one plant and storage location: the issuing material loses, the receiving material gains
            m2 = it["IMaterial"]
            s[k(p, l)] = s.get(k(p, l), 0) - q
            s[f"{m2}|{p}|{l}"] = s.get(f"{m2}|{p}|{l}", 0) + q
        elif mvt == "561":
            s[k(p, l)] = s.get(k(p, l), 0) + q
        elif mvt == "562":  # initial-entry reversal: stock leaves unrestricted use
            s[k(p, l)] = s.get(k(p, l), 0) - q
        elif mvt == "641":
            s[k(p, l)] = s.get(k(p, l), 0) - q
            tr[f"{m}|{ip}"] = tr.get(f"{m}|{ip}", 0) + q
        elif mvt == "101":
            tr[f"{m}|{p}"] = tr.get(f"{m}|{p}", 0) - q
            s[k(p, l)] = s.get(k(p, l), 0) + q
        else:
            raise SapError(400, "M7/001", f"Movement type {mvt} is not supported by the mock.")

    def post_matdoc(self, code, items, ref="", text="", delivery="", reversal_of=None):
        """items: dicts with Material, Plant, Sloc, Qty, Uom, Mvt, IPlant, ISloc, PO, POItem. Atomic."""
        if self.failures.get("matdoc", 0) > 0:
            self.failures["matdoc"] -= 1
            raise SapError(500, "SY/530", "Injected material document posting failure.")
        snap = (copy.deepcopy(self.d["stock"]), copy.deepcopy(self.d["transit"]))
        try:
            for it in items:
                if f(it["Qty"]) <= 0:
                    raise SapError(400, "M7/022", f"Quantity of item {it['Material']} must be greater than zero.")
                self.effects(it["Mvt"] if not reversal_of else reversal_of[it["_i"]], it, 1 if not reversal_of else -1)
            bad = [k for k, v in {**self.d["stock"], **self.d["transit"]}.items() if v < -1e-9]
            if bad:
                m, p = bad[0].split("|")[:2]
                raise SapError(400, "M7/021", f"Insufficient unrestricted stock of material {m} in plant {p} (negative stock not allowed).")
        except SapError:
            self.d["stock"], self.d["transit"] = snap
            raise
        today = dt.date.today()
        num = self.next("matdoc")
        doc = {"MaterialDocument": num, "MaterialDocumentYear": str(today.year), "PostingDate": f"{today}T00:00:00",
               "ReferenceDocument": ref, "MaterialDocumentHeaderText": text, "GoodsMovementCode": code, "reversed_by": None,
               "items": [{"MaterialDocumentItem": f"{i + 1:04d}", "Material": it["Material"], "Plant": it["Plant"], "StorageLocation": it["Sloc"],
                          "GoodsMovementType": it["Mvt"], "QuantityInEntryUnit": f"{f(it['Qty']):g}", "EntryUnit": it.get("Uom", "EA"),
                          "PurchaseOrder": it.get("PO", ""), "PurchaseOrderItem": it.get("POItem", ""), "DeliveryDocument": delivery,
                          "IssuingOrReceivingPlant": it.get("IPlant", ""), "IssuingOrReceivingStorageLoc": it.get("ISloc", ""),
                          "IssgOrRcvgMaterial": it.get("IMaterial", "")}
                         for i, it in enumerate(items)]}
        self.d["matdocs"].append(doc)
        for it in items:  # PO history
            po = self.d["pos"].get(it.get("PO", ""))
            if not po:
                continue
            row = next((r for r in po["items"] if r["PO_ITEM"] == it.get("POItem")), None)
            mvt = (reversal_of[it["_i"]] if reversal_of else it["Mvt"])
            sign = -1 if reversal_of else 1
            if row:
                if mvt in ("641", "647"):
                    row["gi_qty"] += sign * f(it["Qty"])
                if mvt in ("101", "647"):
                    row["gr_qty"] += sign * f(it["Qty"])
        self.save()
        return doc

    def reverse_doc(self, doc, allow_gi=False):
        if doc["reversed_by"]:
            raise SapError(400, "M7/053", f"Material document {doc['MaterialDocument']} is already reversed ({doc['reversed_by']}).")
        orig = [i["GoodsMovementType"] for i in doc["items"]]
        if any(m == "641" for m in orig) and not allow_gi:
            raise SapError(400, "M7/054", "A goods issue for a delivery must be reversed through the delivery (VL09), not as a document cancellation.")
        if any(m == "641" for m in orig):  # ordering rule: receipt first
            for it in doc["items"]:
                po = self.d["pos"].get(it["PurchaseOrder"])
                row = next((r for r in po["items"] if r["PO_ITEM"] == it["PurchaseOrderItem"]), None) if po else None
                if row and row["gr_qty"] > 0:
                    raise SapError(400, "VL/560", "Goods receipt 101 exists for this STO item: reverse the goods receipt (102) before the goods issue.")
        items = [{"Material": i["Material"], "Plant": i["Plant"], "Sloc": i["StorageLocation"], "Qty": i["QuantityInEntryUnit"], "Uom": i["EntryUnit"],
                  "Mvt": REVERSAL[i["GoodsMovementType"]], "IPlant": i["IssuingOrReceivingPlant"], "ISloc": i["IssuingOrReceivingStorageLoc"],
                  "PO": i["PurchaseOrder"], "POItem": i["PurchaseOrderItem"], "IMaterial": i.get("IssgOrRcvgMaterial", ""), "_i": n} for n, i in enumerate(doc["items"])]
        new = self.post_matdoc(doc["GoodsMovementCode"], items, ref=doc["ReferenceDocument"], text=f"REV {doc['MaterialDocument']}",
                               delivery=doc["items"][0]["DeliveryDocument"], reversal_of=orig)
        doc["reversed_by"] = new["MaterialDocument"]
        self.save()
        return new

    # ---- validation helpers
    def check_loc(self, mat, plant, sloc=None):
        if mat not in self.d["materials"] or plant not in self.d["materials"][mat]["plants"]:
            raise BapiError("M3", "305", f"Material {mat} is not maintained in plant {plant}")
        if sloc and sloc not in self.d["plants"].get(plant, []):
            raise BapiError("M3", "013", f"Storage location {sloc} does not exist in plant {plant}")

    def discard_pending(self):
        for kind, key in self.pending:
            if kind == "po":
                self.d["pos"].pop(key, None)
            elif kind == "delivery":
                self.d["deliveries"].pop(key, None)
            elif kind == "pr":
                self.d["prs"].pop(key, None)
        self.pending = []

    def commit(self):
        for kind, key in self.pending:
            if kind == "po":
                self.d["pos"][key]["committed"] = True
            elif kind == "delivery":
                self.d["deliveries"][key]["committed"] = True
            elif kind == "pr":
                self.d["prs"][key]["committed"] = True
            elif kind == "po_delete":
                po, item = key
                for r in self.d["pos"][po]["items"]:
                    if r["PO_ITEM"] == item:
                        r["deleted"] = True
        self.pending = []
        self.save()


# ---------------------------------------------------------------- SOAP helpers
def x2d(el):
    kids = list(el)
    if not kids:
        return (el.text or "").strip()
    if all(k.tag == "item" for k in kids):
        return [x2d(k) for k in kids]
    return {k.tag: x2d(k) for k in kids}


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def d2x(v):
    out = []
    for k, val in v.items():
        if isinstance(val, dict):
            out.append(f"<{k}>{d2x(val)}</{k}>")
        elif isinstance(val, list):
            out.append(f"<{k}>" + "".join(f"<item>{d2x(r)}</item>" for r in val) + f"</{k}>")
        else:
            out.append(f"<{k}>{esc(val)}</{k}>")
    return "".join(out)


def ret(type_, id_="", number="", msg="", **kw):
    return {"TYPE": type_, "ID": id_, "NUMBER": number, "MESSAGE": msg, "LOG_NO": "", "LOG_MSG_NO": "000000",
            "MESSAGE_V1": kw.get("v1", ""), "MESSAGE_V2": "", "MESSAGE_V3": "", "MESSAGE_V4": "", "PARAMETER": "", "ROW": "0", "FIELD": "", "SYSTEM": "MOCKS4H"}


def as_list(x):
    return x if isinstance(x, list) else ([x] if x else [])


# ---------------------------------------------------------------- function modules
class Fm:
    def __init__(self, st):
        self.st = st
        self.d = st.d

    def run(self, name, p):
        st = self.st
        fn = getattr(self, name.lower(), None)
        if fn is None:
            raise KeyError(name)
        self.d = st.d
        try:
            return fn(p)
        except BapiError as e:
            return {"RETURN": [ret("E", e.id, e.number, e.msg)]}
        except SapError as e:
            cid, num = (e.code.split("/") + ["000"])[:2]
            return {"RETURN": [ret("E", cid, num, e.msg)]}

    # -- purchase orders
    def _po_create(self, p, commit):
        st = self.st
        h, hx = p.get("POHEADER") or {}, p.get("POHEADERX") or {}
        items, itx = as_list(p.get("POITEM")), as_list(p.get("POITEMX"))
        sched = as_list(p.get("POSCHEDULE"))
        if h.get("DOC_TYPE") != "UB":
            raise BapiError("06", "121", f"Document type {h.get('DOC_TYPE')} is not supported by the mock (UB only)")
        for key in ("COMP_CODE", "PURCH_ORG", "PUR_GROUP"):
            if not h.get(key) or hx.get(key) != "X":
                raise BapiError("06", "092", f"Header field {key} missing or POHEADERX flag not set")
        if not items:
            raise BapiError("06", "013", "Purchase order has no items")
        rows = []
        for n, it in enumerate(items):
            flags = next((x for x in itx if x.get("PO_ITEM") == it.get("PO_ITEM")), {})
            mat, plant, sloc, supp = it.get("MATERIAL"), it.get("PLANT"), it.get("STGE_LOC"), it.get("SUPPL_PLNT")
            if not supp or flags.get("SUPPL_PLNT") != "X":
                raise BapiError("06", "083", f"Item {it.get('PO_ITEM')}: enter the supplying plant for the stock transport order (and set POITEMX-SUPPL_PLNT)")
            if supp == plant:
                raise BapiError("06", "084", "Supplying plant and receiving plant must differ")
            if supp not in self.d["plants"]:
                raise BapiError("06", "085", f"Supplying plant {supp} does not exist")
            for fld in ("MATERIAL", "PLANT", "QUANTITY"):
                if flags.get(fld) != "X":
                    raise BapiError("06", "086", f"Item {it.get('PO_ITEM')}: POITEMX-{fld} flag not set")
            st.check_loc(mat, plant, sloc)
            st.check_loc(mat, supp)
            if f(it.get("QUANTITY")) <= 0:
                raise BapiError("06", "087", "Quantity must be greater than zero")
            s = next((x for x in sched if x.get("PO_ITEM") == it.get("PO_ITEM")), {})
            rows.append({"PO_ITEM": it["PO_ITEM"], "MATERIAL": mat, "PLANT": plant, "STGE_LOC": sloc or self.d["plants"][plant][0],
                         "SUPPL_PLNT": supp, "QUANTITY": f(it["QUANTITY"]), "DELIVERY_DATE": s.get("DELIVERY_DATE", ""),
                         "gi_qty": 0.0, "gr_qty": 0.0, "deleted": False})
        if p.get("TESTRUN") == "X":
            return {"EXPPURCHASEORDER": "", "RETURN": [ret("S", "BAPI", "000", "No instance of object type PurchaseOrder has been created. External reference:")]}
        if st.failures.get("po", 0) > 0:
            st.failures["po"] -= 1
            raise BapiError("06", "999", "Injected purchase order failure")
        num = st.next("po")
        self.d["pos"][num] = {"PO_NUMBER": num, "COMP_CODE": h["COMP_CODE"], "DOC_TYPE": "UB", "PURCH_ORG": h["PURCH_ORG"], "PUR_GROUP": h["PUR_GROUP"],
                              "REF_1": h.get("REF_1", ""), "items": rows, "committed": False}
        st.pending.append(("po", num))
        if commit:
            st.commit()
        return {"EXPPURCHASEORDER": num, "RETURN": [ret("S", "06", "017", f"Standard PO created under the number {num}", v1=num)]}

    def bapi_po_create1(self, p):
        return self._po_create(p, False)

    def z_sto_create_commit(self, p):
        return self._po_create(p, True)

    def bapi_po_getdetail(self, p):
        num = p.get("PURCHASEORDER", "")
        po = self.d["pos"].get(num)
        if not po or not po["committed"]:
            raise BapiError("06", "012", f"Purchase order {num} does not exist")
        return {"POHEADER": {k: po[k] for k in ("PO_NUMBER", "COMP_CODE", "DOC_TYPE", "PURCH_ORG", "PUR_GROUP", "REF_1")},
                "POITEM": [{"PO_ITEM": r["PO_ITEM"], "MATERIAL": r["MATERIAL"], "PLANT": r["PLANT"], "STGE_LOC": r["STGE_LOC"], "SUPPL_PLNT": r["SUPPL_PLNT"],
                            "QUANTITY": f"{r['QUANTITY']:g}", "DELETE_IND": "L" if r["deleted"] else ""} for r in po["items"]],
                "RETURN": []}

    def bapi_po_change(self, p):
        num = p.get("PURCHASEORDER", "")
        po = self.d["pos"].get(num)
        if not po or not po["committed"]:
            raise BapiError("06", "012", f"Purchase order {num} does not exist")
        for it in as_list(p.get("POITEM")):
            row = next((r for r in po["items"] if r["PO_ITEM"] == it.get("PO_ITEM")), None)
            if not row:
                raise BapiError("06", "013", f"Item {it.get('PO_ITEM')} does not exist")
            if it.get("DELETE_IND") == "L":
                if row["gi_qty"] > 0 or row["gr_qty"] > 0:
                    raise BapiError("06", "136", "Item has goods movements: reverse them before setting the deletion indicator")
                self.st.pending.append(("po_delete", (num, row["PO_ITEM"])))
        return {"RETURN": [ret("S", "06", "023", f"Purchase order {num} changed")]}

    # -- deliveries
    def bapi_outb_delivery_create_sto(self, p):
        rows = as_list(p.get("STO_ITEM"))
        if not rows:
            raise BapiError("VL", "001", "No STO items supplied")
        items = []
        for n, r in enumerate(rows, 1):
            po = self.d["pos"].get(r.get("REF_DOC", ""))
            if not po or not po["committed"]:
                raise BapiError("06", "012", f"Purchase order {r.get('REF_DOC')} does not exist")
            row = next((x for x in po["items"] if x["PO_ITEM"] == r.get("REF_ITEM")), None)
            if not row or row["deleted"]:
                raise BapiError("06", "013", f"PO item {r.get('REF_ITEM')} does not exist")
            q = f(r.get("DLV_QTY"))
            if q <= 0 or q > row["QUANTITY"] - row["gi_qty"] + 1e-9:
                raise BapiError("VL", "002", f"Delivery quantity {q:g} exceeds the open quantity of PO item")
            items.append({"DELIVERY_ITEM": f"{n * 10:06d}", "PO": po["PO_NUMBER"], "PO_ITEM": row["PO_ITEM"], "Material": row["MATERIAL"],
                          "qty": q, "plant": row["SUPPL_PLNT"], "recv_plant": row["PLANT"], "recv_sloc": row["STGE_LOC"],
                          "sloc_hint": r.get("STGE_LOC", "")})
        num = self.st.next("delivery")
        self.d["deliveries"][num] = {"DELIVERY": num, "SHIP_POINT": p.get("SHIP_POINT", ""), "items": items, "pgi": None, "committed": False}
        self.st.pending.append(("delivery", num))
        return {"DELIVERY": num, "NUM_DELIVERIES": "1", "RETURN": [ret("S", "VL", "311", f"Delivery {num} has been saved", v1=num)]}

    def ws_delivery_update_2(self, p):
        wa = p.get("VBKOK_WA") or {}
        num = wa.get("VBELN_VL") or p.get("DELIVERY", "")
        dl = self.d["deliveries"].get(num)
        if not dl or not dl["committed"]:
            raise BapiError("VL", "003", f"Delivery {num} does not exist")
        if wa.get("WABUC") != "X":
            raise BapiError("VL", "004", "Set VBKOK_WA-WABUC = X to post the goods issue")
        if dl["pgi"]:
            raise BapiError("VL", "005", f"Delivery {num} already has a goods issue")
        if self.st.failures.get("pgi", 0) > 0:
            self.st.failures["pgi"] -= 1
            raise BapiError("VL", "999", "Injected goods issue failure")
        items = []
        for it in dl["items"]:
            sloc = it["sloc_hint"] or next((l for l in self.d["plants"][it["plant"]]
                                            if self.d["stock"].get(f"{it['Material']}|{it['plant']}|{l}", 0) >= it["qty"]), self.d["plants"][it["plant"]][0])
            items.append({"Material": it["Material"], "Plant": it["plant"], "Sloc": sloc, "Qty": it["qty"], "Mvt": "641", "IPlant": it["recv_plant"],
                          "ISloc": it["recv_sloc"], "PO": it["PO"], "POItem": it["PO_ITEM"], "Uom": self.d["materials"][it["Material"]]["uom"]})
        doc = self.st.post_matdoc("03", items, ref=num, text=f"PGI {num}", delivery=num)
        dl["pgi"] = {"MaterialDocument": doc["MaterialDocument"], "MaterialDocumentYear": doc["MaterialDocumentYear"]}
        self.st.save()
        return {"MATERIALDOCUMENT": doc["MaterialDocument"], "MATDOCUMENTYEAR": doc["MaterialDocumentYear"],
                "RETURN": [ret("S", "VL", "311", f"Goods issue posted for delivery {num}, material document {doc['MaterialDocument']}")]}

    def ws_reverse_goods_issue(self, p):
        num = p.get("VBELN", "")
        dl = self.d["deliveries"].get(num)
        if not dl or not dl["pgi"]:
            raise BapiError("VL", "006", f"Delivery {num} has no goods issue to reverse")
        doc = next(d for d in self.d["matdocs"] if d["MaterialDocument"] == dl["pgi"]["MaterialDocument"])
        new = self.st.reverse_doc(doc, allow_gi=True)
        dl["pgi"] = None
        self.st.save()
        return {"MATERIALDOCUMENT": new["MaterialDocument"], "MATDOCUMENTYEAR": new["MaterialDocumentYear"],
                "RETURN": [ret("S", "VL", "312", f"Goods issue for delivery {num} reversed (642), document {new['MaterialDocument']}")]}

    # -- material documents
    def bapi_goodsmvt_create(self, p):
        code = (p.get("GOODSMVT_CODE") or {}).get("GM_CODE", "")
        hdr = p.get("GOODSMVT_HEADER") or {}
        raw = as_list(p.get("GOODSMVT_ITEM"))
        if code not in ("01", "04", "05"):
            raise BapiError("M7", "001", f"GM_CODE {code} is not supported by the mock (01, 04, 05)")
        items = []
        for it in raw:
            mvt = it.get("MOVE_TYPE", "")
            self.st.check_loc(it.get("MATERIAL"), it.get("PLANT"), it.get("STGE_LOC"))
            exp = {"01": ("101",), "04": ("301", "309", "311", "647"), "05": ("561", "562")}[code]
            if mvt not in exp:
                raise BapiError("M7", "002", f"Movement type {mvt} does not belong to GM_CODE {code}")
            e = {"Material": it["MATERIAL"], "Plant": it["PLANT"], "Sloc": it.get("STGE_LOC", ""), "Qty": it.get("ENTRY_QNT"), "Uom": it.get("ENTRY_UOM", "EA"),
                 "Mvt": mvt, "IPlant": it.get("MOVE_PLANT", ""), "ISloc": it.get("MOVE_STLOC", ""), "PO": it.get("PO_NUMBER", ""), "POItem": it.get("PO_ITEM", ""),
                 "IMaterial": it.get("MOVE_MAT", "")}
            if mvt in ("101", "647"):
                po = self.d["pos"].get(e["PO"])
                row = next((r for r in po["items"] if r["PO_ITEM"] == e["POItem"]), None) if po and po["committed"] else None
                if not row:
                    raise BapiError("M7", "003", f"Purchase order {e['PO']} item {e['POItem']} not found")
                if mvt == "101" and row["gi_qty"] - row["gr_qty"] < f(e["Qty"]) - 1e-9:
                    raise BapiError("M7", "004", "Goods receipt quantity exceeds the quantity issued (in transit) for the STO item")
                if mvt == "647":
                    e["IPlant"] = e["IPlant"] or row["PLANT"]
                    e["ISloc"] = e["ISloc"] or row["STGE_LOC"]
            if mvt == "309":
                if not e["IMaterial"]:
                    raise BapiError("M7", "008", "Movement 309 needs the receiving material (MOVE_MAT)")
                if (e["IPlant"] and e["IPlant"] != e["Plant"]) or (e["ISloc"] and e["ISloc"] != e["Sloc"]):
                    raise BapiError("M7", "007", "Movement 309 posts within the same plant and storage location: the receiving plant/sloc must equal the issuing one")
                self.st.check_loc(e["IMaterial"], e["Plant"], e["Sloc"])
            if mvt in ("301", "311") and not e["ISloc"] and not e["IPlant"]:
                raise BapiError("M7", "005", "Receiving plant/storage location missing")
            if mvt == "301" and e["IPlant"]:
                self.st.check_loc(e["Material"], e["IPlant"], e["ISloc"])
            if mvt == "311":
                self.st.check_loc(e["Material"], e["Plant"], e["ISloc"])
            items.append(e)
        if p.get("TESTRUN") == "X":
            snap = (copy.deepcopy(self.d["stock"]), copy.deepcopy(self.d["transit"]))
            try:
                for e in items:
                    self.st.effects(e["Mvt"], e, 1)
                bad = [k for k, v in {**self.d["stock"], **self.d["transit"]}.items() if v < -1e-9]
                if bad:
                    raise BapiError("M7", "021", f"Insufficient unrestricted stock of material {bad[0].split('|')[0]} in plant {bad[0].split('|')[1]}")
            finally:
                self.d["stock"], self.d["transit"] = snap
            return {"RETURN": [ret("S", "M7", "060", "No material document created (test run)")]}
        doc = self.st.post_matdoc(code, items, ref=hdr.get("REF_DOC_NO", ""), text=hdr.get("HEADER_TXT", ""))
        return {"GOODSMVT_HEADRET": {"MAT_DOC": doc["MaterialDocument"], "DOC_YEAR": doc["MaterialDocumentYear"]},
                "MATERIALDOCUMENT": doc["MaterialDocument"], "MATDOCUMENTYEAR": doc["MaterialDocumentYear"],
                "RETURN": [ret("S", "M7", "060", f"Material document {doc['MaterialDocument']} posted", v1=doc["MaterialDocument"])]}

    def bapi_goodsmvt_cancel(self, p):
        num = p.get("MATERIALDOCUMENT", "")
        doc = next((d for d in self.d["matdocs"] if d["MaterialDocument"] == num), None)
        if not doc:
            raise BapiError("M7", "006", f"Material document {num} does not exist")
        new = self.st.reverse_doc(doc)
        return {"GOODSMVT_HEADRET": {"MAT_DOC": new["MaterialDocument"], "DOC_YEAR": new["MaterialDocumentYear"]},
                "MATERIALDOCUMENT": new["MaterialDocument"], "MATDOCUMENTYEAR": new["MaterialDocumentYear"],
                "RETURN": [ret("S", "M7", "060", f"Material document {new['MaterialDocument']} posted (reversal of {num})", v1=new["MaterialDocument"])]}

    def bapi_requisition_create(self, p):
        rows = as_list(p.get("REQUISITION_ITEMS"))
        if not rows:
            raise BapiError("BAPI", "001", "No requisition items")
        for r in rows:
            self.st.check_loc(r.get("MATERIAL"), r.get("PLANT"), r.get("STORE_LOC"))
            if f(r.get("QUANTITY")) <= 0:
                raise BapiError("BAPI", "002", "Quantity must be greater than zero")
        num = self.st.next("pr")
        self.d["prs"][num] = {"NUMBER": num, "items": rows, "committed": False}
        self.st.pending.append(("pr", num))
        return {"NUMBER": num, "RETURN": [ret("S", "BAPI", "003", f"Purchase requisition {num} created", v1=num)]}

    def bapi_transaction_commit(self, p):
        self.st.commit()
        return {"RETURN": ret("", "", "000", "")}

    def bapi_transaction_rollback(self, p):
        self.st.discard_pending()
        return {"RETURN": ret("", "", "000", "")}


# ---------------------------------------------------------------- HTTP
FILTER = re.compile(r"(\w+)\s+eq\s+'([^']*)'", re.I)
STOCK_SVC = "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV"
DOC_SVC = "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV"


class Handler(BaseHTTPRequestHandler):
    server_version = "MockSAP/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        if getattr(self.server, "verbose", False):
            sys.stderr.write("[mock-sap] " + (a[0] % a[1:]) + "\n")

    def send(self, status, raw, ctype, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def jsend(self, status, obj, headers=None):
        self.send(status, json.dumps(obj).encode(), "application/json", headers)

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def sid(self):
        c = self.headers.get("Cookie", "")
        m = re.search(r"SAP_SESSIONID_S4H_100=(\w+)", c)
        return m.group(1) if m else None

    def route(self, method):
        self.raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        st = self.server.state
        try:
            if u.path.startswith("/_admin/"):
                return self.admin(method, u.path)
            self.auth()
            with st.lock:
                if u.path.startswith("/sap/bc/soap/rfc"):
                    return self.soap(method)
                if u.path.startswith(STOCK_SVC):
                    return self.odata_stock(method, u.path[len(STOCK_SVC):], q)
                if u.path.startswith(DOC_SVC):
                    return self.odata_doc(method, u.path[len(DOC_SVC):], q)
            raise SapError(404, "/IWFND/CM_COS/001", f"Resource not found: {u.path}")
        except SapError as e:
            self.jsend(e.status, {"error": {"code": e.code, "message": {"lang": "en", "value": e.msg}, "innererror": {"application": {"component_id": "MM-IM"}}}})
        except BrokenPipeError:
            pass

    def auth(self):
        h = self.headers.get("Authorization", "")
        ok = h.startswith("Basic ")
        if ok and self.server.user:
            ok = base64.b64decode(h[6:]).decode("utf-8", "ignore") == f"{self.server.user}:{self.server.password}"
        if not ok:
            raise SapError(401, "401", "Authentication required (HTTP Basic).")

    def admin(self, method, path):
        st = self.server.state
        if path == "/_admin/health":
            return self.jsend(200, {"ok": True, "service": "mock-sap", "matdocs": len(st.d["matdocs"])})
        if path == "/_admin/reset" and method == "POST":
            body = json.loads(self.raw or b"{}")
            st.bare = body.get("bare", st.bare)
            st.reset(body.get("episode"))
            return self.jsend(200, {"ok": True, "bare": st.bare})
        if path == "/_admin/fail_next" and method == "POST":
            b = json.loads(self.raw or b"{}")
            st.failures[b.get("op", "pgi")] = int(b.get("count", 1))
            return self.jsend(200, {"ok": True, "failures": st.failures})
        raise SapError(404, "404", "admin resource not found")

    # ---- OData
    def csrf_fetch(self):
        st = self.server.state
        sid = self.sid() or secrets.token_hex(8)
        tok = st.tokens.setdefault(sid, secrets.token_urlsafe(16))
        return {"x-csrf-token": tok, "Set-Cookie": f"SAP_SESSIONID_S4H_100={sid}; path=/; HttpOnly"}

    def odata_stock(self, method, rest, q):
        st = self.server.state
        if rest in ("", "/") and method == "GET":
            if self.headers.get("X-CSRF-Token") == "Fetch":
                return self.jsend(200, {"d": {"EntitySets": ["A_MatlStkInAcctMod"]}}, self.csrf_fetch())
            return self.jsend(200, {"d": {"EntitySets": ["A_MatlStkInAcctMod"]}})
        if rest.strip("/") == "A_MatlStkInAcctMod" and method == "GET":
            flt = dict(FILTER.findall(q.get("$filter", "")))
            rows = []
            for key, qty in sorted(st.d["stock"].items()):
                m, p, l = key.split("|")
                if (flt.get("Material", m) == m and flt.get("Plant", p) == p and flt.get("StorageLocation", l) == l
                        and flt.get("InventoryStockType", "01") == "01"):
                    rows.append({"Material": m, "Plant": p, "StorageLocation": l, "Batch": "", "Supplier": "", "Customer": "",
                                 "WBSElementInternalID": "0", "SDDocument": "", "SDDocumentItem": "000000", "InventorySpecialStockType": "",
                                 "InventoryStockType": "01", "MaterialBaseUnit": st.d["materials"].get(m, {}).get("uom", "EA"),
                                 "MatlWrhsStkQtyInMatBaseUnit": f"{qty:.3f}"})
            skip, top = int(q.get("$skip", 0)), int(q.get("$top", 100000))
            return self.jsend(200, {"d": {"results": rows[skip:skip + top]}})
        raise SapError(404, "/IWFND/CM_COS/001", f"Resource not found: {STOCK_SVC}{rest}")

    def odata_doc(self, method, rest, q):
        st = self.server.state
        if rest in ("", "/") and method == "GET":
            if self.headers.get("X-CSRF-Token") == "Fetch":
                return self.jsend(200, {"d": {"EntitySets": ["A_MaterialDocumentHeader"]}}, self.csrf_fetch())
            return self.jsend(200, {"d": {"EntitySets": ["A_MaterialDocumentHeader"]}})
        if method == "POST":
            sid, tok = self.sid(), self.headers.get("X-CSRF-Token")
            if not sid or not tok or st.tokens.get(sid) != tok:
                raise_hdr = {"x-csrf-token": "Required"}
                return self.jsend(403, {"error": {"code": "/IWFND/CM_CSRF/001", "message": {"lang": "en", "value": "CSRF token validation failed"}}}, raise_hdr)
            if rest.strip("/") == "A_MaterialDocumentHeader":
                return self.jsend(201, {"d": self.post_header(json.loads(self.raw or b"{}"))})
            if rest.strip("/") == "Cancel":
                num, yr = (q.get("MaterialDocument", "").strip("'"), q.get("MaterialDocumentYear", "").strip("'"))
                doc = next((d for d in st.d["matdocs"] if d["MaterialDocument"] == num and d["MaterialDocumentYear"] == yr), None)
                if not doc:
                    raise SapError(404, "M7/006", f"Material document {num}/{yr} does not exist")
                new = st.reverse_doc(doc)
                return self.jsend(200, {"d": {"MaterialDocument": new["MaterialDocument"], "MaterialDocumentYear": new["MaterialDocumentYear"],
                                              "ReversedMaterialDocument": num}})
        if method == "GET":
            flt = dict(FILTER.findall(q.get("$filter", "")))
            m = re.match(r"^/A_MaterialDocumentHeader\(MaterialDocument='(\w+)',MaterialDocumentYear='(\d+)'\)/to_MaterialDocumentItem$", unquote(rest))
            if m:
                doc = next((d for d in st.d["matdocs"] if d["MaterialDocument"] == m.group(1)), None)
                return self.jsend(200, {"d": {"results": doc["items"] if doc else []}})
            if rest.strip("/") == "A_MaterialDocumentHeader":
                rows = [{k: v for k, v in d.items() if k not in ("items", "reversed_by")} for d in st.d["matdocs"]
                        if all(d.get(k) == v for k, v in flt.items() if k in ("ReferenceDocument", "MaterialDocumentYear", "MaterialDocument"))]
                return self.jsend(200, {"d": {"results": rows}})
            if rest.strip("/") == "A_MaterialDocumentItem":
                rows = [dict(i, MaterialDocument=d["MaterialDocument"], MaterialDocumentYear=d["MaterialDocumentYear"]) for d in st.d["matdocs"] for i in d["items"]
                        if all(i.get(k, d.get(k)) == v for k, v in flt.items() if k in ("DeliveryDocument", "PurchaseOrder", "MaterialDocument", "Material"))]
                return self.jsend(200, {"d": {"results": rows}})
        raise SapError(404, "/IWFND/CM_COS/001", f"Resource not found: {DOC_SVC}{rest}")

    def post_header(self, body):
        st = self.server.state
        code = body.get("GoodsMovementCode", "")
        raw = (body.get("to_MaterialDocumentItem") or {}).get("results", [])
        if not raw:
            raise SapError(400, "M7/001", "Material document has no items")
        items = []
        for it in raw:
            mvt = it.get("GoodsMovementType", "")
            need = {"301": "04", "309": "04", "311": "04", "561": "05", "562": "05"}.get(mvt)
            if not need:
                raise SapError(400, "M7/002", f"Movement type {mvt} is not supported by the mock (301, 309, 311, 561, 562)")
            if code != need:
                raise SapError(400, "M7/003", f"GoodsMovementCode {code} does not match movement type {mvt} (expects {need})")
            try:
                st.check_loc(it.get("Material"), it.get("Plant"), it.get("StorageLocation"))
                ip = it.get("IssuingOrReceivingPlant") or ""
                isl = it.get("IssuingOrReceivingStorageLoc") or ""
                if mvt == "301":
                    st.check_loc(it["Material"], ip, isl)
                if mvt == "311":
                    if not isl:
                        raise BapiError("M7", "005", "IssuingOrReceivingStorageLoc is required for movement 311")
                    st.check_loc(it["Material"], it["Plant"], isl)
                if mvt == "309":
                    if not it.get("IssgOrRcvgMaterial"):
                        raise BapiError("M7", "008", "IssgOrRcvgMaterial (the receiving material) is required for movement 309")
                    if (ip and ip != it["Plant"]) or (isl and isl != it["StorageLocation"]):
                        raise BapiError("M7", "007", "Movement 309 posts within the same plant and storage location: the receiving plant/sloc must equal the issuing one")
                    st.check_loc(it["IssgOrRcvgMaterial"], it["Plant"], it["StorageLocation"])
            except BapiError as e:
                raise SapError(400, f"{e.id}/{e.number}", e.msg)
            items.append({"Material": it["Material"], "Plant": it["Plant"], "Sloc": it["StorageLocation"], "Qty": it.get("QuantityInEntryUnit"),
                          "Uom": it.get("EntryUnit", "EA"), "Mvt": mvt, "IPlant": ip, "ISloc": isl, "IMaterial": it.get("IssgOrRcvgMaterial", "")})
        doc = st.post_matdoc(code, items, ref=body.get("ReferenceDocument", ""), text=body.get("MaterialDocumentHeaderText", ""))
        return {k: v for k, v in doc.items() if k not in ("items", "reversed_by")}

    # ---- SOAP RFC
    def soap(self, method):
        st = self.server.state
        if method != "POST":
            return self.send(200, b"<html><body>SOAP RFC handler (mock)</body></html>", "text/html")
        try:
            root = ET.fromstring(self.raw)
        except ET.ParseError:
            return self.send(500, self.fault("Client", "Malformed XML"), "text/xml")
        for el in root.iter():
            el.tag = el.tag.split("}")[-1]
        body = root.find("Body")
        call = list(body)[0] if body is not None and len(body) else None
        if call is None:
            return self.send(500, self.fault("Client", "Empty SOAP body"), "text/xml")
        name, params = call.tag, x2d(call)
        params = params if isinstance(params, dict) else {}
        try:
            out = Fm(st).run(name, params)
        except KeyError:
            return self.send(500, self.fault("Server", f"Function module {name} is not RFC-enabled or does not exist in the mock"), "text/xml")
        if self.server.isolated and name not in ("BAPI_TRANSACTION_COMMIT", "Z_STO_CREATE_COMMIT"):
            st.discard_pending()  # each HTTP request is its own SAP session: uncommitted work is lost
        xml = ('<?xml version="1.0" encoding="utf-8"?><SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/"><SOAP-ENV:Body>'
               f'<n0:{name}.Response xmlns:n0="{RFC_NS}">{d2x(out)}</n0:{name}.Response></SOAP-ENV:Body></SOAP-ENV:Envelope>')
        self.send(200, xml.encode(), "text/xml; charset=utf-8")

    @staticmethod
    def fault(code, msg):
        return (f'<?xml version="1.0"?><SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/"><SOAP-ENV:Body><SOAP-ENV:Fault>'
                f"<faultcode>SOAP-ENV:{code}</faultcode><faultstring>{esc(msg)}</faultstring></SOAP-ENV:Fault></SOAP-ENV:Body></SOAP-ENV:Envelope>").encode()


def make_server(port=8702, state_path=None, data_dir=None, host="127.0.0.1", reset=False, bare=False, isolated=False, user=None, password=None, verbose=False, regenerate=True):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.state = State(state_path or os.path.join(HERE, "state.json"), data_dir or os.path.join(LAB, "data"), reset=reset, bare=bare, regenerate=regenerate)
    srv.isolated, srv.user, srv.password, srv.verbose = isolated, user, password, verbose
    srv.daemon_threads = True
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8702)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--bare", action="store_true", help="materials extended to the plants but zero stock (use with sap_loader seed)")
    ap.add_argument("--keep-data", action="store_true", help="with --reset: rebuild state from the current data files without regenerating them (run_lab.py generates once for both servers)")
    ap.add_argument("--isolated-sessions", action="store_true", help="drop uncommitted work at the end of every HTTP request")
    ap.add_argument("--user")
    ap.add_argument("--password")
    ap.add_argument("--state")
    ap.add_argument("--data-dir")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    s = make_server(a.port, a.state, a.data_dir, a.host, a.reset, a.bare, a.isolated_sessions, a.user, a.password, a.verbose, regenerate=not a.keep_data)
    print(f"mock SAP on http://{a.host}:{a.port} ({'bare' if a.bare else 'seeded'} stock, Basic auth required)", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
