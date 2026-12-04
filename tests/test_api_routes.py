"""JSON API for the separate product UI (Next.js app calling this console on :8765): episode reset, CORS for local origins, and docs/API.md listing every route.

Run:  python -I tests/test_api_routes.py"""
import os
import re
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402


class TestApi(Lab):
    def base(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_episode_reset_on_the_mock_restores_the_start_state_and_rescans(self):
        base = self.base()
        p = self.pick(self.scan(), "SEAL-3300")
        self.o.approve(p["id"], "Marcus Bell", "x", execute=True, dry_run=False)
        r = self.http.post(base + "/api/episodes/E4/reset", json={})
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual((d["mode"], d["reset"], d["episode"]), ("mock", True, "E4"))
        again = self.pick(self.o.proposals()["proposals"], "SEAL-3300")
        self.assertEqual(again["status"], "proposed")

    def test_unknown_episode_is_a_400(self):
        self.assertEqual(self.http.post(self.base() + "/api/episodes/E99/reset", json={}).status_code, 400)

    def test_browser_apps_on_localhost_may_call_the_api_and_others_may_not(self):
        base = self.base()
        ok = self.http.get(base + "/api/overview", headers={"Origin": "http://localhost:3000"})
        self.assertEqual(ok.headers.get("Access-Control-Allow-Origin"), "http://localhost:3000")
        self.assertNotIn("Access-Control-Allow-Origin", self.http.get(base + "/api/overview", headers={"Origin": "https://evil.example"}).headers)
        pre = self.http.options(base + "/api/proposals/P-X/approve", headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        self.assertEqual(pre.status_code, 204)
        self.assertIn("POST", pre.headers["Access-Control-Allow-Methods"])
        self.assertIn("content-type", pre.headers["Access-Control-Allow-Headers"].lower())

    def test_api_doc_lists_every_route_the_console_serves(self):
        with open(os.path.join(LAB, "docs", "API.md"), encoding="utf-8") as f:
            doc = f.read()
        documented = set(re.findall(r"^### (GET|POST) (/\S+)", doc, re.M))
        for meth, path in [("GET", "/api/overview"), ("GET", "/api/proposals"), ("GET", "/api/proposals/{id}"), ("POST", "/api/proposals/{id}/approve"), ("POST", "/api/proposals/{id}/reject"),
                           ("POST", "/api/proposals/{id}/execute"), ("GET", "/api/proposals/{id}/trace"), ("GET", "/api/audit"), ("GET", "/api/connections"), ("GET", "/api/policy"),
                           ("GET", "/api/kpis"), ("GET", "/api/profile"), ("GET", "/api/value"), ("GET", "/api/harmonize"), ("GET", "/api/drift"), ("POST", "/api/materials/check"), ("POST", "/api/scan"),
                           ("POST", "/api/reset"), ("GET", "/api/episodes"), ("POST", "/api/episodes/{id}/reset"), ("POST", "/api/suite/run"), ("POST", "/api/suite/precheck"),
                           ("GET", "/api/demo/fault"), ("POST", "/api/demo/fault"), ("POST", "/api/demo/week"), ("GET", "/api/runbooks"), ("GET", "/api/runbooks/{id}"),
                           ("GET", "/api/exceptions"), ("GET", "/api/guardrails"), ("POST", "/api/guardrails/preview"), ("POST", "/api/guardrails"),
                           ("GET", "/api/docs/{id}/{file}"), ("GET", "/api/fulfilment/{id}/{file}"), ("GET", "/api/interfaces"), ("GET", "/api/datamap"), ("GET", "/api/approaches"), ("GET", "/api/gotchas")]:
            self.assertIn((meth, path), documented, f"{meth} {path} missing from docs/API.md")


if __name__ == "__main__":
    unittest.main(verbosity=2)
