"""Game and experiment endpoints (REST + WebSocket push for live games)."""
from __future__ import annotations

import asyncio
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .. import config, rules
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


@router.post("/games/{gid}/{action}")
async def action(gid: str, action: Literal["undo", "redo", "restart", "stop", "force"]):
    gm = state().games
    fn = {"undo": gm.undo, "redo": gm.redo, "restart": gm.restart, "stop": gm.stop_engine,
          "force": gm.force_engine_move}[action]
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
