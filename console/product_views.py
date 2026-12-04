"""Console routes for runbooks, the run-detail trace, guardrails and the exceptions review. One entry point, `handle`, called from server.py for GET and POST.
Returns True when it answered; AgentError propagates to the server's 400 handler."""
import re


def handle(h, o, method, path, q, body):
    if method == "GET":
        if path == "/api/runbooks":
            from agent import runbooks
            h.jsend(200, {"runbooks": list(runbooks.load().values())})
            return True
        m = re.match(r"^/api/runbooks/([\w-]+)$", path)
        if m:
            from agent import runbooks
            rb = runbooks.load().get(m.group(1))
            h.jsend(200, rb) if rb else h.jsend(404, {"error": "No such runbook"})
            return True
        m = re.match(r"^/api/proposals/([\w-]+)/trace$", path)
        if m:
            h.jsend(200, o.trace(m.group(1)))
            return True
    m = re.match(r"^/api/episodes/([\w-]+)/reset$", path)
    if m and method == "POST":
        h.jsend(200, o.reset_episode(m.group(1), (body.get("approver") or "console-user").strip(), bool(body.get("execute"))))
        return True
    if path == "/api/exceptions" and method == "GET":
        h.jsend(200, o.exceptions())
        return True
    if path == "/api/guardrails" and method == "GET":
        h.jsend(200, o.guardrails())
        return True
    if method == "POST" and path == "/api/guardrails/preview":
        h.jsend(200, o.guardrails_preview(body.get("changes")))
        return True
    if method == "POST" and path == "/api/guardrails":
        h.jsend(200, o.guardrails_save(body.get("changes"), (body.get("approver") or "console-user").strip(), body.get("reason", "")))
        return True
    return False
