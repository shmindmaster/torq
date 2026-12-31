"""Job view for one proposal: every real step with its owner type, state, and recorded audit time and person.

Pure, read-only function over already-recorded data (proposal dict, audit rows, optional policy and profile).
Never writes to SAP, Maximo, or disk, never bypasses approval, and never invents a technician action.

A step is "done" or "undone" only when the record proves that exact thing. Anything Torq does not record (the storeroom
pick when no storeroom lead ran the transfer, purchasing, the technician's issue and fit) is shown as waiting and not
recorded in Torq."""

from .compensation import UNDO, outcome

AGENT = "torq_agent"
PLANNER = "planner"
STOREROOM = "storeroom"
PURCHASING = "purchasing"
TECHNICIAN = "technician"

OWNER_LABELS = {
    AGENT: "Torq agent",
    PLANNER: "Planner",
    STOREROOM: "Storeroom",
    PURCHASING: "Purchasing",
    TECHNICIAN: "Technician",
}

STATE_LABELS = {
    "done": "Done",
    "now": "Now",
    "waiting": "Waiting",
    "failed": "Failed",
    "undone": "Undone",
    "left_open": "Left open",
}

TECH_WAITING_DETAIL = "Waiting on technician, not recorded in Torq."
STOREROOM_WAITING_DETAIL = "Waiting on storeroom, pick not recorded in Torq."
PURCHASING_WAITING_DETAIL = "Waiting on purchasing, purchase order and goods receipt not recorded in Torq."

STEP_TITLES = {
    "PRECHECK": "Pre-check live balances",
    "SAP_PO_CREATE": "SAP: Create stock transport order (UB)",
    "SAP_DELIVERY": "SAP: Create outbound delivery",
    "SAP_GI_641": "SAP: Post goods issue 641",
    "SAP_GR_101": "SAP: Post goods receipt 101",
    "SAP_647": "SAP: Post one-step transfer 647",
    "SAP_311": "SAP: Post storage-location transfer 311",
    "SAP_PR_CREATE": "SAP: Create purchase requisition",
    "SAP_309": "SAP: Post material-to-material transfer 309",
    "SAP_561": "SAP: Post initial entry 561",
    "SAP_562": "SAP: Post initial entry reversal 562",
    "MX_INVUSE_CREATE": "Maximo: Create INVUSE transfer",
    "MX_INVUSE_COMPLETE": "Maximo: Complete INVUSE transfer",
    "MX_ADJUST": "Maximo: Adjust inventory balances",
    "MX_ITEM_PENDOBS": "Maximo: Set duplicate item to PENDOBS",
    "RECONCILE": "Reconcile SAP and Maximo balances",
}

# The reconcile step checks different things per proposal type (agent/executor.py); the title says which.
RECONCILE_TITLES = {
    "requisition": "Check SAP returned a requisition number",
    "rebook": "Reconcile SAP balances",
}

DRY_RUN_MAP = {
    "SAP_PO_CREATE": ("SAP_PO_TESTRUN",),
    "SAP_DELIVERY": ("SAP_PLAN",),
    "SAP_647": ("SAP_PLAN",),
    "SAP_311": ("SAP_311_PLAN", "SAP_311_TESTRUN"),
    "SAP_PR_CREATE": ("SAP_PR_PLAN",),
    "SAP_309": ("SAP_309_PLAN", "SAP_309_TESTRUN"),
    "SAP_561": ("SAP_561_PLAN", "SAP_561_TESTRUN"),
    "SAP_562": ("SAP_562_PLAN", "SAP_562_TESTRUN"),
    "MX_INVUSE_CREATE": ("MX_PLAN",),
    "MX_ADJUST": ("MX_MERGE_PLAN",),
}

DETECT_TITLES = {
    "transfer": "Detect spare-parts shortage",
    "requisition": "Detect spare-parts shortage",
    "covered_by_in_transit": "Detect shortage covered in transit",
    "duplicate_item": "Detect duplicate item masters",
    "reconciliation_drift": "Detect SAP and Maximo balance drift",
    "eo_review": "Detect excess or idle stock",
    "rebook": "Detect receiving put-away need",
}

PROPOSE_TITLES = {
    "transfer": "Propose stock transfer",
    "requisition": "Propose purchase requisition",
    "duplicate_item": "Propose duplicate merge",
    "reconciliation_drift": "Propose balance adjustment",
    "rebook": "Propose storage-location rebook",
    "eo_review": "Record E&O review note",
    "covered_by_in_transit": "Record in-transit coverage note",
}

PHYSICAL_TYPES = ("transfer", "requisition", "rebook")
# After these outcomes no part is coming, so there is no purchasing or technician step.
NO_PART_STATUSES = ("rejected", "failed", "compensated")


def _person_by_name(profile, name):
    return profile.who(name) if profile and name else None


def _person_by_role(profile, role, site=None):
    return profile.person(role, site) if profile and role else None


def _plant_name(profile, plant):
    if not plant:
        return ""
    return profile.plant_name(plant) if profile else str(plant)


def _is_policy(actor):
    return str(actor or "").startswith("policy:")


def _owner_for_role(role_id, actor=None, role_title=None):
    if _is_policy(actor):
        return AGENT
    if role_id == "storeroom_lead" or (role_title and "storeroom" in str(role_title).lower()):
        return STOREROOM
    title_l = str(role_title or "").lower()
    if role_id == "buyer" or "buyer" in title_l or "purchasing" in title_l:
        return PURCHASING
    return PLANNER


def _audit_info(ev, profile=None):
    """Return (ts, person, role) strictly from an audit record, or (None, None, None) when absent."""
    if not ev:
        return None, None, None
    ts = ev.get("ts")
    person = ev.get("actor")
    role = ev.get("role")
    if not role and person:
        rec = _person_by_name(profile, person)
        role = rec.get("title") if rec else None
    return ts, person, role


