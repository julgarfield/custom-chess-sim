"""Engine analysis for the library: full game reviews (queued) and single positions (on demand)."""
from __future__ import annotations

import asyncio
import logging
import os
from collections import OrderedDict
from typing import Callable, Optional

import chess

from .. import review
from ..engine.uci import UciEngine
from ..models import EngineSettings
from . import explain as ex
from . import openings
from .library import GameLibrary, SavedGame

log = logging.getLogger("chesslab.coach")

SETTINGS = EngineSettings(movetimeMs=3000, nodes=250_000, hashMb=32)
VALUES = {"p": 1.0, "n": 3.0, "b": 3.2, "r": 4.9, "q": 9.8}
COUNTED = [*review.LABELS, "miss", "book"]


def terminal_wp(board: chess.Board) -> Optional[float]:
    """White's result if the position is finished on the board (checkmate, stalemate, bare kings)."""
    if board.is_checkmate():
        return 0.0 if board.turn == chess.WHITE else 1.0
    if board.is_stalemate() or board.is_insufficient_material():
        return 0.5
    return None


def to_eval(board: chess.Board, res) -> review.PositionEval:
    first, second = res.lines.get(1, res.info), res.lines.get(2)
    n = board.legal_moves.count()
    return review.PositionEval(best=res.bestmove, score=first.score.to_dict(), pv=first.pv, legal_count=n,
                               second=second.score.to_dict() if second and n > 1 else None)


def judge(board: chess.Board, move: str, before: review.PositionEval, after: review.PositionEval, ply: int,
          opponent_label: Optional[str] = None, book_name: Optional[str] = None, in_book: bool = False) -> dict:
    """Classification + coach text for one move of standard chess."""
    color = "white" if board.turn else "black"
    fen, b2 = board.fen(), board.copy()
    b2.push_uci(move)
    line = b2.copy(stack=False)
    for mv in ex.line_moves(b2, after.pv, 2):
        line.push(mv)
    sac = (review.material_balance(fen, 8, 8, VALUES, color)
           - review.material_balance(line.fen(), 8, 8, VALUES, color))
    if sac < review.SACRIFICE_PAWNS:
        sac = max(sac, review.offered_sacrifice("chess", fen, move, b2.fen(), VALUES, 8, 8, color))
    recapture = ex.is_recapture(board, chess.Move.from_uci(move))
    c = review.classify(move, color, before, after, sac, recapture)
    if in_book and c["loss"] < 0.10:
        c["label"] = "book"
    elif opponent_label in ("mistake", "blunder", "miss") and c["loss"] >= 0.10 and c["wpBefore"] >= 0.6 \
            and c["wpAfter"] >= 0.35:
        c["label"] = "miss"
    c["accuracy"] = round(review.move_accuracy(c["wpBefore"] * 100, c["wpAfter"] * 100), 1)
    if before.best:
        c["bestSan"] = board.san(chess.Move.from_uci(before.best))
    c["coach"] = ex.explain(board, move, c["label"], before.best, before.pv, after.pv, before.score, after.score,
                            c["wpBefore"], c["wpAfter"], ply, book_name)
    return c


