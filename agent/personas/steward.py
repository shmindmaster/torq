"""Master Data Steward workbench (Tom Brennan): compare a duplicate cluster member by member, choose the survivor, send the merge for approval, and check a
new material request against the item master while the requester types.

Nothing here decides a merge. The survivor the harmonizer proposes is the default. A different choice becomes an ordinary duplicate_item proposal, built by the
same function the nightly scan uses (so the planned SAP 309 and Maximo documents, the governance and the approver come out the same), and goes through the
console's usual approve and execute path. A submission is a decision of type "submitted" written on the proposal (which also keeps it alive across scans) plus a
`merge_submitted` audit event. The create gate is harmonize.check_new_material, called without an audit row per keystroke; a submitted request is audited as
`material_request`."""
from .. import analysis, clock, harmonize
from ..orchestrator import AgentError
from ..store import idem_key
from . import common

ATTRIBUTES = (("description", "Description"), ("manufacturer", "Manufacturer as entered"), ("canonical_manufacturer", "Manufacturer (normalized)"), ("mpn", "MPN as entered"),
              ("normalized_mpn", "MPN (normalized)"), ("class", "Class"), ("designation", "Designation"), ("dims", "Dimensions (mm)"), ("sealing", "Sealing"), ("unspsc", "UNSPSC"),
              ("status", "Maximo status"), ("unit_cost", "Unit cost"), ("on_hand", "On hand"), ("value", "Stock value"))
REQUEST_FIELDS = ("description", "manufacturer", "mpn", "unspsc")
CLOSED = ("executed", "rejected")


def _num(x):
    x = float(x)
    return int(x) if x == int(x) else round(x, 2)


def _find(clusters, cluster_id):
    cluster = next((c for c in clusters if c["id"] == cluster_id), None)
    if not cluster:
        raise AgentError(f"Unknown cluster {cluster_id}")
    if cluster["kind"] != "confirmed":
        raise AgentError(f"Cluster {cluster_id} is attribute-only evidence: review it, there is nothing to merge")
    return cluster


def _evidence_against(cluster, num, survivor):
    """Pair evidence between member `num` and the other members: the survivor first, then strongest first."""
    rows = [dict(e, against=e["b"] if e["a"] == num else e["a"]) for e in cluster["evidence"] if num in (e["a"], e["b"])]
    return sorted(rows, key=lambda e: (e["against"] != survivor, -e["score"], e["against"]))


def merge_plan(cluster, survivor):
    """What merging the cluster into `survivor` does: the members that retire, the 309 lines, and the members left out with the reason. The rules are those of
    harmonize.build_clusters: a member whose SAP and Maximo stock disagree, or that holds stock in a storeroom where the survivor has no inventory record, is left out."""
    members = {m["itemnum"]: m for m in cluster["members"]}
    if survivor not in members or members[survivor]["role"] == "review":
        choices = ", ".join(i for i, m in members.items() if m["role"] != "review")
        raise AgentError(f"{survivor} is not a confirmed member of cluster {cluster['id']}: choose one of {choices}")
    surv_rows = {s["storeroom"]: s for s in members[survivor]["stock"]}
    retire, lines, left_out = [], [], []
    for num, m in members.items():
        if num == survivor or m["role"] == "review":
            continue
        moving = [s for s in m["stock"] if s["qty"] > 0]
        bad = [s for s in m["stock"] if harmonize._drifted(s)]
        missing = [s for s in moving if s["storeroom"] not in surv_rows]
        if bad:
            left_out.append({"itemnum": num, "reason": f"SAP and Maximo disagree at {bad[0]['storeroom']}: reconcile before merging."})
        elif missing:
            left_out.append({"itemnum": num, "reason": f"{num} holds stock at {missing[0]['storeroom']}, where {survivor} has no inventory record: extend it first."})
        else:
            retire.append(num)
            lines += [{"from_item": num, "to_item": survivor, "storeroom": s["storeroom"], "site": s["site"], "plant": s["plant"], "sloc": s["sloc"], "qty": _num(s["qty"]),
                       "unit_cost": s.get("unit_cost", 0), "to_unit_cost": surv_rows[s["storeroom"]].get("unit_cost", 0), "value": round(s["qty"] * s.get("unit_cost", 0), 2)} for s in moving]
    return {"survivor": survivor, "retire": retire, "lines": lines, "left_out": left_out, "qty_moved": _num(sum(l["qty"] for l in lines)),
            "value_moved": round(sum(l["value"] for l in lines), 2)}


