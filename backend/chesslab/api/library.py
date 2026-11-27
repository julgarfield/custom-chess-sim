"""Pieces, Betza tools, variants and saved positions."""
from __future__ import annotations

import asyncio
import time
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import betza
from ..fen import parse_square, square_name
from ..models import PieceDef, PieceVisual, SavedPosition, VariantSpec
from ..standard import RESERVED_LETTERS
from ..variants import verify_betza
from .deps import compile_or_422, state

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------------- betza
class AnalyzeRequest(BaseModel):
    betza: str
    width: int = Field(default=8, ge=1, le=15)
    height: int = Field(default=8, ge=1, le=15)
    origin: Optional[str] = None  # e.g. "d4"; default = centre
    occupied: dict[str, Literal["own", "enemy"]] = Field(default_factory=dict)
    color: Literal["white", "black"] = "white"


@router.post("/betza/analyze")
async def analyze(req: AnalyzeRequest):
    try:
        parsed = betza.parse(req.betza)
    except betza.BetzaError as e:
        return {"ok": False, "errors": [str(e)], "position": e.position}
    engine_errors = await asyncio.to_thread(verify_betza, parsed.betza)
    if req.origin:
        f, r = parse_square(req.origin)
    else:
        f, r = req.width // 2 - (1 if req.width % 2 == 0 else 0), req.height // 2 - (1 if req.height % 2 == 0 else 0)
    occ = {}
    for sq, kind in req.occupied.items():
        sf_, sr = parse_square(sq)
        occ[(sr, sf_)] = kind
    dest = betza.destinations(parsed, (r, f), req.width, req.height, occ, req.color)
    # capture reach: squares a lone enemy piece could be captured on (ignores other enemies)
    reach_capture = []
    for rr in range(req.height):
        for ff in range(req.width):
            if (rr, ff) == (r, f) or (rr, ff) in occ:
                continue
            occ2 = dict(occ)
            occ2[(rr, ff)] = "enemy"
            if (rr, ff) in betza.destinations(parsed, (r, f), req.width, req.height, occ2, req.color)["capture"]:
                reach_capture.append(square_name(ff, rr))
    return {
        "ok": not engine_errors,
        "errors": engine_errors,
        "betza": parsed.betza,
        "origin": square_name(f, r),
        "segments": [s.to_dict() for s in parsed.segments],
        "components": betza.decompose(parsed),
        "moves": sorted(square_name(ff, rr) for rr, ff in dest["move"]),
        "captures": sorted(square_name(ff, rr) for rr, ff in dest["capture"]),
        "captureReach": sorted(reach_capture),
        "valueEstimate": betza.engine_value_estimate(parsed),
        "canMove": parsed.can_move(),
        "canCapture": parsed.can_capture(),
        "hasRangeLimit": any(s.kind == "ride" and s.limit > 0 for s in parsed.segments),
    }


class ComposeRequest(BaseModel):
    components: list[dict]


@router.post("/betza/compose")
async def compose(req: ComposeRequest):
    try:
        return {"ok": True, "betza": betza.compose(req.components)}
    except (betza.BetzaError, KeyError, TypeError, ValueError) as e:
        return {"ok": False, "errors": [str(e)]}


# ------------------------------------------------------------------------- pieces
class PieceIn(BaseModel):
    id: Optional[str] = None
    name: str
    letter: str
    betza: str
    description: str = ""
    royal: bool = False
    valueMg: Optional[int] = None
    valueEg: Optional[int] = None
    visual: PieceVisual = Field(default_factory=PieceVisual)


def _validate_piece(p: PieceIn) -> None:
    errs = verify_betza(p.betza.replace(" ", ""))
    if errs:
        raise HTTPException(422, detail={"message": "Invalid movement definition", "errors": errs})
    if p.letter.lower() in RESERVED_LETTERS and not (p.royal and p.letter.lower() == "k"):
        raise HTTPException(422, detail={"message": "Invalid letter", "errors": [
            f"letter '{p.letter}' is reserved for standard pieces (p n b r q k)"]})
    if (p.valueMg is None) != (p.valueEg is None):
        raise HTTPException(422, detail={"message": "Invalid value", "errors": [
            "set both middlegame and endgame values, or neither (engine estimate)"]})


