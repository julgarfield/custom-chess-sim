"""Asynchronous UCI client for Fairy-Stockfish.

* one subprocess per :class:`UciEngine`; all I/O is non-blocking (asyncio)
* searches are cancellable (``stop``) and report live ``info`` lines through a callback
* variant switches are confirmed via the engine's ``info string variant`` reply
* crashes are detected (EOF) and the engine is restarted transparently on next use
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from .. import config
from ..models import EngineSettings

log = logging.getLogger("chesslab.engine")


class EngineError(RuntimeError):
    pass


class EngineCrashed(EngineError):
    pass


@dataclass
class Score:
    cp: Optional[int] = None  # centipawns from White's point of view
    mate: Optional[int] = None  # moves to mate, positive = White mates

    def to_dict(self) -> dict:
        return {"cp": self.cp, "mate": self.mate}


@dataclass
class SearchInfo:
    depth: int = 0
    seldepth: int = 0
    nodes: int = 0
    nps: int = 0
    time_ms: int = 0
    score: Score = field(default_factory=Score)
    pv: list[str] = field(default_factory=list)
    bound: Optional[str] = None
    multipv: int = 1

    def to_dict(self) -> dict:
        return {"depth": self.depth, "seldepth": self.seldepth, "nodes": self.nodes, "nps": self.nps,
                "timeMs": self.time_ms, "score": self.score.to_dict(), "pv": self.pv, "bound": self.bound}


@dataclass
class SearchResult:
    bestmove: Optional[str]
    ponder: Optional[str]
    info: SearchInfo
    cancelled: bool = False
    lines: dict[int, SearchInfo] = field(default_factory=dict)  # MultiPV index -> final info


InfoCallback = Callable[[SearchInfo], Awaitable[None] | None]

_INFO_INT = {"depth", "seldepth", "nodes", "nps", "time", "multipv", "hashfull", "tbhits", "currmovenumber"}


def parse_info(line: str, white_to_move: bool) -> Optional[SearchInfo]:
    toks = line.split()
    if len(toks) < 2 or toks[0] != "info" or "score" not in toks:
        return None
    info = SearchInfo()
    i = 1
    while i < len(toks):
        t = toks[i]
        if t in _INFO_INT and i + 1 < len(toks):
            try:
                v = int(toks[i + 1])
            except ValueError:
                v = 0
            if t == "time":
                info.time_ms = v
            elif hasattr(info, t):
                setattr(info, t, v)
            i += 2
        elif t == "score" and i + 2 < len(toks):
            kind, val = toks[i + 1], int(toks[i + 2])
            sign = 1 if white_to_move else -1
            if kind == "cp":
                info.score = Score(cp=val * sign)
            elif kind == "mate":
                info.score = Score(mate=val * sign)
            i += 3
            if i < len(toks) and toks[i] in ("lowerbound", "upperbound"):
                info.bound = toks[i]
                i += 1
        elif t == "pv":
            info.pv = toks[i + 1:]
            break
        elif t == "wdl":
            i += 4
        else:
            i += 1
    return info


class UciEngine:
    def __init__(self, path: Optional[str] = None, name: str = "engine"):
        self.path = path or config.engine_path()
        self.name = name
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.id_name = ""
        self._lines: asyncio.Queue[Optional[str]] = asyncio.Queue()
        self._reader: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        self._searching = False
        self._options: dict[str, str] = {}
        self._variant: Optional[str] = None
        self._loaded_paths: set[str] = set()
        self.crash_count = 0
        self._cancel_requested = False
        self._stale_bestmove = False

    # ---------------------------------------------------------------- lifecycle
    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def start(self) -> None:
        if not self.path:
            raise EngineError("Fairy-Stockfish binary not found. Run scripts/setup_engine.sh or set FSF_PATH.")
        self.proc = await asyncio.create_subprocess_exec(
            self.path, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        self._lines = asyncio.Queue()
        self._reader = asyncio.create_task(self._read_loop())
        self._options.clear()
        self._variant = None
        self._loaded_paths.clear()
        self._send("uci")
        while True:
            line = await self._readline(timeout=10)
            if line.startswith("id name"):
                self.id_name = line[8:]
            if line == "uciok":
                break
        await self._isready()

    async def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            while True:
                raw = await self.proc.stdout.readline()
                if not raw:
                    break
                await self._lines.put(raw.decode(errors="replace").rstrip())
        finally:
            await self._lines.put(None)  # EOF marker

    async def _ensure(self) -> None:
        if not self.alive:
            if self.proc is not None:
                self.crash_count += 1
                log.warning("engine %s died (exit %s); restarting", self.name, self.proc.returncode)
            await self.start()

    async def quit(self) -> None:
        if self.alive:
            try:
                self._send("quit")
                await asyncio.wait_for(self.proc.wait(), timeout=2)
            except Exception:
                self.proc.kill()
        if self._reader:
            self._reader.cancel()
        self.proc = None

    # ---------------------------------------------------------------- low level
    def _send(self, cmd: str) -> None:
        if not self.alive or not self.proc.stdin:
            raise EngineCrashed("engine process is not running")
        self.proc.stdin.write((cmd + "\n").encode())

    async def _readline(self, timeout: Optional[float] = None) -> str:
        try:
            line = await asyncio.wait_for(self._lines.get(), timeout=timeout)
        except asyncio.TimeoutError as e:
            raise EngineError(f"engine did not respond within {timeout}s") from e
        if line is None:
            raise EngineCrashed("engine process exited unexpectedly")
        return line

    async def _isready(self, timeout: float = 30) -> list[str]:
        self._send("isready")
        seen = []
        while True:
            line = await self._readline(timeout=timeout)
            if line == "readyok":
                return seen
            seen.append(line)

    def _setoption(self, name: str, value) -> None:
        sval = str(value).lower() if isinstance(value, bool) else str(value)
        if self._options.get(name) == sval:
            return
        self._send(f"setoption name {name} value {sval}")
        self._options[name] = sval

    # ---------------------------------------------------------------- high level
    async def configure(self, variant_key: str, ini_path: Optional[str], settings: EngineSettings,
                        evalfile: Optional[str] = None) -> None:
        """Select the variant (loading its ini) and apply strength/limit options."""
        async with self._lock:
            await self._ensure()
            await self._stop_locked()
            if ini_path and ini_path not in self._loaded_paths:
                self._send(f"setoption name VariantPath value {ini_path}")
                self._loaded_paths.add(ini_path)
                self._variant = None
            self._setoption("Threads", settings.threads)
            self._setoption("Hash", settings.hashMb)
            # NNUE only for the built-in standard chess variant with a matching net
            use_nnue = bool(evalfile) and variant_key == "chess"
            self._setoption("Use NNUE", use_nnue)
            if use_nnue:
                self._setoption("EvalFile", evalfile)
            if settings.elo:
                self._setoption("UCI_LimitStrength", True)
                self._setoption("UCI_Elo", settings.elo)
            else:
                self._setoption("UCI_LimitStrength", False)
                self._setoption("Skill Level", settings.skill)
            if self._variant != variant_key:
                self._send(f"setoption name UCI_Variant value {variant_key}")
                lines = await self._isready()
                if not any(l.startswith(f"info string variant {variant_key} ") for l in lines):
                    raise EngineError(f"engine did not accept variant '{variant_key}' "
                                      "(configuration rejected by Fairy-Stockfish)")
                self._variant = variant_key
                self._send("ucinewgame")
            await self._isready()

    async def new_game(self) -> None:
        async with self._lock:
            await self._ensure()
            await self._stop_locked()
            self._send("ucinewgame")
            await self._isready()

    async def search(self, fen: str, moves: list[str], settings: EngineSettings,
                     on_info: Optional[InfoCallback] = None, infinite: bool = False,
                     multipv: int = 1) -> SearchResult:
        """Run a search. Cancel with :meth:`stop` (returns the best move found so far).

        With ``multipv > 1`` the final info of each line is returned in ``SearchResult.lines``.
        """
        async with self._lock:
            await self._ensure()
            await self._stop_locked()
            self._setoption("MultiPV", multipv)
            white_to_move = _white_to_move(fen, len(moves))
            pos = f"position fen {fen}" + (f" moves {' '.join(moves)}" if moves else "")
            self._send(pos)
            if infinite:
                go = "go infinite"
            else:
                go = f"go movetime {settings.movetimeMs}"
                if settings.depth:
                    go += f" depth {settings.depth}"
                if settings.nodes:
                    go += f" nodes {settings.nodes}"
            self._searching = True
            self._send(go)
            last = SearchInfo()
            lines: dict[int, SearchInfo] = {}
            finished = False
            try:
                while True:
                    line = await self._readline(timeout=max(30.0, settings.movetimeMs / 1000 * 3 + 10)
                                                if not infinite else None)
                    if line.startswith("info") and " score " in line:
                        info = parse_info(line, white_to_move)
                        if info and info.pv and (info.bound is None or info.multipv not in lines):
                            lines[info.multipv] = info
                        if info and info.multipv != 1:
                            continue
                        if info and (info.pv or not last.pv):
                            if info.bound is None or not last.pv:
                                last = info
                            if on_info:
                                r = on_info(info)
                                if asyncio.iscoroutine(r):
                                    await r
                    elif line.startswith("bestmove"):
                        parts = line.split()
                        best = parts[1] if len(parts) > 1 and parts[1] not in ("(none)", "0000") else None
                        ponder = parts[3] if len(parts) > 3 else None
                        cancelled = self._cancel_requested
                        self._cancel_requested = False
                        finished = True
                        return SearchResult(best, ponder, last, cancelled, lines)
            finally:
                self._searching = False
                if not finished and self.alive:
                    # interrupted (task cancelled / timeout): make sure the engine stops and
                    # the pending 'bestmove' is drained before the next command
                    try:
                        self._send("stop")
                    except EngineCrashed:
                        pass
                    self._stale_bestmove = True

    async def stop(self) -> None:
        """Ask a running search to finish now (non-blocking for the caller's search task)."""
        if self._searching and self.alive:
            self._cancel_requested = True
            try:
                self._send("stop")
            except EngineCrashed:
                pass

    async def _stop_locked(self) -> None:
        """Drain the output of an interrupted search (called with the lock held)."""
        if not self._stale_bestmove:
            return
        try:
            while True:
                line = await self._readline(timeout=10)
                if line.startswith("bestmove"):
                    break
        except EngineError:
            # unresponsive: restart to get back to a known state
            await self.quit()
            await self.start()
        self._stale_bestmove = False


def _white_to_move(fen: str, n_moves: int) -> bool:
    parts = fen.split()
    stm_white = len(parts) < 2 or parts[1] == "w"
    return stm_white if n_moves % 2 == 0 else not stm_white
