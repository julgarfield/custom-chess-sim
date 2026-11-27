"""Strict Betza notation support for the subset understood by Fairy-Stockfish.

Fairy-Stockfish's own parser silently ignores anything it does not understand
(e.g. ``CC`` becomes a plain camel, ``xyz`` becomes a piece with no moves).
This module re-implements the engine's interpretation *exactly* for the
supported subset and rejects everything else with a human readable
explanation, so the application never silently approximates a piece.

Coordinates: a vector is ``(d_rank, d_file)`` from White's point of view,
positive rank = forward (north), positive file = right (east).

Capabilities (mirrors Fairy-Stockfish's ``piece.cpp`` / ``bitboard.cpp``):
  * leaper atoms  W F D N A H C(L) Z(J) G K
  * riders along W, F and N lines (R, B, Q, WW, FF, NN, K2, R3, N4 ...)
  * hoppers (cannon ``p``) and grasshoppers (``g``) along R/B/Q lines
  * lame leapers ``n`` for N, A, Z(J) and D
  * modalities ``m`` (move only) and ``c`` (capture only)
  * directional modifiers f b v s l r h and their two-letter combinations
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Iterable, Literal

Vector = tuple[int, int]
Kind = Literal["leap", "ride", "hop", "grasshop", "lame"]
Modality = Literal["move", "capture"]

LEAPER_ATOMS: dict[str, list[Vector]] = {
    "W": [(1, 0)],
    "F": [(1, 1)],
    "D": [(2, 0)],
    "N": [(2, 1)],
    "A": [(2, 2)],
    "H": [(3, 0)],
    "L": [(3, 1)],
    "C": [(3, 1)],
    "J": [(3, 2)],
    "Z": [(3, 2)],
    "G": [(3, 3)],
    "K": [(1, 0), (1, 1)],
}
RIDER_ATOMS: dict[str, list[Vector]] = {
    "R": [(1, 0)],
    "B": [(1, 1)],
    "Q": [(1, 0), (1, 1)],
}
ATOM_NAMES = {
    "W": "wazir (1,0)", "F": "ferz (1,1)", "D": "dabbaba (2,0)", "N": "knight (2,1)",
    "A": "alfil (2,2)", "H": "threeleaper (3,0)", "L": "camel (3,1)", "C": "camel (3,1)",
    "J": "zebra (3,2)", "Z": "zebra (3,2)", "G": "tripper (3,3)", "K": "king (W+F)",
    "R": "rook", "B": "bishop", "Q": "queen",
}
VERTICALS = "fbvh"
HORIZONTALS = "rlsh"
DIRECTION_CHARS = set(VERTICALS + HORIZONTALS)

# Base vectors whose lines Fairy-Stockfish can *ride* along.
RIDEABLE_BASES = {(1, 0), (1, 1), (2, 1)}
HOPPER_ATOMS = {"R", "B", "Q"}
LAME_ATOMS = {"N", "A", "Z", "J", "D"}

UNSUPPORTED_MODIFIERS = {
    "i": "initial-move-only modifier 'i' is not supported for custom pieces in this app "
         "(Fairy-Stockfish only links it to pawn double-step regions)",
    "e": "en-passant modifier 'e' is not supported: only the pawn type can capture en passant",
    "j": "jumping-capture modifier 'j' is not supported by Fairy-Stockfish",
    "o": "cylinder (board wrap) modifier 'o' is not supported by Fairy-Stockfish",
    "a": "multi-leg modifier 'a' is not supported by Fairy-Stockfish",
    "x": "modifier 'x' is not supported by Fairy-Stockfish",
    "y": "modifier 'y' is not supported by Fairy-Stockfish",
    "z": "zig-zag modifier 'z' is not supported by Fairy-Stockfish",
    "d": "friendly-capture modifier 'd' is not supported by Fairy-Stockfish",
    "u": "unload modifier 'u' is not supported by Fairy-Stockfish",
    "t": "modifier 't' is not supported by Fairy-Stockfish",
    "k": "modifier 'k' is not supported by Fairy-Stockfish",
    "q": "circular-rider modifier 'q' is not supported by Fairy-Stockfish",
    "w": "modifier 'w' is not supported by Fairy-Stockfish",
}


class BetzaError(ValueError):
    def __init__(self, message: str, position: int | None = None):
        super().__init__(message)
        self.position = position


@dataclass
class Segment:
    """One ``modifiers + atom [+ range]`` component of a Betza string."""

    text: str
    atom: str
    kind: Kind
    modalities: tuple[Modality, ...]
    directions: tuple[str, ...]  # two-letter direction codes as Fairy-Stockfish stores them
    limit: int  # 0 = unlimited (riders/cannons), 1 = grasshopper, -1 = lame leaper
    vectors: tuple[Vector, ...]

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "atom": self.atom,
            "atomName": ATOM_NAMES.get(self.atom, self.atom),
            "kind": self.kind,
            "modalities": list(self.modalities),
            "directions": list(self.directions),
            "range": None if self.kind != "ride" or self.limit == 0 else self.limit,
            "vectors": [list(v) for v in self.vectors],
        }


@dataclass
class ParsedPiece:
    betza: str
    segments: list[Segment] = field(default_factory=list)
    # modality -> {vector: limit}, split per movement table like the engine does
    steps: dict[str, dict[Vector, int]] = field(default_factory=lambda: {"move": {}, "capture": {}})
    sliders: dict[str, dict[Vector, int]] = field(default_factory=lambda: {"move": {}, "capture": {}})
    hoppers: dict[str, dict[Vector, int]] = field(default_factory=lambda: {"move": {}, "capture": {}})

    @property
    def is_empty(self) -> bool:
        return not any(self.steps[m] or self.sliders[m] or self.hoppers[m] for m in ("move", "capture"))

    def can_capture(self) -> bool:
        return bool(self.steps["capture"] or self.sliders["capture"] or self.hoppers["capture"])

    def can_move(self) -> bool:
        return bool(self.steps["move"] or self.sliders["move"] or self.hoppers["move"])


def _split_dirs(dirs: list[str], atoms: list[Vector], atom: Vector) -> list[str]:
    """Fairy-Stockfish splits e.g. ``fs`` into ``ff`` + ``ss`` for single orthogonal atoms."""
    out: list[str] = []
    for s in dirs:
        if len(atoms) == 1 and atom[1] == 0 and s[0] != s[1]:
            out.append(s[0] * 2)
            out.append(s[1] * 2)
        else:
            out.append(s)
    return out


# The 8 symmetric images of an atom (a, b) and the direction codes that select each,
# copied line by line from Fairy-Stockfish's from_betza().
_IMAGE_RULES: list[tuple[callable, tuple[str, ...]]] = [
    (lambda a, b: (a, b), ("ff", "vv", "rf", "rv", "fh", "rh", "hr")),
    (lambda a, b: (-a, -b), ("bb", "vv", "lb", "lv", "bh", "lh", "hr")),
    (lambda a, b: (-b, a), ("rr", "ss", "br", "bs", "bh", "rh", "hr")),
    (lambda a, b: (b, -a), ("ll", "ss", "fl", "fs", "fh", "lh", "hr")),
    (lambda a, b: (b, a), ("rr", "ss", "fr", "fs", "fh", "rh", "hl")),
    (lambda a, b: (-b, -a), ("ll", "ss", "bl", "bs", "bh", "lh", "hl")),
    (lambda a, b: (-a, b), ("bb", "vv", "rb", "rv", "bh", "rh", "hl")),
    (lambda a, b: (a, -b), ("ff", "vv", "lf", "lv", "fh", "lh", "hl")),
]


def atom_vectors(atom: Vector, directions: Iterable[str]) -> list[Vector]:
    dirs = list(directions)
    a, b = atom
    out: list[Vector] = []
    for fn, codes in _IMAGE_RULES:
        if not dirs or any(d in codes for d in dirs):
            v = fn(a, b)
            if v not in out:
                out.append(v)
    return out


def _explain_unknown(c: str) -> str:
    if c in UNSUPPORTED_MODIFIERS:
        return UNSUPPORTED_MODIFIERS[c]
    if c.isupper():
        return f"unknown or unsupported atom '{c}' (supported: {' '.join(sorted(set(LEAPER_ATOMS) | set(RIDER_ATOMS)))})"
    if c.isdigit():
        return f"unexpected digit '{c}': a range digit must directly follow an atom (e.g. R3)"
    if c in "()[]{}<>-.,;:'\"/":
        return f"character '{c}' (compound/bracket Betza syntax) is not supported by Fairy-Stockfish"
    return f"unknown modifier '{c}'"


def parse(betza: str) -> ParsedPiece:
    """Parse and validate a Betza string. Raises :class:`BetzaError` on anything unsupported."""
    text = betza.replace(" ", "")
    if not text:
        raise BetzaError("Betza string is empty: the piece would have no moves")
    piece = ParsedPiece(betza=text)

    modalities: list[Modality] = []
    hopper = grasshopper = lame = False
    prelim: list[str] = []
    seg_start = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c in ("m", "c"):
            modalities.append("capture" if c == "c" else "move")
        elif c in ("p", "g"):
            if hopper:
                raise BetzaError(f"duplicate hopper modifier at position {i + 1}", i)
            hopper = True
            grasshopper = c == "g"
        elif c == "n":
            lame = True
        elif c in DIRECTION_CHARS:
            if i + 1 < len(text):
                c2 = text[i + 1]
                if c2 == c or (c in VERTICALS and c2 in HORIZONTALS) or (c in HORIZONTALS and c2 in VERTICALS):
                    prelim.append(c + c2)
                    i += 2
                    continue
            prelim.append(c * 2)
        elif c in LEAPER_ATOMS or c in RIDER_ATOMS:
            atoms = RIDER_ATOMS.get(c) or LEAPER_ATOMS[c]
            rider = c in RIDER_ATOMS
            limit = 0
            consumed = 1
            if i + 1 < len(text) and (text[i + 1].isdigit() or text[i + 1] == c):
                rider = True
                if text[i + 1].isdigit():
                    limit = int(text[i + 1])
                    if limit == 0:
                        raise BetzaError(f"range 0 is not allowed at position {i + 2}; omit the digit for unlimited range", i + 1)
                    if i + 2 < len(text) and text[i + 2].isdigit():
                        raise BetzaError("ranges above 9 are not supported (Fairy-Stockfish reads a single digit)", i + 2)
                consumed = 2
            seg_text = text[seg_start : i + consumed]

            # ---- strict capability checks -------------------------------------------------
            if hopper:
                if c not in HOPPER_ATOMS:
                    raise BetzaError(
                        f"'{seg_text}': hoppers/grasshoppers are only supported along rook/bishop/queen lines (pR, pB, pQ, gR, gB, gQ)", i)
                if consumed == 2 and limit:
                    raise BetzaError(f"'{seg_text}': limited-range hoppers are not supported by Fairy-Stockfish", i)
                if lame:
                    raise BetzaError(f"'{seg_text}': a piece cannot be both lame and a hopper", i)
                kind: Kind = "grasshop" if grasshopper else "hop"
                limit = 1 if grasshopper else 0
            elif rider:
                bases = {tuple(sorted((abs(x), abs(y)), reverse=True)) for x, y in atoms}
                if not bases <= RIDEABLE_BASES:
                    raise BetzaError(
                        f"'{seg_text}': only wazir/rook, ferz/bishop and knight lines can ride in Fairy-Stockfish "
                        f"({ATOM_NAMES.get(c, c)} riders are not supported)", i)
                if lame:
                    raise BetzaError(f"'{seg_text}': lame riders are not supported (only lame leapers nN, nA, nZ, nD)", i)
                kind = "ride"
            elif lame:
                if c not in LAME_ATOMS:
                    raise BetzaError(f"'{seg_text}': lame leapers are only supported for N, A, Z and D atoms", i)
                kind = "lame"
                limit = -1
            else:
                kind = "leap"

            mods = tuple(dict.fromkeys(modalities)) or ("move", "capture")
            all_vectors: list[Vector] = []
            for atom in atoms:
                dirs = _split_dirs(prelim, atoms, atom)
                vecs = atom_vectors(atom, dirs)
                for v in vecs:
                    if v not in all_vectors:
                        all_vectors.append(v)
                table = piece.hoppers if kind in ("hop", "grasshop") else piece.sliders if kind == "ride" else piece.steps
                for m in mods:
                    for v in vecs:
                        table[m][v] = limit
            if not all_vectors:
                raise BetzaError(f"'{seg_text}': direction modifiers select no moves", i)
            piece.segments.append(
                Segment(text=seg_text, atom=c, kind=kind, modalities=mods, directions=tuple(prelim),
                        limit=limit, vectors=tuple(all_vectors)))
            modalities, prelim = [], []
            hopper = grasshopper = lame = False
            i += consumed
            seg_start = i
            continue
        else:
            raise BetzaError(f"Position {i + 1}: {_explain_unknown(c)}", i)
        i += 1

    if seg_start < len(text):
        raise BetzaError(f"trailing modifiers '{text[seg_start:]}' are not followed by an atom", seg_start)
    if piece.is_empty:
        raise BetzaError("piece has no moves")
    return piece


# --------------------------------------------------------------------------------------
# Move emulation (used for previews and for cross-checking against the engine)
# --------------------------------------------------------------------------------------

def _lame_path(frm: Vector, d: Vector) -> list[Vector]:
    """Intermediate squares of a lame leap, exactly as Fairy-Stockfish computes them."""
    r, f = frm
    tr, tf = r + d[0], f + d[1]
    dr = 1 if d[0] > 0 else -1
    df = 1 if d[1] > 0 else -1
    path = []
    while (r, f) != (tr, tf):
        diff = abs(tf - f) - abs(tr - r)
        if diff > 0:
            f += df
        elif diff < 0:
            r += dr
        else:
            r += dr
            f += df
        if (r, f) != (tr, tf):
            path.append((r, f))
    return path


def destinations(
    piece: ParsedPiece,
    origin: Vector,
    width: int,
    height: int,
    occupied: dict[Vector, Literal["own", "enemy"]] | None = None,
    color: Literal["white", "black"] = "white",
) -> dict[str, set[Vector]]:
    """Pseudo-legal destinations of ``piece`` standing on ``origin`` = (rank, file), 0-based.

    Returns ``{"move": {...}, "capture": {...}}``. Black's vectors are rank-mirrored.
    """
    occupied = occupied or {}
    sign = 1 if color == "white" else -1

    def on_board(sq: Vector) -> bool:
        return 0 <= sq[0] < height and 0 <= sq[1] < width

    def orient(v: Vector) -> Vector:
        # Fairy-Stockfish negates the whole direction for black
        return (v[0] * sign, v[1] * sign)

    result: dict[str, set[Vector]] = {"move": set(), "capture": set()}
    for modality in ("move", "capture"):
        attack: set[Vector] = set()
        for v, limit in piece.steps[modality].items():
            d = orient(v)
            to = (origin[0] + d[0], origin[1] + d[1])
            if not on_board(to):
                continue
            if limit == -1 and any(sq in occupied for sq in _lame_path(origin, d)):
                continue
            attack.add(to)
        for v, limit in piece.sliders[modality].items():
            d = orient(v)
            sq, count = origin, 0
            while True:
                sq = (sq[0] + d[0], sq[1] + d[1])
                if not on_board(sq):
                    break
                attack.add(sq)
                count += 1
                if limit and count >= limit:
                    break
                if sq in occupied:
                    break
        for v, limit in piece.hoppers[modality].items():
            d = orient(v)
            sq, hurdle = origin, False
            while True:
                sq = (sq[0] + d[0], sq[1] + d[1])
                if not on_board(sq):
                    break
                if hurdle:
                    attack.add(sq)
                    if limit == 1:
                        break
                if sq in occupied:
                    if not hurdle:
                        hurdle = True
                    else:
                        break
        if modality == "move":
            result["move"] = {s for s in attack if s not in occupied}
        else:
            result["capture"] = {s for s in attack if occupied.get(s) == "enemy"}
    return result


def empty_board_reach(piece: ParsedPiece, size: int = 15) -> dict[str, list[list[int]]]:
    """Destinations on an empty ``size x size`` board from the centre, as relative vectors.

    Captures are computed by placing a lone enemy on each square (so sliding/leaping
    capture reach is visible). Hopper captures need a hurdle and are reported separately.
    """
    c = size // 2
    origin = (c, c)
    move = destinations(piece, origin, size, size)["move"]
    capture: set[Vector] = set()
    for r in range(size):
        for f in range(size):
            if (r, f) == origin:
                continue
            if (r, f) in destinations(piece, origin, size, size, {(r, f): "enemy"})["capture"]:
                capture.add((r, f))
    rel = lambda s: [s[0] - c, s[1] - c]  # noqa: E731
    return {"move": sorted(rel(s) for s in move), "capture": sorted(rel(s) for s in capture)}


# --------------------------------------------------------------------------------------
# Engine material estimate (re-implementation of Fairy-Stockfish psqt.cpp piece_value)
# --------------------------------------------------------------------------------------

def engine_value_estimate(piece: ParsedPiece) -> dict[str, int]:
    """Approximate the value Fairy-Stockfish's classical eval assigns to this piece on 8x8.

    Mirrors ``piece_value()``: counts of step/slider/hopper directions per modality.
    Note: the engine's formula ignores range limits (an R3 is valued like a rook).
    """
    def rook_dirs(table: dict[Vector, int]) -> int:
        return sum(1 for v in table if v[0] == 0 or v[1] == 0)

    out = {}
    for phase, w in (("mg", (55, 30, 185, 55, 100, 80, 10, 30)), ("eg", (60, 40, 180, 50, 80, 60, 30, 45))):
        v0 = (w[0] * len(piece.steps["capture"]) + w[1] * len(piece.steps["move"])
              + w[2] * len(piece.sliders["capture"]) + w[3] * len(piece.sliders["move"])
              + w[4] * len(piece.hoppers["capture"]) + w[5] * len(piece.hoppers["move"])
              + w[6] * rook_dirs(piece.sliders["capture"]) + w[7] * rook_dirs(piece.sliders["move"]))
        out[phase] = int(v0 * math.exp(v0 / 10000))
    return out


# --------------------------------------------------------------------------------------
# Composer: graphical components -> canonical Betza
# --------------------------------------------------------------------------------------

ATOM_FOR_VECTOR: dict[Vector, str] = {
    (1, 0): "W", (1, 1): "F", (2, 0): "D", (2, 1): "N", (2, 2): "A",
    (3, 0): "H", (3, 1): "C", (3, 2): "Z", (3, 3): "G",
}
_DIR_CODES = ["ff", "bb", "rr", "ll", "vv", "ss", "fr", "fl", "br", "bl", "rf", "lf", "rb", "lb",
              "fs", "bs", "rv", "lv"]


def _code_text(code: str) -> str:
    return code[0] if code[0] == code[1] else code


def directions_for(atom: Vector, wanted: set[Vector]) -> str:
    """Shortest direction-modifier text that selects exactly ``wanted`` for ``atom``.

    Candidates are verified by re-parsing, because concatenated codes can regroup
    (e.g. ``f`` + ``fs`` would be read as ``ff`` + ``s``).
    """
    full = set(atom_vectors(atom, []))
    if wanted == full:
        return ""
    if not wanted or not wanted <= full:
        raise BetzaError(f"vectors {sorted(wanted)} are not images of atom {atom}")
    letter = ATOM_FOR_VECTOR[atom]
    options = []
    for code in _DIR_CODES:
        sel = set(atom_vectors(atom, _split_dirs([code], [atom], atom)))
        if sel and sel <= wanted:
            options.append((code, sel))

    def selects(text: str) -> bool:
        try:
            p = parse(text + letter)
        except BetzaError:
            return False
        return set(p.steps["move"]) == wanted

    best: str | None = None
    for k in range(1, len(options) + 1):
        for combo in itertools.combinations(options, k):
            if set().union(*(sel for _, sel in combo)) != wanted:
                continue
            for perm in itertools.permutations(c for c, _ in combo):
                for forms in itertools.product(*[(_code_text(c), c) if c[0] == c[1] else (c,) for c in perm]):
                    text = "".join(forms)
                    if (best is None or len(text) < len(best)) and selects(text):
                        best = text
        if best is not None:
            return best
    raise BetzaError(f"cannot express vectors {sorted(wanted)} with Betza direction modifiers")


def compose_component(comp: dict) -> str:
    """Build a Betza fragment from a graphical component.

    ``comp`` keys: ``atom`` [a, b] (a >= b >= 0), ``kind`` leap|ride|hop|grasshop|lame,
    ``range`` (int or None), ``modality`` both|move|capture, ``vectors`` list of [dr, df]
    (subset of the atom's images; empty/None = all).
    """
    a, b = int(comp["atom"][0]), int(comp["atom"][1])
    atom = (max(a, b), min(a, b))
    if atom not in ATOM_FOR_VECTOR:
        raise BetzaError(f"leap {atom} is not supported (max distance 3 in each direction)")
    kind = comp.get("kind", "leap")
    modality = comp.get("modality", "both")
    vectors = {tuple(v) for v in (comp.get("vectors") or [])}
    full = set(atom_vectors(atom, []))
    if not vectors:
        vectors = full
    dir_text = directions_for(atom, vectors)
    letter = ATOM_FOR_VECTOR[atom]
    prefix = {"both": "", "move": "m", "capture": "c"}[modality]
    rng = comp.get("range")
    if kind == "leap":
        body = letter
    elif kind == "lame":
        body = "n" + dir_text + letter
        return prefix + body
    elif kind == "ride":
        if atom not in RIDEABLE_BASES:
            raise BetzaError(f"{ATOM_NAMES[letter]} lines cannot ride in Fairy-Stockfish")
        rider_letter = {(1, 0): "R", (1, 1): "B", (2, 1): "N"}[atom]
        if rng:
            body = rider_letter + str(int(rng))
        else:
            body = rider_letter if rider_letter in RIDER_ATOMS else rider_letter * 2
    elif kind in ("hop", "grasshop"):
        if atom not in ((1, 0), (1, 1)):
            raise BetzaError("hoppers are only supported along rook or bishop lines")
        body = ("p" if kind == "hop" else "g") + dir_text + ("R" if atom == (1, 0) else "B")
        return prefix + body
    else:
        raise BetzaError(f"unknown component kind '{kind}'")
    return prefix + dir_text + body


def compose(components: list[dict]) -> str:
    betza = "".join(compose_component(c) for c in components)
    parse(betza)  # sanity: our own output must round-trip
    return betza


def decompose(piece: ParsedPiece) -> list[dict]:
    """Convert a parsed piece into graphical components (one per atom line and kind)."""
    comps = []
    for seg in piece.segments:
        atoms = (RIDER_ATOMS.get(seg.atom) or LEAPER_ATOMS[seg.atom])
        modality = "both" if len(seg.modalities) == 2 else seg.modalities[0]
        for atom in atoms:
            vecs = atom_vectors(atom, _split_dirs(list(seg.directions), atoms, atom))
            comps.append({
                "atom": list(atom),
                "kind": seg.kind,
                "range": seg.limit if seg.kind == "ride" and seg.limit > 0 else None,
                "modality": modality,
                "vectors": [list(v) for v in vecs],
            })
    return comps
