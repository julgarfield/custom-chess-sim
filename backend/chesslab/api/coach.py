"""Endpoints of the training side of the app: library, review, exploration, training, insights."""
from __future__ import annotations

import asyncio
from typing import Literal, Optional

import chess
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ..coach import insights, library, openings, training
from ..coach.analysis import public_score
from ..coach.explain import THEMES, san_line
from .deps import state

router = APIRouter(prefix="/api")


def _game(gid: str) -> library.SavedGame:
    g = state().library.get(gid)
    if not g:
        raise HTTPException(404, "game not found")
    return g


def _board(fen: str) -> chess.Board:
    try:
        b = chess.Board(fen)
    except ValueError as e:
        raise HTTPException(400, f"FEN: {e}")
    if not b.is_valid():
        raise HTTPException(400, "this is not a legal chess position")
    return b


# ------------------------------------------------------------------------------- profile
@router.get("/profile")
async def get_profile():
    return state().profiles.get("profile") or library.Profile()


@router.put("/profile")
async def put_profile(p: library.Profile):
    p.id = "profile"
    state().profiles.save(p)
    # games imported before the name was known now find their owner
    names = p.names()
    for g in state().library.all():
        if g.userColor is None:
            color = "white" if g.white.lower() in names else "black" if g.black.lower() in names else None
            if color:
                _set_side(g, color)
    return p


# ------------------------------------------------------------------------------- library
@router.get("/library")
async def list_games():
    st = state()
    return [{**g.summary(), "progress": st.analysis.status(g.id)} for g in st.library.all()]


class ImportIn(BaseModel):
    source: Literal["pgn", "chesscom", "lichess"]
    pgn: str = Field(default="", max_length=5_000_000)
    username: str = ""
    count: int = Field(default=10, ge=1, le=library.MAX_IMPORT)
    color: Optional[Literal["white", "black"]] = None
    analyse: bool = True


def _add(games: list[library.SavedGame], analyse: bool = True) -> list[library.SavedGame]:
    """Save the games that aren't in the library yet, and review them."""
    st = state()
    added = [g for g in games if not st.library.get(g.id)]
    for g in added:
        st.library.save(g)
        if analyse:
            st.analysis.enqueue(g)
    return added


@router.post("/library/import/new")
async def import_new_games():
    """Everything played since the newest imported game, from each site the user has a username for."""
    st = state()
    profile = st.profiles.get("profile") or library.Profile()
    sites = [(s, getattr(profile, s).strip()) for s in ("chesscom", "lichess")]
    sites = [(s, user) for s, user in sites if user]
    if not sites:
        raise HTTPException(400, "add your chess.com or Lichess username first")
    added, skipped, errors, more = [], [], [], False
    for site, user in sites:
        mine = [g.playedAt for g in st.library.all() if g.source == site and user.lower() in (g.white.lower(), g.black.lower())]
        try:
            # the first time there is nothing to continue from, so start with the last few games
            text = await (library.fetch_online(site, user, library.MAX_IMPORT, max(mine)) if mine
                          else library.fetch_online(site, user, 10))
        except library.ImportFailed as e:
            errors.append(str(e))
            continue
        games, bad = await asyncio.to_thread(library.parse_pgn, text, site, profile.names())
        added += _add(games)
        skipped += bad
        more = more or len(games) + len(bad) >= library.MAX_IMPORT
    if errors and len(errors) == len(sites):
        raise HTTPException(400, " ".join(errors))
    return {"added": [g.id for g in added], "skipped": skipped, "errors": errors, "more": more}


@router.post("/library/import")
async def import_games(body: ImportIn):
    st = state()
    profile = st.profiles.get("profile") or library.Profile()
    names = profile.names()
    text = body.pgn
    if body.source != "pgn":
        user = body.username.strip()
        try:
            text = await library.fetch_online(body.source, user, body.count)
        except library.ImportFailed as e:
            raise HTTPException(400, str(e))
        names.add(user.lower())
        if getattr(profile, body.source) != user:
            setattr(profile, body.source, user)
            st.profiles.save(profile)
    games, skipped = await asyncio.to_thread(library.parse_pgn, text, body.source, names,
                                             body.color if body.source == "pgn" else None)
    if not games:
        raise HTTPException(400, skipped[0] if skipped else "no games found")
    added = _add(games, body.analyse)
    return {"added": [g.id for g in added], "duplicates": len(games) - len(added), "skipped": skipped,
            "first": games[0].id}


@router.get("/library/{gid}")
async def get_game(gid: str):
    g = _game(gid)
    st = state()
    items = {i.ply: i.id for i in st.trainer.items.values() if i.gameId == gid}
    return {**g.model_dump(), "outcome": library.outcome(g.result, g.userColor), "progress": st.analysis.status(gid),
            "trainingPlies": sorted(items)}


@router.get("/library/{gid}/pgn", response_class=PlainTextResponse)
async def game_pgn(gid: str):
    return library.to_pgn(_game(gid))


