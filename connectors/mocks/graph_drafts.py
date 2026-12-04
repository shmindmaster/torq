#!/usr/bin/env python3
"""Mock Microsoft Graph mailbox, draft-only (stdlib only). Default port 8704.

  POST   /v1.0/me/messages                      create a draft (isDraft true) in the Drafts folder
  GET    /v1.0/me/mailFolders/drafts/messages   list drafts
  DELETE /v1.0/me/messages/<id>                 discard a draft
  POST   /v1.0/me/sendMail, /v1.0/me/messages/<id>/send   always 403: this mailbox is draft-only
Auth: Authorization: Bearer <token> (default env GRAPH_DRAFTS_TOKEN or 'graph-mock-token').
Run: python -I connectors/mocks/graph_drafts.py [--port 8704] [--token T]"""
import argparse
import itertools
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send_json(self, status, obj=None):
        raw = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def error(self, status, code, message):
        self.send_json(status, {"error": {"code": code, "message": message}})

    def authorized(self):
        if self.path == "/health":
            return True
        if self.headers.get("Authorization") != f"Bearer {self.server.token}":
            self.error(401, "InvalidAuthenticationToken", "Access token is empty or invalid")
            return False
        return True

    def do_GET(self):
        if self.path == "/health":
            return self.send_json(200, {"status": "ok"})
        if not self.authorized():
            return
        if self.path == "/v1.0/me/mailFolders/drafts/messages":
            with self.server.lock:
                return self.send_json(200, {"value": list(self.server.drafts.values())})
        self.error(404, "ErrorItemNotFound", "Not found")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if not self.authorized():
            return
        if self.path == "/v1.0/me/sendMail" or re.match(r"^/v1\.0/me/messages/[^/]+/send$", self.path):
            return self.error(403, "ErrorAccessDenied", "This mailbox is draft-only: sending is disabled")
        if self.path == "/v1.0/me/messages":
            with self.server.lock:
                mid = f"AAMk-draft-{next(self.server.ids):04d}"
                msg = {"id": mid, "isDraft": True, "subject": body.get("subject", ""), "body": body.get("body", {}), "toRecipients": body.get("toRecipients", []),
                       "ccRecipients": body.get("ccRecipients", [])}
                self.server.drafts[mid] = msg
            return self.send_json(201, msg)
        self.error(404, "ErrorItemNotFound", "Not found")

    def do_DELETE(self):
        if not self.authorized():
            return
        m = re.match(r"^/v1\.0/me/messages/([^/]+)$", self.path)
        with self.server.lock:
            if m and self.server.drafts.pop(m.group(1), None):
                return self.send_json(204)
        self.error(404, "ErrorItemNotFound", "The specified object was not found in the store")


def make_server(port=8704, host="127.0.0.1", token=None):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.token = token or os.environ.get("GRAPH_DRAFTS_TOKEN") or "graph-mock-token"
    srv.drafts, srv.lock, srv.ids, srv.daemon_threads = {}, threading.Lock(), itertools.count(1), True
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8704)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--token")
    a = ap.parse_args()
    s = make_server(a.port, a.host, a.token)
    print(f"mock Graph draft mailbox on http://{a.host}:{a.port} (draft-only)", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
