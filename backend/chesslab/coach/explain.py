"""Plain-language explanations of moves in standard chess.

Everything said here is derived from the position and from engine lines: material is counted by
playing the engine's line out, and a tactic (fork, pin, ...) is only named when the geometry is on
the board *and* the line actually wins something. When nothing concrete is found the text says
only what is known: which move was better and how much winning chance was lost.
"""
from __future__ import annotations

from typing import Optional

import chess

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
CENTER = {chess.D4, chess.E4, chess.D5, chess.E5}

THEMES = {
    "missed-mate": "Missed checkmate",
    "allowed-mate": "Walking into mate",
    "hanging-piece": "Leaving pieces undefended",
    "fork": "Forks",
    "pin": "Pins",
    "skewer": "Skewers",
    "discovered-attack": "Discovered attacks",
    "free-piece": "Missing free material",
    "material": "Losing material in exchanges",
    "tactic": "Missed tactics",
    "opening": "Opening principles",
    "king-safety": "King safety",
    "endgame": "Endgame technique",
    "positional": "Positional play",
}

BAD = {"inaccuracy", "mistake", "blunder", "miss"}


def name(piece: int) -> str:
    return chess.piece_name(piece)


def material(board: chess.Board, color: bool) -> int:
    return sum(VALUES[p.piece_type] * (1 if p.color == color else -1) for p in board.piece_map().values())


def phase(board: chess.Board, ply: int) -> str:
    big = sum(1 for p in board.piece_map().values() if p.piece_type not in (chess.PAWN, chess.KING))
    if big <= 6:
        return "endgame"
    return "opening" if ply < 20 else "middlegame"


def line_moves(board: chess.Board, line: list[str], limit: int = 7) -> list[chess.Move]:
    """The legal prefix of an engine line."""
    b = board.copy(stack=False)
    out = []
    for u in line[:limit]:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            break
        if mv not in b.legal_moves:
            break
        out.append(mv)
        b.push(mv)
    return out


def settled_gain(board: chess.Board, line: list[str], color: bool, limit: int = 7) -> int:
    return settle(board, line, color, limit)[0]


def settle(board: chess.Board, line: list[str], color: bool, limit: int = 7) -> tuple[int, int]:
    """(gain, plies): material won by ``color`` along ``line``, measured at its last quiet point.

    A point is quiet when the next move of the line is not a capture; a line that simply ends on a
    capture is cut before it unless nobody can take back. ``plies`` is how much of the line it takes
    to reach that balance.
    """
    moves = line_moves(board, line, limit)
    b = board.copy(stack=False)
    base = material(b, color)
    gain, plies = 0, 0
    for i, mv in enumerate(moves):
        capture = b.is_capture(mv)
        b.push(mv)
        if i + 1 < len(moves):
            quiet = not b.is_capture(moves[i + 1])
        else:
            quiet = not capture or not any(m.to_square == mv.to_square for m in b.legal_moves) or b.is_checkmate()
        if quiet and material(b, color) - base != gain:
            gain, plies = material(b, color) - base, i + 1
    return gain, plies


def san_line(board: chess.Board, line: list[str], limit: int = 5) -> list[str]:
    b = board.copy(stack=False)
    out = []
    for mv in line_moves(board, line, limit):
        out.append(b.san(mv))
        b.push(mv)
    return out


def _worth_attacking(board: chess.Board, attacker: int, target: int) -> bool:
    a, t = board.piece_at(attacker), board.piece_at(target)
    if not a or not t or t.color == a.color:
        return False
    if t.piece_type == chess.KING:
        return True
    if t.piece_type == chess.PAWN:
        return False
    return VALUES[t.piece_type] > VALUES[a.piece_type] or not board.attackers(t.color, target)


