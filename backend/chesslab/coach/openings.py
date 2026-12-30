"""A compact, hand-written opening book: names for recognition, and lessons for practice.

``BOOK`` maps move sequences to (ECO, name). ``LESSONS`` are annotated lines the user drills
from one side. All lines are replayed through python-chess when the module is first used, so a
typo fails the tests instead of reaching the UI.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import chess

# eco | name | moves
_BOOK = """
A00|Van Geet Opening|Nc3
A00|Polish Opening|b4
A00|Grob Opening|g4
A00|King's Fianchetto Opening|g3
A01|Nimzo-Larsen Attack|b3
A02|Bird Opening|f4
A03|Bird Opening: Dutch Variation|f4 d5
A04|Réti Opening|Nf3
A06|Réti Opening|Nf3 d5
A07|King's Indian Attack|Nf3 d5 g3
A09|Réti Opening|Nf3 d5 c4
A10|English Opening|c4
A15|English Opening: Anglo-Indian Defense|c4 Nf6
A20|English Opening: King's English|c4 e5
A25|English Opening: Closed|c4 e5 Nc3 Nc6
A28|English Opening: Four Knights|c4 e5 Nc3 Nc6 Nf3 Nf6
A30|English Opening: Symmetrical|c4 c5
A40|Queen's Pawn Game|d4
A40|Englund Gambit|d4 e5
A43|Old Benoni Defense|d4 c5
A45|Indian Defense|d4 Nf6
A45|Trompowsky Attack|d4 Nf6 Bg5
A46|Indian Defense: Knights Variation|d4 Nf6 Nf3
A48|London System|d4 Nf6 Nf3 g6 Bf4
A50|Indian Defense: Normal|d4 Nf6 c4
A51|Budapest Gambit|d4 Nf6 c4 e5
A56|Benoni Defense|d4 Nf6 c4 c5
A57|Benko Gambit|d4 Nf6 c4 c5 d5 b5
A60|Modern Benoni|d4 Nf6 c4 c5 d5 e6
A80|Dutch Defense|d4 f5
B00|King's Pawn Game|e4
B00|Nimzowitsch Defense|e4 Nc6
B00|Owen's Defense|e4 b6
B01|Scandinavian Defense|e4 d5
B01|Scandinavian Defense: Mieses-Kotrč Variation|e4 d5 exd5 Qxd5
B01|Scandinavian Defense: Main Line|e4 d5 exd5 Qxd5 Nc3 Qa5
B01|Scandinavian Defense: Modern Variation|e4 d5 exd5 Nf6
B02|Alekhine's Defense|e4 Nf6
B03|Alekhine's Defense|e4 Nf6 e5 Nd5 d4
B06|Modern Defense|e4 g6
B07|Pirc Defense|e4 d6 d4 Nf6
B09|Pirc Defense: Austrian Attack|e4 d6 d4 Nf6 Nc3 g6 f4
B10|Caro-Kann Defense|e4 c6
B12|Caro-Kann Defense|e4 c6 d4 d5
B12|Caro-Kann Defense: Advance Variation|e4 c6 d4 d5 e5
B12|Caro-Kann Defense: Advance, Classical|e4 c6 d4 d5 e5 Bf5
B13|Caro-Kann Defense: Exchange Variation|e4 c6 d4 d5 exd5 cxd5
B15|Caro-Kann Defense: Main Line|e4 c6 d4 d5 Nc3 dxe4 Nxe4
B18|Caro-Kann Defense: Classical Variation|e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5
B20|Sicilian Defense|e4 c5
B21|Sicilian Defense: Smith-Morra Gambit|e4 c5 d4 cxd4 c3
B22|Sicilian Defense: Alapin Variation|e4 c5 c3
B23|Sicilian Defense: Closed|e4 c5 Nc3
B27|Sicilian Defense|e4 c5 Nf3
B30|Sicilian Defense: Old Sicilian|e4 c5 Nf3 Nc6
B30|Sicilian Defense: Rossolimo Variation|e4 c5 Nf3 Nc6 Bb5
B32|Sicilian Defense: Open|e4 c5 Nf3 Nc6 d4 cxd4 Nxd4
B33|Sicilian Defense: Sveshnikov Variation|e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5
B40|Sicilian Defense: French Variation|e4 c5 Nf3 e6
B50|Sicilian Defense|e4 c5 Nf3 d6
B51|Sicilian Defense: Moscow Variation|e4 c5 Nf3 d6 Bb5+
B54|Sicilian Defense: Open|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3
B56|Sicilian Defense: Classical Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6
B70|Sicilian Defense: Dragon Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6
B80|Sicilian Defense: Scheveningen Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 e6
B90|Sicilian Defense: Najdorf Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6
C00|French Defense|e4 e6
C00|French Defense|e4 e6 d4 d5
C01|French Defense: Exchange Variation|e4 e6 d4 d5 exd5 exd5
C02|French Defense: Advance Variation|e4 e6 d4 d5 e5
C03|French Defense: Tarrasch Variation|e4 e6 d4 d5 Nd2
C10|French Defense: Paulsen Variation|e4 e6 d4 d5 Nc3
C11|French Defense: Classical Variation|e4 e6 d4 d5 Nc3 Nf6
C15|French Defense: Winawer Variation|e4 e6 d4 d5 Nc3 Bb4
C20|King's Pawn Game|e4 e5
C20|King's Pawn Game: Wayward Queen Attack|e4 e5 Qh5
C21|Center Game|e4 e5 d4 exd4
C21|Danish Gambit|e4 e5 d4 exd4 c3
C23|Bishop's Opening|e4 e5 Bc4
C24|Bishop's Opening: Berlin Defense|e4 e5 Bc4 Nf6
C25|Vienna Game|e4 e5 Nc3
C26|Vienna Game: Falkbeer Variation|e4 e5 Nc3 Nf6
C29|Vienna Gambit|e4 e5 Nc3 Nf6 f4
C30|King's Gambit|e4 e5 f4
C33|King's Gambit Accepted|e4 e5 f4 exf4
C40|King's Knight Opening|e4 e5 Nf3
C40|Latvian Gambit|e4 e5 Nf3 f5
C40|Damiano Defense|e4 e5 Nf3 f6
C41|Philidor Defense|e4 e5 Nf3 d6
C42|Petrov's Defense|e4 e5 Nf3 Nf6
C42|Petrov's Defense: Classical Attack|e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4
C44|King's Knight Opening: Normal Variation|e4 e5 Nf3 Nc6
C44|Ponziani Opening|e4 e5 Nf3 Nc6 c3
C44|Scotch Game|e4 e5 Nf3 Nc6 d4
C44|Scotch Gambit|e4 e5 Nf3 Nc6 d4 exd4 Bc4
C45|Scotch Game|e4 e5 Nf3 Nc6 d4 exd4 Nxd4
C45|Scotch Game: Schmidt Variation|e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6
C45|Scotch Game: Classical Variation|e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5
C46|Three Knights Opening|e4 e5 Nf3 Nc6 Nc3
C47|Four Knights Game|e4 e5 Nf3 Nc6 Nc3 Nf6
C50|Italian Game|e4 e5 Nf3 Nc6 Bc4
C50|Italian Game: Giuoco Piano|e4 e5 Nf3 Nc6 Bc4 Bc5
C51|Italian Game: Evans Gambit|e4 e5 Nf3 Nc6 Bc4 Bc5 b4
C53|Italian Game: Classical Variation|e4 e5 Nf3 Nc6 Bc4 Bc5 c3
C54|Italian Game: Giuoco Pianissimo|e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3
C55|Italian Game: Two Knights Defense|e4 e5 Nf3 Nc6 Bc4 Nf6
C57|Italian Game: Knight Attack|e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5
C58|Italian Game: Two Knights, Polerio Defense|e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5
C60|Ruy Lopez|e4 e5 Nf3 Nc6 Bb5
C65|Ruy Lopez: Berlin Defense|e4 e5 Nf3 Nc6 Bb5 Nf6
C68|Ruy Lopez: Exchange Variation|e4 e5 Nf3 Nc6 Bb5 a6 Bxc6
C70|Ruy Lopez: Morphy Defense|e4 e5 Nf3 Nc6 Bb5 a6 Ba4
C78|Ruy Lopez: Morphy Defense|e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O
C84|Ruy Lopez: Closed|e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7
D00|Queen's Pawn Game|d4 d5
D00|Queen's Pawn Game: Accelerated London System|d4 d5 Bf4
D00|Blackmar-Diemer Gambit|d4 d5 e4
D02|Queen's Pawn Game: London System|d4 d5 Nf3 Nf6 Bf4
D02|Queen's Pawn Game: Zukertort Variation|d4 d5 Nf3
D04|Queen's Pawn Game: Colle System|d4 d5 Nf3 Nf6 e3
D06|Queen's Gambit|d4 d5 c4
D07|Queen's Gambit: Chigorin Defense|d4 d5 c4 Nc6
D08|Queen's Gambit: Albin Countergambit|d4 d5 c4 e5
D10|Slav Defense|d4 d5 c4 c6
D11|Slav Defense: Modern Line|d4 d5 c4 c6 Nf3
D15|Slav Defense: Three Knights|d4 d5 c4 c6 Nf3 Nf6 Nc3
D20|Queen's Gambit Accepted|d4 d5 c4 dxc4
D30|Queen's Gambit Declined|d4 d5 c4 e6
D35|Queen's Gambit Declined: Exchange Variation|d4 d5 c4 e6 Nc3 Nf6 cxd5
D37|Queen's Gambit Declined: Three Knights|d4 d5 c4 e6 Nc3 Nf6 Nf3
D43|Semi-Slav Defense|d4 d5 c4 e6 Nc3 Nf6 Nf3 c6
D50|Queen's Gambit Declined: Modern Variation|d4 d5 c4 e6 Nc3 Nf6 Bg5
D70|Neo-Grünfeld Defense|d4 Nf6 c4 g6 g3 d5
D80|Grünfeld Defense|d4 Nf6 c4 g6 Nc3 d5
D85|Grünfeld Defense: Exchange Variation|d4 Nf6 c4 g6 Nc3 d5 cxd5 Nxd5 e4
E00|Indian Defense: East Indian|d4 Nf6 c4 e6
E01|Catalan Opening|d4 Nf6 c4 e6 g3
E12|Queen's Indian Defense|d4 Nf6 c4 e6 Nf3 b6
E11|Bogo-Indian Defense|d4 Nf6 c4 e6 Nf3 Bb4+
E20|Nimzo-Indian Defense|d4 Nf6 c4 e6 Nc3 Bb4
E32|Nimzo-Indian Defense: Classical Variation|d4 Nf6 c4 e6 Nc3 Bb4 Qc2
E40|Nimzo-Indian Defense: Rubinstein|d4 Nf6 c4 e6 Nc3 Bb4 e3
E60|King's Indian Defense|d4 Nf6 c4 g6
E61|King's Indian Defense|d4 Nf6 c4 g6 Nc3 Bg7
E70|King's Indian Defense: Normal Variation|d4 Nf6 c4 g6 Nc3 Bg7 e4 d6
E80|King's Indian Defense: Sämisch Variation|d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 f3
E90|King's Indian Defense: Orthodox|d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O
"""


@dataclass(frozen=True)
class Lesson:
    id: str
    name: str
    side: str  # the side the user plays
    level: str
    summary: str
    ideas: tuple[str, ...]
    line: tuple[tuple[str, str], ...]  # (san, note)


LESSONS: list[Lesson] = [
    Lesson("italian", "Italian Game", "white", "Beginner",
           "Quick development aimed at f7, the weakest square in Black's camp.",
           ("Castle early, then prepare d4 with c3.", "Keep the bishop on the a2–g8 diagonal.",
            "The slow d3 set-up is as good as an immediate d4."),
           (("e4", "Takes central space and opens lines for the queen and bishop."), ("e5", ""),
            ("Nf3", "Develops with a threat: the e5 pawn is attacked."), ("Nc6", "Defends e5."),
            ("Bc4", "The Italian bishop, looking straight at f7."), ("Bc5", ""),
            ("c3", "Prepares d4 and gives the bishop a retreat square."), ("Nf6", "Hits e4."),
            ("d3", "Solid: protects e4 and opens the c1 bishop."), ("d6", ""),
            ("O-O", "King to safety before starting anything in the center."), ("O-O", ""),
            ("Re1", "Supports e4 so that d4 can follow."))),
    Lesson("ruy-lopez", "Ruy Lopez", "white", "Intermediate",
           "Long-term pressure on the knight that defends e5.",
           ("The threat to e5 is indirect: trade on c6 at the right moment.",
            "Re1, c3 and d4 is the standard plan.", "Retreat the bishop rather than trade it."),
           (("e4", ""), ("e5", ""), ("Nf3", "Attacks e5."), ("Nc6", ""),
            ("Bb5", "Pressures the defender of e5."), ("a6", "Asks the bishop to decide."),
            ("Ba4", "Keeps the pressure and the bishop."), ("Nf6", "Counterattacks e4."),
            ("O-O", "You can leave e4: if ...Nxe4, then d4 or Re1 opens the center on Black's king."), ("Be7", ""),
            ("Re1", "Now e4 is really defended, so e5 is really threatened."), ("b5", ""),
            ("Bb3", "The bishop finds a strong new diagonal."), ("d6", ""),
            ("c3", "Prepares d4 and saves the bishop from ...Na5."))),
    Lesson("london", "London System", "white", "Beginner",
           "One reliable set-up that works against nearly everything.",
           ("Bring the bishop to f4 before playing e3.", "The pawn triangle c3–d4–e3 is very hard to break.",
            "A knight on e5 is the start of most attacks."),
           (("d4", ""), ("d5", ""), ("Bf4", "Out before e3 shuts it in."), ("Nf6", ""),
            ("e3", "Supports d4 and opens the f1 bishop."), ("c5", "Black's main break."),
            ("c3", "Completes the triangle."), ("Nc6", ""),
            ("Nd2", "Heads for f3 or supports e4, and avoids blocking the c-pawn."), ("e6", ""),
            ("Ngf3", "Controls e5."), ("Bd6", ""),
            ("Bg3", "If Black trades, the h-file opens for your rook."), ("O-O", ""),
            ("Bd3", "Aims at h7. The set-up is complete."))),
    Lesson("queens-gambit", "Queen's Gambit", "white", "Intermediate",
           "Offer the c-pawn to pull Black's d-pawn away from the center.",
           ("It isn't a real gambit: White nearly always wins the pawn back.",
            "Pressure d5 with Nc3, Bg5 and cxd5.", "Use the half-open c-file for your rook."),
           (("d4", ""), ("d5", ""), ("c4", "Challenges d5 from the side."), ("e6", "Declines and supports d5."),
            ("Nc3", "Adds pressure on d5."), ("Nf6", ""), ("Bg5", "Pins the knight that guards d5."), ("Be7", "Breaks the pin."),
            ("e3", "Frees the f1 bishop, now that the other one is already outside."), ("O-O", ""),
            ("Nf3", ""), ("Nbd7", ""), ("Rc1", "The c-file will open, so the rook gets there first."))),
    Lesson("scotch", "Scotch Game", "white", "Beginner",
           "Open the center on move three and get your pieces out.",
           ("Trades in the center give both sides open lines.", "Don't be afraid of trading on c6: it damages Black's pawns."),
           (("e4", ""), ("e5", ""), ("Nf3", ""), ("Nc6", ""), ("d4", "Opens the center at once."), ("exd4", ""),
            ("Nxd4", "The knight takes over the center."), ("Nf6", "Attacks e4."),
            ("Nxc6", "Trades to win time for e5."), ("bxc6", "Capturing towards the center."),
            ("e5", "Gains space by hitting the knight."), ("Qe7", "Pins the e-pawn."),
            ("Qe2", "Defends e5. The knight on f6 has to move now."), ("Nd5", ""), ("c4", "Chases the knight again."))),
    Lesson("caro-kann", "Caro-Kann Defense", "black", "Beginner",
           "A solid answer to 1.e4 that keeps the light-squared bishop active.",
           ("Support ...d5 with ...c6 first.", "Develop the bishop to f5 or g4 before ...e6.",
            "Your pawn structure tends to be sound in endgames."),
           (("e4", ""), ("c6", "Prepares ...d5 with a pawn ready to recapture."), ("d4", ""),
            ("d5", "Challenges the center."), ("Nc3", ""), ("dxe4", "Gives up d5 to free your game."), ("Nxe4", ""),
            ("Bf5", "Develops with tempo, before ...e6 closes the diagonal."), ("Ng3", ""),
            ("Bg6", "Keeps the bishop."), ("h4", "Threatens to trap it with h5."), ("h6", "Makes a retreat square on h7."),
            ("Nf3", ""), ("Nd7", "Stops Ne5 and prepares ...Ngf6."))),
    Lesson("sicilian-najdorf", "Sicilian Najdorf", "black", "Advanced",
           "An unbalanced fight: Black gets the half-open c-file and a central pawn majority.",
           ("...a6 stops pieces landing on b5 and prepares ...b5.", "Pressure on the c-file is your main trump.",
            "Know your lines: White often attacks the king."),
           (("e4", ""), ("c5", "Fights for d4 without copying White."), ("Nf3", ""), ("d6", "Controls e5."), ("d4", ""),
            ("cxd4", "Trades a flank pawn for a center pawn."), ("Nxd4", ""),
            ("Nf6", "Hits e4, so White usually plays Nc3."), ("Nc3", ""),
            ("a6", "The Najdorf: takes b5 away from White's pieces."), ("Be3", ""),
            ("e5", "Gains time on the knight and claims the center."), ("Nb3", ""),
            ("Be6", "Fights for d5, the key square in this structure."))),
    Lesson("french", "French Defense", "black", "Intermediate",
           "Invite White forward, then attack the base of the pawn chain.",
           ("Strike with ...c5, aiming at d4.", "The c8 bishop is your problem piece: plan for it.",
            "...Qb6 adds pressure on b2 and d4."),
           (("e4", ""), ("e6", "Prepares ...d5."), ("d4", ""), ("d5", "Challenges e4."), ("e5", ""),
            ("c5", "Attack the chain at its base, d4."), ("c3", ""), ("Nc6", "Another attacker on d4."), ("Nf3", ""),
            ("Qb6", "Hits d4 and b2 together."), ("a3", ""),
            ("c4", "Fixes the queenside; b3 becomes a target square."))),
    Lesson("kings-indian", "King's Indian Defense", "black", "Advanced",
           "Let White build a center, then hit back with ...e5 and a kingside attack.",
           ("Castle before striking.", "After the center locks with d5, play ...f5.", "The g7 bishop is your best piece."),
           (("d4", ""), ("Nf6", ""), ("c4", ""), ("g6", "Prepares the fianchetto."), ("Nc3", ""), ("Bg7", ""), ("e4", ""),
            ("d6", "Stops e5."), ("Nf3", ""), ("O-O", "Safety first."), ("Be2", ""),
            ("e5", "The thematic break. If White takes twice on e5, you win the pawn back."), ("O-O", ""),
            ("Nc6", "Increases the pressure on d4."), ("d5", ""), ("Ne7", "On its way to g6, supporting ...f5."))),
    Lesson("qgd", "Queen's Gambit Declined", "black", "Beginner",
           "The classical way to meet 1.d4: hold d5, develop, castle.",
           ("Hold d5 firmly.", "Free your game later with ...c5 or ...dxc4.", "Get castled quickly."),
           (("d4", ""), ("d5", ""), ("c4", ""), ("e6", "Supports d5 and opens the f8 bishop."), ("Nc3", ""),
            ("Nf6", "Another defender of d5."), ("Bg5", ""), ("Be7", "Breaks the pin."), ("e3", ""), ("O-O", ""), ("Nf3", ""),
            ("h6", "Asks the bishop where it is going."), ("Bh4", ""),
            ("b6", "Finds a diagonal for the c8 bishop."))),
]


def _play(sans) -> tuple[chess.Board, list[str]]:
    board = chess.Board()
    out = []
    for s in sans:
        mv = board.parse_san(s)
        out.append(mv.uci())
        board.push(mv)
    return board, out


def _key(board: chess.Board) -> str:
    """Position identity (placement, side to move, castling): transpositions match."""
    return " ".join(board.fen().split()[:3])


@lru_cache(maxsize=1)
def _index() -> tuple[dict[str, tuple[str, str]], frozenset[str]]:
    names: dict[str, tuple[str, str]] = {}
    known: set[str] = set()
    rows = [r.split("|") for r in _BOOK.strip().splitlines()]
    lines = [(eco, name, moves.split()) for eco, name, moves in rows]
    for eco, name, sans in lines:
        board = chess.Board()
        for s in sans:
            board.push_san(s)
            known.add(_key(board))
        names.setdefault(_key(board), (eco, name))
    for lesson in LESSONS:
        board = chess.Board()
        for s, _ in lesson.line:
            board.push_san(s)
            known.add(_key(board))
    return names, frozenset(known)


def is_book(board: chess.Board) -> bool:
    return _key(board) in _index()[1]


def detect(start_fen: str, moves: list[str]) -> dict | None:
    """The deepest named opening reached by a game that began from the normal start position."""
    if start_fen.split()[:3] != chess.STARTING_FEN.split()[:3]:
        return None
    names, _ = _index()
    board = chess.Board()
    found = None
    for i, uci in enumerate(moves[:30]):
        board.push_uci(uci)
        hit = names.get(_key(board))
        if hit:
            found = {"eco": hit[0], "name": hit[1], "ply": i + 1}
    return found


def lesson_public(lesson: Lesson, full: bool = False) -> dict:
    d = {"id": lesson.id, "name": lesson.name, "side": lesson.side, "level": lesson.level,
         "summary": lesson.summary, "ideas": list(lesson.ideas), "length": len(lesson.line),
         "moves": " ".join(s for s, _ in lesson.line[:6])}
    if full:
        board = chess.Board()
        steps = []
        for san, note in lesson.line:
            mv = board.parse_san(san)
            steps.append(step(board, mv, note))
            board.push(mv)
        d["steps"] = steps
        d["finalFen"] = board.fen()
    return d


def step(board: chess.Board, mv: chess.Move, note: str = "") -> dict:
    """One move of a guided line, with everything the browser needs to accept or reject input."""
    after = board.copy(stack=False)
    after.push(mv)
    return {"fen": board.fen(), "uci": mv.uci(), "san": board.san(mv), "note": note, "fenAfter": after.fen(),
            "legal": [m.uci() for m in board.legal_moves], "check": board.is_check()}
