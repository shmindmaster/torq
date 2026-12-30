"""Mission-control service: snapshots of a proposal's execution, a background runner for the live page, and mock-only failure injection.

Reads go through a private client pair with no audit sink (agent.onboarding.probe), so polling a run never adds rows to the audit log and cannot
disturb the executor's own sessions. The same code works when the console runs against a real SAP: it only reads balances."""
import datetime as dt
import threading
import time

import requests

from agent import clock
from agent.onboarding import probe
from agent.orchestrator import AgentError

from . import model

RUNS = {}  # proposal id -> {active, started_at, dry_run, who, error}
RUNNABLE = ("proposed", "auto_approvable", "approved", "dry_run_done", "failed", "compensated")  # failed and compensated: a retry is a new attempt on the same proposal
INJECT_OPS = {"maximo": ("create", "complete", "adjust", "item_status"), "sap": ("pgi", "gr", "matdoc", "po")}
POLL_MS = 700
CACHE_SECONDS = 0.4


class Reader:
    """Current balances, read live from both systems, cached briefly so several pollers cost one read."""

    def __init__(self, orch):
        self.orch, self.lock, self.cache = orch, threading.Lock(), {}
        self.sap, self.mx = probe.clients(orch.cfg)

    def _read(self, key, fn, ttl):
        with self.lock:
            hit = self.cache.get(key)
            if hit and time.time() - hit[0] < ttl:
                return hit[1]
            try:
                val = fn()
            except Exception as e:  # noqa: BLE001  a failed read shows as unknown, it never breaks the page
                val = ("error", str(e)[:160])
            self.cache[key] = (time.time(), val)
            return val

    def sap_qty(self, material, plant, sloc, ttl=0):
        return self._read(("sap", material, plant, sloc), lambda: self.sap.qty(material, plant, sloc), ttl)

    def maximo_qty(self, site, storeroom, item, ttl=0):
        def read():
            r = self.mx.inventory_row(site, storeroom, item)
            return float(r["curbaltotal"]) if r else None
        return self._read(("mx", site, storeroom, item), read, ttl)


def reader_for(orch):
    if "_live_reader" not in vars(orch):
        orch._live_reader = Reader(orch)
    return orch._live_reader


def _q(x):
    if isinstance(x, tuple):
        return None
    if x is None:
        return None
    x = float(x)
    return int(x) if x == int(x) else x


def _stock_rows(orch, p, steps, running):
    cfg = orch.cfg
    pre = next((s for s in steps if s["step"] == "PRECHECK" and s["status"] == "ok"), None)
    pre_before = (pre or {}).get("before") if isinstance((pre or {}).get("before"), dict) else {}
    specs = []

    def sap(item, loc, role, before):
        specs.append({"system": "SAP", "item": item, "role": role, "plant": loc["plant"], "sloc": loc["sloc"], "location": f"{loc['plant']}/{loc['sloc']}",
                      "label": cfg.profile.place(loc["plant"], loc["sloc"]), "before": before})

    def mx(item, loc, role, before):
        specs.append({"system": "MAXIMO", "item": item, "role": role, "site": loc["site"], "storeroom": loc["storeroom"], "location": f"{loc['site']}/{loc['storeroom']}",
                      "label": f"{loc['site']} / {loc['storeroom']}", "before": before})
    if p["type"] == "duplicate_item":
        sap309 = [s for s in steps if s["step"] == "SAP_309" and isinstance(s.get("before"), dict)]
        adj = [s for s in steps if s["step"] == "MX_ADJUST" and isinstance(s.get("before"), dict)]
        merge_ok = bool(pre)
        for n, l in enumerate(p["merge"]["lines"]):
            loc = {"plant": l["plant"], "sloc": l["sloc"], "site": l["site"], "storeroom": l["storeroom"]}
            surv = p["merge"]["survivor"]
            sap(l["from_item"], loc, "duplicate", l["qty"] if merge_ok else None)
            sap(surv, loc, "survivor", sap309[n]["before"].get("sap_to") if n < len(sap309) else None)
            mx(l["from_item"], loc, "duplicate", l["qty"] if merge_ok else None)
            mx(surv, loc, "survivor", adj[n]["before"].get("maximo_to") if n < len(adj) else None)
    elif p["type"] == "requisition":
        sap(p["item"], p["to"], "to", None)
    elif p["type"] == "reconciliation_drift":  # one place: SAP is adjusted to the Maximo count, Maximo is only read
        sap(p["item"], p["to"], "to", pre_before.get("sap"))
        mx(p["item"], p["to"], "to", pre_before.get("maximo"))
    else:
        sap(p["item"], p["from"], "from", pre_before.get("sap_from"))
        sap(p["item"], p["to"], "to", pre_before.get("sap_to"))
        if p["type"] != "rebook":
            mx(p["item"], p["from"], "from", pre_before.get("maximo_from"))
            mx(p["item"], p["to"], "to", pre_before.get("maximo_to"))
    reader, ttl = reader_for(orch), (CACHE_SECONDS if running else 0)  # while a run is going several pollers share one read; otherwise always read fresh
    for s in specs:
        s["now"] = _q(reader.sap_qty(cfg.material(s["item"]), s["plant"], s["sloc"], ttl) if s["system"] == "SAP" else reader.maximo_qty(s["site"], s["storeroom"], s["item"], ttl))
        s["before"] = _q(s["before"])
        s["delta"] = (s["now"] - s["before"]) if s["now"] is not None and s["before"] is not None else None
    return specs


