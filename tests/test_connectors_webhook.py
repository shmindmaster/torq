"""Maximo work-order webhook trigger and the scan queue it feeds, with the mock Maximo event sender.

Run:  python -I -m pytest tests/test_connectors_webhook.py -q
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from connectors_env import Lab  # noqa: E402

from connectors.base import ConnectorError  # noqa: E402
from connectors.maximo import MaximoRestConnector  # noqa: E402
from connectors.mocks import maximo_events  # noqa: E402
from connectors.scan_queue import ScanQueue  # noqa: E402
from connectors.webhook import WorkOrderWebhook  # noqa: E402

SECRET = "webhook-test-secret-2M6X"


class StubOrch:
    """Stands in for the Orchestrator: scan() is global, so drain must narrow the result to the requested items."""

    def __init__(self):
        self.scans = []

    def scan(self, actor=None):
        self.scans.append(actor)
        return {"proposals": [{"id": "P-AAAA1111", "item": "BRG-6205", "status": "proposed"}, {"id": "P-BBBB2222", "item": "BLT-B68", "status": "proposed"}]}


class ScanQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="scanq_")
        self.q = ScanQueue(os.path.join(self.tmp, "scan_queue.json"))

    def test_enqueue_and_persist_across_instances(self):
        e = self.q.enqueue(["BRG-6205", "brg-6205 ", "BLT-B68"], source="mcp", reason="check before shutdown", requested_by="mcp:test")
        self.assertRegex(e["id"], r"^SQ-[0-9A-F]{8}$")
        self.assertEqual(e["items"], ["BRG-6205", "BLT-B68"], "trimmed, upper-cased, de-duplicated")
        self.assertEqual(e["status"], "queued")
        again = ScanQueue(self.q.path).pending()
        self.assertEqual([x["id"] for x in again], [e["id"]])

    def test_dedupe_key_returns_the_existing_entry(self):
        a = self.q.enqueue(["BRG-6205"], source="maximo_webhook", reason="wo", requested_by="x", dedupe_key="EVT-1")
        b = self.q.enqueue(["BRG-6205"], source="maximo_webhook", reason="wo", requested_by="x", dedupe_key="EVT-1")
        self.assertEqual(a["id"], b["id"])
        self.assertTrue(b["deduplicated"])
        self.assertEqual(len(self.q.all()), 1)

    def test_validation(self):
        for bad in ([], [""], ["x" * 41], ["OK"] * 0):
            with self.assertRaises(ValueError):
                self.q.enqueue(bad, source="mcp", reason="r", requested_by="x")
        with self.assertRaises(ValueError):
            self.q.enqueue([f"I{n}" for n in range(51)], source="mcp", reason="r", requested_by="x")
        with self.assertRaises(ValueError):
            self.q.enqueue(["A"], source="mcp", reason="", requested_by="x")

    def test_pending_cap(self):
        q = ScanQueue(os.path.join(self.tmp, "cap.json"), max_pending=2)
        q.enqueue(["A"], source="mcp", reason="r", requested_by="x")
        q.enqueue(["B"], source="mcp", reason="r", requested_by="x")
        with self.assertRaises(OverflowError):
            q.enqueue(["C"], source="mcp", reason="r", requested_by="x")

    def test_drain_runs_one_scan_and_reports_proposals_for_each_entrys_items(self):
        a = self.q.enqueue(["BRG-6205"], source="mcp", reason="r", requested_by="x")
        b = self.q.enqueue(["BLT-B68", "NOPE"], source="maximo_webhook", reason="r", requested_by="y")
        orch = StubOrch()
        out = self.q.drain(orch, actor="queue-worker")
        self.assertEqual(orch.scans, ["queue-worker"], "one scan serves every queued request")
        self.assertEqual(out["drained"], 2)
        done = {e["id"]: e for e in self.q.all()}
        self.assertEqual(done[a["id"]]["status"], "done")
        self.assertEqual(done[a["id"]]["result"]["proposals"], ["P-AAAA1111"])
        self.assertEqual(done[b["id"]]["result"]["proposals"], ["P-BBBB2222"])
        self.assertEqual(self.q.pending(), [])
        self.assertEqual(self.q.drain(orch, actor="queue-worker")["drained"], 0)
        self.assertEqual(len(orch.scans), 1, "an empty queue does not scan")

    def test_dedupe_can_be_limited_to_pending_entries(self):
        a = self.q.enqueue(["A"], source="mcp", reason="r", requested_by="x", dedupe_key="K", dedupe_pending_only=True)
        self.assertTrue(self.q.enqueue(["A"], source="mcp", reason="r", requested_by="x", dedupe_key="K", dedupe_pending_only=True)["deduplicated"])
        self.q.drain(StubOrch(), actor="w")
        c = self.q.enqueue(["A"], source="mcp", reason="r", requested_by="x", dedupe_key="K", dedupe_pending_only=True)
        self.assertNotEqual(c["id"], a["id"])
        self.assertNotIn("deduplicated", c)

    def test_failed_scan_leaves_entries_queued(self):
        class Boom(StubOrch):
            def scan(self, actor=None):
                raise RuntimeError("SAP down")
        self.q.enqueue(["A"], source="mcp", reason="r", requested_by="x")
        with self.assertRaises(RuntimeError):
            self.q.drain(Boom(), actor="w")
        self.assertEqual(len(self.q.pending()), 1)


class WebhookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = Lab().start()
        cls.maximo = MaximoRestConnector(cls.lab.orch.maximo)

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def setUp(self):
        self.q = ScanQueue(os.path.join(self.lab.tmp, f"q_{self.id().split('.')[-1]}.json"))
        self.hook = WorkOrderWebhook(self.q, SECRET, maximo=self.maximo)

    def post(self, event, secret=SECRET, raw=None):
        body = raw if raw is not None else json.dumps(event).encode()
        return self.hook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(secret, body)}, body)

    def test_contract(self):
        self.assertEqual(self.hook.validate(), [])
        caps = self.hook.capabilities()
        self.assertEqual([o["name"] for o in caps["triggers"]], ["workorder_approved"])
        self.assertEqual([o["name"] for o in caps["reads"]], ["queue_status", "recent_events"])
        self.assertEqual((self.hook.system, self.hook.auth_mode), ("MAXIMO", "hmac-sha256"))
        self.assertTrue(self.hook.health().healthy)

    def test_signed_event_resolves_reserved_items_from_maximo_and_queues_a_scan(self):
        status, body = self.post(maximo_events.build_event("WO-10231", site="BEDFORD"))
        self.assertEqual(status, 202)
        self.assertTrue(body["queued"])
        self.assertEqual(body["scan"]["items"], ["BRG-6205"])
        self.assertEqual(body["scan"]["ref"], "WO-10231")
        self.assertEqual(self.q.pending()[0]["source"], "maximo_webhook")

    def test_event_carrying_its_materials_needs_no_maximo_lookup(self):
        ev = maximo_events.build_event("WO-X", materials=["VFD-ACS580-15", "FLT-HYD-10M"])
        hook = WorkOrderWebhook(self.q, SECRET, maximo=None)
        body = json.dumps(ev).encode()
        status, out = hook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(SECRET, body)}, body)
        self.assertEqual((status, out["scan"]["items"]), (202, ["VFD-ACS580-15", "FLT-HYD-10M"]))

    def test_bad_signature_is_401_and_queues_nothing(self):
        status, body = self.post(maximo_events.build_event("WO-10231"), secret="not-the-secret")
        self.assertEqual(status, 401)
        self.assertEqual(self.q.all(), [])
        self.assertNotIn(SECRET, json.dumps(body))

    def test_missing_signature_is_401(self):
        self.assertEqual(self.hook.receive({}, b"{}")[0], 401)

    def test_replayed_event_is_deduplicated(self):
        ev = maximo_events.build_event("WO-10231", event_id="EVT-REPLAY")
        self.assertEqual(self.post(ev)[0], 202)
        status, body = self.post(ev)
        self.assertEqual(status, 200)
        self.assertTrue(body["scan"]["deduplicated"])
        self.assertEqual(len(self.q.all()), 1)

    def test_other_event_types_are_ignored_with_422(self):
        ev = maximo_events.build_event("WO-10231")
        ev["event"] = "workorder.closed"
        self.assertEqual(self.post(ev)[0], 422)

    def test_malformed_body_is_400(self):
        self.assertEqual(self.post(None, raw=b"{not json")[0], 400)

    def test_unknown_work_order_is_404(self):
        status, body = self.post(maximo_events.build_event("WO-NOPE"))
        self.assertEqual(status, 404)
        self.assertEqual(self.q.all(), [])

    def test_work_order_without_reserved_items_queues_nothing(self):
        ev = maximo_events.build_event("WO-X", materials=[])
        status, body = self.post(ev)
        self.assertEqual((status, body["queued"]), (202, False))

    def test_maximo_failure_is_503_so_the_sender_retries(self):
        class Down:
            def call(self, *a, **k):
                raise ConnectorError("MAXIMO", "NETWORK", "UNREACHABLE", "down", retryable=True)
        hook = WorkOrderWebhook(self.q, SECRET, maximo=Down())
        body = json.dumps(maximo_events.build_event("WO-10231")).encode()
        status, out = hook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(SECRET, body)}, body)
        self.assertEqual(status, 503)
        self.assertTrue(out["error"]["retryable"])

    def test_reads_report_queue_and_recent_events(self):
        self.post(maximo_events.build_event("WO-10231"))
        qs = self.hook.call("queue_status").data["summary"]
        self.assertEqual((qs["queued"], qs["done"]), (1, 0))
        via_op = self.hook.call("workorder_approved", {"event": maximo_events.build_event("WO-10198")}).data
        self.assertTrue(via_op["queued"])
        ev = self.hook.call("recent_events").data["events"]
        self.assertEqual(ev[0]["wonum"], "WO-10231")
        self.assertEqual(ev[0]["outcome"], "queued")

    # ---- review fixes: every failure path answers with a status and leaves a log row
    def outcomes(self):
        return [e["outcome"] for e in self.hook._recent(50)["events"]]

    def test_item_that_fails_validation_is_400_with_a_log_row(self):
        status, body = self.post(maximo_events.build_event("WO-X", materials=["bad item!!"], event_id="EVT-BADITEM"))
        self.assertEqual(status, 400)
        self.assertIn("item", body["error"]["message"].lower())
        self.assertEqual(self.q.all(), [])
        self.assertEqual(self.hook._recent(1)["events"][0]["outcome"], "rejected_400")

    def test_full_queue_is_429_with_a_log_row(self):
        hook = WorkOrderWebhook(ScanQueue(os.path.join(self.lab.tmp, "full.json"), max_pending=1), SECRET, maximo=None, events_path=os.path.join(self.lab.tmp, "full_events.jsonl"))

        def send(ev):
            body = json.dumps(ev).encode()
            return hook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(SECRET, body)}, body)
        self.assertEqual(send(maximo_events.build_event("WO-1", materials=["A"], event_id="E1"))[0], 202)
        status, body = send(maximo_events.build_event("WO-2", materials=["B"], event_id="E2"))
        self.assertEqual(status, 429)
        self.assertTrue(body["error"]["retryable"])
        self.assertEqual(hook._recent(1)["events"][0]["outcome"], "rejected_429")

    def test_unexpected_failure_is_500_with_a_log_row_not_an_exception(self):
        class Broken:
            def call(self, *a, **k):
                raise RuntimeError("boom")
        hook = WorkOrderWebhook(self.q, SECRET, maximo=Broken(), events_path=os.path.join(self.lab.tmp, "broken_events.jsonl"))
        body = json.dumps(maximo_events.build_event("WO-10231")).encode()
        status, out = hook.receive({maximo_events.SIGNATURE_HEADER: maximo_events.sign(SECRET, body)}, body)
        self.assertEqual(status, 500)
        self.assertNotIn("boom", json.dumps(out))
        self.assertEqual(hook._recent(1)["events"][0]["outcome"], "rejected_500")

    def test_non_ascii_signature_is_401_not_a_crash(self):
        body = json.dumps(maximo_events.build_event("WO-10231")).encode()
        self.assertEqual(self.hook.receive({maximo_events.SIGNATURE_HEADER: "sha256=éè"}, body)[0], 401)

    def test_event_without_an_eventid_is_400(self):
        ev = maximo_events.build_event("WO-10231")
        del ev["eventid"]
        status, body = self.post(ev)
        self.assertEqual(status, 400)
        self.assertIn("eventid", body["error"]["message"])
        self.assertEqual(self.q.all(), [])

    def test_replay_of_a_seen_event_never_queues_a_second_scan_even_after_the_first_ran(self):
        ev = maximo_events.build_event("WO-10231", event_id="EVT-REPLAY-2")
        self.assertEqual(self.post(ev)[0], 202)
        self.q.drain(StubOrch(), actor="w")
        status, body = self.post(ev)
        self.assertEqual((status, body["queued"]), (200, False))
        self.assertEqual(len(self.q.all()), 1)

    def test_without_a_configured_secret_every_event_is_refused_503(self):
        hook = WorkOrderWebhook(self.q, None, maximo=None)
        body = json.dumps(maximo_events.build_event("WO-X", materials=["A"])).encode()
        for headers in ({}, {maximo_events.SIGNATURE_HEADER: maximo_events.sign("None", body)}, {maximo_events.SIGNATURE_HEADER: maximo_events.sign("", body)}):
            self.assertEqual(hook.receive(headers, body)[0], 503)
        self.assertEqual(self.q.all(), [])
        self.assertFalse(hook.health().healthy)


if __name__ == "__main__":
    unittest.main()
