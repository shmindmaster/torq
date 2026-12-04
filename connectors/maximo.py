"""IBM Maximo Manage REST adapter over the existing client (agent/clients.py Maximo), which it wraps without changing.

Errors keep Maximo's vocabulary: reasonCode BMXAA4195E becomes message class BMXAA, number 4195E, with the HTTP status."""
import re

from agent.clients import MaximoError

from .base import RETRYABLE_HTTP, Connector, ConnectorError, Operation, network_error

REASON = re.compile(r"^([A-Za-z]+)(\d+[A-Za-z]?)$")
OS = "/maximo/api/os"


class MaximoRestConnector(Connector):
    name = "maximo_rest"
    system = "MAXIMO"
    auth_mode = "apikey"
    description = "IBM Maximo Manage REST (MAS): items, inventory, work orders, INVUSE transfers, balance adjustments"

    def __init__(self, client):
        self.client = client
        super().__init__()

    def translate(self, exc):
        net = network_error(self.system, exc)
        if net:
            return net
        if isinstance(exc, MaximoError):
            m = REASON.match(exc.code or "")
            cls, num = (m.group(1), m.group(2)) if m else ("MAXIMO", exc.code or str(exc.status))
            return ConnectorError("MAXIMO", cls, num, exc.msg or str(exc), retryable=exc.status in RETRYABLE_HTTP, status=exc.status)
        return super().translate(exc)

    def _headers(self):
        return {"apikey": self.client.cfg.maximo_apikey, "Accept": "application/json"}

    def operations(self):
        invuse = {"description": "STO-AGENT A1B2C3D4E5F61", "siteid": "BEDFORD", "usetype": "TRANSFER", "fromstoreloc": "CENTRAL",
                  "invuseline": [{"itemnum": "BLT-B68", "quantity": 1, "fromstoreloc": "CENTRAL", "tostoreloc": "SATELLITE", "tositeid": "BEDFORD"}]}
        patch = {"x-method-override": "PATCH", "patchtype": "MERGE", "Content-Type": "application/json"}

        def req(method, path, body=None, params=None, extra=None):
            return {"method": method, "path": path, **({"params": params} if params else {}), "headers": {**self._headers(), **(extra or {})}, **({"body": body} if body is not None else {})}
        return [
            Operation("query_records", "reads", "Query any object structure with oslc.where and oslc.select", self._query,
                      params={"object_structure": "e.g. mxapiitem", "where": "oslc.where (optional)", "select": "oslc.select (optional)", "page_size": "max rows returned (default 50)"}, required=("object_structure",),
                      example={"object_structure": "mxapiitem", "where": 'itemnum="BLT-B68"'},
                      sample=lambda: {"request": req("GET", f"{OS}/mxapiitem", params={"lean": 1, "oslc.where": 'itemnum="BLT-B68"', "oslc.pageSize": 50}), "response": {"status": 200, "body": {"member": [{"itemnum": "BLT-B68", "status": "ACTIVE"}]}}}),
            Operation("work_order_materials", "reads", "Reserved material lines of a work order (mxapiwodetail wpmaterial)", self._wo_materials, params={"wonum": "work order number"}, required=("wonum",), example={"wonum": "WO-10231"},
                      sample=lambda: {"request": req("GET", f"{OS}/mxapiwodetail", params={"lean": 1, "oslc.where": 'wonum="WO-10231"'}),
                                      "response": {"status": 200, "body": {"member": [{"wonum": "WO-10231", "status": "APPR", "wpmaterial": [{"itemnum": "BRG-6205", "location": "SATELLITE", "itemqty": 4}]}]}}}),
            Operation("inventory_balance", "reads", "Inventory record of an item in one storeroom", self._inventory, params={"site": "site", "storeroom": "storeroom", "item": "item number"},
                      required=("site", "storeroom", "item"), example={"site": "BEDFORD", "storeroom": "CENTRAL", "item": "BLT-B68"}, sample=lambda: {"request": req("GET", f"{OS}/mxapiinventory", params={"lean": 1, "oslc.where": 'siteid="BEDFORD" and location="CENTRAL" and itemnum="BLT-B68"'}),
                                                                             "response": {"status": 200, "body": {"member": [{"itemnum": "BLT-B68", "location": "CENTRAL", "curbaltotal": 14}]}}}),
            Operation("find_invuse", "reads", "Find an INVUSE record by description (the idempotency key)", self._find_invuse, params={"description": "description to match"}, required=("description",), example={"description": "STO-AGENT-NONE"},
                      sample=lambda: {"request": req("GET", f"{OS}/mxapiinvuse", params={"lean": 1, "oslc.where": 'description="STO-AGENT A1B2C3D4E5F61"'}), "response": {"status": 200, "body": {"member": [{"invusenum": "1042", "status": "COMPLETE"}]}}}),
            Operation("create_invuse_transfer", "writes", "Create an INVUSE TRANSFER (status ENTERED)", self._create_invuse, params={"payload": "INVUSE body with invuseline"}, required=("payload",),
                      reversal="cancel_invuse", sample=lambda: {"request": req("POST", f"{OS}/mxapiinvuse", invuse, {"lean": 1}, {"Content-Type": "application/json"}),
                                                                "response": {"status": 201, "headers": {"Location": f"{OS}/mxapiinvuse/1042"}, "body": {"invuseid": 1042, "invusenum": "1042", "status": "ENTERED"}}}),
            Operation("complete_invuse", "writes", "Set the INVUSE to COMPLETE, which moves the balances", self._complete, params={"invuseid": "INVUSE id", "location": "record path from create"}, required=("invuseid",),
                      reversal="reverse_transfer", sample=lambda: {"request": req("POST", f"{OS}/mxapiinvuse/1042", {"status": "COMPLETE"}, {"lean": 1}, patch), "response": {"status": 200, "body": {"status": "COMPLETE"}}}),
            Operation("adjust_balance", "writes", "Adjust the current balance of one inventory record (duplicate merge)", self._adjust, params={"inventoryid": "inventory id", "adjustment": "signed quantity", "memo": "memo"},
                      required=("inventoryid", "adjustment"), reversal="adjust_balance_reversal",
                      sample=lambda: {"request": req("POST", f"{OS}/mxapiinventory/7", {"adjustment": -3, "memo": "merge P-1A2B3C4D"}, {"lean": 1, "action": "wsmethod:adjustCurrentBalance"}, {"Content-Type": "application/json"}),
                                      "response": {"status": 200, "body": {"curbaltotal": 11}}}),
            Operation("set_item_status", "writes", "Set an item status, for example ACTIVE to PENDOBS when a duplicate is retired", self._item_status, params={"itemnum": "item number", "status": "new status"},
                      required=("itemnum", "status"), reversal="restore_item_status", sample=lambda: {"request": req("POST", f"{OS}/mxapiitem/BRG-6205-B", {"status": "PENDOBS"}, {"lean": 1}, patch), "response": {"status": 200, "body": {"status": "PENDOBS"}}}),
            Operation("cancel_invuse", "reversals", "Cancel an INVUSE that has not completed", self._cancel, params={"invuseid": "INVUSE id", "location": "record path"}, required=("invuseid",), reverses="create_invuse_transfer",
                      sample=lambda: {"request": req("POST", f"{OS}/mxapiinvuse/1042", {"status": "CANCELLED"}, {"lean": 1}, patch), "response": {"status": 200, "body": {"status": "CANCELLED"}}}),
            Operation("reverse_transfer", "reversals", "Undo a completed INVUSE transfer with a reverse transfer between the same storerooms", self._reverse, params={"payload": "the original INVUSE body", "reference": "key"},
                      required=("payload", "reference"), reverses="complete_invuse", sample=lambda: {"request": req("POST", f"{OS}/mxapiinvuse", {**invuse, "description": "STO-AGENT-REV A1B2C3D4E5F6"}, {"lean": 1}, {"Content-Type": "application/json"}),
                                                                                                        "response": {"status": 201, "body": {"invusenum": "1043", "status": "COMPLETE"}}}),
            Operation("adjust_balance_reversal", "reversals", "Reverse a balance adjustment (reversal flag set)", self._adjust_reverse, params={"inventoryid": "inventory id", "adjustment": "signed quantity to apply", "memo": "memo"},
                      required=("inventoryid", "adjustment"), reverses="adjust_balance", sample=lambda: {"request": req("POST", f"{OS}/mxapiinventory/7", {"adjustment": 3, "reversal": True}, {"lean": 1, "action": "wsmethod:adjustCurrentBalance"}, {"Content-Type": "application/json"}),
                                                                                                           "response": {"status": 200, "body": {"curbaltotal": 14}}}),
            Operation("restore_item_status", "reversals", "Put an item back to its earlier status", self._item_status, params={"itemnum": "item number", "status": "earlier status"}, required=("itemnum", "status"),
                      reverses="set_item_status", sample=lambda: {"request": req("POST", f"{OS}/mxapiitem/BRG-6205-B", {"status": "ACTIVE"}, {"lean": 1}, patch), "response": {"status": 200, "body": {"status": "ACTIVE"}}}),
        ]

    def _probe(self):
        self.client.query("mxapiitem", page_size=1)
        return "mxapiitem readable with the API key"

    def _query(self, object_structure, where=None, select=None, page_size=50):
        rows = self.client.query(object_structure, where=where, select=select, page_size=int(page_size))
        return {"count": len(rows), "records": rows[:int(page_size)]}

    def _wo_materials(self, wonum):
        rows = self.client.query("mxapiwodetail", where=f'wonum="{wonum}"', page_size=5)
        if not rows:
            return {"wonum": wonum, "found": False, "materials": []}
        wo = rows[0]
        mats = [{"itemnum": m.get("itemnum"), "storeroom": m.get("location"), "qty": m.get("itemqty"), "directreq": bool(m.get("directreq"))} for m in wo.get("wpmaterial", [])]
        return {"wonum": wonum, "found": True, "site": wo.get("siteid"), "status": wo.get("status"), "materials": mats}

    def _inventory(self, site, storeroom, item):
        row = self.client.inventory_row(site, storeroom, item)
        return {"found": row is not None, "inventory": row}

    def _find_invuse(self, description):
        row = self.client.find_invuse(description)
        return {"found": row is not None, "record": row}

    def _create_invuse(self, payload):
        rec = self.client.create_invuse(payload)
        return {"invuseid": rec.get("invuseid"), "invusenum": rec.get("invusenum"), "status": rec.get("status"), "location": rec.get("_location")}

    def _complete(self, invuseid, location=None):
        self.client.set_status(invuseid, "COMPLETE", location or None)
        return {"invuseid": invuseid, "status": "COMPLETE"}

    def _cancel(self, invuseid, location=None):
        self.client.set_status(invuseid, "CANCELLED", location or None)
        return {"invuseid": invuseid, "status": "CANCELLED"}

    def _reverse(self, payload, reference):
        line = payload["invuseline"][0]
        rev = {"description": f"STO-AGENT-REV {reference}", "siteid": line["tositeid"], "usetype": "TRANSFER", "fromstoreloc": line["tostoreloc"],
               "invuseline": [{"itemnum": line["itemnum"], "quantity": line["quantity"], "fromstoreloc": line["tostoreloc"], "tostoreloc": line["fromstoreloc"], "tositeid": payload["siteid"]}]}
        rec = self.client.create_invuse(rev)
        self.client.set_status(rec["invuseid"], "COMPLETE", rec.get("_location") or None)
        return {"invuseid": rec.get("invuseid"), "invusenum": rec.get("invusenum"), "status": "COMPLETE"}

    def _adjust(self, inventoryid, adjustment, memo=""):
        self.client.adjust_balance(inventoryid, float(adjustment), memo)
        return {"inventoryid": inventoryid, "adjustment": float(adjustment)}

    def _adjust_reverse(self, inventoryid, adjustment, memo=""):
        self.client.adjust_balance(inventoryid, float(adjustment), memo, reversal=True)
        return {"inventoryid": inventoryid, "adjustment": float(adjustment), "reversal": True}

    def _item_status(self, itemnum, status):
        self.client.set_item_status(itemnum, status)
        return {"itemnum": itemnum, "status": status}
