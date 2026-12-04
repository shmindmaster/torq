"""Performance metrics computed by plain code from the proposal store and the audit log. No model, no estimate: every number here can be recomputed by
hand from `runtime/proposals.json` and `runtime/audit.jsonl`.

  compute(proposals, audit_rows, now=None, storeroom_plant=None, targets=None)  -> the dict behind the Performance page and /api/analyze/metrics
  pivot(proposals, rows, cols, measure, filters)                              -> the Breakdown page

Definitions
  detected    the proposal's created_at (the scan that found the need)
  approved    the last approve decision on the proposal, by a person or by policy
  executed    the last successful posting step (SAP or Maximo) of the proposal's last real run
  reconciled  the RECONCILE step of that run
  human SLA   time from detected to the first decision by a person (policy decisions excluded), against a target per criticality
Value reuses agent.value, so Performance and the Value page can never disagree."""
import collections
import datetime as dt

from .. import value as value_mod
from . import runs as runs_mod
from . import stats
from .operations import classify

DEFAULT_SLA_HOURS = {"A": 4, "B": 24, "C": 72}
AWAITING_STATUSES = ("proposed", "blocked")
REJECTION_CATEGORIES = [  # first match wins
    ("Stock count to verify", ("recount", "count", "verify", "bin")),
    ("On hold pending review", ("hold", "moc", "pending", "wait", "review")),
    ("Master data question", ("duplicate", "merge", "survivor")),
    ("Cost or budget", ("cost", "budget", "expens", "price")),
]
DIMENSIONS = ("type", "plant", "criticality", "status", "scope", "category", "decision", "day")
MEASURES = ("count", "value", "executed_value")


# ----------------------------------------------------------------------------------------------------------------- per-proposal facts
def plant_of(p, storeroom_plant=None):
    """Where the need is: the receiving plant, else the source plant; a merge has neither, so it takes the plant of its first duplicate's stock."""
    for side in ("to", "from"):
        if (p.get(side) or {}).get("plant"):
            return str(p[side]["plant"])
    for it in ((p.get("evidence") or {}).get("duplicate") or {}).get("items") or []:
        for st in it.get("stock") or []:
            plant = (storeroom_plant or {}).get(st.get("storeroom")) or st.get("plant")
            if plant:
                return str(plant)
    return "n/a"


def _is_policy(who):
    return str(who or "").startswith("policy:")


def _approved_at(p):
    ts = [d["ts"] for d in p.get("decisions") or [] if d.get("decision") == "approve"]
    return ts[-1] if ts else None


def _first_human_decision(p):
    return next((d for d in p.get("decisions") or [] if not _is_policy(d.get("who"))), None)


def _decision_kind(p):
    ds = p.get("decisions") or []
    if not ds:
        return "open"
    last = ds[-1]
    if last["decision"] == "reject":
        return "rejected"
    return "auto" if _is_policy(last.get("who")) else "human"


def _day(ts):
    t = stats.parse_ts(ts)
    return t.date().isoformat() if t else None


def _stat(values):
    med, p90 = stats.median(values), stats.percentile(values, 90)
    return {"n": len(values), "median_h": med, "p90_h": p90, "median_label": stats.human_hours(med), "p90_label": stats.human_hours(p90)}


def _count_by(items):
    return dict(collections.Counter(items))


# ----------------------------------------------------------------------------------------------------------------- sections
def _cycle_times(props, runs):
    last_real = {}
    for r in runs:
        if not r["dry_run"] and r["status"] == "completed":
            last_real[r["proposal"]] = r
    stages = {"detected_to_approved": [], "approved_to_executed": [], "executed_to_reconciled": [], "detected_to_reconciled": []}
    for p in props:
        det, app = p.get("created_at"), _approved_at(p)
        h = stats.hours_between(det, app)
        if h is not None and h >= 0:
            stages["detected_to_approved"].append(h)
        r = last_real.get(p["id"])
        if not r:
            continue
        for stage, (a, b) in {"approved_to_executed": (app, r["executed_at"]), "executed_to_reconciled": (r["executed_at"], r["reconciled_at"]),
                              "detected_to_reconciled": (det, r["reconciled_at"])}.items():
            h = stats.hours_between(a, b)
            if h is not None and h >= 0:
                stages[stage].append(h)
    return {k: _stat(v) for k, v in stages.items()}


