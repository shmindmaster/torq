"""Real SAP S/4HANA adapter (SAP_MODE=real). Same interface as clients.Sap, but everything goes over the SOAP RFC endpoint
/sap/bc/soap/rfc, because the OData API_* services are not registered on the lab appliance.

Session finding (live, 2 Dec 2026): /sap/bc/soap/rfc is STATELESS. `sap-sessioncmd=open/close` + the SAP_SESSIONID cookie do not keep
the ABAP session between HTTP calls (no sap-contextid is issued), so BAPI_GOODSMVT_CREATE followed by BAPI_TRANSACTION_COMMIT in a
second request commits nothing. The working pattern is a same-LUW wrapper: tiny remote-enabled function modules in function group
ZST_LAB (installed by `python -I agent/sap_wrappers.py install`) that call the BAPI and BAPI_TRANSACTION_COMMIT (or ROLLBACK on error)
in one request. Delivery goods issue uses WS_DELIVERY_UPDATE_2 with COMMIT = X, which commits inside the function module.

Reads use RFC_READ_TABLE (MARD, MKPF, MSEG, EKKO, EKPO, LIKP, LIPS). The posting date is cfg.posting_date (lab default 2026-04-30: only
MM periods 2026/03 and 2026/04 are open on the appliance)."""
import re

from .clients import Reply, Sap, SapError

WRAP_GM = "Z_ST_GOODSMVT"
WRAP_GM_CANCEL = "Z_ST_GOODSMVT_CANCEL"
WRAP_PO = "Z_ST_PO_CREATE"
WRAP_DLV = "Z_ST_DLV_STO"
WRAP_PGI = "Z_ST_DLV_PGI"
WRAP_PR = "Z_ST_PR_CREATE"


def _d(d):
    return str(d)


