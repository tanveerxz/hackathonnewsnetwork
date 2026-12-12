#!/usr/bin/env bash
# Start the whole HNN stack: TuringDB (Docker), cloudflared tunnel, backend (:8000), web (:3000).
# Usage: bash scripts/start-all.sh [--no-tunnel] [--no-turingdb]
# Logs: scripts/.backend.log scripts/.web.log scripts/.tunnel.log
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="$ROOT/.venv/Scripts/python.exe"
[ -x "$PY" ] || PY="$ROOT/.venv/bin/python"

NO_TUNNEL=0; NO_TDB=0
for a in "$@"; do
  case "$a" in --no-tunnel) NO_TUNNEL=1 ;; --no-turingdb) NO_TDB=1 ;; esac
done

kill_port() {
  local pid
  pid=$(netstat -ano 2>/dev/null | grep ":$1 " | grep LISTENING | awk '{print $5}' | head -1)
  [ -n "${pid:-}" ] && taskkill //PID "$pid" //F >/dev/null 2>&1 && echo "stopped old process on :$1"
}

echo "== HNN start-all"
"$PY" -m backend.config | grep -E "MISSING" && echo "(missing keys above: those features run in fallback mode)"

if [ $NO_TDB -eq 0 ] && [ -f scripts/turingdb-start.sh ]; then
  echo "== TuringDB"
  bash scripts/turingdb-start.sh || echo "TuringDB failed to start: graph falls back to SQLite"
fi

PUBLIC=""
if [ $NO_TUNNEL -eq 0 ]; then
  echo "== tunnel"
  pkill -f "cloudflared tunnel --url" 2>/dev/null || taskkill //IM cloudflared.exe //F >/dev/null 2>&1
  : > scripts/.tunnel.log
  (cloudflared tunnel --url http://localhost:3000 --no-autoupdate > scripts/.tunnel.log 2>&1 &)
  for i in $(seq 1 30); do
    PUBLIC=$(grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" scripts/.tunnel.log | head -1)
    [ -n "$PUBLIC" ] && break; sleep 1
  done
  [ -z "$PUBLIC" ] && echo "tunnel did not come up: phones cannot reach /tip"
fi

echo "== backend :8000"
kill_port 8000
(PUBLIC_BASE_URL="$PUBLIC" "$PY" -m uvicorn backend.app:app --port 8000 --reload --reload-dir backend --reload-dir media > scripts/.backend.log 2>&1 &)
for i in $(seq 1 30); do curl -s localhost:8000/api/health >/dev/null && break; sleep 1; done
grep -E "mounted|FAILED" scripts/.backend.log

echo "== web :3000"
if ! curl -s -o /dev/null localhost:3000/tip; then
  (cd web && npx next dev -p 3000 > ../scripts/.web.log 2>&1 &)
  for i in $(seq 1 60); do curl -s -o /dev/null localhost:3000/tip && break; sleep 1; done
else
  echo "web already running"
fi

echo
echo "Mission control : http://localhost:3000/"
echo "Broadcast       : http://localhost:3000/broadcast"
echo "TuringDB UI     : http://localhost:8080"
if [ -n "$PUBLIC" ]; then
  echo "TIP (phones)    : $PUBLIC/tip"
  echo "QR screen       : $PUBLIC/qr"
fi
