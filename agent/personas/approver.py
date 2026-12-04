"""Approver view (Marcus Bell, Maintenance Manager): the queue behind /m/approvals and the three ways to decide.

Who sees a proposal: the person the policy names as its approver (approval.approver), and, for transfers and requisitions, the person whose role the profile
maps to the two manager triggers `critical` and `over_threshold` (data/customer_profile.json approvers). A critical or high-value requisition therefore
reaches the maintenance manager as well as the buyer. Merges are the data steward's call and never appear here.

Deciding goes through the existing Orchestrator.approve / reject, so the audit trail, the roles and the policy checks are the ones the console uses.
Approving does not post anything: the storeroom confirms the shipment (storeroom workspace) and the executor posts to SAP and Maximo."""
from ..orchestrator import AgentError
from . import common

TYPE_LABEL = {"transfer": "Stock transfer", "requisition": "Purchase requisition"}
DECISIONS = ("approve", "approve_with_comment", "reject")


def _rule_code(reason):
    if reason.startswith("Merging"):
        return "MERGE"
    if "approval threshold" in reason:
        return "OVER_THRESHOLD"
    if reason.startswith("Criticality"):
        return "CRITICALITY_" + reason.split()[1]
    if "purchase commits" in reason:
        return "PURCHASE"
    return "DEFAULT"


def _rules(p):
    return [{"code": _rule_code(r), "text": r} for r in (p.get("approval") or {}).get("reasons", [])]


def _manager_trigger(p, person, cfg):
    """True when the profile's approver map sends a critical or over-threshold transfer or requisition to this person's role."""
    roles = cfg.profile.d["approvers"]
    if p["type"] not in ("transfer", "requisition"):
        return False
    threshold = cfg.policy["approval_value_threshold"]
    critical = p.get("criticality") in cfg.policy["always_approve_criticality"] and roles["critical"] == person["role"]
    big = float(p.get("value") or 0) > threshold and roles["over_threshold"] == person["role"]
    return critical or big


def _waiting_for(orch, p, person):
    if not p.get("actionable") or p["status"] != "proposed" or not (p.get("approval") or {}).get("required"):
        return None
    if common.approver_of(p) == person["name"]:
        return "named"
    return "escalated" if _manager_trigger(p, person, orch.cfg) else None


def _work_orders(orch, wonums):
    if not wonums:
        return {}
    rows = orch.maximo.query("mxapiwodetail", where=common.maximo_where_in("wonum", sorted(wonums)), select="wonum,siteid,description,status,wopriority,targcompdate,assetnum")
    return {r["wonum"]: r for r in rows}


def _asset(orch, p, work_orders):
    wonum = (p.get("risk") or {}).get("wonum")
    wo = work_orders.get(wonum)
    if not wo:
        return None
    asset = orch.cfg.profile.assets.get(wo.get("assetnum"), {})
    due = common.to_date(wo.get("targcompdate"))
    return {"tag": wo.get("assetnum"), "description": asset.get("description", ""), "unit": asset.get("unit", ""), "criticality": asset.get("criticality", ""), "wonum": wonum,
            "wo_description": wo.get("description", ""), "priority": wo.get("wopriority"), "due_date": str(due) if due else None,
            "days_to_due": (due - orch.cfg.today).days if due else None}


def _card(orch, p, routed, work_orders):
    prof = orch.cfg.profile
    return {"id": p["id"], "type": p["type"], "type_label": TYPE_LABEL.get(p["type"], p["type"]), "item": p["item"], "description": p["description"], "qty": p["qty"], "uom": p["uom"],
            "value": p["value"], "criticality": p["criticality"], "critical": p["criticality"] == "A", "scope": p.get("scope"),
            "from": common.place(prof, p.get("from")) if p.get("from") else None, "to": common.place(prof, p.get("to")) if p.get("to") else None,
            "asset": _asset(orch, p, work_orders), "rules": _rules(p), "evidence": (p.get("reasons") or [])[:3], "summary": p["summary"], "flags": p.get("flags", []),
            "risk": p.get("risk", {}), "approver": common.approver_of(p), "escalated": routed == "escalated", "created_at": p.get("created_at")}


def _headline(waiting, critical):
    noun = "approval" if waiting == 1 else "approvals"
    return f"{waiting} {noun} waiting" + (f", {critical} critical" if critical else "")


def queue(orch, person_ref="Marcus Bell"):
    person = common.get_person(orch.cfg.profile, person_ref)
    mine = [(p, r) for p in common.proposals(orch) for r in [_waiting_for(orch, p, person)] if r]
    wos = _work_orders(orch, {p["risk"]["wonum"] for p, _ in mine if p.get("risk", {}).get("wonum")})
    cards = [_card(orch, p, r, wos) for p, r in mine]
    cards.sort(key=lambda c: (not c["critical"], c["asset"]["days_to_due"] if c["asset"] and c["asset"]["days_to_due"] is not None else 9999, -c["value"], c["id"]))
    crit = sum(1 for c in cards if c["critical"])
    return {"person": person, "as_of": str(orch.cfg.today), "cards": cards,
            "summary": {"waiting": len(cards), "critical": crit, "value": round(sum(c["value"] for c in cards), 2), "headline": _headline(len(cards), crit)}}


def _next_step(orch, p):
    prof = orch.cfg.profile
    if p["type"] == "requisition":
        buyer = prof.person("buyer")
        return f"{buyer['name']} releases the purchase requisition." if buyer else "The buyer releases the purchase requisition."
    lead = prof.person("storeroom_lead", (p.get("from") or {}).get("site"))
    return f"{lead['name']} ships it from {prof.plant_name(p['from']['plant'])}." if lead else "The storeroom ships it."


def decide(orch, proposal_id, person_ref, decision, comment=""):
    """approve | approve_with_comment | reject, for a proposal in the person's queue. Returns the outcome and the refreshed queue."""
    person = common.get_person(orch.cfg.profile, person_ref)
    decision = common.text(decision, "decision")
    if decision not in DECISIONS:
        raise AgentError(f"Unknown decision {decision!r}: use one of {', '.join(DECISIONS)}")
    comment = common.text(comment, "comment")
    if decision == "reject" and not comment:
        raise AgentError("A rejection needs a reason")
    if decision == "approve_with_comment" and not comment:
        raise AgentError("Approve with comment needs a comment")
    with orch.lock:  # the queue check and the write are one step: a second click at the same moment finds the proposal already decided
        p = orch.store.load().get(proposal_id)
        if not p or not _waiting_for(orch, p, person):
            raise AgentError(f"Proposal {proposal_id} is not waiting in {person['name']}'s approval queue")
        if decision == "reject":
            done = orch.reject(proposal_id, person["name"], comment)
        else:
            done = orch.approve(proposal_id, person["name"], comment or "Approved", execute=False)
    return {"decision": decision, "proposal": proposal_id, "status": done["status"], "item": done["item"], "next_step": None if decision == "reject" else _next_step(orch, done),
            "queue": queue(orch, person_ref)}
