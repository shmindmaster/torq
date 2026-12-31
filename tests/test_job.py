"""Job view for one proposal: owner type, step state, recorded audit time/person, and whose turn it is.

Covers the pure builder in agent/job.py across every required state (pending approval, approved/dry run,
rejected, executed, failed and compensated, reconcile mismatch, and non-transfer types) plus the existing
console JSON API route (/api/proposals/{id}).

Run:  python -I tests/test_job.py"""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import compensation, job  # noqa: E402
from agent.profile import Profile  # noqa: E402
from agent.store import Audit  # noqa: E402
from console.live import model as live_model  # noqa: E402

VALID_OWNERS = {"torq_agent", "planner", "storeroom", "purchasing", "technician"}
VALID_STATES = {"done", "now", "waiting", "failed", "undone", "left_open"}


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
        self.assertNotIn("physical_issue", by, "no technician line when no part is coming")
        self.assertIsNone(by["approval"]["assigned_to"], "a decided step holds no one")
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
        self.assertNotEqual(by["storeroom_release"]["state"], "done", "a run that did not succeed is no storeroom pick")
        self.assertNotIn("physical_issue", by)
        self.assertNotIn("technician", j["turn"]["line"].lower())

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


def _exec_audit(pid, actor, steps, status, decision=None, dry_run=False, finished=True):
    rows = list(_base_audit(pid))
    if decision:
        rows.append({"ts": decision["ts"], "actor": decision["who"], "event": "decision", "proposal": pid,
                     "decision": decision["decision"], "reason": decision.get("reason", "")})
    rows.append({"ts": "2026-12-02T12:00:00+00:00", "actor": actor, "event": "execution_started", "proposal": pid, "dry_run": dry_run, "attempt": 1})
    rows += [{"actor": actor, "event": "step", "proposal": pid, "dry_run": dry_run, **s} for s in steps]
    if finished:
        rows.append({"ts": "2026-12-02T12:00:30+00:00", "actor": actor, "event": "execution_finished", "proposal": pid, "status": status, "dry_run": dry_run})
    return rows


def _steps(*specs):
    """(code, system, status, doc type, doc number, extra) tuples -> recorded executor steps."""
    out = []
    for n, (code, system, status, dtype, dnum, extra) in enumerate(specs, 1):
        s = {"n": n, "step": code, "system": system, "status": status, "ts": f"2026-12-02T12:00:{n:02d}+00:00"}
        if dnum:
            s["doc"] = {"type": dtype, "number": dnum, "year": None}
        s.update(extra or {})
        out.append(s)
    return out


APPROVE_MB = {"who": "Marcus Bell", "ts": "2026-12-02T11:50:00+00:00", "decision": "approve", "reason": "go"}

# Cross-plant two-step transfer whose Maximo complete failed: the executor reversed 641 and deleted the PO, but it only
# records the outbound delivery as left open (agent/executor.py), so the delivery is still live in SAP.
CROSS_COMP_STEPS = _steps(
    ("PRECHECK", "AGENT", "ok", None, None, None),
    ("SAP_PO_CREATE", "SAP", "ok", "PurchaseOrder UB", "4500000101", None),
    ("SAP_DELIVERY", "SAP", "ok", "OutboundDelivery", "80000101", None),
    ("SAP_GI_641", "SAP", "ok", "MaterialDocument 641", "4900000101", None),
    ("SAP_GR_101", "SAP", "ok", "MaterialDocument 101", "5000000101", None),
    ("MX_INVUSE_CREATE", "MAXIMO", "ok", "INVUSE", "INVU-501", None),
    ("FAILED", "AGENT", "failed", None, None, {"detail": "BMXAA0003E: injected complete fault"}),
    ("MX_INVUSE_CANCEL", "MAXIMO", "compensated", "INVUSE cancelled", "INVU-501", None),
    ("SAP_REVERSE_101", "SAP", "compensated", "MaterialDocument reversal", "5000000102", None),
    ("SAP_REVERSE_641", "SAP", "compensated", "MaterialDocument 642", "4900000102", None),
    ("SAP_DELIVERY_NOTE", "SAP", "compensated", "OutboundDelivery left open", "80000101",
     {"action": "Delivery 80000101 left open: delete it in VL02N if the STO is abandoned"}),
    ("SAP_PO_DELETE", "SAP", "compensated", "PurchaseOrder deleted", "4500000101", None),
)


