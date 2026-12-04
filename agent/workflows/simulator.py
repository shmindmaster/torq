"""Read-only workflow simulator and replay.

simulate(): walks each proposal through the workflow whose applies_to selector matches it and returns the path taken with the evidence at every node
(balances and reservations at a detect node, value against threshold at a gate, the named approver and SLA at an approval, the documents an action would post,
the reversal a compensation would run, the draft a notify would leave). It posts nothing to SAP or Maximo, sends nothing and never calls a model.
Governance gates use the agent's own agent.analysis.govern(), so the simulated route and the real route cannot drift apart.

replay(): runs the stored proposals through the saved workflows under the saved policy (before) and through an edited workflow and/or policy (after),
and shows which outcomes would change."""
import copy
from collections import Counter

from ..analysis import govern
from . import catalog, model, validator

RESULT_LABELS = {"executed_auto": "Would execute (auto-approved)", "executed_after_approval": "Would execute after approval", "rolled_back": "Would roll back (every completed write reversed)",
                 "rollback_incomplete": "Rollback incomplete: a completed write is not reversed", "manual_cleanup": "Would need manual cleanup", "rejected": "Would be rejected: nothing posted",
                 "awaiting_approval": "Awaiting approval", "no_write": "No write", "not_triggered": "Not triggered", "loop_guard": "Stopped by the loop guard"}
MAX_STEPS = 80
VISIT_LIMIT = 3
APPROVAL_MODES = ("approve", "reject", "recorded")


# ---------------------------------------------------------------------------------------------------------------------------- policy
INT_KEYS = {"eo_idle_months"}
RATIO_KEYS = {"merge_min", "block_min", "warn_text_min"}
CHOICES = {"sto_mode": ("two_step", "one_step")}
# overrides the simulator cannot apply to proposals that were already computed: a new scan is needed to see their effect
STORED_ONLY = {"risk_weights": "risk scores", "risk_levels": "risk levels", "transfer_days": "transfer timing", "transfer_cost": "transfer cost",
               "active_wo_statuses": "which work orders create demand", "requisition_system": "the procurement system",
               "harmonize.block_min": "the block threshold of the create gate", "harmonize.warn_text_min": "the warn threshold of the create gate"}
BASE_CAVEATS = [
    "Simulation shows what would execute if the proposal is approved and run for real. The agent's default is a dry run, and the executor re-reads live balances in both systems (precheck) before any write, so a real run can still stop there.",
    "Approver roles and SLA hours are descriptive: they show who the profile would route to, they do not enforce anything.",
]


def _check_override(key, value, base, trail):
    where = ".".join(trail + [key])
    if isinstance(base, bool):
        ok = isinstance(value, bool)
    elif isinstance(base, (int, float)):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
        if ok and key in INT_KEYS:
            ok = isinstance(value, int)
        if ok and key in RATIO_KEYS:
            ok = value <= 1
    elif isinstance(base, str):
        ok = isinstance(value, str) and (key not in CHOICES or value in CHOICES[key])
    elif isinstance(base, list):
        ok = isinstance(value, list) and all(isinstance(x, str) for x in value)
    else:
        ok = isinstance(value, type(base))
    if not ok:
        want = f"one of {', '.join(CHOICES[key])}" if key in CHOICES else ("a whole number" if key in INT_KEYS else f"a {type(base).__name__}" + (" of at least 0" if isinstance(base, (int, float)) and not isinstance(base, bool) else ""))
        raise model.WorkflowError(f"Policy override {where} must be {want} (got {value!r})")


def effective_policy(base, overrides):
    """base policy with overrides deep-merged on top. Unknown keys and wrong-typed values are refused so a typo cannot silently change nothing."""
    out = copy.deepcopy(base)
    if overrides is None:
        return out
    if not isinstance(overrides, dict):
        raise model.WorkflowError("Policy overrides must be an object")

    def merge(dst, src, trail):
        for k, v in src.items():
            if k not in dst:
                raise model.WorkflowError(f"Unknown policy key {'.'.join(trail + [k])}")
            if isinstance(dst[k], dict):
                if not isinstance(v, dict):
                    raise model.WorkflowError(f"Policy override {'.'.join(trail + [k])} must be an object")
                merge(dst[k], v, trail + [k])
            else:
                _check_override(k, v, dst[k], trail)
                dst[k] = v
    merge(out, overrides, [])
    return out


