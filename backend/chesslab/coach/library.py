"""The user's game library: storage, PGN parsing, and importing from chess.com / Lichess."""
from __future__ import annotations

import hashlib
import io
import re
import time
from pathlib import Path
from typing import Literal, Optional

import chess
import chess.pgn
import httpx
from pydantic import BaseModel, Field

from ..storage import JsonRepo
from . import openings

USER_AGENT = "local-chess-trainer/1.0"
MAX_IMPORT = 100
MAX_PLIES = 600


class Profile(BaseModel):
    id: str = "profile"
    name: str = ""
    chesscom: str = ""
    lichess: str = ""
    dailyGoal: int = Field(default=10, ge=1, le=200)

    def names(self) -> set[str]:
        return {n.strip().lower() for n in (self.name, self.chesscom, self.lichess) if n.strip()}


class GameMove(BaseModel):
    uci: str
    san: str
    fen: str  # after the move
    clock: Optional[float] = None  # seconds left


class SavedGame(BaseModel):
    id: str
    source: Literal["play", "pgn", "chesscom", "lichess"] = "pgn"
    url: Optional[str] = None
    white: str = "White"
    black: str = "Black"
    whiteElo: Optional[int] = None
    blackElo: Optional[int] = None
    result: str = "*"
    reason: str = ""
    playedAt: float = Field(default_factory=time.time)
    timeControl: str = ""
    userColor: Optional[Literal["white", "black"]] = None
    startFen: str = chess.STARTING_FEN
    moves: list[GameMove] = []
    opening: Optional[dict] = None
    analysis: Optional[dict] = None
    analysisState: Literal["none", "queued", "running", "done", "error"] = "none"
    analysisError: Optional[str] = None
    createdAt: float = Field(default_factory=time.time)

    def summary(self) -> dict:
        d = self.model_dump(exclude={"moves", "analysis"})
        d["plies"] = len(self.moves)
        d["fen"] = self.moves[-1].fen if self.moves else self.startFen
        d["outcome"] = outcome(self.result, self.userColor)
        a = self.analysis
        d["accuracy"] = a["accuracy"] if a else None
        d["counts"] = a["counts"] if a else None
        return d


def outcome(result: str, color: Optional[str]) -> Optional[str]:
    if result == "1/2-1/2":
        return "draw"
    if color is None or result not in ("1-0", "0-1"):
        return None
    return "win" if (result == "1-0") == (color == "white") else "loss"


class GameLibrary:
    """JSON files on disk, mirrored in memory (insights read every game)."""

    def __init__(self, folder: Path):
        self.repo = JsonRepo(folder, SavedGame)
        self._games: dict[str, SavedGame] = {g.id: g for g in self.repo.list()}

    def all(self) -> list[SavedGame]:
        return sorted(self._games.values(), key=lambda g: -g.playedAt)

    def get(self, gid: str) -> Optional[SavedGame]:
        return self._games.get(gid)

    def save(self, g: SavedGame) -> SavedGame:
        self.repo.save(g)
        self._games[g.id] = g
        return g

    def delete(self, gid: str) -> bool:
        self._games.pop(gid, None)
        return self.repo.delete(gid)


# ------------------------------------------------------------------------------- PGN
def _int(s: Optional[str]) -> Optional[int]:
    return int(s) if s and s.isdigit() else None


def _played_at(h) -> float:
    date = h.get("UTCDate") or h.get("Date") or ""
    clock = h.get("UTCTime") or "00:00:00"
    try:
        import calendar
        return float(calendar.timegm(time.strptime(f"{date} {clock}", "%Y.%m.%d %H:%M:%S")))
    except ValueError:
        return time.time()


def _reason(termination: str, result: str) -> str:
    """The sites' termination texts, reduced to a word or two."""
    t = termination.lower()
    for key, word in (("checkmate", "checkmate"), ("resign", "resignation"), ("time", "time"), ("stalemate", "stalemate"),
                      ("repetition", "repetition"), ("agree", "agreement"), ("insufficient", "insufficient material"),
                      ("50", "50-move rule"), ("abandon", "abandoned")):
        if key in t:
            return word
    # Lichess writes "Normal" for both mate and resignation; mate is detected on the board
    return "resignation" if t == "normal" and result in ("1-0", "0-1") else ""


def from_pgn_game(game: chess.pgn.Game, source: str, names: set[str], color: Optional[str] = None) -> SavedGame:
    h = game.headers
    variant = (h.get("Variant") or "Standard").lower()
    if variant not in ("standard", "chess", "standard chess", "from position"):
        raise ValueError(f"only standard chess can be reviewed (this game is {h.get('Variant')})")
    if game.errors:
        raise ValueError(f"unreadable move: {game.errors[0]}")
    board = game.board()
    if board.chess960 or not board.is_valid():
        raise ValueError("the starting position is not valid standard chess")
    start = board.fen()
    moves: list[GameMove] = []
    for node in game.mainline():
        if len(moves) >= MAX_PLIES:
            raise ValueError("the game is too long")
        san = board.san(node.move)
        board.push(node.move)
        moves.append(GameMove(uci=node.move.uci(), san=san, fen=board.fen(), clock=node.clock()))
    if not moves:
        raise ValueError("the game has no moves")
    white, black = h.get("White") or "White", h.get("Black") or "Black"
    if color is None:
        if white.lower() in names:
            color = "white"
        elif black.lower() in names:
            color = "black"
    link = h.get("Link") or h.get("Site") or ""
    url = link if re.match(r"https://(www\.)?(chess\.com|lichess\.org)/", link) else None
    # the id identifies the game itself, so importing it twice changes nothing
    ident = url if url and re.search(r"[0-9A-Za-z]{8}", url) else "|".join(
        [white, black, h.get("Date", ""), h.get("Round", ""), start, " ".join(m.uci for m in moves)])
    result = h.get("Result", "*")
    reason = _reason(h.get("Termination", ""), result)
    if board.is_checkmate():
        reason = "checkmate"
    elif board.is_stalemate():
        reason = "stalemate"
    return SavedGame(
        id="g" + hashlib.sha1(ident.encode()).hexdigest()[:14], source=source, url=url, white=white, black=black,
        whiteElo=_int(h.get("WhiteElo")), blackElo=_int(h.get("BlackElo")),
        result=result if result in ("1-0", "0-1", "1/2-1/2") else "*", reason=reason, playedAt=_played_at(h),
        timeControl=h.get("TimeControl", "").strip("-?"), userColor=color, startFen=start, moves=moves,
        opening=openings.detect(start, [m.uci for m in moves]))


