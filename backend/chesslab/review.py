"""Move classification (brilliant / great / best / ... / blunder), in the spirit of chess.com.

Every position of a game is analysed once (MultiPV 2, fixed node budget). A move is judged by
the *expected-points loss* for the mover: the drop in winning probability between the best
line in the position before the move and the position after it.

| class       | rule (wp = winning probability of the mover, 0..1)                         |
|-------------|-----------------------------------------------------------------------------|
| forced      | the only legal move                                                         |
| brilliant   | best (or ~best) move that sacrifices material (≥ 2 pawns after the expected |
|             | replies) and leaves the mover not worse, when the game was not already won  |
| great       | best move, and the second-best move would lose ≥ 0.15 wp (only good move)   |
| best        | the engine's top move, or a move losing < 0.5% wp                            |
| excellent   | loss ≤ 2%                                                                    |
| good        | loss ≤ 5%                                                                    |
| inaccuracy  | loss ≤ 10%                                                                   |
| mistake     | loss ≤ 20%                                                                   |
| blunder     | loss > 20%                                                                   |

These thresholds are a published-style approximation; chess.com's exact model is proprietary.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from . import betza
from .fen import parse_fen

LABELS = ["brilliant", "great", "best", "excellent", "good", "inaccuracy", "mistake", "blunder", "forced"]

THRESHOLDS = [(0.005, "best"), (0.02, "excellent"), (0.05, "good"), (0.10, "inaccuracy"), (0.20, "mistake")]
GREAT_GAP = 0.15
SACRIFICE_PAWNS = 2.0


@dataclass
class PositionEval:
    """Analysis of one position. Scores are from White's point of view."""

    best: Optional[str] = None
    score: Optional[dict] = None  # {"cp": int|None, "mate": int|None}
    second: Optional[dict] = None  # score of the second-best line, if any
    pv: list[str] = field(default_factory=list)
    legal_count: int = 0
    terminal_wp_white: Optional[float] = None  # set for finished positions (1, 0, 0.5)


def wp_white(score: Optional[dict]) -> float:
    """Winning probability for White from an engine score (lichess-style logistic curve)."""
    if not score:
        return 0.5
    mate = score.get("mate")
    if mate is not None:
        return 1.0 if mate > 0 else 0.0
    cp = score.get("cp") or 0
    return 1.0 / (1.0 + math.exp(-0.00368208 * cp))


def position_wp(ev: PositionEval) -> float:
    return ev.terminal_wp_white if ev.terminal_wp_white is not None else wp_white(ev.score)


def piece_values(letters: dict) -> dict[str, float]:
    """Pawn-unit material values per FEN letter (pawn = 1, knight ≈ 3), royal pieces excluded."""
    builtin = {"pawn": 1.0, "knight": 3.0, "bishop": 3.2, "rook": 4.9, "queen": 9.8}
    out: dict[str, float] = {}
    for letter, piece in letters.items():
        if piece.royal:
            continue
        if piece.builtin:
            out[letter] = builtin.get(piece.id, 0.0)
            continue
        mg = piece.valueMg
        if not mg:
            try:
                mg = betza.engine_value_estimate(betza.parse(piece.betza))["mg"]
            except betza.BetzaError:
                mg = 0
        out[letter] = mg / 260.0
    return out


def material_balance(fen: str, width: int, height: int, values: dict[str, float], color: str) -> float:
    board = parse_fen(fen, width, height).board
    total = 0.0
    for ch in board.values():
        v = values.get(ch.lower(), 0.0)
        total += v if (ch.isupper() == (color == "white")) else -v
    return total


def classify(move: str, mover: str, before: PositionEval, after: PositionEval,
             material_before: Optional[float] = None, material_after_line: Optional[float] = None) -> dict:
    """Classify ``move`` played by ``mover`` from position ``before`` into position ``after``.

    ``material_before`` / ``material_after_line`` (mover's material balance before the move and
    after the expected replies) enable brilliant detection.
    """
    sign = 1 if mover == "white" else -1

    def mover_wp(w: float) -> float:
        return w if sign == 1 else 1.0 - w

    wp_before = mover_wp(position_wp(before))
    wp_after = mover_wp(position_wp(after))
    loss = max(0.0, wp_before - wp_after)
    is_best = move == before.best
    result = {"loss": round(loss, 4), "best": before.best, "wpBefore": round(wp_before, 4), "wpAfter": round(wp_after, 4)}

    if before.legal_count == 1:
        return {**result, "label": "forced"}

    if is_best or loss < THRESHOLDS[0][0]:
        label = "best"
        if (material_before is not None and material_after_line is not None
                and material_before - material_after_line >= SACRIFICE_PAWNS
                and wp_after >= 0.45 and wp_before < 0.95 and loss < 0.02):
            label = "brilliant"
        elif is_best and before.second is not None:
            gap = wp_before - mover_wp(wp_white(before.second))
            if gap >= GREAT_GAP and wp_before < 0.97:
                label = "great"
        return {**result, "label": label}

    for limit, label in THRESHOLDS[1:]:
        if loss <= limit:
            return {**result, "label": label}
    return {**result, "label": "blunder"}


# --------------------------------------------------------------------------------------
# Accuracy (lichess's published formula; chess.com's CAPS model is proprietary)
# https://lichess.org/page/accuracy
# --------------------------------------------------------------------------------------

def move_accuracy(win_before: float, win_after: float) -> float:
    """Accuracy of one move from the mover's win percentages (0..100) before and after it."""
    diff = max(0.0, win_before - win_after)
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * diff) - 3.166924740191411
    return min(100.0, max(0.0, raw + 1.0))  # +1 "uncertainty bonus", as lichess does


def _stdev(xs: list[float]) -> float:
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def game_accuracy(win_white: list[float], first_mover: str) -> dict:
    """Per-side accuracy from White's win percentages (0..100) of consecutive positions.

    ``win_white[0]`` is the start position; ``win_white[i+1]`` the position after move i.
    Each side's accuracy is the average of a volatility-weighted mean and the harmonic mean
    of its per-move accuracies, so a single blunder in a calm position weighs heavily.
    Returns ``{"white": float|None, "black": float|None}``.
    """
    out: dict = {"white": None, "black": None}
    n_moves = len(win_white) - 1
    if n_moves < 1:
        return out
    window = max(2, min(8, len(win_white) // 10))
    windows = [win_white[:window]] * max(0, window - 2)
    windows += [win_white[i:i + window] for i in range(0, max(1, len(win_white) - window + 1))]
    weights = [min(12.0, max(0.5, _stdev(w))) for w in windows]
    per_side: dict[str, list[tuple[float, float]]] = {"white": [], "black": []}
    for i in range(n_moves):
        color = first_mover if i % 2 == 0 else ("black" if first_mover == "white" else "white")
        before, after = win_white[i], win_white[i + 1]
        if color == "black":
            before, after = 100.0 - before, 100.0 - after
        w = weights[i] if i < len(weights) else weights[-1]
        per_side[color].append((move_accuracy(before, after), w))
    for color, items in per_side.items():
        if not items:
            continue
        weighted = sum(a * w for a, w in items) / sum(w for _, w in items)
        harmonic = len(items) / sum(1.0 / max(a, 0.1) for a, _ in items)
        out[color] = round((weighted + harmonic) / 2, 1)
    return out
