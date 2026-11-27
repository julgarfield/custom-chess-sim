"""FEN helpers for arbitrary board sizes (up to 12 files x 10 ranks)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FILES = "abcdefghijkl"
MOVE_RE = re.compile(r"^([a-l])(\d{1,2})([a-l])(\d{1,2})([a-z+]?)$")


def square_name(file: int, rank: int) -> str:
    """0-based file/rank -> 'e4'."""
    return f"{FILES[file]}{rank + 1}"


def parse_square(sq: str) -> tuple[int, int]:
    """'e4' -> (file, rank), 0-based."""
    return FILES.index(sq[0]), int(sq[1:]) - 1


def parse_uci(move: str) -> tuple[str, str, str]:
    """'e7e8q' -> ('e7', 'e8', 'q'). Raises ValueError on malformed moves."""
    m = MOVE_RE.match(move)
    if not m:
        raise ValueError(f"malformed move '{move}'")
    return f"{m.group(1)}{m.group(2)}", f"{m.group(3)}{m.group(4)}", m.group(5)


@dataclass
class FenParts:
    board: dict[str, str] = field(default_factory=dict)  # square -> piece char (case = colour)
    turn: str = "w"
    castling: str = "-"
    ep: str = "-"
    halfmove: int = 0
    fullmove: int = 1


class FenError(ValueError):
    pass


def parse_fen(fen: str, width: int, height: int) -> FenParts:
    parts = fen.strip().split()
    if not parts:
        raise FenError("empty FEN")
    rows = parts[0].split("/")
    if len(rows) != height:
        raise FenError(f"FEN has {len(rows)} ranks but the board has {height}")
    out = FenParts()
    for i, row in enumerate(rows):
        rank = height - 1 - i
        f = 0
        j = 0
        while j < len(row):
            ch = row[j]
            if ch.isdigit():
                k = j
                while k < len(row) and row[k].isdigit():
                    k += 1
                f += int(row[j:k])
                j = k
                continue
            if ch in "~+":
                j += 1
                continue
            if not ch.isalpha():
                raise FenError(f"invalid character '{ch}' in FEN")
            if f >= width:
                raise FenError(f"rank {rank + 1} has more than {width} files")
            out.board[square_name(f, rank)] = ch
            f += 1
            j += 1
        if f != width:
            raise FenError(f"rank {rank + 1} has {f} files, expected {width}")
    if len(parts) > 1:
        if parts[1] not in ("w", "b"):
            raise FenError("side to move must be 'w' or 'b'")
        out.turn = parts[1]
    if len(parts) > 2:
        out.castling = parts[2]
    if len(parts) > 3:
        out.ep = parts[3]
    try:
        if len(parts) > 4:
            out.halfmove = int(parts[4])
        if len(parts) > 5:
            out.fullmove = int(parts[5])
    except ValueError as e:
        raise FenError("move counters must be integers") from e
    return out


def board_to_placement(board: dict[str, str], width: int, height: int) -> str:
    rows = []
    for rank in range(height - 1, -1, -1):
        row, empty = "", 0
        for f in range(width):
            p = board.get(square_name(f, rank))
            if p:
                if empty:
                    row += str(empty)
                    empty = 0
                row += p
            else:
                empty += 1
        if empty:
            row += str(empty)
        rows.append(row)
    return "/".join(rows)


def build_fen(parts: FenParts, width: int, height: int) -> str:
    return (f"{board_to_placement(parts.board, width, height)} {parts.turn} {parts.castling or '-'} "
            f"{parts.ep or '-'} {parts.halfmove} {parts.fullmove}")


def mirror_fen(fen: str, width: int, height: int, keep_turn: bool = True) -> str:
    """Swap the colours of all pieces and flip the board vertically.

    With ``keep_turn`` the side to move stays the same, i.e. the army that used to move
    first now moves second (used to cancel first-move advantage in experiments).
    """
    p = parse_fen(fen, width, height)
    board = {}
    for sq, ch in p.board.items():
        f, r = parse_square(sq)
        board[square_name(f, height - 1 - r)] = ch.swapcase()
    castling = "".join(sorted(p.castling.swapcase(), key=lambda c: (c.islower(), c))) if p.castling != "-" else "-"
    ep = "-"
    if p.ep != "-":
        f, r = parse_square(p.ep)
        ep = square_name(f, height - 1 - r)
    turn = p.turn if keep_turn else ("b" if p.turn == "w" else "w")
    if keep_turn:
        ep = "-"  # en passant rights belong to the other side after the swap
    return build_fen(FenParts(board, turn, castling or "-", ep, p.halfmove, 1), width, height)


def standard_castling_rights(board: dict[str, str], width: int, height: int) -> str:
    """Castling flags supported by an 8-file board with king on e and rooks in corners."""
    if width != 8:
        return "-"
    flags = ""
    top = height
    if board.get("e1") == "K":
        if board.get("h1") == "R":
            flags += "K"
        if board.get("a1") == "R":
            flags += "Q"
    if board.get(f"e{top}") == "k":
        if board.get(f"h{top}") == "r":
            flags += "k"
        if board.get(f"a{top}") == "r":
            flags += "q"
    return flags or "-"
