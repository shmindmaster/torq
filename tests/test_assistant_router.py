"""Operator assistant: entity extraction and the offline intent router. Pure functions, no servers.

Run:  python -I -m pytest tests/test_assistant_router.py -q
"""
import datetime as dt
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)

from agent.assistant.catalog import Catalog  # noqa: E402
from agent.assistant.router import route  # noqa: E402
from agent.config import load_json  # noqa: E402
from agent.profile import Profile  # noqa: E402

TODAY = dt.date(2026, 12, 2)
PID = "P-995BFE70"


def make_catalog():
    with open(os.path.join(LAB, "data", "items.json"), encoding="utf-8") as f:
        items = json.load(f)
    mapping = load_json(os.path.join(LAB, "config", "mapping.json"))
    return Catalog.from_parts(items, Profile(), mapping["storerooms"])


CAT = make_catalog()

# (question, intent, expected args: every key must match exactly, or for a list/str value be contained in the arg)
PHRASINGS = [
    ("why is SEAL-3300 waiting on Marcus?", "explain_proposal", {"item": "SEAL-3300", "person": "Marcus Bell"}),
    ("what did we post for the P-207A seal?", "trace_execution", {"asset": "P-207A"}),
    ("show duplicates of 6205 bearings", "lookup_material", {"focus": "duplicates", "query": "6205"}),
    ("how much did we avoid buying this week at Geismar?", "value_record", {"plant": "1720", "days": 7}),
    (f"Explain {PID}", "explain_proposal", {"proposal_id": PID}),
    ("which proposals are waiting for approval at Pasadena?", "find_proposals", {"status": "waiting", "plant": "1710"}),
    ("list critical proposals at Geismar", "find_proposals", {"criticality": "A", "plant": "1720"}),
    ("what is waiting on Marcus?", "find_proposals", {"approver": "Marcus Bell", "status": "waiting"}),
    ("what needs approval?", "find_proposals", {"status": "waiting"}),
    ("show open requisitions", "find_proposals", {"type": "requisition", "status": "open"}),
    ("how many BRG-6205 do we have at Geismar?", "lookup_material", {"item": "BRG-6205", "plant": "1720", "focus": "stock"}),
    ("is there stock of the P-207A seal at Pasadena?", "lookup_material", {"asset": "P-207A", "plant": "1710", "focus": "stock"}),
    ("are there open reservations on BLT-B68?", "lookup_material", {"item": "BLT-B68", "focus": "reservations"}),
    ("is SAP up?", "connection_health", {}),
    ("check the connection health of both systems", "connection_health", {}),
    (f"trace {PID}", "trace_execution", {"proposal_id": PID}),
    ("did the SEAL-3300 transfer execute?", "trace_execution", {"item": "SEAL-3300"}),
    ("show the audit trail for BRG-6205", "trace_execution", {"item": "BRG-6205"}),
    ("what happened to the VFD-ACS580-15 transfer?", "trace_execution", {"item": "VFD-ACS580-15"}),
    (f"approve {PID} with comment 'ok for the Thursday outage'", "draft_approve", {"proposal_id": PID, "comment": "ok for the Thursday outage"}),
    ("reject the SEAL-3300 transfer because the crib recount is pending", "draft_reject", {"item": "SEAL-3300", "reason": "the crib recount is pending"}),
    ("start a scan", "draft_scan", {}),
    ("what can you do?", "help", {}),
    ("show the value record", "value_record", {}),
    ("how much working capital did we release this month?", "value_record", {"days": 30}),
    ("which parts are interchangeable with SKF 6205?", "lookup_material", {"focus": "duplicates"}),
    ("why was BRG-6310-SKF routed to Tom?", "explain_proposal", {"item": "BRG-6310-SKF", "person": "Tom Brennan"}),
    ("what's blocking the SEAL-3300 STO?", "explain_proposal", {"item": "SEAL-3300"}),
    ("list rejected proposals", "find_proposals", {"status": "rejected"}),
    ("show me executed transfers from yesterday", "find_proposals", {"status": "executed", "type": "transfer", "days": 1}),
    ("where is BLT-B68?", "lookup_material", {"item": "BLT-B68"}),
    ("which documents were posted for P-207A?", "trace_execution", {"asset": "P-207A"}),
    ("are there duplicates for BRG-6310?", "lookup_material", {"item": "BRG-6310", "focus": "duplicates"}),
    (f"draft an approval for {PID} saying looks good", "draft_approve", {"proposal_id": PID, "comment": "looks good"}),
    ("run a scan now", "draft_scan", {}),
    ("how much did we save?", "value_record", {}),
    ("what did Tom approve this week?", "find_proposals", {"decided_by": "Tom Brennan", "days": 7}),
    ("which seals are critical?", "find_proposals", {"criticality": "A", "query": "seals"}),
    ("what did we post for the P-207A seal?", "trace_execution", {"asset": "P-207A", "query": "seal"}),
]