@router.get("/pieces")
async def list_pieces():
    return [p.model_dump() for p in state().stores.pieces.all()]


@router.get("/pieces/{pid}")
async def get_piece(pid: str):
    p = state().stores.pieces.get(pid)
    if not p:
        raise HTTPException(404, "piece not found")
    return p.model_dump()


@router.post("/pieces")
async def create_piece(body: PieceIn):
    await asyncio.to_thread(_validate_piece, body)
    lib = state().stores.pieces
    pid = body.id if body.id and not lib.get(body.id) else lib.new_id(body.name)
    try:
        piece = PieceDef(**{**body.model_dump(), "id": pid, "betza": body.betza.replace(" ", "")})
    except ValueError as e:
        raise HTTPException(422, detail={"message": "Invalid piece", "errors": [str(e)]})
    lib.save(piece)
    return piece.model_dump()


@router.put("/pieces/{pid}")
async def update_piece(pid: str, body: PieceIn):
    lib = state().stores.pieces
    old = lib.get(pid)
    if not old:
        raise HTTPException(404, "piece not found")
    if old.builtin:
        raise HTTPException(400, "standard pieces are read-only; duplicate the piece to customise it")
    await asyncio.to_thread(_validate_piece, body)
    try:
        piece = PieceDef(**{**body.model_dump(), "id": pid, "betza": body.betza.replace(" ", ""),
                            "createdAt": old.createdAt, "updatedAt": time.time()})
    except ValueError as e:
        raise HTTPException(422, detail={"message": "Invalid piece", "errors": [str(e)]})
    lib.save(piece)
    return piece.model_dump()


@router.delete("/pieces/{pid}")
async def delete_piece(pid: str):
    st = state().stores
    used = [v.name for v in st.variants.list() if pid in v.pieces.values()
            or pid in v.rules.promotionWhite or pid in v.rules.promotionBlack]
    try:
        ok = st.pieces.delete(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not ok:
        raise HTTPException(404, "piece not found")
    return {"ok": True, "usedBy": used}


# ------------------------------------------------------------------------- variants
@router.get("/variants")
async def list_variants():
    return [v.model_dump() for v in state().stores.variants.list()]


@router.get("/variants/{vid}")
async def get_variant(vid: str):
    v = state().stores.variants.get(vid)
    if not v:
        raise HTTPException(404, "variant not found")
    return v.model_dump()


@router.post("/variants/compile")
async def compile_variant_endpoint(spec: VariantSpec):
    cv = await asyncio.to_thread(compile_or_422, spec)
    return cv.to_public()


@router.post("/variants")
async def save_variant(spec: VariantSpec):
    await asyncio.to_thread(compile_or_422, spec)  # only valid variants are saved
    repo = state().stores.variants
    if not spec.id or not repo.get(spec.id):
        spec.id = repo.unique_id(spec.name) if not spec.id else spec.id
        spec.createdAt = time.time()
    spec.updatedAt = time.time()
    try:
        repo.save(spec)
    except KeyError:
        spec.id = repo.unique_id(spec.name)
        repo.save(spec)
    return spec.model_dump()


@router.delete("/variants/{vid}")
async def delete_variant(vid: str):
    if not state().stores.variants.delete(vid):
        raise HTTPException(404, "variant not found")
    return {"ok": True}


# ------------------------------------------------------------------------- positions
@router.get("/positions")
async def list_positions():
    return [p.model_dump() for p in state().stores.positions.list()]


@router.post("/positions")
async def save_position(pos: SavedPosition):
    repo = state().stores.positions
    if not pos.id:
        pos.id = repo.unique_id(pos.name)
    repo.save(pos)
    return pos.model_dump()


@router.delete("/positions/{pid}")
async def delete_position(pid: str):
    if not state().stores.positions.delete(pid):
        raise HTTPException(404, "position not found")
    return {"ok": True}
