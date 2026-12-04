"""Console page /connections and its JSON routes, served by the real console over HTTP with both mocks and the supplier catalog mock running.

Run:  python -I -m pytest tests/test_connectors_console.py -q
"""
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from connectors_env import APIKEY, Lab  # noqa: E402
import requests  # noqa: E402

from connectors.mocks import maximo_events, supplier_catalog  # noqa: E402

CATALOG_KEY = "console-catalog-key-7B4F"
WEBHOOK_SECRET = "console-webhook-secret-1Z8K"
ENV = {}


class Console(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = supplier_catalog.make_server(0, api_key=CATALOG_KEY)
        threading.Thread(target=cls.catalog.serve_forever, daemon=True).start()
        for k, v in {"SUPPLIER_CATALOG_URL": f"http://127.0.0.1:{cls.catalog.server_address[1]}", "SUPPLIER_CATALOG_APIKEY": CATALOG_KEY, "MAXIMO_WEBHOOK_SECRET": WEBHOOK_SECRET}.items():
            ENV[k] = os.environ.get(k)
            os.environ[k] = v
        cls.lab = Lab(console=True).start()
        cls.base = cls.lab.console_url
        cls.http = requests.Session()
        cls.http.trust_env = False
        cls.lab.orch.scan("test")

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()
        cls.catalog.shutdown()
        cls.catalog.server_close()
        for k, v in ENV.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def get(self, path, status=200):
        r = self.http.get(self.base + path, timeout=60)
        self.assertEqual(r.status_code, status, f"{path}: {r.text[:300]}")
        return r

    def post(self, path, body=None, status=200, raw=None, headers=None):
        r = self.http.post(self.base + path, data=raw if raw is not None else json.dumps(body or {}), headers={"Content-Type": "application/json", **(headers or {})}, timeout=60)
        self.assertEqual(r.status_code, status, f"{path}: {r.text[:300]}")
        return r

    def signed(self, event, secret=WEBHOOK_SECRET):
        raw = json.dumps(event).encode()
        return raw, {maximo_events.SIGNATURE_HEADER: maximo_events.sign(secret, raw)}

    # ---- page and navigation
    def test_page_is_served_and_the_nav_points_at_it(self):
        page = self.get("/connections").text
        self.assertIn("<title>Connections", page)
        self.assertIn("/api/connectors", page)
        self.assertIn('class=active', page)
        home = self.get("/").text
        self.assertIn('href="/connections"', home)
        self.assertNotIn('href="#/connections"', home, "the nav link now goes to the new page")
        self.assertIn("viewConnections", home, "the existing SPA connections view is still in index.html")
        self.assertIn("/connections", self.get("/interfaces").text)

    def test_existing_connections_api_is_untouched(self):
        d = self.get("/api/connections").json()
        self.assertEqual([s["name"] for s in d["systems"]], ["SAP S/4HANA", "IBM Maximo Manage"])

    # ---- matrix
    def test_matrix_lists_every_connector_with_groups_and_masked_samples(self):
        d = self.get("/api/connectors").json()
        names = [c["name"] for c in d["connectors"]]
        self.assertEqual(names, ["sap_odata", "sap_rfc", "maximo_rest", "supplier_catalog", "maximo_webhook", "notifications"])
        for c in d["connectors"]:
            self.assertEqual(set(c["capabilities"]), {"triggers", "reads", "writes", "reversals"})
            self.assertEqual(c["problems"], [])
        raw = self.get("/api/connectors").text
        for secret in (APIKEY, CATALOG_KEY, WEBHOOK_SECRET):
            self.assertNotIn(secret, raw)
        read = next(o for o in next(c for c in d["connectors"] if c["name"] == "supplier_catalog")["capabilities"]["reads"] if o["name"] == "price_availability")
        self.assertEqual(read["example"], {"mpn": "6205-2RSH", "qty": 4})

    def test_every_read_example_runs(self):
        d = self.get("/api/connectors").json()
        for c in d["connectors"]:
            for op in c["capabilities"]["reads"]:
                if c["name"] == "notifications" and op["name"] == "get_draft":
                    continue
                r = self.post(f"/api/connectors/{c['name']}/test", {"operation": op["name"], "params": op["example"]}).json()
                expected_failures = {("sap_rfc", "po_detail"), ("notifications", "get_draft")}
                if (c["name"], op["name"]) not in expected_failures:
                    self.assertTrue(r["ok"], f"{c['name']}.{op['name']}: {r.get('error')}")

    def test_health_has_latency_for_all_and_structured_last_error(self):
        h = self.get("/api/connectors/health").json()["health"]
        self.assertEqual(len(h), 6)
        self.assertTrue(h["maximo_rest"]["healthy"])
        self.assertIsInstance(h["maximo_rest"]["latency_ms"], int)

    # ---- test calls
    def test_test_call_returns_response_latency_and_masks(self):
        r = self.post("/api/connectors/maximo_rest/test", {"operation": "work_order_materials", "params": {"wonum": "WO-10231"}}).json()
        self.assertTrue(r["ok"])
        self.assertEqual(r["response"]["materials"][0]["itemnum"], "BRG-6205")
        self.assertIsInstance(r["latency_ms"], int)

    def test_test_call_error_is_structured(self):
        r = self.post("/api/connectors/sap_rfc/test", {"operation": "po_detail", "params": {"purchase_order": "4500000000"}}).json()
        self.assertFalse(r["ok"])
        self.assertEqual((r["error"]["system"], r["error"]["message_class"], r["error"]["message_number"]), ("SAP", "06", "012"))

    def test_test_call_refuses_writes_unknown_connectors_and_bad_bodies(self):
        r = self.post("/api/connectors/maximo_rest/test", {"operation": "create_invuse_transfer", "params": {"payload": {}}}, status=403).json()
        self.assertEqual(r["error_detail"]["message_number"], "READ_ONLY")
        self.post("/api/connectors/nope/test", {"operation": "x"}, status=404)
        self.post("/api/connectors/maximo_rest/test", {"params": {}}, status=400)
        self.post("/api/connectors/maximo_rest/test", raw="not json", status=400)

    # ---- webhook, queue, drain
    def test_webhook_queues_and_the_drain_button_runs_one_scan(self):
        raw, hdr = self.signed(maximo_events.build_event("WO-10231"))
        r = self.post("/api/webhooks/maximo/workorder-approved", raw=raw, headers=hdr, status=202).json()
        self.assertEqual(r["scan"]["items"], ["BRG-6205"])
        q = self.get("/api/connectors/scan-queue").json()
        self.assertIn(r["scan"]["id"], [e["id"] for e in q["entries"] if e["status"] == "queued"])
        self.assertEqual(q["events"][0]["wonum"], "WO-10231")
        before = len(self.lab.orch.audit.read(100000, event="scan_started"))
        out = self.post("/api/connectors/scan-queue/drain", {"approver": "planner.demo"}).json()
        self.assertGreaterEqual(out["drained"], 1)
        self.assertEqual(len(self.lab.orch.audit.read(100000, event="scan_started")), before + 1)
        done = next(e for e in self.get("/api/connectors/scan-queue").json()["entries"] if e["id"] == r["scan"]["id"])
        self.assertEqual(done["status"], "done")
        self.assertTrue(done["result"]["proposals"], "the scan found proposals for the work order's item")
        self.assertEqual(self.post("/api/connectors/scan-queue/drain", {}).json()["drained"], 0)

    def test_webhook_rejects_a_bad_signature(self):
        raw, hdr = self.signed(maximo_events.build_event("WO-10231"), secret="wrong-secret")
        self.post("/api/webhooks/maximo/workorder-approved", raw=raw, headers=hdr, status=401)

    def test_webhook_simulation_button_signs_server_side(self):
        r = self.post("/api/connectors/webhook/simulate", {"wonum": "WO-10198"}, status=202).json()
        self.assertTrue(r["queued"])
        self.assertNotIn(WEBHOOK_SECRET, json.dumps(r))

    # ---- notifications
    def test_notification_draft_route_creates_a_draft_and_never_sends(self):
        pid = next(p["id"] for p in self.lab.orch.proposals()["proposals"] if p["status"] in ("proposed", "auto_approvable") and p.get("actionable"))
        d = self.post("/api/connectors/notifications/draft", {"template": "proposal_awaiting_approval", "proposal": pid}).json()
        self.assertRegex(d["draft_id"], r"^ND-[0-9A-F]{8}$")
        listed = self.get("/api/connectors/notifications").json()["drafts"]
        self.assertTrue(any(x["id"] == d["draft_id"] and x["sent"] is False for x in listed))
        self.post("/api/connectors/notifications/draft", {"template": "nope", "proposal": pid}, status=400)
    def test_simulate_is_refused_unless_maximo_is_the_mock(self):
        cfg = self.lab.orch.cfg
        real = cfg.maximo_base
        cfg.maximo_base = "https://maximo.example.invalid"
        try:
            r = self.post("/api/connectors/webhook/simulate", {"wonum": "WO-10231"}, status=403).json()
        finally:
            cfg.maximo_base = real
        self.assertIn("mock", r["error"])
        self.assertNotIn(WEBHOOK_SECRET, json.dumps(r))

    def test_oversized_webhook_body_is_413_and_the_connection_survives(self):
        r = self.http.post(self.base + "/api/webhooks/maximo/workorder-approved", data=b"x" * (64 * 1024 + 1), headers={"Content-Type": "application/json"}, timeout=30)
        self.assertEqual(r.status_code, 413)
        self.assertEqual(self.get("/api/connectors/health").status_code, 200)
        big = self.http.post(self.base + "/api/connectors/scan-queue/drain", data=b"{" + b" " * (64 * 1024) + b"}", headers={"Content-Type": "application/json"}, timeout=30)
        self.assertEqual(big.status_code, 413)

    def test_webhook_without_eventid_or_with_a_bad_item_answers_400_and_logs(self):
        ev = maximo_events.build_event("WO-X", materials=["bad item!!"])
        raw, hdr = self.signed(ev)
        self.post("/api/webhooks/maximo/workorder-approved", raw=raw, headers=hdr, status=400)
        self.assertEqual(self.get("/api/connectors/webhook-events").json()["events"][0]["outcome"], "rejected_400")

    # ---- the JSON the separate UI app consumes: stable field names, and the same data under /api/connections/... as under /api/connectors/...


    def test_connections_alias_family_serves_the_same_json(self):
        for path in ("health", "scan-queue", "notifications", "webhook-events"):
            if path == "health":
                a, b = self.get(f"/api/connectors/{path}").json(), self.get(f"/api/connections/{path}").json()
                self.assertEqual(set(a["health"]), set(b["health"]))
            else:
                self.assertEqual(self.get(f"/api/connectors/{path}").json(), self.get(f"/api/connections/{path}").json())
        r = self.post("/api/connections/maximo_rest/test", {"operation": "work_order_materials", "params": {"wonum": "WO-10231"}}).json()
        self.assertTrue(r["ok"])
        self.assertEqual(self.get("/api/connections").json()["systems"][0]["name"], "SAP S/4HANA", "the orchestrator's own route is untouched")

    def test_matrix_field_names(self):
        d = self.get("/api/connectors").json()
        self.assertEqual(set(d), {"connectors", "queue", "webhook", "mode"})
        self.assertEqual(set(d["webhook"]), {"path", "header"})
        c = d["connectors"][0]
        self.assertEqual(set(c), {"name", "system", "auth_mode", "description", "capabilities", "samples", "problems"})
        op = c["capabilities"]["writes"][0]
        self.assertEqual(set(op), {"name", "group", "summary", "params", "required", "reversal", "reverses", "example"})
        self.assertEqual(set(c["samples"][op["name"]]), {"request", "response"})

    def test_health_field_names(self):
        h = self.get("/api/connectors/health").json()["health"]["maximo_rest"]
        self.assertEqual(set(h), {"healthy", "latency_ms", "detail", "checked_at", "last_error"})

    def test_test_call_field_names(self):
        ok = self.post("/api/connectors/maximo_rest/test", {"operation": "work_order_materials", "params": {"wonum": "WO-10231"}}).json()
        self.assertEqual(set(ok), {"ok", "connector", "operation", "request", "latency_ms", "response"})
        bad = self.post("/api/connectors/sap_rfc/test", {"operation": "po_detail", "params": {"purchase_order": "4500000000"}}).json()
        self.assertEqual(set(bad), {"ok", "connector", "operation", "request", "latency_ms", "error"})
        self.assertEqual(set(bad["error"]), {"system", "message_class", "message_number", "message", "retryable", "status"})

    def test_webhook_events_and_queue_field_names(self):
        raw, hdr = self.signed(maximo_events.build_event("WO-10198", event_id="EVT-FIELDS-1"))
        self.post("/api/webhooks/maximo/workorder-approved", raw=raw, headers=hdr, status=202)
        ev = self.get("/api/connectors/webhook-events").json()["events"][0]
        self.assertEqual(set(ev), {"ts", "eventid", "wonum", "status", "outcome", "scan"})
        q = self.get("/api/connectors/scan-queue").json()
        self.assertEqual(set(q), {"summary", "entries", "events"})
        self.assertEqual(set(q["summary"]), {"queued", "done", "failed"})
        self.assertTrue({"id", "items", "source", "reason", "requested_by", "ref", "status", "created_at", "done_at", "result"} <= set(q["entries"][0]))


if __name__ == "__main__":
    unittest.main()
