"""Runs explorer data: every execution the agent started (dry or real), rebuilt from the audit log and joined to its proposal.

One run is one `execution_started` event to its `execution_finished`, with the `step` events and the `http` calls between them (matched on the proposal
id, because the executor tags every call with the proposal it is working on). A proposal that was dry-run and then executed has two runs. The proposal
store keeps only the latest execution, so reconciliation checks are attached to a proposal's last run; earlier runs show their RECONCILE step."""
import datetime as dt

from . import stats
from .operations import classify

POSTING_SYSTEMS = ("SAP", "MAXIMO")


def _empty_run(ev, n, p):
    p = p or {}
    to, frm = p.get("to") or {}, p.get("from") or {}
    return {"id": f"{ev['proposal']}-{n}", "proposal": ev["proposal"], "key": ev.get("key") or p.get("key"), "type": ev.get("type") or p.get("type"),
            "item": ev.get("item") or p.get("item"), "qty": ev.get("qty") if ev.get("qty") is not None else p.get("qty"), "scope": p.get("scope"),
            "criticality": p.get("criticality"), "value": p.get("value"), "from_plant": frm.get("plant"), "to_plant": to.get("plant"),
            "actor": ev.get("actor"), "dry_run": bool(ev.get("dry_run")), "attempt": ev.get("attempt"), "started_at": ev["ts"], "finished_at": None,
            "status": "running", "steps": [], "documents": [], "compensated": False, "reconcile": None, "executed_at": None, "reconciled_at": None,
            "http": {"calls": 0, "errors": 0, "ms_total": 0, "ms_max": 0}, "calls": [], "notes": []}


def _close_steps(r):
    """Derive documents, compensation, reconciliation and the two cycle-time anchors from the run's steps."""
    for s in r["steps"]:
        d = s.get("doc")
        if isinstance(d, dict) and d.get("number"):
            r["documents"].append({"system": s["system"], "type": d.get("type"), "number": d["number"], "year": d.get("year"), "step": s["step"], "status": s["status"]})
    r["compensated"] = any(s["status"] == "compensated" for s in r["steps"])
    rec = next((s for s in reversed(r["steps"]) if s["step"] == "RECONCILE"), None)
    if rec:
        r["reconcile"] = {"ok": rec["status"] == "ok", "detail": rec.get("detail") or "", "before": rec.get("before"), "after": rec.get("after"), "checks": []}
        if rec["status"] == "ok":
            r["reconciled_at"] = rec["ts"]
    posted = [s for s in r["steps"] if s["system"] in POSTING_SYSTEMS and s["status"] == "ok"]
    r["executed_at"] = posted[-1]["ts"] if posted else None


def _attach(r, kind, ev):
    if kind == "step":
        r["steps"].append({k: ev.get(k) for k in ("n", "step", "system", "action", "status", "doc", "before", "after", "detail", "ts")})
        return
    c, h = classify(ev), r["http"]
    h["calls"] += 1
    h["errors"] += 1 if c["error"] else 0
    h["ms_total"] += int(ev.get("ms") or 0)
    h["ms_max"] = max(h["ms_max"], int(ev.get("ms") or 0))
    r["calls"].append({"ts": ev.get("ts"), "system": c["system"], "protocol": c["protocol"], "operation": c["operation"], "status": ev.get("status"),
                       "ms": int(ev.get("ms") or 0), "error": c["error"], "error_kind": c["error_kind"]})


def _by_time(rows):
    """Rows ordered by parsed timestamp, stable on their original position. Text order is wrong across formats ('10:00:00Z' sorts after '10:00:00.100Z'); a row
    whose timestamp cannot be read keeps the time of the row before it."""
    floor = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    keyed, last = [], floor
    for i, ev in enumerate(rows):
        last = stats.parse_ts(ev.get("ts")) or last
        keyed.append((last, i, ev))
    keyed.sort(key=lambda k: (k[0], k[1]))
    return [ev for _, _, ev in keyed]


def build_runs(audit_rows, proposals):
    """Runs in the order they started. `audit_rows` are the audit events (oldest first), `proposals` the stored proposals.

    A step or call that arrives while no run of its proposal is open is held and joins the next run that starts: a log re-sorted by timestamp text lists a
    run's second-precision steps ahead of its millisecond-precision `execution_started`."""
    by_id = {p["id"]: p for p in proposals}
    seen, open_run, held, out = {}, {}, {}, []
    for ev in _by_time(audit_rows):
        pid, kind = ev.get("proposal"), ev.get("event")
        if not pid:
            continue
        if kind == "execution_started":
            if pid in open_run:  # started again without a finish: the earlier run never completed
                open_run[pid]["status"] = "incomplete"
                _close_steps(open_run.pop(pid))
            seen[pid] = seen.get(pid, 0) + 1
            open_run[pid] = _empty_run(ev, seen[pid], by_id.get(pid))
            out.append(open_run[pid])
            for k, held_ev in held.pop(pid, []):
                _attach(open_run[pid], k, held_ev)
            continue
        r = open_run.get(pid)
        if kind in ("step", "http"):
            if r is None:
                held.setdefault(pid, []).append((kind, ev))
            else:
                _attach(r, kind, ev)
        elif r is None:
            continue
        elif kind in ("compensation_failed", "fulfilment_failed"):
            r["notes"].append({"event": kind, "ts": ev.get("ts"), "detail": ev.get("error") or ""})
        elif kind == "execution_finished":
            r["finished_at"], r["status"] = ev["ts"], ev.get("status") or "completed"
            _close_steps(r)
            open_run.pop(pid, None)
    for r in open_run.values():
        _close_steps(r)
    last = {r["proposal"]: r for r in out}
    for r in last.values():  # the store holds only the latest execution's reconciliation checks
        rec = ((by_id.get(r["proposal"]) or {}).get("execution") or {}).get("reconcile")
        if rec and r["reconcile"] is not None:
            r["reconcile"]["checks"] = rec.get("checks") or []
    return out


def filter_runs(runs, status=None, type=None, plant=None, dry_run=None, q=None, since=None, until=None, actor=None):  # noqa: A002
    """Filters of the Runs explorer. Empty values mean 'any'. `dry_run` accepts '1'/'0'/True/False; `q` matches proposal, item, document numbers and actor."""
    want_dry = None if dry_run in (None, "") else str(dry_run).lower() in ("1", "true", "yes")
    t_since, t_until = stats.parse_ts(since), stats.parse_ts(until)
    needle = (q or "").strip().lower()
    out = []
    for r in runs:
        if status and r["status"] != status:
            continue
        if type and r["type"] != type:
            continue
        if plant and plant not in (r["from_plant"], r["to_plant"]):
            continue
        if want_dry is not None and r["dry_run"] != want_dry:
            continue
        if actor and (r["actor"] or "").lower() != actor.lower():
            continue
        started = stats.parse_ts(r["started_at"])
        if (t_since and started < t_since) or (t_until and started > t_until):
            continue
        if needle:
            hay = " ".join(str(x) for x in [r["id"], r["proposal"], r["item"], r["actor"], r["key"]] + [d["number"] for d in r["documents"]]).lower()
            if needle not in hay:
                continue
        out.append(r)
    return out
