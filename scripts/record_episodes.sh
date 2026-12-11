#!/usr/bin/env bash
# Record the Torq product films: one 1920x1080, 30 fps screen recording of the web app per episode (E1..E11),
# with a scenes.json per episode for the editor and the narration. Run it inside a Linux sandbox (see README.md):
#
#   bash scripts/record_episodes.sh                         # all eleven episodes against the mocks
#   EPISODES=E1,E4 bash scripts/record_episodes.sh          # a selection
#   SAP_MODE=real SAP_BASE_URL=... SAP_USER=... SAP_PASSWORD=... SAP_TLS_VERIFY=true bash scripts/record_episodes.sh
#
# What it does: venv, npm ci, next build with MRO_API_URL set (read at build time), start the lab (mock Maximo, mock SAP in
# mock mode, connector mocks, console on :8765) and the web app on :3000, then for each episode: reset the lab to that
# episode's starting state, record with Playwright (playwright.record.config.ts), convert the webm to H.264 MP4 at 30 fps.
#
# Output: out/<episode>/{screen.mp4,scenes.json,final.png}, plus out/<episode>/frames/*.png (stills for a quick look),
# out/summary.json and out/summary.txt, and out/review.tar.gz (everything except the MP4s, small enough to fetch at once).
# With CAPTURE_SAP=1 and SAP_MODE=real it also records out/<episode>/sap.mp4 (SAP WebGUI evidence screens; UNTESTED).
#
# Environment (all optional):
#   EPISODES        comma list, default all
#   SAP_MODE        mock (default) or real. Real mode: the console talks to the SAP in SAP_BASE_URL (SAP_USER, SAP_PASSWORD,
#                   SAP_CLIENT, SAP_TLS_VERIFY pass through unchanged), the mock SAP is not started, and before every
#                   episode `python -I sap_align.py --episode <E> --execute` resets SAP to that episode's starting state.
#   CAPTURE_SAP     1 = also record the SAP WebGUI clip (real mode only; skipped on the mocks)
#   REC_PACE, REC_DWELL_MS, REC_TYPE_MS   pacing, see web/e2e/record/cursor.ts (default 1, 1200, 85)
#   SEED_WEEK       1 = seed the demo week after each reset (mock only). Default 0: the week executes proposals that
#                   E1 and E10 need open (BRG-6310-SKF merge, BRG-6204 and COUP-GRID-1060 transfers).
#   OUT_DIR         output directory, default <repo>/out
#   KEEP_RAW        1 = keep the Playwright webm next to the mp4
#   SKIP_INSTALL    1 = reuse an existing venv, node_modules and build (for reruns in the same sandbox)
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${OUT_DIR:-$REPO/out}"
VENV=/tmp/v
PY="$VENV/bin/python"
SAP_MODE="${SAP_MODE:-mock}"
CONSOLE=http://127.0.0.1:8765
WEB=http://127.0.0.1:3000
ALL="E1 E2 E3 E4 E5 E6 E7 E8 E9 E10 E11"
PIDS=()
FAILED=0

ts() { date -u +%H:%M:%S; }
phase() { echo "[$(ts)] ===== $1 ====="; }
die() { echo "[$(ts)] FATAL: $*" >&2; exit 2; }

IFS=', ' read -r -a EPS <<< "${EPISODES:-$ALL}"
[ "${#EPS[@]}" -gt 0 ] || die "no episodes selected"
for e in "${EPS[@]}"; do [[ " $ALL " == *" $e "* ]] || die "unknown episode '$e' (E1..E11)"; done
[ "$SAP_MODE" = mock ] || [ "$SAP_MODE" = real ] || die "SAP_MODE must be mock or real"
if [ "$SAP_MODE" = real ]; then
  for v in SAP_BASE_URL SAP_USER SAP_PASSWORD; do
    [ -n "${!v:-}" ] || die "$v is required in real mode"   # names only, never values
  done
  export SAP_MODE=real
  echo "real mode: SAP_BASE_URL set, SAP_USER set, SAP_PASSWORD set, SAP_TLS_VERIFY=${SAP_TLS_VERIFY:-true}"
else
  unset SAP_MODE
  SAP_MODE=mock
fi

