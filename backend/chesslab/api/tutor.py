"""Endpoints for the AI coach: ChatGPT sign-in, conversations, and noted thinking habits."""
from __future__ import annotations

import json
import logging
from typing import Literal, Optional
from urllib.parse import urlsplit

import chess
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..coach import insights
from ..coach.chatgpt import ChatGPTError
from ..coach.library import GameMove, SavedGame
from ..coach.tutor import MAX_MESSAGE, Topic, Tutor, move_name, weaknesses
from .coach import _board, _game
from .deps import state

log = logging.getLogger("chesslab.tutor")
router = APIRouter(prefix="/api")

STATUS = {"signin": 401, "plan": 403, "limit": 429, "retry": 503}


def tutor() -> Tutor:
    return state().tutor


def _http(e: ChatGPTError) -> HTTPException:
    return HTTPException(STATUS.get(e.code, 502), e.message)


# ------------------------------------------------------------------------------- account
@router.get("/chatgpt")
async def account():
    return tutor().chatgpt.status()


class SignIn(BaseModel):
    returnTo: str = Field(default="/", max_length=500)
    otherAccount: bool = False


@router.post("/chatgpt/signin")
async def sign_in(body: SignIn, request: Request):
    origin = urlsplit(request.headers.get("origin") or str(request.base_url))
    path = body.returnTo if body.returnTo.startswith("/") and not body.returnTo.startswith("//") else "/"
    return {"url": await tutor().chatgpt.begin(f"{origin.scheme}://{origin.netloc}{path}", body.otherAccount)}


@router.post("/chatgpt/cancel")
async def cancel_sign_in():
    await tutor().chatgpt.cancel()
    return tutor().chatgpt.status()


@router.post("/chatgpt/signout")
async def sign_out():
    confirmed = await tutor().chatgpt.sign_out()
    return {**tutor().chatgpt.status(), "confirmed": confirmed}


@router.get("/chatgpt/models")
async def models():
    c = tutor().chatgpt
    try:
        return {"models": await c.models(), "selected": await c.model()}
    except ChatGPTError as e:
        raise _http(e)


class Choice(BaseModel):
    model: Optional[str] = Field(default=None, max_length=100)
    welcomed: Optional[bool] = None


@router.patch("/chatgpt")
async def choose(body: Choice):
    tutor().chatgpt.update(**body.model_dump(exclude_none=True))
    return tutor().chatgpt.status()


# ------------------------------------------------------------------------------- conversations
class About(BaseModel):
    kind: Literal["review", "play", "mistake", "analysis"]
    id: str = Field(default="", max_length=64)  # library game, live game or training position
    ply: int = Field(default=0, ge=0)
    baseFen: Optional[str] = None  # a side line: where it starts and the moves tried
    line: list[str] = Field(default=[], max_length=200)
    revealed: bool = False  # the answer to a training position has been shown or found


def _walk(fen: str, line: list[str]) -> tuple[chess.Board, list[str], Optional[str]]:
    """Play the line; returns the final board, the SANs and the position before the last move."""
    b, sans, before = _board(fen), [], None
    for uci in line:
        try:
            mv = chess.Move.from_uci(uci)
        except ValueError:
            raise HTTPException(400, "unreadable move")
        if mv not in b.legal_moves:
            raise HTTPException(400, "illegal move")
        before = b.fen()
        sans.append(b.san(mv))
        b.push(mv)
    return b, sans, before


def _level(g: SavedGame) -> Optional[int]:
    return {"white": g.whiteElo, "black": g.blackElo}.get(g.userColor or "")


def _at(g: SavedGame, ply: int) -> dict:
    """Topic fields for the position after ``ply`` moves of a game."""
    ply = min(ply, len(g.moves))
    fens = [g.startFen, *(m.fen for m in g.moves)]
    d: dict = {"game": g, "ply": ply, "fen": fens[ply], "about": "the start of the game"}
    if ply:
        mv = g.moves[ply - 1]
        b = chess.Board(fens[ply - 1])
        d |= {"before": fens[ply - 1], "move": mv.uci, "about": move_name(b, chess.Move.from_uci(mv.uci))}
    return d


def _side_line(d: dict, a: About) -> dict:
    if a.baseFen and a.line:
        b, sans, before = _walk(a.baseFen, a.line)
        d |= {"before": before, "move": a.line[-1], "fen": b.fen(), "line": sans,
              "about": f"{sans[-1]}, a move tried on the board"}
    return d