def motif(board: chess.Board, mv: chess.Move) -> Optional[tuple[str, str]]:
    """(theme, phrase) of the tactical idea behind ``mv``, judged by geometry alone."""
    me = board.turn
    piece = board.piece_at(mv.from_square)
    if not piece:
        return None
    victim = board.piece_at(mv.to_square)
    after = board.copy(stack=False)
    after.push(mv)
    if after.is_checkmate():
        return "missed-mate", "is checkmate"
    targets = [s for s in after.attacks(mv.to_square) if _worth_attacking(after, mv.to_square, s)]
    if len(targets) >= 2:
        targets.sort(key=lambda s: -(100 if after.piece_type_at(s) == chess.KING else VALUES[after.piece_type_at(s)]))
        a, b = (f"the {name(after.piece_type_at(s))} on {chess.square_name(s)}" for s in targets[:2])
        return "fork", f"forks {a} and {b}"
    if after.piece_type_at(mv.to_square) in (chess.BISHOP, chess.ROOK, chess.QUEEN):
        for s in after.attacks(mv.to_square):
            t = after.piece_at(s)
            if not t or t.color == me or t.piece_type in (chess.KING, chess.PAWN):
                continue
            if after.is_pinned(not me, s) and not board.is_pinned(not me, s):
                return "pin", f"pins the {name(t.piece_type)} on {chess.square_name(s)} to the king"
        for s in after.attacks(mv.to_square):
            t = after.piece_at(s)
            if not t or t.color == me or t.piece_type not in (chess.KING, chess.QUEEN):
                continue
            through = after.copy(stack=False)
            through.remove_piece_at(s)
            for behind in through.attacks(mv.to_square) & ~after.attacks(mv.to_square):
                bp = through.piece_at(behind)
                if (bp and bp.color != me and bp.piece_type not in (chess.PAWN, chess.KING)
                        and chess.BB_RAYS[mv.to_square][s] & chess.BB_SQUARES[behind]
                        and (t.piece_type == chess.KING or VALUES[bp.piece_type] < 9)):
                    return "skewer", (f"skewers the {name(t.piece_type)} on {chess.square_name(s)} and the "
                                      f"{name(bp.piece_type)} behind it")
    for s, p in after.piece_map().items():
        if p.color != me or s == mv.to_square or p.piece_type not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        for t in after.attacks(s) & ~board.attacks(s):
            if _worth_attacking(after, s, t) and chess.BB_SQUARES[mv.from_square] & chess.between(s, t):
                return "discovered-attack", (f"uncovers an attack by the {name(p.piece_type)} on the "
                                             f"{name(after.piece_type_at(t))} on {chess.square_name(t)}")
    if victim and not board.attackers(not me, mv.to_square):
        return "free-piece", f"takes the undefended {name(victim.piece_type)} on {chess.square_name(mv.to_square)}"
    return None


def is_recapture(board: chess.Board, mv: chess.Move) -> bool:
    if not board.move_stack or not board.is_capture(mv) or board.peek().to_square != mv.to_square:
        return False
    prev = board.copy()
    last = prev.pop()
    return prev.is_capture(last)


def purpose(board: chess.Board, mv: chess.Move, ply: int = 99) -> str:
    """What a move visibly does, as a verb phrase ("develops the knight"). May be empty."""
    me = board.turn
    piece = board.piece_at(mv.from_square)
    if not piece:
        return ""
    after = board.copy(stack=False)
    after.push(mv)
    sq = chess.square_name(mv.to_square)
    if after.is_checkmate():
        return "delivers checkmate"
    if board.is_castling(mv):
        return "castles, bringing the king to safety and the rook into play"
    if mv.promotion:
        return f"promotes to a {name(mv.promotion)}"
    if board.is_capture(mv):
        victim = board.piece_at(mv.to_square)
        vt = victim.piece_type if victim else chess.PAWN
        if is_recapture(board, mv):
            return f"recaptures on {sq}"
        return f"takes the {name(vt)} on {sq}"
    if after.is_check():
        return "gives check"
    if board.is_check():
        return "gets out of check"
    attacked = [s for s in after.attacks(mv.to_square) if _worth_attacking(after, mv.to_square, s)
                and s not in board.attacks(mv.from_square)]
    if attacked:
        s = max(attacked, key=lambda q: VALUES[after.piece_type_at(q)])
        return f"attacks the {name(after.piece_type_at(s))} on {chess.square_name(s)}"
    threatened = [a for a in board.attackers(not me, mv.from_square)
                  if VALUES[board.piece_type_at(a)] < VALUES[piece.piece_type]]
    if threatened and piece.piece_type != chess.KING:
        return f"moves the attacked {name(piece.piece_type)} to safety"
    home = 0 if me else 7
    if piece.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(mv.from_square) == home and ply < 30:
        return f"develops the {name(piece.piece_type)}"
    if piece.piece_type == chess.PAWN:
        if mv.to_square in CENTER and ply < 20:
            return "claims space in the center"
        front = chess.SquareSet(chess.BB_FILES[chess.square_file(mv.to_square)])
        if not any(board.piece_at(s) == chess.Piece(chess.PAWN, not me) for s in front) and phase(board, ply) == "endgame":
            return "pushes the pawn towards promotion"
    for s in after.attacks(mv.to_square):
        p = after.piece_at(s)
        if (p and p.color == me and p.piece_type != chess.KING and board.attackers(not me, s)
                and not board.attackers(me, s) and s != mv.from_square):
            return f"protects the {name(p.piece_type)} on {chess.square_name(s)}"
    if piece.piece_type == chess.ROOK:
        f = chess.SquareSet(chess.BB_FILES[chess.square_file(mv.to_square)])
        if not any(after.piece_type_at(s) == chess.PAWN for s in f):
            return "puts the rook on an open file"
    if piece.piece_type == chess.KING and phase(board, ply) == "endgame":
        return "brings the king into the game"
    return ""


