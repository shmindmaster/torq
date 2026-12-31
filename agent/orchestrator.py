"""Orchestrator: scan -> detect -> propose -> govern -> (human decision) -> execute -> audit.
The CLI and the web console both call these methods."""
import copy
import datetime as dt
import logging
import os
import shutil
import threading

from . import clock, episodes, exceptions, guardrails, harmonize, job, runbooks, trace, value
from .analysis import Snapshot, analyze, cluster_inputs, find_clusters
from .clients import Maximo, Sap
from .config import Config
from .executor import ExecError, Executor
from .onboarding.netguard import refuse_demo_write
from .store import Audit, Ledger, ProposalStore

log = logging.getLogger(__name__)
KEEP = ("approved", "rejected", "executed", "dry_run_done", "failed", "compensated")


class AgentError(Exception):
    pass


class Orchestrator:
    def __init__(self, cfg=None, allow_real_execute=True):
        self.cfg = cfg or Config()
        rd = self.cfg.runtime_dir
        self.audit = Audit(os.path.join(rd, "audit.jsonl"))
        self.ledger = Ledger(os.path.join(rd, "ledger.jsonl"))
        self.store = ProposalStore(os.path.join(rd, "proposals.json"))
        self.sap, self.maximo = Sap(self.cfg, self.audit), Maximo(self.cfg, self.audit)
        self.allow_real_execute = allow_real_execute
        self.lock = threading.RLock()
        self.executor = Executor(self.cfg, self.maximo, self.sap, self.audit, self.ledger, on_update=self._save_one)

    # ------------------------------------------------------------ storage
    def _save_one(self, p):
        with self.lock:
            d = self.store.load()
            d[p["id"]] = p
            self.store.save(d)

    def get(self, pid):
        p = self.store.load().get(pid)
        if not p:
            raise AgentError(f"Unknown proposal {pid}")
        return p

    def chain(self, p):
        """The ten-step chain strip for a transfer proposal (derived from the stored state)."""
        from .fulfilment import chain
        return chain(p, lambda i: self.store.load().get(i)) if p.get("type") == "transfer" else None

    def job(self, p):
        """Job view: every real step with owner type, state, recorded audit time/person, and whose turn it is.
        None when it cannot be built: the view is read-only and must never turn a proposal, approve or execute response into an error."""
        try:
            return job.build(p, self.audit.rows_since_start(), policy=self.cfg.policy, profile=self.cfg.profile)
        except Exception:  # noqa: BLE001
            log.exception("job view for proposal %s could not be built", (p or {}).get("id"))
            return None

    def with_chain(self, p):
        out = {**p, "job": self.job(p)}
        if p.get("type") == "transfer":
            out["chain"] = self.chain(p)
        return out

    def proposals(self):
        rows = sorted(self.store.load().values(), key=lambda p: (-p["risk"]["score"], p["type"], p["item"]))
        by_s, by_t = {}, {}
        for p in rows:
            by_s[p["status"]] = by_s.get(p["status"], 0) + 1
            by_t[p["type"]] = by_t.get(p["type"], 0) + 1
        return {"proposals": rows, "counts": {"total": len(rows), "by_status": by_s, "by_type": by_t}}

    # ------------------------------------------------------------ scan
    def snapshot(self):
        return Snapshot(self.cfg, self.maximo, self.sap)

    def scan(self, actor=None):
        with self.lock:
            self.audit.log("scan_started", actor=actor, sap=self.cfg.sap_base, maximo=self.cfg.maximo_base)
            snap = self.snapshot()
            res = analyze(snap, self.cfg)
            old, new = self.store.load(), {}
            for p in res["proposals"]:
                prev = old.get(p["id"])
                if prev and prev["status"] in KEEP:
                    new[p["id"]] = prev
                    continue
                if prev:
                    p["decisions"] = prev.get("decisions", [])
                else:
                    self.audit.log("proposal_created", actor=actor, proposal=p["id"], key=p["key"], type=p["type"], item=p["item"], qty=p["qty"],
                                   scope=p["scope"], value=p["value"], risk=p["risk"], approval=p["approval"], flags=p["flags"])
                new[p["id"]] = p
            for pid, prev in old.items():  # keep history of anything acted on, drop stale open proposals
                if pid not in new and (prev["status"] in KEEP or prev.get("decisions") or prev.get("type") == "rebook"):
                    new[pid] = prev
            self.store.save(new)
            self.audit.log("scan_completed", actor=actor, proposals=len(res["proposals"]), items=len({k[0] for k in snap.inv}), records=len(snap.inv))
            return self.proposals()

    # ------------------------------------------------------------ decisions
    def _decide(self, p, who, decision, reason):
        role = self.cfg.profile.role_title(who)
        p["decisions"].append({"who": who, "ts": clock.iso(), "decision": decision, "reason": reason, **({"role": role} if role else {})})
        self.audit.log("decision", actor=who, proposal=p["id"], key=p["key"], decision=decision, reason=reason, **({"role": role} if role else {}))

    def approve(self, pid, who, reason="", execute=False, dry_run=True):
        with self.lock:
            p = self.get(pid)
            if not p["actionable"]:
                raise AgentError(f"{p['type']} is informational: nothing to approve")
            if p["status"] in ("executed", "rejected"):
                raise AgentError(f"Proposal is already {p['status']}")
            if who.startswith("policy:") and not p["approval"]["auto_approvable"]:
                raise AgentError("Policy may only auto-approve proposals that meet the auto-approve rules; this one needs a human")
            self._decide(p, who, "approve", reason or "approved")
            p["status"] = "approved"
            self._save_one(p)
        return self.execute(pid, who, dry_run) if execute else p

    def reject(self, pid, who, reason):
        with self.lock:
            p = self.get(pid)
            if p["status"] == "executed":
                raise AgentError("Already executed; reverse it with a new transfer instead")
            self._decide(p, who, "reject", reason or "rejected")
            p["status"] = "rejected"
            self._save_one(p)
            return p

    def execute(self, pid, who, dry_run=True):
        with self.lock:
            p = self.get(pid)
            if not p["decisions"] or p["decisions"][-1]["decision"] != "approve":
                raise AgentError("Not approved: an approve decision is required before execution")
            if not dry_run and not self.allow_real_execute and "real" in (self.cfg.mode("sap"), self.cfg.mode("maximo")):
                raise AgentError("Started without --allow-real-execute while a real system is configured: only dry runs are allowed")
            try:
                self.executor.execute(p, who, dry_run)
                if not dry_run and getattr(self, "fault", None):
                    self.fault = None  # the armed fault is consumed by the next real execution
            except ExecError as e:
                self.audit.log("execution_refused", actor=who, proposal=pid, reason=str(e))
                raise AgentError(str(e))
            self._save_one(p)
            return p

    def auto_run(self, execute=False, actor="policy:auto-approve"):
        """Approve everything policy allows. Stays dry-run unless execute=True."""
        out = []
        for p in list(self.proposals()["proposals"]):
            if p["status"] == "auto_approvable":
                out.append(self.approve(p["id"], actor, "auto-approved by policy", execute=True, dry_run=not execute))
        return out

    # ------------------------------------------------------------ console views
    def overview(self):
        with self.lock:
            snap = self.snapshot()
            res = analyze(snap, self.cfg)
        srs = [{**self.cfg.loc(s["storeroom"]), "label": self.cfg.profile.place(s["plant"], s["sloc"])} for s in self.cfg.storerooms]
        rows = []
        for item in sorted(snap.items):
            cells = {}
            for s in srs:
                v = snap.inv.get((item, s["storeroom"]))
                if v:
                    cells[s["storeroom"]] = {**{k: v[k] for k in ("curbal", "reserved", "available", "in_transit", "sstock", "minlevel", "maxlevel", "sap_qty")},
                                             "status": res["cells"][(item, s["storeroom"])]}
            if not cells:
                continue
            first = snap.inv[(item, next(iter(cells)))]
            rows.append({"itemnum": item, "description": snap.items[item]["description"], "criticality": first["criticality"], "unit_cost": first["unit_cost"],
                         "flags": res["flags"].get(item, []), "cells": cells})
        stored = self.proposals()["proposals"]
        return {"as_of": str(snap.today), "storerooms": srs, "rows": rows,
                "summary": {"items": len(rows), "short": sum(1 for s in res["cells"].values() if s == "short"), "proposals": len(stored),
                            "open_exceptions": len([p for p in stored if p["status"] in ("proposed", "auto_approvable", "blocked")])}}

    def value(self):
        """R3 Value record: executed and reconciled outcomes next to what was recommended."""
        return value.compute(list(self.store.load().values()))

    def drift(self):
        """Reconciliation drift view: SAP vs Maximo balances per material and storeroom. Read-only: one snapshot, no writes, no lock."""
        from . import drift as drift_mod
        snap = self.snapshot()
        return drift_mod.build(snap, self.cfg, list(self.store.load().values()), self.audit.read(100000))

    def clusters(self):
        """Master Data view: live harmonization clusters, each linked to its merge proposal, plus the merges already executed."""
        snap = self.snapshot()
        found = find_clusters(snap)
        stored = list(self.store.load().values())
        merges = [p for p in stored if p.get("type") == "duplicate_item"]
        by_cluster = {p["merge"]["cluster"]: p for p in merges if p["status"] != "executed"}
        rows = []
        for c in found:
            p = by_cluster.get(c["id"])
            rows.append({**c, "proposal": p["id"] if p else None, "proposal_status": p["status"] if p else None})
        done = [{"proposal": p["id"], "survivor": p["merge"]["survivor"], "retired": p["merge"]["retire"], "value": p["value"], "qty": p["qty"]} for p in merges if p["status"] == "executed"]
        conf = [c for c in rows if c["kind"] == "confirmed"]
        return {"as_of": str(snap.today), "clusters": rows, "merged": done,
                "summary": {"clusters": len(conf), "review": len(rows) - len(conf), "duplicate_items": sum(len(c["retire"]) for c in conf),
                            "duplicate_value": round(sum(c["duplicate_value"] for c in conf), 2), "merged": len(done)}}

    def check_material(self, new, actor=None):
        """Create gate (R1.5): block, warn or allow a new material request against the live item master."""
        snap = self.snapshot()
        items, stock = cluster_inputs(snap)
        try:
            res = harmonize.check_new_material(new, items, stock, None, self.cfg.policy.get("harmonize"))
        except ValueError as e:
            raise AgentError(str(e))
        self.audit.log("material_check", actor=actor, decision=res["decision"], description=new.get("description"), manufacturer=new.get("manufacturer"), mpn=new.get("mpn"),
                       use_instead=res["use_instead"], matches=[m["itemnum"] for m in res["matches"]])
        return res

    def exceptions(self):
        return exceptions.review(self.store.load().values())

    # ------------------------------------------------------------ guardrails
    def guardrails(self):
        return {"values": guardrails.values(self.cfg.policy), "fields": guardrails.FIELDS, "defaults": guardrails.values(self._shipped_policy()),
                "overridden": os.path.isfile(os.path.join(self.cfg.runtime_dir, guardrails.OVERRIDE))}

    def _shipped_policy(self):
        from .config import CONFIG_DIR, load_json
        return load_json(os.path.join(CONFIG_DIR, "policy.json"))

    def _merged(self, changes):
        try:
            return guardrails.merged(self.cfg.policy, changes)
        except ValueError as e:
            raise AgentError(str(e))

    def guardrails_preview(self, changes):
        """What-if: analyse the live snapshot under the current and under the changed policy and compare where each proposal goes. Nothing is stored."""
        alt = self._merged(changes)
        with self.lock:
            snap = self.snapshot()
            base = analyze(snap, self.cfg)["proposals"]
            cfg2 = copy.copy(self.cfg)
            cfg2.policy = alt
            res = guardrails.compare(base, analyze(snap, cfg2)["proposals"])
        return {**res, "values_before": guardrails.values(self.cfg.policy), "values_after": guardrails.values(alt)}

    def guardrails_save(self, changes, who, reason):
        refuse_demo_write("guardrails", AgentError)
        if not (reason or "").strip():
            raise AgentError("A reason is required to change a guardrail")
        alt = self._merged(changes)
        before, after = guardrails.values(self.cfg.policy), guardrails.values(alt)
        diff = [k for k in after if after[k] != before[k]]
        role = self.cfg.profile.role_title(who)
        with self.lock:
            if diff:
                self.cfg.policy = alt
                guardrails.save_override(self.cfg.runtime_dir, alt)
            self.audit.log("guardrails_saved", actor=who, reason=reason.strip(), changed=diff, before={k: before[k] for k in diff}, after={k: after[k] for k in diff}, **({"role": role} if role else {}))
        if diff:
            self.scan(who)  # re-score the inbox under the new policy
        return {"changed": diff, **self.guardrails()}

    def trace(self, pid):
        """Run detail: the latest execution's steps with the calls each made (see agent/trace.py)."""
        return trace.build(self.get(pid), self.audit.read(10 ** 7, pid))

    def episodes(self):
        """Episode picker: each episode with the open proposals its steps act on (the same proposals the inbox lists) and the approver the roles name."""
        stored = list(self.store.load().values())
        out = []
        for e in episodes.EPISODES:
            keys = {(s["item"], s["type"]) for s in e["steps"] if s["op"] in ("run", "reject", "absent", "present", "policy_refused") and "item" in s}
            keys |= {(i, "transfer") for i in e["items"] if e["id"] == "E7" and i == "GSK-SPW-150"}
            props = [p for p in stored if (p["item"], p["type"]) in keys and p["type"] not in ("rebook",)]
            props.sort(key=lambda p: (p["item"], p["type"]))
            rows = [{"id": p["id"], "item": p["item"], "type": p["type"], "status": p["status"], "value": p["value"], "actionable": p["actionable"],
                     "approver": (p.get("approval") or {}).get("approver"), "summary": p["summary"]} for p in props]
            out.append({**{k: e[k] for k in ("id", "name", "case", "items", "sap_transactions", "movements", "route", "proof")},
                        "materials": episodes.real_materials(e["id"]), "proposals": rows, "ready": any(r["actionable"] and r["status"] in ("proposed", "auto_approvable", "approved") for r in rows)})
        return {"episodes": out, "mode": {"sap": self.cfg.mode("sap"), "maximo": self.cfg.mode("maximo")}}

    def reset_episode(self, eid, actor=None, execute=False):
        """Back to an episode's start. Mock: the whole demo data set is reset and rescanned (episodes share the mock data). Real SAP: the 561/562 plan that aligns SAP to
        Maximo for this episode's materials; a dry run unless the console was started with --allow-real-execute and execute is true."""
        from . import align
        if eid not in {e["id"] for e in episodes.EPISODES}:
            raise AgentError(f"Unknown episode {eid!r}")
        if self.cfg.mode("sap") == "mock":
            self.reset_demo(actor, episode=eid)
            self.scan(actor)
            return {"episode": eid, "mode": "mock", "reset": True}
        if execute and not self.allow_real_execute:
            raise AgentError("Started without --allow-real-execute: the real SAP reset can only be previewed")
        with self.lock:
            out = align.run(self.cfg, self.sap, self.maximo, eid, bool(execute))
        self.audit.log("episode_reset", actor=actor, episode=eid, executed=bool(execute), differences=len(out["plan"]["diffs"]), posted=len(out["posted"]))
        return {"episode": eid, "mode": "real", "reset": bool(execute), "dry_run": not execute, "plan": out["plan"], "posted": out["posted"],
                "command": f"python -I sap_align.py --episode {eid}" + (" --execute" if execute else "")}

    # ------------------------------------------------------------ demo fault (E10)
    FAULT_OPS = {"create": "create the INVUSE", "complete": "complete the INVUSE", "adjust": "adjust a balance", "item_status": "change an item status"}

    def arm_fault(self, op, actor=None):
        """DEMO FAULT: make the next Maximo write of this kind fail so the compensation can be shown live. Mock Maximo only; the mock's admin endpoint is the only thing touched."""
        if self.cfg.mode("maximo") != "mock":
            raise AgentError("The demo fault only exists on the mock Maximo; this console points at a real Maximo")
        if op not in self.FAULT_OPS:
            raise AgentError(f"Unknown demo fault {op!r}; choose one of {', '.join(sorted(self.FAULT_OPS))}")
        self.maximo.s.post(self.maximo.base + "/_admin/fail_next", json={"op": op, "count": 1}, timeout=30)
        self.fault = {"op": op, "armed_at": clock.iso(), "by": actor}
        self.audit.log("demo_fault_armed", actor=actor, op=op, note="DEMO FAULT on the mock Maximo; not a real failure")
        return self.fault_status()

    def fault_status(self):
        f = getattr(self, "fault", None)
        return {"armed": f, "label": f"DEMO FAULT: the next Maximo INVUSE {f['op']} call fails" if f else "", "ops": self.FAULT_OPS}

    def connections(self):
        sap, mx = self.sap.health(), self.maximo.health()
        return {"systems": [{"name": "SAP S/4HANA", "mode": self.cfg.mode("sap"), "base_url": self.cfg.sap_base, **sap},
                            {"name": "IBM Maximo Manage", "mode": self.cfg.mode("maximo"), "base_url": self.cfg.maximo_base, **mx}],
                "execute_allowed_real": self.allow_real_execute}

    def reset_demo(self, actor=None, episode=None):
        with self.lock:
            for sysname, cl in (("sap", self.sap), ("maximo", self.maximo)):
                if self.cfg.mode(sysname) == "mock":
                    cl.s.post(cl.base + "/_admin/reset", json={"episode": episode}, timeout=60).raise_for_status()
            shutil.rmtree(os.path.join(self.cfg.runtime_dir, "fulfilment"), ignore_errors=True)
            shutil.rmtree(os.path.join(self.cfg.runtime_dir, "docs"), ignore_errors=True)
            if os.path.isfile(os.path.join(self.cfg.runtime_dir, guardrails.OVERRIDE)):  # a demo reset also returns the guardrails to the shipped policy
                os.remove(os.path.join(self.cfg.runtime_dir, guardrails.OVERRIDE))
                self.cfg.policy = self._shipped_policy()
            for f in ("proposals.json", "ledger.jsonl"):
                path = os.path.join(self.cfg.runtime_dir, f)
                if os.path.exists(path):
                    os.remove(path)
            self.audit.log("demo_reset", actor=actor, episode=episode)
