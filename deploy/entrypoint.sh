#!/usr/bin/env bash
# Hosted demo: console + both mocks on loopback, product UI on :3000, demo data reset every RESET_MINUTES (default 30).
set -eu
cd /app
export TORQ_HOSTED_DEMO=1
unset SAP_MODE SAP_BASE_URL SAP_USER SAP_PASSWORD MAXIMO_BASE_URL MAXIMO_APIKEY 2>/dev/null || true
python3 run_lab.py --foreground --host 127.0.0.1 &
LAB=$!
python3 - <<'PY'
import time, urllib.request
for _ in range(120):
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/", timeout=2); break
    except Exception:
        time.sleep(1)
urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8765/api/scan", data=b"{}", headers={"Content-Type": "application/json"}), timeout=120)
PY
(
  while sleep "$(( ${RESET_MINUTES:-30} * 60 ))"; do
    python3 -c 'import urllib.request as u
for p in ("/api/reset", "/api/scan"):
    u.urlopen(u.Request("http://127.0.0.1:8765" + p, data=b"{}", headers={"Content-Type": "application/json"}), timeout=120)
print("demo reset", flush=True)' || echo "demo reset failed"
  done
) &
cd /app/web-standalone
HOSTNAME=0.0.0.0 PORT=3000 node server.js &
WEB=$!
wait -n "$LAB" "$WEB" 2>/dev/null || wait "$LAB"
exit 1
