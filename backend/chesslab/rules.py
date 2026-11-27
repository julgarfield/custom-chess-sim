"""Authoritative rules layer: every legality question goes through pyffish.

pyffish keeps a global registry of variants and silently ignores a re-definition of an
existing name, so compiled variants get content-hashed names (see variants.py).
"""
from __future__ import annotations

import contextlib
import io
import os
import threading
from dataclasses import dataclass, field

import pyffish as sf

_lock = threading.RLock()
_registered: set[str] = set()

FEN_ERRORS = {
    -14: "invalid counting rule information",
    -13: "invalid check count",
    -12: "invalid promoted piece",
    -11: "wrong number of FEN fields",
    -10: "a piece letter in the FEN is not defined in this variant",
    -9: "kings are touching",
    -8: "board geometry does not match the variant (wrong number of ranks/files)",
    -7: "invalid pocket information",
    -6: "invalid side to move",
    -5: "invalid castling rights (king/rook not on the required squares, or castling disabled)",
    -4: "invalid en passant square",
    -3: "each side needs exactly one royal piece (king)",
    -2: "invalid half-move counter",
    -1: "invalid move counter",
    0: "FEN is empty",
}


@contextlib.contextmanager
def _silence_stdout():
    """pyffish prints diagnostics straight to the C stdout; capture them."""
    try:
        fd = os.dup(1)
    except OSError:
        yield
        return
    with open(os.devnull, "w") as devnull:
        os.dup2(devnull.fileno(), 1)
        try:
            yield
        finally:
            os.dup2(fd, 1)
            os.close(fd)


def version() -> str:
    return ".".join(str(x) for x in sf.version())


def register(name: str, ini: str) -> None:
    with _lock:
        if name in _registered:
            return
        if name in sf.variants():
            _registered.add(name)
            return
        with _silence_stdout():
            sf.load_variant_config(ini)
        if name not in sf.variants():
            raise ValueError("the rules library rejected the variant configuration")
        _registered.add(name)


def validate_fen(variant: str, fen: str) -> str | None:
    """Return None if valid, else a readable error."""
    with _lock, _silence_stdout():
        code = sf.validate_fen(fen, variant)
    if code == 1:
        return None
    return FEN_ERRORS.get(code, f"invalid FEN (code {code})")


def legal_moves(variant: str, fen: str, moves: list[str]) -> list[str]:
    with _lock:
        return list(sf.legal_moves(variant, fen, moves))


def get_fen(variant: str, fen: str, moves: list[str]) -> str:
    with _lock:
        return sf.get_fen(variant, fen, moves)


def san(variant: str, fen: str, move: str) -> str:
    with _lock:
        return sf.get_san(variant, fen, move)


def is_capture(variant: str, fen: str, move: str) -> bool:
    with _lock:
        return bool(sf.is_capture(variant, fen, [], move))


def in_check(variant: str, fen: str, moves: list[str]) -> bool:
    with _lock:
        return bool(sf.gives_check(variant, fen, moves))


def start_fen(variant: str) -> str:
    with _lock:
        return sf.start_fen(variant)


@dataclass
class GameStatus:
    over: bool = False
    result: str = "*"  # "1-0", "0-1", "1/2-1/2", "*"
    reason: str = ""
    winner: str | None = None  # "white" | "black" | None
    legal: list[str] = field(default_factory=list)
    check: bool = False

    def to_dict(self) -> dict:
        return {"over": self.over, "result": self.result, "reason": self.reason, "winner": self.winner,
                "check": self.check}


def _decide(value: int, side_to_move: str) -> tuple[str, str | None]:
    """Convert an engine game value (from side-to-move's view) into a PGN result."""
    if value == 0:
        return "1/2-1/2", None
    stm_wins = value > 0
    winner = side_to_move if stm_wins else ("black" if side_to_move == "white" else "white")
    return ("1-0" if winner == "white" else "0-1"), winner


def status(variant: str, start: str, moves: list[str], n_move_rule: int = 50) -> GameStatus:
    """Full game status for ``start`` + ``moves`` (history matters for repetition)."""
    with _lock:
        legal = list(sf.legal_moves(variant, start, moves))
        fen = sf.get_fen(variant, start, moves)
        stm = "white" if fen.split()[1] == "w" else "black"
        check = bool(sf.gives_check(variant, start, moves))
        st = GameStatus(legal=legal, check=check)
        if not legal:
            value = sf.game_result(variant, start, moves)
            st.result, st.winner = _decide(value, stm)
            st.over = True
            if check:
                st.reason = "checkmate"
            else:
                st.reason = "stalemate"
            return st
        imm, value = sf.is_immediate_game_end(variant, start, moves)
        if imm:
            st.over = True
            st.result, st.winner = _decide(value, stm)
            st.reason = "variant rule"
            return st
        opt, value = sf.is_optional_game_end(variant, start, moves)
        if opt:
            st.over = True
            st.result, st.winner = _decide(value, stm)
            try:
                halfmove = int(fen.split()[4])
            except (IndexError, ValueError):
                halfmove = 0
            st.reason = f"{n_move_rule}-move rule" if n_move_rule and halfmove >= 2 * n_move_rule else "repetition"
            return st
        w_insuf, b_insuf = sf.has_insufficient_material(variant, start, moves)
        if w_insuf and b_insuf:
            st.over = True
            st.result, st.winner = "1/2-1/2", None
            st.reason = "insufficient material"
        return st