def _reject_category(reason):
    low = (reason or "").lower()
    return next((name for name, words in REJECTION_CATEGORIES if any(w in low for w in words)), "Other")


def _approvals(props, now, targets):
    approved = [p for p in props if _approved_at(p)]
    auto = [p for p in approved if _is_policy(next(d for d in reversed(p["decisions"]) if d["decision"] == "approve")["who"])]
    rejected = [p for p in props if any(d["decision"] == "reject" for d in p.get("decisions") or [])]
    per_crit, all_h, met = collections.defaultdict(list), [], []
    for p in props:
        d = _first_human_decision(p)
        h = stats.hours_between(p.get("created_at"), d["ts"]) if d else None
        if h is None or h < 0:
            continue
        crit = p.get("criticality") or "C"
        per_crit[crit].append(h)
        all_h.append(h)
        met.append(h < targets.get(crit, targets["C"]))
    pct = lambda ok, n: round(100.0 * ok / n, 1) if n else None  # noqa: E731
    by_crit = {c: {**_stat(v), "target_h": targets.get(c), "within_target_pct": pct(sum(1 for h in v if h < targets.get(c, targets["C"])), len(v))} for c, v in sorted(per_crit.items())}
    waiting = [p for p in props if p.get("actionable", True) and p["status"] in AWAITING_STATUSES and (p.get("approval") or {}).get("required", True)]
    ages = [(p, (now - stats.parse_ts(p["created_at"])).total_seconds() / 3600.0) for p in waiting if stats.parse_ts(p.get("created_at"))]
    reasons = collections.defaultdict(list)
    for p in rejected:
        d = next(d for d in reversed(p["decisions"]) if d["decision"] == "reject")
        reasons[_reject_category(d.get("reason"))].append({"proposal": p["id"], "item": p.get("item"), "who": d.get("who"), "reason": d.get("reason"), "ts": d.get("ts")})
    return {"approved": len(approved), "auto_approved": len(auto), "human_approved": len(approved) - len(auto), "rejected": len(rejected),
            "auto_approve_rate": pct(len(auto), len(approved)),
            "sla": {"overall": {**_stat(all_h), "within_target_pct": pct(sum(met), len(met))}, "by_criticality": by_crit},
            "awaiting": {"count": len(ages), "oldest_h": round(max((a for _, a in ages), default=0.0), 2),
                         "breaching_sla": sum(1 for p, a in ages if a >= targets.get(p.get("criticality") or "C", targets["C"]))},
            "rejection_reasons": [{"category": k, "count": len(v), "examples": v[:5]} for k, v in sorted(reasons.items(), key=lambda kv: (-len(kv[1]), kv[0]))]}


def _call_stats(events):
    ms = [int(e.get("ms") or 0) for e in events]
    errors = sum(1 for e in events if e["_c"]["error"])
    return {"calls": len(events), "errors": errors, "error_rate_pct": round(100.0 * errors / len(events), 1) if events else 0.0,
            "p50_ms": stats.percentile(ms, 50), "p95_ms": stats.percentile(ms, 95), "max_ms": max(ms) if ms else None}


def _integrations(audit_rows):
    events = [{**e, "_c": classify(e)} for e in audit_rows if e.get("event") == "http"]
    by_op, by_sys = collections.defaultdict(list), collections.defaultdict(list)
    for e in events:
        by_op[(e["_c"]["system"], e["_c"]["protocol"], e["_c"]["operation"])].append(e)
        by_sys[e["_c"]["system"]].append(e)
    ops = [{"system": s, "protocol": pr, "operation": op, **_call_stats(v)} for (s, pr, op), v in by_op.items()]
    ops.sort(key=lambda o: (-o["calls"], o["system"], o["operation"]))
    return {"total": _call_stats(events), "by_system": {s: _call_stats(v) for s, v in sorted(by_sys.items())}, "by_operation": ops}