def _points(n: int) -> str:
    return "a pawn" if n == 1 else f"about {n} points of material"


def explain(board: chess.Board, move: str, label: str, best: Optional[str], best_line: list[str],
            reply_line: list[str], score_before: Optional[dict], score_after: Optional[dict],
            wp_before: float, wp_after: float, ply: int, book: Optional[str] = None) -> dict:
    """Describe ``move`` (played on ``board``). Win probabilities are the mover's, 0..1.

    Returns ``text`` (what happened), ``better`` (what to play instead, may be empty), ``themes``,
    and the two lines in SAN for display.
    """
    me = board.turn
    sign = 1 if me else -1
    mv = chess.Move.from_uci(move)
    san = board.san(mv)
    after = board.copy()
    after.push(mv)
    themes: list[str] = []
    ph = phase(board, ply)
    best_mv = chess.Move.from_uci(best) if best else None
    if best_mv and best_mv not in board.legal_moves:
        best_mv = None

    def mate_for_me(score: Optional[dict]) -> int:
        m = (score or {}).get("mate")
        return m * sign if m is not None else 0

    out = {"san": san, "text": "", "better": "", "themes": themes, "phase": ph,
           "bestLine": san_line(board, best_line), "replyLine": san_line(after, reply_line)}

    if after.is_checkmate():
        out["text"] = f"{san} is checkmate. Well played."
        return out
    if label == "book":
        out["text"] = f"A known opening move{f' ({book})' if book else ''}."
        what = purpose(board, mv, ply)
        if what:
            out["text"] += f" It {what}."
        return out
    if label == "forced":
        out["text"] = "The only legal move."
        return out

    if label not in BAD:
        what = purpose(board, mv, ply)
        gain = settled_gain(board, [move] + reply_line, me)
        m = motif(board, mv) if gain >= 2 or mate_for_me(score_after) > 0 else None
        if label == "brilliant":
            out["text"] = f"{san} gives up material, and it works."
            if mate_for_me(score_after) > 0:
                out["text"] += " It leads to a forced mate."
        elif label == "great":
            out["text"] = f"{san} was the only move that keeps your position together."
            if wp_before > 0.6:
                out["text"] = f"{san} was the only move that keeps your advantage."
        elif mate_for_me(score_after) > 0:
            out["text"] = f"{san} leads to a forced mate."
        elif m:
            out["text"] = f"{san} {m[1]}."
        elif what:
            out["text"] = f"{san} {what}."
        else:
            out["text"] = {"best": f"{san} is the engine's top choice.",
                           "excellent": f"{san} is nearly as strong as the best move.",
                           "good": f"{san} is a sound move."}.get(label, f"{san} is fine.")
        if label == "good" and best_mv and best != move:
            out["better"] = _better(board, best_mv, best_line, ply)
        return out

    # ---------------------------------------------------------------- something went wrong
    cost = f"{round((wp_before - wp_after) * 100)}%"
    my_mate, opp_mate = mate_for_me(score_before), -mate_for_me(score_after)
    reply = line_moves(after, reply_line, 1)
    reply_san = after.san(reply[0]) if reply else None
    lost, lost_at = settle(board, [move] + reply_line, me)
    lost = -lost
    could_win = settled_gain(board, best_line, me)

    if opp_mate > 0 and mate_for_me(score_before) >= 0:
        themes.append("allowed-mate")
        out["text"] = (f"{san} allows a forced mate" + (f" in {opp_mate}" if opp_mate > 1 else "")
                       + (f", starting with {reply_san}." if reply_san else "."))
        if opp_mate == 1 and reply_san:
            out["text"] = f"{san} allows {reply_san}, which is checkmate."
    elif my_mate > 0 and mate_for_me(score_after) <= 0:
        themes.append("missed-mate")
        out["text"] = f"You had a forced mate{f' in {my_mate}' if my_mate > 1 else ' in one'} and {san} lets it go."
    elif lost >= 1 and lost > -could_win and reply:
        r = reply[0]
        victim = after.piece_at(r.to_square) if after.is_capture(r) else None
        rm = motif(after, r)
        if victim and victim.piece_type != chess.PAWN and not after.attackers(me, r.to_square):
            themes.append("hanging-piece")
            moved = r.to_square == mv.to_square
            out["text"] = (f"{san} puts the {name(victim.piece_type)} on a square where {reply_san} simply takes it."
                           if moved else f"{san} leaves the {name(victim.piece_type)} on "
                                         f"{chess.square_name(r.to_square)} undefended, and {reply_san} takes it.")
        elif rm and rm[0] in ("fork", "pin", "skewer", "discovered-attack") and lost >= 2:
            themes.append(rm[0])
            out["text"] = f"{san} runs into {reply_san}, which {rm[1]}."
        elif lost >= 2:
            themes.append("material")
            out["text"] = f"After {san}, the line {_seq(after, reply_line, lost_at - 1)} costs you {_points(lost)}."
        elif victim and victim.piece_type == chess.PAWN and lost_at == 2:
            themes.append("material")
            out["text"] = f"{san} loses the pawn on {chess.square_name(r.to_square)} to {reply_san}."
        else:
            themes.append("material")
            out["text"] = f"After {san}, the line {_seq(after, reply_line, lost_at - 1)} leaves you a pawn worse off."
    elif could_win >= 2 and best_mv:
        bm = motif(board, best_mv)
        themes.append(bm[0] if bm and bm[0] != "missed-mate" else "tactic")
        out["text"] = f"{san} misses a chance to win material."
    elif ph == "opening":
        themes.append("opening")
        out["text"] = _opening_advice(board, mv, best_mv, san) or (
            f"{san} costs {cost} of your winning chances"
            + (f". The strongest reply is {reply_san}{_which(after, reply[0], ply + 1)}." if reply_san else "."))
        if best_mv and board.is_castling(best_mv):
            themes.append("king-safety")
    elif ph == "endgame":
        themes.append("endgame")
        out["text"] = f"{san} costs {cost} of your winning chances. In endgames a single tempo often decides."
    else:
        themes.append("positional")
        out["text"] = f"{san} costs {cost} of your winning chances" + (
            f". The strongest reply is {reply_san}{_which(after, reply[0], ply + 1)}." if reply_san else ".")
    if label == "miss" and "missed-mate" not in themes:
        out["text"] = "Your opponent had just slipped, but this lets them off. " + out["text"]
    if best_mv and best != move:
        out["better"] = _better(board, best_mv, best_line, ply)
    return out


