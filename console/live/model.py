"""The mission-control model: turns a stored proposal, its audit rows and a live read of both systems into the JSON the live page (and any other client)
polls. No writes, no audit entries.

Step states:  pending -> calling -> posted        (simulated in a dry run, skipped after a failure, reversed by compensation, failed)
Phases:       forward (the plan), failure (the step that broke the run), compensation (the reversals, in the order the executor undid them)

"calling" is inferred: the executor records a step only once it has finished, so while a run is going the first step not yet recorded is the one in flight."""

LABELS = {
    "PRECHECK": "Re-read live balances in both systems", "SAP_PO_CREATE": "Create the stock transfer order (PO type UB)", "SAP_DELIVERY": "Create the outbound delivery",
    "SAP_GI_641": "Post goods issue 641", "SAP_GR_101": "Post goods receipt 101", "SAP_647": "Post one-step transfer 647", "SAP_311": "Post transfer 311",
    "MX_INVUSE_CREATE": "Create the inventory usage transfer", "MX_INVUSE_COMPLETE": "Complete the transfer (balances move)", "RECONCILE": "Reconcile SAP and Maximo",
    "SAP_PR_CREATE": "Create the purchase requisition", "SAP_309": "Post material-to-material transfer 309", "MX_ADJUST": "Move the balance onto the survivor",
    "MX_ITEM_PENDOBS": "Retire the duplicate item (PENDOBS)", "SAP_PO_TESTRUN": "SAP test run of the STO (nothing posted)", "SAP_PLAN": "Plan the delivery and goods movements",
    "SAP_311_PLAN": "Plan transfer 311 (nothing posted)", "MX_PLAN": "Check the destination inventory record", "SAP_PR_PLAN": "Plan the purchase requisition", "SAP_309_PLAN": "Plan transfer 309 (nothing posted)",
    "MX_MERGE_PLAN": "Plan the Maximo balance moves and item status", "SAP_561": "Post initial entry 561 so SAP matches the Maximo count", "SAP_562": "Post initial entry reversal 562 so SAP matches the Maximo count",
    "SAP_561_TESTRUN": "561 test run (nothing posted)", "SAP_562_TESTRUN": "562 test run (nothing posted)", "SAP_561_PLAN": "Plan initial entry 561 (nothing posted)", "SAP_562_PLAN": "Plan initial entry reversal 562 (nothing posted)", "FAILED": "The run failed",
}
DONE_STATES = ("dry_run", "completed", "failed", "compensated")
STATUS_OF = {"ok": "posted", "dry_run": "simulated", "failed": "failed", "compensated": "reversed"}

# chain nodes: id, label, system, forward step codes, compensation step codes
CHAINS = {
    "cross_two_step": [("po", "Purchase order UB", "SAP", ["SAP_PO_CREATE"], ["SAP_PO_DELETE"]), ("delivery", "Outbound delivery", "SAP", ["SAP_DELIVERY"], ["SAP_DELIVERY_NOTE"]),
                       ("gi641", "Goods issue 641", "SAP", ["SAP_GI_641"], ["SAP_REVERSE_641"]), ("gr101", "Goods receipt 101", "SAP", ["SAP_GR_101"], ["SAP_REVERSE_101"]),
                       ("invuse", "Inventory usage", "MAXIMO", ["MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE"], ["MX_INVUSE_CANCEL", "MX_REVERSE_TRANSFER"])],
    "cross_one_step": [("po", "Purchase order UB", "SAP", ["SAP_PO_CREATE"], ["SAP_PO_DELETE"]), ("one647", "One-step transfer 647", "SAP", ["SAP_647"], ["SAP_REVERSE_647"]),
                       ("invuse", "Inventory usage", "MAXIMO", ["MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE"], ["MX_INVUSE_CANCEL", "MX_REVERSE_TRANSFER"])],
    "intra": [("m311", "Transfer 311", "SAP", ["SAP_311"], ["SAP_REVERSE_311"]), ("invuse", "Inventory usage", "MAXIMO", ["MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE"], ["MX_INVUSE_CANCEL", "MX_REVERSE_TRANSFER"])],
    "rebook": [("m311", "Transfer 311", "SAP", ["SAP_311"], ["SAP_REVERSE_311"])],
    "requisition": [("pr", "Purchase requisition", "SAP", ["SAP_PR_CREATE"], [])],
    "drift": [("adj", "Initial entry 561/562", "SAP", ["SAP_561", "SAP_562"], ["SAP_REVERSE_561", "SAP_REVERSE_562"])],
    "merge": [("m309", "Transfer 309", "SAP", ["SAP_309"], ["SAP_REVERSE_309"]), ("balances", "Maximo balances", "MAXIMO", ["MX_ADJUST"], ["MX_ADJUST_BACK"]),
              ("itemstatus", "Item status PENDOBS", "MAXIMO", ["MX_ITEM_PENDOBS"], ["MX_ITEM_ACTIVE"])],
}


