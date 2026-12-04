"""Exceptions review: the proposals the agent could not simply turn into a stock move, each placed in one group by its primary reason and linked to the evidence
(proposal, audit trail, execution timeline). Precedence is top to bottom, so a proposal shows once."""

GROUPS = [
    ("execution_failed", "Execution failed", "A posting or reconcile failed; completed legs were reversed or need a person."),
    ("rejected", "Rejected by a person", "A human declined the proposal; the reason is the one they recorded."),
    ("drift", "Stock drift between SAP and Maximo", "The two systems disagree about on-hand quantity. A controller must say which one is right before anything moves."),
    ("duplicate_held", "Duplicate held back", "A duplicate item cannot be merged yet (nothing to retire or only a review candidate)."),
    ("lead_time", "Lead time exceeds the due date", "No surplus in the network and the purchase cannot arrive before the work order is due."),
    ("no_surplus", "No surplus in the network", "Nobody has stock to give, so the only route is a purchase."),
    ("covered_in_transit", "Already covered by a shipment", "Stock is on its way; a new transfer would double up."),
    ("eo_no_home", "Excess and obsolete with no taker", "Idle stock nobody needs today: redistribute or dispose, and keep it out of replenishment."),
    ("blocked", "Blocked", "The proposal cannot proceed as it stands."),
]
TITLES = {g[0]: g[1] for g in GROUPS}


def primary(p):
    ex = p.get("execution") or {}
    flags = p.get("flags") or []
    if ex.get("status") in ("failed", "compensated"):
        return "execution_failed"
    if p.get("status") == "rejected":
        return "rejected"
    if p["type"] == "reconciliation_drift" and p.get("status") not in ("executed",):
        return "drift"
    if p["type"] == "duplicate_item" and p.get("status") == "blocked":
        return "duplicate_held"
    if p["type"] == "requisition" and "LEAD_TIME_EXCEEDS_DUE" in flags and p.get("status") not in ("executed",):
        return "lead_time"
    if p["type"] == "requisition" and "NO_SURPLUS_IN_NETWORK" in flags and p.get("status") not in ("executed",):
        return "no_surplus"
    if p["type"] == "covered_by_in_transit":
        return "covered_in_transit"
    if p["type"] == "eo_review":
        return "eo_no_home"
    if p.get("status") == "blocked":
        return "blocked"
    return None


def _why(p, reason):
    ex = p.get("execution") or {}
    if reason == "execution_failed":
        bad = next((s for s in ex.get("steps", []) if s.get("status") == "failed"), None)
        return f"Execution {ex.get('status')}" + (f" at {bad.get('step')}: {bad.get('detail') or bad.get('action')}" if bad else "") + "."
    if reason == "rejected":
        d = next((d for d in reversed(p.get("decisions") or []) if d.get("decision") == "reject"), {})
        return f"Rejected by {d.get('who', 'someone')}" + (f", {d['role']}" if d.get("role") else "") + f": {d.get('reason', '-')}"
    reasons = p.get("reasons") or [p.get("summary", "")]
    key = {"lead_time": "lead time", "no_surplus": "no other storeroom"}.get(reason)
    return next((r for r in reasons if key and key in r.lower()), reasons[0] if reason in ("eo_no_home", "covered_in_transit", "drift") else reasons[-1])


def _facts(p, reason):
    ev, out = p.get("evidence") or {}, []
    d = ev.get("drift")
    if d:
        out.append(f"Maximo says {d['maximo']:g} on hand (+{d['in_transit']:g} in transit) and SAP says {d['sap']:g}: a difference of {d['delta']:g}.")
    for w in (ev.get("work_orders") or [])[:3]:
        out.append(f"{w['wonum']} ({w.get('status')}) due {w.get('due_date')}" + (f", {w['days_to_due']} days away" if w.get("days_to_due") is not None else "") + f", needs {w.get('qty')} at {w.get('storeroom')}.")
    eo = ev.get("eo")
    if eo:
        out.append(f"Idle {eo.get('idle_months', '-')} months, ${p.get('value', 0):,.2f} tied up.")
    return out


def review(proposals):
    by = {g[0]: [] for g in GROUPS}
    for p in proposals:
        reason = primary(p)
        if not reason:
            continue
        links = [{"label": "Proposal", "href": f"#/proposal/{p['id']}"}, {"label": "Audit trail", "href": f"#/audit/{p['id']}"}]
        if (p.get("execution") or {}).get("steps"):
            links.append({"label": "Execution timeline", "href": f"#/execution/{p['id']}"})
        by[reason].append({"id": p["id"], "item": p["item"], "type": p["type"], "status": p.get("status"), "summary": p.get("summary"), "value": p.get("value"),
                           "criticality": p.get("criticality"), "why": _why(p, reason), "facts": _facts(p, reason), "evidence": links,
                           "also": [f for f in (p.get("flags") or []) if f != "EXCESS_OBSOLETE"]})
    groups = [{"reason": r, "title": t, "explain": e, "count": len(by[r]), "items": sorted(by[r], key=lambda i: (i["item"], i["id"]))} for r, t, e in GROUPS if by[r]]
    return {"groups": groups, "total": sum(g["count"] for g in groups)}