def _incidents(props, runs):
    by_id = {p["id"]: p for p in props}
    drift = [{"proposal": p["id"], "item": p.get("item"), "criticality": p.get("criticality"), "ts": p.get("created_at"), "kind": "stock drift",
              "detail": p.get("summary") or "Maximo and SAP disagree", "run": None} for p in props if p.get("type") == "reconciliation_drift"]
    comps = []
    for r in runs:
        p = by_id.get(r["proposal"]) or {}
        if r["reconcile"] is not None and r["reconcile"]["ok"] is False:
            drift.append({"proposal": r["proposal"], "item": r["item"], "criticality": p.get("criticality"), "ts": r["finished_at"] or r["started_at"],
                          "kind": "reconcile failed", "detail": r["reconcile"]["detail"], "run": r["id"]})
        if r["compensated"]:
            comps.append({"run": r["id"], "proposal": r["proposal"], "item": r["item"], "criticality": p.get("criticality"), "ts": r["finished_at"] or r["started_at"],
                          "steps": [s["step"] for s in r["steps"] if s["status"] == "compensated"], "actor": r["actor"]})
    return {"drift": sorted(drift, key=lambda i: i["ts"] or ""), "compensations": sorted(comps, key=lambda i: i["ts"] or "")}


def _trend(props, runs, audit_rows, now, outcome_value):
    days = collections.defaultdict(lambda: {"detected": 0, "approved": 0, "rejected": 0, "executed": 0, "executed_value": 0.0, "calls": 0, "errors": 0})
    for p in props:
        if p.get("actionable", True) and _day(p.get("created_at")):
            days[_day(p["created_at"])]["detected"] += 1
        for d in p.get("decisions") or []:
            if _day(d.get("ts")):
                days[_day(d["ts"])]["approved" if d["decision"] == "approve" else "rejected"] += 1
    for r in runs:
        if not r["dry_run"] and r["status"] == "completed" and _day(r["started_at"]):
            days[_day(r["started_at"])]["executed"] += 1
            days[_day(r["started_at"])]["executed_value"] += outcome_value.get(r["proposal"], 0.0)
    for e in audit_rows:
        if e.get("event") == "http" and _day(e.get("ts")):
            d = days[_day(e["ts"])]
            d["calls"] += 1
            d["errors"] += 1 if classify(e)["error"] else 0
    end = now.date()
    first = min((dt.date.fromisoformat(k) for k in days), default=end)
    start = min(max(first, end - dt.timedelta(days=13)), end - dt.timedelta(days=6))
    out = []
    for i in range((end - start).days + 1):
        key = (start + dt.timedelta(days=i)).isoformat()
        d = days.get(key, {"detected": 0, "approved": 0, "rejected": 0, "executed": 0, "executed_value": 0.0, "calls": 0, "errors": 0})
        out.append({"date": key, **d, "executed_value": round(d["executed_value"], 2)})
    return out


