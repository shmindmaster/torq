"""Planner workspace (Dana Whitfield, Geismar): "my work orders this week" with material readiness per reserved part.

Readiness is decided per part line, then per work order (the worst line wins):

  green  on hand covers every reservation on the storeroom (and this work order's own quantity)
  amber  something is short, and cover already in motion (stock shipped, a transfer or a requisition) lands on or before the due date
  red    something is short and nothing covers it in time: no cover at all, or the cover arrives after the work order is due

"In motion" means a transfer in transit in Maximo (INVUSE SHIPPED), a transfer proposal (waiting for approval or for shipment) and a purchase
requisition (proposed, or raised in SAP with its PR number). Stock that has already arrived is on hand, so a finished transfer turns the line green and is
shown as a received movement with its SAP STO, delivery and material document numbers."""
import datetime as dt

from ..orchestrator import AgentError
from . import common

READINESS = ("green", "amber", "red")
STATE_TEXT = {"awaiting_approval": "Awaiting approval", "approved": "Approved, awaiting shipment", "in_transit": "In transit", "received": "Received",
              "requisition_raised": "Requisition raised in SAP"}
WO_SELECT = "wonum,siteid,description,status,wopriority,targcompdate,assetnum,wpmaterial{itemnum,location,itemqty,requiredate,directreq}"


def _num(x):
    x = float(x)
    return int(x) if x == int(x) else round(x, 2)


def _worst(states):
    return max(states, key=READINESS.index) if states else "green"


def _shipped_in_transit(orch):
    """Maximo transfers with status SHIPPED, one row per INVUSE line, with the ETA the generator recorded for the shipment."""
    etas = {r["invusenum"]: r.get("eta") for r in common.reference_rows("in_transit")}
    out = []
    for u in orch.maximo.query("mxapiinvuse", where='status="SHIPPED"'):
        for line in u.get("invuseline", []):
            out.append({"invusenum": u.get("invusenum"), "item": line["itemnum"], "to_storeroom": line["tostoreloc"], "from_storeroom": line.get("fromstoreloc"),
                        "qty": float(line["quantity"]), "eta": etas.get(u.get("invusenum"))})
    return out


def _inbound_moves(orch, item, storeroom, props, shipped, today):
    """Everything heading for this item at this storeroom, with documents and an ETA."""
    cfg, pol, prof = orch.cfg, orch.cfg.policy, orch.cfg.profile
    moves = []
    for s in shipped:
        if s["item"] == item and s["to_storeroom"] == storeroom:
            moves.append({"kind": "transfer", "state": "in_transit", "qty": _num(s["qty"]), "eta": s["eta"] or str(today + dt.timedelta(days=1)), "eta_known": bool(s["eta"]),
                          "from": cfg.by_sr[s["from_storeroom"]]["site"] + " / " + s["from_storeroom"] if s["from_storeroom"] in cfg.by_sr else s["from_storeroom"],
                          "invuse": s["invusenum"], "proposal": None, "approver": None, "docs": {}})
    for p in props:
        if p["item"] != item or (p.get("to") or {}).get("storeroom") != storeroom or p["type"] not in ("transfer", "requisition"):
            continue
        if p["status"] in ("rejected", "failed", "compensated"):
            continue
        docs = common.doc_numbers(p) if p["status"] == "executed" else {}
        if p["type"] == "transfer":
            state = {"executed": "received", "approved": "approved", "dry_run_done": "approved"}.get(p["status"], "awaiting_approval")
            done = common.executed_on(p)
            eta = str(done) if done else str(today + dt.timedelta(days=pol["transfer_days"][p["scope"]] or 1))
            frm = common.place(prof, p["from"])
        else:
            lead = int(p["risk"].get("lead_time_days") or 0)
            state = "requisition_raised" if p["status"] == "executed" else "approved" if p["status"] in ("approved", "dry_run_done") else "awaiting_approval"
            eta = str((common.executed_on(p) or today) + dt.timedelta(days=lead))
            frm = None
        moves.append({"kind": p["type"], "state": state, "qty": p["qty"], "eta": eta, "eta_known": True, "from": frm, "proposal": p["id"], "approver": common.approver_of(p),
                      "docs": {k: v for k, v in docs.items() if v and k in ("sto", "delivery", "gr_101", "gr_year", "mat_311", "mat_311_year", "pr", "invuse")},
                      "scope": p.get("scope"), "lead_time_days": p["risk"].get("lead_time_days"), "value": p["value"], "status": p["status"]})
    for m in moves:
        m["state_text"] = STATE_TEXT[m["state"]]
    return sorted(moves, key=lambda m: (m["state"] == "received", m["eta"]))


def _assess(shortfall, due, moves, today):
    """(readiness, reason) for one part line."""
    if shortfall <= 0:
        return "green", "On hand covers every reservation."
    pending = sorted((m for m in moves if m["state"] != "received"), key=lambda m: m["eta"])
    covered, last = 0.0, None
    for m in pending:
        covered += float(m["qty"])
        last = m
        if covered >= shortfall:
            break
    short = f"{_num(shortfall)} short."
    if not pending or covered < shortfall:
        return "red", short + (" Nothing is on its way." if not pending else f" Cover in motion ({_num(covered)}) is not enough.")
    late = due is not None and dt.date.fromisoformat(last["eta"]) > due
    what = "Requisition" if last["kind"] == "requisition" else "Transfer"
    when = f"{what} lands {last['eta']}"
    if late:
        extra = f" (supplier lead time {last['lead_time_days']} d)" if last["kind"] == "requisition" and last.get("lead_time_days") is not None else ""
        return "red", f"{short} {when}{extra}, after the {due.isoformat()} due date. Lead time is too long: expedite or reschedule."
    return "amber", f"{short} {when}, before the due date; {last['state_text'].lower()}."


