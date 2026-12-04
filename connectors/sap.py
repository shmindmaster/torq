"""SAP S/4HANA adapters over the existing clients (agent/clients.py Sap, agent/sap_real.py SapReal), which they wrap without changing.

  SapODataConnector   OData v2 material stock and material documents (311 and 309 postings, cancellation)
  SapRfcConnector     SOAP RFC / BAPI: stock transport order (UB), outbound delivery, goods issue 641, goods receipt 101, requisition

Errors keep SAP's own vocabulary: a BAPI RETURN row gives message class (ID) and number; an OData failure gives class ODATA and the HTTP status."""
import base64
import re

from agent.clients import STOCK_SVC, SapError
from agent.sap_real import SapReal

from .base import RETRYABLE_HTTP, Connector, ConnectorError, Operation, network_error

HTTP_STATUS = re.compile(r"HTTP (\d{3})")


def _basic(cfg):
    return "Basic " + base64.b64encode(f"{cfg.sap_user}:{cfg.sap_password}".encode()).decode()


class _SapConnector(Connector):
    system = "SAP"
    auth_mode = "basic"

    def __init__(self, client):
        self.client = client
        super().__init__()

    def translate(self, exc):
        net = network_error(self.system, exc)
        if net:
            return net
        if isinstance(exc, SapError):
            rows = [r for r in (exc.messages or []) if r.get("TYPE") in ("E", "A")] or list(exc.messages or [])
            if rows:  # a BAPIRET2 row: ID is the message class, NUMBER the message number
                r = rows[0]
                return ConnectorError("SAP", r.get("ID") or "BAPI", r.get("NUMBER") or "000", r.get("MESSAGE") or str(exc), retryable=False)
            m = HTTP_STATUS.search(str(exc))
            if m:
                status = int(m.group(1))
                return ConnectorError("SAP", "ODATA", str(status), re.sub(r"^.*?HTTP \d{3}:?\s*", "", str(exc)) or str(exc), retryable=status in RETRYABLE_HTTP, status=status)
            return ConnectorError("SAP", "SOAP", "FAULT", str(exc)[:300])
        return super().translate(exc)

    def _auth_header(self):
        return {"Authorization": _basic(self.client.cfg), "sap-client": self.client.cfg.sap_client}

    def _probe(self):
        h = self.client.health()
        if not h["healthy"]:
            raise self.translate(SapError(h["detail"]))
        return h["detail"]

    def _check(self, rep, fm):
        if rep.errors:
            raise SapError(f"{fm} failed: {rep.message()}", rep.returns)
        return rep


