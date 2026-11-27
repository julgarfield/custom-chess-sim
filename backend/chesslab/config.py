"""Application paths and engine discovery."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

DATA_DIR = Path(os.environ.get("CHESSLAB_DATA_DIR", PROJECT_ROOT / "data")).resolve()
CACHE_DIR = DATA_DIR / "cache"
VARIANT_CACHE_DIR = CACHE_DIR / "variants"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

# Boards larger than 8x8 need a "largeboards" engine build (the setup script builds one).
MAX_FILES = 12
MAX_RANKS = 10
MIN_FILES = 4
MIN_RANKS = 4


def engine_path() -> str | None:
    """Locate the Fairy-Stockfish binary: $FSF_PATH > ./engine/bin > PATH."""
    candidates = [
        os.environ.get("FSF_PATH"),
        str(PROJECT_ROOT / "engine" / "bin" / "fairy-stockfish"),
        str(PROJECT_ROOT / "engine" / "bin" / "fairy-stockfish.exe"),
        shutil.which("fairy-stockfish"),
        shutil.which("fairy-stockfish-largeboard_x86-64"),
    ]
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    return None


# Optional NNUE network for *standard chess only* (custom variants always use the
# classical evaluation, which understands arbitrary pieces).
STANDARD_EVALFILE = os.environ.get("FSF_CHESS_EVALFILE") or None


def ensure_dirs() -> None:
    for d in (DATA_DIR, CACHE_DIR, VARIANT_CACHE_DIR, DATA_DIR / "pieces", DATA_DIR / "variants",
              DATA_DIR / "positions", DATA_DIR / "experiments"):
        d.mkdir(parents=True, exist_ok=True)
