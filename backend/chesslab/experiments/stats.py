"""Match statistics: score, Elo difference with confidence interval, LOS."""
from __future__ import annotations

import math
from typing import Iterable


def elo_from_score(score: float) -> float:
    s = min(max(score, 1e-4), 1 - 1e-4)
    return -400.0 * math.log10(1.0 / s - 1.0)


def summarize(games: Iterable[dict]) -> dict:
    """Aggregate per-game records (each with ``scoreA``, ``aColor``, ``plies``, ``reason``).

    Score/Elo are from army A's perspective.
    """
    games = [g for g in games if g.get("scoreA") is not None]
    n = len(games)
    w = sum(1 for g in games if g["scoreA"] == 1)
    d = sum(1 for g in games if g["scoreA"] == 0.5)
    l = n - w - d
    out: dict = {"games": n, "wins": w, "draws": d, "losses": l}
    if n == 0:
        out.update(score=None, elo=None, eloLow=None, eloHigh=None, los=None, avgPlies=None,
                   asWhite=None, asBlack=None, reasons={})
        return out
    s = (w + 0.5 * d) / n
    var = (w * (1 - s) ** 2 + d * (0.5 - s) ** 2 + l * (0 - s) ** 2) / n
    se = math.sqrt(var / n) if n > 1 else 0.5
    z = 1.96
    if var == 0:
        # all games had the same outcome: the normal approximation collapses, use the Wilson interval
        denom = 1 + z * z / n
        centre = (s + z * z / (2 * n)) / denom
        half = z * math.sqrt(s * (1 - s) / n + z * z / (4 * n * n)) / denom
        lo, hi = max(centre - half, 0.0), min(centre + half, 1.0)
        if s == 1.0:
            hi = 1.0
        if s == 0.0:
            lo = 0.0
    else:
        lo, hi = max(s - z * se, 0.0), min(s + z * se, 1.0)
    los = 0.5 * (1 + math.erf((w - l) / math.sqrt(2 * (w + l)))) if (w + l) else 0.5

    def side(color: str) -> dict | None:
        sub = [g for g in games if g.get("aColor") == color]
        if not sub:
            return None
        sw = sum(1 for g in sub if g["scoreA"] == 1)
        sd = sum(1 for g in sub if g["scoreA"] == 0.5)
        return {"games": len(sub), "wins": sw, "draws": sd, "losses": len(sub) - sw - sd,
                "score": (sw + 0.5 * sd) / len(sub)}

    reasons: dict[str, int] = {}
    for g in games:
        reasons[g.get("reason", "?")] = reasons.get(g.get("reason", "?"), 0) + 1
    out.update(
        score=s,
        winPct=w / n,
        drawPct=d / n,
        lossPct=l / n,
        elo=elo_from_score(min(max(s, 0.5 / n), 1 - 0.5 / n)),
        eloCensored=s in (0.0, 1.0),
        eloLow=elo_from_score(lo) if lo > 0 else -math.inf,
        eloHigh=elo_from_score(hi) if hi < 1 else math.inf,
        scoreStdErr=se,
        los=los,
        avgPlies=sum(g.get("plies", 0) for g in games) / n,
        asWhite=side("white"),
        asBlack=side("black"),
        reasons=reasons,
    )
    for k in ("eloLow", "eloHigh"):
        if out[k] in (math.inf, -math.inf):
            out[k] = None
    return out
