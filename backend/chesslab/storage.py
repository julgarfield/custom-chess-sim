"""Tiny JSON-file repositories under ``data/`` (one file per document)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Generic, Type, TypeVar

from pydantic import BaseModel

from . import config
from .models import PieceDef, SavedPosition, VariantSpec
from .standard import STANDARD_BY_ID, STANDARD_PIECES

T = TypeVar("T", bound=BaseModel)


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "item")[:48]


class JsonRepo(Generic[T]):
    def __init__(self, folder: Path, model: Type[T]):
        self.folder = folder
        self.model = model
        self._lock = threading.Lock()

    def _path(self, item_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", item_id):
            raise KeyError(item_id)
        return self.folder / f"{item_id}.json"

    def list(self) -> list[T]:
        self.folder.mkdir(parents=True, exist_ok=True)
        out = []
        for p in sorted(self.folder.glob("*.json")):
            try:
                out.append(self.model.model_validate_json(p.read_text(encoding="utf-8")))
            except Exception:  # corrupt file: skip rather than break the app
                continue
        return out

    def get(self, item_id: str) -> T | None:
        try:
            p = self._path(item_id)
        except KeyError:
            return None
        if not p.exists():
            return None
        return self.model.model_validate_json(p.read_text(encoding="utf-8"))

    def save(self, item: T) -> T:
        item_id = getattr(item, "id")
        p = self._path(item_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with self._lock:
            tmp.write_text(item.model_dump_json(indent=2), encoding="utf-8")
            os.replace(tmp, p)
        return item

    def delete(self, item_id: str) -> bool:
        p = self._path(item_id)
        if p.exists():
            p.unlink()
            return True
        return False

    def unique_id(self, name: str, reserved: set[str] | None = None) -> str:
        base = slugify(name)
        reserved = reserved or set()
        cand = base
        while cand in reserved or self._path(cand).exists():
            cand = f"{base}-{uuid.uuid4().hex[:4]}"
        return cand


class PieceLibrary:
    """Standard pieces (read-only) + user pieces stored as JSON."""

    def __init__(self, folder: Path):
        self.repo = JsonRepo(folder, PieceDef)

    def all(self) -> list[PieceDef]:
        return list(STANDARD_PIECES) + sorted(self.repo.list(), key=lambda p: p.name.lower())

    def get(self, piece_id: str) -> PieceDef | None:
        return STANDARD_BY_ID.get(piece_id) or self.repo.get(piece_id)

    def save(self, piece: PieceDef) -> PieceDef:
        if piece.id in STANDARD_BY_ID:
            raise ValueError("standard pieces cannot be modified; duplicate it instead")
        piece.builtin = False
        piece.fsfName = None
        piece.updatedAt = time.time()
        return self.repo.save(piece)

    def delete(self, piece_id: str) -> bool:
        if piece_id in STANDARD_BY_ID:
            raise ValueError("standard pieces cannot be deleted")
        return self.repo.delete(piece_id)

    def new_id(self, name: str) -> str:
        return self.repo.unique_id(name, reserved=set(STANDARD_BY_ID))


class Stores:
    def __init__(self, data_dir: Path | None = None):
        data_dir = data_dir or config.DATA_DIR
        self.pieces = PieceLibrary(data_dir / "pieces")
        self.variants = JsonRepo(data_dir / "variants", VariantSpec)
        self.positions = JsonRepo(data_dir / "positions", SavedPosition)
        self.experiments_dir = data_dir / "experiments"
        self.experiments_dir.mkdir(parents=True, exist_ok=True)


def seed_examples(stores: Stores) -> None:
    """Install example pieces/variants on first run (never overwrites user files)."""
    seed_dir = Path(__file__).parent / "seed"
    marker = config.DATA_DIR / ".seeded"
    if marker.exists():
        return
    for p in sorted((seed_dir / "pieces").glob("*.json")):
        piece = PieceDef.model_validate_json(p.read_text(encoding="utf-8"))
        if not stores.pieces.get(piece.id):
            stores.pieces.save(piece)
    for p in sorted((seed_dir / "variants").glob("*.json")):
        v = VariantSpec.model_validate_json(p.read_text(encoding="utf-8"))
        if v.id and not stores.variants.get(v.id):
            stores.variants.save(v)
    marker.write_text(json.dumps({"seededAt": time.time()}), encoding="utf-8")