def plan_for(p, policy, dry_run):
    """The ordered steps the executor takes for this proposal, as (code, label, system)."""
    kind = p["type"]
    cross = p.get("scope") == "cross_plant"
    one_step = policy.get("sto_mode") == "one_step"
    if kind == "requisition":
        codes = ["SAP_PR_PLAN"] if dry_run else ["SAP_PR_CREATE", "RECONCILE"]
    elif kind == "rebook":
        codes = ["PRECHECK", "SAP_311_PLAN"] if dry_run else ["PRECHECK", "SAP_311", "RECONCILE"]
    elif kind == "duplicate_item":
        lines, retire = len(p["merge"]["lines"]), len(p["merge"]["retire"])
        codes = ["PRECHECK"] + (["SAP_309_PLAN"] * lines + ["MX_MERGE_PLAN"] if dry_run else ["SAP_309"] * lines + ["MX_ADJUST"] * lines + ["MX_ITEM_PENDOBS"] * retire + ["RECONCILE"])
    elif kind == "reconciliation_drift":
        mvt = "561" if ((p.get("evidence") or {}).get("drift") or {}).get("delta", -1) < 0 else "562"
        codes = ["PRECHECK", f"SAP_{mvt}_TESTRUN"] if dry_run else ["PRECHECK", f"SAP_{mvt}", "RECONCILE"]
    elif dry_run:
        codes = ["PRECHECK"] + (["SAP_PO_TESTRUN", "SAP_PLAN"] if cross else ["SAP_311_PLAN"]) + ["MX_PLAN"]
    else:
        sap = (["SAP_PO_CREATE", "SAP_647"] if one_step else ["SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101"]) if cross else ["SAP_311"]
        codes = ["PRECHECK"] + sap + ["MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"]
    system = lambda c: "AGENT" if c in ("PRECHECK", "RECONCILE") else "MAXIMO" if c.startswith("MX_") else "SAP"  # noqa: E731
    return [(c, LABELS[c], system(c)) for c in codes]


def chain_kind(p, policy):
    if p["type"] == "duplicate_item":
        return "merge"
    if p["type"] in ("requisition", "rebook"):
        return p["type"]
    if p["type"] == "reconciliation_drift":
        return "drift"
    if p.get("scope") == "cross_plant":
        return "cross_one_step" if policy.get("sto_mode") == "one_step" else "cross_two_step"
    return "intra"


def _row(step, phase):
    return {"n": step["n"], "code": step["step"], "label": step.get("action") or LABELS.get(step["step"], step["step"]), "system": step["system"], "status": STATUS_OF.get(step["status"], step["status"]),
            "phase": phase, "doc": step.get("doc"), "ts": step.get("ts"), "detail": step.get("detail") or "", "before": step.get("before"), "after": step.get("after"), "calls": 0, "latency_ms": None}


def _placeholder(code, label, system, status):
    return {"n": None, "code": code, "label": label, "system": system, "status": status, "phase": "forward", "doc": None, "ts": None, "detail": "", "before": None, "after": None, "calls": 0, "latency_ms": None}


