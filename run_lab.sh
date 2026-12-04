#!/usr/bin/env sh
# Linux/macOS wrapper: ./run_lab.sh [--no-reset|--stop|--foreground]  (see run_lab.py)
cd "$(dirname "$0")" && exec python3 run_lab.py "$@"
