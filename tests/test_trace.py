"""Run detail trace: per execution, every step with the calls it made (BAPI/OData/SOAP/REST name, masked request and response, latency, SAP message class and
number, reference document), expandable in the console with the raw XML/JSON.

Run:  python -I tests/test_trace.py"""
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import trace  # noqa: E402


class TestMasking(unittest.TestCase):
    def test_secrets_are_masked_to_the_last_four_characters_in_json_headers_and_xml(self):
        m = trace.mask
        self.assertEqual(m({"apikey": "abcdef123456", "x": 1, "nested": {"Authorization": "Basic QWxhZGRpbjpvcGVuIHNlc2FtZQ=="}}),
                         {"apikey": "****3456", "x": 1, "nested": {"Authorization": "****ZQ=="}})
        self.assertEqual(m("<PASSWORD>secret99</PASSWORD><USER>bob</USER>"), "<PASSWORD>****et99</PASSWORD><USER>bob</USER>")
        self.assertEqual(m("X-CSRF-Token: abcdefghijkl"), "X-CSRF-Token: ****ijkl")
        self.assertEqual(m({"password": "abc"}), {"password": "****"})  # too short to reveal any of it

    def test_describe_names_the_call_by_protocol(self):
        d = trace.describe({"system": "SAP", "method": "POST", "path": "/sap/bc/soap/rfc", "status": 200, "ms": 12,
                            "request": '<s:Body><urn:BAPI_GOODSMVT_CREATE xmlns:urn="urn:sap-com:document:sap:rfc:functions"><GOODSMVT_HEADER><REF_DOC_NO>AB12</REF_DOC_NO></GOODSMVT_HEADER>',
                            "response": "<n0:BAPI_GOODSMVT_CREATE.Response><RETURN><item><TYPE>E</TYPE><ID>M7</ID><NUMBER>002</NUMBER><MESSAGE>Bad movement</MESSAGE></item></RETURN>"})
        self.assertEqual((d["protocol"], d["name"], d["ms"], d["xblnr"]), ("SOAP-RFC", "BAPI_GOODSMVT_CREATE", 12, "AB12"))
        self.assertEqual(d["message"], {"type": "E", "id": "M7", "number": "002", "text": "Bad movement"})
        o = trace.describe({"system": "SAP", "method": "POST", "path": "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader", "status": 400, "ms": 3,
                            "request": {"ReferenceDocument": "ZZ99"}, "response": '{"error": {"code": "M7/003", "message": {"value": "wrong code"}}}'})
        self.assertEqual((o["protocol"], o["name"], o["xblnr"], o["message"]["id"], o["message"]["number"]), ("OData v2", "API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader", "ZZ99", "M7", "003"))
        mx = trace.describe({"system": "MAXIMO", "method": "POST", "path": "/maximo/api/os/mxapiinventory/1014", "params": {"action": "wsmethod:adjustCurrentBalance"}, "status": 400,
                             "ms": 2, "request": {"adjustment": -2}, "response": '{"Error": {"reasonCode": "BMXAA2217E", "message": "BMXAA2217E - reserved"}}'})
        self.assertEqual((mx["protocol"], mx["name"], mx["message"]["id"]), ("Maximo REST", "mxapiinventory/1014 wsmethod:adjustCurrentBalance", "BMXAA2217E"))


class TestTraceOfAnExecution(Lab):
    def run_sto(self):
        p = self.pick(self.scan(), "SEAL-3300")
        return self.o.approve(p["id"], "Marcus Bell", "outage", execute=True, dry_run=False)

    def test_every_step_carries_its_calls_runbook_step_and_masked_payloads(self):
        r = self.run_sto()
        t = self.o.trace(r["id"])
        self.assertEqual(t["runbook"]["id"], "cross_plant_sto")
        self.assertEqual(len(t["steps"]), len(r["execution"]["steps"]))
        calls = [c for s in t["steps"] for c in s["calls"]]
        names = {c["name"] for c in calls}
        self.assertTrue({"BAPI_PO_CREATE1", "mxapiinvuse"} <= names, names)
        soap = next(c for c in calls if c["name"] == "BAPI_PO_CREATE1")
        self.assertEqual((soap["protocol"], soap["status"]), ("SOAP-RFC", 200))
        self.assertIsInstance(soap["ms"], int)
        self.assertIn("BAPI_PO_CREATE1", soap["request_raw"])
        self.assertTrue(soap["response_raw"])
        step_with_po = next(s for s in t["steps"] if s["step"] == "SAP_PO_CREATE")
        self.assertIn("BAPI_PO_CREATE1", [c["name"] for c in step_with_po["calls"]])
        self.assertEqual(step_with_po["runbook_step"]["step"], "2 of 7")
        self.assertTrue(any(c["xblnr"] and c["xblnr"].startswith(r["key"]) for c in calls), "reference document of the postings")
        self.assertNotIn("lab-mock-apikey", str(t))

    def test_a_failed_call_shows_its_message_class_and_number(self):
        p = self.pick(self.scan(), "BRG-6204")
        self.inject("complete")
        r = self.o.approve(p["id"], "Luis Ortega", "x", execute=True, dry_run=False)
        self.assertEqual(r["execution"]["status"], "compensated")
        t = self.o.trace(r["id"])
        bad = [c for s in t["steps"] for c in s["calls"] if c["status"] >= 400]
        self.assertTrue(bad)
        self.assertEqual(bad[0]["message"]["id"], "BMXAA0003E")
        comp = next(s for s in t["steps"] if s["step"] == "SAP_REVERSE_311")
        self.assertEqual(comp["runbook_step"]["step"], "reversal")

    def test_route(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        r = self.run_sto()
        d = self.http.get(f"http://127.0.0.1:{srv.server_address[1]}/api/proposals/{r['id']}/trace").json()
        self.assertTrue(d["steps"] and d["steps"][0]["calls"] is not None)
        self.assertEqual(self.http.get(f"http://127.0.0.1:{srv.server_address[1]}/api/proposals/P-NOPE/trace").status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
