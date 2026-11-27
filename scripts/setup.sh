#!/usr/bin/env bash
# One-time setup: build the engine, install backend and frontend dependencies.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/ (or: brew install uv)"; exit 1; }
command -v npm >/dev/null || { echo "Node.js 18+ / npm is required"; exit 1; }

if [[ -x engine/bin/fairy-stockfish ]]; then
  echo "Engine already built (engine/bin/fairy-stockfish)"
elif command -v make >/dev/null && command -v git >/dev/null; then
  ./scripts/setup_engine.sh
elif command -v fairy-stockfish >/dev/null; then
  echo "Using fairy-stockfish from PATH"
else
  echo "Cannot build the engine (need git + make + a C++ compiler). Alternatively: brew install fairy-stockfish"
  exit 1
fi

(cd backend && uv sync)
(cd frontend && npm install)
echo
echo "Setup complete. Start the app with: ./scripts/dev.sh   (or ./scripts/start.sh for a single-process build)"
