"""Game sessions: the single authoritative game state lives here (server side).

The frontend only renders state pushed from this module and submits move requests;
legality always comes from pyffish (rules.py), engine moves are re-validated before
they are applied.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Literal, Optional

import chess
from pydantic import BaseModel, Field

from . import config, review, rules
from .engine.uci import EngineError, SearchInfo, UciEngine
from .fen import parse_fen, parse_uci
from .models import EngineSettings
from .variants import CompiledVariant, ini_path

log = logging.getLogger("chesslab.games")


class PlayerConfig(BaseModel):
    kind: Literal["human", "engine"] = "human"
    engine: EngineSettings = Field(default_factory=EngineSettings)


@dataclass
class MoveRecord:
    uci: str
    san: str
    fen: str  # position after the move
    color: str  # "white" | "black" (mover)
    captured: Optional[str] = None  # FEN char of the captured piece
    eval: Optional[dict] = None  # engine score after the move, if known
    timeMs: Optional[int] = None

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class GameSession:
    id: str
    variant: CompiledVariant
    start_fen: str
    white: PlayerConfig
    black: PlayerConfig
    records: list[MoveRecord] = field(default_factory=list)
    redo_stack: list[MoveRecord] = field(default_factory=list)
    paused: bool = False
    analysis: bool = True
    analysis_ms: int = 2000
    review: bool = False  # move classification (brilliant ... blunder)
    version: int = 0
    error: Optional[str] = None
    resigned: Optional[str] = None  # colour that resigned
    created: float = field(default_factory=time.time)
    last_eval: Optional[dict] = None

    # runtime
    listeners: set[asyncio.Queue] = field(default_factory=set)
    engine: Optional[UciEngine] = None
    analyzer: Optional[UciEngine] = None
    engine_task: Optional[asyncio.Task] = None
    analysis_task: Optional[asyncio.Task] = None
    thinking: bool = False
    status: rules.GameStatus = field(default_factory=rules.GameStatus)
    reviewer: Optional[UciEngine] = None
    review_task: Optional[asyncio.Task] = None
    # keyed by the move prefix ("e2e4|e7e5"): survives undo/redo because the start FEN is fixed
    review_evals: dict[str, review.PositionEval] = field(default_factory=dict)
    review_classes: dict[str, dict] = field(default_factory=dict)

    # ------------------------------------------------------------------ queries
    @property
    def moves(self) -> list[str]:
        return [r.uci for r in self.records]

    @property
    def fen(self) -> str:
        return self.records[-1].fen if self.records else self.start_fen

    @property
    def turn(self) -> str:
        return "white" if self.fen.split()[1] == "w" else "black"

    def player(self, color: str) -> PlayerConfig:
        return self.white if color == "white" else self.black

    def refresh_status(self) -> None:
        self.status = rules.status(self.variant.key, self.start_fen, self.moves, self.variant.spec.rules.nMoveRule)
        if self.resigned and not self.status.over:
            white_won = self.resigned == "black"
            self.status.over, self.status.reason = True, "resignation"
            self.status.result, self.status.winner = ("1-0", "white") if white_won else ("0-1", "black")

    def review_pending(self) -> int:
        mv = self.moves
        return sum(1 for p in range(len(mv) + 1) if review_key(mv[:p]) not in self.review_evals)

    def accuracy(self) -> dict:
        """Per-side accuracy over the longest analysed prefix of the game."""
        mv = self.moves
        wins: list[float] = []
        for p in range(len(mv) + 1):
            ev = self.review_evals.get(review_key(mv[:p]))
            if ev is None:
                break
            wins.append(review.position_wp(ev) * 100)
        first = "white" if self.start_fen.split()[1] == "w" else "black"
        acc = review.game_accuracy(wins, first)
        return {**acc, "moves": max(0, len(wins) - 1), "complete": len(wins) == len(mv) + 1}

    def to_dict(self) -> dict:
        st = self.status
        return {
            "id": self.id,
            "variant": self.variant.to_public(),
            "startFen": self.start_fen,
            "fen": self.fen,
            "turn": self.turn,
            "moves": [{**r.to_dict(), "classification": self.review_classes.get(review_key(self.moves[: i + 1]))
                       if self.review else None} for i, r in enumerate(self.records)],
            "review": self.review,
            "reviewPending": self.review_pending() if self.review else 0,
            "accuracy": self.accuracy() if self.review else None,
            "redo": len(self.redo_stack),
            "legalMoves": st.legal if not st.over else [],
            "status": st.to_dict(),
            "white": self.white.model_dump(),
            "black": self.black.model_dump(),
            "paused": self.paused,
            "analysis": self.analysis,
            "thinking": self.thinking,
            "eval": self.last_eval,
            "error": self.error,
            "version": self.version,
        }


def review_key(moves: list[str]) -> str:
    return "|".join(moves)


REVIEW_SETTINGS = EngineSettings(movetimeMs=3000, nodes=250_000, hashMb=32)


class GameManager:
    MAX_GAMES = 6

    def __init__(self):
        self.games: dict[str, GameSession] = {}

    # ------------------------------------------------------------------ lifecycle
    async def create(self, variant: CompiledVariant, white: PlayerConfig, black: PlayerConfig,
                     start_fen: Optional[str] = None, analysis: bool = True, review: bool = False) -> GameSession:
        fen = start_fen or variant.fen
        err = rules.validate_fen(variant.key, fen)
        if err:
            raise ValueError(f"FEN: {err}")
        g = GameSession(id=uuid.uuid4().hex[:12], variant=variant, start_fen=fen, white=white, black=black,
                        analysis=analysis, review=review)
        g.refresh_status()
        self.games[g.id] = g
        await self._evict()
        await self._after_change(g)
        return g

    async def _evict(self) -> None:
        if len(self.games) <= self.MAX_GAMES:
            return
        for gid in sorted(self.games, key=lambda k: self.games[k].created)[: len(self.games) - self.MAX_GAMES]:
            await self.close(gid)

    async def close(self, gid: str) -> None:
        g = self.games.pop(gid, None)
        if not g:
            return
        await self._cancel_tasks(g)
        await self._stop_review(g)
        for e in (g.engine, g.analyzer, g.reviewer):
            if e:
                await e.quit()

    async def shutdown(self) -> None:
        for gid in list(self.games):
            await self.close(gid)

    def get(self, gid: str) -> GameSession:
        g = self.games.get(gid)
        if not g:
            raise KeyError(gid)
        return g

    # ------------------------------------------------------------------ actions
    def _apply(self, g: GameSession, uci: str, eval_: Optional[dict] = None, time_ms: Optional[int] = None) -> MoveRecord:
        if g.status.over:
            raise ValueError(f"game is over ({g.status.reason})")
        if uci not in g.status.legal:
            raise ValueError(f"illegal move '{uci}'")
        before = g.fen
        board = parse_fen(before, g.variant.width, g.variant.height).board
        frm, to, _ = parse_uci(uci)
        captured = None
        if rules.is_capture(g.variant.key, before, uci):
            captured = board.get(to)
            if captured is None:  # en passant
                captured = "p" if g.turn == "white" else "P"
        san = rules.san(g.variant.key, before, uci)
        after = rules.get_fen(g.variant.key, g.start_fen, g.moves + [uci])
        rec = MoveRecord(uci=uci, san=san, fen=after, color=g.turn, captured=captured, eval=eval_, timeMs=time_ms)
        g.records.append(rec)
        g.refresh_status()
        return rec

    async def move(self, gid: str, uci: str) -> GameSession:
        g = self.get(gid)
        if g.player(g.turn).kind != "human":
            raise ValueError("it is the engine's turn")
        self._apply(g, uci)
        if g.redo_stack and g.redo_stack[-1].uci == uci:
            g.redo_stack.pop()
        else:
            g.redo_stack.clear()
        g.error = None
        await self._after_change(g)
        return g

    async def undo(self, gid: str) -> GameSession:
        g = self.get(gid)
        await self._cancel_tasks(g)
        if not g.records:
            return g
        g.resigned = None
        g.redo_stack.append(g.records.pop())
        humans = [c for c in ("white", "black") if g.player(c).kind == "human"]
        # vs engine: step back to the human's turn
        if len(humans) == 1 and g.records and g.player(g.turn).kind == "engine":
            g.redo_stack.append(g.records.pop())
        if not humans:
            g.paused = True
        g.refresh_status()
        g.error = None
        await self._after_change(g)
        return g

    async def resign(self, gid: str) -> GameSession:
        g = self.get(gid)
        if g.status.over:
            return g
        humans = [c for c in ("white", "black") if g.player(c).kind == "human"]
        await self._cancel_tasks(g)
        g.resigned = humans[0] if len(humans) == 1 else g.turn
        g.refresh_status()
        await self._after_change(g)
        return g

    async def redo(self, gid: str) -> GameSession:
        g = self.get(gid)
        await self._cancel_tasks(g)
        if not g.redo_stack:
            return g
        humans = [c for c in ("white", "black") if g.player(c).kind == "human"]
        steps = 1
        if len(humans) == 1 and len(g.redo_stack) >= 2 and g.player(g.turn).kind == "human":
            steps = 2
        for _ in range(steps):
            if not g.redo_stack:
                break
            rec = g.redo_stack.pop()
            self._apply(g, rec.uci, rec.eval, rec.timeMs)
        if not humans:
            g.paused = True
        await self._after_change(g)
        return g

    async def restart(self, gid: str) -> GameSession:
        g = self.get(gid)
        await self._cancel_tasks(g)
        g.resigned = None
        g.records.clear()
        g.redo_stack.clear()
        g.error = None
        g.last_eval = None
        g.refresh_status()
        if g.engine:
            try:
                await g.engine.new_game()
            except EngineError:
                pass
        await self._after_change(g)
        return g

    async def update(self, gid: str, white: Optional[PlayerConfig] = None, black: Optional[PlayerConfig] = None,
                     paused: Optional[bool] = None, analysis: Optional[bool] = None,
                     review_: Optional[bool] = None) -> GameSession:
        g = self.get(gid)
        await self._cancel_tasks(g)
        if white:
            g.white = white
        if black:
            g.black = black
        if paused is not None:
            g.paused = paused
        if review_ is not None:
            g.review = review_
            if not review_:
                await self._stop_review(g)
        if analysis is not None:
            g.analysis = analysis
            if not analysis:
                g.last_eval = None
        g.error = None
        await self._after_change(g)
        return g

    async def stop_engine(self, gid: str) -> GameSession:
        """Cancel the current engine search; the game pauses so the engine does not restart."""
        g = self.get(gid)
        g.paused = True
        await self._cancel_tasks(g)
        await self._broadcast(g)
        return g

    async def force_engine_move(self, gid: str) -> GameSession:
        """Make the engine stop thinking and play its best move so far."""
        g = self.get(gid)
        if g.thinking and g.engine:
            await g.engine.stop()
        return g

    # ------------------------------------------------------------------ engine loop
    async def _cancel_tasks(self, g: GameSession) -> None:
        # bump the version first so running tasks discard their results
        g.version += 1
        for attr, eng in (("engine_task", g.engine), ("analysis_task", g.analyzer)):
            task = getattr(g, attr)
            if task and not task.done():
                if eng:
                    await eng.stop()
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=3)
                except asyncio.TimeoutError:
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
                except (asyncio.CancelledError, Exception):
                    pass
            setattr(g, attr, None)
        g.thinking = False

    async def _after_change(self, g: GameSession) -> None:
        g.version += 1
        await self._broadcast(g)
        if g.review and (not g.review_task or g.review_task.done()) and g.review_pending():
            g.review_task = asyncio.create_task(self._review_loop(g))
        if g.status.over:
            return
        if g.player(g.turn).kind == "engine" and not g.paused:
            if not g.engine_task or g.engine_task.done():
                g.engine_task = asyncio.create_task(self._engine_turn(g, g.version))
        elif g.analysis:
            if g.analysis_task and not g.analysis_task.done():
                if g.analyzer:
                    await g.analyzer.stop()
                try:
                    await asyncio.wait_for(asyncio.shield(g.analysis_task), timeout=3)
                except Exception:
                    g.analysis_task.cancel()
            g.analysis_task = asyncio.create_task(self._analyse(g, g.version))

    async def _get_engine(self, g: GameSession, which: str, settings: EngineSettings) -> UciEngine:
        eng = getattr(g, which)
        if eng is None:
            eng = UciEngine(name=f"{g.id}-{which}")
            setattr(g, which, eng)
        await eng.configure(g.variant.key, ini_path(g.variant), settings, config.STANDARD_EVALFILE)
        return eng

    async def _engine_turn(self, g: GameSession, version: int) -> None:
        color = g.turn
        settings = g.player(color).engine
        g.thinking = True
        await self._broadcast(g)
        try:
            eng = await self._get_engine(g, "engine", settings)
            t0 = time.monotonic()

            async def on_info(info: SearchInfo):
                if g.version == version:
                    g.last_eval = {**info.to_dict(), "source": "player"}
                    await self._broadcast(g, kind="eval")

            res = await eng.search(g.start_fen, g.moves, settings, on_info)
            elapsed = int((time.monotonic() - t0) * 1000)
            if g.version != version:
                return
            g.thinking = False
            if res.bestmove is None:
                raise EngineError("engine returned no move although the game is not over")
            legal = g.status.legal
            if res.bestmove not in legal:
                raise EngineError(f"engine proposed illegal move '{res.bestmove}'; not applied")
            ev = {**res.info.to_dict(), "source": "player"}
            self._apply(g, res.bestmove, ev["score"], elapsed)
            g.last_eval = ev
            g.redo_stack.clear()
            g.engine_task = None
            await self._after_change(g)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # engine crash, invalid config, illegal move ...
            log.exception("engine turn failed")
            g.thinking = False
            g.paused = True
            g.error = f"Engine error: {e}. The game is paused; press Resume to retry."
            await self._broadcast(g)

    async def _analyse(self, g: GameSession, version: int) -> None:
        try:
            settings = EngineSettings(movetimeMs=g.analysis_ms, hashMb=32)
            eng = await self._get_engine(g, "analyzer", settings)

            async def on_info(info: SearchInfo):
                if g.version == version:
                    g.last_eval = {**info.to_dict(), "source": "analysis"}
                    await self._broadcast(g, kind="eval")

            await eng.search(g.start_fen, g.moves, settings, on_info)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("analysis failed: %s", e)

    # ------------------------------------------------------------------ move review
    async def _stop_review(self, g: GameSession) -> None:
        task = g.review_task
        g.review_task = None
        if task and not task.done():
            if g.reviewer:
                await g.reviewer.stop()
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    async def _review_loop(self, g: GameSession) -> None:
        """Analyse every position of the game once (MultiPV 2) and classify the moves.

        Runs in its own engine process; results are cached per move prefix, so new moves,
        undo and redo never invalidate earlier work.
        """
        try:
            if g.reviewer is None:
                g.reviewer = UciEngine(name=f"{g.id}-review")
            await g.reviewer.configure(g.variant.key, ini_path(g.variant), REVIEW_SETTINGS)
            while g.review:
                moves = g.moves
                todo = next((p for p in range(len(moves) + 1) if review_key(moves[:p]) not in g.review_evals), None)
                if todo is None:
                    break
                prefix = moves[:todo]
                st = rules.status(g.variant.key, g.start_fen, prefix, g.variant.spec.rules.nMoveRule)
                if st.over:
                    wp = 0.5 if st.winner is None else (1.0 if st.winner == "white" else 0.0)
                    ev = review.PositionEval(legal_count=len(st.legal), terminal_wp_white=wp)
                else:
                    res = await g.reviewer.search(g.start_fen, prefix, REVIEW_SETTINGS, multipv=2)
                    first = res.lines.get(1, res.info)
                    second = res.lines.get(2)
                    ev = review.PositionEval(best=res.bestmove, score=first.score.to_dict(),
                                             second=second.score.to_dict() if second and len(st.legal) > 1 else None,
                                             pv=first.pv, legal_count=len(st.legal))
                g.review_evals[review_key(prefix)] = ev
                self._classify_ready(g)
                await self._broadcast(g)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("move review failed: %s", e)
            g.error = f"Move classification stopped: {e}"
            await self._broadcast(g)

    def _classify_ready(self, g: GameSession) -> None:
        moves = g.moves
        values = None
        for i, rec in enumerate(g.records):
            k_after = review_key(moves[: i + 1])
            if k_after in g.review_classes:
                continue
            before = g.review_evals.get(review_key(moves[:i]))
            after = g.review_evals.get(k_after)
            if before is None or after is None:
                continue
            if values is None:
                values = review.piece_values(g.variant.letters)
            fen_before = g.records[i - 1].fen if i else g.start_fen
            W, H = g.variant.width, g.variant.height
            mat_before = review.material_balance(fen_before, W, H, values, rec.color)
            line = moves[: i + 1] + after.pv[:2]
            try:
                fen_line = rules.get_fen(g.variant.key, g.start_fen, line)
            except Exception:
                fen_line = rec.fen
            mat_line = review.material_balance(fen_line, W, H, values, rec.color)
            sacrifice = mat_before - mat_line
            if sacrifice < review.SACRIFICE_PAWNS:
                try:
                    sacrifice = max(sacrifice, review.offered_sacrifice(
                        g.variant.key, fen_before, rec.uci, rec.fen, values, W, H, rec.color))
                except Exception:
                    pass
            prev = g.records[i - 1] if i else None
            recapture = bool(prev and prev.captured and rec.captured and parse_uci(prev.uci)[1] == parse_uci(rec.uci)[1])
            c = review.classify(rec.uci, rec.color, before, after, sacrifice, recapture)
            c["accuracy"] = round(review.move_accuracy(c["wpBefore"] * 100, c["wpAfter"] * 100), 1)
            if before.best:
                try:
                    c["bestSan"] = rules.san(g.variant.key, fen_before, before.best)
                except Exception:
                    c["bestSan"] = before.best
            if g.variant.key == "chess":
                c["coach"] = coach_comment(g, i, c, before, after)
            g.review_classes[k_after] = c

    # ------------------------------------------------------------------ push
    async def _broadcast(self, g: GameSession, kind: str = "state") -> None:
        if not g.listeners:
            return
        msg = {"type": kind, "game": g.to_dict()} if kind == "state" else {
            "type": "eval", "id": g.id, "eval": g.last_eval, "thinking": g.thinking, "version": g.version}
        for q in list(g.listeners):
            if q.qsize() > 50:  # slow consumer: drop
                continue
            q.put_nowait(msg)


def coach_comment(g: GameSession, i: int, c: dict, before: review.PositionEval, after: review.PositionEval):
    """Plain-language comment on move ``i`` (standard chess only)."""
    from .coach.explain import explain

    try:
        board = chess.Board(g.start_fen)
        for r in g.records[:i]:
            board.push_uci(r.uci)
        return explain(board, g.records[i].uci, c["label"], before.best, before.pv, after.pv, before.score, after.score,
                       c["wpBefore"], c["wpAfter"], i)
    except Exception:
        log.exception("could not explain move %s", g.records[i].uci)
        return None


def pgn(g: GameSession) -> str:
    headers = {
        "Event": "Casual game",
        "Site": "local",
        "Date": time.strftime("%Y.%m.%d"),
        "White": "Engine" if g.white.kind == "engine" else "Human",
        "Black": "Engine" if g.black.kind == "engine" else "Human",
        "Result": g.status.result if g.status.over else "*",
        "Variant": g.variant.spec.name,
    }
    if g.start_fen != "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1" or not g.variant.builtin:
        headers["FEN"] = g.start_fen
        headers["SetUp"] = "1"
    out = "".join(f'[{k} "{v}"]\n' for k, v in headers.items()) + "\n"
    stm_white = g.start_fen.split()[1] == "w"
    num = int(g.start_fen.split()[5]) if len(g.start_fen.split()) > 5 else 1
    toks = []
    for i, r in enumerate(g.records):
        white_move = (i % 2 == 0) == stm_white
        if white_move:
            toks.append(f"{num}.")
        elif i == 0:
            toks.append(f"{num}...")
        toks.append(r.san)
        if not white_move:
            num += 1
    toks.append(headers["Result"])
    return out + " ".join(toks) + "\n"
