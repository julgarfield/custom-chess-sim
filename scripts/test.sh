#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$ROOT/backend" && uv run pytest -q)
(cd "$ROOT/frontend" && npx tsc -b --noEmit && npx vitest run)
