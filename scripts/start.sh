#!/usr/bin/env bash
# Production-style run: build the frontend once and serve everything from the backend on :8000.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$ROOT/frontend" && npm run build)
echo "Open http://localhost:8000"
cd "$ROOT/backend" && exec uv run uvicorn chesslab.main:app --host 127.0.0.1 --port 8000
