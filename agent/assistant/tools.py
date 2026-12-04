"""The assistant's read-only tools: deterministic functions with typed inputs and typed results. None of them writes a record; the only side effect is the
read traffic the SAP and Maximo clients already audit. Every result carries the citations (proposal ids, SAP and Maximo document numbers, audit ids) it used."""
from agent import value as value_model

from . import workspace as ws
from .entities import norm
from .models import (AuditRef, Citation, ClusterMember, ClusterView, DocumentRef, ExecutionTrace, HealthReport, MaterialLookup, MaterialView, PolicyRule,
                     ProposalExplanation, ProposalList, ProposalRow, Reservation, StockRow, SystemHealth, ToolError, TraceResult, ValueCategory, ValueSummary)

TRANSFER_CATEGORIES = ("purchases_avoided", "working_capital_released", "critical_stockouts_prevented")
STATUS_GROUPS = {"waiting": ws.WAITING, "open": ws.OPEN, "approved": ws.APPROVED}
MAX_ROWS = 25
MAX_MATCHES = 8


def money(x):
    return f"${float(x or 0):,.2f}"


def proposal_href(pid):
    return f"/#/proposal/{pid}"


def cite_proposal(p):
    return Citation("proposal", p["id"], f"{p['id']} {p['item']} {p['type'].replace('_', ' ')}", proposal_href(p["id"]))


def cite_doc(pid, doc):
    kind = "sap_doc" if doc.system == "SAP" else "maximo_doc"
    return Citation(kind, doc.number, f"{doc.type} {doc.number}", f"/#/execution/{pid}", doc.system)


def cite_audit(pid, ref):
    return Citation("audit", ref.id, f"{ref.id} {ref.event}", f"/#/audit/{pid}")


def _dedupe(cites):
    seen, out = set(), []
    for c in cites:
        k = (c.kind, c.id)
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


