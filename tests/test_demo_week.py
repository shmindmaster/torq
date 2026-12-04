"""Demo week: the inbox of a real working week (about 29 proposals, decisions by named approvers with comments, spread over several days),
leaving the hero proposals open for the live demo. Mock systems only.

Run:  python -I tests/test_demo_week.py"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
from test_e2e import Lab  # noqa: E402

from agent import clock, demo_week  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402

HEROES = [("SEAL-3300", "transfer"), ("BRG-6205", "transfer"), ("BRG-6205", "duplicate_item"), ("VFD-ACS580-15", "transfer"), ("IMP-PMP-4X3", "transfer"),
          ("BLT-B68", "transfer"), ("PLC-1756-IB16", "requisition"), ("GSK-SPW-150", "transfer"), ("VLV-BALL-2", "reconciliation_drift")]


class TestDemoWeek(Lab):
    def setUp(self):
        super().setUp()
        self.r = demo_week.seed(self.o)
        self.props = self.o.proposals()["proposals"]

    def tearDown(self):
        clock.thaw()
        super().tearDown()

    def test_a_working_week_of_25_to_31_proposals_with_a_believable_mix(self):
        main = [p for p in self.props if p["type"] != "rebook"]  # each executed transfer also leaves a (blocked, informational) rebook follow-up
        self.assertGreaterEqual(len(main), 25)
        self.assertLessEqual(len(main), 31)
        by = {}
        for p in self.props:
            by[p["status"]] = by.get(p["status"], 0) + 1
        self.assertGreaterEqual(by.get("executed", 0), 6)
        self.assertGreaterEqual(by.get("rejected", 0), 2)
        self.assertEqual(by.get("approved", 0), 1)
        self.assertGreaterEqual(by.get("proposed", 0), 10)
        self.assertEqual(len({p["type"] for p in self.props}) >= 5, True)

    def test_decisions_are_by_named_people_with_comments_across_several_days(self):
        decs = [(p, d) for p in self.props for d in p["decisions"]]
        self.assertGreaterEqual(len(decs), 9)
        self.assertGreaterEqual(len({d["ts"][:10] for _, d in decs}), 4)
        for p, d in decs:
            self.assertTrue(d["reason"], (p["id"], d))
            if not d["who"].startswith("policy:"):
                self.assertIn(d["who"], {"Luis Ortega", "Marcus Bell", "Tom Brennan", "Kevin Doyle", "Dana Whitfield"})
                self.assertTrue(d.get("role"), d)
        reasons = " ".join(d["reason"] for _, d in decs)
        self.assertIn("MOC-4471", reasons)
        self.assertTrue(any(d["decision"] == "reject" for _, d in decs))

    def test_created_timestamps_are_spread_and_precede_the_first_decision(self):
        days = {p["created_at"][:10] for p in self.props}
        self.assertGreaterEqual(len(days), 4)
        for p in self.props:
            if p["decisions"]:
                self.assertLessEqual(p["created_at"], p["decisions"][0]["ts"], p["id"])

    def test_hero_proposals_stay_open_for_the_live_episodes(self):
        for item, typ in HEROES:
            hits = [p for p in self.props if p["item"] == item and p["type"] == typ]
            self.assertTrue(hits, (item, typ))
            self.assertNotIn(hits[0]["status"], ("executed", "rejected", "approved"), (item, typ, hits[0]["status"]))

    def test_executed_work_is_reconciled_and_the_value_record_shows_it(self):
        v = self.o.value()
        self.assertGreater(v["totals"]["executed"]["value"], 0)
        for p in self.props:
            if p["status"] == "executed":
                self.assertTrue(p["execution"]["reconcile"]["ok"], p["id"])

    def test_audit_is_chronological_and_names_the_actors(self):
        rows = self.o.audit.read(100000)
        ts = [r["ts"] for r in rows]
        self.assertEqual(ts, sorted(ts))
        self.assertTrue({"Luis Ortega", "Tom Brennan", "Kevin Doyle"} <= {r["actor"] for r in rows})
        created = [r for r in rows if r["event"] == "proposal_created"]
        self.assertGreaterEqual(len({r["ts"][:10] for r in created}), 4)

    def test_it_refuses_a_real_system(self):
        real = Config(sap_base="https://sap.example.invalid:44300", maximo_base="http://127.0.0.1:1", maximo_apikey="x", sap_user="u", sap_password="p", runtime_dir=self.cfg.runtime_dir)
        with self.assertRaises(AgentError):
            demo_week.guard(real)

    def test_seeding_is_deterministic_in_what_it_decides(self):
        first = sorted((p["item"], p["type"], p["status"]) for p in self.props)
        self.o.reset_demo("tester")
        demo_week.seed(self.o)
        again = sorted((p["item"], p["type"], p["status"]) for p in self.o.proposals()["proposals"])
        self.assertEqual(first, again)


if __name__ == "__main__":
    unittest.main(verbosity=2)
