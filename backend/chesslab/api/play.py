"""Game and experiment endpoints (REST + WebSocket push for live games)."""
from __future__ import annotations

import asyncio
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .. import config, rules
from ..coach.library import GameMove, Profile, SavedGame
from ..coach.openings import detect
from ..engine.uci import UciEngine
from ..experiments.runner import ExperimentConfig, to_csv
from ..games import PlayerConfig, pgn
from ..models import VariantSpec
from ..variants import VariantError
from .deps import compile_or_422, state

router = APIRouter(prefix="/api")


@router.get("/health")
async def health():
    path = config.engine_path()
    engine = {"path": path, "ok": False, "name": None, "error": None}
    if path:
        e = UciEngine(path)
        try:
            await e.start()
            engine["ok"] = True
            engine["name"] = e.id_name
        except Exception as ex:
            engine["error"] = str(ex)
        finally:
            await e.quit()
    else:
        engine["error"] = "Fairy-Stockfish not found. Run scripts/setup_engine.sh (or install it and set FSF_PATH)."
    return {"engine": engine, "pyffish": rules.version(), "dataDir": str(config.DATA_DIR),
            "nnueForStandardChess": bool(config.STANDARD_EVALFILE)}


# ------------------------------------------------------------------------- games
class NewGame(BaseModel):
    variant: Optional[VariantSpec] = None
    variantId: Optional[str] = None
    fen: Optional[str] = None
    white: PlayerConfig = PlayerConfig()
    black: PlayerConfig = PlayerConfig(kind="engine")
    analysis: bool = True
    review: bool = False


def _game(gid: str):
    try:
        return state().games.get(gid)
    except KeyError:
        raise HTTPException(404, "game not found (the server may have restarted)")


async def _guard(coro):
    try:
        g = await coro
    except KeyError:
        raise HTTPException(404, "game not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return g.to_dict()


@router.post("/games")
async def new_game(body: NewGame):
    spec = body.variant
    if body.variantId:
        spec = state().stores.variants.get(body.variantId)
        if not spec:
            raise HTTPException(404, "variant not found")
    spec = spec or VariantSpec(name="Standard chess")
    cv = await asyncio.to_thread(compile_or_422, spec)
    try:
        g = await state().games.create(cv, body.white, body.black, body.fen or None, body.analysis, body.review)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return g.to_dict()


@router.get("/games/{gid}")
async def get_game(gid: str):
    return _game(gid).to_dict()


class MoveIn(BaseModel):
    uci: str


@router.post("/games/{gid}/move")
async def move(gid: str, body: MoveIn):
    return await _guard(state().games.move(gid, body.uci))


class SaveIn(BaseModel):
    opponent: str = Field(default="Computer", max_length=60)


@router.post("/games/{gid}/save")
async def save_to_library(gid: str, body: SaveIn):
    """Copy a standard-chess game into the review library and analyse it. Saving again updates it."""
    g = _game(gid)
    st = state()
    if g.variant.key != "chess":
        raise HTTPException(400, "only standard chess games can be reviewed")
    if not g.records:
        raise HTTPException(400, "play at least one move first")
    me = (st.profiles.get("profile") or Profile()).name or "You"
    names = {c: me if g.player(c).kind == "human" else body.opponent for c in ("white", "black")}
    humans = [c for c in names if g.player(c).kind == "human"]
    uci = [r.uci for r in g.records]
    old = st.library.get(f"p{g.id}")
    if old and [m.uci for m in old.moves] == uci and old.result == g.status.result:
        return {"id": old.id}
    if old:
        st.analysis.drop(old.id)
        st.trainer.remove_game(old.id)
    elos = {c: g.player(c).engine.elo if g.player(c).kind == "engine" else None for c in names}
    saved = SavedGame(id=f"p{g.id}", source="play", white=names["white"], black=names["black"],
                      whiteElo=elos["white"], blackElo=elos["black"], result=g.status.result, reason=g.status.reason,
                      playedAt=g.created, userColor=humans[0] if len(humans) == 1 else None, startFen=g.start_fen,
                      moves=[GameMove(uci=r.uci, san=r.san, fen=r.fen) for r in g.records],
                      opening=detect(g.start_fen, uci))
    st.library.save(saved)
    st.analysis.enqueue(saved, first=True)
    return {"id": saved.id}


@router.post("/games/{gid}/{action}")
async def action(gid: str, action: Literal["undo", "redo", "restart", "stop", "force", "resign"]):
    gm = state().games
    fn = {"undo": gm.undo, "redo": gm.redo, "restart": gm.restart, "stop": gm.stop_engine,
          "force": gm.force_engine_move, "resign": gm.resign}[action]
    return await _guard(fn(gid))


class GamePatch(BaseModel):
    white: Optional[PlayerConfig] = None
    black: Optional[PlayerConfig] = None
    paused: Optional[bool] = None
    analysis: Optional[bool] = None
    review: Optional[bool] = None


@router.patch("/games/{gid}")
async def patch_game(gid: str, body: GamePatch):
    return await _guard(state().games.update(gid, body.white, body.black, body.paused, body.analysis, body.review))


@router.get("/games/{gid}/pgn", response_class=PlainTextResponse)
async def game_pgn(gid: str):
    return pgn(_game(gid))


@router.websocket("/games/{gid}/ws")
async def game_ws(ws: WebSocket, gid: str):
    await ws.accept()
    try:
        g = state().games.get(gid)
    except KeyError:
        await ws.send_json({"type": "error", "message": "game not found"})
        await ws.close()
        return
    q: asyncio.Queue = asyncio.Queue()
    g.listeners.add(q)
    try:
        await ws.send_json({"type": "state", "game": g.to_dict()})
        receiver = asyncio.create_task(ws.receive_text())
        while True:
            getter = asyncio.create_task(q.get())
            done, _ = await asyncio.wait({getter, receiver}, return_when=asyncio.FIRST_COMPLETED)
            if receiver in done:
                getter.cancel()
                receiver.result()  # raises on disconnect
                receiver = asyncio.create_task(ws.receive_text())
                continue
            await ws.send_json(getter.result())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        g.listeners.discard(q)


# ------------------------------------------------------------------------- experiments
@router.get("/experiments")
async def list_experiments():
    return state().experiments.list()


@router.post("/experiments")
async def start_experiment(cfg: ExperimentConfig):
    try:
        job = await state().experiments.start(cfg)
    except VariantError as e:
        raise HTTPException(422, detail={"message": "Invalid experiment setup", "errors": e.errors})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return job.public()


@router.get("/experiments/{jid}")
async def get_experiment(jid: str, games: bool = False):
    try:
        return state().experiments.get(jid).public(include_games=games)
    except KeyError:
        raise HTTPException(404, "experiment not found")


@router.post("/experiments/{jid}/cancel")
async def cancel_experiment(jid: str):
    try:
        return (await state().experiments.cancel(jid)).public()
    except KeyError:
        raise HTTPException(404, "experiment not found")


@router.delete("/experiments/{jid}")
async def delete_experiment(jid: str):
    try:
        state().experiments.delete(jid)
    except KeyError:
        raise HTTPException(404, "experiment not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.get("/experiments/{jid}/csv", response_class=PlainTextResponse)
async def experiment_csv(jid: str, kind: Literal["games", "summary"] = "summary"):
    try:
        job = state().experiments.get(jid)
    except KeyError:
        raise HTTPException(404, "experiment not found")
    name = f"{job.data['name'].replace(' ', '_')}_{kind}.csv"
    return PlainTextResponse(to_csv(job, kind), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
