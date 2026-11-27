"""Pydantic models shared by the API, storage and engine layers."""
from __future__ import annotations

import re
import time
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class PieceVisual(BaseModel):
    """How a piece is drawn. ``glyph`` reuses a standard piece shape (optionally with a
    badge), ``letter`` draws text in a disc, ``image`` uses an uploaded SVG/PNG data URL."""

    kind: Literal["glyph", "letter", "image"] = "letter"
    base: Optional[str] = None  # standard glyph role: p n b r q k
    text: Optional[str] = None  # letter text or badge text (<= 3 chars)
    image: Optional[str] = None  # data URL for white (or both) pieces
    imageBlack: Optional[str] = None  # optional separate data URL for black
    color: Optional[str] = None  # accent colour, e.g. #4f9dff

    @field_validator("text")
    @classmethod
    def _short_text(cls, v):
        if v is not None and len(v) > 3:
            raise ValueError("visual text must be at most 3 characters")
        return v

    @field_validator("image", "imageBlack")
    @classmethod
    def _image(cls, v):
        if v is None:
            return v
        if not v.startswith(("data:image/svg+xml", "data:image/png", "data:image/webp", "data:image/jpeg")):
            raise ValueError("image must be a data: URL (svg, png, webp or jpeg)")
        if len(v) > 400_000:
            raise ValueError("image is too large (max ~300 KB)")
        return v


class PieceDef(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=60)
    letter: str = Field(description="Preferred FEN letter (a-z). Reassigned per variant on conflicts.")
    betza: str
    description: str = ""
    builtin: bool = False
    fsfName: Optional[str] = None  # built-in Fairy-Stockfish piece name (standard pieces only)
    previewBetza: Optional[str] = None  # betza used for previews when 'betza' has engine-only parts
    royal: bool = False
    valueMg: Optional[int] = Field(default=None, ge=1, le=20000)
    valueEg: Optional[int] = Field(default=None, ge=1, le=20000)
    visual: PieceVisual = Field(default_factory=PieceVisual)
    createdAt: float = Field(default_factory=time.time)
    updatedAt: float = Field(default_factory=time.time)

    @field_validator("id")
    @classmethod
    def _id(cls, v):
        if not ID_RE.match(v):
            raise ValueError("id must be lowercase letters, digits, '-' or '_' (max 64 chars)")
        return v

    @field_validator("letter")
    @classmethod
    def _letter(cls, v):
        v = v.lower()
        if not re.fullmatch(r"[a-z]", v):
            raise ValueError("letter must be a single letter a-z")
        return v


class VariantRules(BaseModel):
    castling: bool = True
    doubleStep: bool = True
    enPassant: bool = True
    promotionWhite: list[str] = Field(default_factory=lambda: ["queen", "rook", "bishop", "knight"])
    promotionBlack: list[str] = Field(default_factory=lambda: ["queen", "rook", "bishop", "knight"])
    promotionRankWhite: Optional[int] = None  # 1-based rank; default = last rank
    promotionRankBlack: Optional[int] = None  # default = first rank
    nMoveRule: int = Field(default=50, ge=0, le=1000)
    nFoldRule: int = Field(default=3, ge=2, le=10)
    stalemate: Literal["draw", "loss", "win"] = "draw"  # result for the stalemated side
    mustCapture: bool = False


class VariantSpec(BaseModel):
    """A playable configuration: board, armies (FEN + letter mapping) and rules."""

    id: Optional[str] = None
    name: str = "Untitled variant"
    description: str = ""
    width: int = 8
    height: int = 8
    fen: str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    pieces: dict[str, str] = Field(
        default_factory=lambda: {"p": "pawn", "n": "knight", "b": "bishop", "r": "rook", "q": "queen", "k": "king"},
        description="FEN letter -> piece id (same piece type for both colours)")
    rules: VariantRules = Field(default_factory=VariantRules)
    createdAt: float = Field(default_factory=time.time)
    updatedAt: float = Field(default_factory=time.time)


class SavedPosition(BaseModel):
    id: Optional[str] = None
    name: str = "Untitled position"
    width: int = 8
    height: int = 8
    fen: str
    pieces: dict[str, str]
    createdAt: float = Field(default_factory=time.time)


class EngineSettings(BaseModel):
    """Search limits and strength for one engine player."""

    skill: int = Field(default=20, ge=-20, le=20, description="Fairy-Stockfish 'Skill Level'")
    elo: Optional[int] = Field(default=None, ge=500, le=2850, description="UCI_Elo; overrides skill when set")
    movetimeMs: int = Field(default=1000, ge=10, le=600_000)
    depth: Optional[int] = Field(default=None, ge=1, le=99)
    nodes: Optional[int] = Field(default=None, ge=1)
    threads: int = Field(default=1, ge=1, le=64)
    hashMb: int = Field(default=64, ge=1, le=4096)


PlayerKind = Literal["human", "engine"]
