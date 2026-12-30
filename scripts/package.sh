#!/usr/bin/env bash
# Assembles release/tempo-<platform>.tar.gz from a built engine, a built frontend and a uv binary.
# Usage: scripts/package.sh <platform> <path to uv>      (run by .github/workflows/release.yml)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLATFORM="$1" UV="$2"
cd "$ROOT"
OUT="$ROOT/release/build/tempo"
rm -rf "$ROOT/release/build"
mkdir -p "$OUT/backend" "$OUT/frontend" "$OUT/engine" "$OUT/scripts" "$OUT/bin"
cp -R backend/chesslab backend/pyproject.toml backend/uv.lock "$OUT/backend/"
find "$OUT/backend" -name __pycache__ -type d -prune -exec rm -rf {} +
cp -R frontend/dist "$OUT/frontend/dist"
cp -R engine/bin "$OUT/engine/bin"
cp -R packaging "$OUT/packaging"
cp scripts/install.sh scripts/install.ps1 "$OUT/scripts/"
if [[ "$PLATFORM" == windows* ]]; then cp "${UV%.exe}.exe" "$OUT/bin/uv.exe"; else cp "$UV" "$OUT/bin/uv"; fi
cp LICENSE NOTICE.md README.md "$OUT/"
touch "$OUT/INSTALLED"
tar -czf "release/tempo-$PLATFORM.tar.gz" -C "$ROOT/release/build" tempo
rm -rf "$ROOT/release/build"
ls -lh "release/tempo-$PLATFORM.tar.gz"
