#!/usr/bin/env bash
# Seed demo data. Usage: scripts/seed-demo.sh [--reset] [--api http://localhost:8000]
cd "$(dirname "$0")/.." || exit 1
PY=.venv/Scripts/python.exe
[ -x "$PY" ] || PY=.venv/bin/python
exec "$PY" scripts/seed-demo.py "$@"
