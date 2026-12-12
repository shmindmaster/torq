"""Live execution mission control (console/live): the step list, the stock the systems now show, and the document chain, from the stored proposal and
the audit log, while an execution runs, after it, and when compensation unwinds it. Both mocks and the console run in-process on ephemeral ports.

Run:  python -m pytest tests/test_live.py -q"""
import os
import sys
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
from connector_lab import ConnectorLab  # noqa: E402

from console.live import model  # noqa: E402


def step(n, code, status="ok", system="SAP", doc=None, **kw):
    return {"n": n, "step": code, "system": system, "action": code.lower(), "status": status, "doc": doc, "ts": f"2026-12-02T10:00:{n:02d}+00:00", "before": None, "after": None, "detail": "", **kw}


class StepModelTests(unittest.TestCase):
    PLAN = [("PRECHECK", "Re-read balances", "AGENT"), ("SAP_PO_CREATE", "Create STO", "SAP"), ("SAP_DELIVERY", "Delivery", "SAP"), ("RECONCILE", "Reconcile", "AGENT")]

    def build(self, steps, state):
        return model.build_steps(self.PLAN, steps, state)

    def test_before_the_run_everything_is_pending(self):
        rows = self.build([], "waiting")
        self.assertEqual([r["status"] for r in rows], ["pending"] * 4)

    def test_the_next_step_is_calling_while_the_run_is_going(self):
        rows = self.build([step(1, "PRECHECK", system="AGENT"), step(2, "SAP_PO_CREATE", doc={"type": "PurchaseOrder UB", "number": "4500000101", "year": None})], "running")
        self.assertEqual([r["status"] for r in rows], ["posted", "posted", "calling", "pending"])
        self.assertEqual(rows[1]["doc"]["number"], "4500000101")
        self.assertEqual([r["code"] for r in rows], ["PRECHECK", "SAP_PO_CREATE", "SAP_DELIVERY", "RECONCILE"])

    def test_a_dry_run_step_is_simulated(self):
        rows = self.build([step(1, "PRECHECK", system="AGENT"), step(2, "SAP_PO_CREATE", status="dry_run")], "dry_run")
        self.assertEqual([r["status"] for r in rows[:2]], ["posted", "simulated"])

    def test_a_failure_skips_the_rest_and_the_reversals_follow_in_order(self):
        steps = [step(1, "PRECHECK", system="AGENT"), step(2, "SAP_PO_CREATE", doc={"type": "PurchaseOrder UB", "number": "45", "year": None}),
                 step(3, "FAILED", status="failed", system="AGENT", detail="boom"),
                 step(4, "SAP_PO_DELETE", status="compensated", doc={"type": "PurchaseOrder deleted", "number": "45", "year": None})]
        rows = self.build(steps, "compensated")
        self.assertEqual([(r["code"], r["status"], r["phase"]) for r in rows],
                         [("PRECHECK", "posted", "forward"), ("SAP_PO_CREATE", "posted", "forward"), ("SAP_DELIVERY", "skipped", "forward"), ("RECONCILE", "skipped", "forward"),
                          ("FAILED", "failed", "failure"), ("SAP_PO_DELETE", "reversed", "compensation")])
        self.assertEqual(rows[4]["detail"], "boom")

    def test_a_reversal_that_fails_is_reported_as_failed(self):
        rows = self.build([step(1, "PRECHECK", system="AGENT"), step(2, "FAILED", status="failed", system="AGENT"), step(3, "SAP_PO_DELETE", status="failed")], "failed")
        self.assertEqual(rows[-1]["status"], "failed")
        self.assertEqual(rows[-1]["phase"], "compensation")

    def test_steps_outside_the_plan_are_kept_in_place(self):
        rows = self.build([step(1, "PRECHECK", system="AGENT"), step(2, "MX_REUSE", system="MAXIMO")], "running")
        self.assertEqual([r["code"] for r in rows][:2], ["PRECHECK", "MX_REUSE"])

    def test_latency_and_calls_are_attributed_to_the_step_that_made_them(self):
        audit = [{"event": "execution_started"}, {"event": "http", "ms": 12}, {"event": "http", "ms": 8}, {"event": "step", "n": 1},
                 {"event": "http", "ms": 30}, {"event": "step", "n": 2}, {"event": "http", "ms": 5}]
        by_step, in_flight = model.attribute_calls(audit)
        self.assertEqual(by_step, {1: {"calls": 2, "latency_ms": 20}, 2: {"calls": 1, "latency_ms": 30}})
        self.assertEqual(in_flight, {"calls": 1, "latency_ms": 5})

    def test_only_the_latest_execution_attempt_counts(self):
        audit = [{"event": "execution_started"}, {"event": "http", "ms": 99}, {"event": "step", "n": 1}, {"event": "execution_started"}, {"event": "http", "ms": 4}, {"event": "step", "n": 1}]
        by_step, _ = model.attribute_calls(audit)
        self.assertEqual(by_step, {1: {"calls": 1, "latency_ms": 4}})


class LiveSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.lab = ConnectorLab().start()
        props = self.lab.scan()
        self.sto = next(p for p in props if p["item"] == "SEAL-3300" and p["type"] == "transfer")
        self.intra = next(p for p in props if p["item"] == "BRG-6205" and p["type"] == "transfer")

    def tearDown(self):
        self.lab.stop()

    def snap(self, pid):
        r = self.lab.get(f"/api/live/{pid}")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_a_proposal_that_has_not_run_shows_the_plan_as_pending(self):
        s = self.snap(self.sto["id"])
        self.assertEqual(s["run"]["state"], "waiting")
        self.assertEqual([r["code"] for r in s["steps"]], ["PRECHECK", "SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"])
        self.assertTrue(all(r["status"] == "pending" for r in s["steps"]))
        self.assertEqual([n["id"] for n in s["chain"]], ["po", "delivery", "gi641", "gr101", "invuse"])
        self.assertTrue(all(n["state"] == "pending" for n in s["chain"]))
        self.assertTrue(s["can_run"])
        self.assertFalse(s["polling"]["done"])

    def test_the_stock_panel_shows_what_both_systems_hold_now(self):
        s = self.snap(self.sto["id"])
        rows = {(r["system"], r["location"]): r for r in s["stock"]}
        self.assertEqual(rows[("SAP", "1710/171A")]["now"], 9)
        self.assertEqual(rows[("SAP", "1720/172A")]["now"], 0)
        self.assertEqual(rows[("MAXIMO", "BEDFORD/CENTRAL")]["now"], 9)
        self.assertEqual(rows[("MAXIMO", "NASHUA/NASH-MAIN")]["now"], 0)
        self.assertTrue(all(r["before"] is None for r in s["stock"]))
        self.assertEqual(rows[("SAP", "1710/171A")]["label"], "Pasadena Works / Main Stores")

    def test_a_completed_sto_shows_documents_latency_reference_and_stock_before_and_after(self):
        self.lab.orch.approve(self.sto["id"], "Marcus Bell", "test", execute=True, dry_run=False)
        s = self.snap(self.sto["id"])
        p = self.lab.orch.get(self.sto["id"])
        self.assertEqual(s["run"]["state"], "completed")
        self.assertEqual(s["run"]["xblnr"], f"{p['key']}01")
        self.assertTrue(s["polling"]["done"])
        self.assertTrue(all(r["status"] == "posted" for r in s["steps"]), [r["status"] for r in s["steps"]])
        docs = {r["code"]: r["doc"]["number"] for r in s["steps"] if r["doc"]}
        self.assertEqual(set(docs), {"SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE"})
        for r in s["steps"]:
            self.assertTrue(r["ts"])
            self.assertIn(r["system"], ("SAP", "MAXIMO", "AGENT"))
        timed = [r for r in s["steps"] if r["code"] != "RECONCILE"]
        self.assertTrue(all(r["calls"] >= 1 and r["latency_ms"] >= 0 for r in timed))
        rows = {(r["system"], r["location"]): r for r in s["stock"]}
        self.assertEqual((rows[("SAP", "1710/171A")]["before"], rows[("SAP", "1710/171A")]["now"], rows[("SAP", "1710/171A")]["delta"]), (9, 5, -4))
        self.assertEqual((rows[("SAP", "1720/172A")]["before"], rows[("SAP", "1720/172A")]["now"], rows[("SAP", "1720/172A")]["delta"]), (0, 4, 4))
        self.assertEqual((rows[("MAXIMO", "BEDFORD/CENTRAL")]["before"], rows[("MAXIMO", "BEDFORD/CENTRAL")]["now"]), (9, 5))
        self.assertEqual((rows[("MAXIMO", "NASHUA/NASH-MAIN")]["before"], rows[("MAXIMO", "NASHUA/NASH-MAIN")]["now"]), (0, 4))
        chain = {n["id"]: n for n in s["chain"]}
        self.assertEqual([n["state"] for n in s["chain"]], ["posted"] * 5)
        self.assertEqual(chain["po"]["doc"], docs["SAP_PO_CREATE"])
        self.assertEqual(chain["gi641"]["doc"], docs["SAP_GI_641"])
        self.assertEqual(chain["invuse"]["doc"], docs["MX_INVUSE_CREATE"])

    def test_an_intra_plant_run_has_the_short_chain(self):
        self.lab.orch.approve(self.intra["id"], "Marcus Bell", "test", execute=True, dry_run=False)
        s = self.snap(self.intra["id"])
        self.assertEqual([n["id"] for n in s["chain"]], ["m311", "invuse"])
        self.assertEqual([r["code"] for r in s["steps"]], ["PRECHECK", "SAP_311", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"])
        self.assertEqual([n["state"] for n in s["chain"]], ["posted", "posted"])

    def test_a_dry_run_is_simulated_and_moves_no_stock(self):
        self.lab.orch.approve(self.sto["id"], "Marcus Bell", "test", execute=True, dry_run=True)
        s = self.snap(self.sto["id"])
        self.assertEqual(s["run"]["state"], "dry_run")
        self.assertTrue(s["run"]["dry_run"])
        self.assertIn("simulated", [r["status"] for r in s["steps"]])
        rows = {(r["system"], r["location"]): r for r in s["stock"]}
        self.assertEqual(rows[("SAP", "1710/171A")]["now"], 9)

    def test_a_failure_unwinds_visibly_and_the_stock_returns(self):
        self.lab.inject("maximo", "create")
        try:
            self.lab.orch.approve(self.sto["id"], "Marcus Bell", "test", execute=True, dry_run=False)
        except Exception:  # noqa: BLE001  the executor reports the failed run by state, not by raising
            pass
        s = self.snap(self.sto["id"])
        self.assertEqual(s["run"]["state"], "compensated")
        phases = [(r["code"], r["status"], r["phase"]) for r in s["steps"]]
        fail_at = [i for i, x in enumerate(phases) if x[2] == "failure"]
        self.assertEqual(len(fail_at), 1)
        comp = [x for x in phases if x[2] == "compensation"]
        self.assertEqual([c[0] for c in comp], ["SAP_REVERSE_101", "SAP_REVERSE_641", "SAP_DELIVERY_NOTE", "SAP_PO_DELETE"])
        self.assertTrue(all(c[1] == "reversed" for c in comp))
        chain = {n["id"]: n for n in s["chain"]}
        self.assertEqual(chain["gr101"]["state"], "reversed")
        self.assertTrue(chain["gr101"]["reversal"]["number"])
        self.assertEqual(chain["gi641"]["state"], "reversed")
        self.assertEqual(chain["delivery"]["state"], "left_open")
        self.assertEqual(chain["po"]["state"], "reversed")
        self.assertEqual(chain["invuse"]["state"], "failed")
        rows = {(r["system"], r["location"]): r for r in s["stock"]}
        self.assertEqual(rows[("SAP", "1710/171A")]["now"], 9)
        self.assertEqual(rows[("SAP", "1720/172A")]["now"], 0)

    def test_a_merge_proposal_has_its_own_plan_and_stock_lines(self):
        merge = next(p for p in self.lab.scan() if p["type"] == "duplicate_item")
        s = self.snap(merge["id"])
        self.assertEqual(s["steps"][0]["code"], "PRECHECK")
        self.assertIn("SAP_309", [r["code"] for r in s["steps"]])
        self.assertIn("MX_ITEM_PENDOBS", [r["code"] for r in s["steps"]])
        self.assertTrue(any(r["item"] == merge["merge"]["survivor"] for r in s["stock"]))
        self.lab.orch.approve(merge["id"], "Tom Brennan", "test", execute=True, dry_run=False)
        s = self.snap(merge["id"])
        self.assertEqual(s["run"]["state"], "completed")
        self.assertTrue(all(r["status"] == "posted" for r in s["steps"]))
        dup = next(r for r in s["stock"] if r["system"] == "SAP" and r["item"] == merge["merge"]["retire"][0])
        self.assertEqual(dup["now"], 0)

    def test_viewing_adds_nothing_to_the_audit_log(self):
        self.lab.orch.approve(self.sto["id"], "Marcus Bell", "test", execute=True, dry_run=False)
        before = len(self.lab.orch.audit.read(100000))
        self.snap(self.sto["id"])
        self.lab.get(f"/api/eam/invuse/{self.lab.mx.state.d['invuse'][0]['invusenum']}")
        self.assertEqual(len(self.lab.orch.audit.read(100000)), before)

    def test_unknown_proposal_is_404(self):
        self.assertEqual(self.lab.get("/api/live/P-NOPE").status_code, 404)
        self.assertEqual(self.lab.get("/live/P-NOPE").status_code, 404)

    def test_the_page_and_the_index_load(self):
        r = self.lab.get(f"/live/{self.sto['id']}")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.sto["id"], r.text)
        self.assertIn("/api/live/", r.text)
        idx = self.lab.get("/api/live").json()
        self.assertIn(self.sto["id"], [x["id"] for x in idx["proposals"]])
        self.assertEqual(self.lab.get("/live").status_code, 200)


class LiveRunTests(unittest.TestCase):
    def setUp(self):
        self.lab = ConnectorLab().start()
        self.sto = next(p for p in self.lab.scan() if p["item"] == "SEAL-3300" and p["type"] == "transfer")

    def tearDown(self):
        self.lab.stop()

    def wait_done(self, pid, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            s = self.lab.get(f"/api/live/{pid}").json()
            if s["polling"]["done"]:
                return s
            time.sleep(0.05)
        self.fail("run did not finish")

    def test_run_requires_an_approver(self):
        r = self.lab.post(f"/api/live/{self.sto['id']}/run", {"dry_run": True, "approver": ""})
        self.assertEqual(r.status_code, 400)

    def test_run_executes_in_the_background_and_the_page_can_poll_partial_progress(self):
        r = self.lab.post(f"/api/live/{self.sto['id']}/run", {"approver": "Marcus Bell", "dry_run": False, "pace_ms": 40})
        self.assertEqual(r.status_code, 202, r.text)
        seen_calling, seen_partial = False, False
        end = time.time() + 60
        while time.time() < end:
            s = self.lab.get(f"/api/live/{self.sto['id']}").json()
            states = [x["status"] for x in s["steps"]]
            seen_calling |= "calling" in states
            seen_partial |= "posted" in states and "pending" in states
            if s["polling"]["done"]:
                break
            time.sleep(0.03)
        self.assertTrue(seen_calling, "never saw a step in the calling state")
        self.assertTrue(seen_partial, "never saw a partly finished run")
        self.assertEqual(s["run"]["state"], "completed")
        self.assertEqual(self.lab.orch.get(self.sto["id"])["status"], "executed")
        self.assertNotIn("call", vars(self.lab.orch.sap), "pacing must be removed after the run")
        self.assertNotIn("call", vars(self.lab.orch.maximo))

    def test_run_with_an_injected_failure_ends_compensated(self):
        inj = self.lab.post(f"/api/live/{self.sto['id']}/inject", {"system": "maximo", "op": "create"})
        self.assertEqual(inj.status_code, 200, inj.text)
        self.lab.post(f"/api/live/{self.sto['id']}/run", {"approver": "Marcus Bell", "dry_run": False, "pace_ms": 0})
        s = self.wait_done(self.sto["id"])
        self.assertEqual(s["run"]["state"], "compensated")
        self.assertIn("reversed", [x["status"] for x in s["steps"]])

    def test_injection_only_accepts_known_operations_on_mock_systems(self):
        self.assertEqual(self.lab.post(f"/api/live/{self.sto['id']}/inject", {"system": "maximo", "op": "drop_database"}).status_code, 400)
        self.assertEqual(self.lab.post(f"/api/live/{self.sto['id']}/inject", {"system": "sap", "op": "pgi"}).status_code, 200)

    def test_a_proposal_that_cannot_run_reports_why(self):
        self.lab.orch.reject(self.sto["id"], "Marcus Bell", "no")
        r = self.lab.post(f"/api/live/{self.sto['id']}/run", {"approver": "Marcus Bell", "dry_run": True})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