def _reservations(snap, num, storeroom):
    return [{"wonum": d["wonum"], "qty": _num(d["qty"]), "due_date": d["due_date"], "days_to_due": d["days_to_due"], "status": d["status"]} for d in snap.demand.get((num, storeroom), [])]


def _open_documents(orch, num):
    """Purchase and transfer documents open or planned for this material number: raised SAP requisitions, and transfer and requisition proposals still waiting."""
    prof, out = orch.cfg.profile, []
    for p in common.proposals(orch):
        if p["item"] != num or p["type"] not in ("transfer", "requisition") or p["status"] in common.DONE_STATUSES and not (p["type"] == "requisition" and p["status"] == "executed"):
            continue
        ref = common.doc_numbers(p)["pr"] if p["status"] == "executed" else None
        out.append({"kind": "Purchase requisition" if p["type"] == "requisition" else "Stock transfer", "proposal": p["id"], "status": p["status"], "qty": p["qty"],
                    "reference": ref, "system": "SAP" if ref else "", "to_place": common.place(prof, p.get("to"))})
    return out


def _member_view(orch, snap, m, cluster, survivor):
    prof = orch.cfg.profile
    stock = [{"storeroom": s["storeroom"], "place": prof.place(s["plant"], s["sloc"]), "qty": _num(s["qty"]), "unit_cost": s["unit_cost"], "value": round(s["qty"] * s["unit_cost"], 2),
              "sap_qty": s["sap_qty"], "reserved": _num(s["reserved"]), "in_transit": _num(s["in_transit"]), "in_sync": not harmonize._drifted(s),
              "reservations": _reservations(snap, m["itemnum"], s["storeroom"])} for s in m["stock"]]
    role = "review" if m["role"] == "review" else "survivor" if m["itemnum"] == survivor else "duplicate"
    return {"itemnum": m["itemnum"], "role": role, "description": m["description"], "manufacturer": m["manufacturer"], "canonical_manufacturer": m["canonical_manufacturer"],
            "mpn": m["mpn"], "normalized_mpn": m["normalized_mpn"], "status": m["status"], "parsed": m["parsed"], "unit_cost": stock[0]["unit_cost"] if stock else 0.0,
            "on_hand": m["on_hand"], "value": m["value"], "stock": stock, "evidence": [] if m["itemnum"] == survivor else _evidence_against(cluster, m["itemnum"], survivor),
            "open_documents": _open_documents(orch, m["itemnum"]), "reserved_total": _num(sum(s["reserved"] for s in m["stock"]))}


def _attribute_rows(members):
    rows = []
    for key, label in ATTRIBUTES:
        values = {m["itemnum"]: ("" if (m["parsed"].get(key) if key in m["parsed"] else m.get(key)) is None else (m["parsed"].get(key) if key in m["parsed"] else m.get(key))) for m in members}
        rows.append({"key": key, "label": label, "values": values, "differs": len({str(v) for v in values.values()}) > 1})
    return rows


def _merges_of(orch, cluster_id):
    return [p for p in common.proposals(orch) if p.get("type") == "duplicate_item" and (p.get("merge") or {}).get("cluster") == cluster_id]


