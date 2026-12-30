"""Move classification (brilliant / great / best / ... / blunder), in the spirit of chess.com.

Every position of a game is analysed once (MultiPV 2, fixed node budget). A move is judged by
the *expected-points loss* for the mover: the drop in winning probability between the best
line in the position before the move and the position after it.

| class       | rule (wp = winning probability of the mover, 0..1)                         |
|-------------|-----------------------------------------------------------------------------|
| forced      | the only legal move                                                         |
| brilliant   | best (or ~best) move that gives up or offers ≥ 2 pawns of material (lost in |
|             | the expected line, or left capturable), leaves the mover not worse, and     |
|             | either forces mate or the mover would not have been winning without it      |
| great       | best move, and the second-best move would lose ≥ 0.15 wp (only good move,   |
|             | and not a plain recapture)                                                   |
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


def offered_sacrifice(variant: str, fen_before: str, move: str, fen_after: str, values: dict[str, float],
                      width: int, height: int, mover: str) -> float:
    """Material (pawns) the mover puts en prise with ``move``, whether or not the opponent takes it.

    For every opponent capture available after the move that targets the moved piece's square or a
    square that was *not* capturable before the move (e.g. a queen unpinned by moving a knight), play
    the capture and the mover's best one-move recapture, and measure the mover's net material loss
    against the position before the move. Returns the largest such loss (0 if none).
    """
    from . import rules  # local import: rules imports pyffish

    _, dest, _ = _uci_squares(move)
    base = material_balance(fen_before, width, height, values, mover)

    # squares the opponent could already capture before the move (null-move view of fen_before)
    parts = fen_before.split()
    already: set[str] = set()
    newness_known = False
    if len(parts) >= 4:
        parts[1] = "b" if parts[1] == "w" else "w"
        parts[3] = "-"
        null_fen = " ".join(parts)
        if rules.validate_fen(variant, null_fen) is None:
            newness_known = True
            for m in rules.legal_moves(variant, null_fen, []):
                if rules.is_capture(variant, null_fen, m):
                    already.add(_uci_squares(m)[1])

    worst = 0.0
    for cap in rules.legal_moves(variant, fen_after, []):
        if not rules.is_capture(variant, fen_after, cap):
            continue
        target = _uci_squares(cap)[1]
        if target != dest and (not newness_known or target in already):
            continue
        fen_cap = rules.get_fen(variant, fen_after, [cap])
        best = material_balance(fen_cap, width, height, values, mover)
        for reply in rules.legal_moves(variant, fen_cap, []):
            if rules.is_capture(variant, fen_cap, reply):
                fen_rep = rules.get_fen(variant, fen_cap, [reply])
                best = max(best, material_balance(fen_rep, width, height, values, mover))
        worst = max(worst, base - best)
    return worst


def _uci_squares(move: str) -> tuple[str, str, str]:
    from .fen import parse_uci
    return parse_uci(move)


def classify(move: str, mover: str, before: PositionEval, after: PositionEval, sacrifice: float = 0.0,
             recapture: bool = False) -> dict:
    """Classify ``move`` played by ``mover`` from position ``before`` into position ``after``.

    ``sacrifice`` is the material (in pawns) the move gives up or offers; it enables brilliant
    detection (see the module docstring for the rules). ``recapture`` marks a move that takes back on
    the square of the opponent's capture: finding it is routine, so it is never "great".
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
        # did the sacrifice deliver/keep a forced mate for the mover?
        mates = (after.terminal_wp_white is not None and mover_wp(after.terminal_wp_white) == 1.0) or \
            (after.score is not None and after.score.get("mate") is not None and after.score["mate"] * sign > 0)
        # would the mover have been (almost) winning anyway without the sacrifice?
        alt = mover_wp(wp_white(before.second)) if before.second is not None else wp_before
        winning_anyway = alt >= 0.95
        if (sacrifice >= SACRIFICE_PAWNS and wp_after >= 0.45 and (is_best or loss < 0.02)
                and ((mates and is_best) or not winning_anyway)):
            label = "brilliant"
        elif is_best and before.second is not None and not recapture:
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
