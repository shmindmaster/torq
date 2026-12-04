"""Chart-ready JSON for a separate front end. No drawing happens here: every chart is data with its title and unit stated.

  series charts  {"title", "unit", "x", "series": [{"name", "points": [{"x", "y"}]}]}      (trends over dates)
  row charts     {"title", "unit", "rows": [{named fields}]}                              (breakdowns, tables)

Durations are in hours or milliseconds (the field name says which), money in USD, timestamps ISO 8601 UTC, dates YYYY-MM-DD."""
from . import metrics

UNITS = {"duration_h": "hours", "duration_ms": "milliseconds", "money": "USD", "rate": "percent", "timestamps": "ISO 8601, UTC", "dates": "YYYY-MM-DD (UTC)"}
STAGES = [("detected_to_approved", "Detected to approved"), ("approved_to_executed", "Approved to executed"), ("executed_to_reconciled", "Executed to reconciled"),
          ("detected_to_reconciled", "Detected to reconciled")]


def _series(name, trend, key):
    return {"name": name, "points": [{"x": d["date"], "y": d[key]} for d in trend]}


def pivot_unit(measure):
    return "proposals" if measure == "count" else "USD"


def pivot_rows(pv):
    """A pivot as a long row array: one row per non-empty cell, `{<rows dim>, <cols dim>, value}` (no column key when there is only one dimension)."""
    rd, cd = pv["dimension"]["rows"], pv["dimension"]["cols"]
    out = []
    for r in pv["rows"]:
        for c, v in pv["cells"][r].items():
            out.append({rd: r, **({cd: c} if cd else {}), "value": v})
    return out


def build(m, plant_name, proposals, storeroom_plant=None):
    trend, ig, ap = m["trend"], m["integrations"], m["approvals"]
    pv = metrics.pivot(proposals, "plant", "type", "count", None, storeroom_plant)
    charts = {
        "activity_trend": {"title": "Activity over the week", "unit": "proposals per day", "x": "date",
                           "series": [_series("detected", trend, "detected"), _series("approved", trend, "approved"), _series("rejected", trend, "rejected"), _series("executed", trend, "executed")]},
        "executed_value_trend": {"title": "Executed value per day", "unit": "USD", "x": "date", "series": [_series("executed_value", trend, "executed_value")]},
        "api_calls_trend": {"title": "SAP and Maximo calls per day", "unit": "calls per day", "x": "date", "series": [_series("calls", trend, "calls"), _series("errors", trend, "errors")]},
        "proposals_by_plant_type": {"title": "Proposals by plant and type", "unit": "proposals",
                                    "rows": [{"plant": r["plant"], "plant_name": plant_name(r["plant"]), "type": r["type"], "count": r["value"]} for r in pivot_rows(pv)]},
        "proposals_by_criticality": {"title": "Proposals by criticality", "unit": "proposals", "rows": [{"criticality": k, "count": v} for k, v in sorted(m["proposals"]["by_criticality"].items())]},
        "proposals_by_status": {"title": "Proposals by status", "unit": "proposals", "rows": [{"status": k, "count": v} for k, v in sorted(m["proposals"]["by_status"].items(), key=lambda kv: -kv[1])]},
        "value_by_category": {"title": "Executed versus recommended value by category", "unit": "USD (counts in proposals)",
                              "rows": [{"category": k, "label": c["label"], "recommended_value": c["recommended"]["value"], "executed_value": c["executed"]["value"],
                                        "recommended_count": c["recommended"]["count"], "executed_count": c["executed"]["count"]} for k, c in m["value"]["categories"].items()]},
        "cycle_times": {"title": "Cycle times", "unit": "hours",
                        "rows": [{"stage": k, "n": m["cycle_times"][k]["n"], "median_hours": m["cycle_times"][k]["median_h"], "p90_hours": m["cycle_times"][k]["p90_h"]} for k, _ in STAGES]},
        "approval_sla": {"title": "Human approval SLA by criticality", "unit": "hours (within_target_pct in percent)",
                         "rows": [{"criticality": c, "n": v["n"], "target_hours": v["target_h"], "median_hours": v["median_h"], "p90_hours": v["p90_h"], "within_target_pct": v["within_target_pct"]}
                                  for c, v in ap["sla"]["by_criticality"].items()]},
        "rejection_reasons": {"title": "Why proposals were rejected", "unit": "proposals", "rows": [{"category": r["category"], "count": r["count"]} for r in ap["rejection_reasons"]]},
        "calls_by_operation": {"title": "SAP and Maximo calls by operation", "unit": "calls, % and milliseconds (columns end in _pct or _ms)",
                               "rows": [{k: o[k] for k in ("system", "protocol", "operation", "calls", "errors", "error_rate_pct", "p50_ms", "p95_ms", "max_ms")} for o in ig["by_operation"]]},
        "calls_by_system": {"title": "SAP and Maximo calls by system", "unit": "calls, % and milliseconds (columns end in _pct or _ms)",
                            "rows": [{"system": s, **{k: v[k] for k in ("calls", "errors", "error_rate_pct", "p50_ms", "p95_ms", "max_ms")}} for s, v in ig["by_system"].items()]},
    }
    return {"as_of": m["as_of"], "units": UNITS, "charts": charts}
