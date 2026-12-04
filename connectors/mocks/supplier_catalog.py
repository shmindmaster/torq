#!/usr/bin/env python3
"""Mock distributor catalog (stdlib only). Default port 8703. Fictional distributors, synthetic prices.

  GET  /health                          {"status": "ok"}
  GET  /v1/parts/<mpn>/offers[?qty=N]   distributor price, stock and lead time, cheapest first
  GET  /v1/parts/<mpn>/interchange      manufacturer cross-references, lifecycle and successor
  POST /_admin/fail_next                {"status": 503, "count": 1}  (mock only: inject a failure)
Auth: header X-Api-Key (default env SUPPLIER_CATALOG_APIKEY or 'catalog-mock-key'). Errors: {"error": {"code": "CAT404", "message": "..."}}.

Parts and list prices come from data/items.json (read only); the MPN match ignores case, spaces and dashes. Distributor prices, stock and
lead times are derived from a hash of the MPN, so the same question always gets the same answer.
Run: python -I connectors/mocks/supplier_catalog.py [--port 8703] [--api-key KEY]"""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(os.path.dirname(HERE))

DISTRIBUTORS = [("Gulf Coast Industrial Supply", 1.12, 3), ("Bayou Bearing and Power", 1.04, 6), ("Delta Controls Distribution", 1.21, 2)]

# Manufacturer interchange: the same part under other makers' numbers (synthetic cross-reference table).
INTERCHANGE = [
    [("SKF", "6205-2RSH"), ("SKF", "6205 2RS1"), ("FAG", "6205-2RSR"), ("NSK", "6205DDU"), ("NTN", "6205LLU"), ("Timken", "6205-2RS")],
    [("SKF", "6310-2RS1"), ("SKF", "6310 2RS1"), ("FAG", "6310-2RSR"), ("NSK", "6310DDU"), ("NTN", "6310LLU")],
    [("SKF", "6204-2RSH"), ("FAG", "6204-2RSR"), ("NSK", "6204DDU")],
    [("Gates", "B68"), ("Goodyear", "B68"), ("Dayco", "B68")],
]


def norm(mpn):
    return re.sub(r"[\s\-_./]", "", str(mpn)).upper()


def _hash(*parts):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def load_parts(items_path=None):
    with open(items_path or os.path.join(LAB, "data", "items.json"), encoding="utf-8") as f:
        items = json.load(f)
    parts = {}
    for it in items:
        mpn = (it.get("mpn") or "").strip()
        if mpn and norm(mpn) not in parts:
            parts[norm(mpn)] = {"mpn": mpn, "manufacturer": (it.get("manufacturer") or "").strip(), "list_price": float(it.get("unit_cost") or 0),
                                "lead_time_days": int(it.get("lead_time_days") or 7), "lifecycle": it.get("lifecycle") or "ACTIVE", "successor_mpn": it.get("successor_mpn") or ""}
    for group in INTERCHANGE:  # a cross-referenced number exists in the catalog even when no item carries it
        base = next((parts[norm(m)] for _, m in group if norm(m) in parts), None)
        for mfr, mpn in group:
            if norm(mpn) not in parts and base:
                parts[norm(mpn)] = {**base, "mpn": mpn, "manufacturer": mfr}
    return parts


def offers_for(part, qty):
    out = []
    for name, factor, base_lead in DISTRIBUTORS:
        h = _hash(part["mpn"], name)
        in_stock = (h % 60) + (5 if h % 7 else 0)
        out.append({"distributor": name, "sku": f"{name.split()[0][:3].upper()}-{norm(part['mpn'])[:10]}", "unit_price": round(part["list_price"] * factor * (0.97 + (h % 7) / 100), 2),
                    "currency": "USD", "in_stock": in_stock, "lead_time_days": base_lead if in_stock >= qty else part["lead_time_days"] + base_lead, "min_order_qty": 1})
    return sorted(out, key=lambda o: o["unit_price"])


def equivalents_for(part):
    key = norm(part["mpn"])
    for group in INTERCHANGE:
        if any(norm(m) == key for _, m in group):
            return [{"manufacturer": m, "mpn": n, "match": "exact", "source": "manufacturer cross-reference"} for m, n in group if norm(n) != key]
    return []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send_json(self, status, obj):
        raw = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def error(self, status, message):
        self.send_json(status, {"error": {"code": f"CAT{status}", "message": message}})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if urlparse(self.path).path == "/_admin/fail_next":
            with self.server.lock:
                self.server.failures = [int(body.get("status", 503))] * int(body.get("count", 1))
            return self.send_json(200, {"ok": True})
        self.error(404, "Not found")

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/health":
            return self.send_json(200, {"status": "ok"})
        if self.headers.get("X-Api-Key") != self.server.api_key:
            return self.error(401, "Invalid or missing X-Api-Key")
        with self.server.lock:
            if self.server.failures:
                return self.error(self.server.failures.pop(0), "Injected failure")
        m = re.match(r"^/v1/parts/([^/]+)/(offers|interchange)$", u.path)
        if not m:
            return self.error(404, f"No such route {u.path}")
        part = self.server.parts.get(norm(unquote(m.group(1))))
        if not part:
            return self.error(404, f"No catalog entry for MPN {unquote(m.group(1))}")
        if m.group(2) == "offers":
            qty = int(parse_qs(u.query).get("qty", ["1"])[0])
            return self.send_json(200, {"mpn": part["mpn"], "manufacturer": part["manufacturer"], "qty": qty, "offers": offers_for(part, qty)})
        return self.send_json(200, {"mpn": part["mpn"], "manufacturer": part["manufacturer"], "equivalents": equivalents_for(part),
                                    "lifecycle": part["lifecycle"], "successor_mpn": part["successor_mpn"] or None})


def make_server(port=8703, host="127.0.0.1", api_key=None, items_path=None):
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.api_key = api_key or os.environ.get("SUPPLIER_CATALOG_APIKEY") or "catalog-mock-key"
    srv.parts = load_parts(items_path)
    srv.failures, srv.lock, srv.daemon_threads = [], threading.Lock(), True
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--port", type=int, default=8703)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--api-key")
    a = ap.parse_args()
    s = make_server(a.port, a.host, a.api_key)
    print(f"mock supplier catalog on http://{a.host}:{a.port} (X-Api-Key required)", flush=True)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
