"""Application paths and engine discovery."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

# The installer puts this file next to the code. An installed copy keeps its data beside the app
# folder, so an update can replace the app without touching anyone's games.
INSTALLED = (PROJECT_ROOT / "INSTALLED").exists()

DATA_DIR = Path(os.environ.get("CHESSLAB_DATA_DIR") or (PROJECT_ROOT.parent if INSTALLED else PROJECT_ROOT) / "data").resolve()
CACHE_DIR = DATA_DIR / "cache"
VARIANT_CACHE_DIR = CACHE_DIR / "variants"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

# Boards larger than 8x8 need a "largeboards" engine build (the setup script builds one).
MAX_FILES = 12
MAX_RANKS = 10
MIN_FILES = 4
MIN_RANKS = 4


def private_dir() -> Path:
    """Where sign-ins are kept: the user's own config folder, never the project or data folder."""
    if os.environ.get("TEMPO_CONFIG_DIR"):
        return Path(os.environ["TEMPO_CONFIG_DIR"])
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Tempo"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "tempo"


def fake_openai() -> dict:
    """Development only: point the sign-in at a stand-in on this computer (tests/fake_openai.py)."""
    url = os.environ.get("TEMPO_FAKE_OPENAI", "")
    return {"issuer": url, "api": f"{url}/v1"} if url.startswith("http://127.0.0.1:") else {}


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
