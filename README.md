# Chess Sandbox

A local chess experimentation platform. Play against a strong engine, invent new pieces with a
graphical movement editor, build custom starting armies and variants, and measure how strong your
inventions really are with automated engine-vs-engine experiments.

Built on [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish) (search and evaluation)
and its Python bindings, [pyffish](https://pypi.org/project/pyffish/) (rules and move generation).

| Section | What it does |
|---|---|
| **Play** | Human vs engine (either colour), human vs human, engine vs engine. Drag-and-drop or click-to-move, legal-move hints, eval bar with best-move arrow, optional move classification (brilliant … blunder), move list with history browsing, undo/redo, restart, flip, adjustable strength and think time, FEN import/export, PGN copy. |
| **Piece Lab** | Create pieces from movement *components* (leap / slide / lame leap / cannon hop / grasshopper, per-direction toggles, range limits, move-only / capture-only), or type Betza notation directly. A live preview board shows moves and captures with blockers. Each piece is verified against the engine's real move generator before it can be saved. Custom visuals (chess glyph + badge, letter disc, or uploaded SVG/PNG) and optional manual material values. |
| **Board Editor** | Any board from 4×4 to 12×10. Drag pieces from the library, give White and Black different armies, replace piece types (for example "White's knights → Camel"), mirror armies, choose side to move, castling rights, promotion pieces and rank, the n-move rule, repetition count, stalemate outcome and mandatory captures. Live validation shows the generated engine configuration. Save and load positions and complete variants. |
| **Experiments** | Automated engine-vs-engine matches with colour swapping, random openings, parallel workers and adjudication. Reports win/draw/loss, score, Elo difference with a 95% CI, LOS, results by colour and average game length. Charts, a per-game table, and CSV export. *Piece comparison* replaces one of White's piece types with each candidate and ranks them against a baseline. |

## Quick start

Requirements: macOS or Linux, Python 3.11–3.13, [uv](https://docs.astral.sh/uv/), Node.js 18+, git,
make and a C++17 compiler (Xcode Command Line Tools on macOS).

```bash
./scripts/setup.sh      # builds Fairy-Stockfish into ./engine, installs backend + frontend deps
./scripts/dev.sh        # backend on :8000 (auto-reload) + UI on http://localhost:5173
```

Or as a single process (builds the UI, serves everything on http://localhost:8000):

```bash
./scripts/start.sh
```

Run all tests:

```bash
./scripts/test.sh
```

### Manual setup

```bash
./scripts/setup_engine.sh                 # or: brew install fairy-stockfish (then it is found on PATH)
cd backend && uv sync && uv run uvicorn chesslab.main:app --port 8000
cd frontend && npm install && npm run dev
```

Environment variables:

| Variable | Meaning |
|---|---|
| `FSF_PATH` | Path to a Fairy-Stockfish binary (default: `engine/bin/fairy-stockfish`, then `PATH`). Boards wider than 8 files or taller than 8 ranks need a *largeboards* build, which `setup_engine.sh` produces. |
| `FSF_CHESS_EVALFILE` | Optional NNUE network for **standard chess only** (see below). |
| `CHESSLAB_DATA_DIR` | Where pieces, variants, positions and experiment results are stored (default `./data`). |

## Architecture

```
backend/chesslab/
  betza.py            strict Betza parser, move emulator, composer and value estimate (mirrors the engine)
  variants.py         VariantSpec + piece library → validated Fairy-Stockfish .ini; engine cross-check of pieces
  rules.py            the authoritative rules layer (pyffish): legal moves, SAN, check, game end
  games.py            server-side game sessions: the single source of truth for every game
  engine/uci.py       async UCI client: cancellable searches, live info, crash recovery
  experiments/        match primitive, statistics, background experiment jobs, CSV
  api/                FastAPI REST + WebSocket routes
  seed/               example pieces and variants installed on first run
frontend/src/
  components/Board    generic N×M board (drag & drop, click-to-move, hints, arrows, editor mode)
  pages/              Play, Piece Lab, Board Editor, Experiments
```

**One source of truth for rules.** The browser never decides legality. Every position the UI shows
comes from the server, which asks pyffish for legal moves and game status. Engine moves are checked
against pyffish's legal moves before they are applied; an illegal engine move pauses the game with an
error instead of being played.

**Variants are data.** A variant is JSON: board size, a FEN, a letter→piece mapping (the same piece type
for both colours) and rules. Nothing assumes six piece types. The orthodox pieces are ordinary library
entries that map to the engine's built-in types. The compiler gives every configuration a
content-hashed name (`cs_<sha1>`), so changing a variant can never reuse a stale definition. This
matters because pyffish silently ignores a redefinition of an existing variant name. Standard chess
with default rules maps to the engine's built-in `chess`.

**Engine communication.** Each game owns an engine process for its engine player(s) and a second one
for the eval bar. Variant changes load the generated ini via `VariantPath`, then select it via
`UCI_Variant`. The switch must be confirmed by the engine's `info string variant …` reply, because
Fairy-Stockfish silently keeps the old variant when a name is unknown. Searches run on the asyncio loop,
so the UI never freezes. They can be stopped (`stop`, or "Move now"), and a cancelled search's pending
`bestmove` is drained before the next command. If the process dies, it is restarted on next use and the
game pauses with a message.

## Custom pieces: what is supported, and why validation is strict

Fairy-Stockfish supports a subset of Betza notation. Its parser **silently ignores** anything outside
that subset: `CC` becomes a plain camel and `xyz` becomes a piece with no moves. This project therefore:

1. parses Betza with its own strict parser, which replicates the engine's interpretation exactly,
   including its direction-modifier rules, and rejects anything unsupported with an explanation;
2. **cross-checks every piece against pyffish's real move generator** on a 12×10 probe board, for both
   colours, from two squares, for quiet moves and for captures (and with hurdles for hoppers). A piece
   is usable only if the two agree exactly.

| Supported | Examples |
|---|---|
| Leapers W F D N A H C(L) Z(J) G K, any subset of directions | `N`, `C` (3,1 camel), `ffN`, `fsW` |
| Riders along W, F and N lines, unlimited or range 1–9 | `R`, `B`, `Q`, `NN`, `R3`, `N2`, `K2` |
| Cannons and grasshoppers along R/B/Q lines | `mRcpR`, `gQ` |
| Lame leapers | `nN` (xiangqi horse), `nA`, `nZ`, `nD` |
| Move-only / capture-only components | `mQcN` |
| One royal piece type per variant | a custom king such as `KN` |

Rejected, with an explanation: riders along other lines (`CC`, `AA`, `DD`…), initial-move `i`, en-passant
`e` on non-pawns, multi-leg `a`, board-wrapping `o`, bracket and compound syntax, and limited-range
hoppers.

Examples from the project brief:

| Idea | Betza |
|---|---|
| Moves like a queen, captures like a knight | `mQcN` (seed piece *Phantom Queen*) |
| Bishop + knight | `BN` (*Archbishop*) |
| Rook limited to three squares | `R3` (*Short Rook*) |
| Jumps three in one direction and one in another | `C` (*Camel*) |
| Moves forward but never backward | `fRfBsW` (*Lancer*) |

### How the engine evaluates custom pieces

Fairy-Stockfish's NNUE networks are trained for specific variants. An NNUE net is only used when the
`EvalFile` name matches the variant name, so it **never applies to custom variants**. They use the
classical hand-crafted evaluation, which knows about arbitrary pieces. For each custom piece, its
material value is computed automatically from the piece's move counts (see `psqt.cpp: piece_value`; the
Piece Lab shows this estimate). That formula **ignores range limits**: an `R3` is valued like a full
rook. For such pieces, set middlegame/endgame values manually in the Piece Lab (written to the variant
as `pieceValueMg`/`pieceValueEg`). For scale, a rook is 1276/1380.

Standard chess also uses the classical evaluation by default, which is already far stronger than any
human. For maximum standard-chess strength, download a Fairy-Stockfish chess NNUE net and set
`FSF_CHESS_EVALFILE=/path/to/chess-xxxx.nnue`.

## Move classification

Tick **Move classification** on the Play page to label each move like chess.com does. Labels appear
next to the move in the move list, on the board on the moved piece's square, and in a per-side
summary. A separate engine process analyses every position once (MultiPV 2, 250k nodes) in the
background. Results are cached per move sequence, so undo/redo and new moves never redo earlier work.
This works for custom variants too.

A move is judged by its *expected-points loss*: the drop in the mover's winning probability
(lichess's logistic curve over the engine score) from the best line before the move to the
position after it.

| Label | Rule |
|---|---|
| Forced □ | the only legal move |
| Brilliant !! | best (or nearly best) move that gives up ≥ 2 pawns of material, either lost in the expected line or left capturable (offering a piece the opponent shouldn't take counts too). It must leave the mover not worse, and either force mate or be needed: you wouldn't have been winning anyway with the second-best move |
| Great ! | the engine's best move when the second-best move would lose ≥ 15% winning chance |
| Best ★ | the engine's top move, or a loss < 0.5% |
| Excellent / Good | loss ≤ 2% / ≤ 5% |
| Inaccuracy ?! / Mistake ? / Blunder ?? | loss ≤ 10% / ≤ 20% / > 20% |

Each side also gets an **accuracy score** (0–100), shown next to the player's name and in the
summary. chess.com's CAPS model isn't public, so this uses lichess's published method. Each move's
accuracy is `103.17·e^(−0.0435·Δ) − 3.17 (+1)`, where Δ is the drop in win % caused by the move. The
game score per side is the mean of a volatility-weighted average and the harmonic average of its move
accuracies, so a blunder in a calm position counts heavily. Accuracy covers the analysed part of the
game and updates live.

chess.com's exact classification model is also proprietary, so the labels are approximations. Material for brilliant
detection uses pawn = 1 and standard values for orthodox pieces; custom pieces use their manual value
or the engine's estimate. The thresholds live in `backend/chesslab/review.py`.

## Experiments: method and limitations

* Army A is White's side of the chosen setup and army B is Black's. In a **piece comparison**,
  White's pieces of one type are replaced by each candidate, and the unchanged setup is the baseline.
* With colour swapping, every second game starts from the **colour-mirrored** position with White still
  to move, so each army moves first in half the games.
* Each game starts with a few random legal plies (default 4) so that the deterministic engine does not
  repeat the same game.
* Both sides use the same engine and the same node budget (default 20 000 nodes, with a time cap).
  Several games run in parallel, each with its own two engine processes, so the sides never share a hash
  table.
* Adjudication: forced mates found by the engine and long dead-equal endings are adjudicated by default.
  **Eval-based resignation is off by default**, because it would decide games with the engine's own
  formula-based value of the custom piece, which is the very thing being measured.
* Statistics: the score *s* is converted to an Elo difference, −400·log₁₀(1/s − 1). The 95% CI uses the
  per-game score variance (Wilson interval when every game had the same result). LOS is the
  likelihood of superiority. Perfect scores are reported as a bound ("> +545").

Limitations: the results describe low-node engine play in that particular position, not human play,
and not a piece's value in general. The engine's handling of a piece depends partly on its estimated
value. Elo is not material: as a rough guide, one pawn is about 100–200 Elo at these settings. A few
hundred games per entry are needed to resolve differences under ~50 Elo.

### Extending experiments (for example, genetic algorithms)

`experiments/match.py::play_match(variant, settings, ctx)` is the reusable primitive: give it a
compiled variant and it returns per-game records. A new experiment type, such as one that evolves
Betza strings, adds a value to `ExperimentConfig.type` and a branch in `ExperimentManager.plan/_run`.
It generates candidate `PieceDef`s, checks them with `variants.verify_betza`, compiles variants, and
scores them with `play_match`. Persistence, progress, cancellation and CSV export come for free.

## Data and API

User data lives in `data/` as one JSON file per piece, variant, position and experiment, so it is easy
to back up or version. The REST API is documented at http://localhost:8000/docs (OpenAPI). Key routes:
`/api/pieces`, `/api/betza/analyze`, `/api/betza/compose`, `/api/variants/compile`, `/api/games`
(+ `/ws` for live updates), `/api/experiments` (+ `/csv`).

## Testing

`backend/tests` covers:
* the Betza parser, composer and rejections;
* engine cross-checks for 20+ pieces;
* custom movement, custom captures, check and checkmate by custom pieces;
* promotion to custom pieces, stalemate, repetition, castling and en passant;
* royal custom pieces, large boards and invalid configurations;
* the UCI client (legal moves in custom variants, custom-material awareness, cancellation, crash recovery);
* a small colour-swapped match, the statistics, and the HTTP API.

`frontend/src/lib/*.test.ts` covers FEN and move helpers.

## Licence

GPL-3.0-or-later (see `LICENSE`). Fairy-Stockfish and pyffish are GPL-3.0. The engine is built from its
official source by `scripts/setup_engine.sh` and is not redistributed by this repository. Piece images
are Colin M.L. Burnett's *cburnett* set (GPLv2+, via the lichess project); see `NOTICE.md`.
