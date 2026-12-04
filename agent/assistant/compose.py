"""Turns tool results into an answer: one plain sentence or two for the text, plus cards and tables for the screen. Deterministic; the same records give the
same words. Blocks are JSON with stable field names:

  {"type": "card",  "title", "subtitle", "chips": [{"text", "tone"}], "facts": [[label, value]], "sections": [{"title", "lines": [...]}]}
  {"type": "table", "title", "columns": [...], "rows": [[cell, ...]]}      cell = text | number | {"text", "href", "mono", "system", "chip"}
  {"type": "list",  "title", "items": [...]}
  {"type": "draft", "draft": {...}}
  {"type": "notice", "text"}
"""
from .tools import money


def cell(text, href=None, mono=False, system=None, chip=None):
    return {"text": text, "href": href, "mono": mono, "system": system, "chip": chip}


def chip(text, tone="none"):
    return {"text": text, "tone": tone}


def num(x):
    x = float(x or 0)
    return int(x) if x == int(x) else round(x, 2)


def _pl(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def proposal_cell(pid):
    return cell(pid, f"/#/proposal/{pid}", mono=True)


# ---------------------------------------------------------------------------------------------------------------- find
def find_proposals(res, args):
    rows = [[proposal_cell(r.id), r.item, cell(r.type.replace("_", " "), chip=r.type), cell(r.status, chip=r.status), cell(r.criticality, chip=r.criticality),
             f"{r.risk_level} ({r.risk_score:g})", money(r.value), r.approver or "", r.summary] for r in res.rows]
    table = {"type": "table", "title": f"{res.total} proposal(s)" + (f", showing {len(res.rows)}" if res.total > len(res.rows) else ""),
             "columns": ["Proposal", "Item", "Type", "Status", "Crit.", "Risk", "Value", "Approver", "Summary"], "rows": rows}
    if not res.rows:
        return {"text": "No proposals match that." + _filters(res.filters), "blocks": [{"type": "notice", "text": "No proposals match."}]}
    who = args.get("approver") or args.get("decided_by")
    lead = f"{_pl(res.total, 'proposal')} " + (f"waiting on {who}" if args.get("approver") and res.filters.get("status") == "waiting"
                                               else f"decided by {who}" if args.get("decided_by") else "match")
    top = res.rows[0]
    text = f"{lead}{_filters(res.filters, skip=('approver', 'decided_by'))}. Highest risk: {top.item} ({top.id}), {top.summary}"
    return {"text": text, "blocks": [table]}


def _filters(f, skip=()):
    bits = [f"{k.replace('_', ' ')} {v}" for k, v in f.items() if k not in skip and k not in ("since", "until")]
    if f.get("since"):
        bits.append(f"from {f['since']}" + (f" to {f['until']}" if f.get("until") else ""))
    return f" ({', '.join(bits)})" if bits else ""


# -------------------------------------------------------------------------------------------------------------- explain
def explain(e, person=None):
    p = e.proposal
    chips = [chip(p.status, p.status), chip(p.type.replace("_", " "), p.type), chip("criticality " + p.criticality, p.criticality), chip(f"risk {p.risk_level}", p.risk_level)]
    chips += [chip(f.replace("_", " ").lower(), "flag") for f in p.flags]
    facts = [["Proposal", cell(p.id, f"/#/proposal/{p.id}", mono=True)], ["Value", f"{money(p.value)} ({num(p.qty)} units)"]]
    if p.from_place or p.to_place:
        facts.append(["Route" if p.from_place and p.to_place else "Destination" if p.to_place else "Location", " -> ".join(x for x in (p.from_place, p.to_place) if x)])
    if p.approver:
        facts.append(["Policy approver", f"{p.approver} ({p.approver_title})"])
    sections = [{"title": "Policy rules that applied", "lines": [r.text for r in e.rules]}, {"title": "Why the agent proposed it", "lines": e.why},
                {"title": "Evidence", "lines": [f"{k}: {v}" for k, v in e.evidence]}]
    if e.planned_documents.get("sap") or e.planned_documents.get("maximo"):
        sections.append({"title": "Planned documents (nothing is posted until it is executed)", "lines": e.planned_documents.get("sap", []) + e.planned_documents.get("maximo", [])})
    blocks = [{"type": "card", "title": f"{p.item}: {e.headline}", "subtitle": e.state, "chips": chips, "facts": facts, "sections": [s for s in sections if s["lines"]]}]
    if e.work_orders:
        blocks.append({"type": "table", "title": "Work orders behind the need", "columns": ["Work order", "Status", "Qty", "Due", "Days"],
                       "rows": [[cell(w["wonum"], mono=True, system="MAXIMO"), w["status"], num(w["qty"]), w["due_date"], w["days_to_due"]] for w in e.work_orders]})
    if e.decisions:
        blocks.append({"type": "table", "title": "Decisions", "columns": ["When", "Who", "Decision", "Reason"],
                       "rows": [[d["ts"][:16].replace("T", " "), d["who"] + (f" ({d['role']})" if d.get("role") else ""), cell(d["decision"], chip="approved" if d["decision"] == "approve" else "rejected"), d["reason"]] for d in e.decisions]})
    if e.others:
        blocks.append({"type": "table", "title": "Other proposals for this item", "columns": ["Proposal", "Type", "Status", "Summary"],
                       "rows": [[proposal_cell(o.id), o.type.replace("_", " "), cell(o.status, chip=o.status), o.summary] for o in e.others]})
    text = f"{p.item} ({p.id}): {e.state}"
    if e.waiting_on and person and person != e.waiting_on["name"]:
        text += f" Policy routes it to {e.waiting_on['name']}, not {person}."
    text += " " + " ".join(r.text for r in e.rules)
    return {"text": text, "blocks": blocks}


# -------------------------------------------------------------------------------------------------------------- lookup
def _stock_table(m):
    return {"type": "table", "title": f"{m.itemnum}: stock by plant and storage location", "columns": ["Plant / storage location", "Maximo storeroom", "On hand", "Reserved", "Available", "In transit", "SAP unrestricted", "Safety / reorder"],
            "rows": [[s.place + f" ({s.plant}/{s.sloc})", cell(s.storeroom, mono=True, system="MAXIMO"), num(s.on_hand), num(s.reserved), num(s.available), num(s.in_transit),
                      cell("drift " + str(num(s.sap_qty)) if s.drift else ("-" if s.sap_qty is None else num(s.sap_qty)), mono=True, system="SAP", chip="failed" if s.drift else None),
                      f"{num(s.safety_stock)} / {num(s.reorder_point)}"] for s in m.stock]}


def lookup(res, plant_name=None):
    blocks, lines = [], []
    if res.focus == "duplicates":
        for c in res.clusters:
            kind = "confirmed duplicates" if c.kind == "confirmed" else "possible duplicates (review only)"
            card = {"type": "card", "title": f"Cluster {c.id}: {kind}", "subtitle": f"survivor {c.survivor}, confidence {c.confidence:g}" if c.survivor else "no survivor chosen: a data steward decides",
                    "chips": [chip(c.proposal_status, c.proposal_status)] if c.proposal_status else [], "facts": [["Merge proposal", cell(c.proposal, f"/#/proposal/{c.proposal}", mono=True)]] if c.proposal else [],
                    "sections": [{"title": "Interchange and part-number evidence", "lines": c.interchange}] if c.interchange else []}
            blocks.append(card)
            blocks.append({"type": "table", "title": "Members", "columns": ["Item", "Role", "Manufacturer", "Part number", "On hand", "Why it is the same part"],
                           "rows": [[cell(m.itemnum, mono=True, system="MAXIMO"), cell(m.role, chip={"survivor": "ok", "duplicate": "eo", "review": "low"}[m.role]), m.manufacturer, cell(m.mpn, mono=True),
                                     num(m.on_hand), "; ".join(m.evidence) or "survivor"] for m in c.members]})
            lines.append(f"{c.id}: " + ", ".join(m.itemnum + (" (survivor)" if m.role == "survivor" else " (review)" if m.role == "review" else "") for m in c.members)
                         + (f"; merge proposal {c.proposal} is {c.proposal_status}" if c.proposal else ""))
        if not res.clusters:
            return {"text": res.note or "No duplicates found.", "blocks": [{"type": "notice", "text": res.note or "No duplicates found."}]}
        return {"text": "Found " + _pl(len(res.clusters), "duplicate cluster") + ". " + " ".join(lines), "blocks": blocks}
    for m in res.matches:
        sub = f"{m.manufacturer} {m.mpn}".strip()
        chips = [chip(m.status, "ok" if m.status == "ACTIVE" else "low")] + ([chip("criticality " + m.criticality, m.criticality)] if m.criticality else [])
        if m.cluster_role:
            chips.append(chip(f"{m.cluster_role} in {m.cluster}", "eo"))
        blocks.append({"type": "card", "title": f"{m.itemnum}: {m.description}", "subtitle": sub,
                       "chips": chips, "facts": [["SAP material", cell(m.sap_material, mono=True, system="SAP")], ["Maximo item", cell(m.itemnum, mono=True, system="MAXIMO")], ["Unit", m.uom],
                                                 ["Proposals", ", ".join(m.proposals) or "none"]], "sections": []})
        if m.stock:
            blocks.append(_stock_table(m))
        if m.reservations:
            blocks.append({"type": "table", "title": f"{m.itemnum}: open reservations (active work orders)", "columns": ["Work order", "Asset", "Storeroom", "Status", "Qty", "Due", "Description"],
                           "rows": [[cell(r.wonum, mono=True, system="MAXIMO"), r.asset or "", r.storeroom, r.status, num(r.qty), r.due_date, r.description] for r in m.reservations]})
        place = f" at {plant_name}" if plant_name else ""
        per = "; ".join(f"{s.storeroom} {num(s.on_hand)} on hand, {num(s.reserved)} reserved, {num(s.available)} available" for s in m.stock[:4])
        lines.append(f"{m.itemnum} ({m.description}){place}: {num(m.total_on_hand)} on hand in total ({per})"
                     + (f"; {_pl(len(m.reservations), 'open reservation')}" if m.reservations else "") + ".")
    for c in res.clusters if res.focus != "duplicates" else []:
        blocks.append({"type": "notice", "text": f"{c.id}: part of a duplicate cluster, survivor {c.survivor}" + (f", merge proposal {c.proposal} ({c.proposal_status})" if c.proposal else "")})
    text = " ".join(lines[:3]) + (f" {res.note}" if res.note else "")
    return {"text": text, "blocks": blocks}


# --------------------------------------------------------------------------------------------------------------- trace
def trace(res):
    blocks, lines = [], []
    for t in res.traces:
        p = t.proposal
        chips = [chip(t.status, {"completed": "executed", "dry_run": "dry_run", "none": "info"}.get(t.status, t.status))]
        if t.reconcile:
            chips.append(chip("reconciled" if t.reconcile.get("ok") else "reconcile failed", "ok" if t.reconcile.get("ok") else "failed"))
        blocks.append({"type": "card", "title": f"{p.item}: {p.summary}", "subtitle": t.message, "chips": chips,
                       "facts": [["Proposal", cell(p.id, f"/#/proposal/{p.id}", mono=True)], ["Started", t.started_at or "-"], ["Finished", t.finished_at or "-"], ["Attempt", t.attempt]], "sections": []})
        if t.documents:
            blocks.append({"type": "table", "title": "Documents posted", "columns": ["System", "Document", "Number", "Year", "Step"],
                           "rows": [[cell(d.system, chip=d.system), d.type, cell(d.number, f"/#/execution/{p.id}", mono=True, system=d.system), d.year or "", d.step] for d in t.documents]})
        if t.steps:
            blocks.append({"type": "table", "title": "Steps", "columns": ["#", "System", "Step", "Status", "Detail"],
                           "rows": [[s["n"], cell(s["system"], chip=s["system"]), s["step"], cell(s["status"], chip=s["status"]), s.get("detail") or s["action"]] for s in t.steps]})
        if t.audit:
            blocks.append({"type": "table", "title": "Audit entries", "columns": ["Audit id", "When", "Who", "Event", "What"],
                           "rows": [[cell(a.id, f"/#/audit/{p.id}", mono=True), a.ts[:19].replace("T", " "), a.actor, a.event, a.summary] for a in t.audit if a.event != "step"]})
        if t.documents:
            sap = [f"{d.type} {d.number}" for d in t.documents if d.system == "SAP"]
            mx = [f"{d.type} {d.number}" for d in t.documents if d.system == "MAXIMO"]
            lines.append(f"For {p.item} ({p.id}) we posted " + "; ".join(x for x in (("in SAP " + ", ".join(sap)) if sap else "", ("in Maximo " + ", ".join(mx)) if mx else "") if x) + f". {t.message}")
        else:
            lines.append(t.message)
    if res.note:
        lines.append(res.note)
    return {"text": " ".join(lines), "blocks": blocks}


# ---------------------------------------------------------------------------------------------------------------- value
def value(v):
    rows = [[c.label, f"{c.executed_count} / {money(c.executed_value)}", f"{c.recommended_count} / {money(c.recommended_value)}", f"{c.pending_count} / {money(c.pending_value)}"] for c in v.categories]
    where = f" at {v.plant_name}" if v.plant_name else ""
    blocks = [{"type": "card", "title": "Value record" + where, "subtitle": f"Executions in {v.window}; pending recommendations are as of now",
               "chips": [chip(f"{money(v.moved_instead_of_bought)} moved instead of bought", "ok")],
               "facts": [["Executed and reconciled", f"{v.executed_count} outcome(s), {money(v.executed_value)}"], ["Recommended", f"{v.recommended_count}, {money(v.recommended_value)}"],
                         ["Basis", v.basis]], "sections": []},
              {"type": "table", "title": "By category (count / value)", "columns": ["Category", "Executed", "Recommended", "Pending"], "rows": rows}]
    if v.outcomes:
        blocks.append({"type": "table", "title": "Outcomes", "columns": ["Proposal", "Item", "Category", "Value", "Finished"],
                       "rows": [[proposal_cell(o["id"]), o["item"], o["category"].replace("_", " "), money(o["value"]), (o["finished_at"] or "")[:16].replace("T", " ")] for o in v.outcomes]})
    text = (f"In {v.window}{where}, {money(v.moved_instead_of_bought)} of stock was moved instead of bought across {_pl(v.moved_count, 'executed, reconciled transfer')}. "
            f"{v.recommended_count - v.executed_count} more recommendation(s) worth {money(v.recommended_value - v.executed_value)} are not executed yet.")
    return {"text": text, "blocks": blocks}


# --------------------------------------------------------------------------------------------------------------- health
def health(h):
    rows = [[s.name, cell(s.mode, chip="eo" if s.mode == "mock" else "executed"), cell("healthy" if s.healthy else "unreachable", chip="ok" if s.healthy else "failed"), f"{s.latency_ms} ms", s.detail] for s in h.systems]
    text = "; ".join(f"{s.name} ({s.mode}) is {'healthy' if s.healthy else 'unreachable'}" + (f", {s.latency_ms} ms" if s.latency_ms is not None else "") for s in h.systems) + "."
    return {"text": text, "blocks": [{"type": "table", "title": "System connections", "columns": ["System", "Mode", "State", "Latency", "Detail"], "rows": rows}]}


# ---------------------------------------------------------------------------------------------------------------- drafts
def draft(d):
    if d.kind == "scan":
        text = "I drafted a scan of both systems. Nothing has changed yet: a person has to submit it."
    else:
        verb = "approval" if d.kind == "approve" else "rejection"
        text = f"I drafted an {verb} of {d.proposal_id} ({d.item})" + (f" with the comment \"{d.comment}\"" if d.comment else f" with the reason \"{d.reason}\"" if d.reason else "") + \
            ". Nothing has changed yet: a person has to submit it" + (f"; policy expects {d.suggested_approver['name']}" if d.suggested_approver else "") + "."
    return {"text": text, "blocks": [{"type": "draft", "draft": d.to_dict()}]}


HELP_ITEMS = [
    "Find proposals: \"what is waiting for approval at Pasadena?\", \"list critical proposals at Geismar\", \"what did Tom approve this week?\"",
    "Explain a proposal: \"why is SEAL-3300 waiting on Marcus?\" (evidence, the policy rule that routed it, the approver)",
    "Look up a material: \"how many BRG-6205 do we have at Geismar?\", \"are there open reservations on BLT-B68?\", \"show duplicates of 6205 bearings\"",
    "Trace an execution: \"what did we post for the P-207A seal?\" (SAP and Maximo documents, reconciliation, audit entries)",
    "Value record: \"how much did we avoid buying this week at Geismar?\"",
    "Connection health: \"is SAP up?\"",
    "Draft an action for a person to submit: \"approve P-1234ABCD with comment 'ok for Thursday'\", \"reject SEAL-3300 because the recount is pending\", \"start a scan\"",
]


def help_answer():
    return {"text": "I answer questions about this workspace and draft approvals, rejections and scans for a person to submit. I never post anything myself.",
            "blocks": [{"type": "list", "title": "What I can do", "items": HELP_ITEMS}]}


def unknown():
    return {"text": "I did not understand that. Ask about proposals, a part number, an asset, an execution, value or connection health, or pick one of the suggestions.",
            "blocks": [{"type": "list", "title": "Try asking", "items": HELP_ITEMS[:4]}]}