def parse_pgn(text: str, source: str, names: set[str], color: Optional[str] = None,
              limit: int = MAX_IMPORT) -> tuple[list[SavedGame], list[str]]:
    """All readable games in ``text`` plus a message for each one that was skipped."""
    games: list[SavedGame] = []
    skipped: list[str] = []
    f = io.StringIO(text.strip())
    n = 0
    while n < limit:
        game = chess.pgn.read_game(f)
        if game is None:
            break
        n += 1
        try:
            games.append(from_pgn_game(game, source, names, color))
        except ValueError as e:
            skipped.append(f"Game {n}: {e}")
    return games, skipped


def to_pgn(g: SavedGame) -> str:
    game = chess.pgn.Game()
    if g.startFen != chess.STARTING_FEN:
        game.setup(chess.Board(g.startFen))
    h = game.headers
    h["Event"] = "Casual game"
    h["Site"] = g.url or "local"
    h["Date"] = time.strftime("%Y.%m.%d", time.gmtime(g.playedAt))
    h["White"], h["Black"], h["Result"] = g.white, g.black, g.result
    if g.whiteElo:
        h["WhiteElo"] = str(g.whiteElo)
    if g.blackElo:
        h["BlackElo"] = str(g.blackElo)
    if g.opening:
        h["ECO"], h["Opening"] = g.opening["eco"], g.opening["name"]
    game.add_line([chess.Move.from_uci(m.uci) for m in g.moves])
    return str(game) + "\n"


# ------------------------------------------------------------------------------- online import
class ImportFailed(ValueError):
    pass


_USER_RE = re.compile(r"^[A-Za-z0-9_-]{2,30}$")


async def fetch_online(site: str, username: str, count: int, since: Optional[float] = None) -> str:
    """The user's most recent games as PGN, from the sites' public (no login) APIs.

    With ``since`` (a time), only games from then on, oldest first: if there are more than ``count``,
    the next call with a later ``since`` continues where this one stopped."""
    if not _USER_RE.match(username):
        raise ImportFailed("that doesn't look like a valid username")
    count = max(1, min(MAX_IMPORT, count))
    site_name = "chess.com" if site == "chesscom" else "Lichess"
    try:
        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True) as c:
            if site == "lichess":
                newer = {} if since is None else {"since": int(since * 1000), "sort": "dateAsc"}
                r = await c.get(f"https://lichess.org/api/games/user/{username}",
                                params={"max": count, "clocks": "true",
                                        "perfType": "ultraBullet,bullet,blitz,rapid,classical,correspondence", **newer},
                                headers={"Accept": "application/x-chess-pgn"})
                _check(r, site_name, username)
                return r.text
            r = await c.get(f"https://api.chess.com/pub/player/{username.lower()}/games/archives")
            _check(r, site_name, username)
            archives = r.json().get("archives", [])
            if since is not None:
                first = time.strftime("%Y/%m", time.gmtime(since))
                recent: list[dict] = []
                for url in archives:  # one per month, ending in /YYYY/MM
                    if url.startswith("https://api.chess.com/") and url[-7:] >= first:
                        m = await c.get(url)
                        _check(m, site_name, username)
                        recent += [g for g in m.json().get("games", []) if g.get("rules") == "chess" and g.get("pgn")
                                   and g.get("end_time", 0) >= since]
                recent.sort(key=lambda g: g.get("end_time", 0))
                return "\n\n".join(g["pgn"] for g in recent[:count])
            pgns: list[str] = []
            for url in reversed(archives[-12:]):
                if not url.startswith("https://api.chess.com/"):
                    continue
                m = await c.get(url)
                _check(m, site_name, username)
                month = [g["pgn"] for g in m.json().get("games", []) if g.get("rules") == "chess" and g.get("pgn")]
                pgns += reversed(month)
                if len(pgns) >= count:
                    break
            return "\n\n".join(pgns[:count])
    except httpx.HTTPError as e:
        raise ImportFailed(f"couldn't reach {site_name} ({type(e).__name__}). Check your internet connection.") from e


def _check(r: httpx.Response, site: str, username: str) -> None:
    if r.status_code == 404:
        raise ImportFailed(f"no {site} player called “{username}”")
    if r.status_code == 429:
        raise ImportFailed(f"{site} is limiting requests right now. Wait a minute and try again.")
    if r.status_code >= 400:
        raise ImportFailed(f"{site} answered with an error ({r.status_code})")