def topic(a: About) -> Topic:
    st = state()
    if a.kind == "review":
        g = _game(a.id)
        d = _side_line(_at(g, a.ply), a)
        mover = None
        if d.get("before"):
            mover = "white" if chess.Board(d["before"]).turn else "black"
        who = f"The user played {g.userColor}." if g.userColor else "It is not known which side the user played."
        whose = ""
        if mover and g.userColor and not a.line:
            whose = " The move under discussion is the user's own." if mover == g.userColor else " The move under discussion is the opponent's."
        return Topic(thread=f"game-{g.id}", level=_level(g), setting=f"The user is reviewing a finished game. {who}{whose}", **d)
    if a.kind == "play":
        live = st.games.games.get(a.id)
        if not live:
            raise HTTPException(404, "game not found")
        if live.variant.key != "chess":
            raise HTTPException(400, "the coach only knows standard chess")
        side = "white" if live.white.kind == "human" else "black"
        bot = live.player("black" if side == "white" else "white").engine.elo
        g = SavedGame(id=f"p{live.id}", source="play", white="User" if side == "white" else "Bot", black="Bot" if side == "white" else "User",
                      result=live.status.result if live.status.over else "*", userColor=side, startFen=live.start_fen,
                      moves=[GameMove(uci=r.uci, san=r.san, fen=r.fen) for r in live.records])
        setting = f"The user is playing {side} against a bot rated {'about ' + str(bot) if bot else 'at full strength'}."
        if live.status.over:
            setting += " The game has just finished."
        else:
            setting += (" The game is still going. Help them think instead of thinking for them: point at what to look at, ask"
                        " questions, and discuss moves already played freely. Don't name the best move in the current position"
                        " unless they ask for it outright.")
        # The saved copy of this game gets the same conversation, so it carries on in the review.
        return Topic(thread=f"game-{g.id}", setting=setting, **_at(g, a.ply))
    if a.kind == "mistake":
        item = st.trainer.items.get(a.id)
        if not item:
            raise HTTPException(404, "training position not found")
        b = _board(item.fen)
        setting = (f"The user is retrying a position from their game {item.gameTitle}, where they played {item.playedSan}."
                   f" The engine's answer is {item.bestSan}.")
        if not a.revealed:
            setting += (" They have NOT found the answer yet. Don't reveal the move, or the piece that moves, unless they ask for the"
                        " answer outright. Guide them with questions and hints.")
        d = {"fen": item.fen, "before": item.fen, "move": item.played, "ply": item.ply + 1,
             "about": f"{move_name(b, chess.Move.from_uci(item.played))} from your game"}
        if a.line:
            _, sans, _ = _walk(item.fen, a.line[:1])
            d |= {"move": a.line[0], "about": f"{sans[0]}, your new try"}
            setting += f" They have just tried {sans[0]}."
        return Topic(thread=f"mistake-{item.id}", setting=setting, game=st.library.get(item.gameId), **d)
    d = {"fen": _board(a.baseFen or chess.STARTING_FEN).fen(), "about": "the position on the board"}
    return Topic(thread="analysis", setting="The user is exploring a position on the analysis board, moving both sides.", **_side_line(d, a))


class Question(BaseModel):
    about: About
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)


@router.post("/tutor/thread")
async def thread(a: About):
    """The conversation so far about this game or position."""
    t = topic(a)
    return {"id": t.thread, "about": t.about, "messages": tutor().thread(t.thread).messages}


@router.post("/tutor/clear")
async def clear(a: About):
    tutor().threads.delete(topic(a).thread)
    return {"ok": True}


@router.post("/tutor/ask")
async def ask(q: Question):
    if not q.message.strip():
        raise HTTPException(400, "write a message first")
    t = topic(q.about)
    known = weaknesses(insights.build(state().library.all()))

    async def events():
        try:
            async for ev in tutor().ask(t, q.message.strip(), known):
                yield f"data: {json.dumps(ev)}\n\n"
        except ChatGPTError as e:
            yield f"data: {json.dumps({'type': 'error', 'code': e.code, 'text': e.message})}\n\n"
        except Exception:
            log.exception("the coach could not answer")
            yield f"data: {json.dumps({'type': 'error', 'code': 'error', 'text': 'Something went wrong while answering. Try again.'})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/tutor/habits")
async def habits():
    return tutor().habits[::-1]


@router.delete("/tutor/habits/{hid}")
async def forget(hid: str):
    tutor().forget_habit(hid)
    return tutor().habits[::-1]
