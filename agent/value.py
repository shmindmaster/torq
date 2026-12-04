"""Value record (R3): outcomes that actually happened, next to what the agent recommended.

A proposal counts as executed only when its status is "executed" and its own reconciliation passed (SAP and Maximo agree afterwards). Dry runs,
rejections, compensated and failed runs, and proposals still waiting are recommended value, never executed value. Each proposal lands in exactly
one of four categories, in this order:

  duplicate_value_consolidated  a master-data merge; executed value is the stock value the 309 postings moved onto the survivor
  working_capital_released      an excess/obsolete redeploy (transfer flagged EXCESS_OBSOLETE): idle stock put to use instead of a purchase
  critical_stockouts_prevented  a criticality A transfer that covered a short position
  purchases_avoided             any other transfer: stock moved instead of bought (quantity x unit cost)

Requisitions are purchases, not value, and rebooks are bookkeeping, so neither is counted. Pure function: the console and the CLI share it."""

CATEGORIES = [
    ("purchases_avoided", "Purchases avoided", "Stock moved between storerooms instead of buying; quantity x unit cost of executed, reconciled transfers."),
    ("working_capital_released", "Working capital released", "Excess and obsolete stock redeployed to where it is needed; its value stops sitting idle."),
    ("duplicate_value_consolidated", "Duplicate value consolidated", "Stock value moved onto the surviving material number by executed, reconciled 309 merges."),
    ("critical_stockouts_prevented", "Critical stockouts prevented", "Criticality A parts moved to a short position before the work order was due."),
]
PENDING = ("proposed", "auto_approvable", "approved", "dry_run_done", "blocked")
BASIS = ("Executed means status executed and a passing reconciliation of SAP and Maximo. Recommended is every proposal the agent made in the category, "
         "executed or not. Dry runs, rejections, failures and compensated runs are not outcomes.")


def classify(p):
    if not p.get("actionable", True):
        return None
    if p.get("type") == "duplicate_item":
        return "duplicate_value_consolidated"
    if p.get("type") != "transfer":
        return None
    if "EXCESS_OBSOLETE" in (p.get("flags") or []):
        return "working_capital_released"
    if p.get("criticality") == "A":
        return "critical_stockouts_prevented"
    return "purchases_avoided"


def is_outcome(p):
    return p.get("status") == "executed" and bool(((p.get("execution") or {}).get("reconcile") or {}).get("ok"))


def counted_value(p):
    if p.get("type") == "duplicate_item":
        return float((p.get("merge_valuation") or {}).get("value_consolidated", p.get("value") or 0))
    return float(p.get("value") or 0)


def _tot(rows, key="value"):
    return {"count": len(rows), "value": round(sum(r[key] for r in rows), 2)}


def compute(proposals):
    cats = {}
    for key, label, definition in CATEGORIES:
        rows = []
        for p in proposals:
            if classify(p) != key:
                continue
            ok = is_outcome(p)
            rows.append({"id": p["id"], "item": p.get("item"), "type": p["type"], "status": p["status"], "qty": p.get("qty"), "recommended_value": float(p.get("value") or 0),
                         "counted": ok, "counted_value": round(counted_value(p), 2) if ok else 0.0, "value": round(counted_value(p), 2) if ok else float(p.get("value") or 0),
                         "proposal_link": f"#/proposal/{p['id']}", "audit_link": f"#/audit/{p['id']}"})
        rows.sort(key=lambda r: (not r["counted"], -r["value"], r["id"]))
        cats[key] = {"label": label, "definition": definition,
                     "recommended": _tot(rows, "recommended_value"),
                     "executed": _tot([r for r in rows if r["counted"]], "counted_value"),
                     "pending": _tot([r for r in rows if r["status"] in PENDING], "recommended_value"),
                     "rejected": _tot([r for r in rows if r["status"] == "rejected"], "recommended_value"),
                     "proposals": rows}
    tot = {k: {"count": sum(c[k]["count"] for c in cats.values()), "value": round(sum(c[k]["value"] for c in cats.values()), 2)} for k in ("recommended", "executed")}
    return {"categories": cats, "totals": tot, "basis": BASIS}
