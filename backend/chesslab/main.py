"""FastAPI application factory. Run with: uvicorn chesslab.main:app --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, config
from .api import app as app_api
from .api import coach, library, play, tutor
from .api.deps import AppState, set_state
from .coach.analysis import AnalysisService
from .coach.chatgpt import ChatGPT
from .coach.library import GameLibrary, Profile
from .coach.training import Trainer
from .coach.tutor import Tutor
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
        analysis = AnalysisService(games, trainer.sync_game)
        chatgpt = ChatGPT(config.private_dir(), **config.fake_openai())
        st = AppState(stores=stores, games=GameManager(),
                      experiments=ExperimentManager(stores.experiments_dir, stores.pieces.get),
                      library=games, trainer=trainer, analysis=analysis,
                      profiles=JsonRepo(config.DATA_DIR / "profile", Profile),
                      tutor=Tutor(config.DATA_DIR / "coach", chatgpt, analysis))
        set_state(st)
        st.analysis.resume()
        yield
        await chatgpt.cancel()
        await st.analysis.shutdown()
        await st.games.shutdown()
        await st.experiments.shutdown()

    app = FastAPI(title="Tempo", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    app.middleware("http")(app_api.only_from_this_computer)
    app.include_router(app_api.router)
    app.include_router(tutor.router)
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