def _activity(orch, item, storeroom, props):
    """What the agent did for this part, oldest first, from the proposals' own record (proposal, reasons, decisions, execution)."""
    prof = orch.cfg.profile
    ev = []
    for p in props:
        if p["item"] != item or (p.get("to") or {}).get("storeroom") != storeroom or p["type"] not in ("transfer", "requisition", "covered_by_in_transit", "reconciliation_drift"):
            continue
        ev.append({"ts": p.get("created_at"), "actor": "Torq agent", "role": "Agent", "event": "proposed", "proposal": p["id"], "status": p["status"],
                   "text": p["summary"] or f"{p['type']} for {item}", "why": p.get("reasons", [])[:4]})
        for d in p.get("decisions", []):
            ev.append({"ts": d["ts"], "actor": d["who"], "role": d.get("role") or prof.role_title(d["who"]) or "", "event": d["decision"], "proposal": p["id"], "status": p["status"],
                       "text": f"{'Approved' if d['decision'] == 'approve' else 'Rejected'}: {d['reason']}", "why": []})
        ex = p.get("execution") or {}
        if p["status"] == "executed" and not ex.get("dry_run"):
            docs = common.doc_numbers(p)
            bits = [f"{label} {docs[k]}" for k, label in (("sto", "STO"), ("delivery", "delivery"), ("gr_101", "goods receipt"), ("mat_311", "311 document"), ("pr", "PR")) if docs.get(k)]
            ok = (ex.get("reconcile") or {}).get("ok")
            ev.append({"ts": ex.get("finished_at"), "actor": "Torq agent", "role": "Agent", "event": "executed", "proposal": p["id"], "status": p["status"],
                       "text": "Posted in SAP and Maximo: " + ", ".join(bits) + (". Both systems reconciled." if ok else "."), "why": []})
    return sorted(ev, key=lambda e: str(e["ts"]))


MAX_DAYS = 90


def workspace(orch, person_ref="Dana Whitfield", days=7):
    cfg = orch.cfg
    try:
        days = min(max(int(days), 1), MAX_DAYS)
    except (TypeError, ValueError):
        raise AgentError("days must be a whole number")
    person = common.get_person(cfg.profile, person_ref, "maintenance_planner")
    site, today = person["site"], cfg.today
    horizon = today + dt.timedelta(days=days)
    snap = orch.snapshot()
    props = common.proposals(orch)
    shipped = _shipped_in_transit(orch)
    crews = {w["wonum"]: w.get("crew", "") for w in common.reference_rows("workorders")}
    orders = orch.maximo.query("mxapiwodetail", where=common.maximo_where_in("siteid", [site]) + " and " + common.maximo_where_in("status", cfg.policy["active_wo_statuses"]), select=WO_SELECT)
    out = []
    for w in orders:
        due = common.to_date(w.get("targcompdate"))
        if due is None or due > horizon:
            continue
        asset = cfg.profile.assets.get(w.get("assetnum"), {})
        parts = []
        for m in w.get("wpmaterial", []):
            if m.get("directreq"):
                continue
            item, sr = m["itemnum"], m["location"]
            inv = snap.view(item, sr)
            needed = float(m["itemqty"])
            on_hand, reserved = (inv["curbal"], inv["reserved"]) if inv else (0.0, 0.0)
            shortfall = max(0.0, max(reserved, needed) - on_hand)
            moves = _inbound_moves(orch, item, sr, props, shipped, today)
            ready, reason = _assess(shortfall, due, moves, today)
            loc = cfg.loc(sr) if sr in cfg.by_sr else None
            parts.append({"item": item, "description": snap.items.get(item, {}).get("description", ""), "storeroom": sr, "place": cfg.profile.place(loc["plant"], loc["sloc"]) if loc else sr,
                          "needed": _num(needed), "on_hand": _num(on_hand), "reserved": _num(reserved), "available": _num(on_hand - reserved), "safety_stock": _num(inv["sstock"]) if inv else None,
                          "shortfall": _num(shortfall), "readiness": ready, "reason": reason, "inbound": moves, "agent_activity": _activity(orch, item, sr, props)})
        out.append({"wonum": w["wonum"], "description": w.get("description", ""), "status": w["status"], "priority": w.get("wopriority"),
                    "asset": {"tag": w.get("assetnum"), "description": asset.get("description", ""), "unit": asset.get("unit", ""), "criticality": asset.get("criticality", "")},
                    "crew": crews.get(w["wonum"], ""), "due_date": str(due), "days_to_due": (due - today).days, "parts": parts,
                    "readiness": _worst([p["readiness"] for p in parts]), "reasons": [p["reason"] for p in parts if p["readiness"] != "green"]})
    out.sort(key=lambda w: (w["due_date"], w["wonum"]))
    summary = {c: sum(1 for w in out if w["readiness"] == c) for c in READINESS}
    summary.update(work_orders=len(out), parts=sum(len(w["parts"]) for w in out), parts_at_risk=sum(1 for w in out for p in w["parts"] if p["readiness"] != "green"))
    return {"person": person, "site": site, "plant": person["plant"], "place": cfg.profile.plant_name(person["plant"]), "as_of": str(today), "days": days,
            "window": {"from": str(today), "to": str(horizon)}, "work_orders": out, "summary": summary}
