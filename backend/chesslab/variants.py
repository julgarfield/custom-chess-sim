"""Variant compiler: VariantSpec + piece library -> validated Fairy-Stockfish configuration.

Every custom piece is (1) parsed with the strict Betza parser and (2) cross-checked
against pyffish's real move generator on a probe board, so what the UI shows, what the
rules layer enforces and what the engine searches are guaranteed to agree.
"""
from __future__ import annotations

import hashlib
import string
import threading
from dataclasses import dataclass, field

from . import betza, config, rules
from .fen import FenError, FenParts, build_fen, parse_fen, square_name, standard_castling_rights
from .models import PieceDef, VariantRules, VariantSpec
from .standard import RESERVED_LETTERS, STANDARD_LETTERS


class VariantError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass
class CompiledVariant:
    key: str  # Fairy-Stockfish variant name
    ini: str
    spec: VariantSpec
    fen: str
    letters: dict[str, PieceDef]
    warnings: list[str] = field(default_factory=list)
    builtin: bool = False

    @property
    def width(self) -> int:
        return self.spec.width

    @property
    def height(self) -> int:
        return self.spec.height

    def to_public(self) -> dict:
        return {
            "key": self.key,
            "fen": self.fen,
            "width": self.width,
            "height": self.height,
            "pieces": {l: p.model_dump() for l, p in self.letters.items()},
            "letters": {l: p.id for l, p in self.letters.items()},
            "warnings": self.warnings,
            "ini": self.ini,
            "builtin": self.builtin,
            "rules": self.spec.rules.model_dump(),
            "name": self.spec.name,
        }


# --------------------------------------------------------------------------------------
# Piece verification
# --------------------------------------------------------------------------------------

_probe_cache: dict[str, list[str]] = {}
_probe_lock = threading.Lock()
PROBE_W, PROBE_H = 12, 10
PROBE_ORIGINS = [(4, 5), (1, 2)]  # (rank, file): centre-ish and near an edge


def _probe_fen(placement: dict[tuple[int, int], str], stm: str) -> str:
    board = {square_name(f, r): ch for (r, f), ch in placement.items()}
    return build_fen(FenParts(board=board, turn=stm), PROBE_W, PROBE_H)


def verify_betza(betza_str: str) -> list[str]:
    """Return a list of problems (empty = OK). Results are cached per Betza string."""
    with _probe_lock:
        if betza_str in _probe_cache:
            return _probe_cache[betza_str]
    try:
        parsed = betza.parse(betza_str)
    except betza.BetzaError as e:
        errs = [str(e)]
    else:
        errs = _engine_crosscheck(betza_str, parsed)
    with _probe_lock:
        _probe_cache[betza_str] = errs
    return errs


def _engine_crosscheck(betza_str: str, parsed: betza.ParsedPiece) -> list[str]:
    key = "cs_probe_" + hashlib.sha1(betza_str.encode()).hexdigest()[:12]
    ini = (f"[{key}]\nmaxFile = {PROBE_W}\nmaxRank = {PROBE_H}\nking = k\ncommoner = m\n"
           f"customPiece1 = a:{betza_str}\ncastling = false\ndoubleStep = false\n")
    try:
        rules.register(key, ini)
    except ValueError as e:
        return [f"engine rejected the piece: {e}"]
    kings = {(0, 0): "K", (PROBE_H - 1, PROBE_W - 1): "k"}
    problems = []
    for color in ("white", "black"):
        stm = "w" if color == "white" else "b"
        own_m, en_m = ("M", "m") if color == "white" else ("m", "M")
        for origin in PROBE_ORIGINS:
            o = origin if color == "white" else (PROBE_H - 1 - origin[0], origin[1])
            base = dict(kings)
            base[o] = "A" if color == "white" else "a"
            occ = {s: ("own" if (s == (0, 0)) == (color == "white") else "enemy") for s in kings}
            # hoppers need hurdles to show anything
            if any(parsed.hoppers[m] for m in parsed.hoppers):
                for dr, df in ((2, 0), (0, 3), (-2, -2), (2, 2), (0, -2)):
                    s = (o[0] + dr, o[1] + df)
                    if 0 <= s[0] < PROBE_H and 0 <= s[1] < PROBE_W and s not in base:
                        base[s] = own_m
                        occ[s] = "own"
            fr = square_name(o[1], o[0])
            expected = betza.destinations(parsed, o, PROBE_W, PROBE_H, occ, color)["move"]
            got = set()
            for mv in rules.legal_moves(key, _probe_fen(base, stm), []):
                if mv.startswith(fr) and not mv[len(fr)].isdigit():
                    t = mv[len(fr):]
                    dest = (int(t[1:]) - 1, string.ascii_lowercase.index(t[0]))
                    if dest not in kings:  # king "captures" only appear in illegal probe positions
                        got.add(dest)
            if expected != got:
                problems.append(f"engine move generation differs for {color} non-capturing moves "
                                f"(expected {len(expected)} destinations, engine has {len(got)})")
                break
            exp_c, got_c = set(), set()
            for r in range(PROBE_H):
                for f in range(PROBE_W):
                    t = (r, f)
                    if t in base:
                        continue
                    pl = dict(base)
                    pl[t] = en_m
                    occ2 = dict(occ)
                    occ2[t] = "enemy"
                    if t in betza.destinations(parsed, o, PROBE_W, PROBE_H, occ2, color)["capture"]:
                        exp_c.add(t)
                    if fr + square_name(f, r) in rules.legal_moves(key, _probe_fen(pl, stm), []):
                        got_c.add(t)
            if exp_c != got_c:
                problems.append(f"engine capture generation differs for {color} "
                                f"(expected {len(exp_c)} capture squares, engine has {len(got_c)})")
                break
        if problems:
            break
    if problems:
        problems.insert(0, "This piece uses Betza features that Fairy-Stockfish does not interpret as written")
    return problems


