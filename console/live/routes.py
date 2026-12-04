"""Routes of live execution mission control.

  GET  /live                         the runs that can be watched
  GET  /live/<proposal-id>           the split view: steps on the left, what the systems now show on the right
  GET  /api/live                     {proposals:[{id, item, type, status, run_state, ...}]}
  GET  /api/live/<proposal-id>       {proposal, run, steps[], stock[], chain[], can_run, modes, polling}   poll every polling.interval_ms until polling.done
  POST /api/live/<proposal-id>/run   {approver, dry_run, pace_ms?, reason?, confirm_real?} -> 202; runs in the background, poll the snapshot
  POST /api/live/<proposal-id>/inject {system: sap|maximo, op}  make the next call fail (mock systems only), to show compensation"""
import json
import re

from agent.orchestrator import AgentError

from .. import shell
from . import page, service

LIVE = re.compile(r"^/(api/)?live/([\w-]+)(?:/(run|inject))?$")


def _html(h, o, status, title, body, script="", css=page.CSS):
    h.send(status, shell.page(title, "/live", body, script, css, shell.mode_pill(o)), "text/html; charset=utf-8")


def _body(h):
    b = h.body()
    if not isinstance(b, dict):
        raise AgentError("The request body must be a JSON object")
    return b


def _text(b, key, default=""):
    v = b.get(key)
    if v is None:
        return default
    if not isinstance(v, str):
        raise AgentError(f"{key} must be text")
    return v


def _flag(b, key, default):
    v = b.get(key, default)
    if not isinstance(v, bool):
        raise AgentError(f"{key} must be true or false")
    return v


def _pace(b):
    v = b.get("pace_ms", 0)
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, int):
        raise AgentError("pace_ms must be a whole number of milliseconds")
    return v


def handle(h, o, method, path, q):
    if path == "/live" and method == "GET":
        _html(h, o, 200, "Live Execution", page.INDEX_BODY, page.INDEX_SCRIPT)
        return True
    if path == "/api/live" and method == "GET":
        h.jsend(200, service.listing(o))
        return True
    m = LIVE.match(path)
    if not m:
        return False
    api, pid, action = bool(m.group(1)), m.group(2), m.group(3)
    if method == "GET" and not action:
        if api:
            snap = service.snapshot(o, pid)
            h.jsend(200 if snap else 404, snap or {"error": f"Unknown proposal {pid}"})
        elif pid in o.store.load():
            _html(h, o, 200, "Live Execution", page.BODY, page.SCRIPT.replace("%PID%", json.dumps(pid)))
        else:
            _html(h, o, 404, "Not found", f'<h2>Not found</h2><div class="card">No proposal <span class="mono">{shell.esc(pid)}</span>.</div>')
        return True
    if method == "POST" and api and action:
        try:
            b = _body(h)
            if action == "run":
                service.start_run(o, pid, _text(b, "approver"), _flag(b, "dry_run", True), _pace(b), _text(b, "reason"), _flag(b, "confirm_real", False))
                h.jsend(202, {"started": True, "poll": f"/api/live/{pid}"})
            else:
                h.jsend(200, service.inject(o, _text(b, "system"), _text(b, "op")))
        except AgentError as e:
            h.jsend(400, {"error": str(e)})
        return True
    return False
