"""Job view for one proposal: every real step with its owner type, state, and recorded audit time and person.

Pure, read-only function over already-recorded data (proposal dict, audit rows, optional policy and profile).
Never writes to SAP, Maximo, or disk, never bypasses approval, and never invents a technician action."""

AGENT = "torq_agent"
PLANNER = "planner"
STOREROOM = "storeroom"
TECHNICIAN = "technician"

OWNER_LABELS = {
    AGENT: "Torq agent",
    PLANNER: "Planner",
    STOREROOM: "Storeroom",
    TECHNICIAN: "Technician",
}

STATE_LABELS = {
    "done": "Done",
    "now": "Now",
    "waiting": "Waiting",
    "failed": "Failed",
    "undone": "Undone",
}

TECH_WAITING_DETAIL = "Waiting on technician, not recorded in Torq."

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

# Forward execution step code -> matching compensation step codes recorded by agent/executor.py.
COMP_CODES = {
    "SAP_PO_CREATE": ("SAP_PO_DELETE",),
    "SAP_DELIVERY": ("SAP_DELIVERY_NOTE",),
    "SAP_GI_641": ("SAP_REVERSE_641",),
    "SAP_GR_101": ("SAP_REVERSE_101",),
    "SAP_647": ("SAP_REVERSE_647",),
    "SAP_311": ("SAP_REVERSE_311",),
    "SAP_561": ("SAP_REVERSE_561",),
    "SAP_562": ("SAP_REVERSE_562",),
    "SAP_309": ("SAP_REVERSE_309",),
    "MX_INVUSE_CREATE": ("MX_INVUSE_CANCEL", "MX_REVERSE_TRANSFER"),
    "MX_INVUSE_COMPLETE": ("MX_REVERSE_TRANSFER",),
    "MX_ADJUST": ("MX_ADJUST_BACK",),
    "MX_ITEM_PENDOBS": ("MX_ITEM_ACTIVE",),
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


def _person_by_name(profile, name):
    if not profile or not name:
        return None
    if hasattr(profile, "who"):
        return profile.who(name)
    low = str(name).strip().lower()
    for p in (profile.get("people") or []):
        if p.get("name", "").lower() == low or p.get("id", "").lower() == low:
            return p
    return None


def _person_by_role(profile, role, site=None):
    if not profile or not role:
        return None
    if hasattr(profile, "person"):
        return profile.person(role, site)
    hits = [p for p in (profile.get("people") or []) if p.get("role") == role]
    return next((p for p in hits if site and p.get("site") == site), hits[0] if hits else None)


def _plant_name(profile, plant):
    if not plant:
        return ""
    if profile and hasattr(profile, "plant_name"):
        return profile.plant_name(plant)
    if isinstance(profile, dict):
        return ((profile.get("plants") or {}).get(str(plant)) or {}).get("name", str(plant))
    return str(plant)


def _owner_for_role(role_id, actor=None, role_title=None):
    if actor and str(actor).startswith("policy:"):
        return AGENT
    if role_id == "storeroom_lead" or (role_title and "storeroom" in str(role_title).lower()):
        return STOREROOM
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
        out.append((c, STEP_TITLES.get(c, c), sys_name))
    return out


def _doc_label(doc):
    if not isinstance(doc, dict):
        return ""
    bits = [str(doc.get("type") or "").strip(), str(doc.get("number") or "").strip()]
    return " ".join(b for b in bits if b)


def _reconcile_summary(rec):
    if not isinstance(rec, dict):
        return ""
    checks = rec.get("checks") or []
    bad = [c for c in checks if isinstance(c, dict) and not c.get("ok")]
    if bad:
        parts = [f"{c.get('name') or 'check'}: expected {c.get('expected')}, actual {c.get('actual')}" for c in bad[:3]]
        return "; ".join(parts)
    if rec.get("ok") is True:
        return "Both systems match after posting."
    return ""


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


def _build_turn(p, steps, profile, approver_assigned, decision_person, decision_role, reconcile_failed, comp_failed, compensated):
    status = p.get("status")
    actionable = p.get("actionable") is not False

    if not actionable:
        return {
            "line": "No action required in Torq: informational proposal (no write proposed).",
            "owner_type": None,
            "owner_label": None,
            "person": None,
            "role": None,
            "step_id": None,
            "recorded_in_torq": True,
        }

    if status == "rejected":
        who = decision_person or ((p.get("decisions") or [{}])[-1].get("who"))
        role = decision_role or ((p.get("decisions") or [{}])[-1].get("role"))
        who_txt = f" by {who}" + (f" ({role})" if role else "") if who else ""
        return {
            "line": f"No one's turn: rejected{who_txt} and closed.",
            "owner_type": None,
            "owner_label": None,
            "person": who,
            "role": role,
            "step_id": "approval",
            "recorded_in_torq": True,
        }

    now_step = next((s for s in steps if s["state"] == "now"), None)
    if now_step:
        sid = now_step["id"]
        otype = now_step["owner_type"]
        olabel = now_step["owner_label"]
        ass = now_step.get("assigned_to") or {}
        aname, atitle = ass.get("name"), ass.get("title")
        who_part = f"{aname}" + (f" ({atitle})" if atitle else "") if aname else ""
        if sid == "approval":
            if otype == AGENT:
                line = f"Torq agent's turn: eligible for policy auto-approval" + (f", or {who_part} can approve." if who_part else ".")
            else:
                line = f"{olabel}'s turn: {who_part + ' ' if who_part else ''}to approve or reject."
        elif sid == "storeroom_release":
            plant = _plant_name(profile, (p.get("from") or {}).get("plant"))
            place = f" from {plant}" if plant else ""
            dry_note = " (dry run passed, nothing posted)" if status == "dry_run_done" else ""
            line = f"Storeroom's turn: {who_part + ' ' if who_part else ''}to confirm pick and release{place}{dry_note}."
        elif (p.get("execution") or {}).get("status") == "running":
            line = f"Torq agent's turn: running {now_step['title']}."
        else:
            dry_note = " (dry run passed, nothing posted)" if status == "dry_run_done" else ""
            line = f"Torq agent's turn: approved and ready to run {now_step['title']}{dry_note}."
        return {
            "line": line,
            "owner_type": otype,
            "owner_label": olabel,
            "person": aname,
            "role": atitle,
            "step_id": sid,
            "recorded_in_torq": True,
        }

    if reconcile_failed:
        if comp_failed or not compensated:
            line = "Planner's turn: SAP and Maximo reconcile mismatch; manual balance check required."
        else:
            line = "Planner's turn: SAP and Maximo reconcile mismatch; posted legs were undone. Review balances before retrying."
        return {
            "line": line,
            "owner_type": PLANNER,
            "owner_label": OWNER_LABELS[PLANNER],
            "person": approver_assigned.get("name") if approver_assigned else None,
            "role": approver_assigned.get("title") if approver_assigned else None,
            "step_id": "RECONCILE",
            "recorded_in_torq": True,
        }

    if status == "compensated":
        failed_step = next((s for s in steps if s["state"] == "failed"), None)
        what = failed_step["title"] if failed_step else "Execution"
        return {
            "line": f"Planner's turn: {what} failed and posted legs were undone; review before retrying.",
            "owner_type": PLANNER,
            "owner_label": OWNER_LABELS[PLANNER],
            "person": approver_assigned.get("name") if approver_assigned else None,
            "role": approver_assigned.get("title") if approver_assigned else None,
            "step_id": failed_step["id"] if failed_step else None,
            "recorded_in_torq": True,
        }

    if status == "failed" or (p.get("execution") or {}).get("status") == "failed":
        failed_step = next((s for s in steps if s["state"] == "failed"), None)
        if comp_failed:
            line = "Planner's turn: compensation failed; manual cleanup required in SAP and Maximo."
        elif (p.get("execution") or {}).get("dry_run"):
            line = "Planner's turn: dry run failed (nothing posted); review before executing."
        else:
            what = failed_step["title"] if failed_step else "Execution"
            line = f"Planner's turn: {what} failed before completion; review and re-scan."
        return {
            "line": line,
            "owner_type": PLANNER,
            "owner_label": OWNER_LABELS[PLANNER],
            "person": approver_assigned.get("name") if approver_assigned else None,
            "role": approver_assigned.get("title") if approver_assigned else None,
            "step_id": failed_step["id"] if failed_step else None,
            "recorded_in_torq": True,
        }

    if status == "executed":
        tech_step = next((s for s in steps if s["id"] == "physical_issue"), None)
        if tech_step:
            return {
                "line": TECH_WAITING_DETAIL,
                "owner_type": TECHNICIAN,
                "owner_label": OWNER_LABELS[TECHNICIAN],
                "person": None,
                "role": None,
                "step_id": "physical_issue",
                "recorded_in_torq": False,
            }
        return {
            "line": "Complete: all steps done and recorded in Torq.",
            "owner_type": None,
            "owner_label": None,
            "person": None,
            "role": None,
            "step_id": None,
            "recorded_in_torq": True,
        }

    return {
        "line": f"Status: {status or 'unknown'}.",
        "owner_type": None,
        "owner_label": None,
        "person": None,
        "role": None,
        "step_id": None,
        "recorded_in_torq": True,
    }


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
    scan_ev = None
    if created_ev is not None:
        run_id = created_ev.get("run")
        # Prefer the scan_completed immediately following this proposal_created in the same run, or scan_started right before it.
        scan_ev = next((r for r in active_rows[created_idx:] if r.get("event") == "scan_completed" and (not run_id or r.get("run") == run_id)), None)
        if scan_ev is None:
            scan_ev = next((r for r in reversed(active_rows[:created_idx + 1]) if r.get("event") == "scan_started" and (not run_id or r.get("run") == run_id)), None)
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

    # 1-4: Scan, detect, propose, govern (always Torq agent; done because the proposal exists).
    scan_ts, scan_person, scan_role = _audit_info(scan_ev, profile)
    cr_ts, cr_person, cr_role = _audit_info(created_ev, profile)
    as_of = p.get("as_of")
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
        turn = _build_turn(p, steps, profile, None, None, None, False, False, False)
        return _finish(pid, status, turn, steps)

    # 5: Human approval (or policy auto-approval).
    ap = p.get("approval") or {}
    approver = ap.get("approver") or {}
    approver_assigned = {"name": approver["name"], "title": approver.get("title")} if approver.get("name") else None
    decisions = p.get("decisions") or []
    last_dec = decisions[-1] if decisions else None
    dec_ts, dec_person, dec_role = _audit_info(decision_ev, profile)

    if status == "rejected":
        dec_actor = dec_person or (last_dec.get("who") if last_dec else None)
        rec_p = _person_by_name(profile, dec_actor)
        dec_owner = _owner_for_role(rec_p.get("role") if rec_p else approver.get("role"), dec_actor, dec_role or (last_dec.get("role") if last_dec else None))
        reason = (decision_ev.get("reason") if decision_ev else None) or (last_dec.get("reason") if last_dec else "")
        add("approval", "approve", "Human approval", dec_owner, "failed",
            ts=dec_ts, person=dec_person, role=dec_role, assigned_to=approver_assigned,
            detail=f"Rejected: {reason}" if reason else "Rejected.")
    elif status in ("proposed", "auto_approvable") and not (last_dec and last_dec.get("decision") == "approve"):
        if status == "auto_approvable" and ap.get("auto_approvable"):
            ap_owner = AGENT
            ap_detail = "Eligible for policy auto-approval, or a named person may approve."
        else:
            ap_owner = _owner_for_role(approver.get("role"), role_title=approver.get("title"))
            ap_detail = (f"Awaiting {approver['name']}" + (f" ({approver['title']})" if approver.get("title") else "")
                         + (f": {ap['reasons'][0]}" if ap.get("reasons") else ".")) if approver.get("name") else "Awaiting named-person approval."
        add("approval", "approve", "Human approval", ap_owner, "now",
            assigned_to=approver_assigned, detail=ap_detail)
    else:
        dec_actor = dec_person or (last_dec.get("who") if last_dec else None)
        rec_p = _person_by_name(profile, dec_actor)
        dec_owner = _owner_for_role(rec_p.get("role") if rec_p else approver.get("role"), dec_actor, dec_role or (last_dec.get("role") if last_dec else None))
        reason = (decision_ev.get("reason") if decision_ev else None) or (last_dec.get("reason") if last_dec else "")
        add("approval", "approve", "Human approval", dec_owner, "done",
            ts=dec_ts, person=dec_person, role=dec_role, assigned_to=approver_assigned,
            detail=f"Approved: {reason}" if reason else "Approved.")

    # 6 (transfers only): Storeroom pick and release.
    has_storeroom_release = kind == "transfer"
    from_loc = p.get("from") or {}
    sr_person = _person_by_role(profile, "storeroom_lead", from_loc.get("site"))
    sr_assigned = {"name": sr_person["name"], "title": sr_person.get("title")} if sr_person else None
    ex_start_ts, ex_start_person, ex_start_role = _audit_info(exec_started_ev, profile)
    if has_storeroom_release:
        if status == "rejected":
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                assigned_to=sr_assigned, detail="Not run: proposal was rejected.")
        elif status in ("proposed", "auto_approvable"):
            plant = _plant_name(profile, from_loc.get("plant"))
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                assigned_to=sr_assigned,
                detail=f"Waiting for approval before pick and release{f' from {plant}' if plant else ''}.")
        elif status in ("approved", "dry_run_done") and ex_status != "running" and not (ex_dry and ex_status == "failed"):
            note = "Dry run passed (nothing posted). Ready to confirm pick and release." if status == "dry_run_done" else "Approved: ready to confirm pick and release."
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "now",
                assigned_to=sr_assigned, detail=note)
        elif ex_dry and ex_status == "failed":
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "waiting",
                assigned_to=sr_assigned, detail="Dry run failed before live pick and release.")
        else:
            # Live execution started or finished (executed, running, compensated, failed).
            actor_rec = _person_by_name(profile, ex_start_person)
            if actor_rec and actor_rec.get("role") == "storeroom_lead":
                detail = f"Pick and release confirmed by {ex_start_person}."
            elif ex_start_person:
                detail = f"Execution triggered by {ex_start_person}; shipping pack generated on completion."
            else:
                detail = "Transfer execution started."
            add("storeroom_release", "execute", "Storeroom pick and release", STOREROOM, "done",
                ts=ex_start_ts, person=ex_start_person, role=ex_start_role, assigned_to=sr_assigned, detail=detail)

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

    # Attach compensation steps back to the forward steps they reversed (in reverse order of posting).
    comp_pool = list(comp_recorded)
    comp_by_fwd_idx = {}
    for idx in range(len(matched_fwd) - 1, -1, -1):
        (code, _title, _sys), rec = matched_fwd[idx]
        if not rec or rec.get("status") != "ok":
            continue
        wanted = COMP_CODES.get(code, ())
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
    now_assigned_in_exec = False

    for idx, ((code, title, sys_name), rec) in enumerate(matched_fwd):
        phase = "reconcile" if code == "RECONCILE" else ("sap" if sys_name == "SAP" else "maximo" if sys_name == "MAXIMO" else "execute")
        if status == "rejected":
            add(code, phase, title, AGENT, "waiting", system=sys_name, detail="Not run: proposal was rejected.")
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
                summary = _reconcile_summary(reconcile_rec)
                det = rec.get("detail") or "Balances disagree after posting."
                if summary and summary not in det:
                    det = f"{det} ({summary})"
                add(code, phase, title, AGENT, "failed", ts=sts, person=sper, role=srole, system=sys_name, doc=rec.get("doc"), detail=det)
            elif rec_st == "failed":
                add(code, phase, title, AGENT, "failed", ts=sts, person=sper, role=srole, system=sys_name, doc=rec.get("doc"),
                    detail=rec.get("detail") or "Step failed.")
            elif comps:
                any_comp_bad = any(c.get("status") == "failed" for c in comps)
                last_comp = comps[-1]
                ca = _match_audit_step(last_comp, audit_step_by_n, audit_step_by_code)
                cts, cper, crole = _audit_info(ca, profile)
                orig_doc = _doc_label(rec.get("doc"))
                rev_docs = [_doc_label(c.get("doc")) for c in comps if c.get("doc")]
                if any_comp_bad:
                    bad_c = next(c for c in comps if c.get("status") == "failed")
                    add(code, phase, title, AGENT, "failed", ts=cts or sts, person=cper or sper, role=crole or srole,
                        system=sys_name, doc=rec.get("doc"),
                        detail=bad_c.get("detail") or f"Compensation failed for {orig_doc or title}; manual cleanup needed.")
                else:
                    rev_note = "; ".join(d for d in rev_docs if d) or (last_comp.get("action") or "reversed")
                    det = f"Posted {orig_doc}, then undone ({rev_note})." if orig_doc else f"Undone ({rev_note})."
                    add(code, phase, title, AGENT, "undone", ts=cts or sts, person=cper or sper, role=crole or srole,
                        system=sys_name, doc=rec.get("doc"), detail=det)
            else:
                det = rec.get("detail") or ""
                if code == "RECONCILE" and not det:
                    det = _reconcile_summary(reconcile_rec)
                add(code, phase, title, AGENT, "done", ts=sts, person=sper, role=srole, system=sys_name, doc=rec.get("doc"), detail=det)
            continue

        # Unrecorded planned step: check failure, running, non-transfer ready, or waiting.
        if code == "RECONCILE" and reconcile_mismatch:
            summary = _reconcile_summary(reconcile_rec)
            det = f"Balances disagree after posting ({summary})." if summary else "Balances disagree after posting."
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

    # 11: Physical issue / fit by technician (never invented, never marked done).
    if kind in PHYSICAL_TYPES:
        wo = (p.get("risk") or {}).get("wonum")
        tech_title = f"Issue and fit part for {wo}" if wo else "Physical issue and fit part"
        add("physical_issue", "field", tech_title, TECHNICIAN, "waiting",
            ts=None, person=None, role=None, system=None,
            detail=TECH_WAITING_DETAIL, recorded_in_torq=False)

    turn = _build_turn(p, steps, profile, approver_assigned, dec_person, dec_role, reconcile_mismatch, comp_failed, compensated)
    return _finish(pid, status, turn, steps)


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
