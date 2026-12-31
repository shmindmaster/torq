#!/usr/bin/env python3
"""Approval console (stdlib http.server). Default port 8765. Serves console/index.html and a JSON API over the same
Orchestrator the CLI uses, so the UI and the CLI cannot disagree.

  GET  /api/docs/<proposal>/<delivery_note|label>.html  (printable HTML written at execution)
  GET  /api/fulfilment/<proposal>/<file>  (label.pdf, email_*.eml drafts, documentation.txt, pack.json)
  GET  /api/overview  /api/proposals  /api/proposals/<id>  /api/audit[?proposal=&event=&limit=&http=1]  /api/connections  /api/policy  /api/kpis (data/kpis.json, business-case numbers)
  GET  /api/runbooks  /api/runbooks/<id>  /api/proposals/<id>/trace  (console/product_views.py)
  GET  /api/profile  (the fictional customer: plants, people by role, assets)
  GET  /api/value  (executed and reconciled outcomes vs recommended, four categories)
  GET  /api/harmonize  (clusters, evidence, stock, linked merge proposal)
  GET  /api/drift  (SAP vs Maximo balances per material and storeroom, drift flags, linked evidence; read only)
  GET  /api/episodes  (episode picker: E1-E11 with their open proposals)
  POST /api/suite/run  /api/suite/precheck  (Batch Test on the mocks; dry-run-only pre-check for real mode)
  GET/POST /api/demo/fault  (mock Maximo only: arm one failure, labelled as a demo fault)
  GET/POST /api/personas/...  (persona workspaces for the product UI: planner, approver, storeroom, steward, controller; see console/personas/__init__.py)
  POST /api/demo/week  (mock only: seeds a working week of named decisions)
  GET  /connections  /api/connectors/*  POST /api/webhooks/maximo/workorder-approved  (connectors/console_page.py)
  POST /api/scan  /api/materials/check (create gate: block/warn/allow)  /api/reset  /api/proposals/<id>/approve  /reject  /execute

Run: python -I server.py [--port 8765] [--allow-real-execute]
Without --allow-real-execute, a console pointed at a real SAP or Maximo can only dry-run.

No POST is accepted from another website's page. With --allow-real-execute, a real SAP or Maximo, or a --host other than
loopback, every POST also needs this run's token: open the sign-in link the console prints, or send it as X-Console-Token."""
import argparse
import hmac
import json
import os
import re
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agent.onboarding import netguard  # noqa: E402
from agent.orchestrator import AgentError, Orchestrator  # noqa: E402
from console import integration_views as views  # noqa: E402
from console import site_routes  # noqa: E402
from connectors import console_page as connectors_page  # noqa: E402
from console import assistant_view, personas, product_views  # noqa: E402
from agent.analytics import views as analyze_views  # noqa: E402
from agent.workflows import routes as workflow_routes  # noqa: E402


LOCAL_ORIGIN = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$")  # the separate product UI runs on a local dev port; no other origin may call the API from a browser
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
TOKEN_HEADER = "X-Console-Token"
MAX_REFUSED_BODY = 1024 * 1024  # how much of a refused request is read, so the client sees the answer and not a reset
views.VIEWS.append(("/workflows", "Workflow Builder"))