def matches(args, expected):
    for k, want in expected.items():
        got = args.get(k)
        if k == "query":
            if want.lower() not in str(got or "").lower():
                return False
        elif got != want:
            return False
    return True


class TestRouter(unittest.TestCase):
    def test_phrasings_route_to_the_right_intent_with_the_right_arguments(self):
        failures = []
        for q, intent, expected in PHRASINGS:
            plan = route(q, CAT, today=TODAY)
            if plan.intent != intent or not matches(plan.args, expected):
                failures.append(f"{q!r}: got {plan.intent} {plan.args}, wanted {intent} {expected}")
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

    def test_at_least_fifteen_distinct_phrasings_are_covered(self):
        self.assertGreaterEqual(len({q for q, _, _ in PHRASINGS}), 15)

    def test_a_follow_up_without_a_subject_uses_the_proposal_on_screen(self):
        plan = route("who needs to approve this?", CAT, context={"proposal": PID}, today=TODAY)
        self.assertEqual((plan.intent, plan.args.get("proposal_id")), ("explain_proposal", PID))
        plan = route("what did we post for it?", CAT, context={"proposal": PID}, today=TODAY)
        self.assertEqual((plan.intent, plan.args.get("proposal_id")), ("trace_execution", PID))

    def test_nonsense_is_unknown_and_never_guesses_a_write(self):
        for q in ("asdf qwerty", "", "tell me a joke about bananas"):
            self.assertEqual(route(q, CAT, today=TODAY).intent, "unknown", q)

    def test_questions_never_route_to_a_draft_unless_asked_to_act(self):
        for q in ("who needs to approve SEAL-3300?", "why was it approved?", "which proposals did Marcus reject?", "what scan found this?"):
            self.assertFalse(route(q, CAT, today=TODAY).intent.startswith("draft_"), q)

    def test_lower_case_and_punctuated_item_numbers_resolve(self):
        self.assertEqual(route("why is seal 3300 waiting", CAT, today=TODAY).args.get("item"), "SEAL-3300")
        self.assertEqual(route("stock of brg-6205-b?", CAT, today=TODAY).args.get("item"), "BRG-6205-B")

    def test_the_longest_item_number_wins(self):
        self.assertEqual(route("where is BRG-6205-FAG", CAT, today=TODAY).args.get("item"), "BRG-6205-FAG")

    def test_time_windows(self):
        self.assertEqual(route("value avoided today", CAT, today=TODAY).args.get("days"), 1)
        self.assertEqual(route("value avoided in the last 14 days", CAT, today=TODAY).args.get("days"), 14)
        self.assertEqual(route("value avoided this week", CAT, today=TODAY).args.get("days"), 7)

    def test_a_bare_part_number_or_proposal_id_gets_the_obvious_answer(self):
        self.assertEqual(route("SEAL-3300", CAT, today=TODAY).intent, "lookup_material")
        self.assertEqual(route(PID, CAT, today=TODAY).intent, "explain_proposal")
        self.assertEqual(route("P-207A", CAT, today=TODAY).intent, "lookup_material")


if __name__ == "__main__":
    unittest.main()
