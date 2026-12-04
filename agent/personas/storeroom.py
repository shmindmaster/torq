"""Storeroom workspace (Luis Ortega, Pasadena): the pick list for outbound transfers and STO deliveries, the shipment confirmation, and the inbound receipts
expected at his plant.

The pick list is the transfer proposals that leave this plant. A line is pickable once it is approved. "Confirm picked and shipped" runs the existing
execution (Orchestrator.execute: SAP PO, delivery, goods issue 641 and goods receipt 101, or the 311, then the Maximo INVUSE and the reconcile) and is
accepted only while that step is pending; for anything else the line is read-only status. The delivery note and label are the documents the executor already
writes at execution time; this module links them and never regenerates them."""
import datetime as dt

from ..orchestrator import AgentError
from . import common

WAITING = common.OPEN_STATUSES
SHOW = WAITING + common.PENDING_EXECUTION + ("executed", "failed", "compensated")
RECENT_DAYS = 7
MODE_TEXT = {"sto_delivery": "STO delivery (plant to plant)", "transfer_311": "Storage-location transfer (311)"}


def _status_text(p):
    last = (p.get("decisions") or [None])[-1]
    st = p["status"]
    if st in WAITING:
        return f"Awaiting approval by {common.approver_of(p) or 'the approver'}"
    if st in common.PENDING_EXECUTION:
        return f"Approved by {last['who']}: ready to pick and ship" if last else "Approved: ready to pick and ship"
    if st == "executed":
        done = common.executed_on(p)
        return f"Shipped {done}" if done else "Executed"
    return {"failed": "Failed: nothing was posted, see the audit", "compensated": "Posting failed and was reversed"}.get(st, st)


def _line(orch, p, bins):
    prof = orch.cfg.profile
    docs = common.doc_numbers(p) if p["status"] == "executed" else {}
    cross = p["scope"] == "cross_plant"
    if docs.get("delivery"):
        note = f"Delivery {docs['delivery']}"
    elif p["status"] == "executed":
        note = "No delivery: a storage-location transfer posts a 311 document." if not cross else "No delivery number recorded."
    elif cross:
        note = "The outbound delivery is created in SAP when you confirm the shipment."
    else:
        note = "No delivery: a storage-location transfer posts a 311 document."
    wo = (p.get("evidence") or {}).get("work_orders") or []
    return {"proposal": p["id"], "item": p["item"], "description": p["description"], "qty": p["qty"], "uom": p["uom"], "storeroom": p["from"]["storeroom"],
            "bin": bins.get((p["item"], p["from"]["storeroom"]), ""), "from_plant": p["from"]["plant"], "from_place": common.place(prof, p["from"]), "to_place": common.place(prof, p["to"]),
            "mode": "sto_delivery" if cross else "transfer_311", "mode_text": MODE_TEXT["sto_delivery" if cross else "transfer_311"],
            "status": p["status"], "status_text": _status_text(p), "can_confirm": p["status"] in common.PENDING_EXECUTION,
            "delivery": docs.get("delivery"), "delivery_note": note, "sto": docs.get("sto"), "gi_641": docs.get("gi_641"), "gi_year": docs.get("gi_year"),
            "gr_101": docs.get("gr_101"), "mat_311": docs.get("mat_311"), "mat_311_year": docs.get("mat_311_year"), "invuse": docs.get("invuse"),
            "documents": [{"name": d["name"], "title": d["title"], "url": d["url"]} for d in (p.get("documents") or [])] if p["status"] == "executed" else [],
            "wonum": (p.get("risk") or {}).get("wonum"), "due_in_days": (p.get("risk") or {}).get("days_to_due"), "criticality": p["criticality"],
            "work_order": wo[0] if wo else None, "approver": common.approver_of(p), "value": p["value"]}