def override_caveats(overrides):
    """Plain-language notes for overrides that cannot change proposals that are already computed."""
    out = []

    def walk(src, trail):
        for k, v in (src or {}).items():
            path = ".".join(trail + [k])
            if path in STORED_ONLY or k in STORED_ONLY and not trail:
                out.append(f"{path} changes {STORED_ONLY.get(path) or STORED_ONLY[k]}, which stored and live proposals already carry: run a new scan to see its effect. The simulation ignores it.")
            elif path == "eo_idle_months":
                out.append("eo_idle_months only re-tests E&O reviews that record idle months; transfers already flagged E&O keep their flag until the next scan.")
            elif isinstance(v, dict):
                walk(v, trail + [k])
    walk(overrides if isinstance(overrides, dict) else {}, [])
    return out


# ---------------------------------------------------------------------------------------------------------------------------- helpers
def _money(x):
    return f"${float(x or 0):,.2f}"


def _site(p):
    return ((p.get("from") or p.get("to") or {}).get("site"))


def _person(ctx, role, p):
    return ctx.profile.person(role, _site(p))


def _loc(side):
    side = side or {}
    return f"{side.get('plant', '?')}/{side.get('sloc', '?')}"


def _plan(action, p, policy):
    f, t, q, uom, item = p.get("from") or {}, p.get("to") or {}, p.get("qty"), p.get("uom", "EA"), p.get("item")
    mg = p.get("merge") or {}
    if action == "sap_311":
        return [f"Post 311 for {q:g} {uom} {item}: {_loc(f)} -> {t.get('sloc', '?')} (CSRF flow, XBLNR idempotency key)"]
    if action == "sap_sto":
        steps = [f"Create STO (PO type UB) {f.get('plant')} -> {t.get('plant')} for {q:g} {uom} {item}"]
        if policy.get("sto_mode") == "one_step":
            return steps + ["Post one-step transfer 647 against the PO"]
        return steps + ["Create the outbound delivery", "Post goods issue 641 (stock in transit)", f"Post goods receipt 101 into {_loc(t)}"]
    if action == "sap_309":
        return [f"Post 309 for {l['qty']:g} {l['from_item']} -> {l['to_item']} in {l['plant']}/{l['sloc']}" for l in mg.get("lines", [])] or ["No stock to move"]
    if action == "sap_pr":
        return [f"Create purchase requisition for {q:g} {uom} {item} at {_loc(t)}"]
    if action == "maximo_transfer":
        return [f"INVUSE TRANSFER {f.get('storeroom')} -> {t.get('storeroom')}: {q:g} x {item}, status ENTERED then COMPLETE"]
    if action == "maximo_adjust":
        return [f"Adjust {l['storeroom']}: -{l['qty']:g} {l['from_item']}, +{l['qty']:g} {l['to_item']}" for l in mg.get("lines", [])] or ["No balance to adjust"]
    if action == "maximo_item_status":
        return [f"Item {i} ACTIVE -> PENDOBS" for i in mg.get("retire", [])] or ["No item to retire"]
    return []


def _posted(p, action):
    """(posted, reversed): the documents the executor posted for this action, deduplicated. When the run was unwound, they were reversed, not posted."""
    codes = set(catalog.ACTIONS[action]["steps"])
    docs, seen = [], set()
    for st in (p.get("execution") or {}).get("steps", []):
        if st.get("step") in codes and st.get("status") == "ok" and st.get("doc"):
            d = {"system": st["system"], "type": st["doc"]["type"], "number": str(st["doc"]["number"])}
            if (d["system"], d["number"]) not in seen:
                seen.add((d["system"], d["number"]))
                docs.append(d)
    return ([], docs) if (p.get("execution") or {}).get("status") == "compensated" else (docs, [])


