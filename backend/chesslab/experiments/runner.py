"""Experiment jobs: background execution, persistence, progress and CSV export.

New experiment types register a coroutine in ``EXPERIMENT_TYPES``. Each receives the
job and a helper to run matches; e.g. a future genetic-algorithm type would generate
candidate pieces, compile variants and call ``run_entry`` for fitness evaluation.
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Awaitable, Callable, Literal, Optional

from pydantic import BaseModel, Field

from .. import betza
from ..fen import build_fen, parse_fen
from ..models import PieceDef, VariantSpec
from ..standard import RESERVED_LETTERS
from ..variants import CompiledVariant, VariantError, compile_variant
from .match import MatchContext, MatchSettings, play_match
from .stats import summarize

log = logging.getLogger("chesslab.experiments")


# Fairy-Stockfish's built-in values for orthodox pieces (types.h)
BUILTIN_VALUES = {"pawn": {"mg": 126, "eg": 208}, "knight": {"mg": 781, "eg": 854},
                  "bishop": {"mg": 825, "eg": 915}, "rook": {"mg": 1276, "eg": 1380},
                  "queen": {"mg": 2538, "eg": 2682}}


class ExperimentConfig(BaseModel):
    name: str = "Experiment"
    type: Literal["match", "comparison"] = "match"
    variant: VariantSpec
    replacePiece: Optional[str] = Field(default=None, description="comparison: piece id replaced in army A (White)")
    candidates: list[str] = Field(default_factory=list, description="comparison: candidate piece ids")
    includeBaseline: bool = True
    settings: MatchSettings = Field(default_factory=MatchSettings)


class Job:
    def __init__(self, data: dict, path: Path):
        self.data = data
        self.path = path
        self.task: Optional[asyncio.Task] = None
        self.ctx = MatchContext()
        self._last_save = 0.0

    @property
    def id(self) -> str:
        return self.data["id"]

    def save(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_save < 1.0:
            return
        self._last_save = now
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data), encoding="utf-8")
        tmp.replace(self.path)

    def public(self, include_games: bool = False) -> dict:
        d = {k: v for k, v in self.data.items() if k != "entries"}
        d["entries"] = []
        for e in self.data.get("entries", []):
            ee = {k: v for k, v in e.items() if k != "games"}
            if include_games:
                ee["games"] = [{k: v for k, v in g.items() if k != "moves"} for g in e.get("games", [])]
            d["entries"].append(ee)
        return d


def _substitute(spec: VariantSpec, old_id: str, new_piece: PieceDef) -> VariantSpec:
    """Replace army A's (White's) pieces of type ``old_id`` with ``new_piece``."""
    spec = spec.model_copy(deep=True)
    mapping = {l.lower(): pid for l, pid in spec.pieces.items()}
    old_letters = [l for l, pid in mapping.items() if pid == old_id]
    if not old_letters:
        raise ValueError(f"piece '{old_id}' is not part of this setup")
    new_letter = next((l for l, pid in mapping.items() if pid == new_piece.id), None)
    if new_letter is None:
        if new_piece.builtin:
            from ..standard import STANDARD_LETTERS
            new_letter = STANDARD_LETTERS[new_piece.id]
        else:
            free = [c for c in "abcdefghijklmnopqrstuvwxyz" if c not in mapping and c not in RESERVED_LETTERS]
            new_letter = new_piece.letter if new_piece.letter in free else free[0]
        mapping[new_letter] = new_piece.id
    parts = parse_fen(spec.fen, spec.width, spec.height)
    count = 0
    for sq, ch in list(parts.board.items()):
        if ch.isupper() and ch.lower() in old_letters:
            parts.board[sq] = new_letter.upper()
            count += 1
    if count == 0:
        raise ValueError(f"White has no '{old_id}' pieces to replace")
    parts.castling = "-" if old_id in ("rook", "king") else parts.castling
    spec.fen = build_fen(parts, spec.width, spec.height)
    spec.pieces = mapping
    return spec


class ExperimentManager:
    def __init__(self, folder: Path, get_piece: Callable[[str], Optional[PieceDef]]):
        self.folder = folder
        self.get_piece = get_piece
        self.jobs: dict[str, Job] = {}
        folder.mkdir(parents=True, exist_ok=True)
        for p in folder.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if data.get("status") in ("running", "queued"):
                data["status"] = "interrupted"
            self.jobs[data["id"]] = Job(data, p)

    def list(self) -> list[dict]:
        return sorted((j.public() for j in self.jobs.values()), key=lambda d: -d.get("createdAt", 0))

    def get(self, jid: str) -> Job:
        if jid not in self.jobs:
            raise KeyError(jid)
        return self.jobs[jid]

    def delete(self, jid: str) -> None:
        job = self.get(jid)
        if job.task and not job.task.done():
            raise ValueError("cancel the experiment before deleting it")
        job.path.unlink(missing_ok=True)
        del self.jobs[jid]

    def plan(self, cfg: ExperimentConfig) -> list[tuple[str, Optional[str], CompiledVariant]]:
        """Compile every variant the experiment needs (validates before starting)."""
        entries: list[tuple[str, Optional[str], CompiledVariant]] = []
        if cfg.type == "match":
            entries.append(("Army A (White setup) vs Army B (Black setup)", None,
                            compile_variant(cfg.variant, self.get_piece)))
        else:
            if not cfg.replacePiece:
                raise ValueError("choose the piece to replace")
            ids = list(dict.fromkeys(cfg.candidates))
            if cfg.includeBaseline and cfg.replacePiece not in ids:
                ids.insert(0, cfg.replacePiece)
            if not ids:
                raise ValueError("choose at least one candidate piece")
            for pid in ids:
                piece = self.get_piece(pid)
                if piece is None:
                    raise ValueError(f"unknown piece '{pid}'")
                spec = cfg.variant if pid == cfg.replacePiece else _substitute(cfg.variant, cfg.replacePiece, piece)
                label = piece.name + (" (baseline)" if pid == cfg.replacePiece else "")
                entries.append((label, pid, compile_variant(spec, self.get_piece)))
        return entries

    async def start(self, cfg: ExperimentConfig) -> Job:
        planned = await asyncio.to_thread(self.plan, cfg)
        jid = uuid.uuid4().hex[:10]
        entries = []
        for label, pid, cv in planned:
            est = None
            piece = self.get_piece(pid) if pid else None
            if piece and piece.builtin:
                est = dict(BUILTIN_VALUES.get(piece.id, {}), builtin=True)
            elif piece:
                try:
                    est = betza.engine_value_estimate(betza.parse(piece.previewBetza or piece.betza))
                except betza.BetzaError:
                    est = None
                if piece.valueMg or piece.valueEg:
                    est = {"mg": piece.valueMg or (est or {}).get("mg"), "eg": piece.valueEg or (est or {}).get("eg"),
                           "override": True}
            entries.append({"label": label, "pieceId": pid, "variantKey": cv.key, "fen": cv.fen,
                            "warnings": cv.warnings, "valueEstimate": est, "games": [], "summary": summarize([])})
        data = {
            "id": jid, "name": cfg.name, "type": cfg.type, "status": "queued", "createdAt": time.time(),
            "startedAt": None, "finishedAt": None, "error": None, "config": cfg.model_dump(),
            "progress": {"done": 0, "total": cfg.settings.games * len(entries)}, "entries": entries,
        }
        job = Job(data, self.folder / f"{jid}.json")
        self.jobs[jid] = job
        job.save(force=True)
        job.task = asyncio.create_task(self._run(job, cfg, planned))
        return job

    async def _run(self, job: Job, cfg: ExperimentConfig, planned) -> None:
        job.data["status"] = "running"
        job.data["startedAt"] = time.time()
        job.save(force=True)
        try:
            for idx, (label, pid, cv) in enumerate(planned):
                if job.ctx.cancelled:
                    break
                entry = job.data["entries"][idx]
                entry["status"] = "running"

                async def on_game(rec: dict, entry=entry):
                    entry["games"].append(rec)
                    entry["summary"] = summarize(entry["games"])
                    job.data["progress"]["done"] += 1
                    job.save()

                job.ctx.on_game = on_game
                await play_match(cv, cfg.settings, job.ctx, label=f"{job.id}-{idx}")
                entry["status"] = "cancelled" if job.ctx.cancelled else "done"
            job.data["status"] = "cancelled" if job.ctx.cancelled else "done"
        except (VariantError, ValueError) as e:
            job.data["status"] = "error"
            job.data["error"] = str(e)
        except Exception as e:  # engine missing/crashing etc.
            log.exception("experiment failed")
            job.data["status"] = "error"
            job.data["error"] = f"{type(e).__name__}: {e}"
        finally:
            job.data["finishedAt"] = time.time()
            job.save(force=True)

    async def cancel(self, jid: str) -> Job:
        job = self.get(jid)
        job.ctx.cancelled = True
        for e in job.ctx.engines:
            await e.stop()
        return job

    async def shutdown(self) -> None:
        for job in self.jobs.values():
            if job.task and not job.task.done():
                job.ctx.cancelled = True
                for e in job.ctx.engines:
                    await e.stop()
                try:
                    await asyncio.wait_for(job.task, timeout=5)
                except Exception:
                    job.task.cancel()


def to_csv(job: Job, kind: str = "games") -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    if kind == "summary":
        w.writerow(["experiment", "entry", "piece_id", "games", "wins_A", "draws", "losses_A", "score_A",
                    "elo_A", "elo_low_95", "elo_high_95", "los", "avg_plies", "score_A_as_white",
                    "score_A_as_black", "engine_value_mg", "engine_value_eg"])
        for e in job.data["entries"]:
            s = e["summary"]
            est = e.get("valueEstimate") or {}
            w.writerow([job.data["name"], e["label"], e.get("pieceId") or "", s["games"], s["wins"], s["draws"],
                        s["losses"], _r(s.get("score")), _r(s.get("elo")), _r(s.get("eloLow")), _r(s.get("eloHigh")),
                        _r(s.get("los")), _r(s.get("avgPlies")), _r((s.get("asWhite") or {}).get("score")),
                        _r((s.get("asBlack") or {}).get("score")), est.get("mg", ""), est.get("eg", "")])
    else:
        w.writerow(["experiment", "entry", "game", "army_A_color", "result", "score_A", "plies", "termination",
                    "opening", "start_fen", "final_fen", "moves"])
        for e in job.data["entries"]:
            for g in e["games"]:
                w.writerow([job.data["name"], e["label"], g["index"], g["aColor"], g.get("result"), g.get("scoreA"),
                            g.get("plies"), g.get("reason"), " ".join(g.get("opening", [])), g.get("startFen"),
                            g.get("finalFen", ""), " ".join(g.get("moves", []))])
    return buf.getvalue()


def _r(x):
    return "" if x is None else round(x, 4)
