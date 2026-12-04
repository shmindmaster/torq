"""Runbooks: one deterministic procedure per proposal type, the executor records which runbook and step it is on, and the console shows them.

Run:  python -I tests/test_runbooks.py"""
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import episodes, runbooks, suite  # noqa: E402

IDS = ["intra_plant_311", "cross_plant_sto", "requisition", "merge_309", "eo_redeploy", "drift_reconcile"]


class TestRunbookFiles(unittest.TestCase):
    def test_six_runbooks_each_with_preconditions_ordered_steps_reversal_and_approval_rule(self):
        rbs = runbooks.load()
        self.assertEqual(sorted(rbs), sorted(IDS))
        for rid, rb in rbs.items():
            self.assertTrue(rb["title"] and rb["preconditions"] and rb["approval_rule"] and rb["reversal"], rid)
            self.assertEqual([s["n"] for s in rb["steps"]], list(range(1, len(rb["steps"]) + 1)), rid)
            for s in rb["steps"]:
                self.assertTrue(s["system"] in ("SAP", "MAXIMO", "AGENT") and s["call"] and s["codes"] and s["title"], (rid, s))

    def test_selection_by_proposal_type_scope_and_flags(self):
        sel = runbooks.select
        self.assertEqual(sel({"type": "transfer", "scope": "intra_plant", "flags": []})["id"], "intra_plant_311")
        self.assertEqual(sel({"type": "transfer", "scope": "cross_plant", "flags": []})["id"], "cross_plant_sto")
        self.assertEqual(sel({"type": "transfer", "scope": "cross_plant", "flags": ["EXCESS_OBSOLETE"]})["id"], "eo_redeploy")
        self.assertEqual(sel({"type": "requisition", "flags": []})["id"], "requisition")
        self.assertEqual(sel({"type": "duplicate_item", "flags": []})["id"], "merge_309")
        self.assertEqual(sel({"type": "reconciliation_drift", "flags": []})["id"], "drift_reconcile")
        self.assertIsNone(sel({"type": "eo_review", "flags": []}))

    def test_step_labels(self):
        rb = runbooks.load()["cross_plant_sto"]
        self.assertEqual(runbooks.label(rb, "SAP_GI_641")["step"], "4 of " + str(len(rb["steps"])))
        self.assertEqual(runbooks.label(rb, "SAP_REVERSE_641")["step"], "reversal")
        self.assertIsNone(runbooks.label(rb, "UNKNOWN_CODE"))


class TestExecutorRecordsTheRunbook(Lab):
    def test_every_step_of_every_episode_is_labelled_with_its_runbook_step(self):
        for eid in ("E1", "E4", "E5", "E6", "E9", "E10"):
            suite.run_episode(self.o, episodes.get(eid))
            for p in self.o.proposals()["proposals"]:
                ex = p["execution"]
                if not ex["steps"]:
                    continue
                self.assertTrue(ex.get("runbook", {}).get("id") in IDS, (eid, p["id"]))
                for s in ex["steps"]:
                    if s["step"] in ("FAILED",):
                        continue
                    self.assertTrue(s.get("runbook_step"), (eid, p["item"], s["step"]))
                    self.assertEqual(s["runbook_step"]["runbook"], ex["runbook"]["id"])

    def test_dry_run_also_records_the_runbook(self):
        p = self.pick(self.scan(), "SEAL-3300")
        r = self.o.approve(p["id"], "Marcus Bell", "plan", execute=True, dry_run=True)
        self.assertEqual(r["execution"]["runbook"]["id"], "cross_plant_sto")
        self.assertTrue(all(s.get("runbook_step") for s in r["execution"]["steps"]))


class TestConsoleRunbooks(Lab):
    def test_routes_and_nav(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        d = self.http.get(base + "/api/runbooks").json()
        self.assertEqual(sorted(r["id"] for r in d["runbooks"]), sorted(IDS))
        one = self.http.get(base + "/api/runbooks/merge_309").json()
        self.assertEqual(one["steps"][0]["n"], 1)
        self.assertEqual(self.http.get(base + "/api/runbooks/nope").status_code, 404)
        self.assertIn('data-r="runbooks"', self.http.get(base + "/").text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