def _draft(template, p, ctx):
    f, t = p.get("from") or {}, p.get("to") or {}
    item, q = p.get("item"), p.get("qty") or 0
    body = {"transfer_completed": f"{q:g} x {item} moved {f.get('storeroom')} -> {t.get('storeroom')}. SAP and Maximo balances reconciled.",
            "approval_rejected": f"The proposal for {q:g} x {item} was declined. Nothing was posted.",
            "execution_failed": f"A leg of the {item} proposal failed. Completed legs were reversed in reverse order; check the audit trail.",
            "requisition_raised": f"A purchase requisition for {q:g} x {item} was created in SAP for {_loc(t)}.",
            "merge_completed": f"Duplicate items were merged onto {(p.get('merge') or {}).get('survivor')}.",
            "drift_blocked": f"SAP and Maximo disagree about {item} at {t.get('storeroom')}. No movement is proposed until they agree.",
            "recount_request": f"Please recount {item} at {t.get('storeroom')} and post the correction before the next scan.",
            "rebook_completed": f"The put-away 311 for {q:g} x {item} is posted ({_loc(p.get('from'))} -> {t.get('sloc')}). Please relabel the bin.",
            "eo_review": f"{q:g} x {item} has been idle with no demand elsewhere: redistribute or dispose, do not rebuy."}[template]
    return f"[{p.get('id')}] {catalog.NOTIFY_TEMPLATES[template]}: {item}", [body, "Draft only. The agent never sends."]


# ---------------------------------------------------------------------------------------------------------------------------- node evaluators
# each returns (condition taken or None to stop, evidence dict, one-line summary)
def _trigger(n, p, ctx, st):
    kind, wo = n["kind"], (p.get("risk") or {}).get("wonum")
    ev = {"kind": kind, "fires": _fires(n, p), "fired": st["fired"], **({"wonum": wo} if wo else {})}
    return "always", ev, {"scan_schedule": "Scheduled scan", "manual": "Manual scan", "work_order_created": f"Work order {wo} created",
                          "transfer_completed": f"Transfer {p.get('parent')} completed"}[kind] + " starts the workflow"


def _detect(n, p, ctx, st):
    ev_all, pol, rule = p.get("evidence") or {}, ctx.policy, n["rule"]
    if rule == "shortage_net_of_reservations":
        to = ev_all.get("to") or {}
        avail, ss = to.get("available"), to.get("sstock")
        hit = bool(ev_all.get("trigger")) or (avail is not None and ss is not None and avail < ss)
        ev = {k: to.get(k) for k in ("storeroom", "curbal", "reserved", "available", "in_transit", "sstock", "minlevel")} | {"trigger": ev_all.get("trigger")}
        return ("match" if hit else "no_match"), (ev if to else {"found": False}), (
            f"{to.get('storeroom')}: on hand {to.get('curbal'):g}, reserved {to.get('reserved'):g}, available {avail:g} against safety stock {ss:g}" if hit and to
            else "No shortage after reservations")
    if rule == "eo_idle":
        eo, limit = ev_all.get("eo"), n.get("min_idle_months", pol["eo_idle_months"])
        hit = (eo["idle_months"] >= limit) if eo and eo.get("idle_months") is not None else "EXCESS_OBSOLETE" in (p.get("flags") or [])
        ev = {"idle_months": (eo or {}).get("idle_months"), "policy_months": limit, "flagged": "EXCESS_OBSOLETE" in (p.get("flags") or []), "on_hand": (eo or {}).get("on_hand")}
        return ("match" if hit else "no_match"), ev, (f"Idle {ev['idle_months']:g} months against the {limit}-month policy" if ev["idle_months"] is not None else "Source stock is flagged E&O")
    if rule == "duplicate_cluster":
        dup = ev_all.get("duplicate") or {}
        conf, need = dup.get("confidence"), n.get("min_confidence", (pol.get("harmonize") or {}).get("merge_min", 0.9))
        hit = p.get("type") == "duplicate_item" and conf is not None and conf >= need
        return ("match" if hit else "no_match"), {"cluster": dup.get("cluster"), "confidence": conf, "merge_min": need, "survivor": (p.get("merge") or {}).get("survivor")}, \
            (f"Cluster {dup.get('cluster')} confidence {conf:g} meets the {need:g} merge threshold" if hit else "No duplicate cluster above the merge threshold")
    if rule == "rebook_needed":
        hit = p.get("type") == "rebook" and bool(p.get("actionable"))
        return ("match" if hit else "no_match"), {"parent": p.get("parent"), "from": _loc(p.get("from")), "to": _loc(p.get("to")), "actionable": bool(p.get("actionable"))}, \
            ("The destination plant keeps this material in another storage location: put-away 311 proposed" if hit else "No put-away location in the destination plant: nothing to rebook")
    d, tol = ev_all.get("drift"), pol.get("reconcile_tolerance", 0)
    hit = (abs(d["delta"]) > tol) if d else "DRIFT" in (p.get("flags") or [])
    return ("match" if hit else "no_match"), {"maximo": (d or {}).get("maximo"), "sap": (d or {}).get("sap"), "delta": (d or {}).get("delta"), "tolerance": tol}, \
        (f"Maximo {d['maximo']:g} vs SAP {d['sap']:g}, off by {d['delta']:+g}" if d else "No drift")