def workbench(orch, person_ref="Tom Brennan"):
    person = common.get_person(orch.cfg.profile, person_ref, "master_data_steward")
    data = orch.clusters()
    clusters = [{"id": c["id"], "kind": c["kind"], "survivor": c["survivor"], "members": [m["itemnum"] for m in c["members"]], "confidence": c["confidence"], "on_hand": c["on_hand"],
                 "value": c["value"], "duplicate_value": c["duplicate_value"], "retire": c["retire"], "review": c["review"], "warnings": c["warnings"], "proposal": c["proposal"],
                 "proposal_status": c["proposal_status"]} for c in data["clusters"]]
    return {"person": person, "as_of": data["as_of"], "summary": data["summary"], "clusters": clusters, "merged": data["merged"], "requests": recent_requests(orch)}


def cluster_detail(orch, cluster_id, survivor=None):
    snap = orch.snapshot()
    cluster = _find(analysis.find_clusters(snap), common.text(cluster_id, "cluster", required=True))
    chosen = common.text(survivor, "survivor") or cluster["survivor"]
    plan = merge_plan(cluster, chosen)
    members = [_member_view(orch, snap, m, cluster, chosen) for m in cluster["members"]]
    live = next((p for p in _merges_of(orch, cluster_id) if p["status"] not in CLOSED and p["merge"]["survivor"] == chosen), None)
    proposal = ({"id": live["id"], "status": live["status"], "approver": common.approver_of(live), "submitted": any(d["decision"] == "submitted" for d in live["decisions"])}
                if live else None)
    confirmed = [m for m in members if m["role"] != "review"]
    return {"id": cluster["id"], "default_survivor": cluster["survivor"], "survivor": chosen, "confidence": cluster["confidence"], "members": members,
            "attributes": _attribute_rows(members), "evidence": cluster["evidence"], "plan": plan, "warnings": cluster["warnings"], "proposal": proposal,
            "totals": {"on_hand": _num(sum(m["on_hand"] for m in confirmed)), "value": round(sum(m["value"] for m in confirmed), 2)}}


def _rebased(cluster, plan):
    """The cluster dict analysis._merge_proposal expects, re-based on the survivor the steward chose."""
    members, weakest = [], []
    for m in cluster["members"]:
        role = "review" if m["role"] == "review" else "survivor" if m["itemnum"] == plan["survivor"] else "duplicate"
        ev = _evidence_against(cluster, m["itemnum"], plan["survivor"]) if role == "duplicate" else m["evidence"] if role == "review" else []
        if role == "duplicate" and ev and m["itemnum"] in plan["retire"]:
            weakest.append(ev[0]["score"])
        members.append(dict(m, role=role, evidence=ev))
    return dict(cluster, survivor=plan["survivor"], members=members, merge_lines=plan["lines"], retire=plan["retire"], duplicate_value=plan["value_moved"],
                confidence=min(weakest) if weakest else 0.0, warnings=[f"{x['itemnum']}: {x['reason']} Left out of the merge." for x in plan["left_out"]])