def _step_dict(n, step_id, phase, title, owner_type, state, *, ts=None, person=None, role=None,
               assigned_to=None, system=None, doc=None, detail="", recorded_in_torq=True):
    return {
        "n": n,
        "id": step_id,
        "phase": phase,
        "title": title,
        "owner_type": owner_type,
        "owner_label": OWNER_LABELS[owner_type],
        "state": state,
        "state_label": STATE_LABELS[state],
        "ts": ts,
        "person": person,
        "role": role,
        "assigned_to": assigned_to,
        "system": system,
        "doc": doc,
        "detail": detail,
        "recorded_in_torq": recorded_in_torq,
    }


def _assignee(rec):
    return {"name": rec["name"], "title": rec.get("title")} if rec and rec.get("name") else None


def _plan_steps(p, policy):
    """Ordered real execution steps for an actionable proposal, matching agent/executor.py."""
    kind = p.get("type")
    cross = p.get("scope") == "cross_plant"
    rec_codes = {s.get("step") for s in (p.get("execution") or {}).get("steps") or ()}
    one_step = (policy or {}).get("sto_mode") == "one_step" or "SAP_647" in rec_codes
    if kind == "requisition":
        codes = ["SAP_PR_CREATE", "RECONCILE"]
    elif kind == "rebook":
        codes = ["PRECHECK", "SAP_311", "RECONCILE"]
    elif kind == "reconciliation_drift":
        if "SAP_562" in rec_codes:
            mvt = "562"
        elif "SAP_561" in rec_codes:
            mvt = "561"
        else:
            delta = ((p.get("evidence") or {}).get("drift") or {}).get("delta", -1)
            mvt = "561" if float(delta) < 0 else "562"
        codes = ["PRECHECK", f"SAP_{mvt}", "RECONCILE"]
    elif kind == "duplicate_item":
        m = p.get("merge") or {}
        lines = len(m.get("lines") or [])
        retire = len(m.get("retire") or [])
        codes = ["PRECHECK"] + ["SAP_309"] * lines + ["MX_ADJUST"] * lines + ["MX_ITEM_PENDOBS"] * retire + ["RECONCILE"]
    else:  # transfer
        if cross:
            sap = ["SAP_PO_CREATE", "SAP_647"] if one_step else ["SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101"]
        else:
            sap = ["SAP_311"]
        codes = ["PRECHECK"] + sap + ["MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"]
    out = []
    for c in codes:
        sys_name = "AGENT" if c in ("PRECHECK", "RECONCILE") else ("MAXIMO" if c.startswith("MX_") else "SAP")
        title = RECONCILE_TITLES.get(kind, STEP_TITLES[c]) if c == "RECONCILE" else STEP_TITLES.get(c, c)
        out.append((c, title, sys_name))
    return out


def _doc_label(doc):
    if not isinstance(doc, dict):
        return ""
    bits = [str(doc.get("type") or "").strip(), str(doc.get("number") or "").strip()]
    return " ".join(b for b in bits if b)


def _mismatch_summary(rec):
    """The failed reconcile checks, or "" when none are recorded."""
    if not isinstance(rec, dict):
        return ""
    bad = [c for c in rec.get("checks") or [] if isinstance(c, dict) and not c.get("ok")]
    return "; ".join(f"{c.get('name') or 'check'}: expected {c.get('expected')}, actual {c.get('actual')}" for c in bad[:3])


def _pr_number(ex_steps):
    rec = next((s for s in ex_steps if s.get("step") == "SAP_PR_CREATE" and s.get("status") == "ok"), None)
    return str(((rec or {}).get("doc") or {}).get("number") or "") or None


def _reconcile_done_detail(kind, rec, reconcile, ex_steps):
    """State only the check the executor really made for this proposal type (agent/executor.py)."""
    if kind == "requisition":
        num = _pr_number(ex_steps)
        return (f"Only check made: SAP returned purchase requisition {num}." if num else "Only check made: SAP returned a requisition number.") \
            + " No stock has moved and Maximo was not compared."
    if kind == "rebook":
        return "Only SAP balances were compared (both storage locations); Maximo was not compared."
    if rec.get("detail"):
        return rec["detail"]
    names = [str(c.get("name")) for c in (reconcile or {}).get("checks") or [] if isinstance(c, dict) and c.get("ok") and c.get("name")]
    return ("Checked: " + "; ".join(names) + ".") if names else ""


def _detect_detail(p):
    reasons = p.get("reasons") or []
    if reasons:
        return str(reasons[0])
    return str(p.get("summary") or "")


def _govern_detail(p):
    reasons = (p.get("approval") or {}).get("reasons") or []
    if reasons:
        return str(reasons[0])
    if p.get("actionable") is False:
        return "Informational: no write proposed."
    return "Policy rules checked."


def _match_audit_step(step_rec, audit_step_by_n, audit_step_by_code):
    if not step_rec:
        return None
    n = step_rec.get("n")
    if n is not None and n in audit_step_by_n:
        return audit_step_by_n[n]
    code = step_rec.get("step")
    if code and audit_step_by_code.get(code):
        return audit_step_by_code[code].pop(0)
    return None


def _turn(line, owner_type=None, person=None, role=None, step_id=None, recorded_in_torq=True):
    return {
        "line": line,
        "owner_type": owner_type,
        "owner_label": OWNER_LABELS[owner_type] if owner_type else None,
        "person": person,
        "role": role,
        "step_id": step_id,
        "recorded_in_torq": recorded_in_torq,
    }


