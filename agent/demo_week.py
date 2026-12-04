"""Demo week: seeds the mock systems and the proposal store with a believable working week.

A nightly scan four days ago creates the proposals; named approvers from data/customer_profile.json then approve, execute and reject a dozen of them on
different days with comments, using the same orchestrator paths as the console (approval gate, SAP + Maximo postings, reconcile, audit). The clock is frozen
per action so decisions, execution steps and audit events carry the right day and time. The hero proposals the live episodes need stay open.
Mock systems only: it refuses to run against a real SAP or Maximo."""
import datetime as dt
import json

from . import clock
from .orchestrator import AgentError

# (days ago, hh, mm, actor, item, type, decision, comment, execute)
PLAN = [
    (4, 5, 35, "policy:auto-approve", "FLT-AIR-220", "transfer", "approve", "auto-approved by policy", True),
    (4, 8, 50, "Luis Ortega", "BRG-6204", "transfer", "approve", "Approved, Unit 2 crib is below minimum", True),
    (3, 8, 15, "Tom Brennan", "BRG-6310-SKF", "duplicate_item", "approve", "Same SKF 6310-2RS1 under two numbers, merge into BRG-6310-SKF", True),
    (3, 10, 40, "Luis Ortega", "COUP-GRID-1060", "transfer", "approve", "Approved, Geismar crew on shift tomorrow", True),
    (3, 15, 5, "Kevin Doyle", "MTR-10HP-1800", "requisition", "approve", "PR released to Motion Industries, standard 21-day lead", True),
    (2, 9, 30, "Luis Ortega", "BLT-SYNC-8M", "transfer", "reject", "Rejected: hold for MOC-4471 review", False),
    (2, 13, 10, "Luis Ortega", "BRG-6206", "transfer", "approve", "Approved, P-310 bearing job starts Wednesday", True),
    (1, 8, 20, "Luis Ortega", "VLV-SOL-24", "transfer", "approve", "Approved, CV-14 proximity job is on tomorrow's schedule", True),
    (1, 11, 45, "Luis Ortega", "SNS-PROX-M18", "transfer", "reject", "Rejected: recount the Main Stores bin first, SAP shows 12", False),
    (1, 14, 10, "Luis Ortega", "MTR-5HP-1800", "transfer", "approve", "Approved, execute after Thursday 06:00 outage window", False),
]


def guard(cfg):
    if "real" in (cfg.mode("sap"), cfg.mode("maximo")):
        raise AgentError("The demo week seeds history with real postings: it only runs against the mock SAP and mock Maximo")


def _at(base, days_ago, hh, mm):
    return (base - dt.timedelta(days=days_ago)).replace(hour=hh, minute=mm, second=0, microsecond=0)


def _proposals(o, item, typ):
    return [p for p in o.proposals()["proposals"] if p["item"] == item and p["type"] == typ and p["status"] in ("proposed", "auto_approvable")]


def seed(o):
    guard(o.cfg)
    base = dt.datetime.now(dt.timezone.utc)
    done = []
    try:
        clock.freeze(_at(base, 4, 5, 30))
        o.scan("agent-nightly")
        for days, hh, mm, who, item, typ, decision, comment, run in PLAN:
            clock.freeze(_at(base, days, hh, mm))
            for p in _proposals(o, item, typ):
                if decision == "reject":
                    o.reject(p["id"], who, comment)
                else:
                    o.approve(p["id"], who, comment, execute=run, dry_run=False)
                done.append((p["id"], who, decision))
    finally:
        clock.thaw()
    o.scan("agent-nightly")  # open proposals are re-derived; history is kept
    _spread_created(o, base)
    return {"decisions": len(done), "proposals": len(o.proposals()["proposals"])}


def _spread_created(o, base):
    """Proposals are created when the nightly scans find them; spread them over the week (created before the first decision), and retime the audit to match."""
    store = o.store.load()
    now = base.replace(microsecond=0)
    start = _at(base, 4, 5, 30)
    for n, pid in enumerate(sorted(store, key=lambda i: (store[i]["type"], store[i]["item"], i))):
        p = store[pid]
        if p["decisions"]:
            first = dt.datetime.fromisoformat(p["decisions"][0]["ts"])
            t = first - dt.timedelta(minutes=45 + (n * 7) % 90)
            t = max(t, start - dt.timedelta(minutes=1)) if p["decisions"][0]["who"].startswith("policy:") is False else t
        else:
            t = start + dt.timedelta(days=(n * 3) % 5, minutes=(n * 11) % 95)
        p["created_at"] = min(t, now - dt.timedelta(minutes=1)).isoformat(timespec="seconds")
    o.store.save(store)
    created = {pid: p["created_at"] for pid, p in store.items()}
    rows = o.audit.read(10 ** 7)
    for r in rows:
        if r.get("event") == "proposal_created" and r.get("proposal") in created:
            r["ts"] = created[r["proposal"]].replace("+00:00", ".000+00:00")
    rows.sort(key=lambda r: r["ts"])
    with open(o.audit.path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
