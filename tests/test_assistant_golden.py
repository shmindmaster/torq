"""Operator assistant: golden question-answer tests through the whole offline path (router, tools, composer). The LLM mode is off.

Every answer must cite records that exist: proposal ids in the store, SAP and Maximo document numbers on executed steps, audit ids in the audit log.

Run:  python -I -m pytest tests/test_assistant_golden.py -q
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assistant_lab import AssistantCase  # noqa: E402

from agent.assistant.service import Assistant  # noqa: E402
from agent.assistant.workspace import audit_ref  # noqa: E402


class Golden(AssistantCase):
    def setUp(self):
        self.a = Assistant(self.o, llm=False)

    def ask(self, q, context=None):
        return self.a.ask(q, context)

    def cited(self, ans, kind):
        return {c["id"] for c in ans["citations"] if c["kind"] == kind}

    def assertCitationsAreReal(self, ans):
        store = self.o.store.load()
        docs = {str(s["doc"]["number"]) for p in store.values() for s in (p.get("execution") or {}).get("steps", []) if s.get("doc")}
        audit = {audit_ref(r) for r in self.o.audit.read(10 ** 7) if r["event"] != "http"}
        for c in ans["citations"]:
            if c["kind"] == "proposal":
                self.assertIn(c["id"], store)
                self.assertEqual(c["href"], f"/#/proposal/{c['id']}")
            elif c["kind"] in ("sap_doc", "maximo_doc"):
                self.assertIn(c["id"], docs)
                self.assertEqual(c["system"], "SAP" if c["kind"] == "sap_doc" else "MAXIMO")
            elif c["kind"] == "audit":
                self.assertIn(c["id"], audit)
            self.assertTrue(c["href"].startswith("/"))


class TestGoldenOpenWorkspace(Golden):
    history = False

    def test_why_is_the_seal_waiting_on_marcus(self):
        pid = self.lab.pick("SEAL-3300")["id"]
        a = self.ask("why is SEAL-3300 waiting on Marcus?")
        self.assertEqual((a["intent"], a["mode"], a["error"]), ("explain_proposal", "rules", None))
        self.assertIn("Marcus Bell", a["text"])
        self.assertIn("Criticality A", a["text"])
        self.assertIn("waiting", a["text"])
        self.assertIn(pid, self.cited(a, "proposal"))
        self.assertEqual([t["name"] for t in a["tools"]], ["explain_proposal"])
        self.assertCitationsAreReal(a)

    def test_if_the_person_named_is_not_the_approver_it_says_who_is(self):
        a = self.ask("why is BLT-B68 waiting on Marcus?")
        self.assertIn("Luis Ortega", a["text"])
        self.assertIn("not Marcus Bell", a["text"])

    def test_what_is_waiting_on_a_person(self):
        a = self.ask("what is waiting on Luis?")
        self.assertEqual(a["intent"], "find_proposals")
        table = next(b for b in a["blocks"] if b["type"] == "table")
        self.assertTrue(table["rows"])
        self.assertIn("Luis Ortega", a["text"])
        self.assertCitationsAreReal(a)

    def test_duplicates_of_6205_bearings(self):
        merge = self.lab.pick("BRG-6205", "duplicate_item")["id"]
        a = self.ask("show duplicates of 6205 bearings")
        self.assertEqual(a["intent"], "lookup_material")
        for item in ("BRG-6205", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-B"):
            self.assertIn(item, a["text"])
        self.assertIn(merge, self.cited(a, "proposal"))
        self.assertCitationsAreReal(a)

    def test_stock_by_plant_and_reservations(self):
        a = self.ask("how many BLT-B68 do we have at Pasadena?")
        self.assertIn("SATELLITE 8 on hand, 7 reserved, 1 available", a["text"])
        self.assertIn("WO-10305", str(a["blocks"]))

    def test_system_health(self):
        a = self.ask("Is SAP up?")
        self.assertEqual(a["intent"], "connection_health")
        self.assertIn("SAP S/4HANA", a["text"])
        self.assertIn("healthy", a["text"])

    def test_a_draft_request_returns_a_draft_and_changes_nothing(self):
        p = self.lab.pick("BLT-SYNC-8M")
        a = self.ask(f"approve {p['id']} with comment 'ok for the Thursday PM'")
        self.assertEqual(a["intent"], "draft_approve")
        self.assertEqual(len(a["drafts"]), 1)
        d = a["drafts"][0]
        self.assertEqual((d["kind"], d["status"], d["comment"]), ("approve", "draft", "ok for the Thursday PM"))
        self.assertIn("Nothing has changed", a["text"])
        self.assertEqual(self.o.get(p["id"])["status"], "proposed")
        self.assertEqual([b["type"] for b in a["blocks"]].count("draft"), 1)

    def test_a_draft_by_item_name_resolves_the_open_proposal(self):
        a = self.ask("reject the VLV-SOL-24 transfer because the coil was replaced")
        self.assertEqual(a["intent"], "draft_reject")
        self.assertEqual((a["drafts"][0]["item"], a["drafts"][0]["reason"]), ("VLV-SOL-24", "the coil was replaced"))

    def test_an_ambiguous_item_asks_which_proposal_instead_of_guessing(self):
        a = self.ask("approve BRG-6205")
        self.assertEqual(a["drafts"], [])
        self.assertIn("more than one", a["text"])
        self.assertTrue(len(a["suggestions"]) >= 2)

    def test_a_scan_draft(self):
        a = self.ask("start a scan")
        self.assertEqual((a["intent"], a["drafts"][0]["kind"]), ("draft_scan", "scan"))

    def test_the_proposal_on_screen_answers_follow_ups(self):
        pid = self.lab.pick("SEAL-3300")["id"]
        a = self.ask("who needs to approve this?", {"proposal": pid})
        self.assertIn("Marcus Bell", a["text"])
        self.assertEqual(a["context"]["proposal"], pid)

    def test_unknown_proposal_is_a_clear_answer_not_a_crash(self):
        a = self.ask("explain P-DEADBEEF")
        self.assertIn("There is no proposal P-DEADBEEF", a["text"])
        self.assertEqual(a["error"], "not_found")

    def test_nonsense_gets_help_and_suggestions(self):
        a = self.ask("tell me a joke about bananas")
        self.assertEqual(a["intent"], "unknown")
        self.assertTrue(a["suggestions"])
        self.assertEqual(a["drafts"], [])

    def test_empty_and_oversized_questions(self):
        self.assertEqual(self.ask("   ")["error"], "empty")
        self.assertEqual(self.ask("x" * 5000)["error"], "too_long")

    def test_every_suggested_question_gets_a_real_answer(self):
        for q in self.a.suggestions():
            a = self.ask(q)
            self.assertNotEqual(a["intent"], "unknown", q)
            self.assertIn(a["error"], (None, "not_found"), q)
            self.assertTrue(a["text"], q)
            self.assertCitationsAreReal(a)


class TestGoldenWithHistory(Golden):
    def test_what_did_we_post_for_the_p207a_seal(self):
        a = self.ask("what did we post for the P-207A seal?")
        self.assertEqual(a["intent"], "trace_execution")
        steps = {s["step"]: s["doc"]["number"] for s in self.o.get(self.lab.sto["id"])["execution"]["steps"] if s.get("doc")}
        for step in ("SAP_PO_CREATE", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE"):
            self.assertIn(steps[step], a["text"])
        self.assertIn("reconciled", a["text"])
        self.assertTrue(self.cited(a, "sap_doc") >= {steps["SAP_GI_641"], steps["SAP_GR_101"]})
        self.assertIn(steps["MX_INVUSE_CREATE"], self.cited(a, "maximo_doc"))
        self.assertTrue(self.cited(a, "audit"))
        self.assertCitationsAreReal(a)

    def test_how_much_did_we_avoid_buying_this_week_at_geismar(self):
        a = self.ask("how much did we avoid buying this week at Geismar?")
        self.assertEqual(a["intent"], "value_record")
        self.assertIn("$2,560.00", a["text"])
        self.assertIn("Geismar Works", a["text"])
        self.assertIn("last 7 days", a["text"])
        self.assertNotIn("$99.40", a["text"])                       # the Pasadena 311 is not Geismar
        self.assertIn(self.lab.sto["id"], self.cited(a, "proposal"))
        self.assertIn("VALUE", self.cited(a, "value"))
        self.assertCitationsAreReal(a)

    def test_what_did_marcus_decide(self):
        a = self.ask("what did Marcus approve this week?")
        self.assertEqual(a["intent"], "find_proposals")
        self.assertIn(self.lab.sto["id"], self.cited(a, "proposal"))

    def test_trace_of_an_unexecuted_proposal_says_so(self):
        a = self.ask(f"trace {self.lab.open_req['id']}")
        self.assertIn("has not been executed", a["text"])
        self.assertEqual(self.cited(a, "sap_doc"), set())

    def test_audit_trail_for_an_item(self):
        a = self.ask("show the audit trail for BRG-6205")
        self.assertEqual(a["intent"], "trace_execution")
        self.assertIn("Luis Ortega", str(a["blocks"]))
        self.assertCitationsAreReal(a)


if __name__ == "__main__":
    unittest.main()
