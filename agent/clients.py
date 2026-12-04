"""HTTP clients for SAP (OData v2 + SOAP RFC) and Maximo (MAS Manage REST). Identical code path for mock and real:
only the base URL changes. Every call is written to the audit log (never the credentials)."""
import datetime as dt
import json
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

STOCK_SVC = "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV"
MATDOC_SVC = "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV"
SOAP_RFC = "/sap/bc/soap/rfc"
RFC_NS = "urn:sap-com:document:sap:rfc:functions"


class SapError(RuntimeError):
    def __init__(self, msg, messages=None):
        super().__init__(msg)
        self.messages = messages or []


class MaximoError(RuntimeError):
    def __init__(self, status, code, msg):
        super().__init__(f"HTTP {status} {code}: {msg}")
        self.status, self.code, self.msg = status, code, msg


def _session(base, verify=True):
    import requests  # imported lazily so the module loads without it
    s = requests.Session()
    if (urlparse(base).hostname or "") in ("127.0.0.1", "localhost", "::1"):
        s.trust_env = False  # never route loopback mock traffic through a proxy
    s.verify = verify
    if not verify:
        import urllib3
        urllib3.disable_warnings()
    return s


def _xml_escape(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_xml(v):
    out = []
    for k, val in v.items():
        if isinstance(val, dict):
            out.append(f"<{k}>{to_xml(val)}</{k}>")
        elif isinstance(val, list):
            out.append(f"<{k}>" + "".join(f"<item>{to_xml(r)}</item>" for r in val) + f"</{k}>")
        else:
            out.append(f"<{k}>{_xml_escape(val)}</{k}>")
    return "".join(out)


class Reply:
    """Parsed SOAP RFC reply with namespaces stripped."""

    def __init__(self, root):
        self.root = root

    def text(self, tag):
        return (self.root.findtext(f".//{tag}") or "").strip()

    @property
    def returns(self):
        rows = [{c.tag: (c.text or "") for c in i} for i in self.root.findall(".//RETURN/item")]
        top = self.root.find(".//RETURN")
        if top is not None and not rows and top.find("TYPE") is not None:
            rows = [{c.tag: (c.text or "") for c in top}]
        return rows

    @property
    def errors(self):
        return [r for r in self.returns if r.get("TYPE") in ("E", "A")]

    def message(self):
        return "; ".join(f"{r.get('ID')} {r.get('NUMBER')}: {r.get('MESSAGE')}" for r in (self.errors or self.returns)[:3])


class Sap:
    def __new__(cls, cfg=None, audit=None):
        """SAP_MODE=real returns the SOAP-RFC adapter (agent/sap_real.py); anything else keeps the OData client used with the mock."""
        if cls is Sap and cfg is not None and getattr(cfg, "sap_mode", "") == "real":
            from .sap_real import SapReal
            return object.__new__(SapReal)
        return object.__new__(cls)

    def __init__(self, cfg, audit):
        if not cfg.sap_user or not cfg.sap_password:
            raise SapError("SAP_USER and SAP_PASSWORD must be set in the environment for a non-local SAP_BASE_URL")
        self.cfg, self.audit, self.ctx = cfg, audit, {}
        self.base = cfg.sap_base
        self.s = _session(self.base, cfg.verify_tls)
        self.s.auth = (cfg.sap_user, cfg.sap_password)  # never logged
        self.s.params = {"sap-client": cfg.sap_client}
        self.csrf = {}

    def call(self, method, path, **kw):
        headers = kw.pop("headers", {})
        t0 = time.time()
        r = self.s.request(method, self.base + path, headers=headers, timeout=60, **kw)
        body = kw["json"] if "json" in kw else (kw.get("data") or b"").decode("utf-8", "ignore")[:6000]
        self.audit.log("http", system="SAP", method=method, path=path, params=kw.get("params"), status=r.status_code,
                       ms=int((time.time() - t0) * 1000), request=body, response=r.text[:6000], **self.ctx)
        return r

    # ---- OData
    def fetch_csrf(self, svc):
        r = self.call("GET", svc + "/", headers={"X-CSRF-Token": "Fetch", "Accept": "application/json"})
        tok = r.headers.get("x-csrf-token")
        if r.status_code >= 400 or not tok:
            raise SapError(f"CSRF fetch failed (HTTP {r.status_code}); is {svc} active in /IWFND/MAINT_SERVICE?")
        self.csrf[svc] = tok
        return tok

    def odata_get(self, svc, entity, params):
        r = self.call("GET", f"{svc}/{entity}", params=params, headers={"Accept": "application/json"})
        if r.status_code >= 400:
            raise SapError(f"GET {entity} -> HTTP {r.status_code}: {self._err(r)}")
        d = r.json()["d"]
        return d.get("results", d)

    @staticmethod
    def _err(r):
        try:
            return r.json()["error"]["message"]["value"]
        except Exception:  # noqa: BLE001
            return r.text[:300]

    def odata_post(self, svc, path, payload=None, params=None):
        if svc not in self.csrf:
            self.fetch_csrf(svc)
        for attempt in (1, 2):
            r = self.call("POST", f"{svc}/{path}", json=payload, params=params,
                          headers={"X-CSRF-Token": self.csrf[svc], "Accept": "application/json", "Content-Type": "application/json"})
            if r.status_code == 403 and attempt == 1:  # token expired: refetch once
                self.fetch_csrf(svc)
                continue
            break
        if r.status_code >= 400:
            raise SapError(f"POST {path} -> HTTP {r.status_code}: {self._err(r)}")
        return r.json()["d"]

    def stock(self, material=None, plant=None, sloc=None):
        flt = " and ".join(f"{k} eq '{v}'" for k, v in (("Material", material), ("Plant", plant), ("StorageLocation", sloc)) if v)
        rows, skip = [], 0
        while True:
            page = self.odata_get(STOCK_SVC, "A_MatlStkInAcctMod", {"$filter": flt, "$format": "json", "$top": 500, "$skip": skip})
            rows += [r for r in page if r.get("InventoryStockType") == "01"]  # 01 = unrestricted
            if len(page) < 500:
                return rows
            skip += 500

    def qty(self, material, plant, sloc):
        return sum(float(r["MatlWrhsStkQtyInMatBaseUnit"]) for r in self.stock(material, plant, sloc))

    def matdoc_by_ref(self, ref, year):
        rows = self.odata_get(MATDOC_SVC, "A_MaterialDocumentHeader",
                              {"$filter": f"ReferenceDocument eq '{ref}' and MaterialDocumentYear eq '{year}'", "$format": "json"})
        return rows[0] if rows else None

    def post_matdoc(self, code, mvt, material, plant, sloc, qty, uom, ref, text, to_plant=None, to_sloc=None, move_mat=None):
        """move_mat: the receiving material of a 309 (material-to-material, same plant and storage location); OData names it IssgOrRcvgMaterial."""
        today = dt.date.today()
        item = {"Material": material, "Plant": plant, "StorageLocation": sloc, "GoodsMovementType": mvt,
                "QuantityInEntryUnit": f"{qty:g}", "EntryUnit": uom}
        if move_mat:
            item["IssgOrRcvgMaterial"] = move_mat
        if to_plant:
            item["IssuingOrReceivingPlant"] = to_plant
        if to_sloc:
            item["IssuingOrReceivingStorageLoc"] = to_sloc
        payload = {"GoodsMovementCode": code, "PostingDate": f"{today}T00:00:00", "DocumentDate": f"{today}T00:00:00",
                   "ReferenceDocument": ref, "MaterialDocumentHeaderText": text[:25], "to_MaterialDocumentItem": {"results": [item]}}
        d = self.odata_post(MATDOC_SVC, "A_MaterialDocumentHeader", payload)
        return d["MaterialDocument"], d["MaterialDocumentYear"]

    def cancel_matdoc(self, num, year):
        d = self.odata_post(MATDOC_SVC, "Cancel", None, params={"MaterialDocument": f"'{num}'", "MaterialDocumentYear": f"'{year}'"})
        return d["MaterialDocument"], d["MaterialDocumentYear"]

    # ---- SOAP RFC
    def soap(self, fm, params):
        xml = ('<?xml version="1.0"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body>'
               f'<urn:{fm} xmlns:urn="{RFC_NS}">{to_xml(params)}</urn:{fm}></soapenv:Body></soapenv:Envelope>')
        r = self.call("POST", SOAP_RFC, data=xml.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": ""})
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            raise SapError(f"SOAP {fm} -> HTTP {r.status_code}, non-XML reply (is /sap/bc/soap/rfc active in SICF?): {r.text[:200]}")
        for el in root.iter():
            el.tag = el.tag.split("}")[-1]
        if r.status_code >= 400 or root.find(".//Fault") is not None:
            raise SapError(f"SOAP {fm} -> HTTP {r.status_code}: {(root.findtext('.//faultstring') or r.text)[:300]}")
        return Reply(root)

    def commit(self):
        self.soap("BAPI_TRANSACTION_COMMIT", {"WAIT": "X"})

    def rollback(self):
        self.soap("BAPI_TRANSACTION_ROLLBACK", {})

    def _ok(self, rep, fm):
        if rep.errors:
            self.rollback()
            raise SapError(f"{fm} failed: {rep.message()}", rep.returns)
        return rep

    def sto_params(self, material, qty, recv_plant, recv_sloc, supp_plant, ref, due, supp_sloc=None):  # supp_sloc: used by the real adapter only
        c = self.cfg
        q = f"{qty:g}"
        return {"POHEADER": {"COMP_CODE": c.mapping["company_code"], "DOC_TYPE": "UB", "PURCH_ORG": c.mapping["purch_org"],
                             "PUR_GROUP": c.mapping["pur_group"], "REF_1": ref[:12]},
                "POHEADERX": {"COMP_CODE": "X", "DOC_TYPE": "X", "PURCH_ORG": "X", "PUR_GROUP": "X", "REF_1": "X"},
                "POITEM": [{"PO_ITEM": "00010", "MATERIAL": material, "PLANT": recv_plant, "STGE_LOC": recv_sloc, "QUANTITY": q, "SUPPL_PLNT": supp_plant}],
                "POITEMX": [{"PO_ITEM": "00010", "PO_ITEMX": "X", "MATERIAL": "X", "PLANT": "X", "STGE_LOC": "X", "QUANTITY": "X", "SUPPL_PLNT": "X"}],
                "POSCHEDULE": [{"PO_ITEM": "00010", "SCHED_LINE": "0001", "DELIVERY_DATE": str(due), "QUANTITY": q}],
                "POSCHEDULEX": [{"PO_ITEM": "00010", "SCHED_LINE": "0001", "PO_ITEMX": "X", "SCHED_LINEX": "X", "DELIVERY_DATE": "X", "QUANTITY": "X"}]}

    def sto_test(self, *a, **kw):
        rep = self.soap("BAPI_PO_CREATE1", {**self.sto_params(*a, **kw), "TESTRUN": "X"})
        return {"errors": rep.errors, "message": rep.message()}

    def sto_create(self, *a, **kw):
        """Create the UB purchase order and make sure it persisted. Returns the PO number."""
        params = self.sto_params(*a, **kw)
        wrapper = self.cfg.sap_po_wrapper_fm
        rep = self.soap(wrapper or "BAPI_PO_CREATE1", params)
        po = rep.text("EXPPURCHASEORDER")
        if rep.errors or not po:
            self.rollback()
            raise SapError(f"BAPI_PO_CREATE1 failed: {rep.message()}", rep.returns)
        if not wrapper:
            self.commit()
        chk = self.soap("BAPI_PO_GETDETAIL", {"PURCHASEORDER": po})
        if chk.root.find(".//POHEADER") is None or chk.errors:
            raise SapError(f"PO {po} was created but is not persisted (separate HTTP calls are separate SAP sessions): set SAP_PO_WRAPPER_FM to a custom RFC module that calls the BAPI and COMMIT in one LUW")
        return po

    def po_delete(self, po, item="00010"):
        rep = self.soap("BAPI_PO_CHANGE", {"PURCHASEORDER": po, "POITEM": [{"PO_ITEM": item, "DELETE_IND": "L"}], "POITEMX": [{"PO_ITEM": item, "PO_ITEMX": "X", "DELETE_IND": "X"}]})
        self._ok(rep, "BAPI_PO_CHANGE")
        self.commit()

    def delivery_create(self, po, item, qty, ship_point, due, sloc_hint=""):
        row = {"REF_DOC": po, "REF_ITEM": item, "DLV_QTY": f"{qty:g}"}
        if sloc_hint:
            row["STGE_LOC"] = sloc_hint
        rep = self._ok(self.soap("BAPI_OUTB_DELIVERY_CREATE_STO", {"SHIP_POINT": ship_point, "DUE_DATE": str(due), "STO_ITEM": [row]}), "BAPI_OUTB_DELIVERY_CREATE_STO")
        d = rep.text("DELIVERY")
        if not d:
            raise SapError("No delivery number returned")
        self.commit()
        return d

    def post_goods_issue(self, delivery):
        rep = self._ok(self.soap("WS_DELIVERY_UPDATE_2", {"VBKOK_WA": {"VBELN_VL": delivery, "VBTYP_VL": "J", "WABUC": "X"},
                                                          "SYNCHRON": "X", "COMMIT": "X", "DELIVERY": delivery}), "WS_DELIVERY_UPDATE_2")
        num, year = rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR")
        if not num:  # real system: find the 641 document through the delivery
            rows = self.odata_get(MATDOC_SVC, "A_MaterialDocumentItem", {"$filter": f"DeliveryDocument eq '{delivery}'", "$format": "json"})
            rows = [r for r in rows if r.get("GoodsMovementType") == "641"]
            if not rows:
                raise SapError(f"Goods issue for delivery {delivery} not found after posting")
            num, year = rows[0]["MaterialDocument"], rows[0]["MaterialDocumentYear"]
        return num, year

    def goods_movement(self, code, mvt, material, plant, sloc, qty, uom, po, po_item, ref, to_plant="", to_sloc=""):
        it = {"MATERIAL": material, "PLANT": plant, "STGE_LOC": sloc, "MOVE_TYPE": mvt, "ENTRY_QNT": f"{qty:g}", "ENTRY_UOM": uom,
              "PO_NUMBER": po, "PO_ITEM": po_item}
        if to_plant:
            it["MOVE_PLANT"], it["MOVE_STLOC"] = to_plant, to_sloc
        today = dt.date.today()
        rep = self._ok(self.soap("BAPI_GOODSMVT_CREATE", {"GOODSMVT_HEADER": {"PSTNG_DATE": str(today), "DOC_DATE": str(today), "REF_DOC_NO": ref[:16]},
                                                         "GOODSMVT_CODE": {"GM_CODE": code}, "GOODSMVT_ITEM": [it]}), "BAPI_GOODSMVT_CREATE")
        self.commit()
        return rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR")

    def cancel_goods_movement(self, num, year):
        rep = self._ok(self.soap("BAPI_GOODSMVT_CANCEL", {"MATERIALDOCUMENT": num, "MATDOCUMENTYEAR": year}), "BAPI_GOODSMVT_CANCEL")
        self.commit()
        return rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR")

    def reverse_goods_issue(self, delivery, num, year):
        rep = self._ok(self.soap("WS_REVERSE_GOODS_ISSUE", {"VBELN": delivery, "MBLNR": num, "MJAHR": year}), "WS_REVERSE_GOODS_ISSUE")
        return rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR")

    def requisition_create(self, material, plant, sloc, qty, uom, due):
        rep = self._ok(self.soap("BAPI_REQUISITION_CREATE", {"REQUISITION_ITEMS": [{"PREQ_ITEM": "00010", "MATERIAL": material, "PLANT": plant, "STORE_LOC": sloc,
                                                                                    "QUANTITY": f"{qty:g}", "UNIT": uom, "DELIV_DATE": str(due)}]}), "BAPI_REQUISITION_CREATE")
        self.commit()
        return rep.text("NUMBER")

    def health(self):
        t0 = time.time()
        try:
            self.fetch_csrf(STOCK_SVC)
            return {"healthy": True, "latency_ms": int((time.time() - t0) * 1000), "detail": "stock service reachable, CSRF token issued"}
        except Exception as e:  # noqa: BLE001
            return {"healthy": False, "latency_ms": int((time.time() - t0) * 1000), "detail": str(e)[:200]}


class Maximo:
    def __init__(self, cfg, audit):
        if not cfg.maximo_apikey:
            raise MaximoError(0, "CONFIG", "MAXIMO_APIKEY must be set in the environment for a non-local MAXIMO_BASE_URL")
        self.cfg, self.audit, self.ctx = cfg, audit, {}
        self.base = cfg.maximo_base
        self.s = _session(self.base)
        self.s.headers["apikey"] = cfg.maximo_apikey  # never logged

    def call(self, method, path, **kw):
        headers = kw.pop("headers", {})
        t0 = time.time()
        r = self.s.request(method, self.base + path, headers=headers, timeout=60, **kw)
        self.audit.log("http", system="MAXIMO", method=method, path=path, params=kw.get("params"), status=r.status_code,
                       ms=int((time.time() - t0) * 1000), request=kw.get("json"), response=r.text[:6000], **self.ctx)
        if r.status_code >= 400:
            try:
                e = r.json()["Error"]
                raise MaximoError(r.status_code, e.get("reasonCode", ""), e.get("message", ""))
            except (ValueError, KeyError):
                raise MaximoError(r.status_code, "", r.text[:300])
        return r

    def query(self, os_name, where=None, select=None, page_size=200):
        out, page = [], 1
        while True:
            params = {"lean": 1, "oslc.pageSize": page_size, "pageno": page}
            if where:
                params["oslc.where"] = where
            if select:
                params["oslc.select"] = select
            data = self.call("GET", f"/maximo/api/os/{os_name}", params=params).json()
            out += data.get("member", [])
            if "nextPage" not in data.get("responseInfo", {}):
                return out
            page += 1

    def create_invuse(self, payload):
        r = self.call("POST", "/maximo/api/os/mxapiinvuse", params={"lean": 1}, json=payload, headers={"Content-Type": "application/json"})
        rec = r.json() if r.content else {}
        loc = r.headers.get("Location", "")
        rec["_location"] = urlparse(loc).path if loc else ""
        return rec

    def set_status(self, invuseid, status, location=None):
        path = location or f"/maximo/api/os/mxapiinvuse/{invuseid}"
        r = self.call("POST", path, params={"lean": 1}, json={"status": status},
                      headers={"x-method-override": "PATCH", "patchtype": "MERGE", "Content-Type": "application/json"})
        return r.json() if r.content else {}

    def adjust_balance(self, inventoryid, adjustment, memo="", reversal=False):
        """Current-balance adjustment on one inventory record (illustrative action name: capture the real call once, see README). Used to move a
        duplicate item's balance onto the surviving item in the same storeroom, since an INVUSE transfer needs two different storerooms."""
        r = self.call("POST", f"/maximo/api/os/mxapiinventory/{inventoryid}", params={"lean": 1, "action": "wsmethod:adjustCurrentBalance"},
                      json={"adjustment": adjustment, "memo": memo[:50], **({"reversal": True} if reversal else {})}, headers={"Content-Type": "application/json"})
        return r.json() if r.content else {}

    def set_item_status(self, itemnum, status):
        r = self.call("POST", f"/maximo/api/os/mxapiitem/{itemnum}", params={"lean": 1}, json={"status": status},
                      headers={"x-method-override": "PATCH", "patchtype": "MERGE", "Content-Type": "application/json"})
        return r.json() if r.content else {}

    def find_invuse(self, description):
        rows = self.query("mxapiinvuse", where=f'description="{description}"', page_size=5)
        return rows[0] if rows else None

    def inventory_row(self, site, storeroom, item):
        rows = self.query("mxapiinventory", where=f'siteid="{site}" and location="{storeroom}" and itemnum="{item}"', page_size=5)
        return rows[0] if rows else None

    def health(self):
        t0 = time.time()
        try:
            self.query("mxapiitem", page_size=1)
            return {"healthy": True, "latency_ms": int((time.time() - t0) * 1000), "detail": "mxapiitem readable with the API key"}
        except Exception as e:  # noqa: BLE001
            return {"healthy": False, "latency_ms": int((time.time() - t0) * 1000), "detail": str(e)[:200]}