class TestJobReviewFixes(unittest.TestCase):
    """Each case is a point from the independent review: the view states only what the record proves."""

    def setUp(self):
        self.profile = Profile()

    def build(self, p, audit):
        j = job.build(p, audit, profile=self.profile)
        TestJobPure.assertInvariants(self, j)
        return j, _by_id(j)

    # 1 -------------------------------------------------------------------------------------------------------------
    def test_cross_plant_compensation_shows_open_delivery_and_names_cleanup(self):
        p = _transfer_proposal(status="compensated", decisions=[APPROVE_MB],
                               execution={"status": "compensated", "dry_run": False, "attempt": 1, "steps": CROSS_COMP_STEPS, "reconcile": None})
        j, by = self.build(p, _exec_audit(p["id"], "Marcus Bell", CROSS_COMP_STEPS, "compensated", APPROVE_MB))
        self.assertEqual(by["SAP_DELIVERY"]["state"], "left_open")
        self.assertEqual(by["SAP_DELIVERY"]["state_label"], "Left open")
        self.assertNotIn("undone", by["SAP_DELIVERY"]["detail"].lower())
        self.assertIn("VL02N", by["SAP_DELIVERY"]["detail"])
        for sid in ("SAP_PO_CREATE", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE"):
            self.assertEqual(by[sid]["state"], "undone", sid)
        self.assertEqual(by["MX_INVUSE_COMPLETE"]["state"], "failed")
        self.assertEqual(j["counts"]["left_open"], 1)
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertIn("80000101", j["turn"]["line"])
        self.assertIn("VL02N", j["turn"]["line"])
        self.assertNotIn("posted legs were undone;", j["turn"]["line"])

    def test_job_and_live_model_share_one_compensation_mapping(self):
        self.assertIs(job.UNDO, compensation.UNDO)
        # Every reversal the executor can record is in the mapping.
        with open(os.path.join(LAB, "agent", "executor.py"), encoding="utf-8") as f:
            source = f.read()
        codes = set(re.findall(r'comps\.append\(\("\w+", "(\w+)"', source))
        self.assertGreater(len(codes), 8)
        self.assertLessEqual(codes, {c for undo in compensation.UNDO.values() for c in undo})
        for nodes in live_model.CHAINS.values():
            for _id, _label, _sys, fwd, comp in nodes:
                self.assertEqual(comp, compensation.undo_codes(*fwd))
        row = {"phase": "compensation", "code": "SAP_DELIVERY_NOTE", "status": "reversed", "doc": {"type": "OutboundDelivery left open", "number": "1"}}
        fwd = {"phase": "forward", "code": "SAP_DELIVERY", "status": "posted", "doc": {"type": "OutboundDelivery", "number": "1"}}
        node = next(n for n in live_model.build_chain("cross_two_step", [fwd, row], "compensated") if n["id"] == "delivery")
        self.assertEqual(node["state"], "left_open")

    # 2 -------------------------------------------------------------------------------------------------------------
    def test_rejection_after_failed_live_run_keeps_postings_and_cleanup_turn(self):
        steps = _steps(
            ("PRECHECK", "AGENT", "ok", None, None, None),
            ("SAP_311", "SAP", "ok", "MaterialDocument 311", "5000000601", None),
            ("MX_INVUSE_CREATE", "MAXIMO", "ok", "INVUSE", "INVU-601", None),
            ("FAILED", "AGENT", "failed", None, None, {"detail": "BMXAA0003E: injected complete fault"}),
            ("MX_INVUSE_CANCEL", "MAXIMO", "compensated", "INVUSE cancelled", "INVU-601", None),
            ("SAP_REVERSE_311", "SAP", "failed", None, None, {"detail": "Compensation failed, manual cleanup needed: SAP timeout"}),
        )
        reject = {"who": "Marcus Bell", "ts": "2026-12-02T13:00:00+00:00", "decision": "reject", "reason": "stop"}
        p = _transfer_proposal(status="rejected", scope="intra_plant", decisions=[APPROVE_MB, reject],
                               execution={"status": "failed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": None})
        audit = _exec_audit(p["id"], "Marcus Bell", steps, "failed", APPROVE_MB) + [
            {"ts": reject["ts"], "actor": "Marcus Bell", "event": "decision", "proposal": p["id"], "decision": "reject", "reason": "stop"}]
        j, by = self.build(p, audit)
        self.assertEqual(by["approval"]["state"], "failed")
        self.assertEqual(by["SAP_311"]["state"], "failed")
        self.assertIn("manual cleanup", by["SAP_311"]["detail"].lower())
        self.assertEqual(by["SAP_311"]["doc"]["number"], "5000000601")
        self.assertEqual(by["MX_INVUSE_CREATE"]["state"], "undone")
        self.assertNotIn("proposal was rejected", by["SAP_311"]["detail"].lower())
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertIn("rejected", j["turn"]["line"].lower())
        self.assertIn("still open", j["turn"]["line"].lower())

        # Rejected after a clean compensation: the reversals stay visible and nothing is open, so no one's turn.
        clean = copy.deepcopy(steps)
        clean[-1].update(status="compensated", doc={"type": "MaterialDocument reversal", "number": "5000000602"}, detail="")
        p2 = copy.deepcopy(p)
        p2["execution"].update(status="compensated", steps=clean)
        j2, by2 = self.build(p2, audit)
        self.assertEqual(by2["SAP_311"]["state"], "undone")
        self.assertIn("5000000602", by2["SAP_311"]["detail"])
        self.assertIsNone(j2["turn"]["owner_type"])

        # Rejected after a cross-plant compensation that left the delivery open: the planner still has to clean up.
        p3 = _transfer_proposal(status="rejected", decisions=[APPROVE_MB, reject],
                                execution={"status": "compensated", "dry_run": False, "attempt": 1, "steps": CROSS_COMP_STEPS, "reconcile": None})
        j3, by3 = self.build(p3, _exec_audit(p3["id"], "Marcus Bell", CROSS_COMP_STEPS, "compensated", APPROVE_MB))
        self.assertEqual(by3["SAP_DELIVERY"]["state"], "left_open")
        self.assertEqual(j3["turn"]["owner_type"], "planner")
        self.assertIn("VL02N", j3["turn"]["line"])

    def _rerun(self, p, audit, steps, run_status, dry_run, status):
        """The same proposal after one more run: the executor replaces p["execution"], and the audit log keeps both."""
        q = copy.deepcopy(p)
        q["status"] = status
        q["execution"] = {"status": run_status, "dry_run": dry_run, "attempt": 2, "steps": steps, "reconcile": None}
        more = _exec_audit(p["id"], "Marcus Bell", steps, run_status, dry_run=dry_run)[len(_base_audit(p["id"])):]
        return q, audit + more

    def test_dry_run_reapproval_and_retry_keep_an_earlier_open_posting(self):
        p = _transfer_proposal(status="compensated", decisions=[APPROVE_MB],
                               execution={"status": "compensated", "dry_run": False, "attempt": 1, "steps": CROSS_COMP_STEPS, "reconcile": None})
        audit = _exec_audit(p["id"], "Marcus Bell", CROSS_COMP_STEPS, "compensated", APPROVE_MB)

        # Approved again: the storeroom may release, and the open delivery stays named.
        j, _ = self.build({**p, "status": "approved"}, audit)
        self.assertEqual(j["turn"]["owner_type"], "storeroom")
        self.assertEqual(j["turn"]["line"].count("VL02N"), 1)

        # A dry run replaces the recorded run; then it is rejected.
        check = _steps(("PRECHECK", "AGENT", "ok", None, None, None))
        dry, dry_audit = self._rerun(p, audit, check, "dry_run", True, status="dry_run_done")
        j, _ = self.build(dry, dry_audit)
        self.assertIn("80000101", j["turn"]["line"])
        j, _ = self.build({**dry, "status": "rejected"}, dry_audit)
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertIn("VL02N", j["turn"]["line"])
        self.assertNotIn("No one's turn", j["turn"]["line"])

        # A later live run that succeeds does not close the first delivery.
        good = _steps(("SAP_PO_CREATE", "SAP", "ok", "PurchaseOrder UB", "4500000102", None), ("SAP_DELIVERY", "SAP", "ok", "OutboundDelivery", "80000102", None))
        j, _ = self.build(*self._rerun(p, audit, good, "completed", False, status="executed"))
        self.assertIn("Delivery 80000101 left open", j["turn"]["line"])
        self.assertNotIn("80000102", j["turn"]["line"])

    def test_earlier_failed_reversal_and_cut_off_run_stay_named_after_a_dry_run(self):
        posted = (("SAP_311", "SAP", "ok", "MaterialDocument 311", "5000000601", None), ("MX_INVUSE_CREATE", "MAXIMO", "ok", "INVUSE", "INVU-601", None))
        failed = _steps(*posted, ("FAILED", "AGENT", "failed", None, None, None), ("MX_INVUSE_CANCEL", "MAXIMO", "compensated", "INVUSE cancelled", "INVU-601", None),
                        ("SAP_REVERSE_311", "SAP", "failed", None, None, {"action": "Reverse 311 document 5000000601 (312)", "detail": "SAP timeout"}))
        half = failed[:4]  # cut off after the first reversal
        for steps, finished, said, unsaid in ((failed, True, "this failed: Reverse 311 document 5000000601 (312)", "INVU-601"),
                                             (half, False, "5000000601 is still open", "INVU-601"), (_steps(*posted), False, "5000000601 is still open", "this failed")):
            p = _transfer_proposal(status="failed", scope="intra_plant", decisions=[APPROVE_MB],
                                   execution={"status": "failed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": None})
            audit = _exec_audit(p["id"], "Marcus Bell", steps, "failed", APPROVE_MB, finished=finished)
            dry, dry_audit = self._rerun(p, audit, _steps(("PRECHECK", "AGENT", "ok", None, None, None)), "dry_run", True, status="rejected")
            j, by = self.build(dry, dry_audit)
            self.assertEqual(j["turn"]["owner_type"], "planner")
            self.assertIn(said, j["turn"]["line"])
            self.assertNotIn(unsaid, j["turn"]["line"])
            self.assertIn("earlier live run", by["SAP_311"]["detail"])

    def test_failed_merge_reversal_names_the_exact_reversal(self):
        adjust = [("MX_ADJUST", "MAXIMO", "ok", None, None, {"action": f"Adjust line {n}"}) for n in (1, 2)]
        back = [("MX_ADJUST_BACK", "MAXIMO", "failed" if n == 1 else "compensated", None, None, {"action": f"Reversal {n}"}) for n in range(4)]
        steps = _steps(*adjust, ("FAILED", "AGENT", "failed", None, None, None), *back)
        p = {**_transfer_proposal(status="failed", decisions=[APPROVE_MB]), "type": "duplicate_item"}
        p["execution"] = {"status": "failed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": None}
        audit = _exec_audit(p["id"], "Marcus Bell", steps, "failed", APPROVE_MB)
        dry, dry_audit = self._rerun(p, audit, _steps(("PRECHECK", "AGENT", "ok", None, None, None)), "dry_run", True, status="rejected")
        for q, rows in ((p, audit), (dry, dry_audit)):
            j, _ = self.build(q, rows)
            self.assertIn("this failed: Reversal 1", j["turn"]["line"])
            self.assertEqual(j["turn"]["line"].count("this failed"), 1)

    def test_retry_that_is_finishing_or_undoing_is_the_agents_turn(self):
        p = _transfer_proposal(status="compensated", decisions=[APPROVE_MB])
        done = [(code, system, "ok", None, None, None) for code, _t, system in job._plan_steps(p, None)]
        for steps, said in ((_steps(*done), "finishing the run"), (_steps(*done, ("FAILED", "AGENT", "failed", None, None, None)), "undoing what was posted")):
            p["execution"] = {"status": "running", "dry_run": False, "attempt": 2, "steps": steps, "reconcile": None}
            j, _ = self.build(p, _exec_audit(p["id"], "Marcus Bell", steps, "running", APPROVE_MB, finished=False))
            self.assertEqual(j["turn"]["owner_type"], "torq_agent")
            self.assertIn(said, j["turn"]["line"])

    def test_failed_check_names_only_what_was_compared(self):
        for kind, said in (("rebook", "SAP balances do not match"), ("requisition", "SAP returned no requisition number")):
            p = {**_transfer_proposal(status="failed", decisions=[APPROVE_MB]), "type": kind}
            steps = _steps(("RECONCILE", "AGENT", "failed", None, None, None), ("FAILED", "AGENT", "failed", None, None, None))
            p["execution"] = {"status": "failed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": {"ok": False, "checks": []}}
            j, by = self.build(p, _exec_audit(p["id"], "Marcus Bell", steps, "failed", APPROVE_MB))
            self.assertIn(said, j["turn"]["line"], kind)
            self.assertNotIn("Maximo", j["turn"]["line"] + by["RECONCILE"]["detail"], kind)

    def test_rejection_after_unreversed_live_posting_keeps_step_and_planner_turn(self):
        steps = _steps(
            ("PRECHECK", "AGENT", "ok", None, None, None),
            ("SAP_311", "SAP", "ok", "MaterialDocument 311", "5000000699", None),
        )
        reject = {"who": "Marcus Bell", "ts": "2026-12-02T13:05:00+00:00", "decision": "reject", "reason": "aborted after crash"}
        p = _transfer_proposal(status="rejected", scope="intra_plant", decisions=[APPROVE_MB, reject],
                               execution={"status": "failed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": None})
        audit = _exec_audit(p["id"], "Marcus Bell", steps, "failed", APPROVE_MB, finished=False) + [
            {"ts": reject["ts"], "actor": "Marcus Bell", "event": "decision", "proposal": p["id"], "decision": "reject", "reason": "aborted after crash"}]
        j, by = self.build(p, audit)
        self.assertEqual(by["SAP_311"]["state"], "done")
        self.assertEqual(by["SAP_311"]["doc"]["number"], "5000000699")
        self.assertNotIn("proposal was rejected", by["storeroom_release"]["detail"].lower())
        self.assertIn("pick not recorded in torq", by["storeroom_release"]["detail"].lower())
        self.assertEqual(j["turn"]["owner_type"], "planner")
        self.assertIn("still open", j["turn"]["line"].lower())
        self.assertIn("5000000699", j["turn"]["line"])

    def test_stale_approve_audit_does_not_override_newer_reject_decision(self):
        reject = {"who": "Elaine Cho", "ts": "2026-12-02T13:15:00+00:00", "decision": "reject", "reason": "budget hold", "role": "Plant Controller"}
        p = _transfer_proposal(status="rejected", scope="intra_plant", decisions=[APPROVE_MB, reject])
        # Audit log only has the earlier approve row; the reject row is missing.
        audit = _base_audit(p["id"]) + [
            {"ts": APPROVE_MB["ts"], "actor": "Marcus Bell", "role": "Maintenance Manager", "event": "decision",
             "proposal": p["id"], "decision": "approve", "reason": "go"}]
        j, by = self.build(p, audit)
        ap = by["approval"]
        self.assertEqual(ap["state"], "failed")
        self.assertEqual((ap["person"], ap["ts"], ap["role"]), ("Elaine Cho", "2026-12-02T13:15:00+00:00", "Plant Controller"))
        self.assertIn("budget hold", ap["detail"])
        self.assertIn("Elaine Cho", j["turn"]["line"])

    def test_rejected_or_failed_requisition_omits_purchasing_and_technician(self):
        for st in ("rejected", "failed", "compensated"):
            p = _transfer_proposal(status=st, scope="intra_plant", decisions=[APPROVE_MB])
            p["type"] = "requisition"
            _j, by = self.build(p, _base_audit(p["id"]))
            self.assertNotIn("purchasing", by, st)
            self.assertNotIn("physical_issue", by, st)

    # 3 -------------------------------------------------------------------------------------------------------------
    def _executed_intra(self, actor):
        steps = _steps(
            ("PRECHECK", "AGENT", "ok", None, None, None),
            ("SAP_311", "SAP", "ok", "MaterialDocument 311", "5000000701", None),
            ("MX_INVUSE_CREATE", "MAXIMO", "ok", "INVUSE", "INVU-701", None),
            ("MX_INVUSE_COMPLETE", "MAXIMO", "ok", "INVUSE", "INVU-701", None),
            ("RECONCILE", "AGENT", "ok", None, None, {"detail": "Both systems moved by the same quantity."}),
        )
        p = _transfer_proposal(status="executed", scope="intra_plant", decisions=[APPROVE_MB],
                               execution={"status": "completed", "dry_run": False, "attempt": 1, "steps": steps, "reconcile": {"ok": True, "checks": []}})
        return p, _exec_audit(p["id"], actor, steps, "completed", APPROVE_MB)

    def test_storeroom_step_not_done_when_someone_else_ran_the_transfer(self):
        p, audit = self._executed_intra("Marcus Bell")
        j, by = self.build(p, audit)
        sr = by["storeroom_release"]
        self.assertEqual(sr["state"], "waiting")
        self.assertFalse(sr["recorded_in_torq"])
        self.assertIsNone(sr["person"])
        self.assertIn("waiting on storeroom, pick not recorded in torq", sr["detail"].lower())
        self.assertEqual(j["turn"]["owner_type"], "storeroom")
        self.assertFalse(j["turn"]["recorded_in_torq"])
        self.assertIn("waiting on storeroom, pick not recorded in torq", j["turn"]["line"].lower())

        p2, audit2 = self._executed_intra("Luis Ortega")
        j2, by2 = self.build(p2, audit2)
        self.assertEqual((by2["storeroom_release"]["state"], by2["storeroom_release"]["person"]), ("done", "Luis Ortega"))
        self.assertEqual(j2["turn"]["owner_type"], "technician")

    def test_storeroom_step_not_done_while_running_or_after_failed_precheck(self):
        # Live run started by the storeroom lead, still running: not done yet; the in-flight posting is the one step now.
        running = _steps(("PRECHECK", "AGENT", "ok", None, None, None))
        p = _transfer_proposal(status="approved", scope="intra_plant", decisions=[APPROVE_MB],
                               execution={"status": "running", "dry_run": False, "attempt": 1, "steps": running, "reconcile": None})
        j, by = self.build(p, _exec_audit(p["id"], "Luis Ortega", running, "running", APPROVE_MB, finished=False))
        self.assertEqual(by["storeroom_release"]["state"], "waiting")
        self.assertEqual(by["SAP_311"]["state"], "now")
        self.assertEqual(j["turn"]["owner_type"], "torq_agent")

        # Dry run still running: says so, and the turn is not the bare status.
        p_dry = _transfer_proposal(status="approved", scope="intra_plant", decisions=[APPROVE_MB],
                                   execution={"status": "running", "dry_run": True, "attempt": 0, "steps": [], "reconcile": None})
        j_dry, by_dry = self.build(p_dry, _exec_audit(p_dry["id"], "Marcus Bell", [], "running", APPROVE_MB, dry_run=True, finished=False))
        self.assertEqual(by_dry["storeroom_release"]["state"], "waiting")
        self.assertIn("dry run running", by_dry["storeroom_release"]["detail"].lower())
        self.assertEqual(j_dry["counts"]["now"], 1)
        self.assertIn("dry run running", j_dry["turn"]["line"].lower())
        self.assertFalse(j_dry["turn"]["line"].startswith("Status:"))

        # Pre-check failed on a live run by the storeroom lead: nothing moved, so no pick and release.
        failed = _steps(("PRECHECK", "AGENT", "failed", None, None, {"detail": "not enough stock"}),
                        ("FAILED", "AGENT", "failed", None, None, {"detail": "Stock changed"}))
        p_f = _transfer_proposal(status="failed", scope="intra_plant", decisions=[APPROVE_MB],
                                 execution={"status": "failed", "dry_run": False, "attempt": 1, "steps": failed, "reconcile": None})
        j_f, by_f = self.build(p_f, _exec_audit(p_f["id"], "Luis Ortega", failed, "failed", APPROVE_MB))
        self.assertNotEqual(by_f["storeroom_release"]["state"], "done")
        self.assertEqual(by_f["PRECHECK"]["state"], "failed")
        self.assertNotIn("physical_issue", by_f)

    # 4 -------------------------------------------------------------------------------------------------------------
    def test_executed_requisition_waits_on_purchasing_with_only_the_real_check(self):
        steps = _steps(("SAP_PR_CREATE", "SAP", "ok", "PurchaseRequisition", "10000042", None),
                       ("RECONCILE", "AGENT", "ok", None, None, {"detail": ""}))
        p = _transfer_proposal(status="executed", scope="intra_plant", decisions=[APPROVE_MB],
                               execution={"status": "completed", "dry_run": False, "attempt": 1, "steps": steps,
                                          "reconcile": {"ok": True, "checks": [{"name": "requisition number returned", "expected": "number", "actual": "10000042", "ok": True}]}})
        p["type"] = "requisition"
        j, by = self.build(p, _exec_audit(p["id"], "Marcus Bell", steps, "completed", APPROVE_MB))
        rec = by["RECONCILE"]
        self.assertEqual(rec["state"], "done")
        self.assertEqual(rec["title"], "Check SAP returned a requisition number")
        self.assertNotIn("match", rec["detail"].lower())
        self.assertIn("10000042", rec["detail"])
        self.assertIn("only check", rec["detail"].lower())
        self.assertEqual((by["purchasing"]["owner_type"], by["purchasing"]["state"]), ("purchasing", "waiting"))
        self.assertFalse(by["purchasing"]["recorded_in_torq"])
        self.assertNotIn("storeroom_release", by)
        self.assertEqual(j["turn"]["owner_type"], "purchasing")
        self.assertFalse(j["turn"]["recorded_in_torq"])
        self.assertIn("10000042", j["turn"]["line"])
        self.assertNotIn("technician", j["turn"]["line"].lower())

    def test_executed_rebook_claims_only_the_sap_comparison_and_is_not_from_a_scan(self):
        steps = _steps(("PRECHECK", "AGENT", "ok", None, None, None),
                       ("SAP_311", "SAP", "ok", "MaterialDocument 311", "5000000801", None),
                       ("RECONCILE", "AGENT", "ok", None, None, None))
        p = _transfer_proposal(status="executed", scope="intra_plant", decisions=[APPROVE_MB],
                               execution={"status": "completed", "dry_run": False, "attempt": 1, "steps": steps,
                                          "reconcile": {"ok": True, "checks": [{"name": "sap_from decreased by 4", "ok": True}, {"name": "sap_to increased by 4", "ok": True}]}})
        p.update(id="P-RBK00001", type="rebook", parent="P-TEST0001")
        audit = [
            {"ts": "2026-12-02T09:00:00+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_started"},
            {"ts": "2026-12-02T09:00:02+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_completed"},
            {"ts": "2026-12-02T10:30:00+00:00", "run": "run1", "actor": "Luis Ortega", "event": "proposal_created", "proposal": "P-RBK00001", "parent": "P-TEST0001"},
            {"ts": "2026-12-02T15:00:00+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_started"},
            {"ts": "2026-12-02T15:00:02+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_completed"},
        ]
        j, by = self.build(p, audit)
        self.assertNotIn("match", by["RECONCILE"]["detail"].lower())
        self.assertIn("maximo was not compared", by["RECONCILE"]["detail"].lower())
        self.assertEqual(by["RECONCILE"]["title"], "Reconcile SAP balances")
        self.assertEqual(by["scan"]["ts"], "2026-12-02T10:30:00+00:00")
        self.assertEqual(by["scan"]["person"], "Luis Ortega")
        self.assertIn("P-TEST0001", by["scan"]["detail"])
        self.assertNotIn("Scan", by["scan"]["title"])

    def test_scan_time_is_the_scan_that_created_the_proposal(self):
        # The first scan never logged scan_completed; a later scan in the same process must not be credited.
        p = _transfer_proposal(status="proposed")
        audit = [
            {"ts": "2026-12-02T09:00:00+00:00", "run": "run1", "actor": "scan-bot", "event": "scan_started"},
            {"ts": "2026-12-02T09:00:01+00:00", "run": "run1", "actor": "scan-bot", "event": "proposal_created", "proposal": p["id"]},
            {"ts": "2026-12-02T14:00:00+00:00", "run": "run1", "actor": "later-bot", "event": "scan_started"},
            {"ts": "2026-12-02T14:00:05+00:00", "run": "run1", "actor": "later-bot", "event": "scan_completed"},
        ]
        _j, by = self.build(p, audit)
        self.assertEqual((by["scan"]["ts"], by["scan"]["person"]), ("2026-12-02T09:00:00+00:00", "scan-bot"))

    # 7, 9 ----------------------------------------------------------------------------------------------------------
    def test_policy_auto_approval_is_not_a_human_approval_and_does_not_run_itself(self):
        p = _transfer_proposal(status="auto_approvable", scope="intra_plant")
        p["approval"]["auto_approvable"] = True
        j, by = self.build(p, _base_audit())
        self.assertNotEqual(j["turn"]["owner_type"], "torq_agent")
        self.assertNotIn("Torq agent's turn", j["turn"]["line"])
        self.assertIn("only when someone starts it", j["turn"]["line"])
        self.assertNotEqual(by["approval"]["title"], "Human approval")

        auto = {"who": "policy:auto-approve", "ts": "2026-12-02T10:00:00+00:00", "decision": "approve", "reason": "auto-approved by policy"}
        p2 = _transfer_proposal(status="approved", scope="intra_plant", decisions=[auto])
        _j2, by2 = self.build(p2, _base_audit() + [{"ts": auto["ts"], "actor": auto["who"], "event": "decision", "proposal": p2["id"], "decision": "approve", "reason": auto["reason"]}])
        self.assertEqual(by2["approval"]["title"], "Policy approval")
        self.assertEqual(by2["approval"]["owner_type"], "torq_agent")
        self.assertIn("not by a person", by2["approval"]["detail"])

    def test_recorded_decision_fills_in_when_the_audit_row_is_missing(self):
        dec = {"who": "Luis Ortega", "ts": "2026-12-02T10:00:00+00:00", "decision": "approve", "reason": "ok", "role": "Storeroom Lead"}
        p = _transfer_proposal(status="approved", scope="intra_plant", decisions=[dec])
        _j, by = self.build(p, _base_audit())
        ap = by["approval"]
        self.assertEqual((ap["person"], ap["ts"], ap["role"]), ("Luis Ortega", "2026-12-02T10:00:00+00:00", "Storeroom Lead"))
        self.assertIsNone(ap["assigned_to"], "a completed approval must not read 'Holds step: <policy approver>'")


class TestAuditEvents(unittest.TestCase):
    def test_skips_http_and_broken_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            a = Audit(path)
            self.assertEqual(a.events(), [])
            a.log("scan_started")
            a.log("http", method="GET")
            self.assertEqual([r["event"] for r in a.events()], ["scan_started"])
            with open(path, "a", encoding="utf-8") as f:
                f.write('{"ts": "x", "event": "decis\n')  # truncated line from a crash
            a.log("decision", proposal="P-1")
            with open(path, "a", encoding="utf-8") as f:
                f.write('{"event": "st')  # still being written
            with mock.patch("agent.store.json.loads", wraps=json.loads) as loads:
                self.assertEqual([r["event"] for r in a.events()], ["scan_started", "decision"])
                self.assertEqual(loads.call_count, 4, "http lines are not parsed")
            with open(path, "a", encoding="utf-8") as f:
                f.write('ep"}\n')
            self.assertEqual([r["event"] for r in a.events()], ["scan_started", "decision", "step"])
            open(path, "w").close()  # truncated: start over
            a.log("demo_reset")
            self.assertEqual([r["event"] for r in a.events()], ["demo_reset"])

    def test_atomic_replace_and_deletion(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            tmp = os.path.join(d, "audit.jsonl.new")
            a = Audit(path)
            a.log("before_replace")
            self.assertEqual([r["event"] for r in a.events()], ["before_replace"])
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps({"ts": "2026-12-02T09:00:00+00:00", "run": "r2", "actor": "a", "event": "after_replace"}) + "\n")
            os.replace(tmp, path)
            self.assertEqual([r["event"] for r in a.events()], ["after_replace"])
            os.remove(path)
            self.assertEqual(a.events(), [])

    def test_non_http_event_mentioning_http_in_detail_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            a = Audit(path)
            a.log("decision", detail='saw text "event": "http" in note')
            a.log("http", method="GET")
            rows = a.events()
            self.assertEqual([r["event"] for r in rows], ["decision"])
            self.assertIn('"event": "http"', rows[0]["detail"])

    def test_corrupt_non_utf8_bytes_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            a = Audit(path)
            a.log("first_ok")
            with open(path, "ab") as f:
                f.write(b"\xff\xfe\x80invalid\n")
            a.log("second_ok")
            self.assertEqual([r["event"] for r in a.events()], ["first_ok", "second_ok"])

    def test_concurrent_readers_and_writer(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            a = Audit(path)
            total = 60
            errors = []
            stop = threading.Event()

            def writer():
                try:
                    for i in range(total):
                        a.log("tick", i=i)
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)
                finally:
                    stop.set()

            def reader():
                try:
                    prev = -1
                    while not stop.is_set():
                        rows = a.events()
                        idx = [r["i"] for r in rows]
                        if idx != list(range(len(idx))) or len(idx) < prev:
                            raise AssertionError(f"bad snapshot: {idx!r}")
                        prev = len(idx)
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=writer), threading.Thread(target=reader), threading.Thread(target=reader)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=15)
            self.assertEqual(errors, [])
            self.assertEqual([r["i"] for r in a.events()], list(range(total)))

    def test_external_process_append_is_seen(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "audit.jsonl")
            a = Audit(path)
            a.log("parent_event")
            self.assertEqual([r["event"] for r in a.events()], ["parent_event"])
            script = (
                "import json, sys\n"
                "with open(sys.argv[1], 'a', encoding='utf-8') as f:\n"
                "    f.write(json.dumps({'ts':'2026-12-02T10:00:00+00:00','run':'ext','actor':'other','event':'child_event'}) + '\\n')\n"
            )
            subprocess.run([sys.executable, "-c", script, path], check=True)
            self.assertEqual([r["event"] for r in a.events()], ["parent_event", "child_event"])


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

        # 2. Cross-plant run whose Maximo complete fails: the executor leaves the outbound delivery open in SAP.
        self.inject("complete")
        d2 = self.http.post(f"{base}/api/proposals/{seal['id']}/approve",
                            json={"approver": "Marcus Bell", "reason": "pump outage", "execute": True, "dry_run": False}).json()
        self.assertEqual(d2["status"], "compensated")
        by2 = _by_id(d2["job"])
        self.assertEqual(by2["SAP_DELIVERY"]["state"], "left_open")
        self.assertEqual(by2["SAP_GI_641"]["state"], "undone")
        self.assertEqual(by2["MX_INVUSE_COMPLETE"]["state"], "failed")
        self.assertNotEqual(by2["storeroom_release"]["state"], "done")
        self.assertNotIn("physical_issue", by2)
        self.assertEqual(d2["job"]["turn"]["owner_type"], "planner")
        self.assertIn("VL02N", d2["job"]["turn"]["line"])

        # 3. Approve again, then the storeroom lead confirms pick and release: only that live run makes the step done.
        d3a = self.http.post(f"{base}/api/proposals/{seal['id']}/approve", json={"approver": "Marcus Bell", "reason": "retry"}).json()
        self.assertEqual(d3a["status"], "approved")
        self.assertEqual(_by_id(d3a["job"])["storeroom_release"]["state"], "now")
        self.assertIn("VL02N", d3a["job"]["turn"]["line"])
        conf = self.http.post(f"{base}/api/personas/storeroom/{seal['id']}/confirm", json={"person": "Luis Ortega"})
        self.assertEqual(conf.status_code, 200, conf.text)
        d3 = self.http.get(f"{base}/api/proposals/{seal['id']}").json()
        self.assertEqual(d3["status"], "executed")
        by3 = _by_id(d3["job"])
        self.assertEqual((by3["approval"]["state"], by3["approval"]["person"]), ("done", "Marcus Bell"))
        self.assertTrue(by3["approval"]["ts"])
        self.assertEqual((by3["storeroom_release"]["state"], by3["storeroom_release"]["person"]), ("done", "Luis Ortega"))
        for sid in ("SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE", "audit"):
            self.assertEqual(by3[sid]["state"], "done", sid)
        self.assertEqual((by3["physical_issue"]["owner_type"], by3["physical_issue"]["state"]), ("technician", "waiting"))
        self.assertFalse(by3["physical_issue"]["recorded_in_torq"])
        self.assertIn("waiting on technician, not recorded in torq", d3["job"]["turn"]["line"].lower())
        self.assertIn("VL02N", d3["job"]["turn"]["line"])

        # 4. Failed and compensated (armed fault on Maximo complete for intra-plant BRG-6204).
        brg = self.pick(props, "BRG-6204")
        self.inject("complete")
        d4 = self.http.post(f"{base}/api/proposals/{brg['id']}/approve",
                            json={"approver": "Luis Ortega", "reason": "try transfer", "execute": True, "dry_run": False}).json()
        self.assertEqual(d4["status"], "compensated")
        by4 = _by_id(d4["job"])
        self.assertEqual(by4["SAP_311"]["state"], "undone")
        self.assertEqual(by4["MX_INVUSE_CREATE"]["state"], "undone")
        self.assertEqual(by4["MX_INVUSE_COMPLETE"]["state"], "failed")
        self.assertEqual(by4["RECONCILE"]["state"], "waiting")
        self.assertEqual(by4["audit"]["state"], "done")

        # 5. Executed by someone other than the storeroom lead: the pick is not recorded, so the storeroom still has the turn.
        d5 = self.http.post(f"{base}/api/proposals/{brg['id']}/approve",
                            json={"approver": "Marcus Bell", "reason": "retry", "execute": True, "dry_run": False}).json()
        self.assertEqual(d5["status"], "executed")
        self.assertEqual(_by_id(d5["job"])["storeroom_release"]["state"], "waiting")
        self.assertEqual(d5["job"]["turn"]["owner_type"], "storeroom")
        self.assertIn("waiting on storeroom, pick not recorded in torq", d5["job"]["turn"]["line"].lower())

        # 6. Rejected proposal via POST /api/proposals/{id}/reject
        other = next(x for x in props if x["actionable"] and x["status"] == "proposed" and x["id"] not in (seal["id"], brg["id"]))
        d6 = self.http.post(f"{base}/api/proposals/{other['id']}/reject",
                            json={"approver": "Marcus Bell", "reason": "deferred to next outage"}).json()
        self.assertEqual(d6["status"], "rejected")
        by6 = _by_id(d6["job"])
        self.assertEqual((by6["approval"]["state"], by6["approval"]["person"]), ("failed", "Marcus Bell"))
        self.assertIn("deferred to next outage", by6["approval"]["detail"])
        self.assertIsNone(d6["job"]["turn"]["owner_type"])

    def test_job_view_error_never_breaks_the_proposal_or_execute_response(self):
        base = self.base()
        props = self.scan()
        seal = self.pick(props, "SEAL-3300")

        # A line cut short in the audit log (for example by a crash) is skipped, not raised.
        with open(self.o.audit.path, "a", encoding="utf-8") as f:
            f.write('{"ts": "2026-12-02T09:00:00+00:00", "event": "deci\n')
        r = self.http.get(f"{base}/api/proposals/{seal['id']}")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIsNotNone(r.json()["job"])

        # Any other failure while building the view returns job: null and is logged; the posting/decision still comes back as a success.
        with mock.patch("agent.job.build", side_effect=RuntimeError("boom")), self.assertLogs("agent.orchestrator", "ERROR") as logs:
            r1 = self.http.get(f"{base}/api/proposals/{seal['id']}")
            r2 = self.http.post(f"{base}/api/proposals/{seal['id']}/approve",
                                json={"approver": "Marcus Bell", "reason": "go", "execute": True, "dry_run": False})
            brg = self.pick(props, "BRG-6204")
            r3a = self.http.post(f"{base}/api/proposals/{brg['id']}/approve",
                                 json={"approver": "Luis Ortega", "reason": "go", "execute": False})
            r3 = self.http.post(f"{base}/api/proposals/{brg['id']}/execute",
                                json={"approver": "Luis Ortega", "dry_run": False})
            other = next(x for x in props if x["actionable"] and x["status"] == "proposed" and x["id"] not in (seal["id"], brg["id"]))
            r4 = self.http.post(f"{base}/api/proposals/{other['id']}/reject",
                                json={"approver": "Marcus Bell", "reason": "hold"})
        self.assertEqual((r1.status_code, r2.status_code, r3a.status_code, r3.status_code, r4.status_code), (200, 200, 200, 200, 200))
        for resp in (r1, r2, r3a, r3, r4):
            self.assertIsNone(resp.json()["job"])
        self.assertEqual(r2.json()["status"], "executed")
        self.assertEqual(r3.json()["status"], "executed")
        self.assertEqual(r4.json()["status"], "rejected")
        self.assertTrue(any("job view" in line for line in logs.output))

    def test_api_rejecting_compensated_cross_plant_keeps_open_delivery(self):
        base = self.base()
        props = self.scan()
        seal = self.pick(props, "SEAL-3300")
        self.inject("complete")
        comp = self.http.post(f"{base}/api/proposals/{seal['id']}/approve",
                              json={"approver": "Marcus Bell", "reason": "try", "execute": True, "dry_run": False}).json()
        self.assertEqual(comp["status"], "compensated")
        rej = self.http.post(f"{base}/api/proposals/{seal['id']}/reject",
                             json={"approver": "Marcus Bell", "reason": "abandon"}).json()
        self.assertEqual(rej["status"], "rejected")
        by = _by_id(rej["job"])
        self.assertEqual(by["SAP_DELIVERY"]["state"], "left_open")
        self.assertEqual(by["SAP_GI_641"]["state"], "undone")
        self.assertEqual(rej["job"]["turn"]["owner_type"], "planner")
        self.assertIn("VL02N", rej["job"]["turn"]["line"])

    def test_api_executed_requisition_and_rebook(self):
        base = self.base()
        props = self.scan()
        req = next((x for x in props if x["type"] == "requisition" and x["actionable"] and x["status"] == "proposed"), None)
        self.assertIsNotNone(req, "expected a requisition proposal in seed data")
        dr = self.http.post(f"{base}/api/proposals/{req['id']}/approve",
                            json={"approver": "Kevin Doyle", "reason": "buy part", "execute": True, "dry_run": False})
        self.assertEqual(dr.status_code, 200, dr.text)
        jr = dr.json()["job"]
        byr = _by_id(jr)
        self.assertEqual(dr.json()["status"], "executed")
        self.assertEqual(byr["RECONCILE"]["title"], "Check SAP returned a requisition number")
        self.assertNotIn("match", byr["RECONCILE"]["detail"].lower())
        self.assertEqual((byr["purchasing"]["owner_type"], byr["purchasing"]["state"]), ("purchasing", "waiting"))
        self.assertFalse(byr["purchasing"]["recorded_in_torq"])
        self.assertEqual(jr["turn"]["owner_type"], "purchasing")
        self.assertNotIn("technician", jr["turn"]["line"].lower())

        brg = self.pick(props, "BRG-6204")
        db = self.http.post(f"{base}/api/proposals/{brg['id']}/approve",
                            json={"approver": "Luis Ortega", "reason": "move", "execute": True, "dry_run": False})
        self.assertEqual(db.status_code, 200, db.text)
        self.assertEqual(db.json()["status"], "executed")
        all_after = self.http.get(f"{base}/api/proposals").json()["proposals"]
        rb = next((x for x in all_after if x["type"] == "rebook" and x.get("parent") == brg["id"] and x.get("actionable")), None)
        self.assertIsNotNone(rb, "expected an actionable rebook proposal after executing BRG-6204")
        dk = self.http.post(f"{base}/api/proposals/{rb['id']}/approve",
                            json={"approver": "Marcus Bell", "reason": "rebook", "execute": True, "dry_run": False})
        self.assertEqual(dk.status_code, 200, dk.text)
        jk = dk.json()["job"]
        byk = _by_id(jk)
        self.assertEqual(dk.json()["status"], "executed")
        self.assertEqual(byk["scan"]["title"], "Created by transfer execution")
        self.assertIn(brg["id"], byk["scan"]["detail"])
        self.assertEqual(byk["RECONCILE"]["title"], "Reconcile SAP balances")
        self.assertIn("maximo was not compared", byk["RECONCILE"]["detail"].lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
