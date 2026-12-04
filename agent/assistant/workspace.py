"""Read-only access to the workspace for the assistant: stored proposals, the audit log, and a short-lived snapshot of both systems.

The snapshot is the same one the console and the scan use (agent.analysis.Snapshot); it is cached for a few seconds so one question that needs
stock, reservations and duplicates reads SAP and Maximo once. Nothing here writes."""
import datetime as dt
import hashlib
import re
import threading
import time

from agent.analysis import find_clusters

from . import entities
from .catalog import Catalog

SNAPSHOT_TTL = 10.0
CATALOG_TTL = 60.0
# category words people use for the item-number prefixes the legacy numbering scheme uses
CATEGORY_PREFIX = {"bearing": "BRG", "seal": "SEAL", "belt": "BLT", "filter": "FLT", "valve": "VLV", "motor": "MTR", "sensor": "SNS", "coupling": "COUP",
                   "gasket": "GSK", "drive": "VFD", "vfd": "VFD", "plc": "PLC", "impeller": "IMP", "fuse": "FUS", "contactor": "CON"}
WAITING = ("proposed", "auto_approvable")
APPROVED = ("approved", "dry_run_done")
OPEN = WAITING + APPROVED + ("blocked",)


def stem(word):
    w = word.lower()
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def query_tokens(text):
    return [stem(t) for t in re.findall(r"[A-Za-z0-9]+", str(text or "")) if len(t) > 1]


def text_matches(tokens, *fields):
    """Every token must be a word of the combined text. Digit tokens also match the start of a word (6205 finds 6205DDU), and a category word such as
    bearing matches the item-number prefix BRG. Whole words only: seal does not match SEALED."""
    words = set()
    for w in re.findall(r"[A-Z0-9]+", " ".join(str(f or "") for f in fields).upper()):
        words.add(w)
        words.add(stem(w).upper())
    for t in tokens:
        u = t.upper()
        if u in words:
            continue
        if any(c.isdigit() for c in t) and any(w.startswith(u) for w in words):
            continue
        if CATEGORY_PREFIX.get(t) in words:
            continue
        return False
    return bool(tokens)


def audit_ref(row):
    """A stable id for an audit line: the same line always gets the same id."""
    basis = "|".join(str(row.get(k)) for k in ("ts", "event", "proposal", "step", "actor", "decision"))
    return "AUD-" + hashlib.sha1(basis.encode()).hexdigest()[:8].upper()


def day_of(iso):
    """The local calendar date of an ISO timestamp (the agent stamps UTC; people ask about their own days)."""
    try:
        d = dt.datetime.fromisoformat(str(iso)) if len(str(iso)) > 10 else dt.datetime.combine(dt.date.fromisoformat(str(iso)[:10]), dt.time())
    except ValueError:
        return None
    return (d.astimezone() if d.tzinfo else d).date()


class Workspace:
    def __init__(self, orch):
        self.orch = orch
        self.cfg = orch.cfg
        self.profile = orch.cfg.profile
        self._lock = threading.RLock()
        self._snap = (0.0, None, None)       # (taken at, snapshot, clusters)
        self._catalog = (0.0, None)

    # ------------------------------------------------------------------ stored state (no system calls)
    @property
    def today(self):
        return self.cfg.today

    def proposals(self):
        return list(self.orch.store.load().values())

    def proposal(self, pid):
        return self.orch.store.load().get(pid)

    def audit_rows(self, proposal=None):
        return [r for r in self.orch.audit.read(10 ** 7, proposal) if r.get("event") != "http"]

    # ------------------------------------------------------------------ live state (one cached snapshot)
    def snapshot(self):
        with self._lock:
            taken, snap, clusters = self._snap
            if snap is None or time.monotonic() - taken > SNAPSHOT_TTL:
                snap = self.orch.snapshot()
                clusters = find_clusters(snap)
                self._snap = (time.monotonic(), snap, clusters)
            return snap

    def clusters(self):
        self.snapshot()
        return self._snap[2]

    def catalog(self):
        with self._lock:
            taken, cat = self._catalog
            if cat is None or time.monotonic() - taken > CATALOG_TTL:
                snap = self.snapshot()
                cat = Catalog.from_parts(snap.items.values(), self.profile, self.cfg.storerooms)
                self._catalog = (time.monotonic(), cat)
            return cat

    def invalidate(self):
        with self._lock:
            self._snap = (0.0, None, None)

    # ------------------------------------------------------------------ resolution
    def find_items(self, query):
        snap = self.snapshot()
        tokens = query_tokens(query)
        return [i for i in snap.items.values() if text_matches(tokens, i["itemnum"], i["description"], i["manufacturer"], i["mpn"])]

    def asset_items(self, tag, words=""):
        """Items used on an asset: spare parts on its work orders plus items whose description names the tag. `words` narrows by category or text."""
        snap = self.snapshot()
        key = entities.norm(tag)
        found = []
        for w in snap.workorders:
            if key in entities.norm(w.get("description")):
                found += [m["itemnum"] for m in w.get("wpmaterial", []) if not m.get("directreq")]
        found += [i["itemnum"] for i in snap.items.values() if key in entities.norm(i["description"])]
        found = list(dict.fromkeys(found))
        tokens = query_tokens(words)
        narrowed = [i for i in found if text_matches(tokens, i, snap.items.get(i, {}).get("description"), snap.items.get(i, {}).get("manufacturer"))] if tokens else found
        return narrowed or found

    def proposals_for_items(self, items):
        """Stored proposals that involve any of the items: as the item moved or bought, or as survivor or retired number of a merge."""
        wanted = set(items)
        out = []
        for p in self.proposals():
            m = p.get("merge") or {}
            if p.get("item") in wanted or wanted & ({m.get("survivor")} | set(m.get("retire") or [])):
                out.append(p)
        return out

    def asset_tags_in(self, text):
        return [t for t in self.profile.assets if re.search(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])", str(text or ""))]