def _gate(n, p, ctx, st):
    pol, kind = ctx.policy, n["kind"]
    if kind == "value_threshold":
        limit = n.get("threshold", pol["approval_value_threshold"])
        ok = float(p.get("value") or 0) <= limit
        return ("pass" if ok else "fail"), {"value": p.get("value"), "threshold": limit}, f"{_money(p.get('value'))} is {'within' if ok else 'above'} the {_money(limit)} approval threshold"
    if kind == "criticality":
        levels = n.get("levels", pol["always_approve_criticality"])
        ok = p.get("criticality") not in levels
        return ("pass" if ok else "fail"), {"criticality": p.get("criticality"), "always_approve": levels}, \
            f"Criticality {p.get('criticality')} {'is not' if ok else 'is'} in the always-approve list ({', '.join(levels)})"
    if kind == "auto_approve":
        g = govern(p, pol)
        ap = pol["auto_approve"]
        return ("pass" if g["auto_approvable"] else "fail"), {"auto_approvable": g["auto_approvable"], "reasons": g["reasons"], "rule": {k: ap[k] for k in ("enabled", "criticality", "max_value", "types", "scopes")}}, \
            ("Meets the auto-approve rule" if g["auto_approvable"] else g["reasons"][0])
    if kind == "requisition_policy":
        ok = not pol.get("requisition_requires_approval", True)
        return ("pass" if ok else "fail"), {"requisition_requires_approval": pol.get("requisition_requires_approval", True)}, \
            "Policy lets a purchase proceed without approval" if ok else "A purchase commits money: policy requires approval"
    if kind == "scope":
        ok = p.get("scope") == n["scope"]
        return ("pass" if ok else "fail"), {"scope": p.get("scope"), "expected": n["scope"]}, f"Scope is {p.get('scope')}" + ("" if ok else f", not {n['scope']}")
    if kind == "flag":
        ok = n["flag"] in (p.get("flags") or [])
        return ("pass" if ok else "fail"), {"flag": n["flag"], "flags": p.get("flags") or []}, f"Flag {n['flag']} is {'present' if ok else 'absent'}"
    ok = bool(p.get("actionable"))
    return ("pass" if ok else "fail"), {"actionable": ok}, "A write is proposed" if ok else "Nothing to move or buy: informational only"


