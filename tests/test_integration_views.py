"""Integration views (/interfaces, /datamap, /approaches, /gotchas): both mocks in-process on ephemeral ports, the real executor posts
an STO chain and a 311, then the console's read-only views are fetched over HTTP. No real SAP or Maximo is contacted.

Run:  python -I -m pytest lab/tests/test_integration_views.py -q
"""
import importlib.util
import json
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

from agent.config import Config  # noqa: E402
from agent.orchestrator import Orchestrator  # noqa: E402


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MX = load("lab_maximo_connector_v", "maximo_connector/server.py")
SAPM = load("lab_sap_connector_v", "sap_connector/server.py")
CONSOLE = load("lab_console_v", "console/server.py")
from console import integration_views as views  # noqa: E402

APIKEY = "views-test-apikey-7Q2Z"


class IntegrationViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="lab_views_")
        data = os.path.join(cls.tmp, "data")
        cls.mx = MX.make_server(0, os.path.join(cls.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        cls.sap = SAPM.make_server(0, os.path.join(cls.tmp, "sap.json"), data, reset=True)
        cls.servers = [cls.mx, cls.sap]
        for s in cls.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cfg = Config(sap_base=f"http://127.0.0.1:{cls.sap.server_address[1]}", maximo_base=f"http://127.0.0.1:{cls.mx.server_address[1]}",
                     maximo_apikey=APIKEY, runtime_dir=os.path.join(cls.tmp, "rt"))
        cls.o = Orchestrator(cfg)
        props = cls.o.scan("planner.demo")["proposals"]
        cls.sto = next(p for p in props if p["item"] == "SEAL-3300" and p["type"] == "transfer")
        cls.m311 = next(p for p in props if p["item"] == "BRG-6205" and p["type"] == "transfer")
        cls.o.approve(cls.sto["id"], "planner.demo", "test", execute=True, dry_run=False)
        cls.o.approve(cls.m311["id"], "planner.demo", "test", execute=True, dry_run=False)
        # partial failure: SAP posts the 311, mock Maximo refuses the INVUSE, the executor reverses SAP
        http = requests.Session()
        http.trust_env = False
        http.post(f"http://127.0.0.1:{cls.mx.server_address[1]}/_admin/fail_next", json={"op": "create", "count": 1}, timeout=30)
        cls.comp = next(p for p in props if p["type"] == "transfer" and p.get("actionable") and p.get("scope") == "intra_plant"
                        and p["id"] not in (cls.sto["id"], cls.m311["id"]))
        try:
            cls.o.approve(cls.comp["id"], "planner.demo", "test", execute=True, dry_run=False)
        except Exception:  # noqa: BLE001  the failed execution is the point of this case
            pass
        cls.console = CONSOLE.make_server(0, cls.o)
        threading.Thread(target=cls.console.serve_forever, daemon=True).start()
        cls.servers.append(cls.console)
        cls.base = f"http://127.0.0.1:{cls.console.server_address[1]}"
        cls.http = requests.Session()
        cls.http.trust_env = False

    @classmethod
    def tearDownClass(cls):
        for s in cls.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path):
        r = self.http.get(self.base + path, timeout=30)
        self.assertEqual(r.status_code, 200, f"{path}: {r.text[:300]}")
        return r

    def test_pages_and_nav(self):
        home = self.get("/").text
        for href in ("/interfaces", "/datamap", "/approaches", "/gotchas"):
            self.assertIn(f'href="{href}"', home)
            page = self.get(href).text
            self.assertIn("<title>", page)
            self.assertIn('class=active', page)
        self.assertIn("<svg", self.get("/datamap").text)
        self.assertEqual(self.http.post(self.base + "/interfaces", json={}, timeout=30).status_code, 404)

    def test_interfaces_groups_legs_and_trace(self):
        before = {f: os.path.getmtime(os.path.join(self.o.cfg.runtime_dir, f)) for f in os.listdir(self.o.cfg.runtime_dir)}
        d = self.get("/api/interfaces?source=console").json()
        groups = {g["key"]: g for g in d["groups"]}
        sto = groups[self.sto["id"]]
        legs = [L["id"] for L in sto["legs"]]
        for leg in ("sto", "delivery", "gi641", "gr101", "invuse", "reconcile"):
            self.assertIn(leg, legs)
        self.assertLess(legs.index("sto"), legs.index("gr101"))
        cards = [c for L in sto["legs"] for c in L["cards"]]
        po = next(c for c in cards if c["op"].get("name") == "BAPI_PO_CREATE1")
        self.assertEqual(po["protocol"], "SOAP-RFC (/sap/bc/soap/rfc)")
        self.assertIn("POHEADER", [p["name"] for p in po["request"]["params"]])
        self.assertEqual(po["request"]["params"][0]["ddic"], "BAPIMEPOHEADER")
        self.assertTrue(any(r["TYPE"] == "S" for r in po["response"]["returns"]))
        self.assertIn("EXPPURCHASEORDER", po["response"]["docs"])
        self.assertTrue(any(x["field"].startswith("POHEADER-REF_1") for x in po["correlation"]))
        commit = next(c for c in cards if c["op"].get("name") == "BAPI_TRANSACTION_COMMIT")
        self.assertIn("stateless", commit["notes"][0])
        t = sto["trace"]
        self.assertEqual(t["technical"]["state"], "ok")
        self.assertEqual(t["business"]["state"], "warn")  # separate commit: mock only
        self.assertEqual(t["reconcile"]["state"], "ok")
        self.assertTrue(any("mxapiinvuse" in b for b in t["bapis"]))
        m311 = groups[self.m311["id"]]
        odata = [c for L in m311["legs"] for c in L["cards"] if c["protocol"].startswith("OData")]
        self.assertTrue(any(c["op"].get("csrf") == "fetch" for c in odata) or any(c["op"].get("csrf") == "token sent" for c in odata))
        post = next(c for c in odata if c["method"] == "POST" and c["op"]["entity"] == "A_MaterialDocumentHeader")
        self.assertEqual(post["op"]["movement"], "311")
        self.assertIn("MaterialDocument", post["response"]["docs"])
        self.assertTrue(any(x["field"].startswith("ReferenceDocument") for x in post["correlation"]))
        self.assertEqual(m311["trace"]["business"]["state"], "ok")
        comp = groups[self.comp["id"]]
        failed = [c for L in comp["legs"] if L["id"] == "invuse" for c in L["cards"] if (c["status"] or 0) >= 400]
        self.assertTrue(failed, "the refused INVUSE POST stays in the Maximo INVUSE leg")
        self.assertIn("comp", [L["id"] for L in comp["legs"]])
        self.assertEqual(comp["trace"]["technical"]["state"], "failed")
        self.assertEqual(comp["trace"]["business"]["state"], "warn")
        for src in ("mock_sample", "live_sap", "align"):
            self.get(f"/api/interfaces?source={src}")
        after = {f: os.path.getmtime(os.path.join(self.o.cfg.runtime_dir, f)) for f in os.listdir(self.o.cfg.runtime_dir)}
        self.assertEqual(before, after, "views must not write runtime files")

    def test_masking(self):
        s = '<urn:X><PASSWORD>SuperSecret123</PASSWORD></urn:X> apikey=abcdef987654 Authorization: Basic dXNlcjpwYXNz'
        m = views.mask_raw(s)
        for leaked in ("SuperSecret", "abcdef98", "dXNlcjpw"):
            self.assertNotIn(leaked, m)
        self.assertIn("t123", m)
        self.assertEqual(views.mask({"x-csrf-token": "tok-ABCDEFG"})["x-csrf-token"][-4:], "DEFG")
        self.assertEqual(views.mask({"X-CSRF-Token": "Fetch"})["X-CSRF-Token"], "Fetch")
        trimmed = '<urn:Z><SAP_PASSWORD xmlns="x">TrimmedValue99'  # cut by the 1500-character audit limit
        self.assertNotIn("TrimmedVal", views.mask_raw(trimmed))
        quoted = '{"password": "has spaces inside", "Cookie": "SAP_SESSIONID_S4H_100=abc123def"}'
        m = views.mask_raw(quoted)
        self.assertNotIn("has spaces", m)
        self.assertNotIn("abc123", m)
        self.assertIn("X-CSRF-Token: Fetch", views.mask_raw("X-CSRF-Token: Fetch"))
        deep = views.mask_deep({"steps": [{"detail": "retry with apikey=zzzz1111yyyy"}]})
        self.assertNotIn("zzzz1111", json.dumps(deep))

    def test_simulation_and_bad_lines(self):
        env = ('<?xml version="1.0"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body>'
               '<urn:Z_ST_PO_CREATE xmlns:urn="urn:sap-com:document:sap:rfc:functions"><TESTRUN>X</TESTRUN><POHEADER><DOC_TYPE>UB</DOC_TYPE></POHEADER>'
               '</urn:Z_ST_PO_CREATE></soapenv:Body></soapenv:Envelope>')
        c = views.build_card({"event": "http", "system": "SAP", "method": "POST", "path": "/sap/bc/soap/rfc", "status": 200, "request": env})
        self.assertTrue(c.get("simulation"))
        self.assertEqual(c["op"]["wraps"], "BAPI_PO_CREATE1")
        p = os.path.join(self.tmp, "junk.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            f.write('not json\n[1,2]\n"str"\n{"event": "http", "path": "/x"}\n')
        self.assertEqual(views._read_jsonl(p), [{"event": "http", "path": "/x"}])
        self.assertEqual(views._ts_sec("2026-03-01T00:00:10") - views._ts_sec("2026-02-28T23:59:30"), 40)

    def test_datamap_approaches_gotchas(self):
        d = self.get("/api/datamap").json()
        rows = [r["sap"] + " " + r["maximo"] for r in d["org"]["rows"]]
        self.assertTrue(any("BUKRS 1710" in r and "ORGID EAGLENA" in r for r in rows))
        self.assertTrue(any("LGORT 1720/172A" in r and "NASH-MAIN" in r for r in rows))
        self.assertIn("MARD", d["rfc_tables"])
        self.assertIn("A_MaterialDocumentHeader", d["odata"]["entities"])
        self.assertIn("mxapiinvuse", d["maximo_os"])
        self.assertTrue(any(f["sap"] == "MATNR" and f["maximo"] == "ITEMNUM" for f in d["fields"]))
        self.assertTrue(all(c["source"] for c in d["conversions"]))
        a = self.get("/api/approaches").json()
        self.assertEqual(a["follows"], "B")
        st = {r["method"].split(" ")[0]: r["status"] for r in a["sap"]}
        self.assertEqual(st["BAPI"], "live")
        self.assertEqual(st["RFC_READ_TABLE"], "live-read")
        g = self.get("/api/gotchas").json()
        self.assertEqual({x["id"] for x in g}, {"double", "sequence", "false", "loops", "partial", "uom", "period"})
        self.assertTrue(all(x["source"] for x in g), [x["id"] for x in g if not x["source"]])


if __name__ == "__main__":
    unittest.main()
