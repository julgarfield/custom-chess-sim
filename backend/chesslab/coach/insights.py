"""Turns the analysed games into something actionable: trends, weak spots, opening results."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional

from .explain import BAD, THEMES
from .library import SavedGame, outcome

# where to practice each kind of mistake
PRACTICE = {
    "missed-mate": "mateIn2", "allowed-mate": "defensiveMove", "hanging-piece": "hangingPiece", "fork": "fork",
    "pin": "pin", "skewer": "skewer", "discovered-attack": "discoveredAttack", "free-piece": "hangingPiece",
    "material": "mix", "tactic": "mix", "king-safety": "defensiveMove", "endgame": "endgame",
}
ADVICE = {
    "missed-mate": "Look at every check first when the enemy king is short of squares.",
    "allowed-mate": "Before you move, ask which checks your opponent will have.",
    "hanging-piece": "Before you let go of a piece, look at what it was protecting, and at what attacks its new square.",
    "fork": "Watch for knight jumps and queen moves that hit two pieces at once, on both sides.",
    "pin": "Check what stands behind each piece on open lines, most of all your king.",
    "skewer": "Avoid lining up your king and queen with another piece on an open line.",
    "discovered-attack": "When two pieces stand on one line, ask what happens if the front one moves.",
    "free-piece": "Every move, scan for enemy pieces that nobody defends.",
    "material": "Count attackers and defenders before you start an exchange.",
    "tactic": "Look at checks, captures and threats before quiet moves.",
    "opening": "Develop your minor pieces and castle before anything else.",
    "king-safety": "Castle earlier, and keep the pawns in front of your king at home.",
    "endgame": "Activate your king early and practice the basic endings.",
    "positional": "When nothing is happening, improve your worst-placed piece.",
}


def opening_family(g: SavedGame) -> Optional[str]:
    return g.opening["name"].split(":")[0] if g.opening else None


def build(games: list[SavedGame]) -> dict:
    mine = [g for g in games if g.userColor]
    done = [g for g in mine if g.analysis]
    themes: Counter = Counter()
    phases: dict[str, list[float]] = defaultdict(list)
    labels: Counter = Counter()
    examples: dict[str, list[dict]] = defaultdict(list)
    n_moves = 0
    trend = []
    for g in sorted(done, key=lambda g: g.playedAt):
        a, c = g.analysis, g.userColor
        if a["accuracy"][c] is not None:
            trend.append({"id": g.id, "at": g.playedAt, "accuracy": a["accuracy"][c],
                          "outcome": outcome(g.result, c), "opponent": g.black if c == "white" else g.white})
        first_white = g.startFen.split()[1] == "w"
        for i, m in enumerate(a["moves"]):
            if ((i % 2 == 0) == first_white) != (c == "white"):
                continue
            n_moves += 1
            labels[m["label"]] += 1
            phases[m["coach"]["phase"]].append(m["accuracy"])
            if m["label"] in BAD and m["label"] != "inaccuracy":
                for t in m["coach"]["themes"][:1]:
                    themes[t] += 1
                    examples[t].append({"gameId": g.id, "ply": i + 1, "san": m["coach"]["san"]})
    results = {c: Counter() for c in ("white", "black")}
    openings: dict[tuple[str, str], dict] = {}
    for g in mine:
        o = outcome(g.result, g.userColor)
        if o:
            results[g.userColor][o] += 1
        fam = opening_family(g)
        if not fam:
            continue
        row = openings.setdefault((fam, g.userColor), {"name": fam, "color": g.userColor, "games": 0, "win": 0,
                                                       "draw": 0, "loss": 0, "acc": []})
        row["games"] += 1
        if o:
            row[o] += 1
        if g.analysis and g.analysis["accuracy"][g.userColor] is not None:
            row["acc"].append(g.analysis["accuracy"][g.userColor])
    rows = []
    for r in openings.values():
        acc = r.pop("acc")
        rows.append({**r, "accuracy": round(sum(acc) / len(acc), 1) if acc else None})
    total = sum(themes.values())
    return {
        "games": len(mine), "analysed": len(done), "moves": n_moves,
        "unassigned": sum(1 for g in games if not g.userColor),
        "accuracy": round(sum(t["accuracy"] for t in trend) / len(trend), 1) if trend else None,
        "recentAccuracy": round(sum(t["accuracy"] for t in trend[-10:]) / len(trend[-10:]), 1) if trend else None,
        "trend": trend[-60:],
        "phases": {p: round(sum(v) / len(v), 1) for p, v in phases.items()},
        "labels": dict(labels),
        "results": {c: {k: r[k] for k in ("win", "draw", "loss")} for c, r in results.items()},
        "openings": sorted(rows, key=lambda r: -r["games"])[:12],
        "themes": [{"id": t, "name": THEMES.get(t, t), "count": n, "share": round(n / total, 3),
                    "advice": ADVICE.get(t, ""), "practice": PRACTICE.get(t), "examples": examples[t][-3:][::-1]}
                   for t, n in themes.most_common()],
    }