def _approval(n, p, ctx, st):
    decisions = p.get("decisions") or []
    last = decisions[-1]["decision"] if decisions else None
    who = _person(ctx, n["role"], p)
    ev = {"role": n["role"], "title": who["title"] if who else None, "person": who["name"] if who else None, "email": ctx.profile.email(who) if who else None,
          "sla_hours": n["sla_hours"], "assumed": ctx.approvals, "recorded_decision": last}
    if n["role"] not in st["approvers"]:
        st["approvers"].append(n["role"])
    name = f"{ev['person']} ({ev['title']})" if who else n["role"]
    if ctx.approvals == "recorded":
        if last is None:
            return None, ev, f"Waits for {name}, SLA {n['sla_hours']:g} h: no decision recorded yet"
        cond = "approved" if last == "approve" else "rejected"
        return cond, ev, f"{name} recorded: {last}"
    cond = "approved" if ctx.approvals == "approve" else "rejected"
    return cond, ev, f"Routed to {name}, SLA {n['sla_hours']:g} h; assumed {cond}"


def _action(n, p, ctx, st):
    a = catalog.ACTIONS[n["action"]]
    applicable = p.get("type") in a["types"]
    fail = n["id"] in ctx.fail_nodes or not applicable
    ev = {"action": n["action"], "system": a["system"], "title": a["title"], "applicable": applicable, "plan": _plan(n["action"], p, ctx.policy),
          "writes_performed": False, "simulated_outcome": "failure" if fail else "success"}
    ev["posted_documents"], ev["reversed_documents"] = _posted(p, n["action"])
    st["attempted"].add(n["id"])
    st["attempted_order"].append(n["id"])
    if fail:
        why = "does not apply to a " + str(p.get("type")) if not applicable else "failure injected for this simulation"
        return "failure", ev, f"{a['system']} {a['title']} {why}"
    st["writes"].append(n["id"])
    return "success", ev, f"Would run: {ev['plan'][0]}" + (f" (+{len(ev['plan']) - 1} more)" if len(ev["plan"]) > 1 else "")


def _reconcile(n, p, ctx, st):
    f, t, q = p.get("from") or {}, p.get("to") or {}, p.get("qty") or 0
    evid = p.get("evidence") or {}
    checks = []
    if p.get("type") == "transfer":
        for system in n["systems"]:
            key = "curbal" if system == "MAXIMO" else "sap_qty"
            fb, tb = (evid.get("from") or {}).get(key), (evid.get("to") or {}).get(key)
            checks.append({"system": system, "what": f"{f.get('storeroom')} falls and {t.get('storeroom')} rises by {q:g}", "before": [fb, tb],
                           "expected_after": [None if fb is None else fb - q, None if tb is None else tb + q]})
    else:
        checks = [{"system": s, "what": "documents and balances agree with the plan"} for s in n["systems"]]
    bad = n["id"] in ctx.fail_nodes
    if bad:
        st["failed"] = True
    return ("mismatch" if bad else "match"), {"systems": n["systems"], "checks": checks, "tolerance": n.get("tolerance", 0)}, \
        ("Balances do not match after the writes (injected): unwind" if bad else f"{' and '.join(n['systems'])} would agree after the writes")


def _compensation(n, p, ctx, st):
    target = ctx.nodes[n["compensates"]]
    a = catalog.ACTIONS[target["action"]]
    completed, attempted = n["compensates"] in st["writes"], n["compensates"] in st["attempted"]
    st["compensated"].append(n["id"])
    ev = {"compensates": n["compensates"], "action": target["action"], "reversal": a["reversal"], "mode": n["mode"], "automatic": n["mode"] == "automatic",
          "executed": completed, "partial": attempted and not completed}
    return "always", ev, (f"Reverses {a['title']}: {a['reversal']}" + ("" if n["mode"] == "automatic" else " (manual)") + ("" if completed else " (only what the failed leg had already posted)"))


