"""Audit log (JSONL), idempotency ledger (JSONL) and proposal store (JSON). All thread-safe."""
import datetime as dt
import getpass
import hashlib
import json
import os
import re
import threading
import uuid

from . import clock

_lock = threading.RLock()


def idem_key(*parts):
    """12 upper-case hex chars, stable for the same inputs (include the date so a new day is a new request)."""
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12].upper()


_ANCHOR_BYTES = 128
_HTTP_EVENT_RE = re.compile(rb'^\s*\{"ts":\s*"[^"]*",\s*"run":\s*"[^"]*",\s*"actor":\s*"[^"]*",\s*"event":\s*"http"\s*[,}]')


def _parse_row(line):
    if not line.strip() or _HTTP_EVENT_RE.match(line):
        return None
    try:
        row = json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None
    return row if isinstance(row, dict) and row.get("event") != "http" else None


class Audit:
    def __init__(self, path, run=None):
        self.path, self.run = path, run or uuid.uuid4().hex[:10]
        self.actor = getpass.getuser()
        self._tail = None

    def log(self, event, actor=None, **data):
        rec = {"ts": clock.iso(ms=True), "run": self.run,
               "actor": actor or self.actor, "event": event, **data}
        with _lock, open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec

    def rows_since_start(self):
        """Every non-HTTP row of the log, for the job view. Reads only bytes appended since the last call, using an open
        file descriptor and head/tail anchor bytes so replacements, truncations, in-place rewrites, half-written lines,
        corrupt bytes, and external-process appends are all handled safely."""
        with _lock:
            try:
                f = open(self.path, "rb")
            except FileNotFoundError:
                self._tail = None
                return []
            with f:
                st = os.fstat(f.fileno())
                dev_ino = (st.st_dev, st.st_ino)
                if self._tail is not None:
                    c_dev_ino, off, rows, head, tail, mtime_ns = self._tail
                else:
                    c_dev_ino, off, rows, head, tail, mtime_ns = dev_ino, 0, [], b"", b"", None
                reset = False
                if off > 0:
                    if c_dev_ino != dev_ino or st.st_size < off:
                        reset = True
                    elif st.st_size == off and st.st_mtime_ns != mtime_ns:
                        reset = True
                    else:
                        f.seek(0)
                        if f.read(len(head)) != head:
                            reset = True
                        else:
                            f.seek(off - len(tail))
                            if f.read(len(tail)) != tail:
                                reset = True
                if reset:
                    off, rows, head, tail = 0, [], b"", b""
                if st.st_size > off:
                    f.seek(off)
                    chunk = f.read()
                    end = chunk.rfind(b"\n") + 1  # a line still being written is left for the next call
                    if end > 0:
                        new_rows = [r for r in (_parse_row(ln) for ln in chunk[:end].split(b"\n")[:-1]) if r is not None]
                        rows = rows + new_rows
                        off += end
                        head_len = min(off, _ANCHOR_BYTES)
                        f.seek(0)
                        head = f.read(head_len)
                        tail_len = min(off, _ANCHOR_BYTES)
                        f.seek(off - tail_len)
                        tail = f.read(tail_len)
                mtime_ns = os.fstat(f.fileno()).st_mtime_ns
                self._tail = (dev_ino, off, rows, head, tail, mtime_ns)
                return list(rows)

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