def _parse(ts):
    return dt.datetime.fromisoformat(ts) if ts else None


def effective_run_state(p, runner):
    ex = p.get("execution") or {}
    if runner and runner.get("active"):
        started, floor = _parse(ex.get("started_at")), _parse(runner["started_at"])
        if started is None or started < floor:
            return "running", True
    return model.run_state(p, None), False


def snapshot(orch, pid):
    """The mission-control state of one proposal, or None when it does not exist."""
    p = orch.store.load().get(pid)
    if not p:
        return None
    runner = RUNS.get(pid)
    state, fresh = effective_run_state(p, runner)
    ex = p.get("execution") or {}
    steps = [] if fresh else list(ex.get("steps") or [])
    dry = runner["dry_run"] if fresh else bool(ex.get("dry_run")) if ex.get("status") not in (None, "none") else False
    rows = model.build_steps(model.plan_for(p, orch.cfg.policy, dry), steps, state)
    if not fresh and ex.get("started_at"):
        by_step, in_flight = model.attribute_calls(orch.audit.read(100000, proposal=pid))
        for r in rows:
            if r["n"] in by_step:
                r.update(by_step[r["n"]])
            elif r["status"] == "calling":
                r.update(in_flight)
    chain = model.build_chain(model.chain_kind(p, orch.cfg.policy), rows, state)
    attempt = ex.get("attempt") or 0
    xblnr = f"{p['key']}{attempt:02d}" if ex.get("started_at") and not fresh else f"{p['key']}{orch.ledger.attempts(p['key']) + 1:02d}"
    started, finished = _parse(ex.get("started_at")), _parse(ex.get("finished_at"))
    return {
        "proposal": {"id": pid, "type": p["type"], "scope": p.get("scope"), "item": p.get("item"), "description": p.get("description"), "qty": p.get("qty"), "status": p["status"],
                     "value": p.get("value"), "criticality": p.get("criticality"), "summary": p.get("summary"), "from": p.get("from"), "to": p.get("to"),
                     "suggested_approver": ((p.get("approval") or {}).get("approver") or {}).get("name")},
        "run": {"state": state, "dry_run": dry if state != "waiting" else None, "attempt": attempt, "xblnr": xblnr, "started_at": None if fresh else ex.get("started_at"),
                "finished_at": None if fresh else ex.get("finished_at"), "elapsed_s": int((finished - started).total_seconds()) if started and finished and not fresh else None,
                "error": (runner or {}).get("error"), "by": (runner or {}).get("who")},
        "steps": rows, "stock": _stock_rows(orch, p, steps, state == "running"), "chain": chain,
        "can_run": bool(p.get("actionable")) and p["status"] in RUNNABLE and state != "running",
        "modes": {"sap": orch.cfg.mode("sap"), "maximo": orch.cfg.mode("maximo")},
        "polling": {"interval_ms": POLL_MS, "done": state in model.DONE_STATES},
    }


