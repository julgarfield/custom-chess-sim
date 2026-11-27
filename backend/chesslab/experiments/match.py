"""Reusable match primitive: play N engine-vs-engine games between army A and army B.

Army A is the side that is White in the variant's start position. With ``swap_colors``
every second game uses the colour-mirrored start position (board flipped, colours
swapped, White still to move), so army A alternately moves first and second.

This is the building block for all experiment types (and for future ones such as
genetic algorithms that evolve pieces: they only need to call :func:`play_match`).
"""
from __future__ import annotations

import asyncio
import os
import random
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from pydantic import BaseModel, Field

from .. import rules
from ..engine.uci import EngineError, UciEngine
from ..fen import mirror_fen
from ..models import EngineSettings
from ..variants import CompiledVariant, ini_path


class MatchSettings(BaseModel):
    games: int = Field(default=100, ge=1, le=100_000)
    swapColors: bool = True
    randomOpeningPlies: int = Field(default=4, ge=0, le=20)
    maxPlies: int = Field(default=300, ge=10, le=2000)
    engine: EngineSettings = Field(default_factory=lambda: EngineSettings(movetimeMs=100, nodes=20000, hashMb=16))
    engineB: Optional[EngineSettings] = None  # different settings for army B (default: same)
    concurrency: int = Field(default_factory=lambda: max(1, (os.cpu_count() or 2) // 2), ge=1, le=64)
    # Adjudication. Eval-based resignation is OFF by default: it would decide games using the
    # engine's own (formula-based) valuation of custom pieces, which is exactly what an
    # experiment is trying to measure. Forced mates and dead draws are safe to adjudicate.
    adjudicateMate: bool = True
    adjudicateResign: bool = False
    adjudicateDraw: bool = True
    resignCp: int = Field(default=1500, ge=100)
    resignMoves: int = Field(default=8, ge=1)
    drawCp: int = Field(default=15, ge=0)
    drawMoves: int = Field(default=12, ge=1)
    drawAfterPly: int = Field(default=80, ge=0)
    seed: Optional[int] = None


@dataclass
class MatchContext:
    cancelled: bool = False
    on_game: Optional[Callable[[dict], Awaitable[None]]] = None
    engines: list[UciEngine] = field(default_factory=list)


def _random_opening(variant: CompiledVariant, fen: str, plies: int, rng: random.Random) -> list[str]:
    for _attempt in range(20):
        moves: list[str] = []
        ok = True
        for _ in range(plies):
            st = rules.status(variant.key, fen, moves, variant.spec.rules.nMoveRule)
            if st.over or not st.legal:
                ok = False
                break
            moves.append(rng.choice(st.legal))
        if ok and not rules.status(variant.key, fen, moves).over:
            return moves
    return []


async def play_game(variant: CompiledVariant, start_fen: str, opening: list[str],
                    white: UciEngine, black: UciEngine, ws: EngineSettings, bs: EngineSettings,
                    cfg: MatchSettings, ctx: MatchContext) -> dict:
    moves = list(opening)
    nmr = variant.spec.rules.nMoveRule
    resign_streak = {"white": 0, "black": 0}
    draw_streak = 0
    reason, result = "", "*"
    for eng in (white, black):
        await eng.new_game()
    while True:
        if ctx.cancelled:
            return {"cancelled": True}
        st = rules.status(variant.key, start_fen, moves, nmr)
        if st.over:
            result, reason = st.result, st.reason
            break
        if len(moves) >= cfg.maxPlies:
            result, reason = "1/2-1/2", "max length"
            break
        stm = "white" if rules.get_fen(variant.key, start_fen, moves).split()[1] == "w" else "black"
        eng, settings = (white, ws) if stm == "white" else (black, bs)
        res = await eng.search(start_fen, moves, settings)
        if res.bestmove not in st.legal:
            # engine malfunction: count as a loss for the side that produced it
            result = "0-1" if stm == "white" else "1-0"
            reason = f"illegal engine move {res.bestmove}"
            break
        moves.append(res.bestmove)
        sc = res.info.score
        if cfg.adjudicateMate and sc.mate is not None and sc.mate != 0:
            # the side that is being mated (from White's point of view sign) loses
            result = "1-0" if sc.mate > 0 else "0-1"
            reason = "adjudicated (forced mate found)"
            break
        cp = sc.cp if sc.cp is not None else 0
        if cfg.adjudicateResign:
            mover_cp = cp if stm == "white" else -cp
            resign_streak[stm] = resign_streak[stm] + 1 if mover_cp <= -cfg.resignCp else 0
            if resign_streak[stm] >= cfg.resignMoves:
                result = "0-1" if stm == "white" else "1-0"
                reason = "adjudicated (resign)"
                break
        if cfg.adjudicateDraw:
            if len(moves) >= cfg.drawAfterPly and sc.cp is not None and abs(cp) <= cfg.drawCp:
                draw_streak += 1
            else:
                draw_streak = 0
            if draw_streak >= cfg.drawMoves:
                result, reason = "1/2-1/2", "adjudicated (draw)"
                break
    return {"result": result, "reason": reason, "plies": len(moves), "moves": moves,
            "finalFen": rules.get_fen(variant.key, start_fen, moves)}


async def play_match(variant: CompiledVariant, cfg: MatchSettings, ctx: MatchContext,
                     label: str = "") -> list[dict]:
    """Play ``cfg.games`` games; returns per-game records (score from army A's view)."""
    rng = random.Random(cfg.seed)
    base_fen = variant.fen
    mirrored = mirror_fen(base_fen, variant.width, variant.height) if cfg.swapColors else None
    if mirrored:
        err = rules.validate_fen(variant.key, mirrored)
        if err:
            raise ValueError(f"cannot colour-swap this position: {err}")
    a_settings = cfg.engine
    b_settings = cfg.engineB or cfg.engine

    queue: asyncio.Queue[int] = asyncio.Queue()
    for i in range(cfg.games):
        queue.put_nowait(i)
    results: list[dict] = []
    ipath = ini_path(variant)

    async def worker(wid: int):
        ea = UciEngine(name=f"exp-{label}-{wid}-a")
        eb = UciEngine(name=f"exp-{label}-{wid}-b")
        ctx.engines += [ea, eb]
        try:
            await ea.configure(variant.key, ipath, a_settings)
            await eb.configure(variant.key, ipath, b_settings)
            while not ctx.cancelled:
                try:
                    i = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                a_white = not (cfg.swapColors and i % 2 == 1)
                fen = base_fen if a_white else mirrored
                opening = _random_opening(variant, fen, cfg.randomOpeningPlies, random.Random(rng.random() + i))
                white, black = (ea, eb) if a_white else (eb, ea)
                ws, bs = (a_settings, b_settings) if a_white else (b_settings, a_settings)
                try:
                    g = await play_game(variant, fen, opening, white, black, ws, bs, cfg, ctx)
                except EngineError as e:
                    g = {"result": "*", "reason": f"engine error: {e}", "plies": 0, "moves": [], "error": True}
                if g.get("cancelled"):
                    return
                a_color = "white" if a_white else "black"
                if g["result"] == "1/2-1/2":
                    score = 0.5
                elif g["result"] in ("1-0", "0-1"):
                    score = 1.0 if (g["result"] == "1-0") == a_white else 0.0
                else:
                    score = None
                rec = {"index": i, "aColor": a_color, "startFen": fen, "opening": opening, "scoreA": score, **g}
                results.append(rec)
                if ctx.on_game:
                    await ctx.on_game(rec)
        finally:
            for e in (ea, eb):
                await e.quit()

    n_workers = max(1, min(cfg.concurrency, cfg.games))
    await asyncio.gather(*(worker(w) for w in range(n_workers)))
    return sorted(results, key=lambda r: r["index"])
