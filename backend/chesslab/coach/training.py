"""Training: spaced repetition of the user's own mistakes, themed tactics, endgame drills, activity log."""
from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import chess
import chess.pgn
import httpx
from pydantic import BaseModel, Field

from ..storage import JsonRepo
from . import openings
from .library import USER_AGENT, SavedGame

DAY = 86400
INTERVALS = [0, 1, 3, 7, 21, 60]  # days until the next review, by box
TRAINABLE = {"mistake", "blunder", "miss"}


class TrainingItem(BaseModel):
    """A position from one of the user's games where they went wrong."""

    id: str
    gameId: str
    gameTitle: str
    ply: int
    fen: str
    lastMove: Optional[str] = None
    played: str
    playedSan: str
    label: str
    best: str
    bestSan: str
    bestLine: list[str] = []
    explanation: str = ""
    better: str = ""
    themes: list[str] = []
    phase: str = ""
    box: int = 0
    dueAt: float = Field(default_factory=time.time)
    attempts: int = 0
    solved: int = 0
    createdAt: float = Field(default_factory=time.time)


class Trainer:
    def __init__(self, folder: Path):
        self.repo = JsonRepo(folder / "mistakes", TrainingItem)
        self.items: dict[str, TrainingItem] = {i.id: i for i in self.repo.list()}
        self._log_path = folder / "activity.json"
        try:
            self.activity: list[dict] = json.loads(self._log_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.activity = []

    # ------------------------------------------------------------------ own mistakes
    def sync_game(self, g: SavedGame) -> int:
        """Create training positions for the user's mistakes in an analysed game."""
        keep: set[str] = set()
        if g.analysis and g.userColor:
            first_white = g.startFen.split()[1] == "w"
            for i, c in enumerate(g.analysis["moves"]):
                white = (i % 2 == 0) == first_white
                if white != (g.userColor == "white") or c["label"] not in TRAINABLE or not c.get("best"):
                    continue
                fen = g.moves[i - 1].fen if i else g.startFen
                iid = "m" + hashlib.sha1(" ".join(fen.split()[:4]).encode()).hexdigest()[:14]
                keep.add(iid)
                if iid in self.items:
                    continue
                self._save(TrainingItem(
                    id=iid, gameId=g.id, gameTitle=f"{g.white} – {g.black}", ply=i, fen=fen,
                    lastMove=g.moves[i - 1].uci if i else None, played=g.moves[i].uci, playedSan=g.moves[i].san,
                    label=c["label"], best=c["best"], bestSan=c.get("bestSan", c["best"]),
                    bestLine=c["coach"]["bestLine"], explanation=c["coach"]["text"], better=c["coach"]["better"],
                    themes=c["coach"]["themes"], phase=c["coach"]["phase"]))
        for item in [i for i in self.items.values() if i.gameId == g.id and i.id not in keep]:
            self._delete(item.id)
        return len(keep)

    def remove_game(self, gid: str) -> None:
        for item in [i for i in self.items.values() if i.gameId == gid]:
            self._delete(item.id)

    def _save(self, item: TrainingItem) -> None:
        self.items[item.id] = item
        self.repo.save(item)

    def _delete(self, iid: str) -> None:
        self.items.pop(iid, None)
        self.repo.delete(iid)

    def due(self, theme: Optional[str] = None, game: Optional[str] = None) -> list[TrainingItem]:
        """Positions to practice now. Asking for a theme or a game ignores the schedule."""
        now = time.time()
        items = [i for i in self.items.values()
                 if (game or theme or i.dueAt <= now) and (not theme or theme in i.themes)
                 and (not game or i.gameId == game)]
        if game:
            return sorted(items, key=lambda i: i.ply)
        # lapsed cards first, then the worst mistakes, then the newest
        return sorted(items, key=lambda i: (i.attempts == 0, i.label != "blunder", -i.createdAt))

    def record(self, iid: str, success: bool) -> TrainingItem:
        item = self.items[iid]
        now = time.time()
        item.attempts += 1
        if success:
            item.solved += 1
            if item.dueAt <= now:  # extra practice doesn't push a card further out
                item.box = min(item.box + 1, len(INTERVALS) - 1)
                item.dueAt = now + INTERVALS[item.box] * DAY
        else:
            item.box = 0
            item.dueAt = now
        self._save(item)
        self.log("mistake", item.themes[0] if item.themes else "", success)
        return item

    # ------------------------------------------------------------------ activity
    def log(self, kind: str, theme: str, success: bool) -> None:
        self.activity.append({"at": time.time(), "kind": kind, "theme": theme, "ok": success})
        self.activity = self.activity[-5000:]
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._log_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.activity), encoding="utf-8")
        os.replace(tmp, self._log_path)

    def stats(self) -> dict:
        days: dict[date, int] = {}
        for a in self.activity:
            d = date.fromtimestamp(a["at"])
            days[d] = days.get(d, 0) + 1
        today = date.today()
        streak, d = 0, today if today in days else today - timedelta(days=1)
        while d in days:
            streak += 1
            d -= timedelta(days=1)
        now = time.time()
        return {
            "today": days.get(today, 0),
            "streak": streak,
            "due": sum(1 for i in self.items.values() if i.dueAt <= now),
            "total": len(self.items),
            "mastered": sum(1 for i in self.items.values() if i.box >= 4),
            "solved": sum(1 for a in self.activity if a["ok"]),
            "attempted": len(self.activity),
            "week": [{"day": (today - timedelta(days=n)).isoformat(), "count": days.get(today - timedelta(days=n), 0)}
                     for n in range(6, -1, -1)],
        }