def build_steps(plan, steps, state):
    """Ordered rows: the plan with each recorded step in its place, the failure, then the reversals. See the module docstring for the states."""
    failed_at = next((i for i, s in enumerate(steps) if s["step"] == "FAILED"), None)
    forward = steps if failed_at is None else steps[:failed_at]
    rows, j = [], 0
    for a in forward:
        k = next((i for i in range(j, len(plan)) if plan[i][0] == a["step"]), None)
        if k is not None:
            rows += [_placeholder(c, l, sy, "pending") for c, l, sy in plan[j:k]]
            j = k + 1
        rows.append(_row(a, "forward"))
    rest = plan[j:]
    if failed_at is not None:
        rows += [_placeholder(c, l, sy, "skipped") for c, l, sy in rest]
        rows.append(_row(steps[failed_at], "failure"))
        rows += [_row(s, "compensation") for s in steps[failed_at + 1:]]
    elif state in ("running", "waiting"):
        rows += [_placeholder(c, l, sy, "calling" if (n == 0 and state == "running") else "pending") for n, (c, l, sy) in enumerate(rest)]
    return rows


def attribute_calls(audit_rows):
    """HTTP calls the executor made, per step, from the latest execution of the proposal: ({step n: {calls, latency_ms}}, in-flight totals)."""
    start = max((i for i, r in enumerate(audit_rows) if r.get("event") == "execution_started"), default=-1)
    by_step, calls, ms = {}, 0, 0
    for r in audit_rows[start + 1:]:
        if r.get("event") == "http":
            calls += 1
            ms += int(r.get("ms") or 0)
        elif r.get("event") == "step":
            by_step[r["n"]] = {"calls": calls, "latency_ms": ms}
            calls, ms = 0, 0
    return by_step, {"calls": calls, "latency_ms": ms}


def build_chain(kind, rows, state):
    """The document chain: one node per posting, with its document number, and how compensation changed it."""
    nodes = []
    for node_id, label, system, forward_codes, comp_codes in CHAINS[kind]:
        fwd = [r for r in rows if r["phase"] == "forward" and r["code"] in forward_codes]
        comp = [r for r in rows if r["phase"] == "compensation" and r["code"] in comp_codes]
        docs = [r["doc"] for r in fwd if r["doc"]]
        statuses = [r["status"] for r in fwd]
        # Drift posts either 561 or 562, depending on the direction of the stock gap.
        required = 1 if kind == "drift" else len(forward_codes)
        if "failed" in statuses:
            st = "failed"
        elif len(statuses) >= required and all(s == "posted" for s in statuses):
            st = "posted"
        elif statuses and all(s in ("posted", "simulated") for s in statuses) and "simulated" in statuses:
            st = "simulated"
        elif "calling" in statuses or "posted" in statuses:
            st = "calling" if state == "running" else "pending"
        else:
            st = "pending"
        reversal = None
        if comp:
            last = comp[-1]
            reversal = last["doc"]
            st = "unwind_failed" if last["status"] == "failed" else "left_open" if "left open" in str((last["doc"] or {}).get("type", "")) else "reversed"
        nodes.append({"id": node_id, "label": label, "system": system, "state": st, "doc": (docs[0]["number"] if docs else None), "year": (docs[0].get("year") if docs else None),
                      "docs": [d["number"] for d in docs], "reversal": reversal})
    if any(r["phase"] == "failure" for r in rows):  # the first posting that never happened is where the run broke
        nxt = next((n for n in nodes if n["state"] == "pending"), None)
        if nxt:
            nxt["state"] = "failed"
    return nodes


def run_state(p, runner):
    """waiting | running | dry_run | completed | failed | compensated"""
    ex = p.get("execution") or {}
    if runner and runner.get("active") and (not ex.get("started_at") or ex["started_at"] < runner["started_at"]):
        return "running"
    if ex.get("status") in DONE_STATES:
        return ex["status"]
    return "running" if ex.get("status") == "running" else "waiting"