def submit_merge(orch, cluster_id, survivor, person_ref="Tom Brennan", note=""):
    """Send the merge for approval: the proposal for the chosen survivor (the existing one when it is the harmonizer's own choice) is marked submitted by the steward."""
    person = common.get_person(orch.cfg.profile, person_ref, "master_data_steward")
    cluster_id, survivor, note = common.text(cluster_id, "cluster", required=True), common.text(survivor, "survivor"), common.text(note, "note")
    snap = orch.snapshot()
    cluster = _find(analysis.find_clusters(snap), cluster_id)
    chosen = survivor or cluster["survivor"]
    plan = merge_plan(cluster, chosen)
    if not plan["retire"]:
        raise AgentError(f"Nothing can be merged into {chosen}: " + "; ".join(x["reason"] for x in plan["left_out"]))
    with orch.lock:
        open_merges = [p for p in _merges_of(orch, cluster_id) if p["status"] not in CLOSED]
        live = next((p for p in open_merges if p["merge"]["survivor"] == chosen), None)
        if live is None:
            for old in open_merges:  # one open merge per cluster: the steward's choice replaces the earlier proposal
                orch.reject(old["id"], person["name"], f"Superseded: {person['name']} chose {chosen} as the surviving material number")
            live = analysis._merge_proposal(snap, orch.cfg, _rebased(cluster, plan), {}, orch.cfg.policy)
            who = orch.cfg.profile.approver_for(live, orch.cfg.policy["approval_value_threshold"])
            if who:
                live["approval"]["approver"] = {"name": who["name"], "role": who["role"], "title": who["title"], "email": orch.cfg.profile.email(who)}
            orch.audit.log("proposal_created", actor=person["name"], proposal=live["id"], key=live["key"], type=live["type"], item=live["item"], qty=live["qty"], scope=live["scope"],
                           value=live["value"], risk=live["risk"], approval=live["approval"], flags=live["flags"])
        already = any(d["decision"] == "submitted" for d in live["decisions"])
        if not already:
            live["decisions"].append({"who": person["name"], "ts": clock.iso(), "decision": "submitted", "role": person["title"], "reason": note or f"Submitted for approval: merge into {chosen}"})
            orch.audit.log("merge_submitted", actor=person["name"], proposal=live["id"], key=live["key"], cluster=cluster_id, survivor=chosen, retire=plan["retire"], note=note)
        orch._save_one(live)
    return {"proposal": live["id"], "status": live["status"], "survivor": chosen, "retire": plan["retire"], "value_moved": plan["value_moved"], "approver": common.approver_of(live),
            "already_submitted": already, "link": f"/#/proposal/{live['id']}"}


def request_fields(new):
    """The four request fields as clean strings. The request must be an object, the description is required, and no field may be anything but a string
    (an object or a list must never reach the gate or the audit log)."""
    if not isinstance(new, dict):
        raise AgentError("The request must be a JSON object")
    return {k: common.text(new.get(k), k, required=(k == "description")) for k in REQUEST_FIELDS}


def check_material(orch, new):
    """Create gate, read-only: block, warn or allow with the matching existing material and the reasons. No audit row: the requester is still typing."""
    fields = request_fields(new)
    items, stock = analysis.cluster_inputs(orch.snapshot())
    try:
        return harmonize.check_new_material(fields, items, stock, None, orch.cfg.policy.get("harmonize"))
    except ValueError as e:
        raise AgentError(str(e))


def request_material(orch, new, person_ref="Priya Raman"):
    """Submit a new material request. A block is never submitted (use the existing material), a warn goes to the steward for review, an allow is cleared to create."""
    requester = common.get_person(orch.cfg.profile, person_ref)
    new = request_fields(new)
    res = check_material(orch, new)
    if res["decision"] == "block":
        return {"submitted": False, "request": None, "decision": "block", "state": "blocked", "use_instead": res["use_instead"], "result": res}
    request_id = "MR-" + idem_key("material_request", new.get("description"), new.get("manufacturer"), new.get("mpn"), orch.cfg.today)[:6]
    state = "steward_review" if res["decision"] == "warn" else "cleared"
    orch.audit.log("material_request", actor=requester["name"], request=request_id, decision=res["decision"], state=state, description=new.get("description"),
                   manufacturer=new.get("manufacturer"), mpn=new.get("mpn"), matches=[m["itemnum"] for m in res["matches"]], use_instead=res["use_instead"])
    return {"submitted": True, "request": request_id, "decision": res["decision"], "state": state, "use_instead": None, "result": res}


def recent_requests(orch, limit=8):
    seen, out = set(), []
    for r in reversed(orch.audit.read(100000, event="material_request")):
        if r["request"] in seen:
            continue
        seen.add(r["request"])
        out.append({"request": r["request"], "ts": r["ts"], "requester": r["actor"], "description": r.get("description"), "manufacturer": r.get("manufacturer"), "mpn": r.get("mpn"),
                    "decision": r["decision"], "state": r["state"], "matches": r.get("matches", [])})
    return out[:limit]
