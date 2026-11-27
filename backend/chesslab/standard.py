"""The six orthodox chess pieces, exposed as ordinary library entries.

They are not special-cased anywhere else: the variant compiler maps them to the
engine's built-in piece types via ``fsfName``; everything else treats them like any
other piece in the library.
"""
from __future__ import annotations

from .models import PieceDef, PieceVisual

STANDARD_LETTERS = {"pawn": "p", "knight": "n", "bishop": "b", "rook": "r", "queen": "q", "king": "k"}
RESERVED_LETTERS = set(STANDARD_LETTERS.values())

STANDARD_PIECES: list[PieceDef] = [
    PieceDef(id="pawn", name="Pawn", letter="p", betza="fmWfceF", previewBetza="fmWfcF", fsfName="pawn",
             builtin=True, description="Moves one square forward (two from its start rank), captures diagonally "
             "forward, promotes, captures en passant.", visual=PieceVisual(kind="glyph", base="p"),
             createdAt=0, updatedAt=0),
    PieceDef(id="knight", name="Knight", letter="n", betza="N", fsfName="knight", builtin=True,
             description="Leaps (2,1).", visual=PieceVisual(kind="glyph", base="n"), createdAt=0, updatedAt=0),
    PieceDef(id="bishop", name="Bishop", letter="b", betza="B", fsfName="bishop", builtin=True,
             description="Slides diagonally.", visual=PieceVisual(kind="glyph", base="b"), createdAt=0, updatedAt=0),
    PieceDef(id="rook", name="Rook", letter="r", betza="R", fsfName="rook", builtin=True,
             description="Slides orthogonally; castles.", visual=PieceVisual(kind="glyph", base="r"),
             createdAt=0, updatedAt=0),
    PieceDef(id="queen", name="Queen", letter="q", betza="Q", fsfName="queen", builtin=True,
             description="Slides in all eight directions.", visual=PieceVisual(kind="glyph", base="q"),
             createdAt=0, updatedAt=0),
    PieceDef(id="king", name="King", letter="k", betza="K", fsfName="king", builtin=True, royal=True,
             description="Royal piece: one step in any direction; castles.", visual=PieceVisual(kind="glyph", base="k"),
             createdAt=0, updatedAt=0),
]
STANDARD_BY_ID = {p.id: p for p in STANDARD_PIECES}

STANDARD_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