class SapReal(Sap):
    # ------------------------------------------------------------------ plumbing
    def __init__(self, cfg, audit):
        super().__init__(cfg, audit)
        self.s.params = {"sap-client": cfg.sap_client}

    def _rows(self, table, fields, where=None, rowcount=500):
        opts = ""
        if where:  # RFC_READ_TABLE OPTIONS lines are 72 characters wide: split on spaces
            lines, cur = [], ""
            for w in where.split(" "):
                if len(cur) + len(w) + 1 > 70:
                    lines.append(cur)
                    cur = w
                else:
                    cur = (cur + " " + w).strip()
            lines.append(cur)
            opts = "".join(f"<item><TEXT>{l}</TEXT></item>" for l in lines)
        rep = self._read_table_raw(table, fields, opts, rowcount)
        return [dict(zip(fields, [x.strip() for x in (wa.text or "").split("|")])) for wa in rep.root.findall(".//DATA/item/WA")]

    def _read_table_raw(self, table, fields, opts_xml, rowcount):
        from .clients import RFC_NS, SOAP_RFC
        import xml.etree.ElementTree as ET
        f = "".join(f"<item><FIELDNAME>{x}</FIELDNAME></item>" for x in fields)
        xml = ('<?xml version="1.0"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body>'
               f'<urn:RFC_READ_TABLE xmlns:urn="{RFC_NS}"><QUERY_TABLE>{table}</QUERY_TABLE><DELIMITER>|</DELIMITER><ROWCOUNT>{rowcount}</ROWCOUNT>'
               f'<FIELDS>{f}</FIELDS><OPTIONS>{opts_xml}</OPTIONS><DATA/></urn:RFC_READ_TABLE></soapenv:Body></soapenv:Envelope>')
        r = self.call("POST", SOAP_RFC, data=xml.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": ""})
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            raise SapError(f"RFC_READ_TABLE {table} -> HTTP {r.status_code}, non-XML reply: {r.text[:200]}")
        for el in root.iter():
            el.tag = el.tag.split("}")[-1]
        if "TABLE_WITHOUT_DATA" in r.text or "NO_DATA" in r.text:  # RFC_READ_TABLE raises this exception when the filter matches no row
            return Reply(ET.fromstring("<EMPTY/>"))
        if r.status_code >= 400 or root.find(".//Fault") is not None:
            raise SapError(f"RFC_READ_TABLE {table} -> HTTP {r.status_code}: {(root.findtext('.//faultstring') or r.text)[:300]}")
        return Reply(root)

    @staticmethod
    def _num(s):
        return float((s or "0").replace(",", "").strip() or 0)

    def _wrapper(self, fm, params, label):
        try:
            rep = self.soap(fm, params)
        except SapError as e:
            if "not found" in str(e):
                raise SapError(f"{fm} is not installed on the SAP system. Run: python -I agent/sap_wrappers.py install  ({e})")
            raise
        if rep.errors:
            raise SapError(f"{label} failed: {rep.message()}", rep.returns)
        return rep

    # ------------------------------------------------------------------ reads
    def fetch_csrf(self, svc=None):
        """No OData in real mode. Dry-run 'write path proven' is a TESTRUN of the 311 wrapper elsewhere; here: prove the RFC channel."""
        self.soap("RFC_SYSTEM_INFO", {})
        return "rfc"

    def stock(self, material=None, plant=None, sloc=None):
        w = " AND ".join(f"{col} = '{v}'" for col, v in (("MATNR", material), ("WERKS", plant), ("LGORT", sloc)) if v)
        rows = self._rows("MARD", ["MATNR", "WERKS", "LGORT", "LABST"], w or None, 2000)
        return [{"Material": r["MATNR"], "Plant": r["WERKS"], "StorageLocation": r["LGORT"], "InventoryStockType": "01",
                 "MatlWrhsStkQtyInMatBaseUnit": str(self._num(r["LABST"]))} for r in rows]

    def matdoc_by_ref(self, ref, year):
        rows = self._rows("MKPF", ["MBLNR", "MJAHR", "XBLNR"], f"XBLNR = '{ref[:16]}' AND MJAHR = '{year}'", 5)
        return {"MaterialDocument": rows[0]["MBLNR"], "MaterialDocumentYear": rows[0]["MJAHR"]} if rows else None

    def matdoc_items(self, num, year):
        rows = self._rows("MSEG", ["MBLNR", "MJAHR", "ZEILE", "BWART", "MATNR", "WERKS", "LGORT", "UMWRK", "UMLGO", "MENGE", "EBELN", "VBELN_IM", "SMBLN"],
                          f"MBLNR = '{num}' AND MJAHR = '{year}'", 50)
        return rows

    def po_detail(self, po):
        h = self._rows("EKKO", ["EBELN", "BSART", "RESWK", "EKORG", "BEDAT"], f"EBELN = '{po}'", 1)
        i = self._rows("EKPO", ["EBELN", "EBELP", "MATNR", "WERKS", "LGORT", "MENGE", "MEINS", "RESLO", "LOEKZ"], f"EBELN = '{po}'", 50)
        return {"header": h[0] if h else None, "items": i}

    def delivery_detail(self, dl):
        h = self._rows("LIKP", ["VBELN", "VSTEL", "LFART", "WADAT_IST", "WBSTK"], f"VBELN = '{dl}'", 1)
        i = self._rows("LIPS", ["VBELN", "POSNR", "MATNR", "WERKS", "LGORT", "LFIMG", "VRKME", "VGBEL", "VGPOS"], f"VBELN = '{dl}'", 50)
        return {"header": h[0] if h else None, "items": i}

    # ------------------------------------------------------------------ goods movements
    def _gm_header(self, ref, text):
        d = self.cfg.posting_date
        return {"PSTNG_DATE": _d(d), "DOC_DATE": _d(d), "REF_DOC_NO": ref[:16], "HEADER_TXT": text[:25]}

    def post_matdoc(self, code, mvt, material, plant, sloc, qty, uom, ref, text, to_plant=None, to_sloc=None, testrun=False, move_mat=None):
        """move_mat: receiving material of a 309 (BAPI item field MOVE_MAT; the wrapper passes the whole item table, so no ABAP change is needed)."""
        item = {"MATERIAL": material, "PLANT": plant, "STGE_LOC": sloc, "MOVE_TYPE": mvt, "ENTRY_QNT": f"{qty:g}", "ENTRY_UOM": uom}
        if move_mat:
            item["MOVE_MAT"] = move_mat
        if to_plant or to_sloc:
            item["MOVE_PLANT"], item["MOVE_STLOC"] = to_plant or plant, to_sloc or sloc
        p = {"GOODSMVT_HEADER": self._gm_header(ref, text), "GOODSMVT_CODE": {"GM_CODE": code}, "GOODSMVT_ITEM": [item], "RETURN": []}
        if testrun:
            p["TESTRUN"] = "X"
        rep = self._wrapper(WRAP_GM, p, "BAPI_GOODSMVT_CREATE")
        if testrun:
            return "TESTRUN", str(self.cfg.posting_date.year)
        num, year = rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR")
        if not num:
            raise SapError("BAPI_GOODSMVT_CREATE returned no material document: " + rep.message())
        return num, year

    def goods_movement(self, code, mvt, material, plant, sloc, qty, uom, po, po_item, ref, to_plant="", to_sloc=""):
        it = {"MATERIAL": material, "PLANT": plant, "STGE_LOC": sloc, "MOVE_TYPE": mvt, "ENTRY_QNT": f"{qty:g}", "ENTRY_UOM": uom,
              "PO_NUMBER": po, "PO_ITEM": po_item}
        if mvt in ("101", "102"):
            it["MVT_IND"] = "B"
        if to_plant:
            it["MOVE_PLANT"], it["MOVE_STLOC"] = to_plant, to_sloc
        p = {"GOODSMVT_HEADER": self._gm_header(ref, f"STO {po}"), "GOODSMVT_CODE": {"GM_CODE": code}, "GOODSMVT_ITEM": [it], "RETURN": []}
        rep = self._wrapper(WRAP_GM, p, "BAPI_GOODSMVT_CREATE")
        num, year = rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR")
        if not num:
            raise SapError("BAPI_GOODSMVT_CREATE returned no material document: " + rep.message())
        return num, year

    def cancel_matdoc(self, num, year):
        rep = self._wrapper(WRAP_GM_CANCEL, {"MATERIALDOCUMENT": num, "MATDOCUMENTYEAR": year, "GOODSMVT_PSTNG_DATE": _d(self.cfg.posting_date), "RETURN": []},
                            "BAPI_GOODSMVT_CANCEL")
        n, y = rep.text("REV_MATERIALDOCUMENT"), rep.text("REV_MATDOCUMENTYEAR")
        if not n:
            raise SapError("BAPI_GOODSMVT_CANCEL returned no reversal document: " + rep.message())
        return n, y

    cancel_goods_movement = cancel_matdoc

    def reverse_goods_issue(self, delivery, num, year):
        """641 posted from a delivery: BAPI_GOODSMVT_CANCEL refuses delivery-linked documents, so reverse through the delivery (VL09 logic)."""
        rep = self.soap("WS_REVERSE_GOODS_ISSUE", {"I_VBELN": delivery, "I_BUDAT": _d(self.cfg.posting_date), "I_MBLNR": num, "I_MJAHR": year})
        if rep.errors:
            raise SapError("WS_REVERSE_GOODS_ISSUE failed: " + rep.message())
        return rep.text("E_MBLNR") or rep.text("MATERIALDOCUMENT"), rep.text("E_MJAHR") or rep.text("MATDOCUMENTYEAR")

    # ------------------------------------------------------------------ STO
    def sto_params(self, material, qty, recv_plant, recv_sloc, supp_plant, ref, due, supp_sloc=None):
        c = self.cfg
        q = f"{qty:g}"
        hdr = {"COMP_CODE": c.mapping["company_code"], "DOC_TYPE": "UB", "PURCH_ORG": c.mapping["purch_org"], "PUR_GROUP": c.mapping["pur_group"],
               "DOC_DATE": _d(c.posting_date), "SUPPL_PLNT": supp_plant}
        item = {"PO_ITEM": "00010", "MATERIAL": material, "PLANT": recv_plant, "STGE_LOC": recv_sloc, "QUANTITY": q, "SUPPL_PLNT": supp_plant}
        itemx = {"PO_ITEM": "00010", "PO_ITEMX": "X", "MATERIAL": "X", "PLANT": "X", "STGE_LOC": "X", "QUANTITY": "X", "SUPPL_PLNT": "X"}
        if supp_sloc:  # issuing storage location, so the delivery picks from the intended sloc
            item["SUPPL_STLOC"], itemx["SUPPL_STLOC"] = supp_sloc, "X"
        return {"POHEADER": hdr, "POHEADERX": {k: "X" for k in hdr}, "POITEM": [item], "POITEMX": [itemx],
                "POSCHEDULE": [{"PO_ITEM": "00010", "SCHED_LINE": "0001", "DELIVERY_DATE": _d(due), "QUANTITY": q}],
                "POSCHEDULEX": [{"PO_ITEM": "00010", "SCHED_LINE": "0001", "PO_ITEMX": "X", "SCHED_LINEX": "X", "DELIVERY_DATE": "X", "QUANTITY": "X"}],
                "RETURN": []}

    def sto_test(self, *a, **kw):
        rep = self.soap(WRAP_PO, {**self.sto_params(*a, **kw), "TESTRUN": "X"})
        return {"errors": rep.errors, "message": rep.message()}

    def sto_create(self, *a, **kw):
        rep = self._wrapper(WRAP_PO, self.sto_params(*a, **kw), "BAPI_PO_CREATE1")
        po = rep.text("EXPPURCHASEORDER")
        if not po:
            raise SapError("BAPI_PO_CREATE1 returned no PO number: " + rep.message())
        if not self.po_detail(po)["header"]:
            raise SapError(f"PO {po} not found in EKKO after create")
        return po

    def po_delete(self, po, item="00010"):
        rep = self.soap("BAPI_PO_CHANGE", {"PURCHASEORDER": po, "POITEM": [{"PO_ITEM": item, "DELETE_IND": "L"}],
                                           "POITEMX": [{"PO_ITEM": item, "PO_ITEMX": "X", "DELETE_IND": "X"}], "RETURN": []})
        if rep.errors:
            raise SapError("BAPI_PO_CHANGE failed: " + rep.message())
        # BAPI_PO_CHANGE needs a commit in the same LUW; the stateless endpoint cannot give that, so use the delete wrapper if present
        raise SapError("PO deletion over stateless SOAP needs a same-LUW wrapper; delete PO %s in ME22N" % po)

    def delivery_create(self, po, item, qty, ship_point, due, sloc_hint=""):
        poi = [i for i in self.po_detail(po)["items"] if i["EBELP"] == item]
        if not poi:
            raise SapError(f"STO {po} item {item} not found")
        # the STO schedule line date is recalculated by SAP (planned delivery time from today's real date), and the delivery
        # due-date selection must reach it, otherwise: VR 420 "No work list selected"
        eket = self._rows("EKET", ["EINDT"], f"EBELN = '{po}' AND EBELP = '{item}'", 5)
        if eket and eket[0]["EINDT"] > due.strftime("%Y%m%d"):
            due = eket[0]["EINDT"][:4] + "-" + eket[0]["EINDT"][4:6] + "-" + eket[0]["EINDT"][6:]
        row = {"REF_DOC": po, "REF_ITEM": item.zfill(6), "DLV_QTY": f"{qty:g}", "SALES_UNIT": poi[0]["MEINS"]}
        rep = self._wrapper(WRAP_DLV, {"SHIP_POINT": ship_point, "DUE_DATE": _d(due), "STOCK_TRANS_ITEMS": [row], "RETURN": []},
                            "BAPI_OUTB_DELIVERY_CREATE_STO")
        d = rep.text("DELIVERY")
        if not d:
            raise SapError("No delivery number returned: " + rep.message())
        return d

    def post_goods_issue(self, delivery):
        """WS_DELIVERY_UPDATE_2 rejects remote calls (SAP note 2295840: 'Incompatible Call Rejected'), so Z_ST_DLV_PGI calls it locally,
        with picked quantity = delivery quantity and goods issue date = posting date, and commits in the same LUW."""
        rep = self.soap(WRAP_PGI, {"DELIVERY": delivery, "GI_DATE": _d(self.cfg.posting_date), "RETURN": []})
        if rep.text("ERROR") == "X" or rep.errors:
            raise SapError("Goods issue (WS_DELIVERY_UPDATE_2) failed: " + (rep.message() or "see delivery log"), rep.returns)
        rows = self._rows("MSEG", ["MBLNR", "MJAHR", "BWART"], f"VBELN_IM = '{delivery}' AND BWART = '641'", 5)
        if not rows:
            raise SapError(f"Goods issue for delivery {delivery} not found after posting")
        return rows[0]["MBLNR"], rows[0]["MJAHR"]

    def requisition_create(self, material, plant, sloc, qty, uom, due):
        rep = self._wrapper(WRAP_PR, {"MATERIAL": material, "PLANT": plant, "SLOC": sloc, "QUANTITY": f"{qty:g}", "UNIT": uom or "EA",
                                      "DELIV_DATE": _d(due), "PUR_GROUP": "001", "SHORT_TEXT": "", "RETURN": []}, "BAPI_PR_CREATE")
        num = rep.text("NUMBER")
        if not num:
            raise SapError("BAPI_PR_CREATE returned no requisition number: " + rep.message())
        return num

    def health(self):
        import time
        t0 = time.time()
        try:
            n = len(self._rows("T001W", ["WERKS"], "WERKS LIKE '17%'", 5))
            return {"healthy": True, "latency_ms": int((time.time() - t0) * 1000), "detail": f"SOAP RFC reachable, {n} plants read (RFC_READ_TABLE)"}
        except Exception as e:  # noqa: BLE001
            return {"healthy": False, "latency_ms": int((time.time() - t0) * 1000), "detail": str(e)[:200]}