class AnalysisService:
    def __init__(self, library: GameLibrary, on_done: Callable[[SavedGame], None]):
        self.library = library
        self.on_done = on_done
        self.queue: list[str] = []
        self.current: Optional[str] = None
        self._active: Optional[SavedGame] = None
        self.progress: dict[str, tuple[int, int]] = {}
        self._worker: Optional[asyncio.Task] = None
        self._engines: list[UciEngine] = []
        self._probe: Optional[UciEngine] = None
        self._cache: OrderedDict[str, review.PositionEval] = OrderedDict()
        self.parallel = max(1, min(6, (os.cpu_count() or 2) // 2))

    # ------------------------------------------------------------------ queue
    def resume(self) -> None:
        """Pick up games that were waiting when the app last closed."""
        for g in self.library.all():
            if g.analysisState in ("queued", "running"):
                self.enqueue(g)

    def enqueue(self, g: SavedGame, first: bool = False) -> None:
        if g is self._active:
            return
        if g.id in self.queue:
            if first:
                self.queue.remove(g.id)
                self.queue.insert(0, g.id)
            return
        g.analysisState, g.analysisError = "queued", None
        self.library.save(g)
        self.queue.insert(0, g.id) if first else self.queue.append(g.id)
        if not self._worker or self._worker.done():
            self._worker = asyncio.create_task(self._run())

    def drop(self, gid: str) -> None:
        if gid in self.queue:
            self.queue.remove(gid)

    def status(self, gid: str) -> Optional[dict]:
        if gid in self.progress:
            done, total = self.progress[gid]
            return {"done": done, "total": total, "ahead": 0}
        if gid in self.queue:
            return {"done": 0, "total": 0, "ahead": self.queue.index(gid) + (1 if self.current else 0)}
        return None

    async def shutdown(self) -> None:
        if self._worker and not self._worker.done():
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
        for e in [*self._engines, *([self._probe] if self._probe else [])]:
            await e.quit()

    async def _run(self) -> None:
        while self.queue:
            gid = self.queue.pop(0)
            g = self.library.get(gid)
            if not g:
                continue
            self.current, self._active = gid, g
            try:
                g.analysisState = "running"
                analysis = await self._analyse(g)
                if self.library.get(gid) is not g:  # deleted, or replaced by a longer version (queued again)
                    continue
                g.analysis, g.analysisState = analysis, "done"
                self.library.save(g)
                self.on_done(g)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.exception("analysis of %s failed", gid)
                if self.library.get(gid) is g:
                    g.analysisState, g.analysisError = "error", str(e)
                    self.library.save(g)
            finally:
                self.current = self._active = None
                self.progress.pop(gid, None)
        for e in self._engines:  # idle: don't keep processes around
            await e.quit()
        self._engines.clear()

    # ------------------------------------------------------------------ whole games
    async def _analyse(self, g: SavedGame) -> dict:
        board = chess.Board(g.startFen)
        boards = [board.copy()]
        for m in g.moves:
            board.push_uci(m.uci)
            boards.append(board.copy())
        evals: list[Optional[review.PositionEval]] = [None] * len(boards)
        todo = iter(range(len(boards)))
        self.progress[g.id] = (0, len(boards))
        while len(self._engines) < self.parallel:
            self._engines.append(UciEngine(name=f"review-{len(self._engines)}"))

        async def work(eng: UciEngine) -> None:
            await eng.configure("chess", None, SETTINGS)
            for p in todo:
                wp = terminal_wp(boards[p])
                if wp is not None:
                    evals[p] = review.PositionEval(terminal_wp_white=wp)
                else:
                    res = await eng.search(g.startFen, [m.uci for m in g.moves[:p]], SETTINGS, multipv=2)
                    evals[p] = to_eval(boards[p], res)
                done, total = self.progress[g.id]
                self.progress[g.id] = (done + 1, total)

        tasks = [asyncio.create_task(work(e)) for e in self._engines]
        try:
            await asyncio.gather(*tasks)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return await asyncio.to_thread(build_report, g, boards, evals)

    # ------------------------------------------------------------------ single positions
    async def evaluate(self, board: chess.Board) -> review.PositionEval:
        wp = terminal_wp(board)
        if wp is not None:
            return review.PositionEval(terminal_wp_white=wp)
        key = board.fen()
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if self._probe is None:
            self._probe = UciEngine(name="probe")
        await self._probe.configure("chess", None, SETTINGS)
        ev = to_eval(board, await self._probe.search(key, [], SETTINGS, multipv=2))
        self._cache[key] = ev
        while len(self._cache) > 500:
            self._cache.popitem(last=False)
        return ev

    async def judge_move(self, board: chess.Board, move: str) -> dict:
        after = board.copy()
        after.push_uci(move)
        before_ev, after_ev = await self.evaluate(board), await self.evaluate(after)
        c = judge(board, move, before_ev, after_ev, board.ply())
        c["score"] = public_score(after_ev)
        return c


def public_score(ev: review.PositionEval) -> dict:
    if ev.terminal_wp_white is not None:
        w = ev.terminal_wp_white
        return {"cp": 0, "mate": None} if w == 0.5 else {"cp": None, "mate": 0, "winner": "white" if w else "black"}
    return ev.score or {"cp": 0, "mate": None}


def build_report(g: SavedGame, boards: list[chess.Board], evals: list[review.PositionEval]) -> dict:
    first = "white" if boards[0].turn else "black"
    other = {"white": "black", "black": "white"}
    counts = {c: dict.fromkeys(COUNTED, 0) for c in ("white", "black")}
    acc_by_phase: dict = {c: {} for c in ("white", "black")}
    moves = []
    in_book = boards[0].fen().split()[:3] == chess.STARTING_FEN.split()[:3]
    prev = None
    for i, m in enumerate(g.moves):
        color = first if i % 2 == 0 else other[first]
        in_book = in_book and openings.is_book(boards[i + 1])
        name = g.opening["name"] if in_book and g.opening and g.opening["ply"] == i + 1 else None
        c = judge(boards[i], m.uci, evals[i], evals[i + 1], i, prev, name, in_book)
        prev = c["label"]
        counts[color][c["label"]] += 1
        acc_by_phase[color].setdefault(c["coach"]["phase"], []).append(c["accuracy"])
        c["pv"] = evals[i].pv[:8]  # the line that should have been played
        moves.append(c)
    wins = [review.position_wp(e) * 100 for e in evals]
    return {
        "scores": [public_score(e) for e in evals],
        "wins": [round(w, 1) for w in wins],
        "moves": moves,
        "accuracy": review.game_accuracy(wins, first),
        "phases": {c: {p: round(sum(a) / len(a), 1) for p, a in d.items()} for c, d in acc_by_phase.items()},
        "counts": counts,
    }
