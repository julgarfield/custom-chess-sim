"""Shared application state for the API routers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException

from ..coach.analysis import AnalysisService
from ..coach.library import GameLibrary
from ..coach.training import Trainer
from ..coach.tutor import Tutor
from ..experiments.runner import ExperimentManager
from ..games import GameManager
from ..models import VariantSpec
from ..storage import JsonRepo, Stores
from ..variants import CompiledVariant, VariantError, compile_variant


@dataclass
class AppState:
    stores: Stores
    games: GameManager
    experiments: ExperimentManager
    library: GameLibrary
    trainer: Trainer
    analysis: AnalysisService
    profiles: JsonRepo
    tutor: Tutor


_state: Optional[AppState] = None


def set_state(s: AppState) -> None:
    global _state
    _state = s


def state() -> AppState:
    assert _state is not None, "app not initialised"
    return _state


def compile_or_422(spec: VariantSpec) -> CompiledVariant:
    try:
        return compile_variant(spec, state().stores.pieces.get)
    except VariantError as e:
        raise HTTPException(status_code=422, detail={"message": "Invalid variant", "errors": e.errors})
