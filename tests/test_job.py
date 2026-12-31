"""Job view for one proposal: owner type, step state, recorded audit time/person, and whose turn it is.

Covers the pure builder in agent/job.py across every required state (pending approval, approved/dry run,
rejected, executed, failed and compensated, reconcile mismatch, and non-transfer types) plus the existing
console JSON API route (/api/proposals/{id}).

Run:  python -I tests/test_job.py"""
import copy
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import job  # noqa: E402
from agent.profile import Profile  # noqa: E402

VALID_OWNERS = {"torq_agent", "planner", "storeroom", "technician"}
VALID_STATES = {"done", "now", "waiting", "failed", "undone"}


def _by_id(j):
    return {s["id"]: s for s in j["steps"]}


def _transfer_proposal(status="proposed", scope="cross_plant", approver_role="maintenance_manager",
                       approver_name="Marcus Bell", approver_title="Maintenance Manager",
                       decisions=None, execution=None):
    return {
        "id": "P-TEST0001",
        "key": "TESTKEY00001",
        "type": "transfer",
        "scope": scope,
        "actionable": True,
        "status": status,
        "created_at": "2026-12-02T09:00:00+00:00",
        "as_of": "2026-12-02",
        "item": "SEAL-3300",
        "description": "Mechanical Seal",
        "criticality": "A",
        "uom": "EA",
        "qty": 4,
        "value": 2560.0,
        "from": {"site": "BEDFORD", "storeroom": "CENTRAL", "plant": "1710", "sloc": "171A"},
        "to": {"site": "NASHUA", "storeroom": "GEISMAR", "plant": "1720", "sloc": "172A"},
        "summary": "Move 4 x SEAL-3300 CENTRAL -> GEISMAR (cross-plant STO), WO-2026-104 due in 2 d",
        "reasons": ["GEISMAR: current 0, reserved 4, available -4 (safety stock 2)."],
        "approval": {
            "required": True,
            "auto_approvable": False,
            "reasons": ["Criticality A item: human approval is always required."],
            "approver": {"name": approver_name, "role": approver_role, "title": approver_title},
        },
        "risk": {"score": 15.0, "level": "high", "days_to_due": 2, "wonum": "WO-2026-104", "lead_time_days": 14},
        "decisions": list(decisions or []),
        "execution": execution or {"status": "none", "dry_run": None, "started_at": None, "finished_at": None, "attempt": 0, "steps": [], "reconcile": None},
    }


def _base_audit(pid="P-TEST0001"):
    return [
        {"ts": "2026-12-02T09:00:00.100+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_started"},
        {"ts": "2026-12-02T09:00:01.200+00:00", "run": "run1", "actor": "scan-bot", "event": "proposal_created", "proposal": pid},
        {"ts": "2026-12-02T09:00:01.500+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_completed"},
    ]


