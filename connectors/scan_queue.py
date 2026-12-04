"""Scan request queue (runtime/scan_queue.json). Triggers (the Maximo work-order webhook, the MCP request_scan tool, the console) only ever
append a request here; they never run a scan, approve or execute. A person or the console's "Run queued scans" button drains it.

The agent's scan covers the whole network, so a drain runs one scan for every queued request and reports, per request, the proposals
that concern the items it asked about.

  python -I -m connectors.scan_queue status | drain        (from the repository root)"""
import json
import os
import re
import sys
import threading
import uuid

from agent import clock

_lock = threading.RLock()
ITEM = re.compile(r"^[A-Z0-9][A-Z0-9._\- ]{0,39}$")
MAX_ITEMS = 50


def clean_items(items):
    out = []
    for raw in items or []:
        item = str(raw).strip().upper()
        if not ITEM.match(item):
            raise ValueError(f"Not a valid item number: {str(raw)[:40]!r}")
        if item not in out:
            out.append(item)
    if not out:
        raise ValueError("At least one item number is required")
    if len(out) > MAX_ITEMS:
        raise ValueError(f"At most {MAX_ITEMS} items per scan request")
    return out


class ScanQueue:
    def __init__(self, path, max_pending=50):
        self.path, self.max_pending = path, max_pending

    # ---- storage
    def all(self):
        with _lock:
            if not os.path.exists(self.path):
                return []
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)

    def _save(self, rows):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=1)
        os.replace(tmp, self.path)

    def pending(self):
        return [e for e in self.all() if e["status"] == "queued"]

    def summary(self):
        rows = self.all()
        return {s: sum(1 for e in rows if e["status"] == s) for s in ("queued", "done", "failed")}

    # ---- writes
    def enqueue(self, items, source, reason, requested_by, ref=None, dedupe_key=None, dedupe_pending_only=False):
        items = clean_items(items)
        reason = str(reason or "").strip()
        if not reason:
            raise ValueError("A reason is required")
        with _lock:
            rows = self.all()
            if dedupe_key:
                prev = next((e for e in rows if e.get("dedupe_key") == dedupe_key and (e["status"] == "queued" or not dedupe_pending_only)), None)
                if prev:
                    return {**prev, "deduplicated": True}
            if sum(1 for e in rows if e["status"] == "queued") >= self.max_pending:
                raise OverflowError(f"The scan queue already holds {self.max_pending} requests; run or clear it first")
            entry = {"id": "SQ-" + uuid.uuid4().hex[:8].upper(), "items": items, "source": source, "reason": reason[:200], "requested_by": requested_by, "ref": ref,
                     "dedupe_key": dedupe_key, "status": "queued", "created_at": clock.iso(), "done_at": None, "result": None}
            rows.append(entry)
            self._save(rows)
            return entry

    def drain(self, orch, actor="queue-worker"):
        """One scan for everything queued. If the scan raises, every request stays queued."""
        with _lock:
            queued = self.pending()
            if not queued:
                return {"drained": 0, "entries": []}
            res = orch.scan(actor)
            by_item = {}
            for p in res.get("proposals", []):
                by_item.setdefault(str(p.get("item", "")).upper(), []).append(p["id"])
            rows, ids = self.all(), {e["id"] for e in queued}
            for e in rows:
                if e["id"] in ids:
                    found = [pid for it in e["items"] for pid in by_item.get(it, [])]
                    e.update(status="done", done_at=clock.iso(), result={"proposals": found, "scanned_items": e["items"]})
            self._save(rows)
            return {"drained": len(ids), "entries": [e for e in rows if e["id"] in ids]}


def default_path(runtime_dir):
    return os.path.join(runtime_dir, "scan_queue.json")


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from agent.orchestrator import Orchestrator
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    o = Orchestrator(allow_real_execute=False)
    q = ScanQueue(default_path(o.cfg.runtime_dir))
    print(json.dumps(q.drain(o) if cmd == "drain" else {"summary": q.summary(), "pending": q.pending()}, indent=1))