def _inbound(orch, plant):
    """Receipts expected at this plant: transfers in transit (Maximo SHIPPED), transfers from another plant still to ship, and purchase requisitions raised in SAP."""
    cfg, prof, today = orch.cfg, orch.cfg.profile, orch.cfg.today
    mine = {s["storeroom"] for s in cfg.storerooms if s["plant"] == plant}
    etas = {r["invusenum"]: r.get("eta") for r in common.reference_rows("in_transit")}
    rows = []
    for u in orch.maximo.query("mxapiinvuse", where='status="SHIPPED"'):
        for line in u.get("invuseline", []):
            if line["tostoreloc"] not in mine:
                continue
            loc = cfg.loc(line["tostoreloc"])
            rows.append({"kind": "transfer_in_transit", "system": "MAXIMO", "item": line["itemnum"], "description": "", "qty": float(line["quantity"]), "eta": etas.get(u.get("invusenum")),
                         "reference": u.get("invusenum"), "state": "in_transit", "state_text": "Shipped, in transit", "to_plant": loc["plant"], "to_place": prof.place(loc["plant"], loc["sloc"]),
                         "from_place": line.get("fromstoreloc") or "", "proposal": None})
    for p in common.proposals(orch):
        to = p.get("to") or {}
        if to.get("storeroom") not in mine or p["status"] in common.DONE_STATUSES + ("blocked", "info"):
            continue
        if p["type"] == "transfer" and p["from"]["plant"] != plant:
            state = "awaiting_approval" if p["status"] in WAITING else "approved"
            eta = today + dt.timedelta(days=orch.cfg.policy["transfer_days"][p["scope"]] or 1)
            rows.append({"kind": "transfer_planned", "system": "SAP", "item": p["item"], "description": p["description"], "qty": p["qty"], "eta": str(eta), "reference": p["id"],
                         "state": state, "state_text": "Awaiting approval" if state == "awaiting_approval" else "Approved, shipping from " + prof.plant_name(p["from"]["plant"]),
                         "to_plant": to["plant"], "to_place": common.place(prof, to), "from_place": common.place(prof, p["from"]), "proposal": p["id"]})
    for p in common.proposals(orch):
        to = p.get("to") or {}
        if p["type"] == "requisition" and p["status"] == "executed" and to.get("storeroom") in mine:
            lead = int(p["risk"].get("lead_time_days") or 0)
            pr = common.doc_numbers(p)["pr"]
            rows.append({"kind": "requisition", "system": "SAP", "item": p["item"], "description": p["description"], "qty": p["qty"], "eta": str((common.executed_on(p) or today) + dt.timedelta(days=lead)),
                         "reference": pr, "state": "requisition_raised", "state_text": "Purchase requisition raised in SAP", "to_plant": to["plant"], "to_place": common.place(prof, to),
                         "from_place": "Supplier", "proposal": p["id"]})
    names = {i["itemnum"]: i["description"] for i in _items(orch)}
    for r in rows:
        r["description"] = r["description"] or names.get(r["item"], "")
        r["qty"] = int(r["qty"]) if float(r["qty"]) == int(float(r["qty"])) else r["qty"]
    return sorted(rows, key=lambda r: (r["eta"] or "9999", r["item"]))


def _items(orch):
    return orch.maximo.query("mxapiitem", select="itemnum,description")


def workspace(orch, person_ref="Luis Ortega"):
    person = common.get_person(orch.cfg.profile, person_ref, "storeroom_lead")
    plant, today = person["plant"], orch.cfg.today
    mine = [p for p in common.proposals(orch) if p["type"] == "transfer" and (p.get("from") or {}).get("plant") == plant and p["status"] in SHOW
            and not (p["status"] == "executed" and (common.executed_on(p) is None or (today - common.executed_on(p)).days > RECENT_DAYS))]
    bins = common.storeroom_bins(orch, {p["from"]["storeroom"] for p in mine}) if mine else {}
    lines = [_line(orch, p, bins) for p in mine]
    rank = {"approved": 0, "dry_run_done": 0, "proposed": 1, "auto_approvable": 1, "executed": 2}
    lines.sort(key=lambda l: (rank.get(l["status"], 3), l["due_in_days"] if l["due_in_days"] is not None else 9999, l["item"]))
    inbound = _inbound(orch, plant)
    summary = {"ready": sum(1 for l in lines if l["can_confirm"]), "waiting": sum(1 for l in lines if l["status"] in WAITING),
               "shipped": sum(1 for l in lines if l["status"] == "executed"), "inbound": len(inbound)}
    return {"person": person, "plant": plant, "place": orch.cfg.profile.plant_name(plant), "as_of": str(today), "pick_list": lines, "inbound": inbound, "summary": summary}


def confirm(orch, proposal_id, person_ref="Luis Ortega"):
    """Confirm picked and shipped: runs the existing execution once, and only while the step is pending."""
    person = common.get_person(orch.cfg.profile, person_ref, "storeroom_lead")
    with orch.lock:  # the pending check and the posting are one step: a second click at the same moment finds it already shipped
        p = orch.store.load().get(proposal_id)
        if not p or p["type"] != "transfer" or (p.get("from") or {}).get("plant") != person["plant"]:
            raise AgentError(f"Proposal {proposal_id} is not an outbound transfer from {orch.cfg.profile.plant_name(person['plant'])}")
        if p["status"] in WAITING:
            raise AgentError(f"Not approved yet: {_status_text(p).lower()}. Nothing to ship.")
        if p["status"] not in common.PENDING_EXECUTION:
            raise AgentError(f"Nothing to confirm: this transfer is already {p['status']}. The line is read-only status.")
        done = orch.execute(proposal_id, person["name"], dry_run=False)
    return {"proposal": proposal_id, "status": done["status"], "workspace": workspace(orch, person_ref)}
