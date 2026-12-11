"""Contract tests for the SAP (OData, SOAP RFC/BAPI) and Maximo REST adapters, against the in-process mocks on ephemeral ports.
No real SAP or Maximo is contacted.

Run:  python -I -m pytest tests/test_connectors_adapters.py -q
"""
import importlib.util
import os
import shutil
import sys
import tempfile
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)
import requests  # noqa: E402

from agent.clients import Maximo, Sap  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.store import Audit  # noqa: E402
from connectors.base import ConnectorError  # noqa: E402
from connectors.maximo import MaximoRestConnector  # noqa: E402
from connectors.sap import SapODataConnector, SapRfcConnector  # noqa: E402

APIKEY = "adapter-test-apikey-5K8W"


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MX = load("lab_maximo_connector_c", "maximo_connector/server.py")
SAPM = load("lab_sap_connector_c", "sap_connector/server.py")


class AdapterContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="lab_conn_")
        data = os.path.join(cls.tmp, "data")
        cls.mx = MX.make_server(0, os.path.join(cls.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        cls.sap = SAPM.make_server(0, os.path.join(cls.tmp, "sap.json"), data, reset=True)
        for s in (cls.mx, cls.sap):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cls.cfg = Config(sap_base=f"http://127.0.0.1:{cls.sap.server_address[1]}", maximo_base=f"http://127.0.0.1:{cls.mx.server_address[1]}",
                         maximo_apikey=APIKEY, runtime_dir=os.path.join(cls.tmp, "rt"))
        audit = Audit(os.path.join(cls.cfg.runtime_dir, "audit.jsonl"))
        cls.sap_client, cls.mx_client = Sap(cls.cfg, audit), Maximo(cls.cfg, audit)
        cls.odata, cls.rfc, cls.maximo = SapODataConnector(cls.sap_client), SapRfcConnector(cls.sap_client), MaximoRestConnector(cls.mx_client)
        cls.http = requests.Session()
        cls.http.trust_env = False

    @classmethod
    def tearDownClass(cls):
        for s in (cls.mx, cls.sap):
            s.shutdown()
            s.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def sap_admin(self, path, **body):
        return self.http.post(f"http://127.0.0.1:{self.sap.server_address[1]}{path}", json=body, timeout=30)

    def mx_admin(self, path, **body):
        return self.http.post(f"http://127.0.0.1:{self.mx.server_address[1]}{path}", json=body, timeout=30)

    # ---- the contract every adapter honours
    def test_every_adapter_meets_the_contract(self):
        for c in (self.odata, self.rfc, self.maximo):
            with self.subTest(c.name):
                self.assertEqual(c.validate(), [])
                caps = c.capabilities()
                self.assertTrue(caps["reads"] and caps["writes"] and caps["reversals"])
                self.assertTrue(c.system and c.auth_mode and c.description)
                h = c.health()
                self.assertTrue(h.healthy, h.detail)
                self.assertIsInstance(h.latency_ms, int)

    def test_every_write_is_blocked_without_allow_write(self):
        for c in (self.odata, self.rfc, self.maximo):
            for group in ("writes", "reversals"):
                for op in c.capabilities()[group]:
                    with self.subTest(f"{c.name}.{op['name']}"):
                        with self.assertRaises(ConnectorError) as cm:
                            c.call(op["name"], {})
                        self.assertEqual(cm.exception.message_number, "WRITE_BLOCKED")

    # ---- SAP OData
    def test_odata_read_stock(self):
        r = self.odata.call("stock", {"material": "BLT-B68", "plant": "1710", "sloc": "171A"})
        self.assertEqual(r.data["rows"][0]["Material"], "BLT-B68")
        self.assertEqual(r.data["unrestricted_qty"], 14.0)

    def test_odata_311_posts_and_its_reversal_restores_stock(self):
        args = {"material": "BLT-B68", "plant": "1710", "from_sloc": "171A", "to_sloc": "171B", "qty": 2, "uom": "EA", "reference": "CTEST0000311", "text": "contract 311"}
        before = self.odata.call("stock", {"material": "BLT-B68", "plant": "1710", "sloc": "171A"}).data["unrestricted_qty"]
        posted = self.odata.call("post_transfer_311", args, allow_write=True).data
        self.assertRegex(posted["material_document"], r"^\d{10}$")
        found = self.odata.call("material_document_by_reference", {"reference": "CTEST0000311", "year": posted["year"]}).data
        self.assertEqual(found["document"]["MaterialDocument"], posted["material_document"])
        self.assertEqual(self.odata.call("stock", {"material": "BLT-B68", "plant": "1710", "sloc": "171A"}).data["unrestricted_qty"], before - 2)
        rev = self.odata.call("cancel_material_document", {"material_document": posted["material_document"], "year": posted["year"]}, allow_write=True).data
        self.assertNotEqual(rev["material_document"], posted["material_document"])
        self.assertEqual(self.odata.call("stock", {"material": "BLT-B68", "plant": "1710", "sloc": "171A"}).data["unrestricted_qty"], before)

    def test_odata_business_error_is_structured_and_not_retryable(self):
        with self.assertRaises(ConnectorError) as cm:
            self.odata.call("cancel_material_document", {"material_document": "0000000999", "year": "2026"}, allow_write=True)
        e = cm.exception
        self.assertEqual((e.system, e.message_class, e.message_number, e.status), ("SAP", "ODATA", "404", 404))
        self.assertFalse(e.retryable)
        self.assertIn("does not exist", e.message)
        self.assertEqual(self.odata.last_error["message_number"], "404")

    def test_odata_server_fault_is_retryable(self):
        self.sap_admin("/_admin/fail_next", op="matdoc", count=1)
        args = {"material": "BLT-B68", "plant": "1710", "from_sloc": "171A", "to_sloc": "171B", "qty": 1, "uom": "EA", "reference": "CTEST0FAULT1", "text": "fault"}
        with self.assertRaises(ConnectorError) as cm:
            self.odata.call("post_transfer_311", args, allow_write=True)
        self.assertEqual(cm.exception.message_number, "500")
        self.assertTrue(cm.exception.retryable)

    # ---- SAP SOAP RFC / BAPI
    def test_rfc_sto_create_read_and_delete(self):
        due = "2026-12-20"
        created = self.rfc.call("create_sto_po", {"material": "BLT-B68", "qty": 1, "receiving_plant": "1720", "receiving_sloc": "172A", "supplying_plant": "1710",
                                                  "reference": "CTESTSTO001", "due": due}, allow_write=True).data
        po = created["purchase_order"]
        self.assertRegex(po, r"^45\d{8}$")
        detail = self.rfc.call("po_detail", {"purchase_order": po}).data
        self.assertTrue(detail["found"])
        gone = self.rfc.call("delete_po_item", {"purchase_order": po}, allow_write=True).data
        self.assertTrue(gone["deleted"])

    def test_rfc_message_class_and_number_come_from_the_bapi_return(self):
        with self.assertRaises(ConnectorError) as cm:
            self.rfc.call("po_detail", {"purchase_order": "4500000000"})
        e = cm.exception
        self.assertEqual((e.system, e.message_class, e.message_number), ("SAP", "06", "012"))
        self.assertFalse(e.retryable)
        self.assertIn("does not exist", e.message)

    def test_rfc_full_sto_chain_and_unwinding_in_reverse_order(self):
        c = self.rfc.call
        po = c("create_sto_po", {"material": "BLT-A42", "qty": 1, "receiving_plant": "1720", "receiving_sloc": "172A", "supplying_plant": "1710", "reference": "CTESTCHAIN1",
                                 "due": "2026-12-20", "supplying_sloc": "171A"}, allow_write=True).data["purchase_order"]
        dl = c("create_outbound_delivery", {"purchase_order": po, "qty": 1, "ship_point": "1710", "due": "2026-12-20", "sloc": "171A"}, allow_write=True).data["delivery"]
        gi = c("post_goods_issue_641", {"delivery": dl}, allow_write=True).data
        gr = c("post_goods_receipt_101", {"material": "BLT-A42", "plant": "1720", "sloc": "172A", "qty": 1, "uom": "EA", "purchase_order": po, "reference": "CTESTCHAIN1"}, allow_write=True).data
        for doc in (gi, gr):
            self.assertRegex(doc["material_document"], r"^\d{10}$")
        c("cancel_goods_receipt", {"material_document": gr["material_document"], "year": gr["year"]}, allow_write=True)
        c("reverse_goods_issue_642", {"delivery": dl, "material_document": gi["material_document"], "year": gi["year"]}, allow_write=True)
        self.assertTrue(c("delete_po_item", {"purchase_order": po}, allow_write=True).data["deleted"])

    def test_rfc_requisition_create(self):
        r = self.rfc.call("create_requisition", {"material": "BLT-B68", "plant": "1710", "sloc": "171A", "qty": 3, "uom": "EA", "due": "2026-12-20"}, allow_write=True).data
        self.assertRegex(r["requisition"], r"^\d+$")

    # ---- Maximo REST
    def test_maximo_reads(self):
        wo = self.maximo.call("work_order_materials", {"wonum": "WO-10231"}).data
        self.assertEqual(wo["wonum"], "WO-10231")
        self.assertEqual(wo["materials"][0]["itemnum"], "BRG-6205")
        inv = self.maximo.call("inventory_balance", {"site": "BEDFORD", "storeroom": "CENTRAL", "item": "BLT-B68"}).data
        self.assertEqual(inv["inventory"]["itemnum"], "BLT-B68")
        q = self.maximo.call("query_records", {"object_structure": "mxapiitem", "where": 'itemnum="BLT-B68"', "page_size": 5}).data
        self.assertEqual(q["count"], 1)

    def test_maximo_transfer_create_complete_and_reverse(self):
        payload = {"description": "CONTRACT-TEST-1", "siteid": "BEDFORD", "usetype": "TRANSFER", "fromstoreloc": "CENTRAL",
                   "invuseline": [{"itemnum": "BLT-B68", "quantity": 1, "fromstoreloc": "CENTRAL", "tostoreloc": "SATELLITE", "tositeid": "BEDFORD"}]}
        rec = self.maximo.call("create_invuse_transfer", {"payload": payload}, allow_write=True).data
        self.assertTrue(rec["invusenum"])
        done = self.maximo.call("complete_invuse", {"invuseid": rec["invuseid"], "location": rec["location"]}, allow_write=True).data
        self.assertEqual(done["status"], "COMPLETE")
        rev = self.maximo.call("reverse_transfer", {"payload": payload, "reference": "CONTRACT-TEST-1"}, allow_write=True).data
        self.assertTrue(rev["invusenum"])
        found = self.maximo.call("find_invuse", {"description": "CONTRACT-TEST-1"}).data
        self.assertEqual(found["record"]["invusenum"], rec["invusenum"])

    def test_maximo_cancel_reverses_an_entered_transfer(self):
        payload = {"description": "CONTRACT-TEST-2", "siteid": "BEDFORD", "usetype": "TRANSFER", "fromstoreloc": "CENTRAL",
                   "invuseline": [{"itemnum": "BLT-B68", "quantity": 1, "fromstoreloc": "CENTRAL", "tostoreloc": "SATELLITE", "tositeid": "BEDFORD"}]}
        rec = self.maximo.call("create_invuse_transfer", {"payload": payload}, allow_write=True).data
        out = self.maximo.call("cancel_invuse", {"invuseid": rec["invuseid"], "location": rec["location"]}, allow_write=True).data
        self.assertEqual(out["status"], "CANCELLED")

    def test_maximo_error_splits_reason_code(self):
        with self.assertRaises(ConnectorError) as cm:
            self.maximo.call("query_records", {"object_structure": "nothing"})
        e = cm.exception
        self.assertEqual((e.system, e.message_class, e.message_number, e.status), ("MAXIMO", "BMXAA", "4195E", 404))
        self.assertFalse(e.retryable)

    def test_maximo_bad_key_is_auth_error_and_health_reports_it(self):
        bad = Maximo(self.cfg, Audit(os.path.join(self.cfg.runtime_dir, "audit.jsonl")))
        bad.s.headers["apikey"] = "wrong-key"
        conn = MaximoRestConnector(bad)
        h = conn.health()
        self.assertFalse(h.healthy)
        self.assertEqual(h.last_error["message_class"], "BMXAA")
        self.assertEqual(h.last_error["message_number"], "7901E")
        self.assertEqual(h.last_error["status"], 401)
        self.assertFalse(h.last_error["retryable"])

    def test_unreachable_system_is_a_retryable_network_error(self):
        dead = Maximo(Config(sap_base=self.cfg.sap_base, maximo_base="http://127.0.0.1:9", maximo_apikey=APIKEY, runtime_dir=self.cfg.runtime_dir),
                      Audit(os.path.join(self.cfg.runtime_dir, "audit.jsonl")))
        h = MaximoRestConnector(dead).health()
        self.assertFalse(h.healthy)
        self.assertEqual((h.last_error["message_class"], h.last_error["message_number"]), ("NETWORK", "UNREACHABLE"))
        self.assertTrue(h.last_error["retryable"])


if __name__ == "__main__":
    unittest.main()