@router.post("/library/{gid}/analyse")
async def analyse(gid: str):
    g = _game(gid)
    state().analysis.enqueue(g, first=True)
    return {"ok": True}


def _set_side(g: library.SavedGame, color: Optional[str]) -> None:
    g.userColor = color
    state().library.save(g)
    state().trainer.sync_game(g)


class SideIn(BaseModel):
    userColor: Optional[Literal["white", "black"]]


@router.patch("/library/{gid}")
async def set_side(gid: str, body: SideIn):
    _set_side(_game(gid), body.userColor)
    return await get_game(gid)


@router.delete("/library/{gid}")
async def delete_game(gid: str):
    _game(gid)
    st = state()
    st.analysis.drop(gid)
    st.library.delete(gid)
    st.tutor.threads.delete(f"game-{gid}")
    st.trainer.remove_game(gid)
    return {"ok": True}


# ------------------------------------------------------------------------------- exploring positions
class PositionIn(BaseModel):
    fen: str
    move: Optional[str] = None


def _position(b: chess.Board) -> dict:
    over = b.is_checkmate() or b.is_stalemate() or b.is_insufficient_material()
    return {"fen": b.fen(), "legal": [] if over else [m.uci() for m in b.legal_moves], "check": b.is_check(),
            "over": over, "checkmate": b.is_checkmate(), "turn": "white" if b.turn else "black"}


def _move(b: chess.Board, uci: Optional[str]) -> chess.Move:
    try:
        mv = chess.Move.from_uci(uci or "")
    except ValueError:
        raise HTTPException(400, "unreadable move")
    if mv not in b.legal_moves:
        raise HTTPException(400, "illegal move")
    return mv


@router.post("/position")
async def position(body: PositionIn):
    """Legal moves of a position, or of the position after ``move``. No engine involved."""
    b = _board(body.fen)
    if body.move is None:
        return _position(b)
    mv = _move(b, body.move)
    san = b.san(mv)
    b.push(mv)
    return {**_position(b), "san": san, "uci": body.move}


@router.post("/position/evaluate")
async def evaluate(body: PositionIn):
    b = _board(body.fen)
    ev = await state().analysis.evaluate(b)
    return {"fen": body.fen, "score": public_score(ev), "best": ev.best, "line": san_line(b, ev.pv, 8), "pv": ev.pv[:8]}


@router.post("/position/judge")
async def judge(body: PositionIn):
    """How good is this move? Classification, explanation and refutation."""
    b = _board(body.fen)
    _move(b, body.move)
    c = await state().analysis.judge_move(b, body.move)
    return {**c, "correct": c["best"] == body.move or c["loss"] < 0.03}


# ------------------------------------------------------------------------------- training
@router.get("/training")
async def training_home():
    st = state()
    by_theme: dict[str, int] = {}
    for i in st.trainer.items.values():
        for t in i.themes[:1]:
            by_theme[t] = by_theme.get(t, 0) + 1
    profile = st.profiles.get("profile") or library.Profile()
    return {"stats": st.trainer.stats(), "dailyGoal": profile.dailyGoal,
            "mistakeThemes": [{"id": t, "name": THEMES.get(t, t), "count": n}
                              for t, n in sorted(by_theme.items(), key=lambda x: -x[1])],
            "tacticThemes": [{"id": k, "name": v} for k, v in training.TACTIC_THEMES.items()],
            "openings": [openings.lesson_public(x) for x in openings.LESSONS],
            "endgames": [d.model_dump() for d in training.DRILLS]}


@router.get("/training/mistakes")
async def mistakes(theme: Optional[str] = None, game: Optional[str] = None):
    out = []
    for i in state().trainer.due(theme, game)[:50]:
        b = chess.Board(i.fen)
        out.append({**i.model_dump(), "legal": [m.uci() for m in b.legal_moves], "check": b.is_check()})
    return out


class ResultIn(BaseModel):
    success: bool


@router.post("/training/mistakes/{iid}/result")
async def mistake_result(iid: str, body: ResultIn):
    if iid not in state().trainer.items:
        raise HTTPException(404, "training position not found")
    return state().trainer.record(iid, body.success)


@router.get("/training/tactic")
async def tactic(theme: str = "mix", difficulty: str = "normal"):
    try:
        return await training.fetch_tactic(theme, difficulty)
    except ValueError as e:
        raise HTTPException(502, str(e))


class LogIn(BaseModel):
    kind: Literal["tactic", "opening", "endgame"]
    theme: str = Field(default="", max_length=60)
    success: bool


@router.post("/training/log")
async def log_activity(body: LogIn):
    state().trainer.log(body.kind, body.theme, body.success)
    return state().trainer.stats()


@router.get("/training/openings/{lid}")
async def opening_lesson(lid: str):
    lesson = next((x for x in openings.LESSONS if x.id == lid), None)
    if not lesson:
        raise HTTPException(404, "lesson not found")
    return openings.lesson_public(lesson, full=True)


@router.get("/insights")
async def get_insights():
    return insights.build(state().library.all())
