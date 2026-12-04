"""Guardrails: policy.json as editable guardrails, a live what-if that re-scores the inbox without saving, and an audited save.

Run:  python -I tests/test_guardrails.py"""
import json
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import APIKEY, CONSOLE, Lab  # noqa: E402

from agent import guardrails  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.orchestrator import AgentError, Orchestrator  # noqa: E402


class TestGuardrails(Lab):
    def test_current_values_and_bounds(self):
        g = self.o.guardrails()
        v = g["values"]
        self.assertEqual((v["approval_value_threshold"], v["always_approve_criticality"], v["eo_idle_months"]), (5000, ["A"], 18))
        self.assertEqual((v["auto_approve"]["max_value"], v["auto_approve"]["criticality"]), (500, ["C"]))
        self.assertTrue(g["fields"] and all({"key", "label", "kind", "help"} <= set(f) for f in g["fields"]))

    def test_preview_shows_which_proposals_change_route_and_saves_nothing(self):
        self.scan()
        before = json.dumps(self.cfg.policy, sort_keys=True)
        n_audit = len(self.audit(event="guardrails_saved"))
        res = self.o.guardrails_preview({"auto_approve": {"criticality": ["B", "C"]}})
        ch = {c["item"]: c for c in res["changes"] if c["type"] == "transfer"}
        self.assertEqual((ch["BRG-6205"]["from"], ch["BRG-6205"]["to"]), ("human approval (default review)", "auto-approve"))
        self.assertNotIn("SEAL-3300", ch)  # criticality A stays mandatory
        self.assertGreater(res["unchanged"], 3)
        self.assertEqual(json.dumps(self.cfg.policy, sort_keys=True), before)
        self.assertEqual(len(self.audit(event="guardrails_saved")), n_audit)
        self.assertEqual(self.o.get(ch["BRG-6205"]["id"])["approval"]["auto_approvable"], False)  # stored proposals untouched

    def test_dropping_criticality_a_from_the_always_approve_list_moves_the_critical_seal(self):
        self.scan()
        res = self.o.guardrails_preview({"always_approve_criticality": []})
        seal = next(c for c in res["changes"] if c["item"] == "SEAL-3300")
        self.assertEqual(seal["from"], "human approval (mandatory)")
        self.assertEqual(seal["to"], "human approval (default review)")
        self.assertTrue(seal["reasons_after"])

    def test_a_longer_eo_window_drops_the_excess_and_obsolete_proposals(self):
        props = self.scan()
        eo = {p["id"] for p in props if p["type"] == "eo_review"}
        self.assertTrue(eo)
        res = self.o.guardrails_preview({"eo_idle_months": 100})
        self.assertEqual({g["id"] for g in res["gone"]} & eo, eo)
        self.assertTrue(all(g["type"] == "eo_review" for g in res["gone"]))

    def test_invalid_values_are_refused(self):
        for bad in ({"approval_value_threshold": -1}, {"always_approve_criticality": ["Z"]}, {"eo_idle_months": 0}, {"auto_approve": {"max_value": "lots"}}, {"unknown_key": 1}):
            with self.assertRaises(AgentError, msg=str(bad)):
                self.o.guardrails_preview(bad)

    def test_save_needs_a_reason_writes_an_audit_entry_and_survives_a_restart(self):
        self.scan()
        with self.assertRaises(AgentError):
            self.o.guardrails_save({"approval_value_threshold": 20000}, "Marcus Bell", "")
        out = self.o.guardrails_save({"approval_value_threshold": 20000}, "Marcus Bell", "Raise the limit for the Q1 turnaround")
        self.assertEqual(self.o.cfg.policy["approval_value_threshold"], 20000)
        ev = self.audit(event="guardrails_saved")[0]
        self.assertEqual((ev["actor"], ev["role"], ev["reason"]), ("Marcus Bell", "Maintenance Manager", "Raise the limit for the Q1 turnaround"))
        self.assertEqual((ev["before"]["approval_value_threshold"], ev["after"]["approval_value_threshold"]), (5000, 20000))
        self.assertTrue(out["changed"])
        vfd = self.pick(self.o.proposals()["proposals"], "VFD-ACS580-15")
        self.assertNotIn("threshold", " ".join(vfd["approval"]["reasons"]))  # the inbox was re-scored
        cfg2 = Config(sap_base=self.sap_url, maximo_base=self.mx_url, maximo_apikey=APIKEY, runtime_dir=self.cfg.runtime_dir)
        self.assertEqual(Orchestrator(cfg2).cfg.policy["approval_value_threshold"], 20000)
        with open(os.path.join(LAB, "config", "policy.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["approval_value_threshold"], 5000)  # repo file untouched

    def test_a_demo_reset_returns_the_guardrails_to_the_shipped_policy(self):
        self.o.guardrails_save({"approval_value_threshold": 20000}, "Marcus Bell", "temporary")
        self.o.reset_demo("tester")
        self.assertEqual(self.o.cfg.policy["approval_value_threshold"], 5000)
        self.assertFalse(self.o.guardrails()["overridden"])

    def test_routes(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        self.scan()
        self.assertEqual(self.http.get(base + "/api/guardrails").json()["values"]["eo_idle_months"], 18)
        r = self.http.post(base + "/api/guardrails/preview", json={"changes": {"approval_value_threshold": 50}})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["changes"])
        self.assertEqual(self.http.post(base + "/api/guardrails/preview", json={"changes": {"eo_idle_months": -3}}).status_code, 400)
        s = self.http.post(base + "/api/guardrails", json={"changes": {"eo_idle_months": 24}, "approver": "Marcus Bell", "reason": "match the audit policy"})
        self.assertEqual(s.status_code, 200, s.text)
        self.assertEqual(self.http.get(base + "/api/policy").json()["eo_idle_months"], 24)


if __name__ == "__main__":
    unittest.main(verbosity=2)
