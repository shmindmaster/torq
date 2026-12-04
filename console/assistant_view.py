"""Operator assistant routes for the console. Everything the assistant shows is plain JSON under /api/assistant/...; the /assistant page and the slide-out panel
are thin clients of those routes.

  GET  /assistant                          chat page            GET /assistant/assistant.js | assistant.css   page assets
  GET  /api/assistant/status               {mode, llm_requested, llm_configured, writes}
  GET  /api/assistant/suggestions[?proposal=ID]   suggested questions, context aware
  GET  /api/assistant/tools                the nine tools with JSON schemas (six reads, three drafts)
  POST /api/assistant/ask                  {question, context?: {proposal?, item?}} -> answer: text, blocks, citations, tools, drafts, suggestions, context
  GET  /api/assistant/drafts[?status=]     GET /api/assistant/drafts/<id>
  POST /api/assistant/drafts               {kind: approve|reject|scan, proposal_id?, comment?, reason?}  create a draft without chatting
  POST /api/assistant/drafts/<id>/submit   {approver}   a named person submits it (approve/reject/scan through the Orchestrator)
  POST /api/assistant/drafts/<id>/discard  {approver}
  POST /api/assistant/tools/<name>         one read tool, body = its arguments -> {name, args, result, error, code}; wrong-typed arguments are 400 bad_args

inject() adds one nav link and the launcher button to every console page that has a left navigation."""
import os
import re

from agent.assistant.drafts import DraftError, DraftNotFound, DraftStale
from agent.assistant.service import Assistant
from agent.assistant.toolbox import READS, SPECS, Toolbox
from console import integration_views as views

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "assistant_static")
ASSETS = {"assistant.js": "application/javascript; charset=utf-8", "assistant.css": "text/css; charset=utf-8"}
LAUNCHER = b'<link rel="stylesheet" href="/assistant/assistant.css"><script src="/assistant/assistant.js" defer></script>'
NAV_LINK = '<a href="/assistant"{cls}>Operator Assistant</a>'


def service_for(orch):
    svc = getattr(orch, "assistant_service", None)
    if svc is None:
        svc = orch.assistant_service = Assistant(orch)
    return svc


def inject(raw):
    """One nav link after 'System Connections' and, except on the assistant page itself, the launcher. Pages without a left nav (printables) are left alone."""
    if b"<nav" not in raw:
        return raw
    on_page = b'id="assistant-page"' in raw
    link = NAV_LINK.format(cls=' class="active"' if on_page else "").encode()
    m = re.search(rb"<a [^>]*>System Connections</a>", raw)
    raw = raw[:m.end()] + link + raw[m.end():] if m else raw.replace(b"</nav>", link + b"</nav>", 1)
    if not on_page and b"</body>" in raw:
        raw = raw.replace(b"</body>", LAUNCHER + b"</body>", 1)
    return raw


def page_html():
    body = ('<h2>Operator Assistant</h2><p class="lead">Ask about proposals, parts, executions, value and connections. It only reads. Approvals, rejections and scans come back as '
            'drafts that a named person submits.</p><div id="assistant-page"></div>')
    raw = views.page("Operator Assistant", "/assistant", body, "")
    raw = raw.replace(b"</body>", b'<link rel="stylesheet" href="/assistant/assistant.css"><script src="/assistant/assistant.js"></script></body>', 1)
    return raw


def _fail(h, status, msg, code):
    h.jsend(status, {"error": msg, "code": code})
    return True


def handle(h, orch, path, q):
    """GET routes. Returns True when it answered."""
    if path == "/assistant":
        h.send(200, page_html(), "text/html; charset=utf-8")  # Handler.send adds the nav link
        return True
    if path.startswith("/assistant/"):
        name = path[len("/assistant/"):]
        if name in ASSETS:
            with open(os.path.join(STATIC, name), "rb") as f:
                h.send(200, f.read(), ASSETS[name])
            return True
        return _fail(h, 404, "No such asset", "not_found")
    if not path.startswith("/api/assistant/"):
        return False
    svc = service_for(orch)
    sub = path[len("/api/assistant/"):]
    if sub == "status":
        h.jsend(200, svc.status())
    elif sub == "suggestions":
        h.jsend(200, {"suggestions": svc.suggestions({"proposal": q["proposal"]} if q.get("proposal") else None)})
    elif sub == "tools":
        h.jsend(200, {"tools": [{"name": n, "description": d, "parameters": schema, "read_only": n in READS} for n, (d, schema) in SPECS.items()]})
    elif sub == "drafts":
        h.jsend(200, {"drafts": [d.to_dict() for d in svc.drafts.list(q.get("status"))]})
    elif re.match(r"^drafts/[\w-]+$", sub):
        try:
            h.jsend(200, svc.drafts.get(sub.split("/")[1]).to_dict())
        except DraftNotFound as e:
            return _fail(h, 404, str(e), "not_found")
    else:
        return False
    return True


def handle_post(h, orch, path, body):
    """POST routes. Returns True when it answered."""
    if not path.startswith("/api/assistant/"):
        return False
    if not isinstance(body, dict):
        return _fail(h, 400, "The request body must be a JSON object", "bad_request")
    svc = service_for(orch)
    sub = path[len("/api/assistant/"):]
    if sub == "ask":
        if not isinstance(body.get("question"), str):
            return _fail(h, 400, "question must be a string", "bad_request")
        ctx = body.get("context")
        ans = svc.ask(body["question"], ctx if isinstance(ctx, dict) else None)
        h.jsend(400 if ans["error"] in ("empty", "too_long") else 200, ans)
        return True
    m = re.match(r"^tools/(\w+)$", sub)
    if m:  # a read tool called directly; drafts are made only through /drafts
        if m.group(1) not in READS:
            return _fail(h, 404, f"No read tool {m.group(1)}", "not_found")
        out = Toolbox(orch, svc.ws).run(m.group(1), body)
        res = out.result.to_dict() if hasattr(out.result, "to_dict") else out.result
        h.jsend(400 if out.error_code == "bad_args" else 200, {"name": out.name, "args": out.args, "result": res, "error": out.error, "code": out.error_code})
        return True
    drafts = svc.drafts
    try:
        if sub == "drafts":
            kind = body.get("kind")
            if kind == "approve":
                d = drafts.draft_approve(body.get("proposal_id"), body.get("comment"), "created through the API")
            elif kind == "reject":
                d = drafts.draft_reject(body.get("proposal_id"), body.get("reason"), "created through the API")
            elif kind == "scan":
                d = drafts.draft_scan("created through the API")
            else:
                return _fail(h, 400, "kind must be approve, reject or scan", "bad_request")
            h.jsend(200, d.to_dict())
            return True
        m = re.match(r"^drafts/([\w-]+)/(submit|discard)$", sub)
        if m:
            who = body.get("approver")
            if not isinstance(who, str):
                return _fail(h, 400, "approver must be the name of the person, as text", "bad_request")
            d = drafts.submit(m.group(1), who) if m.group(2) == "submit" else drafts.discard(m.group(1), who)
            h.jsend(200, d.to_dict())
            return True
    except DraftNotFound as e:
        return _fail(h, 404, str(e), "not_found")
    except DraftStale as e:
        return _fail(h, 409, str(e), "stale_draft")
    except DraftError as e:
        return _fail(h, 400, str(e), "draft_error")
    return False
