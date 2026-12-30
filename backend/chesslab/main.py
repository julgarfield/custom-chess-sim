"""FastAPI application factory. Run with: uvicorn chesslab.main:app --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import coach, library, play
from .api.deps import AppState, set_state
from .coach.analysis import AnalysisService
from .coach.library import GameLibrary, Profile
from .coach.training import Trainer
from .experiments.runner import ExperimentManager
from .games import GameManager
from .storage import JsonRepo, Stores, seed_examples

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config.ensure_dirs()
        stores = Stores()
        seed_examples(stores)
        games = GameLibrary(config.DATA_DIR / "games")
        trainer = Trainer(config.DATA_DIR / "training")
        st = AppState(stores=stores, games=GameManager(),
                      experiments=ExperimentManager(stores.experiments_dir, stores.pieces.get),
                      library=games, trainer=trainer, analysis=AnalysisService(games, trainer.sync_game),
                      profiles=JsonRepo(config.DATA_DIR / "profile", Profile))
        set_state(st)
        st.analysis.resume()
        yield
        await st.analysis.shutdown()
        await st.games.shutdown()
        await st.experiments.shutdown()

    app = FastAPI(title="Tempo", version="0.2.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(coach.router)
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