def compute(proposals, audit_rows, now=None, storeroom_plant=None, targets=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    targets = {**DEFAULT_SLA_HOURS, **(targets or {})}
    props = list(proposals)
    runs = runs_mod.build_runs(audit_rows, props)
    val = value_mod.compute(props)
    outcome_value = {p["id"]: value_mod.counted_value(p) for p in props if value_mod.is_outcome(p)}
    by_plant = _count_by(plant_of(p, storeroom_plant) for p in props)
    approvals, integ, inc = _approvals(props, now, targets), _integrations(audit_rows), _incidents(props, runs)
    cycle = _cycle_times(props, runs)
    kpis = {"proposals": len(props), "actionable": sum(1 for p in props if p.get("actionable", True)),
            "executed": val["totals"]["executed"]["count"], "executed_value": val["totals"]["executed"]["value"], "recommended_value": val["totals"]["recommended"]["value"],
            "real_runs": sum(1 for r in runs if not r["dry_run"] and r["status"] == "completed"),
            "auto_approve_rate": approvals["auto_approve_rate"], "median_detect_to_approve_h": cycle["detected_to_approved"]["median_h"],
            "median_detect_to_approve_label": cycle["detected_to_approved"]["median_label"],
            "sap_error_rate_pct": integ["by_system"].get("SAP", {}).get("error_rate_pct", 0.0), "maximo_error_rate_pct": integ["by_system"].get("MAXIMO", {}).get("error_rate_pct", 0.0),
            "sap_p95_ms": integ["by_system"].get("SAP", {}).get("p95_ms"), "maximo_p95_ms": integ["by_system"].get("MAXIMO", {}).get("p95_ms"),
            "drift_incidents": len(inc["drift"]), "compensations": len(inc["compensations"]),
            "awaiting_human": approvals["awaiting"]["count"], "awaiting_breaching_sla": approvals["awaiting"]["breaching_sla"]}
    return {"as_of": now.isoformat(timespec="seconds"), "kpis": kpis,
            "proposals": {"by_type": _count_by(p["type"] for p in props), "by_plant": by_plant, "by_criticality": _count_by(p.get("criticality") or "C" for p in props),
                          "by_status": _count_by(p["status"] for p in props)},
            "cycle_times": cycle, "approvals": approvals, "value": val, "integrations": integ, "incidents": inc,
            "trend": _trend(props, runs, audit_rows, now, outcome_value), "sla_targets_h": targets}


# ----------------------------------------------------------------------------------------------------------------- pivot
def decision_kind(p):
    return _decision_kind(p)


def dimension_value(p, dim, storeroom_plant=None):
    return _dim(p, dim, storeroom_plant)


def _dim(p, dim, storeroom_plant):
    if dim == "type":
        return p["type"]
    if dim == "plant":
        return plant_of(p, storeroom_plant)
    if dim == "criticality":
        return p.get("criticality") or "C"
    if dim == "status":
        return p["status"]
    if dim == "scope":
        return p.get("scope") or "n/a"
    if dim == "category":
        return value_mod.classify(p) or "other"
    if dim == "decision":
        return _decision_kind(p)
    return _day(p.get("created_at")) or "n/a"


def _measure(p, measure):
    if measure == "count":
        return 1
    if measure == "value":
        return float(p.get("value") or 0)
    return value_mod.counted_value(p) if value_mod.is_outcome(p) else 0.0


def matching(proposals, filters=None, storeroom_plant=None):
    """Proposals that satisfy every filter. `filters` maps a dimension to one value or a list of values; empty values mean 'any'."""
    keep = {d: {str(x) for x in (v if isinstance(v, (list, tuple, set)) else [v])} for d, v in (filters or {}).items() if v not in (None, "", [])}
    for d in keep:
        if d not in DIMENSIONS:
            raise ValueError(f"Unknown filter dimension {d!r}; use one of {', '.join(DIMENSIONS)}")
    return [p for p in proposals if all(_dim(p, d, storeroom_plant) in vals for d, vals in keep.items())]


def pivot(proposals, rows, cols=None, measure="count", filters=None, storeroom_plant=None):
    """Counts or sums of proposals by one dimension (rows) and an optional second (cols). `filters` maps a dimension to the values to keep."""
    for d in (rows, cols):
        if d is not None and d not in DIMENSIONS:
            raise ValueError(f"Unknown dimension {d!r}; use one of {', '.join(DIMENSIONS)}")
    if measure not in MEASURES:
        raise ValueError(f"Unknown measure {measure!r}; use one of {', '.join(MEASURES)}")
    cells = collections.defaultdict(lambda: collections.defaultdict(float if measure != "count" else int))
    for p in matching(proposals, filters, storeroom_plant):
        r, c = _dim(p, rows, storeroom_plant), (_dim(p, cols, storeroom_plant) if cols else "all")
        cells[r][c] += _measure(p, measure)
    rnd = (lambda x: round(x, 2)) if measure != "count" else (lambda x: x)
    row_keys = sorted(cells)
    col_keys = sorted({c for r in cells.values() for c in r})
    out = {r: {c: rnd(v) for c, v in sorted(cells[r].items())} for r in row_keys}
    row_tot = {r: rnd(sum(out[r].values())) for r in row_keys}
    col_tot = {c: rnd(sum(out[r].get(c, 0) for r in row_keys)) for c in col_keys}
    return {"rows": row_keys, "cols": col_keys, "cells": out, "row_totals": row_tot, "col_totals": col_tot, "total": rnd(sum(row_tot.values())),
            "dimension": {"rows": rows, "cols": cols}, "measure": measure}