mkdir -p "$OUT" "$REPO/runtime"
OUT="$(cd "$OUT" && pwd)"
SOURCE_REVISION="${E2B_SOURCE_REVISION:-$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)}"
printf '{"source_revision":"%s","sap_mode":"%s","maximo_mode":"mock"}\n' "$SOURCE_REVISION" "$SAP_MODE" > "$OUT/provenance.json"

stop_ours() {
  local p
  for p in "${PIDS[@]:-}"; do
    if [ -n "$p" ]; then kill "$p" 2>/dev/null; fi
  done
  PIDS=()
}

pack() {
  # Everything small, in one archive: scenes, stills, summary, failure screenshots. The MP4s are fetched one by one.
  ( cd "$OUT" && find . -type f \( -name '*.json' -o -name '*.png' -o -name '*.txt' \) -print0 | tar czf review.tar.gz --null -T - ) 2>/dev/null \
    && echo "[$(ts)] packed review.tar.gz"
}

on_exit() {
  local code=$?
  stop_ours
  pack || true
  exit "$code"
}
trap on_exit EXIT

wait_url() { # url name [seconds]
  local url="$1" name="$2" secs="${3:-60}" i code
  for ((i = 0; i < secs * 2; i++)); do
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "$url" || true)
    if [ -n "$code" ] && [ "$code" != "000" ]; then echo "[$(ts)] $name is up"; return 0; fi
    sleep 0.5
  done
  echo "[$(ts)] $name did not answer at $url within ${secs}s" >&2
  return 1
}

post() { curl -fsS -X POST -H 'Content-Type: application/json' -d '{}' "$CONSOLE$1"; }

cd "$REPO"

if [ "${SKIP_INSTALL:-0}" != 1 ]; then
  phase "python venv"
  python3 -m venv "$VENV" || die "venv failed"
  "$VENV/bin/pip" install -q requests || die "pip install failed"
fi

CONSOLE_PID=""
start_console() {
  if [ -n "$CONSOLE_PID" ]; then
    kill "$CONSOLE_PID" 2>/dev/null
    wait "$CONSOLE_PID" 2>/dev/null
  fi
  local args=(--port 8765)
  if [ "$SAP_MODE" = real ]; then args+=(--allow-real-execute); fi
  mkdir -p "$REPO/runtime"
  (cd "$REPO" && exec "$PY" -I console/server.py "${args[@]}" > runtime/console.out.log 2> runtime/console.err.log) &
  CONSOLE_PID=$!
  PIDS+=("$CONSOLE_PID")
  wait_url "$CONSOLE/api/overview" console 60 || { tail -n 20 "$REPO/runtime/console.err.log" >&2; die "console did not start"; }
}

phase "lab: mock Maximo, $([ "$SAP_MODE" = real ] && echo 'real SAP' || echo 'mock SAP'), connector mocks, console"
rm -f runtime/proposals.json runtime/ledger.jsonl runtime/audit.jsonl
"$PY" -I maximo_connector/server.py --port 8701 --reset > runtime/maximo_connector.out.log 2> runtime/maximo_connector.err.log &
PIDS+=($!)
wait_url http://127.0.0.1:8701/_admin/health maximo_connector || die "mock Maximo did not start"
if [ "$SAP_MODE" != real ]; then
  "$PY" -I sap_connector/server.py --port 8702 --reset > runtime/sap_connector.out.log 2> runtime/sap_connector.err.log &
  PIDS+=($!)
  wait_url http://127.0.0.1:8702/_admin/health sap_connector || die "mock SAP did not start"
fi
"$PY" -I connectors/mocks/serve.py > runtime/connector_mocks.out.log 2> runtime/connector_mocks.err.log &
PIDS+=($!)
wait_url http://127.0.0.1:8703/health supplier_catalog || die "supplier catalog mock did not start"
wait_url http://127.0.0.1:8704/health graph_drafts || die "graph drafts mock did not start"
start_console

cd "$REPO/web"
if [ "${SKIP_INSTALL:-0}" != 1 ]; then
  phase "web: npm ci and build (MRO_API_URL is read at build time)"
  npm ci || die "npm ci failed"
  MRO_API_URL="$CONSOLE" npm run build || die "next build failed"
  phase "playwright: chromium and its system libraries"
  if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
    sudo -E env "PATH=$PATH" npx playwright install-deps chromium || die "install-deps failed"
  else
    npx playwright install-deps chromium || die "install-deps failed"
  fi
  npx playwright install chromium || die "playwright install failed"