class SapODataConnector(_SapConnector):
    name = "sap_odata"
    description = "SAP S/4HANA OData v2: material stock and material documents (movements 311, 309, cancellation)"

    def operations(self):
        mat = "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV"
        post_sample = lambda mvt, extra="": lambda: {  # noqa: E731
            "request": {"method": "POST", "path": f"{mat}/A_MaterialDocumentHeader", "headers": {**self._auth_header(), "X-CSRF-Token": "csrf-token-sample-9f3a", "Content-Type": "application/json"},
                        "body": {"GoodsMovementCode": "04", "ReferenceDocument": "A1B2C3D4E5F6", "to_MaterialDocumentItem": {"results": [{"Material": "BLT-B68", "Plant": "1710", "StorageLocation": "171A", "GoodsMovementType": mvt, **({"IssgOrRcvgMaterial": "BLT-A42"} if extra else {"IssuingOrReceivingStorageLoc": "171B"}), "QuantityInEntryUnit": "2", "EntryUnit": "EA"}]}}},
            "response": {"status": 201, "body": {"d": {"MaterialDocument": "4900000001", "MaterialDocumentYear": "2026"}}}}
        return [
            Operation("stock", "reads", "Unrestricted stock of a material by plant and storage location (A_MatlStkInAcctMod)", self._stock,
                      params={"material": "SAP material number", "plant": "plant (optional)", "sloc": "storage location (optional)"}, required=("material",), example={"material": "BLT-B68", "plant": "1710", "sloc": "171A"},
                      sample=lambda: {"request": {"method": "GET", "path": "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod", "params": {"$filter": "Material eq 'BLT-B68' and Plant eq '1710'", "$format": "json"}, "headers": self._auth_header()},
                                      "response": {"status": 200, "body": {"d": {"results": [{"Material": "BLT-B68", "Plant": "1710", "StorageLocation": "171A", "InventoryStockType": "01", "MatlWrhsStkQtyInMatBaseUnit": "14.000"}]}}}}),
            Operation("material_document_by_reference", "reads", "Find a material document by its ReferenceDocument (the idempotency key) and year", self._by_reference,
                      params={"reference": "ReferenceDocument (XBLNR)", "year": "document year"}, required=("reference", "year"), example={"reference": "A1B2C3D4E5F6", "year": "2026"},
                      sample=lambda: {"request": {"method": "GET", "path": f"{mat}/A_MaterialDocumentHeader", "params": {"$filter": "ReferenceDocument eq 'A1B2C3D4E5F6' and MaterialDocumentYear eq '2026'"}, "headers": self._auth_header()},
                                      "response": {"status": 200, "body": {"d": {"results": [{"MaterialDocument": "4900000001", "MaterialDocumentYear": "2026", "ReferenceDocument": "A1B2C3D4E5F6"}]}}}}),
            Operation("post_transfer_311", "writes", "Post a storage-location transfer 311 (GoodsMovementCode 04), idempotent on ReferenceDocument", self._post_311,
                      params={"material": "material", "plant": "plant", "from_sloc": "issuing storage location", "to_sloc": "receiving storage location", "qty": "quantity", "uom": "unit",
                              "reference": "ReferenceDocument (XBLNR)", "text": "header text (25 chars)"}, required=("material", "plant", "from_sloc", "to_sloc", "qty", "uom", "reference"),
                      reversal="cancel_material_document", sample=post_sample("311")),
            Operation("post_merge_309", "writes", "Post a material-to-material transfer 309 for a governed duplicate merge", self._post_309,
                      params={"material": "duplicate material", "receiving_material": "surviving material", "plant": "plant", "sloc": "storage location", "qty": "quantity", "uom": "unit",
                              "reference": "ReferenceDocument (XBLNR)", "text": "header text"}, required=("material", "receiving_material", "plant", "sloc", "qty", "uom", "reference"),
                      reversal="cancel_material_document", sample=post_sample("309", "move_mat")),
            Operation("cancel_material_document", "reversals", "Cancel a material document (311 becomes 312, 309 becomes 310)", self._cancel,
                      params={"material_document": "document number", "year": "document year"}, required=("material_document", "year"), reverses=("post_transfer_311", "post_merge_309"),
                      sample=lambda: {"request": {"method": "POST", "path": f"{mat}/Cancel", "params": {"MaterialDocument": "'4900000001'", "MaterialDocumentYear": "'2026'"}, "headers": {**self._auth_header(), "X-CSRF-Token": "csrf-token-sample-9f3a"}},
                                      "response": {"status": 200, "body": {"d": {"MaterialDocument": "4900000002", "MaterialDocumentYear": "2026"}}}}),
        ]

    def _probe(self):
        if not isinstance(self.client, SapReal):  # the real adapter has no OData services; it probes over RFC_READ_TABLE through health()
            self.client.fetch_csrf(STOCK_SVC)
            return "stock service reachable, CSRF token issued"
        return super()._probe()

    def _stock(self, material, plant=None, sloc=None):
        rows = self.client.stock(material, plant, sloc)
        return {"rows": rows, "unrestricted_qty": sum(float(r["MatlWrhsStkQtyInMatBaseUnit"]) for r in rows)}

    def _by_reference(self, reference, year):
        doc = self.client.matdoc_by_ref(reference, year)
        return {"found": doc is not None, "document": doc}

    def _post(self, mvt, material, plant, sloc, qty, uom, reference, text, testrun=False, **kw):
        extra = {"testrun": True} if testrun else {}
        num, year = self.client.post_matdoc("04", mvt, material, plant, sloc, float(qty), uom, reference, text or "", **kw, **extra)
        return {"material_document": num, "year": year}

    def _post_311(self, material, plant, from_sloc, to_sloc, qty, uom, reference, text="", testrun=False):
        return self._post("311", material, plant, from_sloc, qty, uom, reference, text, testrun, to_sloc=to_sloc)

    def _post_309(self, material, receiving_material, plant, sloc, qty, uom, reference, text="merge", testrun=False):
        return self._post("309", material, plant, sloc, qty, uom, reference, text, testrun, to_plant=plant, to_sloc=sloc, move_mat=receiving_material)

    def _cancel(self, material_document, year):
        num, yr = self.client.cancel_matdoc(material_document, year)
        return {"material_document": num, "year": yr}