def _open_note(c):
    """What one recorded reversal left open, in the executor's own words, or None when it worked."""
    name = c.get("action") or _doc_label(c.get("doc")) or STEP_TITLES.get(c.get("step"), str(c.get("step")))
    result = outcome(c.get("status"), c.get("doc"))
    return f"this failed: {name}" if result == "unwind_failed" else name if result == "left_open" else None


def _earlier_open_items(prop_events, has_current_run):
    """What earlier live runs left open in SAP or Maximo, read from their audit rows.

    The proposal keeps only its latest run, so a dry run or a retry would otherwise hide a document that is still open."""
    runs = []
    for r in prop_events:
        if r.get("event") == "execution_started":
            runs.append([r])
        elif runs and r.get("event") in ("step", "execution_finished"):
            runs[-1].append(r)
    if has_current_run and runs:
        runs.pop()  # the latest run is in the proposal itself
    items = []
    for run in runs:
        if run[0].get("dry_run") is not False:
            continue
        rows = [r for r in run if r.get("event") == "step"]
        failed_at = next((i for i, r in enumerate(rows) if r.get("step") == "FAILED"), len(rows))
        posted = [r for r in rows[:failed_at] if r.get("status") == "ok" and (r.get("step") in UNDO or r.get("step") in ("MX_REUSE", "SAP_PR_CREATE"))]
        reversals = rows[failed_at + 1:]
        items += [note for note in map(_open_note, reversals) if note]
        if any(r.get("event") == "execution_finished" for r in run):
            continue
        for r in reversed(posted):  # the run was cut off: whatever has no recorded reversal is still open
            code = "MX_INVUSE_CREATE" if r.get("step") == "MX_REUSE" else r.get("step")
            hits = [c for c in reversals if c.get("step") in UNDO.get(code, ())][:2 if code == "MX_ADJUST" else 1]
            # One reversed transfer covers both the create and the complete step.
            reversals = [c for c in reversals if not any(c is h for h in hits) or c.get("step") == "MX_REVERSE_TRANSFER"]
            if len(hits) < (2 if code == "MX_ADJUST" else 1):
                items.append(f"{_doc_label(r.get('doc')) or r.get('action') or code} is still open")
    return list(dict.fromkeys(items))


def _build_turn(p, steps, profile, ctx):
    """One line saying whose turn it is now, plus anything an earlier live run left open."""
    turn = _current_turn(p, steps, profile, ctx)
    if p.get("status") == "rejected" or p.get("actionable") is False:
        return turn  # a rejection already names every open item
    left = list(ctx["earlier_open"])
    if turn["step_id"] and any(s["id"] == turn["step_id"] and s["state"] == "now" for s in steps):
        left += ctx["open_items"]  # approved again: the recorded run is an earlier one too
    left = [item for item in left if item not in turn["line"]]
    if left:
        turn["line"] += f" Still to clean up from an earlier live run: {'; '.join(dict.fromkeys(left))}. Torq does not record that cleanup."
    return turn


def _mismatch_line(kind):
    """Name only the check the executor makes for this proposal type."""
    return {"rebook": "SAP balances do not match", "requisition": "SAP returned no requisition number"}.get(kind, "SAP and Maximo reconcile mismatch")


def _mismatch_detail(kind):
    return "SAP returned no requisition number." if kind == "requisition" else \
        "SAP balances disagree after posting." if kind == "rebook" else "Balances disagree after posting."


