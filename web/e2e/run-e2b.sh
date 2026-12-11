#!/usr/bin/env bash
# Full verification inside an E2B sandbox: start the lab (mock Maximo, mock SAP, connector mocks, console), seed the demo week,
# lint + typecheck + build the web app, serve it, run the Playwright screens, and pack the screenshots.
# Run from anywhere; the repo is expected at /home/user/repo. Output: /home/user/out.tar.gz (also written on failure).
set -euo pipefail

REPO=/home/user/repo
OUT=/home/user/out.tar.gz
PY=/tmp/v/bin/python
PHASE="start"

ts() { date -u +%H:%M:%S; }
phase() { PHASE="$1"; echo "[$(ts)] ===== $1 ====="; }

pack() {
  cd "$REPO" || return 0
  local paths=()
  [ -d web/e2e/screenshots ] && paths+=(web/e2e/screenshots)
  [ -d web/test-results ] && paths+=(web/test-results)
  if [ "${#paths[@]}" -gt 0 ]; then
    tar czf "$OUT" "${paths[@]}" && echo "[$(ts)] packed ${paths[*]} -> $OUT"
  else
    echo "[$(ts)] no screenshots or test results to pack"
  fi
}

on_exit() {
  local code=$?
  if [ "$code" -ne 0 ]; then
    echo "[$(ts)] FAILED in phase '$PHASE' (exit $code)"
  fi
  pack || true
  # Stop everything we started so the sandbox is left clean.
  jobs -p | xargs -r kill 2>/dev/null || true
  exit "$code"
}
trap on_exit EXIT

wait_url() { # url name [seconds]
  local url="$1" name="$2" secs="${3:-60}" i
  for ((i = 0; i < secs * 2; i++)); do
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "$url" || true)
    if [ "$code" != "000" ] && [ -n "$code" ]; then
      echo "[$(ts)] $name is up ($url)"
      return 0
    fi
    sleep 0.5
  done
  echo "[$(ts)] $name did not answer at $url within ${secs}s" >&2
  return 1
}

cd "$REPO"

phase "python venv"
python3 -m venv /tmp/v
/tmp/v/bin/pip install -q requests

phase "lab: reset state and start mocks"
mkdir -p runtime
rm -f runtime/proposals.json runtime/ledger.jsonl runtime/audit.jsonl
$PY -I maximo_connector/server.py --port 8701 --reset > runtime/maximo_connector.out.log 2> runtime/maximo_connector.err.log &
$PY -I sap_connector/server.py --port 8702 --reset > runtime/sap_connector.out.log 2> runtime/sap_connector.err.log &
wait_url http://127.0.0.1:8701/_admin/health maximo_connector
wait_url http://127.0.0.1:8702/_admin/health sap_connector

phase "lab: connector mocks and console"
$PY -I connectors/mocks/serve.py > runtime/connector_mocks.out.log 2> runtime/connector_mocks.err.log &
wait_url http://127.0.0.1:8703/health supplier_catalog
wait_url http://127.0.0.1:8704/health graph_drafts
$PY -I console/server.py --port 8765 > runtime/console.out.log 2> runtime/console.err.log &
wait_url http://127.0.0.1:8765/api/overview console

phase "seed the demo week"
curl -fsS -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8765/api/demo/week | head -c 600
echo

phase "web: install, lint, typecheck, build"
cd "$REPO/web"
npm ci
npm run lint
npm run typecheck
npm run build

phase "web: serve on :3000"
npm start -- -p 3000 > "$REPO/runtime/next.out.log" 2> "$REPO/runtime/next.err.log" &
wait_url http://127.0.0.1:3000/ next 90

phase "playwright"
if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
  sudo -E env "PATH=$PATH" npx playwright install-deps chromium
else
  npx playwright install-deps chromium
fi
npx playwright install chromium
npx playwright test

echo "[$(ts)] ===== done ====="