# ------------------------------------------------------------------------------- themed tactics
TACTIC_THEMES = {
    "mix": "Mixed", "mateIn1": "Mate in 1", "mateIn2": "Mate in 2", "fork": "Forks", "pin": "Pins",
    "skewer": "Skewers", "discoveredAttack": "Discovered attacks", "hangingPiece": "Hanging pieces",
    "trappedPiece": "Trapped pieces", "backRankMate": "Back-rank mates", "deflection": "Deflection",
    "sacrifice": "Sacrifices", "defensiveMove": "Defensive moves", "endgame": "Endgames",
}
DIFFICULTIES = ("easiest", "easier", "normal", "harder", "hardest")


async def fetch_tactic(theme: str, difficulty: str) -> dict:
    """A random puzzle from Lichess's public puzzle API, expanded into a guided line."""
    if theme not in TACTIC_THEMES or difficulty not in DIFFICULTIES:
        raise ValueError("unknown theme or difficulty")
    try:
        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=15) as c:
            r = await c.get("https://lichess.org/api/puzzle/next", params={"angle": theme, "difficulty": difficulty})
    except httpx.HTTPError as e:
        raise ValueError("Couldn't reach Lichess for a puzzle. Your own mistakes, openings and endgames work offline.") from e
    if r.status_code == 429:
        raise ValueError("Lichess is limiting requests right now. Wait a minute and try again.")
    if r.status_code != 200:
        raise ValueError(f"Lichess answered with an error ({r.status_code})")
    return parse_tactic(r.json(), theme)


def parse_tactic(data: dict, theme: str) -> dict:
    p = data["puzzle"]
    board = chess.Board()
    for san in data["game"]["pgn"].split()[: p["initialPly"] + 1]:
        board.push_san(san)
    last = board.peek().uci()
    side = "white" if board.turn else "black"
    steps = []
    for u in p["solution"]:
        mv = chess.Move.from_uci(u)
        if mv not in board.legal_moves:
            raise ValueError("the puzzle could not be read")
        s = openings.step(board, mv)
        # any mating move solves a mate, whichever one the database lists
        s["alsoOk"] = []
        for m in board.legal_moves:
            b = board.copy(stack=False)
            b.push(m)
            if b.is_checkmate():
                s["alsoOk"].append(m.uci())
        steps.append(s)
        board.push(mv)
    return {"id": p["id"], "rating": p["rating"], "theme": theme, "themes": p["themes"], "side": side,
            "lastMove": last, "steps": steps, "finalFen": board.fen(), "url": f"https://lichess.org/training/{p['id']}"}


# ------------------------------------------------------------------------------- endgame drills
class Drill(BaseModel):
    id: str
    name: str
    level: str
    side: str
    goal: str  # "win" | "draw"
    fen: str
    summary: str
    tips: list[str]