def verify_piece(piece: PieceDef) -> list[str]:
    if piece.builtin:
        return []
    return verify_betza(piece.betza)


# --------------------------------------------------------------------------------------
# Compiler
# --------------------------------------------------------------------------------------

def _is_default_rules(r: VariantRules) -> bool:
    d = VariantRules()
    return (r.castling == d.castling and r.doubleStep == d.doubleStep and r.enPassant == d.enPassant
            and set(r.promotionWhite) == set(d.promotionWhite) and set(r.promotionBlack) == set(d.promotionBlack)
            and r.promotionRankWhite in (None, 8) and r.promotionRankBlack in (None, 1)
            and r.nMoveRule == 50 and r.nFoldRule == 3 and r.stalemate == "draw" and not r.mustCapture)


def compile_variant(spec: VariantSpec, get_piece) -> CompiledVariant:
    """Validate ``spec`` and build its Fairy-Stockfish configuration.

    ``get_piece`` resolves a piece id to a :class:`PieceDef` (or None).
    """
    errors: list[str] = []
    warnings: list[str] = []
    W, H = spec.width, spec.height
    if not (config.MIN_FILES <= W <= config.MAX_FILES) or not (config.MIN_RANKS <= H <= config.MAX_RANKS):
        raise VariantError([f"board must be between {config.MIN_FILES}x{config.MIN_RANKS} and "
                            f"{config.MAX_FILES}x{config.MAX_RANKS} (files x ranks)"])
    try:
        parts = parse_fen(spec.fen, W, H)
    except FenError as e:
        raise VariantError([f"FEN: {e}"]) from e

    mapping: dict[str, str] = {l.lower(): pid for l, pid in spec.pieces.items()}
    letters: dict[str, PieceDef] = {}
    for letter, pid in mapping.items():
        if len(letter) != 1 or letter not in string.ascii_lowercase:
            errors.append(f"'{letter}' is not a valid piece letter")
            continue
        piece = get_piece(pid)
        if piece is None:
            errors.append(f"piece '{pid}' (letter {letter}) does not exist in the library")
            continue
        if piece.builtin and STANDARD_LETTERS[piece.id] != letter:
            errors.append(f"standard piece {piece.name} must use letter '{STANDARD_LETTERS[piece.id]}'")
            continue
        if not piece.builtin and letter in RESERVED_LETTERS and not (letter == "k" and piece.royal):
            errors.append(f"letter '{letter}' is reserved for standard pieces; choose another for {piece.name}")
            continue
        if piece.royal and letter != "k":
            errors.append(f"royal piece {piece.name} must use letter 'k'")
            continue
        letters[letter] = piece

    used_on_board = {ch.lower() for ch in parts.board.values()}
    for ch in sorted(used_on_board):
        if ch not in mapping:
            errors.append(f"piece letter '{ch}' appears in the FEN but is not mapped to a piece")

    # promotion targets need letters too
    def letter_for(piece: PieceDef) -> str | None:
        for l, p in letters.items():
            if p.id == piece.id:
                return l
        if piece.builtin:
            l = STANDARD_LETTERS[piece.id]
        else:
            free = [c for c in string.ascii_lowercase if c not in letters and c not in RESERVED_LETTERS]
            l = piece.letter if piece.letter in free else (free[0] if free else None)
        if l is None:
            errors.append("too many different piece types: no free letters left")
            return None
        letters[l] = piece
        return l

    promo: dict[str, str] = {}
    for color, ids in (("White", spec.rules.promotionWhite), ("Black", spec.rules.promotionBlack)):
        s = ""
        for pid in ids:
            piece = get_piece(pid)
            if piece is None:
                errors.append(f"promotion piece '{pid}' does not exist")
                continue
            if piece.royal:
                errors.append(f"cannot promote to the royal piece {piece.name}")
                continue
            if piece.id == "pawn":
                errors.append("cannot promote to a pawn")
                continue
            l = letter_for(piece)
            if l:
                s += l
        promo[color] = s

    royal_letters = [l for l, p in letters.items() if p.royal]
    if royal_letters != ["k"]:
        if not royal_letters:
            errors.append("the variant needs a royal piece (a king or a custom royal piece) on letter 'k'")
        else:
            errors.append("only one royal piece type per variant is supported (Fairy-Stockfish has one kingType)")
    for color_char, name in (("K", "White"), ("k", "Black")):
        n = sum(1 for ch in parts.board.values() if ch == color_char)
        if n != 1:
            errors.append(f"{name} must have exactly one royal piece (king) on the board, found {n}")

    customs = [(l, p) for l, p in sorted(letters.items()) if not p.builtin]
    if len(customs) > 25:
        errors.append("Fairy-Stockfish supports at most 25 custom piece types per variant")
    for l, p in customs:
        for msg in verify_piece(p):
            errors.append(f"{p.name}: {msg}")
    if errors:
        raise VariantError(errors)

    # ---- castling ------------------------------------------------------------------
    r = spec.rules
    castling_on = r.castling and W == 8
    if r.castling and W != 8:
        warnings.append("castling is only supported on 8-file boards in this app; disabled")
    allowed = standard_castling_rights(parts.board, W, H) if castling_on else "-"
    if parts.castling not in ("-", ""):
        kept = "".join(c for c in parts.castling if c in allowed)
        dropped = "".join(c for c in parts.castling if c not in allowed)
        if dropped:
            warnings.append(f"removed castling rights '{dropped}' (king/rook not on their castling squares or castling off)")
        parts.castling = kept or "-"
    if not r.enPassant:
        parts.ep = "-"
    fen = build_fen(parts, W, H)

    # ---- standard chess: use the engine's built-in variant (allows NNUE) --------------
    if (W == 8 and H == 8 and all(p.builtin for p in letters.values()) and _is_default_rules(r)):
        err = rules.validate_fen("chess", fen)
        if err:
            raise VariantError([f"FEN: {err}"])
        return CompiledVariant("chess", "", spec, fen, letters, warnings, builtin=True)

    # ---- build the ini ---------------------------------------------------------------
    lines = [f"maxFile = {W}", f"maxRank = {H}"]
    slot = 1
    for l, p in customs:
        if p.royal:
            lines.append(f"king = k:{p.betza}")
        else:
            lines.append(f"customPiece{slot} = {l}:{p.betza}")
            slot += 1
    mg = " ".join(f"{l}:{p.valueMg}" for l, p in customs if p.valueMg and not p.royal)
    eg = " ".join(f"{l}:{p.valueEg}" for l, p in customs if p.valueEg and not p.royal)
    if mg:
        lines.append(f"pieceValueMg = {mg}")
    if eg:
        lines.append(f"pieceValueEg = {eg}")
    lines.append(f"promotionPieceTypesWhite = {promo['White'] or '-'}")
    lines.append(f"promotionPieceTypesBlack = {promo['Black'] or '-'}")
    pw = r.promotionRankWhite or H
    pb = r.promotionRankBlack or 1
    if not (1 <= pw <= H and 1 <= pb <= H):
        raise VariantError([f"promotion ranks must be between 1 and {H}"])
    lines.append("promotionRegionWhite = " + " ".join(f"*{k}" for k in range(pw, H + 1)))
    lines.append("promotionRegionBlack = " + " ".join(f"*{k}" for k in range(1, pb + 1)))
    lines.append(f"doubleStep = {'true' if r.doubleStep else 'false'}")
    lines.append("doubleStepRegionWhite = *2")
    lines.append(f"doubleStepRegionBlack = *{H - 1}")
    if not r.enPassant:
        lines.append("enPassantRegion = -")
    lines.append(f"castling = {'true' if castling_on else 'false'}")
    lines.append(f"nMoveRule = {r.nMoveRule}")
    lines.append(f"nFoldRule = {r.nFoldRule}")
    lines.append(f"stalemateValue = {r.stalemate}")
    if r.mustCapture:
        lines.append("mustCapture = true")
    if castling_on:
        # pyffish's castling validator infers the castling rooks from the variant's startFen and gets
        # confused when a corner holds a custom piece. Games always pass an explicit FEN, so use a
        # neutral reference position (kings on e, rooks in the corners) as startFen.
        ref = {"e1": "K", "a1": "R", "h1": "R", f"e{H}": "k", f"a{H}": "r", f"h{H}": "r"}
        lines.append(f"startFen = {build_fen(FenParts(board=ref, castling='KQkq'), W, H)}")
    else:
        lines.append(f"startFen = {fen}")
    body = "\n".join(lines) + "\n"
    key = "cs_" + hashlib.sha1(body.encode()).hexdigest()[:12]
    ini = f"[{key}:chess]\n{body}"
    try:
        rules.register(key, ini)
    except ValueError as e:
        raise VariantError([str(e)]) from e
    err = rules.validate_fen(key, fen)
    if err:
        raise VariantError([f"FEN: {err}"])
    st = rules.status(key, fen, [], r.nMoveRule)
    if st.over:
        warnings.append(f"the starting position is already finished ({st.reason})")
    path = config.VARIANT_CACHE_DIR / f"{key}.ini"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(ini, encoding="utf-8")
    return CompiledVariant(key, ini, spec, fen, letters, warnings)


def ini_path(compiled: CompiledVariant) -> str | None:
    if compiled.builtin:
        return None
    path = config.VARIANT_CACHE_DIR / f"{compiled.key}.ini"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(compiled.ini, encoding="utf-8")
    return str(path)