class SapRfcConnector(_SapConnector):
    name = "sap_rfc"
    description = "SAP S/4HANA SOAP RFC / BAPI: stock transport order UB, delivery, goods issue 641, goods receipt 101, requisition"

    def operations(self):
        def soap(fm, body, response):
            return lambda: {"request": {"method": "POST", "path": "/sap/bc/soap/rfc", "headers": {**self._auth_header(), "Content-Type": "text/xml; charset=utf-8"}, "body": {fm: body}},
                            "response": {"status": 200, "body": response}}
        ok = {"RETURN": [{"TYPE": "S", "ID": "06", "NUMBER": "017", "MESSAGE": "Purchase order created"}]}
        return [
            Operation("po_detail", "reads", "Read a purchase order or STO (BAPI_PO_GETDETAIL)", self._po_detail, params={"purchase_order": "PO number"}, required=("purchase_order",), example={"purchase_order": "4500000000"},
                      sample=soap("BAPI_PO_GETDETAIL", {"PURCHASEORDER": "4500000017"}, {"POHEADER": {"PO_NUMBER": "4500000017", "DOC_TYPE": "UB"}, "RETURN": []})),
            Operation("create_sto_po", "writes", "Create the UB stock transport order (BAPI_PO_CREATE1 + commit + GETDETAIL proof)", self._create_sto,
                      params={"material": "material", "qty": "quantity", "receiving_plant": "receiving plant", "receiving_sloc": "receiving storage location", "supplying_plant": "supplying plant",
                              "reference": "REF_1 idempotency key", "due": "delivery date", "supplying_sloc": "supplying storage location (real adapter)"},
                      required=("material", "qty", "receiving_plant", "receiving_sloc", "supplying_plant", "reference", "due"), reversal="delete_po_item",
                      sample=soap("BAPI_PO_CREATE1", {"POHEADER": {"DOC_TYPE": "UB", "REF_1": "A1B2C3D4E5F6"}, "POITEM": [{"PO_ITEM": "00010", "MATERIAL": "BLT-B68", "PLANT": "1720", "SUPPL_PLNT": "1710", "QUANTITY": "1"}]}, {"EXPPURCHASEORDER": "4500000017", **ok})),
            Operation("create_outbound_delivery", "writes", "Create the outbound delivery for the STO (BAPI_OUTB_DELIVERY_CREATE_STO)", self._delivery,
                      params={"purchase_order": "STO number", "item": "PO item", "qty": "quantity", "ship_point": "shipping point", "due": "due date", "sloc": "storage location hint"},
                      required=("purchase_order", "qty", "ship_point", "due"), reversal="manual: delete the unused outbound delivery in VL02N; it has no stock effect before goods issue",
                      sample=soap("BAPI_OUTB_DELIVERY_CREATE_STO", {"SHIP_POINT": "1710", "STO_ITEM": [{"REF_DOC": "4500000017", "REF_ITEM": "00010", "DLV_QTY": "1"}]}, {"DELIVERY": "0080000012"})),
            Operation("post_goods_issue_641", "writes", "Post goods issue 641 for the delivery (WS_DELIVERY_UPDATE_2)", self._gi, params={"delivery": "delivery number"}, required=("delivery",),
                      reversal="reverse_goods_issue_642", sample=soap("WS_DELIVERY_UPDATE_2", {"VBKOK_WA": {"VBELN_VL": "0080000012", "WABUC": "X"}}, {"MATERIALDOCUMENT": "4900000003", "MATDOCUMENTYEAR": "2026"})),
            Operation("post_goods_receipt_101", "writes", "Post goods receipt 101 against the STO (BAPI_GOODSMVT_CREATE, GM_CODE 01)", self._gr,
                      params={"material": "material", "plant": "receiving plant", "sloc": "receiving storage location", "qty": "quantity", "uom": "unit", "purchase_order": "STO number",
                              "po_item": "PO item", "reference": "reference"}, required=("material", "plant", "sloc", "qty", "uom", "purchase_order", "reference"), reversal="cancel_goods_receipt",
                      sample=soap("BAPI_GOODSMVT_CREATE", {"GOODSMVT_CODE": {"GM_CODE": "01"}, "GOODSMVT_ITEM": [{"MOVE_TYPE": "101", "PO_NUMBER": "4500000017"}]}, {"MATERIALDOCUMENT": "4900000004", "MATDOCUMENTYEAR": "2026"})),
            Operation("create_requisition", "writes", "Create a purchase requisition (BAPI_REQUISITION_CREATE); SAP is the procurement system of record", self._requisition,
                      params={"material": "material", "plant": "plant", "sloc": "storage location", "qty": "quantity", "uom": "unit", "due": "delivery date"},
                      required=("material", "plant", "sloc", "qty", "uom", "due"), reversal="manual: close or delete the requisition in ME52N before it becomes a purchase order",
                      sample=soap("BAPI_REQUISITION_CREATE", {"REQUISITION_ITEMS": [{"MATERIAL": "BLT-B68", "PLANT": "1710", "QUANTITY": "3"}]}, {"NUMBER": "0010000045"})),
            Operation("delete_po_item", "reversals", "Set the deletion indicator on the STO item (BAPI_PO_CHANGE) and commit", self._po_delete, params={"purchase_order": "PO number", "item": "PO item"},
                      required=("purchase_order",), reverses="create_sto_po", sample=soap("BAPI_PO_CHANGE", {"PURCHASEORDER": "4500000017", "POITEM": [{"PO_ITEM": "00010", "DELETE_IND": "L"}]}, {"RETURN": []})),
            Operation("reverse_goods_issue_642", "reversals", "Reverse the goods issue (WS_REVERSE_GOODS_ISSUE, movement 642)", self._gi_reverse,
                      params={"delivery": "delivery number", "material_document": "641 document", "year": "document year"}, required=("delivery", "material_document", "year"), reverses="post_goods_issue_641",
                      sample=soap("WS_REVERSE_GOODS_ISSUE", {"VBELN": "0080000012", "MBLNR": "4900000003", "MJAHR": "2026"}, {"MATERIALDOCUMENT": "4900000005", "MATDOCUMENTYEAR": "2026"})),
            Operation("cancel_goods_receipt", "reversals", "Cancel the goods receipt (BAPI_GOODSMVT_CANCEL, movement 102)", self._gr_cancel,
                      params={"material_document": "101 document", "year": "document year"}, required=("material_document", "year"), reverses="post_goods_receipt_101",
                      sample=soap("BAPI_GOODSMVT_CANCEL", {"MATERIALDOCUMENT": "4900000004", "MATDOCUMENTYEAR": "2026"}, {"MATERIALDOCUMENT": "4900000006", "MATDOCUMENTYEAR": "2026"})),
        ]

    def _po_detail(self, purchase_order):
        rep = self._check(self.client.soap("BAPI_PO_GETDETAIL", {"PURCHASEORDER": purchase_order}), "BAPI_PO_GETDETAIL")
        header = rep.root.find(".//POHEADER")
        return {"found": header is not None, "header": {c.tag: (c.text or "") for c in header} if header is not None else {}}

    def _create_sto(self, material, qty, receiving_plant, receiving_sloc, supplying_plant, reference, due, supplying_sloc=None):
        po = self.client.sto_create(material, float(qty), receiving_plant, receiving_sloc, supplying_plant, reference, due, supp_sloc=supplying_sloc)
        return {"purchase_order": po}

    def _delivery(self, purchase_order, qty, ship_point, due, item="00010", sloc=""):
        return {"delivery": self.client.delivery_create(purchase_order, item, float(qty), ship_point, due, sloc)}

    def _gi(self, delivery):
        num, year = self.client.post_goods_issue(delivery)
        return {"material_document": num, "year": year}

    def _gr(self, material, plant, sloc, qty, uom, purchase_order, reference, po_item="00010"):
        num, year = self.client.goods_movement("01", "101", material, plant, sloc, float(qty), uom, purchase_order, po_item, reference)
        return {"material_document": num, "year": year}

    def _requisition(self, material, plant, sloc, qty, uom, due):
        return {"requisition": self.client.requisition_create(material, plant, sloc, float(qty), uom, due)}

    def _po_delete(self, purchase_order, item="00010"):
        self.client.po_delete(purchase_order, item)
        return {"deleted": True, "purchase_order": purchase_order}

    def _gi_reverse(self, delivery, material_document, year):
        num, yr = self.client.reverse_goods_issue(delivery, material_document, year)
        return {"material_document": num, "year": yr}

    def _gr_cancel(self, material_document, year):
        num, yr = self.client.cancel_goods_movement(material_document, year)
        return {"material_document": num, "year": yr}