def listing(orch):
    out = []
    for p in orch.store.load().values():
        if not p.get("actionable") and not (p.get("execution") or {}).get("steps"):
            continue
        state, _ = effective_run_state(p, RUNS.get(p["id"]))
        out.append({"id": p["id"], "type": p["type"], "scope": p.get("scope"), "item": p.get("item"), "qty": p.get("qty"), "status": p["status"], "run_state": state, "value": p.get("value"),
                    "summary": p.get("summary")})
    order = {"running": 0, "waiting": 2}
    out.sort(key=lambda r: (order.get(r["run_state"], 1), r["id"]))
    return {"proposals": out}


# ---------------------------------------------------------------------------------------------------- running and injecting
def _paced(fn, ms):
    def call(*a, **kw):
        time.sleep(ms / 1000.0)
        return fn(*a, **kw)
    return call


def start_run(orch, pid, who, dry_run=True, pace_ms=0, reason="", confirm_real=False):
    """Approve (if needed) and execute in a background thread so the page can poll. Raises AgentError before starting when the request cannot work."""
    who = str(who or "").strip()
    if not who:
        raise AgentError("An approver name is required")
    p = orch.store.load().get(pid)
    if not p:
        raise AgentError(f"Unknown proposal {pid}")
    if RUNS.get(pid, {}).get("active"):
        raise AgentError("This proposal is already running")
    if not p.get("actionable"):
        raise AgentError(f"{p['type']} is informational: nothing to run")
    if p["status"] not in RUNNABLE:
        raise AgentError(f"Proposal is {p['status']}: it cannot be run from here")
    real = "real" in (orch.cfg.mode("sap"), orch.cfg.mode("maximo"))
    if not dry_run and real and not orch.allow_real_execute:
        raise AgentError("Started without --allow-real-execute while a real system is configured: only dry runs are allowed")
    if not dry_run and real and not confirm_real:
        raise AgentError("A real system is configured: send confirm_real to post documents")
    pace_ms = max(0, min(int(pace_ms or 0), 3000))
    runner = {"active": True, "started_at": clock.iso(), "dry_run": bool(dry_run), "who": who, "error": None}
    RUNS[pid] = runner

    SPAWN(orch, pid, runner, pace_ms, reason)
    return runner


def run_work(orch, pid, runner, pace_ms=0, reason=""):
    """The execution itself. `runner` is this run's entry in RUNS."""
    who, dry_run, patched = runner["who"], runner["dry_run"], []
    try:
        if pace_ms:
            for client in (orch.sap, orch.maximo):
                client.call = _paced(client.call, pace_ms)
                patched.append(client)
        fresh = orch.store.load()[pid]
        if fresh["decisions"] and fresh["decisions"][-1]["decision"] == "approve":
            orch.execute(pid, who, dry_run)
        else:
            orch.approve(pid, who, reason or "approved in mission control", execute=True, dry_run=dry_run)
    except Exception as e:  # noqa: BLE001  shown on the page; the audit log already has the refusal
        runner["error"] = str(e)[:300]
    finally:
        for client in patched:
            vars(client).pop("call", None)
        runner["active"] = False


def _in_thread(orch, pid, runner, pace_ms, reason):
    threading.Thread(target=run_work, args=(orch, pid, runner, pace_ms, reason), daemon=True, name=f"live-run-{pid}").start()


SPAWN = _in_thread  # the Lambda build replaces this: a thread stops when its function copy is paused (deploy/serverless.py)


def inject(orch, system, op):
    """Make the next call of `op` fail on a mock system, to show compensation. Never on a real system."""
    system, op = str(system or "").lower(), str(op or "")
    if system not in INJECT_OPS or op not in INJECT_OPS[system]:
        raise AgentError(f"Unknown failure: system must be sap or maximo and op one of {', '.join(sum(INJECT_OPS.values(), ()))}")
    if orch.cfg.mode(system) != "mock":
        raise AgentError("Failure injection exists only on the mock systems")
    base = orch.cfg.sap_base if system == "sap" else orch.cfg.maximo_base
    s = requests.Session()
    s.trust_env = False
    r = s.post(base + "/_admin/fail_next", json={"op": op, "count": 1}, timeout=15)
    if r.status_code >= 400:
        raise AgentError(f"The mock refused the injection (HTTP {r.status_code})")
    return {"ok": True, "system": system, "op": op}
