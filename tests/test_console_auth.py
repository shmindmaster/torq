"""Console access: a per-run token and an origin check on every state-changing (POST) route.

The token is required whenever the console could touch a real system (--allow-real-execute, or SAP/Maximo pointed away from loopback)
or is bound beyond loopback. Another website's page may never call a state-changing route.

Run:  python -I tests/test_console_auth.py"""
import json
import os
import sys
import threading
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import APIKEY, CONSOLE, Config, Lab, Orchestrator  # noqa: E402

from connectors.mocks import maximo_events  # noqa: E402

FOREIGN = {"Origin": "https://evil.example"}


class ConsoleCase(Lab):
    def serve(self, orch=None, **kw):
        srv = CONSOLE.make_server(0, orch or self.o, **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        return srv, f"http://127.0.0.1:{srv.server_address[1]}"


class TestRealExecuteNeedsToken(ConsoleCase):
    def test_every_state_changing_route_refuses_a_caller_without_the_token(self):
        srv, base = self.serve(allow_real_execute=True)
        p = self.pick(self.scan(), "SEAL-3300")
        for path in (f"/api/proposals/{p['id']}/approve", f"/api/proposals/{p['id']}/execute", f"/api/proposals/{p['id']}/reject",
                     f"/api/live/{p['id']}/run", "/api/reset", "/api/scan", "/api/guardrails", "/api/connectors/scan-queue/drain"):
            r = self.http.post(base + path, json={"approver": "Mallory", "dry_run": False, "execute": True})
            self.assertEqual(r.status_code, 401, f"{path}: {r.status_code} {r.text}")
        self.assertEqual(self.o.get(p["id"])["status"], "proposed")

    def test_a_wrong_token_is_refused_and_the_right_one_is_accepted(self):
        srv, base = self.serve(allow_real_execute=True)
        self.assertTrue(srv.token)
        self.assertEqual(self.http.post(base + "/api/scan", json={}, headers={"X-Console-Token": "guess"}).status_code, 401)
        self.assertEqual(self.http.post(base + "/api/scan", json={}, headers={"X-Console-Token": srv.token}).status_code, 200)

    def test_each_run_has_its_own_token(self):
        self.assertNotEqual(self.serve(allow_real_execute=True)[0].token, self.serve(allow_real_execute=True)[0].token)

    def test_the_sign_in_link_sets_a_cookie_the_pages_then_send(self):
        srv, base = self.serve(allow_real_execute=True)
        r = self.http.get(f"{base}/?token={srv.token}", allow_redirects=False)
        self.assertEqual((r.status_code, r.headers["Location"]), (303, "/"))
        self.assertIn("HttpOnly", r.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", r.headers["Set-Cookie"])
        self.assertEqual(self.http.post(base + "/api/scan", json={}, headers={"Origin": base}).status_code, 200)

    def test_a_wrong_sign_in_link_sets_no_cookie(self):
        _, base = self.serve(allow_real_execute=True)
        self.assertNotIn("Set-Cookie", self.http.get(base + "/?token=guess", allow_redirects=False).headers)
        self.assertEqual(self.http.post(base + "/api/scan", json={}).status_code, 401)

    def test_another_origin_is_refused_even_with_the_token(self):
        srv, base = self.serve(allow_real_execute=True)
        r = self.http.post(base + "/api/scan", json={}, headers={**FOREIGN, "X-Console-Token": srv.token})
        self.assertEqual(r.status_code, 403, r.text)

    def test_the_product_ui_on_another_local_port_may_call_with_the_token(self):
        srv, base = self.serve(allow_real_execute=True)
        r = self.http.post(base + "/api/scan", json={}, headers={"Origin": "http://localhost:3000", "X-Console-Token": srv.token})
        self.assertEqual(r.status_code, 200, r.text)

    def test_a_real_system_needs_the_token_even_without_the_flag(self):
        cfg = Config(sap_base="https://sap.example.invalid", sap_user="u", sap_password="p", maximo_base=self.mx_url, maximo_apikey=APIKEY,
                     runtime_dir=os.path.join(self.tmp, "rt-real"))
        srv, base = self.serve(Orchestrator(cfg, allow_real_execute=False))
        self.assertTrue(srv.token)
        self.assertEqual(self.http.post(base + "/api/reset", json={}).status_code, 401)

    def test_binding_beyond_loopback_needs_the_token(self):
        srv, base = self.serve(host="0.0.0.0")
        self.assertEqual(self.http.post(base + "/api/reset", json={}).status_code, 401)

    def test_the_signed_webhook_needs_no_token(self):
        srv, base = self.serve(allow_real_execute=True)
        raw = json.dumps(maximo_events.build_event("WO-1", "BEDFORD")).encode()
        r = self.http.post(base + "/api/webhooks/maximo/workorder-approved", data=raw,
                           headers={maximo_events.SIGNATURE_HEADER: "sha256=" + "0" * 64, "Content-Type": "application/json"})
        self.assertEqual(r.status_code, 401, r.text)  # refused by the signature check, not by the console token
        self.assertNotIn("sign-in", r.text)


class TestMockConsole(ConsoleCase):
    def test_the_bundled_mocks_need_no_token(self):
        srv, base = self.serve()
        self.assertIsNone(srv.token)
        self.assertEqual(self.http.post(base + "/api/scan", json={}).status_code, 200)
        self.assertEqual(self.http.post(base + "/api/scan", json={}, headers={"Origin": "http://localhost:3000"}).status_code, 200)

    def test_another_website_may_not_change_anything(self):
        _, base = self.serve()
        p = self.pick(self.scan(), "SEAL-3300")
        for origin in ("https://evil.example", "null", "http://localhost.evil.example"):
            r = self.http.post(f"{base}/api/proposals/{p['id']}/approve", data=json.dumps({"approver": "Mallory"}),
                               headers={"Origin": origin, "Content-Type": "text/plain"})
            self.assertEqual(r.status_code, 403, f"{origin}: {r.text}")
        self.assertEqual(self.o.get(p["id"])["status"], "proposed")

    def test_the_hosted_demo_is_served_from_its_own_public_origin(self):
        with mock.patch.dict(os.environ, {"TORQ_HOSTED_DEMO": "1"}):
            _, base = self.serve()
            self.assertEqual(self.http.post(base + "/api/scan", json={}, headers={"Origin": "https://demo.example"}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