def _notify(n, p, ctx, st):
    who = _person(ctx, n["to_role"], p)
    subject, body = _draft(n["template"], p, ctx)
    return "always", {"template": n["template"], "to_role": n["to_role"], "to": ctx.profile.email(who) if who else None, "person": who["name"] if who else None,
                      "subject": subject, "body": body, "sent": False, "status": catalog.NOTIFY_STATUS[n["template"]]}, f"Draft to {who['name'] if who else n['to_role']}: {catalog.NOTIFY_TEMPLATES[n['template']]}"


_EVAL = {"trigger": _trigger, "detect": _detect, "gate": _gate, "approval": _approval, "action": _action, "reconcile": _reconcile, "compensation": _compensation, "notify": _notify}


# ---------------------------------------------------------------------------------------------------------------------------- walk
class Context:
    def __init__(self, workflow, policy, profile, approvals, fail_nodes):
        self.policy, self.profile, self.approvals, self.fail_nodes = policy, profile, approvals, set(fail_nodes or ())
        self.nodes = {n["id"]: n for n in workflow["nodes"]}


def _fires(n, p):
    if n["kind"] == "work_order_created":
        return bool((p.get("risk") or {}).get("wonum"))
    if n["kind"] == "transfer_completed":
        return p.get("type") == "rebook" or bool(p.get("parent"))
    return True


def run_proposal(workflow, p, policy, profile, approvals="approve", fail_nodes=()):
    if approvals not in APPROVAL_MODES:
        raise model.WorkflowError(f"approvals must be one of {', '.join(APPROVAL_MODES)}")
    ctx = Context(workflow, policy, profile, approvals, fail_nodes)
    out = {}
    for e in workflow["edges"]:
        out.setdefault(e["from"], []).append((e["to"], e["condition"]))
    triggers = [n for n in workflow["nodes"] if n["type"] == "trigger"]
    st = {"fired": [t["id"] for t in triggers if _fires(t, p)], "approvers": [], "attempted": set(), "attempted_order": [], "writes": [], "failed": False, "compensated": []}
    steps, path, visits, state = [], [], Counter(), {"awaiting": False, "rejected": False, "loop": False}
    cur = st["fired"][0] if st["fired"] else None
    while cur:
        visits[cur] += 1
        if visits[cur] > VISIT_LIMIT or len(steps) >= MAX_STEPS:
            state["loop"] = True
            break
        n = ctx.nodes[cur]
        cond, ev, summary = _EVAL[n["type"]](n, p, ctx, st)
        steps.append({"node": cur, "type": n["type"], "label": n.get("label", cur), "condition": cond, "evidence": ev, "summary": summary})
        path.append(cur)
        if n["type"] == "action" and cond == "failure":
            st["failed"] = True
        if cond is None:
            state["awaiting"] = True
            break
        if n["type"] == "approval" and cond == "rejected":
            state["rejected"] = True
        cur = next((to for to, c in out.get(cur, []) if c == cond and not (ctx.nodes[to]["type"] == "compensation" and ctx.nodes[to]["compensates"] not in st["attempted"])), None)
    unreversed = []
    if not st["fired"]:
        result = "not_triggered"
    elif state["loop"]:
        result = "loop_guard"
    elif state["awaiting"]:
        result = "awaiting_approval"
    elif st["failed"]:
        reversed_ = {ctx.nodes[c]["compensates"] for c in st["compensated"]}
        unreversed = [a for a in st["attempted_order"] if a not in reversed_]
        manual = any(ctx.nodes[c]["mode"] == "manual" for c in st["compensated"])
        result = "rollback_incomplete" if unreversed else "manual_cleanup" if manual else "rolled_back"
    elif state["rejected"]:
        result = "rejected"
    elif st["writes"]:
        result = "executed_auto" if not st["approvers"] else "executed_after_approval"
    else:
        result = "no_write"
    return {"proposal": p.get("id"), "item": p.get("item"), "description": p.get("description"), "type": p.get("type"), "scope": p.get("scope"), "criticality": p.get("criticality"),
            "value": p.get("value"), "status": p.get("status"), "workflow": workflow["id"], "path": path,
            "edges": [[a, b] for a, b in zip(path, path[1:])], "steps": steps,
            "outcome": {"result": result, "label": RESULT_LABELS[result], "mode": "simulation", "approvers": st["approvers"], "writes": st["writes"], "unreversed": unreversed,
                        "terminal": path[-1] if path else None}}