DRILLS = [Drill(**d) for d in [
    dict(id="kq-k", name="Queen mate", level="Beginner", side="white", goal="win", fen="8/8/8/3k4/8/8/7Q/4K3 w - - 0 1",
         summary="King and queen against a lone king.",
         tips=["Use the queen to shrink the box around the king, a knight's move away from it.",
               "Bring your own king up. The queen can't mate alone.",
               "Before every move, check that the enemy king still has a legal move: stalemate is the only danger."]),
    dict(id="kr-k", name="Rook mate", level="Beginner", side="white", goal="win", fen="8/8/8/3k4/8/8/8/R3K3 w - - 0 1",
         summary="King and rook against a lone king.",
         tips=["Cut the king off along a rank or file and make the box smaller.",
               "When the kings face each other with one square between them, a rook check pushes the king back.",
               "If the rook is attacked, slide it to the far side of the board."]),
    dict(id="two-rooks", name="Two-rook ladder", level="Beginner", side="white", goal="win", fen="8/8/8/4k3/8/8/8/RR4K1 w - - 0 1",
         summary="Two rooks walk the king to the edge.",
         tips=["One rook guards a rank while the other checks on the next one.",
               "If the king comes close, move the rooks to the far side first."]),
    dict(id="kp-k-win", name="King and pawn: win", level="Beginner", side="white", goal="win", fen="4k3/8/4K3/4P3/8/8/8/8 w - - 0 1",
         summary="Your king is in front of the pawn on the sixth rank, which always wins.",
         tips=["Step the king to d6 or f6 first, and let the pawn follow.",
               "Your king leads and the pawn follows, never the other way round."]),
    dict(id="kp-k-draw", name="King and pawn: hold", level="Beginner", side="black", goal="draw", fen="4k3/8/8/4K3/4P3/8/8/8 b - - 0 1",
         summary="Defend a pawn down by taking the opposition.",
         tips=["Taking the opposition means standing directly opposite the enemy king with one square between, when it is their move.",
               "When you must retreat, go straight back in front of the pawn, not diagonally."]),
    dict(id="lucena", name="Lucena position", level="Intermediate", side="white", goal="win", fen="1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1",
         summary="The key winning position in rook endgames: build a bridge.",
         tips=["Check on the d-file first to push the enemy king away.",
               "Put your rook on the fourth rank.",
               "Walk your king out, and block the final check with the rook."]),
    dict(id="philidor", name="Philidor defense", level="Intermediate", side="black", goal="draw", fen="4k3/8/8/3KP3/8/r7/8/7R b - - 0 1",
         summary="The key drawing method when you are a pawn down in a rook endgame.",
         tips=["Keep your rook on the sixth rank (from White's side) so the king can't advance.",
               "Once the pawn steps onto that rank, drop your rook to the far end and check from behind."]),
    dict(id="queen-pawn7", name="Queen against pawn", level="Intermediate", side="white", goal="win", fen="8/8/8/8/8/1K6/3pk3/7Q w - - 0 1",
         summary="Stop a pawn that is one step from promoting.",
         tips=["Use checks and pins to force the king in front of its own pawn.",
               "Every time it blocks the pawn, you gain a move to bring your king closer."]),
    dict(id="two-bishops", name="Two-bishop mate", level="Advanced", side="white", goal="win", fen="8/8/8/3k4/8/8/8/2B1KB2 w - - 0 1",
         summary="Drive the king into a corner with the bishop pair.",
         tips=["Bishops on neighboring diagonals make a wall the king can't cross.",
               "Your king must help. Mate happens in a corner.", "Watch for stalemate near the end."]),
    dict(id="bishop-knight", name="Bishop and knight mate", level="Advanced", side="white", goal="win", fen="8/8/8/3k4/8/8/8/2B1K1N1 w - - 0 1",
         summary="The hardest basic mate. You have 50 moves.",
         tips=["Mate is only possible in a corner of the bishop's color (here a dark corner: a1 or h8).",
               "Push the king to the edge first, then along it with the knight's W-shaped route."]),
]]
