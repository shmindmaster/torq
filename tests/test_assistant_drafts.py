"""Operator assistant: draft actions. The assistant prepares approve, reject and scan drafts; nothing changes until a named person submits one, and the
audit records "drafted by assistant, submitted by <person>".

Run:  python -I -m pytest tests/test_assistant_drafts.py -q
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assistant_lab import AssistantCase  # noqa: E402

from agent.assistant.drafts import DraftError, DraftStale, Drafts  # noqa: E402


class DraftCase(AssistantCase):
    history = False

    def setUp(self):
        self.d = Drafts(self.o)

    def prop(self, item, type_="transfer"):
        return self.lab.pick(item, type_)

    def events(self, name):
        return [r for r in self.o.audit.read(10 ** 7) if r["event"] == name]


class TestDraftingChangesNothing(DraftCase):
    def test_an_approve_draft_leaves_the_proposal_and_decisions_untouched(self):
        p = self.prop("BLT-B68")
        before = json.dumps(self.o.get(p["id"]), sort_keys=True)
        d = self.d.draft_approve(p["id"], "ok for the bagging line", question="approve the belt")
        self.assertEqual((d.kind, d.status, d.proposal_id), ("approve", "draft", p["id"]))
        self.assertEqual(json.dumps(self.o.get(p["id"]), sort_keys=True), before)
        self.assertEqual(self.o.get(p["id"])["decisions"], [])

    def test_drafting_is_audited_as_the_assistant_and_not_as_a_decision(self):
        p = self.prop("CON-3P-40A")
        n_decisions = len(self.events("decision"))
        d = self.d.draft_approve(p["id"], "fine")
        ev = [e for e in self.events("assistant_draft_created") if e.get("draft") == d.id]
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["actor"], ev[0]["proposal"], ev[0]["action"]), ("assistant", p["id"], "approve"))
        self.assertEqual(len(self.events("decision")), n_decisions)

    def test_the_card_names_the_person_policy_expects_to_decide(self):
        d = self.d.draft_approve(self.prop("BRG-6310-SKF", "duplicate_item")["id"], "same part")
        self.assertEqual(d.suggested_approver["name"], "Tom Brennan")
        self.assertTrue(any("Master Data Steward" in n or "merge" in n.lower() for n in d.notes))
        self.assertIn("drafted by assistant", d.recorded_text)

    def test_drafts_survive_a_restart(self):
        p = self.prop("IMP-PMP-4X3")
        d = self.d.draft_reject(p["id"], "hold until the Geismar outage is rescheduled")
        again = Drafts(self.o).get(d.id)
        self.assertEqual((again.kind, again.reason, again.status), ("reject", "hold until the Geismar outage is rescheduled", "draft"))


class TestSubmitting(DraftCase):
    def test_submitting_an_approval_records_the_person_and_the_assistant(self):
        p = self.prop("BLT-SYNC-8M")
        d = self.d.draft_approve(p["id"], "approved for the Thursday PM")
        res = self.d.submit(d.id, "Luis Ortega")
        stored = self.o.get(p["id"])
        self.assertEqual(stored["status"], "approved")
        self.assertEqual(stored["decisions"][-1]["who"], "Luis Ortega")
        self.assertEqual(stored["decisions"][-1]["role"], "Storeroom Lead")
        self.assertIn("approved for the Thursday PM", stored["decisions"][-1]["reason"])
        self.assertIn("drafted by assistant", stored["decisions"][-1]["reason"])
        self.assertEqual(stored["execution"]["status"], "none")      # approving never executes
        self.assertEqual((res.status, res.submitted_by), ("submitted", "Luis Ortega"))
        sub = [e for e in self.events("assistant_draft_submitted") if e.get("draft") == d.id][0]
        self.assertEqual((sub["drafted_by"], sub["submitted_by"], sub["actor"], sub["proposal"]), ("assistant", "Luis Ortega", "Luis Ortega", p["id"]))
        self.assertEqual(sub["message"], "Drafted by assistant, submitted by Luis Ortega")
        dec = [e for e in self.events("decision") if e["proposal"] == p["id"]]
        self.assertEqual((len(dec), dec[0]["actor"], dec[0]["decision"]), (1, "Luis Ortega", "approve"))

    def test_submitting_a_rejection_needs_a_reason_and_records_it(self):
        p = self.prop("MTR-5HP-1800")
        with self.assertRaises(DraftError):
            self.d.draft_reject(p["id"], "  ")
        d = self.d.draft_reject(p["id"], "recount the crib first")
        self.d.submit(d.id, "Marcus Bell")
        stored = self.o.get(p["id"])
        self.assertEqual(stored["status"], "rejected")
        self.assertTrue(stored["decisions"][-1]["reason"].startswith("recount the crib first"))
        self.assertIn("drafted by assistant", stored["decisions"][-1]["reason"])

    def test_a_draft_is_submitted_once(self):
        p = self.prop("COUP-GRID-1060")
        d = self.d.draft_approve(p["id"], "go")
        self.d.submit(d.id, "Luis Ortega")
        with self.assertRaises(DraftError) as cm:
            self.d.submit(d.id, "Luis Ortega")
        self.assertIn("already submitted", str(cm.exception))
        self.assertEqual(len(self.o.get(p["id"])["decisions"]), 1)

    def test_the_assistant_and_policy_actors_cannot_submit(self):
        p = self.prop("VLV-SOL-24")
        d = self.d.draft_approve(p["id"], "go")
        for who in ("", "  ", "assistant", "Assistant", "policy:auto-approve"):
            with self.assertRaises(DraftError, msg=repr(who)):
                self.d.submit(d.id, who)
        self.assertEqual(self.o.get(p["id"])["decisions"], [])
        self.assertEqual(self.d.get(d.id).status, "draft")

    def test_a_scan_draft_runs_the_scan_as_the_person_who_submits_it(self):
        d = self.d.draft_scan(question="start a scan")
        self.assertEqual((d.kind, d.proposal_id), ("scan", None))
        self.assertEqual([e for e in self.events("scan_started") if e["actor"] == "Dana Whitfield"], [])
        res = self.d.submit(d.id, "Dana Whitfield")
        self.assertTrue([e for e in self.events("scan_started") if e["actor"] == "Dana Whitfield"])
        self.assertEqual(res.status, "submitted")
        self.assertGreater(res.result["proposals"], 0)

    def test_if_the_proposal_changed_meanwhile_the_draft_stays_open_with_the_reason(self):
        p = self.prop("SNS-PROX-M18")
        d = self.d.draft_approve(p["id"], "go")
        self.o.reject(p["id"], "Marcus Bell", "no")
        with self.assertRaises(DraftError) as cm:
            self.d.submit(d.id, "Luis Ortega")
        self.assertIsInstance(cm.exception, DraftStale)
        self.assertIn("changed since", str(cm.exception))
        self.assertEqual(self.d.get(d.id).status, "draft")
        self.assertIn("changed since", self.d.get(d.id).last_error)

    def test_discarding_closes_the_draft_without_a_decision(self):
        p = self.prop("BRG-22210")
        d = self.d.draft_approve(p["id"], "go")
        self.d.discard(d.id, "Luis Ortega")
        self.assertEqual(self.d.get(d.id).status, "discarded")
        self.assertEqual(self.o.get(p["id"])["decisions"], [])
        with self.assertRaises(DraftError):
            self.d.submit(d.id, "Luis Ortega")
        self.assertTrue([e for e in self.events("assistant_draft_discarded") if e.get("draft") == d.id])


class TestDraftValidation(DraftCase):
    def test_only_actionable_open_proposals_can_be_drafted(self):
        info = next(p for p in self.o.proposals()["proposals"] if not p["actionable"])
        with self.assertRaises(DraftError) as cm:
            self.d.draft_approve(info["id"], "x")
        self.assertIn("informational", str(cm.exception))
        with self.assertRaises(DraftError):
            self.d.draft_approve("P-DEADBEEF", "x")
        done = self.prop("BRG-6204")
        self.o.reject(done["id"], "Luis Ortega", "no")
        with self.assertRaises(DraftError) as cm:
            self.d.draft_approve(done["id"], "x")
        self.assertIn("already rejected", str(cm.exception))

    def test_listing_returns_open_drafts_first(self):
        a = self.d.draft_scan()
        self.d.discard(a.id, "Luis Ortega")
        b = self.d.draft_scan()
        ids = [x.id for x in self.d.list()]
        self.assertLess(ids.index(b.id), ids.index(a.id))


class TestWrongTypesAndLimits(DraftCase):
    def test_non_string_inputs_are_draft_errors_not_crashes(self):
        pid = self.prop("GSK-SPW-150")["id"]
        for bad in (123, {"a": 1}, ["P-1"], 1.5, True):
            with self.assertRaises(DraftError, msg=repr(bad)):
                self.d.draft_approve(bad, "x")
            with self.assertRaises(DraftError, msg=repr(bad)):
                self.d.draft_approve(pid, bad)
            with self.assertRaises(DraftError, msg=repr(bad)):
                self.d.draft_reject(pid, bad)
        d = self.d.draft_approve(pid, "fine")
        for bad in (123, {"a": 1}, ["Luis Ortega"], True):
            with self.assertRaises(DraftError, msg=repr(bad)):
                self.d.submit(d.id, bad)
            with self.assertRaises(DraftError, msg=repr(bad)):
                self.d.discard(d.id, bad)
        self.assertEqual(self.d.get(d.id).status, "draft")

    def test_comments_and_reasons_are_capped_at_2000_characters(self):
        pid = self.prop("FLT-AIR-220")["id"]
        self.assertEqual(len(self.d.draft_approve(pid, "c" * 2000).comment), 2000)
        self.assertEqual(len(self.d.draft_reject(pid, "r" * 2000).reason), 2000)
        with self.assertRaises(DraftError) as cm:
            self.d.draft_approve(pid, "c" * 2001)
        self.assertIn("2000", str(cm.exception))
        with self.assertRaises(DraftError):
            self.d.draft_reject(pid, "r" * 2001)


class TestStaleDrafts(DraftCase):
    def test_a_second_approval_after_another_approval_is_refused(self):
        p = self.prop("BRG-6206")
        a, b = self.d.draft_approve(p["id"], "first"), self.d.draft_approve(p["id"], "second")
        self.d.submit(a.id, "Luis Ortega")
        with self.assertRaises(DraftStale):
            self.d.submit(b.id, "Marcus Bell")
        self.assertEqual(len(self.o.get(p["id"])["decisions"]), 1)
        self.assertEqual(self.d.get(b.id).status, "draft")

    def test_a_rejection_after_an_approval_is_refused(self):
        p = self.prop("FLT-AIR-220")
        rej, app = self.d.draft_reject(p["id"], "hold"), self.d.draft_approve(p["id"], "go")
        self.d.submit(app.id, "Luis Ortega")
        with self.assertRaises(DraftStale):
            self.d.submit(rej.id, "Marcus Bell")
        self.assertEqual(self.o.get(p["id"])["status"], "approved")

    def test_a_new_decision_with_the_same_status_is_still_a_change(self):
        p = self.prop("GSK-SPW-150")
        self.o.approve(p["id"], "Luis Ortega", "first")                      # status approved, one decision
        d = self.d.draft_approve(p["id"], "again")
        self.o.approve(p["id"], "Marcus Bell", "also")                       # same status, two decisions
        with self.assertRaises(DraftStale):
            self.d.submit(d.id, "Luis Ortega")
        self.assertEqual(len(self.o.get(p["id"])["decisions"]), 2)

    def test_a_proposal_a_rescan_dropped_is_stale_not_unknown(self):
        p = self.prop("BRG-6205")
        d = self.d.draft_approve(p["id"], "go")
        rows = self.o.store.load()
        del rows[p["id"]]                                                   # a rescan re-derived the proposal under another id
        self.o.store.save(rows)
        with self.assertRaises(DraftStale) as cm:
            self.d.submit(d.id, "Luis Ortega")
        self.assertIn(p["id"], str(cm.exception))
        got = self.d.get(d.id)
        self.assertEqual(got.status, "draft")
        self.assertIn(p["id"], got.last_error)

    def test_a_changed_quantity_under_the_same_id_is_stale(self):
        p = self.prop("SEAL-3300")
        d = self.d.draft_approve(p["id"], "go")
        rows = self.o.store.load()
        rows[p["id"]]["qty"] = rows[p["id"]]["qty"] + 1                     # same id, status and decisions: only the quantity moved
        self.o.store.save(rows)
        with self.assertRaises(DraftStale):
            self.d.submit(d.id, "Luis Ortega")
        self.assertTrue(self.d.get(d.id).last_error)
        self.assertEqual(self.o.get(p["id"])["decisions"], [])

    def test_an_unchanged_proposal_still_submits(self):
        p = self.prop("CON-3P-40A")
        d = self.d.draft_approve(p["id"], "go")
        self.assertEqual((d.base_status, d.base_decisions), ("proposed", 0))
        self.assertEqual(self.d.submit(d.id, "Luis Ortega").status, "submitted")


if __name__ == "__main__":
    unittest.main()
