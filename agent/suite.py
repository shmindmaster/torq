"""Batch Test: runs the episodes (agent/episodes.py) through the same orchestrator calls the console uses and reports a pass/fail grid.

run_all/run_episode reset the mock systems before each episode and really execute (mock SAP + mock Maximo only). precheck is the real-mode variant: it
resets nothing, posts nothing, and only checks with dry runs that every episode's proposals exist and plan cleanly."""
import time

from . import value
from .orchestrator import AgentError

OPEN = ("proposed", "auto_approvable", "approved", "dry_run_done", "blocked")


def _find(o, item, typ, statuses=OPEN):
    return next((p for p in o.proposals()["proposals"] if p["item"] == item and p["type"] == typ and p["status"] in statuses), None)


def _dig(p, path):
    for k in path.split("."):
        p = (p or {}).get(k)
    return p


def _count(p, code, status="ok"):
    return sum(1 for s in p["execution"]["steps"] if s["step"] == code and s["status"] == status)


def _check_run(p, before, expect):
    """Compares what was expected with what the executed proposal shows. Returns (expected, actual) dicts that differ only where a check failed."""
    exp, act = dict(expect), {}
    act["status"] = p["status"] if p["status"] in ("executed", "rejected", "compensated", "failed", "dry_run_done") else p["status"]
    if "attempt" in expect:
        act["attempt"] = p["execution"]["attempt"]
    if "step_counts" in expect:
        act["step_counts"] = {c: _count(p, c) for c in expect["step_counts"]}
    if "compensated" in expect:
        act["compensated"] = [c for c in expect["compensated"] if _count(p, c, "compensated")]
    if "evidence" in expect:
        act["evidence"] = {k: _dig(before["evidence"], k) for k in expect["evidence"]}
    if "flags" in expect:
        act["flags"] = [f for f in expect["flags"] if f in before["flags"]]
    if "approval_required" in expect:
        act["approval_required"] = bool(before["approval"]["required"])
    if "category" in expect:
        act["category"] = value.classify(p) if value.is_outcome(p) else None
    if "documents" in expect:
        act["documents"] = [d["name"] for d in p.get("documents", [])]
    if "notifications" in expect:
        act["notifications"] = len((p.get("execution") or {}).get("notifications", []))
    if "valuation" in expect:
        act["valuation"] = bool(p.get("valuation"))
    if "transfer_plants" in expect:
        act["transfer_plants"] = [p["from"]["plant"], p["to"]["plant"]]
    if expect.get("price_difference_nonzero"):
        act["price_difference_nonzero"] = abs((p.get("valuation") or {}).get("price_difference", 0)) > 0.004
    if expect.get("controller_copied"):
        act["controller_copied"] = any("Elaine Cho" in (n.get("cc") or "") for n in (p.get("execution") or {}).get("notifications", []))
    return exp, act


def _equal(exp, act):
    for k, v in exp.items():
        a = act.get(k)
        if k == "step_counts":
            if any(a.get(c, 0) < n for c, n in v.items()):
                return False
        elif k in ("documents", "compensated", "flags"):
            if sorted(a or []) != sorted(v):
                return False
        elif k == "evidence":
            if any(a.get(c) != n for c, n in v.items()):
                return False
        elif a != v:
            return False
    return True


def _step(o, st, ctx):
    op, exp = st["op"], st.get("expect", {})
    if op == "run":
        p = _find(o, st["item"], st["type"])
        if not p:
            return False, exp, {"error": f"no open {st['type']} proposal for {st['item']}"}
        before = {"evidence": p["evidence"], "flags": p["flags"], "approval": p["approval"]}
        try:
            r = o.approve(p["id"], st["actor"], st["comment"], execute=True, dry_run=False)
        except AgentError as e:
            return False, exp, {"status": "refused", "error": str(e)}
        ctx["runs"][st.get("name") or f"{st['type']} {st['item']}"] = ctx["runs"][f"{st['type']} {st['item']}"] = r
        e, a = _check_run(r, before, exp)
        return _equal(e, a), e, a
    if op == "retry":
        p = ctx["runs"][st["of"]]
        r = o.execute(p["id"], st["actor"], dry_run=False)
        ctx["runs"][st["of"]] = r
        e, a = _check_run(r, {"evidence": {}, "flags": [], "approval": {"required": False}}, exp)
        return _equal(e, a), e, a
    if op == "replay":
        p = ctx["runs"][st["of"]]
        n = len(p["execution"]["steps"])
        try:
            o.execute(p["id"], st["actor"], dry_run=False)
            return False, exp, {"refused": False}
        except AgentError:
            same = len(o.get(p["id"])["execution"]["steps"]) == n
            return same, exp, {"refused": True, "no_new_steps": same}
    if op == "reject":
        p = _find(o, st["item"], st["type"])
        r = o.reject(p["id"], st["actor"], st["reason"])
        a = {"status": r["status"], "reason": r["decisions"][-1]["reason"]}
        return a["status"] == exp["status"] and bool(a["reason"]), exp, a
    if op == "gate":
        r = o.check_material(st["body"], "suite")
        a = {"decision": r["decision"], "use_instead": r["use_instead"]}
        return all(a.get(k) == v for k, v in exp.items()), exp, a
    if op == "fault":
        r = o.arm_fault(st["fault"], "suite")
        a = {"armed": (r["armed"] or {}).get("op")}
        return a["armed"] == exp["armed"], exp, a
    if op == "auto":
        res = o.auto_run(execute=True)
        done = sorted(p["item"] for p in res if p["status"] == "executed")
        a = {"executed_items": [i for i in exp["executed_items"] if i in done]}
        return a["executed_items"] == exp["executed_items"], exp, a
    if op == "policy_refused":
        p = _find(o, st["item"], st["type"])
        try:
            o.approve(p["id"], "policy:auto-approve", "auto", execute=False, dry_run=True)
            return False, exp, {"refused": False}
        except AgentError:
            return True, exp, {"refused": True}
    if op in ("absent", "present"):
        p = _find(o, st["item"], st["type"], OPEN + ("info",))
        a = {"present": p is not None}
        if "actionable" in exp:
            a["actionable"] = p["actionable"] if p else None
        return all(a.get(k) == v for k, v in exp.items()), exp, a
    if op == "rescan":
        o.scan("suite")
        return True, exp, {}
    if op == "valuation_factor":
        o.cfg.mapping["valuation_factor"] = st["factor"]
        return True, exp, {}
    raise ValueError(f"unknown episode step {op}")


