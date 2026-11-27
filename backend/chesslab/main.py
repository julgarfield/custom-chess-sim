"""FastAPI application factory. Run with: uvicorn chesslab.main:app --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import library, play
from .api.deps import AppState, set_state
from .experiments.runner import ExperimentManager
from .games import GameManager
from .storage import Stores, seed_examples

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config.ensure_dirs()
        stores = Stores()
        seed_examples(stores)
        st = AppState(stores=stores, games=GameManager(),
                      experiments=ExperimentManager(stores.experiments_dir, stores.pieces.get))
        set_state(st)
        yield
        await st.games.shutdown()
        await st.experiments.shutdown()

    app = FastAPI(title="Custom Chess Sandbox", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(library.router)
    app.include_router(play.router)

    if config.FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            f = config.FRONTEND_DIST / path
            if path and f.is_file() and config.FRONTEND_DIST in f.resolve().parents:
                return FileResponse(f)
            return FileResponse(config.FRONTEND_DIST / "index.html")

    return app


app = create_app()
