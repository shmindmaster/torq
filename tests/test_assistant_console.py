"""Operator assistant: the JSON API under /api/assistant, the /assistant page and the launcher, over HTTP against a real console on an ephemeral port.

Run:  python -I -m pytest tests/test_assistant_console.py -q
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assistant_lab import AssistantCase  # noqa: E402


class ApiCase(AssistantCase):
    console = True

    def get(self, path):
        return self.lab.http.get(self.lab.base + path, timeout=60)

    def post(self, path, body=None, raw=None):
        if raw is not None:
            return self.lab.http.post(self.lab.base + path, data=raw, headers={"Content-Type": "application/json"}, timeout=60)
        return self.lab.http.post(self.lab.base + path, json=body if body is not None else {}, timeout=60)


class TestAskApi(ApiCase):
    def test_ask_returns_structured_json(self):
        r = self.post("/api/assistant/ask", {"question": "why is SEAL-3300 waiting on Marcus?"})
        self.assertEqual(r.status_code, 200)
        a = r.json()
        self.assertEqual(set(a), {"question", "intent", "mode", "plan", "tools", "title", "text", "blocks", "citations", "drafts", "suggestions", "context", "error"})
        self.assertEqual((a["intent"], a["mode"], a["error"]), ("explain_proposal", "rules", None))
        self.assertEqual(a["tools"][0]["name"], "explain_proposal")
        self.assertTrue(a["tools"][0]["ok"])
        self.assertEqual(set(a["citations"][0]), {"kind", "id", "label", "href", "system"})
        self.assertEqual(a["blocks"][0]["type"], "card")
        self.assertIn("Marcus Bell", a["text"])

    def test_ask_carries_the_proposal_on_screen_as_context(self):
        pid = self.lab.sto["id"]
        a = self.post("/api/assistant/ask", {"question": "what did we post for it?", "context": {"proposal": pid}}).json()
        self.assertEqual(a["intent"], "trace_execution")
        self.assertEqual(a["context"]["proposal"], pid)
        self.assertTrue([c for c in a["citations"] if c["kind"] == "sap_doc"])

    def test_empty_oversized_and_malformed_requests_are_400(self):
        self.assertEqual(self.post("/api/assistant/ask", {"question": ""}).status_code, 400)
        self.assertEqual(self.post("/api/assistant/ask", {"question": "x" * 5000}).status_code, 400)
        self.assertEqual(self.post("/api/assistant/ask", raw="{not json").status_code, 400)
        self.assertEqual(self.post("/api/assistant/ask", {"question": 42}).status_code, 400)

    def test_a_missing_record_is_200_with_an_error_code_the_client_can_branch_on(self):
        r = self.post("/api/assistant/ask", {"question": "explain P-DEADBEEF"})
        self.assertEqual((r.status_code, r.json()["error"]), (200, "not_found"))


class TestMetaApi(ApiCase):
    def test_status_says_the_mode_and_never_leaks_a_key(self):
        s = self.get("/api/assistant/status").json()
        self.assertEqual(s["mode"], "rules")
        self.assertFalse(s["llm_requested"])
        self.assertNotIn("key", " ".join(s).lower().replace("llm_configured", ""))

    def test_suggestions_are_context_aware(self):
        plain = self.get("/api/assistant/suggestions").json()["suggestions"]
        with_pid = self.get(f"/api/assistant/suggestions?proposal={self.lab.sto['id']}").json()["suggestions"]
        self.assertGreaterEqual(len(plain), 6)
        self.assertEqual(with_pid[0], "Why is this waiting?")

    def test_tools_lists_the_nine_tools_with_json_schemas(self):
        t = self.get("/api/assistant/tools").json()["tools"]
        self.assertEqual({x["name"] for x in t}, {"find_proposals", "explain_proposal", "lookup_material", "trace_execution", "value_record", "connection_health",
                                                  "draft_approve", "draft_reject", "draft_scan"})
        self.assertTrue(all(x["read_only"] == (not x["name"].startswith("draft_")) for x in t))
        self.assertEqual(next(x for x in t if x["name"] == "draft_reject")["parameters"]["required"], ["reason"])


class TestDraftApi(ApiCase):
    def draft_for(self, item, **kw):
        p = self.lab.pick(item)
        r = self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": p["id"], **kw})
        self.assertEqual(r.status_code, 200, r.text)
        return p, r.json()

    def test_draft_submit_audit_round_trip_through_the_existing_console_api(self):
        p, d = self.draft_for("BLT-SYNC-8M", comment="ok for Thursday")
        self.assertEqual((d["status"], d["kind"], d["comment"]), ("draft", "approve", "ok for Thursday"))
        self.assertEqual(self.get(f"/api/proposals/{p['id']}").json()["status"], "proposed")
        self.assertEqual(self.get(f"/api/assistant/drafts/{d['id']}").json()["id"], d["id"])
        self.assertIn(d["id"], [x["id"] for x in self.get("/api/assistant/drafts?status=draft").json()["drafts"]])
        r = self.post(f"/api/assistant/drafts/{d['id']}/submit", {"approver": "Luis Ortega"})
        self.assertEqual(r.status_code, 200, r.text)
        done = r.json()
        self.assertEqual((done["status"], done["submitted_by"], done["result"]["status"]), ("submitted", "Luis Ortega", "approved"))
        prop = self.get(f"/api/proposals/{p['id']}").json()
        self.assertEqual((prop["status"], prop["decisions"][-1]["who"]), ("approved", "Luis Ortega"))
        events = self.get(f"/api/audit?proposal={p['id']}").json()["events"]
        sub = next(e for e in events if e["event"] == "assistant_draft_submitted")
        self.assertEqual(sub["message"], "Drafted by assistant, submitted by Luis Ortega")

    def test_the_chat_draft_card_can_be_submitted_by_id(self):
        p = self.lab.pick("COUP-GRID-1060")
        a = self.post("/api/assistant/ask", {"question": f"reject {p['id']} because the coupling was repaired"}).json()
        d = a["drafts"][0]
        r = self.post(f"/api/assistant/drafts/{d['id']}/submit", {"approver": "Marcus Bell"})
        self.assertEqual(r.json()["result"]["status"], "rejected")

    def test_submit_needs_a_person_and_works_once(self):
        p, d = self.draft_for("SNS-PROX-M18")
        for body in ({}, {"approver": ""}, {"approver": "assistant"}, {"approver": "policy:auto-approve"}):
            r = self.post(f"/api/assistant/drafts/{d['id']}/submit", body)
            self.assertEqual(r.status_code, 400, body)
            self.assertIn("error", r.json())
        self.assertEqual(self.post(f"/api/assistant/drafts/{d['id']}/submit", {"approver": "Luis Ortega"}).status_code, 200)
        again = self.post(f"/api/assistant/drafts/{d['id']}/submit", {"approver": "Luis Ortega"})
        self.assertEqual(again.status_code, 400)
        self.assertIn("already submitted", again.json()["error"])

    def test_discard_and_unknown_ids(self):
        p, d = self.draft_for("VLV-SOL-24")
        self.assertEqual(self.post(f"/api/assistant/drafts/{d['id']}/discard", {"approver": "Luis Ortega"}).json()["status"], "discarded")
        self.assertEqual(self.get("/api/assistant/drafts/D-NOPE0000").status_code, 404)
        self.assertEqual(self.post("/api/assistant/drafts/D-NOPE0000/submit", {"approver": "Luis Ortega"}).status_code, 404)

    def test_creating_a_draft_validates_its_input(self):
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "reject", "proposal_id": self.lab.pick("BRG-22210")["id"]}).status_code, 400)  # no reason
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": "P-DEADBEEF"}).status_code, 400)
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "launch-missiles"}).status_code, 400)
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "scan"}).json()["kind"], "scan")


class TestReviewFixesApi(ApiCase):
    def test_wrong_typed_fields_are_400_never_500(self):
        pid = self.lab.pick("GSK-SPW-150")["id"]
        for body in ({"kind": "approve", "proposal_id": 123}, {"kind": "approve", "proposal_id": {"id": pid}}, {"kind": "approve", "proposal_id": [pid]},
                     {"kind": "approve", "proposal_id": pid, "comment": 5}, {"kind": "approve", "proposal_id": pid, "comment": {"a": 1}},
                     {"kind": "reject", "proposal_id": pid, "reason": ["x"]}, {"kind": "reject", "proposal_id": pid, "reason": 42}, {"kind": ["scan"]}):
            r = self.post("/api/assistant/drafts", body)
            self.assertEqual(r.status_code, 400, f"{body} -> {r.status_code} {r.text}")
            self.assertIn("error", r.json())

    def test_submit_and_discard_need_a_text_name(self):
        pid = self.lab.pick("GSK-SPW-150")["id"]
        d = self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": pid}).json()
        for who in (123, {"name": "Luis Ortega"}, ["Luis Ortega"], True):
            for verb in ("submit", "discard"):
                r = self.post(f"/api/assistant/drafts/{d['id']}/{verb}", {"approver": who})
                self.assertEqual(r.status_code, 400, f"{verb} {who!r} -> {r.status_code} {r.text}")
        self.assertEqual(self.get(f"/api/assistant/drafts/{d['id']}").json()["status"], "draft")

    def test_comment_and_reason_over_2000_characters_are_400(self):
        pid = self.lab.pick("GSK-SPW-150")["id"]
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": pid, "comment": "c" * 2001}).status_code, 400)
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "reject", "proposal_id": pid, "reason": "r" * 2001}).status_code, 400)
        self.assertEqual(self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": pid, "comment": "c" * 2000}).status_code, 200)

    def test_submitting_a_stale_draft_is_409_and_changes_nothing(self):
        p = self.lab.pick("BRG-6206")
        a = self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": p["id"], "comment": "first"}).json()
        b = self.post("/api/assistant/drafts", {"kind": "reject", "proposal_id": p["id"], "reason": "hold"}).json()
        self.assertEqual(self.post(f"/api/assistant/drafts/{a['id']}/submit", {"approver": "Luis Ortega"}).status_code, 200)
        r = self.post(f"/api/assistant/drafts/{b['id']}/submit", {"approver": "Marcus Bell"})
        self.assertEqual((r.status_code, r.json()["code"]), (409, "stale_draft"), r.text)
        self.assertEqual(self.get(f"/api/proposals/{p['id']}").json()["status"], "approved")
        self.assertEqual(self.get(f"/api/assistant/drafts/{b['id']}").json()["status"], "draft")

    def test_submitting_a_draft_whose_proposal_a_rescan_dropped_is_409_stale_draft(self):
        pid = self.lab.pick("FLT-AIR-220")["id"]
        d = self.post("/api/assistant/drafts", {"kind": "approve", "proposal_id": pid, "comment": "go"}).json()
        rows = self.lab.o.store.load()
        del rows[pid]
        self.lab.o.store.save(rows)
        r = self.post(f"/api/assistant/drafts/{d['id']}/submit", {"approver": "Luis Ortega"})
        self.assertEqual((r.status_code, r.json()["code"]), (409, "stale_draft"), r.text)
        self.assertTrue(self.get(f"/api/assistant/drafts/{d['id']}").json()["last_error"])

    def test_the_read_tools_can_be_called_directly_and_a_list_valued_status_is_400(self):
        r = self.post("/api/assistant/tools/find_proposals", {"status": "waiting"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["result"]["rows"])
        self.assertEqual(set(r.json()), {"name", "args", "result", "error", "code"})
        for bad in (["waiting", "approved"], {"a": 1}):
            r = self.post("/api/assistant/tools/find_proposals", {"status": bad})
            self.assertEqual((r.status_code, r.json()["code"]), (400, "bad_args"), r.text)
        self.assertEqual(self.post("/api/assistant/tools/nope", {}).status_code, 404)
        self.assertEqual(self.post("/api/assistant/tools/draft_scan", {}).status_code, 404)   # drafts go through /drafts, never this route


class TestPagesAndLauncher(ApiCase):
    def test_the_assistant_page_and_its_assets_are_served(self):
        page = self.get("/assistant")
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["Content-Type"])
        self.assertIn('id="assistant-page"', page.text)
        js = self.get("/assistant/assistant.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("javascript", js.headers["Content-Type"])
        self.assertIn("text/css", self.get("/assistant/assistant.css").headers["Content-Type"])
        self.assertEqual(self.get("/assistant/../server.py").status_code, 404)

    def test_every_console_page_gets_the_launcher_and_one_nav_link(self):
        for path in ("/", "/interfaces", "/datamap"):
            html = self.get(path).text
            self.assertEqual(html.count("/assistant/assistant.js"), 1, path)
            self.assertEqual(html.count('href="/assistant"'), 1, path)

    def test_the_assistant_page_does_not_get_a_second_launcher_and_printables_get_none(self):
        self.assertEqual(self.get("/assistant").text.count("/assistant/assistant.js"), 1)
        doc = self.get(f"/api/docs/{self.lab.sto['id']}/delivery_note.html")
        if doc.status_code == 200:
            self.assertNotIn("assistant.js", doc.text)

    def test_existing_routes_still_work(self):
        self.assertEqual(self.get("/api/proposals").status_code, 200)
        self.assertEqual(self.get("/api/overview").status_code, 200)


class TestSeparateUiCanCallTheApi(ApiCase):
    def test_a_local_dev_origin_can_preflight_and_post_the_assistant_routes(self):
        origin = {"Origin": "http://localhost:3000"}
        pre = self.lab.http.options(self.lab.base + "/api/assistant/ask", headers={**origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}, timeout=30)
        self.assertEqual(pre.headers.get("Access-Control-Allow-Origin"), "http://localhost:3000")
        self.assertIn("POST", pre.headers.get("Access-Control-Allow-Methods", ""))
        r = self.lab.http.post(self.lab.base + "/api/assistant/ask", json={"question": "is SAP up?"}, headers=origin, timeout=60)
        self.assertEqual(r.headers.get("Access-Control-Allow-Origin"), "http://localhost:3000")
        self.assertEqual(r.json()["intent"], "connection_health")
        other = self.lab.http.post(self.lab.base + "/api/assistant/ask", json={"question": "is SAP up?"}, headers={"Origin": "https://evil.example"}, timeout=60)
        self.assertIsNone(other.headers.get("Access-Control-Allow-Origin"))


if __name__ == "__main__":
    unittest.main()