class TestJobPure(unittest.TestCase):
    def setUp(self):
        self.profile = Profile()

    def assertInvariants(self, j):
        self.assertIn("turn", j)
        self.assertTrue(j["turn"]["line"])
        self.assertEqual(j["counts"]["total"], len(j["steps"]))
        for st in VALID_STATES:
            self.assertEqual(j["counts"][st], sum(1 for s in j["steps"] if s["state"] == st))
        self.assertLessEqual(j["counts"]["now"], 1, "at most one step is 'now'")
        for idx, s in enumerate(j["steps"], 1):
            self.assertEqual(s["n"], idx)
            self.assertIn(s["owner_type"], VALID_OWNERS)
            self.assertIn(s["state"], VALID_STATES)
            self.assertTrue(s["owner_label"])
            self.assertTrue(s["state_label"])
            if s["owner_type"] == "technician":
                self.assertNotEqual(s["state"], "done")
                self.assertFalse(s["recorded_in_torq"])
                self.assertIn("waiting on technician, not recorded in torq", s["detail"].lower())
                self.assertIsNone(s["ts"])
                self.assertIsNone(s["person"])

    def test_pending_approval_planner_and_storeroom_owners(self):
        p = _transfer_proposal(status="proposed")
        audit = _base_audit()
        p_copy, a_copy = copy.deepcopy(p), copy.deepcopy(audit)
        j = job.build(p, audit, profile=self.profile)
        self.assertEqual(p, p_copy, "build() must not mutate proposal")
        self.assertEqual(audit, a_copy, "build() must not mutate audit rows")
        self.assertInvariants(j)

        by = _by_id(j)
        for sid in ("scan", "detect", "propose", "govern"):
            self.assertEqual((by[sid]["owner_type"], by[sid]["state"]), ("torq_agent", "done"))
            self.assertEqual(by[sid]["person"], "scan-bot")
            self.assertTrue(by[sid]["ts"])
        self.assertEqual(by["scan"]["ts"], "2026-12-02T09:00:01.500+00:00")
        self.assertEqual((by["approval"]["owner_type"], by["approval"]["state"]), ("planner", "now"))
        self.assertIsNone(by["approval"]["ts"])
        self.assertIsNone(by["approval"]["person"])
        self.assertEqual(by["approval"]["assigned_to"]["name"], "Marcus Bell")
        self.assertEqual((by["storeroom_release"]["owner_type"], by["storeroom_release"]["state"]), ("storeroom", "waiting"))
        self.assertEqual(by["SAP_PO_CREATE"]["state"], "waiting")
        self.assertEqual(by["MX_INVUSE_COMPLETE"]["state"], "waiting")
        self.assertEqual(by["RECONCILE"]["state"], "waiting")
        self.assertEqual(by["audit"]["state"], "waiting")
        self.assertEqual((by["physical_issue"]["owner_type"], by["physical_issue"]["state"]), ("technician", "waiting"))
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertIn("Marcus Bell", j["turn"]["line"])

        # Storeroom lead as named approver maps approval owner to storeroom.
        p_sr = _transfer_proposal(status="proposed", scope="intra_plant", approver_role="storeroom_lead",
                                  approver_name="Luis Ortega", approver_title="Storeroom Lead")
        j_sr = job.build(p_sr, audit, profile=self.profile)
        self.assertInvariants(j_sr)
        self.assertEqual(_by_id(j_sr)["approval"]["owner_type"], "storeroom")
        self.assertEqual(j_sr["turn"]["owner_type"], "storeroom")

    def test_missing_audit_leaves_time_and_person_none(self):
        p = _transfer_proposal(status="proposed")
        j = job.build(p, audit_rows=[], profile=self.profile)
        self.assertInvariants(j)
        for s in j["steps"]:
            self.assertIsNone(s["ts"])
            self.assertIsNone(s["person"])

    def test_demo_reset_scopes_audit_events_to_current_run(self):
        p = _transfer_proposal(status="proposed")
        audit = [
            {"ts": "2026-12-01T06:00:00+00:00", "run": "same", "actor": "old-bot", "event": "proposal_created", "proposal": p["id"]},
            {"ts": "2026-12-01T06:05:00+00:00", "run": "same", "actor": "old-user", "event": "decision", "proposal": p["id"], "decision": "approve", "reason": "stale"},
            {"ts": "2026-12-02T08:00:00+00:00", "run": "same", "actor": "admin", "event": "demo_reset"},
            {"ts": "2026-12-02T09:00:00+00:00", "run": "same", "actor": "new-bot", "event": "scan_started"},
            {"ts": "2026-12-02T09:00:01+00:00", "run": "same", "actor": "new-bot", "event": "proposal_created", "proposal": p["id"]},
            {"ts": "2026-12-02T09:00:02+00:00", "run": "same", "actor": "new-bot", "event": "scan_completed"},
        ]
        j = job.build(p, audit, profile=self.profile)
        self.assertInvariants(j)
        by = _by_id(j)
        self.assertEqual(by["scan"]["person"], "new-bot")
        self.assertEqual(by["detect"]["person"], "new-bot")
        self.assertEqual(by["approval"]["state"], "now")
        self.assertIsNone(by["approval"]["person"])

    def test_approved_and_dry_run_do_not_mark_postings_done(self):
        p = _transfer_proposal(
            status="dry_run_done",
            scope="intra_plant",
            decisions=[{"who": "Marcus Bell", "ts": "2026-12-02T10:00:00+00:00", "decision": "approve", "reason": "ok", "role": "Maintenance Manager"}],
            execution={
                "status": "dry_run",
                "dry_run": True,
                "attempt": 0,
                "steps": [
                    {"n": 1, "step": "PRECHECK", "system": "AGENT", "status": "ok", "ts": "2026-12-02T10:01:00+00:00"},
                    {"n": 2, "step": "SAP_311_PLAN", "system": "SAP", "status": "dry_run", "ts": "2026-12-02T10:01:01+00:00"},
                    {"n": 3, "step": "MX_PLAN", "system": "MAXIMO", "status": "dry_run", "ts": "2026-12-02T10:01:02+00:00"},
                ],
                "reconcile": None,
            },
        )
        audit = _base_audit() + [
            {"ts": "2026-12-02T10:00:00+00:00", "actor": "Marcus Bell", "role": "Maintenance Manager", "event": "decision", "proposal": p["id"], "decision": "approve", "reason": "ok"},
        ]
        j = job.build(p, audit, profile=self.profile)
        self.assertInvariants(j)
        by = _by_id(j)
        self.assertEqual((by["approval"]["state"], by["approval"]["person"], by["approval"]["ts"]),
                         ("done", "Marcus Bell", "2026-12-02T10:00:00+00:00"))
        self.assertEqual((by["storeroom_release"]["owner_type"], by["storeroom_release"]["state"]), ("storeroom", "now"))
        self.assertEqual(by["SAP_311"]["state"], "waiting")
        self.assertEqual(by["MX_INVUSE_CREATE"]["state"], "waiting")
        self.assertEqual(by["RECONCILE"]["state"], "waiting")
        self.assertEqual(j["turn"]["owner_type"], "storeroom")
        self.assertIn("dry run", j["turn"]["line"].lower())

    def test_rejected_proposal(self):
        p = _transfer_proposal(
            status="rejected",
            decisions=[{"who": "Marcus Bell", "ts": "2026-12-02T11:00:00+00:00", "decision": "reject", "reason": "hold for outage", "role": "Maintenance Manager"}],
        )
        audit = _base_audit() + [
            {"ts": "2026-12-02T11:00:00.250+00:00", "actor": "Marcus Bell", "role": "Maintenance Manager", "event": "decision",
             "proposal": p["id"], "decision": "reject", "reason": "hold for outage"},
        ]
        j = job.build(p, audit, profile=self.profile)
        self.assertInvariants(j)
        by = _by_id(j)
        self.assertEqual(by["approval"]["state"], "failed")
        self.assertEqual(by["approval"]["person"], "Marcus Bell")
        self.assertEqual(by["approval"]["ts"], "2026-12-02T11:00:00.250+00:00")
        self.assertIn("hold for outage", by["approval"]["detail"])
        self.assertEqual(by["storeroom_release"]["state"], "waiting")
        self.assertEqual(by["SAP_PO_CREATE"]["state"], "waiting")
        self.assertEqual(by["RECONCILE"]["state"], "waiting")
        self.assertEqual(by["audit"]["state"], "done")
        self.assertEqual(by["physical_issue"]["state"], "waiting")
        self.assertEqual(j["counts"]["now"], 0)
        self.assertIsNone(j["turn"]["owner_type"])
        self.assertIn("rejected", j["turn"]["line"].lower())
        self.assertIn("Marcus Bell", j["turn"]["line"])

    def test_executed_transfer_waits_on_technician_not_recorded(self):
        steps = [
            {"n": 1, "step": "PRECHECK", "system": "AGENT", "status": "ok", "ts": "2026-12-02T12:00:01+00:00"},
            {"n": 2, "step": "SAP_311", "system": "SAP", "status": "ok", "ts": "2026-12-02T12:00:02+00:00", "doc": {"type": "MaterialDocument 311", "number": "5000000101", "year": "2026"}},
            {"n": 3, "step": "MX_INVUSE_CREATE", "system": "MAXIMO", "status": "ok", "ts": "2026-12-02T12:00:03+00:00", "doc": {"type": "INVUSE", "number": "INVU-101"}},
            {"n": 4, "step": "MX_INVUSE_COMPLETE", "system": "MAXIMO", "status": "ok", "ts": "2026-12-02T12:00:04+00:00", "doc": {"type": "INVUSE", "number": "INVU-101"}},
            {"n": 5, "step": "RECONCILE", "system": "AGENT", "status": "ok", "ts": "2026-12-02T12:00:05+00:00", "detail": "Both systems moved by the same quantity."},
        ]
        p = _transfer_proposal(
            status="executed",
            scope="intra_plant",
            decisions=[{"who": "Marcus Bell", "ts": "2026-12-02T11:30:00+00:00", "decision": "approve", "reason": "go"}],
            execution={"status": "completed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": {"ok": True, "checks": []}},
        )
        audit = _base_audit() + [
            {"ts": "2026-12-02T11:30:00+00:00", "actor": "Marcus Bell", "role": "Maintenance Manager", "event": "decision", "proposal": p["id"], "decision": "approve", "reason": "go"},
            {"ts": "2026-12-02T12:00:00+00:00", "actor": "Luis Ortega", "event": "execution_started", "proposal": p["id"], "dry_run": False, "attempt": 1},
            *[{"ts": s["ts"], "actor": "Luis Ortega", "event": "step", "proposal": p["id"], "n": s["n"], "step": s["step"], "status": s["status"]} for s in steps],
            {"ts": "2026-12-02T12:00:06+00:00", "actor": "Luis Ortega", "event": "execution_finished", "proposal": p["id"], "status": "completed", "dry_run": False},
        ]
        j = job.build(p, audit, profile=self.profile)
        self.assertInvariants(j)
        by = _by_id(j)
        for sid in ("scan", "detect", "propose", "govern", "approval", "storeroom_release", "PRECHECK", "SAP_311", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE", "audit"):
            self.assertEqual(by[sid]["state"], "done", sid)
        self.assertEqual(by["storeroom_release"]["person"], "Luis Ortega")
        self.assertEqual(by["SAP_311"]["doc"]["number"], "5000000101")
        self.assertEqual(by["SAP_311"]["ts"], "2026-12-02T12:00:02+00:00")
        self.assertEqual((by["physical_issue"]["owner_type"], by["physical_issue"]["state"]), ("technician", "waiting"))
        self.assertFalse(by["physical_issue"]["recorded_in_torq"])
        self.assertIsNone(by["physical_issue"]["person"])
        self.assertIsNone(by["physical_issue"]["ts"])
        self.assertEqual(j["turn"]["owner_type"], "technician")
        self.assertFalse(j["turn"]["recorded_in_torq"])
        self.assertIn("waiting on technician, not recorded in torq", j["turn"]["line"].lower())

    def test_failed_and_compensated(self):
        steps = [
            {"n": 1, "step": "PRECHECK", "system": "AGENT", "status": "ok", "ts": "2026-12-02T12:00:01+00:00"},
            {"n": 2, "step": "SAP_311", "system": "SAP", "status": "ok", "ts": "2026-12-02T12:00:02+00:00", "doc": {"type": "MaterialDocument 311", "number": "5000000201", "year": "2026"}},
            {"n": 3, "step": "MX_INVUSE_CREATE", "system": "MAXIMO", "status": "ok", "ts": "2026-12-02T12:00:03+00:00", "doc": {"type": "INVUSE", "number": "INVU-201"}},
            {"n": 4, "step": "FAILED", "system": "AGENT", "status": "failed", "ts": "2026-12-02T12:00:04+00:00", "detail": "BMXAA0003E: injected complete fault"},
            {"n": 5, "step": "MX_INVUSE_CANCEL", "system": "MAXIMO", "status": "compensated", "ts": "2026-12-02T12:00:05+00:00", "doc": {"type": "INVUSE cancelled", "number": "INVU-201"}},
            {"n": 6, "step": "SAP_REVERSE_311", "system": "SAP", "status": "compensated", "ts": "2026-12-02T12:00:06+00:00", "doc": {"type": "MaterialDocument reversal", "number": "5000000202", "year": "2026"}},
        ]
        p = _transfer_proposal(
            status="compensated",
            scope="intra_plant",
            decisions=[{"who": "Luis Ortega", "ts": "2026-12-02T11:59:00+00:00", "decision": "approve", "reason": "go"}],
            execution={"status": "compensated", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": None},
        )
        audit = _base_audit() + [
            {"ts": "2026-12-02T11:59:00+00:00", "actor": "Luis Ortega", "role": "Storeroom Lead", "event": "decision", "proposal": p["id"], "decision": "approve", "reason": "go"},
            {"ts": "2026-12-02T12:00:00+00:00", "actor": "Luis Ortega", "event": "execution_started", "proposal": p["id"], "dry_run": False, "attempt": 1},
            *[{"ts": s["ts"], "actor": "Luis Ortega", "event": "step", "proposal": p["id"], "n": s["n"], "step": s["step"], "status": s["status"]} for s in steps],
            {"ts": "2026-12-02T12:00:07+00:00", "actor": "Luis Ortega", "event": "execution_finished", "proposal": p["id"], "status": "compensated", "dry_run": False},
        ]
        j = job.build(p, audit, profile=self.profile)
        self.assertInvariants(j)
        by = _by_id(j)
        self.assertEqual(by["PRECHECK"]["state"], "done")
        self.assertEqual(by["SAP_311"]["state"], "undone")
        self.assertIn("5000000202", by["SAP_311"]["detail"])
        self.assertEqual(by["MX_INVUSE_CREATE"]["state"], "undone")
        self.assertEqual(by["MX_INVUSE_COMPLETE"]["state"], "failed")
        self.assertIn("BMXAA0003E", by["MX_INVUSE_COMPLETE"]["detail"])
        self.assertEqual(by["MX_INVUSE_COMPLETE"]["ts"], "2026-12-02T12:00:04+00:00")
        self.assertEqual(by["RECONCILE"]["state"], "waiting")
        self.assertEqual(by["audit"]["state"], "done")
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertIn("undone", j["turn"]["line"].lower())

    def test_reconcile_mismatch_compensated_and_uncompensated(self):
        # Case A: reconcile fails, then executor reverses Maximo (MX_REVERSE_TRANSFER) and SAP (SAP_REVERSE_311).
        steps = [
            {"n": 1, "step": "PRECHECK", "system": "AGENT", "status": "ok", "ts": "2026-12-02T12:00:01+00:00"},
            {"n": 2, "step": "SAP_311", "system": "SAP", "status": "ok", "ts": "2026-12-02T12:00:02+00:00", "doc": {"type": "MaterialDocument 311", "number": "5000000301", "year": "2026"}},
            {"n": 3, "step": "MX_INVUSE_CREATE", "system": "MAXIMO", "status": "ok", "ts": "2026-12-02T12:00:03+00:00", "doc": {"type": "INVUSE", "number": "INVU-301"}},
            {"n": 4, "step": "MX_INVUSE_COMPLETE", "system": "MAXIMO", "status": "ok", "ts": "2026-12-02T12:00:04+00:00", "doc": {"type": "INVUSE", "number": "INVU-301"}},
            {"n": 5, "step": "RECONCILE", "system": "AGENT", "status": "failed", "ts": "2026-12-02T12:00:05+00:00", "detail": "Balances disagree after posting."},
            {"n": 6, "step": "FAILED", "system": "AGENT", "status": "failed", "ts": "2026-12-02T12:00:05+00:00", "detail": "Reconciliation failed: the two systems do not agree after posting"},
            {"n": 7, "step": "MX_REVERSE_TRANSFER", "system": "MAXIMO", "status": "compensated", "ts": "2026-12-02T12:00:06+00:00", "doc": {"type": "INVUSE reverse transfer", "number": "INVU-302"}},
            {"n": 8, "step": "SAP_REVERSE_311", "system": "SAP", "status": "compensated", "ts": "2026-12-02T12:00:07+00:00", "doc": {"type": "MaterialDocument reversal", "number": "5000000302", "year": "2026"}},
        ]
        reconcile = {"ok": False, "checks": [{"name": "maximo_to increased by 4", "expected": 4, "actual": 2, "ok": False}]}
        p = _transfer_proposal(
            status="compensated",
            scope="intra_plant",
            decisions=[{"who": "Marcus Bell", "ts": "2026-12-02T11:50:00+00:00", "decision": "approve", "reason": "go"}],
            execution={"status": "compensated", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": reconcile},
        )
        audit = _base_audit() + [
            {"ts": "2026-12-02T11:50:00+00:00", "actor": "Marcus Bell", "event": "decision", "proposal": p["id"], "decision": "approve", "reason": "go"},
            {"ts": "2026-12-02T12:00:00+00:00", "actor": "Marcus Bell", "event": "execution_started", "proposal": p["id"], "dry_run": False, "attempt": 1},
            *[{"ts": s["ts"], "actor": "Marcus Bell", "event": "step", "proposal": p["id"], "n": s["n"], "step": s["step"], "status": s["status"]} for s in steps],
            {"ts": "2026-12-02T12:00:08+00:00", "actor": "Marcus Bell", "event": "execution_finished", "proposal": p["id"], "status": "compensated", "dry_run": False},
        ]
        j = job.build(p, audit, profile=self.profile)
        self.assertInvariants(j)
        by = _by_id(j)
        self.assertEqual(by["RECONCILE"]["state"], "failed")
        self.assertIn("expected 4, actual 2", by["RECONCILE"]["detail"])
        self.assertEqual(by["SAP_311"]["state"], "undone")
        self.assertEqual(by["MX_INVUSE_CREATE"]["state"], "undone")
        self.assertEqual(by["MX_INVUSE_COMPLETE"]["state"], "undone")
        self.assertEqual(by["audit"]["state"], "done")
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertEqual(j["turn"]["step_id"], "RECONCILE")
        self.assertIn("reconcile mismatch", j["turn"]["line"].lower())

        # Case B: reconcile fails and SAP reversal also fails -> manual balance check required.
        steps_bad = copy.deepcopy(steps)
        steps_bad[-1]["status"] = "failed"
        steps_bad[-1]["detail"] = "Compensation failed, manual cleanup needed: SAP timeout"
        p_bad = copy.deepcopy(p)
        p_bad["status"] = "failed"
        p_bad["execution"]["status"] = "failed"
        p_bad["execution"]["steps"] = steps_bad
        j_bad = job.build(p_bad, audit, profile=self.profile)
        self.assertInvariants(j_bad)
        by_bad = _by_id(j_bad)
        self.assertEqual(by_bad["RECONCILE"]["state"], "failed")
        self.assertEqual(by_bad["SAP_311"]["state"], "failed")
        self.assertIn("manual cleanup", by_bad["SAP_311"]["detail"].lower())
        self.assertIn("manual balance check", j_bad["turn"]["line"].lower())

    def test_other_proposal_types_only_list_real_steps(self):
        # Informational proposal: no approval, no SAP/Maximo leg, no technician step.
        info = {
            "id": "P-INFO0001", "type": "eo_review", "actionable": False, "status": "info",
            "item": "BRG-OLD", "summary": "Idle stock", "reasons": ["Idle 24 months."],
            "approval": {"required": False, "auto_approvable": False, "reasons": ["Informational."]},
            "decisions": [], "execution": {"status": "none", "steps": []},
        }
        ji = job.build(info, _base_audit("P-INFO0001"), profile=self.profile)
        self.assertInvariants(ji)
        self.assertEqual([s["id"] for s in ji["steps"]], ["scan", "detect", "propose", "govern", "audit"])
        self.assertIsNone(ji["turn"]["owner_type"])

        # Reconciliation drift: SAP 561 only (no Maximo leg, no technician physical fit).
        drift = {
            "id": "P-DRFT0001", "type": "reconciliation_drift", "actionable": True, "status": "executed",
            "item": "VLV-BALL-2", "summary": "Adjust SAP +2", "reasons": ["Drift -2"],
            "evidence": {"drift": {"delta": -2, "maximo": 5, "sap": 3}},
            "approval": {"required": True, "auto_approvable": False, "reasons": ["Controller approves drift."],
                         "approver": {"name": "Elaine Cho", "role": "plant_controller", "title": "Plant Controller"}},
            "decisions": [{"who": "Elaine Cho", "ts": "2026-12-02T10:00:00+00:00", "decision": "approve", "reason": "verified"}],
            "execution": {"status": "completed", "dry_run": False, "attempt": 1, "reconcile": {"ok": True}, "steps": [
                {"n": 1, "step": "PRECHECK", "system": "AGENT", "status": "ok"},
                {"n": 2, "step": "SAP_561", "system": "SAP", "status": "ok", "doc": {"type": "MaterialDocument 561", "number": "5000000401"}},
                {"n": 3, "step": "RECONCILE", "system": "AGENT", "status": "ok"},
            ]},
        }
        jd = job.build(drift, _base_audit("P-DRFT0001"), profile=self.profile)
        self.assertInvariants(jd)
        ids = [s["id"] for s in jd["steps"]]
        self.assertIn("SAP_561", ids)
        self.assertNotIn("physical_issue", ids)
        self.assertFalse(any(s.startswith("MX_") for s in ids))
        self.assertIn("complete", jd["turn"]["line"].lower())


class TestJobIntegrationAndApi(Lab):
    def base(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    def test_api_returns_job_across_pending_executed_rejected_and_compensated(self):
        base = self.base()
        props = self.scan()
        seal = self.pick(props, "SEAL-3300")

        # 1. Pending approval via GET /api/proposals/{id}
        d1 = self.http.get(f"{base}/api/proposals/{seal['id']}").json()
        self.assertIn("job", d1)
        by1 = _by_id(d1["job"])
        self.assertEqual((by1["approval"]["owner_type"], by1["approval"]["state"]), ("planner", "now"))
        self.assertEqual(d1["job"]["turn"]["owner_type"], "planner")
        self.assertIn("Marcus Bell", d1["job"]["turn"]["line"])

        # 2. Approve & execute live -> SAP + Maximo + reconcile done, waiting on technician not recorded in Torq.
        d2 = self.http.post(f"{base}/api/proposals/{seal['id']}/approve",
                            json={"approver": "Marcus Bell", "reason": "pump outage", "execute": True, "dry_run": False}).json()
        self.assertEqual(d2["status"], "executed")
        by2 = _by_id(d2["job"])
        self.assertEqual((by2["approval"]["state"], by2["approval"]["person"]), ("done", "Marcus Bell"))
        self.assertTrue(by2["approval"]["ts"])
        for sid in ("SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE", "audit"):
            self.assertEqual(by2[sid]["state"], "done", sid)
        self.assertEqual((by2["physical_issue"]["owner_type"], by2["physical_issue"]["state"]), ("technician", "waiting"))
        self.assertFalse(by2["physical_issue"]["recorded_in_torq"])
        self.assertIn("waiting on technician, not recorded in torq", d2["job"]["turn"]["line"].lower())

        # 3. Failed and compensated (armed fault on Maximo complete for intra-plant BRG-6204).
        brg = self.pick(props, "BRG-6204")
        self.inject("complete")
        d3 = self.http.post(f"{base}/api/proposals/{brg['id']}/approve",
                            json={"approver": "Luis Ortega", "reason": "try transfer", "execute": True, "dry_run": False}).json()
        self.assertEqual(d3["status"], "compensated")
        by3 = _by_id(d3["job"])
        self.assertEqual(by3["SAP_311"]["state"], "undone")
        self.assertEqual(by3["MX_INVUSE_CREATE"]["state"], "undone")
        self.assertEqual(by3["MX_INVUSE_COMPLETE"]["state"], "failed")
        self.assertEqual(by3["RECONCILE"]["state"], "waiting")
        self.assertEqual(by3["audit"]["state"], "done")

        # 4. Rejected proposal via POST /api/proposals/{id}/reject
        other = next(x for x in props if x["actionable"] and x["status"] == "proposed" and x["id"] not in (seal["id"], brg["id"]))
        d4 = self.http.post(f"{base}/api/proposals/{other['id']}/reject",
                            json={"approver": "Marcus Bell", "reason": "deferred to next outage"}).json()
        self.assertEqual(d4["status"], "rejected")
        by4 = _by_id(d4["job"])
        self.assertEqual((by4["approval"]["state"], by4["approval"]["person"]), ("failed", "Marcus Bell"))
        self.assertIn("deferred to next outage", by4["approval"]["detail"])
        self.assertIsNone(d4["job"]["turn"]["owner_type"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
