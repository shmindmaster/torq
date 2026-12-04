"""Audit log (JSONL), idempotency ledger (JSONL) and proposal store (JSON). All thread-safe."""
import datetime as dt
import getpass
import hashlib
import json
import os
import threading
import uuid

from . import clock

_lock = threading.RLock()


def idem_key(*parts):
    """12 upper-case hex chars, stable for the same inputs (include the date so a new day is a new request)."""
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12].upper()


class Audit:
    def __init__(self, path, run=None):
        self.path, self.run = path, run or uuid.uuid4().hex[:10]
        self.actor = getpass.getuser()

    def log(self, event, actor=None, **data):
        rec = {"ts": clock.iso(ms=True), "run": self.run,
               "actor": actor or self.actor, "event": event, **data}
        with _lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec

    def read(self, limit=500, proposal=None, event=None):
        if not os.path.exists(self.path):
            return []
        with _lock, open(self.path, encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()]
        if proposal:
            rows = [r for r in rows if r.get("proposal") == proposal]
        if event:
            rows = [r for r in rows if r.get("event") == event]
        return rows[-limit:]


class Ledger:
    """One line per state change of a request key: started, done, compensated, failed."""

    def __init__(self, path):
        self.path = path

    def _rows(self, key):
        if not os.path.exists(self.path):
            return []
        with _lock, open(self.path, encoding="utf-8") as f:
            return [r for r in (json.loads(l) for l in f if l.strip()) if r["key"] == key]

    def status(self, key):
        rows = self._rows(key)
        return rows[-1]["status"] if rows else None

    def attempts(self, key):
        return sum(1 for r in self._rows(key) if r["status"] == "started")

    def add(self, key, status, **data):
        with _lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"key": key, "status": status, "ts": dt.datetime.now(dt.timezone.utc).isoformat(), **data}, default=str) + "\n")


class ProposalStore:
    def __init__(self, path):
        self.path = path

    def load(self):
        if not os.path.exists(self.path):
            return {}
        with _lock, open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def save(self, d):
        with _lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=1, default=str)
            os.replace(tmp, self.path)
