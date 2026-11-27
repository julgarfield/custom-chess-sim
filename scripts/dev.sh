#!/usr/bin/env bash
# Development mode: backend with auto-reload on :8000 and Vite dev server on :5173.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM
(cd "$ROOT/backend" && uv run uvicorn chesslab.main:app --port 8000 --reload --reload-dir chesslab) &
(cd "$ROOT/frontend" && npm run dev -- --strictPort) &
echo "Open http://localhost:5173"
wait