def _seq(board: chess.Board, line: list[str], plies: int) -> str:
    return " ".join(san_line(board, line, max(1, plies)))


def _which(board: chess.Board, mv: chess.Move, ply: int) -> str:
    what = purpose(board, mv, ply)
    return f", which {what}" if what else ""


def _better(board: chess.Board, best: chess.Move, line: list[str], ply: int) -> str:
    san = board.san(best)
    gain, plies = settle(board, line, board.turn)
    m = motif(board, best)
    if m and (gain >= 2 or m[0] == "missed-mate"):
        return f"{san} {m[1]}."
    if gain >= 2:
        return f"{san} wins {_points(gain)}: {_seq(board, line, plies)}."
    what = purpose(board, best, ply)
    return f"{san} {what}." if what else f"{san} was stronger."


def _opening_advice(board: chess.Board, mv: chess.Move, best: Optional[chess.Move], san: str) -> str:
    me = board.turn
    home = 0 if me else 7
    piece = board.piece_at(mv.from_square)
    undeveloped = sum(1 for s, p in board.piece_map().items() if p.color == me and chess.square_rank(s) == home
                      and p.piece_type in (chess.KNIGHT, chess.BISHOP))
    if best and board.is_castling(best):
        return f"{san} delays castling, and your king is still in the center."
    develops = bool(best and board.piece_type_at(best.from_square) in (chess.KNIGHT, chess.BISHOP)
                    and chess.square_rank(best.from_square) == home)
    if piece.piece_type == chess.QUEEN and undeveloped >= 3:
        return f"{san} brings the queen out while {undeveloped} minor pieces are still at home."
    if develops and piece.piece_type == chess.PAWN and chess.square_file(mv.to_square) in (0, 1, 6, 7):
        return f"{san} spends a move on a side pawn when a piece could be developed."
    if develops and piece.piece_type != chess.PAWN and chess.square_rank(mv.from_square) != home:
        return f"{san} moves the same piece again while others are still undeveloped."
    return ""