fi
phase "web: serve on :3000"
npm start -- -p 3000 > "$REPO/runtime/next.out.log" 2> "$REPO/runtime/next.err.log" &
PIDS+=($!)
wait_url "$WEB/" next 90 || die "web app did not start"
curl -fsS "$WEB/api/overview" > /dev/null || die "the web app does not reach the console through /api (MRO_API_URL at build time?)"

# E11 needs a price difference between the plants. The mock reads it from config/mapping.json valuation_factor; the real
# appliance needs the standard price of the material in plant 1720 to differ (MR21), which nothing here posts for you.
MAPPING_ORIG=""
set_valuation_factor() { # on|off
  if [ "$SAP_MODE" = real ]; then return 0; fi
  if [ "$1" = on ] && [ -z "$MAPPING_ORIG" ]; then
    MAPPING_ORIG="$(cat "$REPO/config/mapping.json")"
    "$PY" -I - "$REPO/config/mapping.json" <<'PYEOF'
import json, sys
p = sys.argv[1]
m = json.load(open(p, encoding="utf-8"))
m["valuation_factor"] = {"1720": 1.06}
json.dump(m, open(p, "w", encoding="utf-8"), indent=2)
PYEOF
    start_console
  elif [ "$1" = off ] && [ -n "$MAPPING_ORIG" ]; then
    printf '%s\n' "$MAPPING_ORIG" > "$REPO/config/mapping.json"
    MAPPING_ORIG=""
    start_console
  fi
  return 0
}

reset_episode() { # E
  local e="$1"
  if [ "$SAP_MODE" = real ]; then
    curl -fsS -X POST -H 'Content-Type: application/json' --data "{\"episode\":\"$e\"}" "$CONSOLE/api/reset" > /dev/null || return 1
    ( cd "$REPO" && "$PY" -I sap_align.py --episode "$e" --execute ) || return 1
    post /api/scan > /dev/null || return 1
  else
    post "/api/episodes/$e/reset" > /dev/null || return 1
    if [ "${SEED_WEEK:-0}" = 1 ]; then post /api/demo/week > /dev/null || echo "warn: demo week failed" >&2; fi
  fi
  return 0
}

encode() { # src dst
  [ -s "$1" ] || return 1
  ffmpeg -nostdin -y -loglevel error -i "$1" -vf "fps=30,scale=1920:1080:flags=lanczos,format=yuv420p" -c:v libx264 -preset medium -crf 20 -movflags +faststart -an "$2"
}

probe_and_finish() { # mp4 scenes
  "$PY" -I - "$1" "$2" <<'PYEOF'
import json, subprocess, sys
mp4, scenes = sys.argv[1], sys.argv[2]
p = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,avg_frame_rate,codec_name:format=duration",
                                        "-of", "json", mp4]))
s = p["streams"][0]
n, d = (s["avg_frame_rate"].split("/") + ["1"])[:2]
meta = {"width": s["width"], "height": s["height"], "fps": round(float(n) / float(d), 2), "codec": s["codec_name"], "duration_s": round(float(p["format"]["duration"]), 2)}
try:
    doc = json.load(open(scenes, encoding="utf-8"))
except Exception:
    doc = {}
doc["video"] = {**doc.get("video", {}), **meta}
json.dump(doc, open(scenes, "w", encoding="utf-8"), indent=2)
print(json.dumps(meta))
PYEOF
}

stills() { # E mp4
  local dur n pct
  dur="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$2" 2>/dev/null | cut -d. -f1)"
  [ -n "$dur" ] || return 0
  mkdir -p "$OUT/$1/frames"
  n=1
  for pct in 12 35 60 85; do
    ffmpeg -nostdin -y -loglevel error -ss "$((dur * pct / 100))" -i "$2" -frames:v 1 "$OUT/$1/frames/f$n.png" || true
    n=$((n + 1))
  done
}

sap_targets() {
  "$PY" -I - "$REPO" <<'PYEOF'
import json, sys
sys.path.insert(0, sys.argv[1])
from agent import episodes
out = {}
for e in episodes.EPISODES:
    mats = []
    for v in episodes.real_materials(e["id"]).values():
        m = v.get("material") if isinstance(v, dict) else v
        if m and m not in mats:
            mats.append(m)
    out[e["id"]] = {"materials": mats, "transactions": [t for t in e["sap_transactions"] if t in ("MB51", "MMBE")], "plants": ["1710", "1720"]}
print(json.dumps(out))
PYEOF
}

