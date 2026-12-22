#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"

echo "[1/2] Starting backend at http://localhost:8000"
(cd "$ROOT/backend" && python -m app.main) &
BACKEND_PID=$!

echo "[2/2] Starting frontend at http://localhost:5173"
(cd "$ROOT/frontend" && npm run dev) &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true" EXIT
wait
