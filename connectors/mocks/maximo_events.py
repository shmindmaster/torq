#!/usr/bin/env python3
"""Mock Maximo event publisher: signs and POSTs a "work order approved" event to the agent's webhook, as a Maximo publish channel would.

  python -I connectors/mocks/maximo_events.py --wonum WO-10231 [--url http://127.0.0.1:8765/api/webhooks/maximo/workorder-approved] [--secret S]

Default secret: env MAXIMO_WEBHOOK_SECRET or the lab mock secret. The signature is HMAC-SHA256 of the raw body in header X-Maximo-Signature (sha256=<hex>)."""
import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import sys

SIGNATURE_HEADER = "X-Maximo-Signature"
MOCK_SECRET = "lab-mock-webhook-secret"
DEFAULT_URL = "http://127.0.0.1:8765/api/webhooks/maximo/workorder-approved"


def sign(secret, raw):
    return "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def build_event(wonum, site="BEDFORD", materials=None, event_id=None, status="APPR"):
    """materials=None sends the thin event Maximo publishes (the agent looks the reserved items up); a list embeds the item numbers."""
    ev = {"event": "workorder.approved", "eventid": event_id or f"EVT-{wonum}-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M%S%f}", "wonum": wonum, "siteid": site,
          "status": status, "changedate": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if materials is not None:
        ev["materials"] = [{"itemnum": m} for m in materials]
    return ev


def send(url, event, secret):
    import requests
    raw = json.dumps(event).encode()
    s = requests.Session()
    s.trust_env = False
    r = s.post(url, data=raw, headers={"Content-Type": "application/json", SIGNATURE_HEADER: sign(secret, raw)}, timeout=30)
    return r.status_code, r.json()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wonum", required=True)
    ap.add_argument("--site", default="BEDFORD")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--secret", default=os.environ.get("MAXIMO_WEBHOOK_SECRET") or MOCK_SECRET)
    ap.add_argument("--item", action="append", help="embed this item number instead of letting the agent look the reserved items up")
    a = ap.parse_args()
    code, body = send(a.url, build_event(a.wonum, a.site, a.item), a.secret)
    print(code, json.dumps(body, indent=1))
    sys.exit(0 if code < 300 else 1)