def _current_turn(p, steps, profile, ctx):
    """Whose turn it is from the latest run. ctx holds what build() found in the record."""
    status = p.get("status")
    ex = p.get("execution") or {}
    if p.get("actionable") is False:
        return _turn("No action required in Torq: informational proposal (no write proposed).")

    planner = ctx["approver_assigned"] or {}
    open_items = ctx["open_items"]
    cleanup = f" Manual cleanup needed: {'; '.join(open_items)}." if open_items else ""

    def planner_turn(line, step_id):
        return _turn(line, PLANNER, planner.get("name"), planner.get("title"), step_id)

    if status == "rejected":
        open_items = list(dict.fromkeys(ctx["earlier_open"] + open_items))
        cleanup = f" Manual cleanup needed: {'; '.join(open_items)}." if open_items else ""
        who, role = ctx["decision_person"], ctx["decision_role"]
        who_txt = (f" by {who}" + (f" ({role})" if role else "")) if who else ""
        if open_items or ctx["comp_failed"]:
            if not open_items:
                cleanup = " Manual cleanup needed: a compensation failed in SAP or Maximo."
            return planner_turn(f"Planner's turn: rejected{who_txt}, but a live posting is still open.{cleanup}",
                                next((s["id"] for s in steps if s["state"] in ("left_open", "failed") and s["id"] != "approval"), "approval"))
        return _turn(f"No one's turn: rejected{who_txt} and closed.", None, who, role, "approval")

    now_step = next((s for s in steps if s["state"] == "now"), None)
    if now_step:
        sid, otype, olabel = now_step["id"], now_step["owner_type"], now_step["owner_label"]
        ass = now_step.get("assigned_to") or {}
        aname, atitle = ass.get("name"), ass.get("title")
        who_part = (f"{aname}" + (f" ({atitle})" if atitle else "")) if aname else ""
        dry_note = " (dry run passed, nothing posted)" if status == "dry_run_done" else ""
        if sid == "approval":
            if ctx["auto_eligible"]:
                line = (f"{olabel}'s turn: eligible for policy auto-approval, which runs only when someone starts it"
                        + (f"; {who_part} can also approve or reject." if who_part else "; a named person can also approve or reject."))
            else:
                line = f"{olabel}'s turn: {who_part + ' ' if who_part else ''}to approve or reject."
        elif sid == "storeroom_release":
            plant = _plant_name(profile, (p.get("from") or {}).get("plant"))
            place = f" from {plant}" if plant else ""
            line = f"Storeroom's turn: {who_part + ' ' if who_part else ''}to confirm pick and release{place}{dry_note}."
        elif ex.get("status") == "running":
            line = (f"Torq agent's turn: dry run running {now_step['title']} (nothing posted)." if ex.get("dry_run")
                    else f"Torq agent's turn: running {now_step['title']}.")
        else:
            line = f"Torq agent's turn: approved and ready to run {now_step['title']}{dry_note}."
        return _turn(line, otype, aname, atitle, sid)

    if ex.get("status") == "running":  # every planned step is recorded, but the run has not finished
        if any(s.get("step") == "FAILED" for s in ex.get("steps") or []):
            return _turn("Torq agent's turn: a step failed; undoing what was posted.", AGENT)
        return _turn("Torq agent's turn: finishing the dry run (nothing posted)." if ex.get("dry_run") else "Torq agent's turn: finishing the run.", AGENT)

    if ctx["reconcile_failed"]:
        mismatch = _mismatch_line(p.get("type"))
        if ctx["comp_failed"] or not ctx["compensated"]:
            line = f"Planner's turn: {mismatch}; manual balance check required." + (cleanup if open_items else "")
        elif open_items:
            line = f"Planner's turn: {mismatch}; other posted legs were undone.{cleanup}"
        else:
            line = f"Planner's turn: {mismatch}; posted legs were undone. Review balances before retrying."
        return planner_turn(line, "RECONCILE")

    failed_step = next((s for s in steps if s["state"] == "failed"), None)
    what = failed_step["title"] if failed_step else "Execution"
    if status == "compensated":
        if open_items:
            line = f"Planner's turn: {what} failed; other posted legs were undone.{cleanup}"
        else:
            line = f"Planner's turn: {what} failed and posted legs were undone; review before retrying."
        return planner_turn(line, failed_step["id"] if failed_step else None)

    if status == "failed" or ex.get("status") == "failed":
        if ctx["comp_failed"]:
            line = "Planner's turn: compensation failed; manual cleanup required in SAP and Maximo." + (cleanup if open_items else "")
        elif ex.get("dry_run"):
            line = "Planner's turn: dry run failed (nothing posted); review before executing."
        else:
            line = f"Planner's turn: {what} failed before completion; review and re-scan."
        return planner_turn(line, failed_step["id"] if failed_step else None)

    if status == "executed":
        by_id = {s["id"]: s for s in steps}
        sr = by_id.get("storeroom_release")
        if sr and sr["state"] != "done":
            ass = sr.get("assigned_to") or {}
            return _turn(STOREROOM_WAITING_DETAIL, STOREROOM, ass.get("name"), ass.get("title"), "storeroom_release", False)
        buy = by_id.get("purchasing")
        if buy:
            ass = buy.get("assigned_to") or {}
            num = _pr_number((p.get("execution") or {}).get("steps") or [])
            line = (f"Waiting on purchasing: purchase requisition {num} created in SAP; purchase order and goods receipt not recorded in Torq."
                    if num else "Waiting on purchasing: purchase order and goods receipt not recorded in Torq.")
            return _turn(line, PURCHASING, ass.get("name"), ass.get("title"), "purchasing", False)
        if "physical_issue" in by_id:
            return _turn(TECH_WAITING_DETAIL, TECHNICIAN, step_id="physical_issue", recorded_in_torq=False)
        return _turn("Complete: all steps done and recorded in Torq.")

    return _turn(f"Status: {status or 'unknown'}.")