class Handler(BaseHTTPRequestHandler):
    server_version = "LabConsole/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, status, raw, ctype="application/json", headers=None):
        if ctype.startswith("text/html"):
            raw = assistant_view.inject(raw)  # operator assistant: nav link + launcher on every page with a left nav
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin") or ""
        if LOCAL_ORIGIN.match(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(raw)

    def jsend(self, status, obj):
        self.send(status, json.dumps(obj, default=str).encode())

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw) if raw else {}
        except ValueError:
            raise AgentError("Request body is not valid JSON")

    def do_OPTIONS(self):  # CORS preflight from a local origin
        origin = self.headers.get("Origin") or ""
        self.send_response(204)
        if LOCAL_ORIGIN.match(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", self.headers.get("Access-Control-Request-Headers") or "content-type")
            self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def cookie_name(self):  # cookies are shared across ports, so the name carries this console's port
        return f"torq_console_{self.server.server_address[1]}"

    def token_matches(self, value):
        token = getattr(self.server, "token", None)
        return bool(token and value) and hmac.compare_digest(value.encode(), token.encode())

    def refusal(self):
        """(status, message) when this POST must not run, else None."""
        token = getattr(self.server, "token", None)
        origin = self.headers.get("Origin")
        # The hosted demo has no token and is served from its own public origin, behind the product UI's proxy.
        if origin is not None and not (token is None and netguard.hosted_demo()):
            own = token is not None and urlparse(origin).netloc == self.headers.get("Host")
            if not (own or LOCAL_ORIGIN.match(origin)):
                return 403, "This origin may not change anything on the console."
        if token is None or urlparse(self.path).path == connectors_page.WEBHOOK_PATH:  # the webhook checks its sender's signature
            return None
        cookies = dict(c.strip().partition("=")[::2] for c in (self.headers.get("Cookie") or "").split(";"))
        if self.token_matches(self.headers.get(TOKEN_HEADER)) or self.token_matches(cookies.get(self.cookie_name())):
            return None
        return 401, "Not signed in. Open the sign-in link printed by the console when it started."

    def do_GET(self):
        u = urlparse(self.path)
        if self.token_matches(parse_qs(u.query).get("token", [""])[0]):  # the sign-in link: keep the token in a cookie, drop it from the address
            rest = urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != "token"])
            path = "/" if u.path.startswith("/api/") else "/" + u.path.lstrip("/")  # /api/... is the way in through the product UI's proxy
            return self.send(303, b"", "text/plain", {"Location": path + ("?" + rest if rest else ""),
                                                      "Set-Cookie": f"{self.cookie_name()}={self.server.token}; Path=/; HttpOnly; SameSite=Strict"})
        self.route("GET")

    def do_POST(self):
        refused = self.refusal()
        if refused:
            n = self.headers.get("Content-Length") or "0"
            if n.isdigit():
                self.rfile.read(min(int(n), MAX_REFUSED_BODY))
            self.close_connection = True
            return self.send(refused[0], json.dumps({"error": refused[1]}).encode(), headers={"Connection": "close"})
        self.route("POST")

    def route(self, method):
        o = self.server.orch
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if site_routes.dispatch(self, o, method, u.path, q):  # onboarding wizard, EAM records, live execution (console/site_routes.py)
                return
            if method == "GET" and u.path in ("/", "/index.html"):
                with open(os.path.join(HERE, "index.html"), "rb") as f:
                    return self.send(200, views.inject_nav(f.read()), "text/html; charset=utf-8")
            if connectors_page.handle(self, o, method, u.path, q):  # /connections, /api/connectors/*, the Maximo work-order webhook
                return
            if method == "GET" and (views.handle(self, o, u.path, q) or product_views.handle(self, o, method, u.path, q, {})):
                return
            if method == "GET" and assistant_view.handle(self, o, u.path, q):
                return
            if personas.handle(self, o, method, u.path, q):
                return
            if workflow_routes.handle(self, o, method, u.path, q):
                return
            m = re.match(r"^/api/proposals/([\w-]+)(?:/(approve|reject|execute))?$", u.path)
            if method == "GET":
                if u.path == "/api/overview":
                    return self.jsend(200, o.overview())
                if u.path == "/api/proposals":
                    return self.jsend(200, o.proposals())
                if m and not m.group(2):
                    return self.jsend(200, o.with_chain(o.get(m.group(1))))
                fm = re.match(r"^/api/fulfilment/([\w-]+)/([\w.-]+)$", u.path)
                if fm:  # fulfilment pack files: label.pdf, *.eml drafts, documentation.txt, pack.json
                    fp = os.path.join(o.cfg.runtime_dir, "fulfilment", fm.group(1), fm.group(2))
                    if not os.path.isfile(fp):
                        return self.jsend(404, {"error": "No such fulfilment file"})
                    ctype = {".pdf": "application/pdf", ".json": "application/json"}.get(os.path.splitext(fp)[1], "text/plain; charset=utf-8")
                    with open(fp, "rb") as f:
                        return self.send(200, f.read(), ctype)
                dm = re.match(r"^/api/docs/([\w-]+)/([\w-]+\.html)$", u.path)
                if dm:  # printable delivery note and shipping label written at execution time
                    fp = os.path.join(o.cfg.runtime_dir, "docs", dm.group(1), dm.group(2))
                    if not os.path.isfile(fp):
                        return self.jsend(404, {"error": "No such document"})
                    with open(fp, "rb") as f:
                        return self.send(200, f.read(), "text/html; charset=utf-8", {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"})
                if u.path == "/api/audit":
                    rows = o.audit.read(100000, q.get("proposal"), q.get("event"))
                    if q.get("event") != "http" and q.get("http") != "1":
                        rows = [r for r in rows if r.get("event") != "http"]  # HTTP-level noise is opt-in (?http=1 or ?event=http)
                    rows = rows[-int(q.get("limit", 200)):]
                    if q.get("full") != "1":
                        rows = [{k: v for k, v in r.items() if k not in ("request", "response")} for r in rows]
                    return self.jsend(200, {"events": rows})
                if u.path == "/api/demo/fault":
                    return self.jsend(200, o.fault_status())
                if u.path == "/api/episodes":
                    return self.jsend(200, o.episodes())
                if u.path == "/api/profile":
                    return self.jsend(200, o.cfg.profile.as_dict())
                if u.path == "/api/value":
                    return self.jsend(200, o.value())
                if u.path == "/api/harmonize":
                    return self.jsend(200, o.clusters())
                if u.path == "/api/drift":
                    return self.jsend(200, o.drift())
                if u.path == "/api/connections":
                    return self.jsend(200, o.connections())
                if u.path == "/api/policy":
                    return self.jsend(200, o.cfg.policy)
                if u.path == "/api/kpis":
                    kp = os.path.join(os.path.dirname(HERE), "data", "kpis.json")
                    try:
                        with open(kp, "rb") as f:
                            raw = f.read()
                        json.loads(raw)
                    except FileNotFoundError:
                        return self.jsend(404, {"error": "data/kpis.json not found"})
                    except ValueError:
                        return self.jsend(500, {"error": "data/kpis.json is not valid JSON"})
                    return self.send(200, raw)
            if method == "POST":
                b = self.body()
                if assistant_view.handle_post(self, o, u.path, b):
                    return
                if analyze_views.handle_post(self, o, u.path, b):  # Analyze: alert rules and evaluation
                    return
                who = (b.get("approver") or "console-user").strip()
                if product_views.handle(self, o, method, u.path, q, b):
                    return
                if u.path == "/api/scan":
                    return self.jsend(200, o.scan(who))
                if u.path == "/api/demo/fault":
                    return self.jsend(200, o.arm_fault(b.get("op", "complete"), who))
                if u.path in ("/api/suite/run", "/api/suite/precheck"):
                    from agent import suite
                    ids = b.get("ids") or None
                    return self.jsend(200, suite.run_all(o, ids=ids) if u.path.endswith("run") else suite.precheck(o, ids=ids))
                if u.path == "/api/demo/week":
                    from agent import demo_week
                    return self.jsend(200, demo_week.seed(o))
                if u.path == "/api/materials/check":
                    return self.jsend(200, o.check_material(b, who))
                if u.path == "/api/reset":
                    o.reset_demo(who, episode=b.get("episode"))
                    return self.jsend(200, {"ok": True})
                if m and m.group(2) == "approve":
                    return self.jsend(200, o.with_chain(o.approve(m.group(1), who, b.get("reason", ""), bool(b.get("execute")), bool(b.get("dry_run", True)))))
                if m and m.group(2) == "reject":
                    return self.jsend(200, o.with_chain(o.reject(m.group(1), who, b.get("reason", ""))))
                if m and m.group(2) == "execute":
                    return self.jsend(200, o.with_chain(o.execute(m.group(1), who, bool(b.get("dry_run", True)))))
            self.jsend(404, {"error": f"Not found: {method} {u.path}"})
        except AgentError as e:
            self.jsend(400, {"error": str(e)})
        except BrokenPipeError:
            pass
        except Exception as e:  # noqa: BLE001
            self.jsend(500, {"error": f"{type(e).__name__}: {e}"})


def make_server(port=8765, orch=None, host="127.0.0.1", allow_real_execute=False):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.orch = orch or Orchestrator(allow_real_execute=allow_real_execute)
    srv.daemon_threads = True
    exposed = allow_real_execute or host not in LOOPBACK_HOSTS or "real" in (srv.orch.cfg.mode("sap"), srv.orch.cfg.mode("maximo"))
    srv.token = secrets.token_urlsafe(32) if exposed else None
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--allow-real-execute", action="store_true")
    a = ap.parse_args()
    s = make_server(a.port, None, a.host, a.allow_real_execute)
    c = s.orch.cfg
    print(f"console on http://{a.host}:{a.port}  SAP={c.mode('sap')} Maximo={c.mode('maximo')}", flush=True)
    if s.token:
        host = "127.0.0.1" if a.host == "0.0.0.0" else a.host
        print(f"sign in (this run only): http://{host}:{a.port}/?token={s.token}", flush=True)
        print(f"product UI:              http://localhost:3000/api/session?token={s.token}", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
