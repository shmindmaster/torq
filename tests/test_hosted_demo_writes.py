"""The hosted demo (TORQ_HOSTED_DEMO=1) has no sign-in and one shared state: saving workflows, alert rules and guardrails is refused there and works locally.

Run:  python -I tests/test_hosted_demo_writes.py"""
import json
import os
import shutil
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent.analytics import alerts  # noqa: E402
from agent.workflows import model  # noqa: E402


class HostedDemoWrites(Lab):
    def setUp(self):
        super().setUp()
        saved = {k: os.environ.get(k) for k in ("TORQ_HOSTED_DEMO", "MRO_ALERTS_CONFIG")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in saved.items()])
        self.rules = os.path.join(self.tmp, "alerts.json")
        shutil.copy(alerts.CONFIG_PATH, self.rules)
        os.environ["MRO_ALERTS_CONFIG"] = self.rules
        self.flows = os.path.join(self.tmp, "workflows")
        shutil.copytree(model.WorkflowStore().dir, self.flows)
        srv = CONSOLE.make_server(0, self.o)
        srv.workflow_store = model.WorkflowStore(self.flows, roles={p["role"] for p in self.cfg.profile.people})
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.url = f"http://127.0.0.1:{srv.server_address[1]}"

    def post(self, path, body):
        return self.http.post(self.url + path, json=body, timeout=60)

    def writes(self):
        rule_id = alerts.load_config(self.rules)["rules"][0]["id"]
        with open(os.path.join(self.flows, "rebook_311.json"), encoding="utf-8") as f:
            workflow = {**json.load(f), "name": "Changed by a visitor"}
        return [("/api/workflows/save", {"workflow": workflow}),
                ("/api/analyze/alerts/rules", {"id": rule_id, "enabled": False}),
                (f"/api/analyze/alerts/rules/{rule_id}/delete", {}),
                ("/api/guardrails", {"changes": {"approval_value_threshold": 20000}, "approver": "visitor", "reason": "test"})]

    def snapshot(self):
        files = [self.rules] + [os.path.join(self.flows, n) for n in sorted(os.listdir(self.flows))]
        out = [json.dumps(self.cfg.policy, sort_keys=True)]
        for path in files:
            with open(path, encoding="utf-8") as f:
                out.append(f.read())
        return out

    def test_hosted_demo_refuses_every_shared_write(self):
        os.environ["TORQ_HOSTED_DEMO"] = "1"
        before = self.snapshot()
        for path, body in self.writes():
            r = self.post(path, body)
            self.assertEqual(r.status_code, 400, path)
            self.assertIn("This is the hosted demo", r.json()["error"], path)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.post("/api/guardrails/preview", {"changes": {"approval_value_threshold": 20000}}).status_code, 200)

    def test_a_local_run_saves_them(self):
        os.environ.pop("TORQ_HOSTED_DEMO", None)
        for path, body in self.writes():
            before = self.snapshot()
            r = self.post(path, body)
            self.assertEqual(r.status_code, 200, f"{path}: {r.text}")
            self.assertNotEqual(self.snapshot(), before, path)


if __name__ == "__main__":
    unittest.main()
