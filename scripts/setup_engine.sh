#!/usr/bin/env bash
# Builds Fairy-Stockfish from source (pinned commit) into ./engine/bin/fairy-stockfish.
# The engine is GPL-3.0 licensed; its source is fetched from the official repository
# and is not redistributed by this project.
set -euo pipefail

FSF_REPO="https://github.com/fairy-stockfish/Fairy-Stockfish.git"
FSF_COMMIT="${FSF_COMMIT:-5283883}"   # master as of 2026-11-19, matches pyffish 0.0.91 features
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC_DIR="$ROOT/engine/src"
BIN_DIR="$ROOT/engine/bin"

detect_arch() {
  local os arch
  os="$(uname -s)"; arch="$(uname -m)"
  if [[ "$os" == "Darwin" && "$arch" == "arm64" ]]; then echo "apple-silicon"
  elif [[ "$arch" == "arm64" || "$arch" == "aarch64" ]]; then echo "armv8"
  elif [[ "$arch" == "x86_64" ]]; then
    if grep -q bmi2 /proc/cpuinfo 2>/dev/null || sysctl -n machdep.cpu.leaf7_features 2>/dev/null | grep -qi bmi2; then echo "x86-64-bmi2"; else echo "x86-64-modern"; fi
  else echo "general-64"; fi
}

ARCH="${ARCH:-$(detect_arch)}"
COMP="${COMP:-$(command -v clang++ >/dev/null && echo clang || echo gcc)}"

mkdir -p "$ROOT/engine" "$BIN_DIR"
if [[ ! -d "$SRC_DIR/.git" ]]; then
  git clone --filter=blob:none "$FSF_REPO" "$SRC_DIR"
fi
git -C "$SRC_DIR" fetch --quiet origin
git -C "$SRC_DIR" checkout --quiet "$FSF_COMMIT"

echo "Building Fairy-Stockfish ($FSF_COMMIT) ARCH=$ARCH COMP=$COMP largeboards=yes ..."
make -C "$SRC_DIR/src" -j"$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)" build ARCH="$ARCH" COMP="$COMP" largeboards=yes >"$ROOT/engine/build.log" 2>&1 \
  || { echo "Build failed, see engine/build.log"; exit 1; }
EXE=""; [[ -f "$SRC_DIR/src/stockfish.exe" ]] && EXE=".exe"
cp "$SRC_DIR/src/stockfish$EXE" "$BIN_DIR/fairy-stockfish$EXE"
cp "$SRC_DIR/Copying.txt" "$BIN_DIR/COPYING-fairy-stockfish.txt" 2>/dev/null || true
echo "Installed: $BIN_DIR/fairy-stockfish"
printf 'uci\nquit\n' | "$BIN_DIR/fairy-stockfish$EXE" | head -1