def _documents(ctx):
    out = []
    for r in {id(x): x for x in ctx["runs"].values()}.values():
        out += [f"{s['doc']['type']} {s['doc']['number']}" for s in r["execution"]["steps"] if s.get("doc") and s["status"] == "ok"]
    return list(dict.fromkeys(out))


def run_episode(o, ep, http=None, mx_url=None, cfg=None, reset=True):
    t0 = time.time()
    if reset:
        o.reset_demo("suite", episode=ep["id"])
        o.cfg.mapping.pop("valuation_factor", None)
    o.scan("suite")
    ctx, steps = {"runs": {}}, []
    for st in ep["steps"]:
        try:
            ok, exp, act = _step(o, st, ctx)
        except Exception as e:  # noqa: BLE001
            ok, exp, act = False, st.get("expect", {}), {"error": f"{type(e).__name__}: {e}"}
        steps.append({"name": st.get("name", st["op"]), "op": st["op"], "ok": bool(ok), "expected": exp, "actual": act})
        if st["op"] in ("run", "retry"):
            o.scan("suite")  # the next step sees the world after this posting
    runs = list({id(r): r for r in ctx["runs"].values()}.values())
    rec = all(((r["execution"].get("reconcile") or {}).get("ok", True)) for r in runs if r["status"] == "executed")
    return {"id": ep["id"], "name": ep["name"], "passed": all(s["ok"] for s in steps), "steps": steps, "documents": _documents(ctx), "reconcile_ok": rec,
            "seconds": round(time.time() - t0, 2)}


def run_all(o, http=None, mx_url=None, cfg=None, ids=None):
    from . import episodes
    if o.cfg.mode("sap") != "mock" or o.cfg.mode("maximo") != "mock":
        raise AgentError("The Batch Test really executes every episode: it only runs against the local SAP and Maximo servers. Use the real-mode pre-check instead.")
    t0, rows = time.time(), []
    for ep in episodes.EPISODES:
        if ids and ep["id"] not in ids:
            continue
        rows.append(run_episode(o, ep))
    return {"mode": "mock", "episodes": rows, "passed": sum(1 for r in rows if r["passed"]), "failed": sum(1 for r in rows if not r["passed"]), "seconds": round(time.time() - t0, 2)}


def precheck(o, ids=None):
    """Real-mode pre-check: dry runs only. Needs the scenario in place (sap_align.py --episode ...); posts nothing, resets nothing."""
    from . import episodes
    o.scan("precheck")
    rows = []
    for ep in episodes.EPISODES:
        if ids and ep["id"] not in ids:
            continue
        t0, steps = time.time(), []
        for st in ep["steps"]:
            if st["op"] == "run" and "fault" not in st:
                p = _find(o, st["item"], st["type"])
                if not p:
                    steps.append({"name": st["name"], "ok": False, "expected": "open proposal", "actual": "none", "op": "run"})
                    continue
                try:
                    r = o.approve(p["id"], st["actor"], "pre-check (dry run)", execute=True, dry_run=True)
                    ok = r["execution"]["status"] == "dry_run"
                    steps.append({"name": st["name"], "ok": ok, "expected": "dry run plans cleanly", "actual": r["execution"]["status"], "op": "run"})
                except AgentError as e:
                    steps.append({"name": st["name"], "ok": False, "expected": "dry run plans cleanly", "actual": f"refused: {e}", "op": "run"})
            elif st["op"] in ("absent", "present"):
                ok, exp, act = _step(o, st, {"runs": {}})
                steps.append({"name": st["name"], "ok": ok, "expected": exp, "actual": act, "op": st["op"]})
        rows.append({"id": ep["id"], "name": ep["name"], "dry_run": True, "passed": all(s["ok"] for s in steps), "steps": steps, "seconds": round(time.time() - t0, 2)})
    return {"mode": "precheck (dry runs only, nothing posted)", "episodes": rows, "passed": sum(1 for r in rows if r["passed"]), "failed": sum(1 for r in rows if not r["passed"])}