def build(proposal, audit_rows=(), policy=None, profile=None):
    """Derive the ordered job steps, owner type, state, audit time/person, and one-line turn for one proposal.

    Pure function: reads only its arguments, performs no I/O, and never invents a technician action."""
    p = proposal or {}
    pid = p.get("id")
    kind = p.get("type") or "transfer"
    status = p.get("status") or "proposed"
    actionable = p.get("actionable") is not False
    ex = p.get("execution") or {}
    ex_status = ex.get("status") or "none"
    ex_dry = ex.get("dry_run") is True
    ex_steps = list(ex.get("steps") or [])

    # Partition relevant non-http audit rows without mutating inputs.
    non_http = [r for r in (audit_rows or ()) if isinstance(r, dict) and r.get("event") != "http"]
    # If a demo_reset happened in the same append-only audit log, scope to events after the last reset.
    reset_idx = max((i for i, r in enumerate(non_http) if r.get("event") == "demo_reset"), default=-1)
    active_rows = non_http[reset_idx + 1:] if reset_idx >= 0 else non_http
    prop_events = [r for r in active_rows if r.get("proposal") == pid] if pid else list(active_rows)

    created_idx = max((i for i, r in enumerate(active_rows) if r.get("event") == "proposal_created" and (not pid or r.get("proposal") == pid)), default=None)
    created_ev = active_rows[created_idx] if created_idx is not None else None
    parent = p.get("parent") or (created_ev or {}).get("parent")
    from_exec = bool(parent or kind == "rebook")
    scan_ev = None
    if created_ev is not None and not from_exec:
        # The scan that created the proposal logs proposal_created between its scan_started and scan_completed. The audit
        # run id covers the whole process, so stop at the next scan_started rather than pick a later, unrelated scan.
        run_id = created_ev.get("run")
        same_run = lambda r: not run_id or r.get("run") == run_id  # noqa: E731
        for r in active_rows[created_idx + 1:]:
            if r.get("event") == "scan_started" and same_run(r):
                break
            if r.get("event") == "scan_completed" and same_run(r):
                scan_ev = r
                break
        if scan_ev is None:
            for r in reversed(active_rows[:created_idx]):
                if r.get("event") == "scan_completed" and same_run(r):
                    break
                if r.get("event") == "scan_started" and same_run(r):
                    scan_ev = r
                    break
    if scan_ev is None:
        scan_ev = created_ev

    decision_ev = next((r for r in reversed(prop_events) if r.get("event") == "decision"), None)
    start_idx = max((i for i, r in enumerate(prop_events) if r.get("event") == "execution_started"), default=None)
    exec_events = prop_events[start_idx:] if start_idx is not None else []
    exec_started_ev = exec_events[0] if exec_events else None
    exec_finished_ev = next((r for r in reversed(exec_events) if r.get("event") == "execution_finished"), None)
    audit_step_by_n = {}
    audit_step_by_code = {}
    for r in exec_events:
        if r.get("event") == "step":
            if r.get("n") is not None:
                audit_step_by_n[r["n"]] = r
            code = r.get("step")
            if code:
                audit_step_by_code.setdefault(code, []).append(r)

    steps = []

    def add(step_id, phase, title, owner_type, state, **kw):
        steps.append(_step_dict(len(steps) + 1, step_id, phase, title, owner_type, state, **kw))

    # 1-4: Scan (or the execution that created it), detect, propose, govern. Torq agent; done because the proposal exists.
    scan_ts, scan_person, scan_role = _audit_info(scan_ev, profile)
    cr_ts, cr_person, cr_role = _audit_info(created_ev, profile)
    as_of = p.get("as_of")
    if from_exec:
        add("scan", "analyze", "Created by transfer execution", AGENT, "done",
            ts=cr_ts, person=cr_person, role=cr_role, system="AGENT",
            detail=f"Created when {parent} was executed, not by a scan." if parent else "Created by transfer execution, not by a scan.")
    else:
        add("scan", "analyze", "Scan SAP and Maximo", AGENT, "done",
            ts=scan_ts, person=scan_person, role=scan_role, system="AGENT",
            detail=f"Read SAP and Maximo stock, reservations and work orders{f' (as of {as_of})' if as_of else ''}.")
    add("detect", "analyze", DETECT_TITLES.get(kind, "Detect parts gap"), AGENT, "done",
        ts=cr_ts, person=cr_person, role=cr_role, system="AGENT", detail=_detect_detail(p))
    add("propose", "analyze", PROPOSE_TITLES.get(kind, "Propose action"), AGENT, "done",
        ts=cr_ts, person=cr_person, role=cr_role, system="AGENT", detail=str(p.get("summary") or ""))
    add("govern", "analyze", "Check policy guardrails", AGENT, "done",
        ts=cr_ts, person=cr_person, role=cr_role, system="AGENT", detail=_govern_detail(p))

    if not actionable:
        audit_ev = prop_events[-1] if prop_events else None
        a_ts, a_person, a_role = _audit_info(audit_ev, profile)
        add("audit", "audit", "Audit record", AGENT, "done",
            ts=a_ts, person=a_person, role=a_role, system="AGENT",
            detail=f"{len(prop_events)} audit event(s) recorded." if prop_events else "No audit events recorded for this proposal.")
        return _finish(pid, status, _build_turn(p, steps, profile, {}), steps)

    # 5: Approval by a named person, or by the policy rule (shown as such, never as a human approval).
    ap = p.get("approval") or {}
    approver = ap.get("approver") or {}
    approver_assigned = _assignee(approver)
    decisions = p.get("decisions") or []
    last_dec = decisions[-1] if decisions else None
    # The audit row is preferred when it matches the latest recorded decision; otherwise the stored decision fills in.
    if decision_ev and last_dec:
        if (decision_ev.get("decision") != last_dec.get("decision")
                or (last_dec.get("who") and decision_ev.get("actor") and decision_ev.get("actor") != last_dec.get("who"))):
            decision_ev = None
    dec_ts, dec_person, dec_role = _audit_info(decision_ev, profile)
    if last_dec:
        dec_ts = dec_ts or last_dec.get("ts")
        dec_person = dec_person or last_dec.get("who")
        if not dec_role:
            rec = _person_by_name(profile, dec_person)
            dec_role = last_dec.get("role") or (rec.get("title") if rec else None)
    dec_reason = (decision_ev.get("reason") if decision_ev else None) or (last_dec.get("reason") if last_dec else "")
    auto_eligible = status == "auto_approvable" and bool(ap.get("auto_approvable"))

    def decided_owner():
        rec_p = _person_by_name(profile, dec_person)
        return _owner_for_role(rec_p.get("role") if rec_p else approver.get("role"), dec_person, dec_role)

    if status == "rejected":
        add("approval", "approve", "Policy approval" if _is_policy(dec_person) else "Human approval", decided_owner(), "failed",
            ts=dec_ts, person=dec_person, role=dec_role, detail=f"Rejected: {dec_reason}" if dec_reason else "Rejected.")
    elif status in ("proposed", "auto_approvable") and not (last_dec and last_dec.get("decision") == "approve"):
        ap_owner = _owner_for_role(approver.get("role"), role_title=approver.get("title"))
        named = (f"{approver['name']}" + (f" ({approver['title']})" if approver.get("title") else "")) if approver.get("name") else "a named person"
        if auto_eligible:
            title = "Approval: policy rule or named person"
            ap_detail = f"Eligible for policy auto-approval; nothing runs until someone starts auto-approve. {named[0].upper() + named[1:]} can also approve or reject."
        else:
            title = "Human approval"
            ap_detail = (f"Awaiting {named}" + (f": {ap['reasons'][0]}" if ap.get("reasons") else ".")) if approver.get("name") else "Awaiting named-person approval."
        add("approval", "approve", title, ap_owner, "now", assigned_to=approver_assigned, detail=ap_detail)
    elif _is_policy(dec_person):
        add("approval", "approve", "Policy approval", AGENT, "done", ts=dec_ts, person=dec_person, role=dec_role,
            detail=f"Approved by the policy auto-approve rule, not by a person: {dec_reason}" if dec_reason else "Approved by the policy auto-approve rule, not by a person.")
    else:
        add("approval", "approve", "Human approval", decided_owner(), "done", ts=dec_ts, person=dec_person, role=dec_role,
            detail=f"Approved: {dec_reason}" if dec_reason else "Approved.")

    # 6 (transfers only): Storeroom pick and release. Done only when the storeroom lead started a live run that succeeded.
    has_storeroom_release = kind == "transfer"
    from_loc = p.get("from") or {}
    sr_assigned = _assignee(_person_by_role(profile, "storeroom_lead", from_loc.get("site")))
    ex_start_ts, ex_start_person, ex_start_role = _audit_info(exec_started_ev, profile)
    starter = _person_by_name(profile, ex_start_person)
    started_by_lead = bool(starter and starter.get("role") == "storeroom_lead" and exec_started_ev and exec_started_ev.get("dry_run") is not True)
    live_run = bool(ex_steps or ex_status == "running") and not ex_dry
    run_by = f" Live run started by {ex_start_person}" + (f" ({ex_start_role})" if ex_start_role else "") if ex_start_person else " Live run started"
    if has_storeroom_release:
        sr = dict(assigned_to=sr_assigned)
        if status == "rejected":
            if live_run:
                add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                    detail=f"{STOREROOM_WAITING_DETAIL} The live run did not succeed.", recorded_in_torq=False, **sr)
            else:
                add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting", detail="Not run: proposal was rejected.", **sr)
        elif status in ("proposed", "auto_approvable"):
            plant = _plant_name(profile, from_loc.get("plant"))
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                detail=f"Waiting for approval before pick and release{f' from {plant}' if plant else ''}.", **sr)
        elif ex_status == "running" and ex_dry:
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                detail="Dry run running (nothing posted). Pick and release follows a live run.", **sr)
        elif ex_status == "running":
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                detail=f"{run_by.strip()}; done only when it succeeds." if started_by_lead else f"{STOREROOM_WAITING_DETAIL}{run_by}.",
                recorded_in_torq=started_by_lead, **sr)
        elif status in ("approved", "dry_run_done") and not (ex_dry and ex_status == "failed"):
            note = "Dry run passed (nothing posted). Ready to confirm pick and release." if status == "dry_run_done" else "Approved: ready to confirm pick and release."
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "now", detail=note, **sr)
        elif ex_dry and ex_status == "failed":
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                detail="Dry run failed before live pick and release.", **sr)
        elif status == "executed" and live_run and started_by_lead:
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "done",
                ts=ex_start_ts, person=ex_start_person, role=ex_start_role,
                detail=f"Pick and release confirmed by {ex_start_person}; the live run succeeded.")
        elif status == "executed":
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                detail=f"{STOREROOM_WAITING_DETAIL}{run_by}.", recorded_in_torq=False, **sr)
        else:  # failed or compensated live run
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                detail=f"{STOREROOM_WAITING_DETAIL} The live run did not succeed.", recorded_in_torq=False, **sr)

    # 7-9: Real execution steps (PRECHECK, SAP leg, Maximo leg, RECONCILE).
    plan = _plan_steps(p, policy)
    reconcile_rec = ex.get("reconcile") or {}
    reconcile_mismatch = reconcile_rec.get("ok") is False
    failed_idx = next((i for i, s in enumerate(ex_steps) if s.get("step") == "FAILED"), None)
    forward_recorded = ex_steps if failed_idx is None else ex_steps[:failed_idx]
    failed_rec = ex_steps[failed_idx] if failed_idx is not None else None
    comp_recorded = ex_steps[failed_idx + 1:] if failed_idx is not None else []
    comp_failed = any(s.get("status") == "failed" for s in comp_recorded)
    compensated = status == "compensated" or (bool(comp_recorded) and not comp_failed)
    # A rejection after a live run keeps every recorded posting and reversal visible.
    rejected_before_live = status == "rejected" and (ex_dry or not ex_steps)

    # Index dry-run recorded steps separately so a dry run never marks real postings done.
    dry_by_code = {s.get("step"): s for s in ex_steps} if ex_dry else {}

    # Match real forward steps against the plan (skipping live matching when only a dry run ran).
    matched_fwd = []
    if not ex_dry and forward_recorded:
        j = 0
        for s in forward_recorded:
            code = s.get("step")
            match_code = "MX_INVUSE_CREATE" if code == "MX_REUSE" else code
            k = next((idx for idx in range(j, len(plan)) if plan[idx][0] == match_code), None)
            if k is not None:
                while j < k:
                    matched_fwd.append((plan[j], None))
                    j += 1
                matched_fwd.append((plan[k], s))
                j = k + 1
            else:
                matched_fwd.append(((code, s.get("action") or STEP_TITLES.get(code, code), s.get("system") or "AGENT"), s))
        while j < len(plan):
            matched_fwd.append((plan[j], None))
            j += 1
    else:
        matched_fwd = [(item, None) for item in plan]

    # Attach compensation steps back to the forward steps they unwound (in reverse order of posting).
    comp_pool = list(comp_recorded)
    comp_by_fwd_idx = {}
    for idx in range(len(matched_fwd) - 1, -1, -1):
        (code, _title, _sys), rec = matched_fwd[idx]
        if not rec or rec.get("status") != "ok":
            continue
        wanted = UNDO.get(code, ())
        if not wanted:
            continue
        if code == "MX_ADJUST":
            # Each MX_ADJUST pushes two MX_ADJUST_BACK reversals (duplicate and survivor).
            hits = []
            for _ in range(2):
                ci = next((i for i, c in enumerate(comp_pool) if c.get("step") in wanted), None)
                if ci is not None:
                    hits.append(comp_pool.pop(ci))
            if hits:
                comp_by_fwd_idx[idx] = hits
        elif code == "MX_INVUSE_CREATE":
            # Prefer MX_INVUSE_CANCEL; if MX_INVUSE_COMPLETE succeeded and was reversed by MX_REVERSE_TRANSFER, share that reversal.
            ci = next((i for i, c in enumerate(comp_pool) if c.get("step") == "MX_INVUSE_CANCEL"), None)
            if ci is not None:
                comp_by_fwd_idx[idx] = [comp_pool.pop(ci)]
            else:
                rev = next((c for c in comp_recorded if c.get("step") == "MX_REVERSE_TRANSFER"), None)
                if rev is not None:
                    comp_by_fwd_idx[idx] = [rev]
        else:
            ci = next((i for i, c in enumerate(comp_pool) if c.get("step") in wanted), None)
            if ci is not None:
                comp_by_fwd_idx[idx] = [comp_pool.pop(ci)]

    # Determine which unrecorded planned step owns an active "now" or a failure.
    first_unrecorded_idx = next((i for i, (_item, rec) in enumerate(matched_fwd) if rec is None), None)
    already_has_failed_fwd = any(rec and rec.get("status") == "failed" for _item, rec in matched_fwd)
    if reconcile_mismatch:
        already_has_failed_fwd = True
    failed_audit = _match_audit_step(failed_rec, audit_step_by_n, audit_step_by_code) if failed_rec else None
    failed_ts, failed_person, failed_role = _audit_info(failed_audit, profile)

    non_transfer_ready_now = (
        not has_storeroom_release
        and status in ("approved", "dry_run_done")
        and ex_status != "running"
        and not (ex_dry and ex_status == "failed")
    )
    dry_running = ex_dry and ex_status == "running"
    now_assigned_in_exec = False
    # Live documents a compensation left open or failed to undo, named in the turn line. First any reversal that matches no
    # recorded step: a posting can succeed without its step being saved.
    open_items = [note for note in map(_open_note, comp_pool) if note]
    earlier_open = _earlier_open_items(prop_events, ex_status != "none")
    rejected_detail = "Not run in the latest attempt. An earlier live run left something open." if earlier_open else "Not run: proposal was rejected."

    for idx, ((code, title, sys_name), rec) in enumerate(matched_fwd):
        phase = "reconcile" if code == "RECONCILE" else ("sap" if sys_name == "SAP" else "maximo" if sys_name == "MAXIMO" else "execute")
        if rejected_before_live:
            add(code, phase, title, AGENT, "waiting", system=sys_name, detail=rejected_detail)
            continue

        if ex_dry:
            dry_match = dry_by_code.get(code)
            if dry_match is None:
                for dcode in DRY_RUN_MAP.get(code, ()):
                    if dcode in dry_by_code:
                        dry_match = dry_by_code[dcode]
                        break
            if dry_match and dry_match.get("status") == "failed":
                da = _match_audit_step(dry_match, audit_step_by_n, audit_step_by_code)
                dts, dper, drole = _audit_info(da, profile)
                add(code, phase, title, AGENT, "failed", ts=dts, person=dper, role=drole, system=sys_name,
                    detail=dry_match.get("detail") or "Dry run check failed (nothing posted).")
            elif dry_running and dry_match is None and not now_assigned_in_exec:
                now_assigned_in_exec = True
                add(code, phase, title, AGENT, "now", system=sys_name, detail="Dry run running now (nothing posted).")
            elif non_transfer_ready_now and not now_assigned_in_exec:
                now_assigned_in_exec = True
                add(code, phase, title, AGENT, "now", system=sys_name,
                    detail="Dry run validated (nothing posted); ready for live execution.")
            else:
                note = "Validated in dry run; not posted yet." if dry_match else "Waiting for live execution."
                add(code, phase, title, AGENT, "waiting", system=sys_name, detail=note)
            continue

        if rec is not None:
            sa = _match_audit_step(rec, audit_step_by_n, audit_step_by_code)
            sts, sper, srole = _audit_info(sa, profile)
            rec_st = rec.get("status")
            comps = comp_by_fwd_idx.get(idx) or []
            if code == "RECONCILE" and (rec_st == "failed" or reconcile_mismatch):
                reconcile_mismatch = True
                summary = _mismatch_summary(reconcile_rec)
                det = rec.get("detail") or _mismatch_detail(kind)
                if summary and summary not in det:
                    det = f"{det} ({summary})"
                add(code, phase, title, AGENT, "failed", ts=sts, person=sper, role=srole, system=sys_name, doc=rec.get("doc"), detail=det)
            elif rec_st == "failed":
                add(code, phase, title, AGENT, "failed", ts=sts, person=sper, role=srole, system=sys_name, doc=rec.get("doc"),
                    detail=rec.get("detail") or "Step failed.")
            elif comps:
                outcomes = [outcome(c.get("status"), c.get("doc")) for c in comps]
                last_comp = comps[-1]
                ca = _match_audit_step(last_comp, audit_step_by_n, audit_step_by_code)
                cts, cper, crole = _audit_info(ca, profile)
                orig_doc = _doc_label(rec.get("doc"))
                if "unwind_failed" in outcomes:
                    bad_c = comps[outcomes.index("unwind_failed")]
                    det = bad_c.get("detail") or f"Compensation failed for {orig_doc or title}; manual cleanup needed."
                    open_items += [note for note in map(_open_note, comps) if note]
                    add(code, phase, title, AGENT, "failed", ts=cts or sts, person=cper or sper, role=crole or srole,
                        system=sys_name, doc=rec.get("doc"), detail=det)
                elif "left_open" in outcomes:
                    note = comps[outcomes.index("left_open")].get("action") or f"{orig_doc or title} left open"
                    open_items.append(note)
                    add(code, phase, title, AGENT, "left_open", ts=cts or sts, person=cper or sper, role=crole or srole,
                        system=sys_name, doc=rec.get("doc"),
                        detail=f"Posted {orig_doc}; still open in {sys_name}: {note}." if orig_doc else f"Still open in {sys_name}: {note}.")
                else:
                    rev_docs = [_doc_label(c.get("doc")) for c in comps if c.get("doc")]
                    rev_note = "; ".join(d for d in rev_docs if d) or (last_comp.get("action") or "reversed")
                    det = f"Posted {orig_doc}, then undone ({rev_note})." if orig_doc else f"Undone ({rev_note})."
                    add(code, phase, title, AGENT, "undone", ts=cts or sts, person=cper or sper, role=crole or srole,
                        system=sys_name, doc=rec.get("doc"), detail=det)
            else:
                det = _reconcile_done_detail(kind, rec, reconcile_rec, ex_steps) if code == "RECONCILE" else (rec.get("detail") or "")
                if status == "rejected" and sys_name in ("SAP", "MAXIMO"):
                    orig_doc = _doc_label(rec.get("doc"))
                    open_items.append(f"{orig_doc or title} is still open")
                add(code, phase, title, AGENT, "done", ts=sts, person=sper, role=srole, system=sys_name, doc=rec.get("doc"), detail=det)
            continue

        # Unrecorded planned step: check failure, running, non-transfer ready, or waiting.
        if code == "RECONCILE" and reconcile_mismatch:
            summary = _mismatch_summary(reconcile_rec)
            det = f"{_mismatch_detail(kind)[:-1]} ({summary})." if summary else _mismatch_detail(kind)
            add(code, phase, title, AGENT, "failed", ts=failed_ts, person=failed_person, role=failed_role, system=sys_name, detail=det)
        elif failed_rec is not None and not already_has_failed_fwd and idx == first_unrecorded_idx:
            already_has_failed_fwd = True
            add(code, phase, title, AGENT, "failed", ts=failed_ts, person=failed_person, role=failed_role, system=sys_name,
                detail=failed_rec.get("detail") or "Execution leg failed.")
        elif ex_status == "running" and not now_assigned_in_exec and idx == first_unrecorded_idx:
            now_assigned_in_exec = True
            add(code, phase, title, AGENT, "now", system=sys_name, detail="Running now.")
        elif non_transfer_ready_now and not now_assigned_in_exec:
            now_assigned_in_exec = True
            add(code, phase, title, AGENT, "now", system=sys_name, detail="Approved: ready to execute.")
        elif failed_rec is not None or status in ("failed", "compensated"):
            add(code, phase, title, AGENT, "waiting", system=sys_name, detail="Not run: execution stopped after an earlier failure.")
        elif status == "rejected":
            add(code, phase, title, AGENT, "waiting", system=sys_name, detail=rejected_detail)
        else:
            add(code, phase, title, AGENT, "waiting", system=sys_name, detail="Waiting for earlier steps.")

    # 10: Audit record.
    terminal_exec = status in ("executed", "rejected", "compensated", "failed")
    if terminal_exec:
        fin_ev = decision_ev if status == "rejected" else (exec_finished_ev or (prop_events[-1] if prop_events else None))
        ats, aper, arole = _audit_info(fin_ev, profile)
        add("audit", "audit", "Audit record", AGENT, "done",
            ts=ats, person=aper, role=arole, system="AGENT",
            detail=f"{len(prop_events)} audit event(s) recorded (append-only)." if prop_events else "Execution state recorded.")
    else:
        last_ev = prop_events[-1] if prop_events else None
        ats, aper, arole = _audit_info(last_ev, profile)
        add("audit", "audit", "Audit record", AGENT, "waiting",
            ts=ats, person=aper, role=arole, system="AGENT",
            detail=(f"{len(prop_events)} audit event(s) recorded so far; final execution audit pending."
                    if prop_events else "Waiting for execution audit."))

    # 11-12: Purchasing (requisitions) and the technician's issue and fit. Never invented, never marked done, and left out
    # when no part is coming (rejected, failed, compensated).
    if kind in PHYSICAL_TYPES and status not in NO_PART_STATUSES:
        if kind == "requisition":
            num = _pr_number(ex_steps) if status == "executed" and not ex_dry else None
            add("purchasing", "field", "Buy and receive part", PURCHASING, "waiting",
                assigned_to=_assignee(_person_by_role(profile, "buyer", (p.get("to") or {}).get("site"))), system=None,
                detail=(f"Purchase requisition {num} created in SAP. " if num else "") + PURCHASING_WAITING_DETAIL,
                recorded_in_torq=False)
        wo = (p.get("risk") or {}).get("wonum")
        tech_title = f"Issue and fit part for {wo}" if wo else "Physical issue and fit part"
        add("physical_issue", "field", tech_title, TECHNICIAN, "waiting",
            ts=None, person=None, role=None, system=None,
            detail=TECH_WAITING_DETAIL, recorded_in_torq=False)

    ctx = {
        "approver_assigned": approver_assigned,
        "decision_person": dec_person,
        "decision_role": dec_role,
        "auto_eligible": auto_eligible,
        "reconcile_failed": reconcile_mismatch,
        "comp_failed": comp_failed,
        "compensated": compensated,
        "open_items": list(dict.fromkeys(open_items)),
        "earlier_open": earlier_open,
    }
    return _finish(pid, status, _build_turn(p, steps, profile, ctx), steps)


def _finish(pid, status, turn, steps):
    counts = {"total": len(steps)}
    for st in STATE_LABELS:
        counts[st] = sum(1 for s in steps if s["state"] == st)
    return {
        "proposal_id": pid,
        "status": status,
        "turn": turn,
        "counts": counts,
        "steps": steps,
    }