def simulate(workflows, proposals, policy, profile, approvals="approve", fail_nodes=()):
    flows = model.order(workflows)
    results, unrouted = [], []
    for p in proposals:
        wf = model.route(flows, p)
        if wf is None:
            unrouted.append({"proposal": p.get("id"), "type": p.get("type"), "scope": p.get("scope"), "item": p.get("item"),
                             "reason": f"No workflow applies to type {p.get('type')}" + (f", scope {p.get('scope')}" if p.get("scope") else "")})
            continue
        results.append(run_proposal(wf, p, policy, profile, approvals, fail_nodes))
    return {"results": results, "unrouted": unrouted,
            "summary": {"total": len(proposals), "routed": len(results), "unrouted": len(unrouted), "by_result": dict(Counter(r["outcome"]["result"] for r in results))}}


# ---------------------------------------------------------------------------------------------------------------------------- replay
def _outcome(result):
    if result is None:
        return {"workflow": None, "result": "unrouted", "label": "No workflow applies", "mode": "simulation", "approvers": [], "writes": [], "unreversed": [], "terminal": None, "path": []}
    return {"workflow": result["workflow"], **result["outcome"], "path": result["path"]}


def _diff(before, after):
    """Material fields decide whether the outcome changed; a different path with the same outcome is reported separately."""
    changes = [{"field": f, "before": before[f], "after": after[f]} for f in ("workflow", "result", "approvers", "writes", "terminal") if before[f] != after[f]]
    material = bool(changes)
    if before["path"] != after["path"]:
        changes.append({"field": "path", "before": before["path"], "after": after["path"],
                        "removed": [n for n in before["path"] if n not in after["path"]], "added": [n for n in after["path"] if n not in before["path"]]})
    return material, changes


def replay(workflows, edited, proposals, policy, overrides, profile, approvals="approve"):
    """Runs every proposal through the saved library and policy, and through the library with `edited` replacing the workflow of the same id
    (or added to it) and the policy with `overrides` merged on top. Returns one row per proposal with before, after and the field-level changes."""
    candidate_policy = effective_policy(policy, overrides)
    library = model.order(workflows)
    candidate = library
    if edited is not None:
        checked = validator.validate(edited, {p["role"] for p in profile.people})
        if not checked["valid"]:
            raise model.WorkflowError("The edited workflow has errors: " + "; ".join(f"{e['code']} ({e.get('node')})" for e in checked["errors"]))
        candidate = model.order([w for w in library if w["id"] != edited["id"]] + [edited])
    rows, tallies = [], Counter()
    for p in proposals:
        a, b = model.route(library, p), model.route(candidate, p)
        before = _outcome(run_proposal(a, p, policy, profile, approvals) if a else None)
        after = _outcome(run_proposal(b, p, candidate_policy, profile, approvals) if b else None)
        material, changes = _diff(before, after)
        rows.append({"proposal": p.get("id"), "item": p.get("item"), "type": p.get("type"), "scope": p.get("scope"), "criticality": p.get("criticality"), "value": p.get("value"),
                     "before": before, "after": after, "changed": bool(changes), "material": material, "changes": changes,
                     "recorded": {"status": p.get("status"), "decisions": [{"who": d.get("who"), "decision": d.get("decision")} for d in p.get("decisions") or []]}})
        tallies["unrouted" if a is None and b is None else "changed" if material else "path_only" if changes else "unchanged"] += 1
    return {"rows": rows, "policy_overrides": overrides or {},
            "summary": {"total": len(rows), "changed": tallies["changed"], "path_only": tallies["path_only"], "unchanged": tallies["unchanged"], "unrouted": tallies["unrouted"],
                        "before": dict(Counter(r["before"]["result"] for r in rows)), "after": dict(Counter(r["after"]["result"] for r in rows))}}
