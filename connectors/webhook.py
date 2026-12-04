"""Maximo work-order webhook trigger. Receives a signed "work order approved" event and queues a targeted scan for the work order's
reserved items (connectors/scan_queue.py). It never scans, approves or executes by itself.

Contract with the sender: POST JSON {event: "workorder.approved", eventid, wonum, siteid, status[, materials: [{itemnum}]]} with header
X-Maximo-Signature: sha256=<HMAC-SHA256 of the raw body with MAXIMO_WEBHOOK_SECRET>. Replies: 202 queued, 200 replay of a known eventid,
400 malformed, 401 bad signature, 404 unknown work order, 422 other event type, 503 Maximo unreachable (the sender should retry)."""
import hashlib
import hmac
import json
import os
import sys
import threading

from agent import clock

from .base import Connector, ConnectorError, Operation
from .scan_queue import ScanQueue

SIGNATURE_HEADER = "X-Maximo-Signature"
_lock = threading.Lock()


class WorkOrderWebhook(Connector):
    name = "maximo_webhook"
    system = "MAXIMO"
    auth_mode = "hmac-sha256"
    description = "Inbound trigger: Maximo posts 'work order approved'; the agent queues a targeted scan for the reserved items"

    def __init__(self, queue: ScanQueue, secret, maximo=None, events_path=None):
        self.queue, self.secret, self.maximo = queue, secret, maximo
        self.events_path = events_path or os.path.join(os.path.dirname(queue.path), "webhook_events.jsonl")
        super().__init__()

    def operations(self):
        event = {"event": "workorder.approved", "eventid": "EVT-WO-10231-20261202", "wonum": "WO-10231", "siteid": "BEDFORD", "status": "APPR"}
        return [
            Operation("workorder_approved", "triggers", "Receive a work-order-approved event and queue a targeted scan for its reserved items", self._trigger_operation,
                      params={"event": "the event body"}, required=("event",),
                      sample=lambda: {"request": {"method": "POST", "path": "/api/webhooks/maximo/workorder-approved", "headers": {SIGNATURE_HEADER: "sha256=" + (self._sign(json.dumps(event).encode()) if self.secret else "<hmac>"), "Content-Type": "application/json"}, "body": event},
                                      "response": {"status": 202, "body": {"queued": True, "scan": {"id": "SQ-1A2B3C4D", "items": ["BRG-6205"], "ref": "WO-10231", "status": "queued"}}}}),
            Operation("queue_status", "reads", "How many scan requests are queued, done or failed", self._queue_status, example={},
                      sample=lambda: {"request": {"method": "GET", "path": "/api/connectors/scan-queue"}, "response": {"status": 200, "body": {"summary": {"queued": 1, "done": 3, "failed": 0}}}}),
            Operation("recent_events", "reads", "The most recent webhook deliveries and what became of each", self._recent, params={"limit": "rows (default 20)"}, example={"limit": 10},
                      sample=lambda: {"request": {"method": "GET", "path": "/api/connectors/scan-queue"}, "response": {"status": 200, "body": {"events": [{"eventid": "EVT-WO-10231-20261202", "wonum": "WO-10231", "outcome": "queued"}]}}}),
        ]

    # ---- inbound
    def _sign(self, raw):
        return hmac.new(str(self.secret).encode(), raw, hashlib.sha256).hexdigest()

    def verify(self, headers, raw):
        """Constant-time comparison of bytes (compare_digest raises on non-ASCII text). No secret configured means nothing verifies."""
        if not self.secret:
            return False
        given = next((v for k, v in headers.items() if k.lower() == SIGNATURE_HEADER.lower()), "")
        return bool(given) and hmac.compare_digest(str(given).encode("utf-8", "replace"), ("sha256=" + self._sign(raw)).encode())

    def receive(self, headers, raw):
        """(http_status, json_body). The only entry point for the network."""
        if not self.secret:  # fail closed: without a secret nobody can be authenticated
            return 503, {"error": {"message": "MAXIMO_WEBHOOK_SECRET is not configured; the webhook refuses all events", "retryable": False}}
        if not self.verify(headers, raw):
            return 401, {"error": {"message": f"Missing or invalid {SIGNATURE_HEADER}"}}
        try:
            event = json.loads(raw)
            if not isinstance(event, dict):
                raise ValueError
        except ValueError:
            return 400, {"error": {"message": "Body is not a JSON object"}}
        try:
            status, body = self._process(event)
        except ConnectorError as e:
            status, body = (404 if e.status == 404 else 503 if e.retryable else 502), {"error": e.as_dict()}
        except Exception as e:  # noqa: BLE001  every path answers and leaves a log row, so the sender is never left guessing
            status, body = 500, {"error": {"message": "Internal error while handling the event", "retryable": True}}
            self._log(event, status, body)
            print(f"webhook internal error: {type(e).__name__}", file=sys.stderr)
            return status, body
        self._log(event, status, body)
        return status, body

    def _trigger_operation(self, event):
        status, body = self._process(event)
        if status >= 400:
            raise ConnectorError(self.system, "CONNECTOR", f"REJECTED_{status}", (body.get("error") or {}).get("message", "rejected"))
        return body

    def _process(self, event):
        """Returns (status, body); raises ConnectorError when Maximo cannot be asked."""
        wonum = str(event.get("wonum") or "").strip()
        if event.get("event") != "workorder.approved" or not wonum:
            return 422, {"error": {"message": "Only workorder.approved events with a wonum are handled"}}
        if not str(event.get("eventid") or "").strip():
            return 400, {"error": {"message": "eventid is required: it makes redelivery and replay idempotent"}}
        if "materials" in event:
            items = [m.get("itemnum") if isinstance(m, dict) else m for m in event["materials"] or []]
        elif self.maximo is None:
            return 422, {"error": {"message": "Event carries no materials and no Maximo connection is configured"}}
        else:
            wo = self.maximo.call("work_order_materials", {"wonum": wonum}).data
            if not wo["found"]:
                raise ConnectorError("MAXIMO", "BMXAA", "4195E", f"Work order {wonum} was not found", status=404)
            items = [m["itemnum"] for m in wo["materials"] if m.get("itemnum")]
        items = [i for i in items if i]
        if not items:
            return 202, {"queued": False, "reason": f"Work order {wonum} has no reserved items to scan"}
        try:
            entry = self.queue.enqueue(items, source="maximo_webhook", reason=f"Work order {wonum} approved", requested_by="maximo:webhook", ref=wonum,
                                       dedupe_key=str(event["eventid"]).strip())
        except ValueError as e:  # an item number that is not one: the event itself is bad, retrying will not help
            return 400, {"error": {"message": str(e), "retryable": False}}
        except OverflowError as e:  # the queue is full: tell the sender to back off and retry
            return 429, {"error": {"message": str(e), "retryable": True}}
        return (200 if entry.get("deduplicated") else 202), {"queued": not entry.get("deduplicated"), "scan": entry}

    def _log(self, event, status, body):
        outcome = "deduplicated" if status == 200 else "queued" if status == 202 and body.get("queued") else "no_items" if status == 202 else f"rejected_{status}"
        row = {"ts": clock.iso(), "eventid": event.get("eventid"), "wonum": event.get("wonum"), "status": status, "outcome": outcome, "scan": (body.get("scan") or {}).get("id")}
        with _lock, open(self.events_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    # ---- reads
    def _probe(self):
        if not self.secret:
            raise ConnectorError(self.system, "CONNECTOR", "NO_SECRET", "MAXIMO_WEBHOOK_SECRET is not configured: every event is refused")
        os.makedirs(os.path.dirname(self.queue.path) or ".", exist_ok=True)
        s = self.queue.summary()
        return f"{s['queued']} queued, {s['done']} done"

    def _queue_status(self):
        return {"summary": self.queue.summary(), "pending": self.queue.pending()}

    def _recent(self, limit=20):
        if not os.path.exists(self.events_path):
            return {"events": []}
        with _lock, open(self.events_path, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        return {"events": list(reversed(rows[-int(limit):]))}