class Tools:
    """Six read-only tools over one Workspace."""

    def __init__(self, orch, workspace=None):
        self.orch = orch
        self.ws = workspace or ws.Workspace(orch)
        self.cfg = orch.cfg
        self.profile = orch.cfg.profile

    # ------------------------------------------------------------------ shared helpers
    def _place(self, loc):
        return self.profile.place(loc["plant"], loc.get("sloc")) if loc else None

    def row(self, p):
        ap = (p.get("approval") or {}).get("approver") or {}
        waiting = p.get("status") in ws.WAITING and p.get("actionable")
        made = ws.day_of(p.get("created_at"))
        risk = p.get("risk") or {}
        return ProposalRow(id=p["id"], item=p["item"], description=p.get("description", ""), type=p["type"], status=p["status"], criticality=p.get("criticality", "C"),
                           risk_level=risk.get("level", "low"), risk_score=float(risk.get("score") or 0), summary=p.get("summary", ""), value=float(p.get("value") or 0),
                           qty=p.get("qty") or 0, from_place=self._place(p.get("from")), to_place=self._place(p.get("to")), approver=ap.get("name"),
                           approver_title=ap.get("title"), created_at=p.get("created_at"), waiting_days=(self.ws.today - made).days if waiting and made else None,
                           actionable=bool(p.get("actionable")), flags=list(p.get("flags") or []))

    def _plants_of(self, p):
        plants = {loc["plant"] for loc in (p.get("from"), p.get("to")) if loc}
        plants |= {l["plant"] for l in (p.get("merge") or {}).get("lines", [])}
        return plants

    def _activity_day(self, p):
        days = [ws.day_of(p.get("created_at"))] + [ws.day_of(d.get("ts")) for d in p.get("decisions", [])] + [ws.day_of((p.get("execution") or {}).get("finished_at"))]
        return max((d for d in days if d), default=None)

    # ------------------------------------------------------------------ 1. find proposals
    def find_proposals(self, plant=None, criticality=None, type=None, status=None, approver=None, decided_by=None, item=None, query=None,
                       since=None, until=None, limit=MAX_ROWS):
        """Filter the stored proposals. status: a stored status, or the groups waiting (a decision is outstanding), approved (decided, not executed) or open."""
        pool = self.ws.proposals()
        want = STATUS_GROUPS.get(status) or ((status,) if status else None)
        tokens = ws.query_tokens(query)
        s, u = (ws.day_of(since) if since else None), (ws.day_of(until) if until else None)
        keep = []
        for p in pool:
            if want and p["status"] not in want:
                continue
            if status == "waiting" and not p.get("actionable"):
                continue
            if plant and str(plant) not in self._plants_of(p):
                continue
            if criticality and p.get("criticality") != criticality:
                continue
            if type and p["type"] != type:
                continue
            if item and p["item"] != item:
                continue
            if approver and ((p.get("approval") or {}).get("approver") or {}).get("name") != approver:
                continue
            if decided_by and not any(d.get("who") == decided_by for d in p.get("decisions", [])):
                continue
            if tokens and not ws.text_matches(tokens, p["item"], p.get("description"), p.get("summary"), p.get("manufacturer")):
                continue
            day = self._activity_day(p)
            if (s and (not day or day < s)) or (u and (not day or day > u)):
                continue
            keep.append(p)
        keep.sort(key=lambda p: (-p["risk"]["score"], p["type"], p["item"]))
        rows = [self.row(p) for p in keep[:max(1, int(limit))]]
        filters = {k: v for k, v in dict(plant=plant, criticality=criticality, type=type, status=status, approver=approver, decided_by=decided_by, item=item,
                                         query=query, since=since, until=until).items() if v}
        return ProposalList(rows=rows, total=len(keep), filters=filters, citations=[cite_proposal(p) for p in keep[:len(rows)]])

    # ------------------------------------------------------------------ 2. explain a proposal
    def policy_rules(self, p):
        """Which policy rules apply to this proposal, mirroring agent.analysis.govern so the explanation never contradicts the stored verdict."""
        pol = self.cfg.policy
        if not p.get("actionable"):
            return [PolicyRule("informational", "Informational: no write is proposed, so nobody has to approve anything.")]
        rules = []
        if p["type"] == "duplicate_item":
            rules.append(PolicyRule("merge_requires_human", "Merging item masters moves stock between material numbers in SAP and Maximo and retires items: a human always approves."))
        thr = pol["approval_value_threshold"]
        if float(p.get("value") or 0) > thr:
            rules.append(PolicyRule("value_over_threshold", f"Value {money(p['value'])} is above the {money(thr).replace('.00', '')} approval threshold."))
        for crit in pol["always_approve_criticality"]:
            if p.get("criticality") == crit:
                rules.append(PolicyRule(f"criticality_{crit.lower()}", f"Criticality {crit} item: a human always approves."))
        if p["type"] == "requisition" and pol.get("requisition_requires_approval", True):
            rules.append(PolicyRule("requisition_commits_money", "A purchase commits money: a human approves it."))
        if not rules:
            ap = pol["auto_approve"]
            if (p.get("approval") or {}).get("auto_approvable"):
                rules.append(PolicyRule("auto_approvable", f"Auto-approvable under policy: criticality {p.get('criticality')}, {money(p['value'])} is within {money(ap['max_value']).replace('.00', '')}, "
                                                           f"{str(p.get('scope')).replace('_', '-')}. It stays a dry run until someone executes it."))
            else:
                rules.append(PolicyRule("default_human", "Default human-in-the-loop: only low-value C items inside one plant are auto-approvable."))
        return rules

    def _state(self, p):
        st, ap = p["status"], ((p.get("approval") or {}).get("approver") or {})
        last = p["decisions"][-1] if p.get("decisions") else None
        who = f"{last['who']}" + (f" ({last['role']})" if last and last.get("role") else "") if last else ""
        day = ws.day_of((last or {}).get("ts")) or ""
        if not p.get("actionable"):
            return f"Informational ({st}): the agent flags it, nothing is approved or executed."
        if st in ws.WAITING:
            if (p.get("approval") or {}).get("auto_approvable") and not p["approval"].get("required"):
                return "Auto-approvable under policy: no person has to decide; it stays a dry run until executed."
            days = ws.day_of(p.get("created_at"))
            made = days or ""
            age = f", {(self.ws.today - days).days} day(s) ago" if days and self.ws.today > days else ""
            return f"Proposed {made}{age} and waiting on {ap['name']} ({ap['title']}) for a decision." if ap else f"Proposed {made} and waiting for a decision."
        if st == "approved":
            return f"Approved by {who} on {day}; not executed yet."
        if st == "dry_run_done":
            return f"Approved by {who} on {day}; the dry run completed, not executed for real yet."
        if st == "executed":
            fin = ws.day_of((p.get("execution") or {}).get("finished_at")) or ""
            ok = ((p.get("execution") or {}).get("reconcile") or {}).get("ok")
            approver = next((d for d in p["decisions"] if d["decision"] == "approve"), last)
            return f"Approved by {approver['who']}, executed on {fin}" + ("; SAP and Maximo reconciled." if ok else "; reconciliation did not pass.")
        if st == "rejected":
            return f"rejected by {last['who']}" + (f" ({last['role']})" if last.get("role") else "") + f" on {day}: {last['reason']}" if last else "rejected."
        if st in ("failed", "compensated"):
            return f"Execution {st}: " + ("the postings were reversed." if st == "compensated" else "manual follow-up is needed.")
        return f"Status {st}."

    def _evidence(self, p):
        ev, out = p.get("evidence") or {}, []

        def pos(label, e):
            if e:
                out.append([label, f"{e['storeroom']} ({self.profile.place(self.cfg.by_sr[e['storeroom']]['plant'], self.cfg.by_sr[e['storeroom']]['sloc'])}): {e['curbal']} on hand, "
                                   f"{e['reserved']} reserved, {e['available']} available; safety stock {e['sstock']}, reorder point {e['minlevel']}, {e['in_transit']} in transit"])
        pos("Short position" if p["type"] != "eo_review" else "Position", ev.get("to"))
        pos("Source", ev.get("from"))
        if ev.get("trigger"):
            out.append(["Trigger", ev["trigger"].replace("_", " ")])
        if p.get("value"):
            out.append(["Value", f"{money(p['value'])} ({p['qty']} x {money(p.get('unit_cost'))})"])
        risk = p.get("risk") or {}
        if risk.get("wonum"):
            out.append(["Risk", f"{risk['level']} ({risk['score']}): {risk['wonum']} due in {risk['days_to_due']} day(s); supplier lead time {risk.get('lead_time_days')} day(s)"])
        if (p.get("cost") or {}).get("note"):
            out.append(["Cost", p["cost"]["note"]])
        if ev.get("drift"):
            d = ev["drift"]
            out.append(["Drift", f"Maximo {d['maximo']} vs SAP {d['sap']} (difference {d['delta']:+})"])
        if ev.get("eo"):
            out.append(["Idle stock", f"{ev['eo']['on_hand']} on hand, idle {ev['eo']['idle_months']} months, {money(ev['eo']['value'])} tied up"])
        if ev.get("duplicate"):
            d = ev["duplicate"]
            out.append(["Duplicate cluster", f"{d['cluster']}: survivor {d['survivor']}, confidence {d['confidence']}, " + ", ".join(i["itemnum"] for i in d["items"])])
        return out

    def explain_proposal(self, proposal_id):
        """Evidence, the policy rules that routed it, the approver, and where it stands now."""
        p = self.ws.proposal(proposal_id)
        if not p:
            raise ToolError(f"There is no proposal {proposal_id}.")
        ap = ((p.get("approval") or {}).get("approver") or {})
        waiting = p["status"] in ws.WAITING and p.get("actionable") and (p.get("approval") or {}).get("required", True)
        others = [self.row(o) for o in self.ws.proposals() if o["id"] != p["id"] and o["item"] == p["item"] and o["type"] != "rebook"]
        rules = self.policy_rules(p)
        return ProposalExplanation(
            proposal=self.row(p), headline=p.get("summary", ""), state=self._state(p),
            waiting_on={"name": ap["name"], "title": ap["title"], "role": ap["role"]} if waiting and ap else None,
            rules=rules, why=list(p.get("reasons") or []), evidence=self._evidence(p), work_orders=list((p.get("evidence") or {}).get("work_orders") or []),
            network=list((p.get("evidence") or {}).get("network") or []), decisions=[dict(d) for d in p.get("decisions", [])],
            planned_documents=dict(p.get("planned_documents") or {}), others=others, citations=[cite_proposal(p)])

    # ------------------------------------------------------------------ 3. look up a material
    def _members_of(self, clusters):
        out = {}
        for c in clusters:
            for m in c["members"]:
                out[m["itemnum"]] = (c, m["role"])
        return out

    def _cluster_view(self, c):
        merges = [p for p in self.ws.proposals() if p["type"] == "duplicate_item" and (p.get("merge") or {}).get("cluster") == c["id"]]
        merges.sort(key=lambda p: p["status"] == "executed")
        prop = merges[0] if merges else None
        members = [ClusterMember(m["itemnum"], m["role"], m["manufacturer"], m["mpn"], m["description"], m["on_hand"], [e["detail"] for e in m["evidence"][:2]]) for m in c["members"]]
        inter = list(dict.fromkeys(e["detail"] for e in c["evidence"] if e["type"] in ("interchange", "normalized_mpn", "exact_mpn")))[:8]
        return ClusterView(id=c["id"], kind=c["kind"], survivor=c["survivor"], confidence=c["confidence"], members=members, proposal=prop["id"] if prop else None,
                           proposal_status=prop["status"] if prop else None, interchange=inter)

    def _material(self, snap, item, members, plant=None, storeroom=None):
        it = snap.items[item]
        stock, resv, hold = [], [], None
        for (i, sr), v in sorted(snap.inv.items()):
            loc = self.cfg.by_sr[sr]
            if i != item or (plant and loc["plant"] != str(plant)) or (storeroom and sr != storeroom):
                continue
            hold = hold or v["criticality"]
            drift = v["sap_qty"] is not None and abs(v["sap_qty"] - (v["curbal"] + v["in_transit"])) > self.cfg.policy["reconcile_tolerance"]
            stock.append(StockRow(v["site"], sr, loc["plant"], loc["sloc"], self.profile.place(loc["plant"], loc["sloc"]), v["curbal"], v["reserved"], v["available"], v["in_transit"],
                                  v["sstock"], v["minlevel"], v["sap_qty"], drift))
            for d in snap.demand.get((i, sr), []):
                tags = self.ws.asset_tags_in(d.get("description"))
                resv.append(Reservation(d["wonum"], d["site"], sr, d["status"], float(d["qty"]), d["due_date"], d["days_to_due"], d["description"], tags[0] if tags else None))
        c, role = members.get(item, (None, None))
        return MaterialView(itemnum=item, description=it["description"], manufacturer=it["manufacturer"], mpn=it["mpn"], status=it["status"] or "ACTIVE", criticality=hold,
                            sap_material=self.cfg.material(item), uom=self.cfg.uom(item), stock=stock, total_on_hand=sum(s.on_hand for s in stock),
                            total_available=sum(s.available for s in stock), reservations=resv, cluster=c["id"] if c else None, cluster_role=role,
                            proposals=[p["id"] for p in self.ws.proposals_for_items([item]) if p["type"] != "rebook"])

    def lookup_material(self, itemnum=None, asset=None, query=None, plant=None, storeroom=None, focus="overview"):
        """One material across SAP and Maximo: identity, stock by plant and storage location, open reservations, duplicates and interchange."""
        snap = self.ws.snapshot()
        clusters = self.ws.clusters()
        by_item = {norm(i): i for i in snap.items}
        if itemnum:
            found = by_item.get(norm(itemnum))
            if not found:
                raise ToolError(f"There is no item {itemnum} in the Maximo item master.")
            items = [found]
        elif asset:
            items = self.ws.asset_items(asset, query or "")
            if not items:
                raise ToolError(f"No spare part is linked to asset {asset} through work orders or item descriptions.")
        elif query:
            items = [i["itemnum"] for i in self.ws.find_items(query)]
            if not items:
                raise ToolError(f"No item matches {query!r}.")
        else:
            raise ToolError("Name an item number, an asset tag or a part description to look up.")
        members = self._members_of(clusters)
        views = [self._material(snap, i, members, plant, storeroom) for i in items[:MAX_MATCHES]]
        cids = list(dict.fromkeys(members[i][0]["id"] for i in items if i in members))
        views_c = [self._cluster_view(c) for c in clusters if c["id"] in cids] if focus == "duplicates" or len(items) == 1 else []
        cites = [Citation("item", v.itemnum, f"{v.itemnum} {v.description}", "/#/overview") for v in views]
        pids = {pid for v in views for pid in v.proposals}
        for c in views_c:
            if c.proposal:
                pids.add(c.proposal)
        cites += [cite_proposal(p) for p in self.ws.proposals() if p["id"] in pids]
        note = ""
        if focus == "duplicates" and not views_c:
            note = "No duplicates or interchangeable parts were found for this item."
        if len(items) > MAX_MATCHES:
            note = (note + " " if note else "") + f"{len(items)} items match; the first {MAX_MATCHES} are shown."
        return MaterialLookup(focus=focus, query=" ".join(x for x in (itemnum, asset, query) if x), matches=views, clusters=views_c, note=note, citations=_dedupe(cites))

    # ------------------------------------------------------------------ 4. trace an execution
    def _audit_summary(self, r):
        ev = r["event"]
        if ev == "decision":
            return f"{r.get('decision')} by {r['actor']}" + (f" ({r['role']})" if r.get("role") else "") + f": {r.get('reason', '')}"
        if ev == "step":
            doc = r.get("doc") or {}
            return f"{r.get('system')} {r.get('step')} {r.get('status')}" + (f" {doc.get('type')} {doc.get('number')}" if doc.get("number") else "")
        if ev == "execution_started":
            return f"Execution started ({'dry run' if r.get('dry_run') else 'live'}), attempt {r.get('attempt')}"
        if ev == "execution_finished":
            return f"Execution finished: {r.get('status')}"
        if ev == "proposal_created":
            return f"Proposed {r.get('type')} {r.get('item')} x {r.get('qty')}"
        return ev.replace("_", " ")

    def _trace_one(self, p):
        ex = p.get("execution") or {}
        steps = ex.get("steps") or []
        docs, seen = [], set()
        for s in steps:
            d = s.get("doc")
            if d and d.get("number") and (s["system"], d["type"], d["number"]) not in seen:
                seen.add((s["system"], d["type"], d["number"]))
                docs.append(DocumentRef(s["system"], d["type"], str(d["number"]), d.get("year"), s["step"]))
        audit = [AuditRef(ws.audit_ref(r), r["ts"], r["event"], r["actor"], self._audit_summary(r)) for r in self.ws.audit_rows(p["id"])]
        status = ex.get("status") or "none"
        rec = ex.get("reconcile")
        if not steps:
            msg = f"{p['id']} has not been executed: no dry run and no postings exist for it yet (status {p['status']})."
        elif status == "completed":
            msg = ("Posted and reconciled: SAP and Maximo agree on the quantities moved." if (rec or {}).get("ok") else "Posted, but the reconciliation of SAP and Maximo did not pass.")
        elif status == "dry_run":
            msg = "Dry run only: nothing was posted to SAP or Maximo."
        elif status == "compensated":
            msg = "A leg failed and the earlier postings were reversed (compensated); the net effect is nil. See the steps below."
        else:
            msg = f"Execution {status}: see the failed step and the audit entries."
        row = self.row(p)
        cites = [cite_proposal(p)] + [cite_doc(p["id"], d) for d in docs] + [cite_audit(p["id"], a) for a in audit if a.event in ("decision", "execution_started", "execution_finished")]
        trimmed = [{k: s.get(k) for k in ("n", "step", "system", "action", "status", "doc", "detail", "before", "after")} for s in steps]
        return ExecutionTrace(proposal=row, status=status, dry_run=ex.get("dry_run"), attempt=ex.get("attempt") or 0, started_at=ex.get("started_at"), finished_at=ex.get("finished_at"),
                              documents=docs, steps=trimmed, reconcile=rec, audit=audit, message=msg, citations=_dedupe(cites))

    def trace_execution(self, proposal_id=None, item=None, asset=None, query=None, limit=3):
        """What was posted for a proposal: SAP and Maximo documents, the reconciliation, and the audit entries, by proposal id, item or asset tag."""
        if proposal_id:
            p = self.ws.proposal(proposal_id)
            if not p:
                raise ToolError(f"There is no proposal {proposal_id}.")
            cands = [p]
        else:
            if item:
                items = [item]
            elif asset:
                items = self.ws.asset_items(asset, query or "")
            elif query:
                items = [i["itemnum"] for i in self.ws.find_items(query)]
            else:
                raise ToolError("Name a proposal id, an item number or an asset tag to trace.")
            cands = [p for p in self.ws.proposals_for_items(items) if p["type"] != "rebook"]
            if not cands:
                raise ToolError("No proposal involves " + " / ".join(filter(None, (item, asset, query))) + ".")
        rank = {"executed": 0, "compensated": 1, "failed": 2, "dry_run_done": 3}
        cands.sort(key=lambda p: (rank.get(p["status"], 9), "".join(reversed((p.get("execution") or {}).get("finished_at") or "")), p["id"]))
        ran = [p for p in cands if (p.get("execution") or {}).get("steps")]
        chosen = (ran or cands[:1])[:max(1, int(limit))]
        traces = [self._trace_one(p) for p in chosen]
        note = "" if ran else "None of these proposals has been executed yet."
        return TraceResult(traces=traces, note=note, citations=_dedupe([c for t in traces for c in t.citations]))

    # ------------------------------------------------------------------ 5. value record
    def value_record(self, plant=None, since=None, until=None):
        """The value record (executed and reconciled outcomes versus recommended), optionally for one receiving plant and a window of execution dates."""
        s, u = (ws.day_of(since) if since else None), (ws.day_of(until) if until else None)
        keep = []
        for p in self.ws.proposals():
            if plant:
                dest = {p["to"]["plant"]} if p.get("to") else self._plants_of(p)
                if str(plant) not in dest:
                    continue
            if p["status"] == "executed" and (s or u):
                day = ws.day_of((p.get("execution") or {}).get("finished_at"))
                if not day or (s and day < s) or (u and day > u):
                    continue
            keep.append(p)
        v = value_model.compute(keep)
        cats, outcomes = [], []
        for key, c in v["categories"].items():
            cats.append(ValueCategory(key, c["label"], c["executed"]["count"], c["executed"]["value"], c["recommended"]["count"], c["recommended"]["value"],
                                      c["pending"]["count"], c["pending"]["value"]))
            for r in c["proposals"]:
                if r["counted"]:
                    p = next(x for x in keep if x["id"] == r["id"])
                    outcomes.append({"id": r["id"], "item": r["item"], "category": key, "value": r["counted_value"], "finished_at": (p.get("execution") or {}).get("finished_at")})
        moved = [c for c in cats if c.key in TRANSFER_CATEGORIES]
        label = "all time" if not (s or u) else f"{since or 'the start'} to {until or self.ws.today}"
        cites = [Citation("value", "VALUE", "Value record", "/#/value")] + [cite_proposal(p) for p in keep if p["id"] in {o["id"] for o in outcomes}]
        return ValueSummary(window=label, plant=str(plant) if plant else None, plant_name=self.profile.plant_name(plant) if plant else None, categories=cats,
                            executed_count=v["totals"]["executed"]["count"], executed_value=v["totals"]["executed"]["value"], recommended_count=v["totals"]["recommended"]["count"],
                            recommended_value=v["totals"]["recommended"]["value"], moved_instead_of_bought=round(sum(c.executed_value for c in moved), 2),
                            moved_count=sum(c.executed_count for c in moved), outcomes=outcomes, basis=v["basis"], citations=cites)

    # ------------------------------------------------------------------ 6. connection health
    def connection_health(self):
        c = self.orch.connections()
        systems = [SystemHealth(s["name"], s["mode"], bool(s["healthy"]), s.get("latency_ms"), s.get("detail", "")) for s in c["systems"]]
        return HealthReport(systems=systems, execute_allowed_real=bool(c["execute_allowed_real"]),
                            citations=[Citation("system", s.name, f"{s.name} ({s.mode})", "/#/connections", "SAP" if "SAP" in s.name else "MAXIMO") for s in systems])

