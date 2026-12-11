#!/usr/bin/env bash
# Render the explainer pack inside an E2B sandbox (4 CPU, Linux). Never run this on a workstation.
#   bash media/motion/e2b-render.sh stills [ids...]   PNG stills plus one contact sheet per film and aspect, in $OUT
#   bash media/motion/e2b-render.sh video             30 fps MP4s, contact sheets, ffprobe report, packed to $OUT/pack.tar
# Environment: OUT (default /tmp/out), TIMES (stills), JOBS (parallel renders, default 3).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="${OUT:-/tmp/out}"
JOBS="${JOBS:-3}"
export PLAYWRIGHT_BROWSERS_PATH=/tmp/pwb
export PLAYWRIGHT_MODULE=/tmp/pw/node_modules/playwright
if [ ! -d "$PLAYWRIGHT_MODULE" ]; then
  mkdir -p /tmp/pw && (cd /tmp/pw && npm init -y >/dev/null && npm i playwright >/dev/null 2>&1)
  sudo env "PATH=$PATH" PLAYWRIGHT_BROWSERS_PATH=/tmp/pwb node /tmp/pw/node_modules/playwright/cli.js install --with-deps chromium >/dev/null 2>&1
fi
mkdir -p "$OUT"
python3 "$ROOT/media/motion/build_pages.py" >/dev/null
mode="${1:-stills}"; shift || true

if [ "$mode" = "stills" ]; then
  TIMES="${TIMES:-3,8,13,19}"
  if [ $# -gt 0 ]; then sel=("$@"); else sel=(--all); fi
  node "$ROOT/media/motion/render.mjs" "${sel[@]}" --aspect both --format png --times "$TIMES" --jobs "$JOBS" --out "$OUT/stills" | tee "$OUT/render.log"
  grep AUDIT "$OUT/render.log" | sort -u > "$OUT/audit.txt" || true
  mkdir -p "$OUT/sheets"
  for id in $(ls "$OUT/stills" | sed -E 's/-(16x9|9x16)-.*//' | sort -u); do
    for asp in 16x9 9x16; do
      inputs=(); n=0
      IFS=',' read -ra TS <<<"$TIMES"
      for t in "${TS[@]}"; do
        f="$(printf '%s/stills/%s-%s-t%s.png' "$OUT" "$id" "$asp" "$(printf '%.2f' "$t" | tr . p)")"
        [ -f "$f" ] && { inputs+=(-i "$f"); n=$((n+1)); }
      done
      [ "$n" -gt 0 ] || continue
      if [ "$asp" = 16x9 ]; then w=960; lay="0_0|w0_0|0_h0|w0_h0"; else w=540; lay="0_0|w0_0|w0+w1_0|w0+w1+w2_0"; fi
      ffmpeg -y -loglevel error "${inputs[@]}" -filter_complex "$(for i in $(seq 0 $((n-1))); do printf '[%d:v]scale=%d:-1[s%d];' "$i" "$w" "$i"; done)$(for i in $(seq 0 $((n-1))); do printf '[s%d]' "$i"; done)xstack=inputs=$n:layout=$lay[o]" -map "[o]" -frames:v 1 "$OUT/sheets/$id-$asp.png" || true
    done
  done
  ls "$OUT/sheets"
  tar -C "$OUT" -cf "$OUT/pack.tar" sheets stills audit.txt
elif [ "$mode" = "video" ]; then
  node "$ROOT/media/motion/render.mjs" --all --aspect both --format mp4 --fps 30 --jobs "$JOBS" --out "$OUT/mp4" | tee "$OUT/render.log"
  grep AUDIT "$OUT/render.log" | sort -u > "$OUT/audit.txt" || true
  mkdir -p "$OUT/sheets"
  : > "$OUT/probe.txt"
  for f in "$OUT"/mp4/*.mp4; do
    b="$(basename "$f" .mp4)"
    dur="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")"
    ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,nb_frames,codec_name,pix_fmt -show_entries format=duration,size -of default=nw=1 "$f" | tr '\n' ' ' | sed "s|^|$b |" >> "$OUT/probe.txt"; echo >> "$OUT/probe.txt"
    case "$b" in
      *9x16) w=360; tile=6x2;;
      *) w=640; tile=4x3;;
    esac
    ffmpeg -y -loglevel error -i "$f" -vf "fps=12/$dur,scale=$w:-1,tile=$tile" -frames:v 1 "$OUT/sheets/$b.png"
  done
  cat "$OUT/probe.txt"
  tar -C "$OUT" -cf "$OUT/pack.tar" mp4 sheets probe.txt audit.txt
  ls -la "$OUT/pack.tar"
fi