SUMMARY="$OUT/summary.json"
echo "[]" > "$SUMMARY"
add_summary() { # E status exit
  "$PY" -I - "$SUMMARY" "$1" "$2" "$3" "$OUT/$1/scenes.json" <<'PYEOF'
import json, sys
path, ep, status, code, scenes = sys.argv[1:6]
rows = json.load(open(path, encoding="utf-8"))
try:
    doc = json.load(open(scenes, encoding="utf-8"))
except Exception:
    doc = {}
v = doc.get("video", {})
rows = [r for r in rows if r["episode"] != ep] + [{
    "episode": ep, "status": status, "playwright_exit": int(code),
    "duration_s": v.get("duration_s"), "resolution": f'{v.get("width")}x{v.get("height")}' if v.get("duration_s") else None, "fps": v.get("fps"),
    "scenes": len(doc.get("scenes", [])), "warnings": len(doc.get("warnings", [])), "error": (doc.get("error") or "").split("\n")[0] or None}]
rows.sort(key=lambda r: int(r["episode"][1:]))
json.dump(rows, open(path, "w", encoding="utf-8"), indent=2)
PYEOF
}

cd "$REPO/web"
export RECORD_OUT="$OUT" RECORD_RAW_DIR=/tmp/pw-raw
for E in "${EPS[@]}"; do
  phase "$E: reset"
  if [ "$E" = E11 ]; then set_valuation_factor on; else set_valuation_factor off; fi
  rm -rf "${OUT:?}/${E:?}" /tmp/pw-raw
  mkdir -p "$OUT/$E"
  if ! reset_episode "$E"; then
    echo "[$(ts)] $E: reset failed"
    FAILED=$((FAILED + 1))
    add_summary "$E" "fail (reset)" 99
    continue
  fi
  phase "$E: record"
  EPISODES="$E" npx playwright test -c playwright.record.config.ts run.record.ts
  code=$?

  phase "$E: encode"
  if encode "$OUT/$E/raw.webm" "$OUT/$E/screen.mp4"; then
    if probe_and_finish "$OUT/$E/screen.mp4" "$OUT/$E/scenes.json"; then
      stills "$E" "$OUT/$E/screen.mp4"
    elif [ "$code" = 0 ]; then
      code=96
    fi
  else
    echo "[$(ts)] $E: no video to encode"
    if [ "$code" = 0 ]; then code=97; fi
  fi
  if [ "${KEEP_RAW:-0}" != 1 ]; then rm -f "${OUT:?}/${E:?}/raw.webm"; fi

  if [ "${CAPTURE_SAP:-0}" = 1 ]; then
    if [ "$SAP_MODE" = real ]; then
      phase "$E: SAP WebGUI capture (untested against real SAP)"
      if SAP_TARGETS="$(sap_targets)" EPISODES="$E" npx playwright test -c playwright.record.config.ts sap.record.ts \
        && encode "$OUT/$E/sap.webm" "$OUT/$E/sap.mp4"; then
        rm -f "${OUT:?}/${E:?}/sap.webm"
      else
        echo "[$(ts)] $E: SAP capture reported a failure"
        if [ "$code" = 0 ]; then code=98; fi
      fi
    else
      echo "[$(ts)] $E: CAPTURE_SAP skipped: mock mode"
    fi
  fi

  if [ "$code" = 0 ]; then
    add_summary "$E" pass "$code"
  else
    FAILED=$((FAILED + 1))
    add_summary "$E" fail "$code"
  fi
done
set_valuation_factor off

phase "summary"
"$PY" -I - "$SUMMARY" > "$OUT/summary.txt" <<'PYEOF'
import json, sys
for r in json.load(open(sys.argv[1], encoding="utf-8")):
    print(f'{r["episode"]:<4} {r["status"]:<5} {str(r["duration_s"]) + "s":<9} {r["resolution"] or "-":<10} {r["fps"] or "-"} fps  scenes={r["scenes"]} warnings={r["warnings"]}' + (f'  error: {r["error"]}' if r.get("error") else ""))
PYEOF
cat "$OUT/summary.txt"
echo "[$(ts)] ===== done: $FAILED failed ====="
[ "$FAILED" -eq 0 ]
