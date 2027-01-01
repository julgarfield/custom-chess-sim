# Tempo

A local chess site for getting better. It reviews your games move by move, explains what went wrong
in plain language, and turns your own mistakes into puzzles that come back until you stop making them.
It runs on your own computer with a strong engine. If you have a ChatGPT plan, you can also talk your
games through with an AI coach.

## Install

You don't need to know anything about programming. Copy one line, paste it, press Enter, and Tempo opens
in your browser a minute or two later.

**Mac:** open the Terminal app (press ⌘ Space, type `Terminal`, press Return) and paste:

```bash
curl -fsSL https://github.com/julgarfield/custom-chess-sim/releases/latest/download/install.sh | bash
```

**Windows:** open PowerShell (press the Windows key, type `PowerShell`, press Enter) and paste:

```powershell
irm https://github.com/julgarfield/custom-chess-sim/releases/latest/download/install.ps1 | iex
```

**Linux** (64-bit Intel or AMD): use the Mac line.

| | |
|---|---|
| **Open it again** | Mac: Spotlight, or Applications in your home folder. Windows: Start menu or desktop. |
| **Get your games** | On the Review page, type your chess.com or Lichess username. |
| **Turn on the AI coach** | Settings → **Continue with ChatGPT**, and sign in with your own account. |
| **Update** | Settings → **Update now**, when a green dot shows. Pasting the install line again does the same. Your games are kept. |
| **Quit** | Settings → **Quit Tempo**. Closing the tab leaves it running quietly. |
| **Uninstall** | Quit, then delete the Tempo app or shortcut and the folder listed under [Your data](#your-data). That folder holds your games too. |

Everyone who installs Tempo has their own copy, with their own games, training and ChatGPT sign-in.

| Section | What it does |
|---|---|
| **Home** | Today's training goal and streak, the weakness most worth working on, your recent games. |
| **Play** | Games against bots from about 600 to full strength. An optional coach comments on each of your moves, gives hints in two steps (the piece, then the move) and lets you take moves back. Finished games are saved and reviewed. |
| **Review** | Import games from chess.com or Lichess by username, or paste PGN. A button on the homepage brings in everything played since the last import. Each review has accuracy, move labels, an evaluation graph, an explanation of each move, and the better line to step through. You can retry a mistake or play your own moves from any position. Captured pieces are shown under the board, the engine's best move can be switched on, and one button has the coach explain a move. There is also a free analysis board. |
| **Coach** | Talk to ChatGPT about any move, position or game. Say what you were thinking, and it looks for where the thought went wrong. Available in Play, Review, Train and Analysis. |
| **Train** | Your own mistakes on a spaced-repetition schedule, tactics by theme, ten opening lessons with the reason for each move, and ten essential endgames played out against the engine. |
| **Insights** | Which kinds of mistake repeat, accuracy over time and by phase, results by opening, and thinking habits the coach noticed. |
| **Variant Lab** | The custom-piece sandbox this project began as, kept separate from your training. See [below](#variant-lab). |

Built on [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish) (search and evaluation),
[pyffish](https://pypi.org/project/pyffish/) (rules for every variant) and
[python-chess](https://python-chess.readthedocs.io/) (PGN and standard-chess analysis).

## Run it from source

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
  coach/              the teaching side (standard chess only):
    analysis.py         review queue and game reports, coaching for single moves
    explain.py          turns engine lines and board geometry into words and mistake themes
    openings.py         named positions and the annotated opening lessons
    library.py          saved games, PGN, chess.com and Lichess import
    training.py         spaced repetition, tactics, endgame drills, streaks
    insights.py         patterns across all reviewed games
    chatgpt.py          signing in with ChatGPT, and streaming answers from it
    tutor.py            conversations: gives ChatGPT the engine's findings, keeps threads and habits
  launch.py           starts the installed app in the background and opens the browser
  api/                FastAPI REST + WebSocket routes
  seed/               example pieces and variants installed on first run
frontend/src/
  components/Board    generic N×M board (drag & drop, click-to-move, hints, arrows, editor mode)
  components/Coach    the explanation card used in play, review and training
  lib/                hooks for live games, exploring lines and guided lines
  pages/              one file per page; the Lab pages are LabPlay, PieceLab, BoardEditor, Experiments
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

## Coaching: how it works and its limits

Imported and finished games go into a queue and are analysed in the background, several positions at a
time (MultiPV 2, 250k nodes per position; roughly 15 seconds for a typical game). Each move then gets a
label, an explanation and a theme such as "leaving pieces undefended" or "forks".

* **Explanations are derived, not generated.** Every sentence comes from the engine's lines and the
  pieces on the board: what a move leaves hanging, what the reply wins, what the better move attacks. No
  language model is involved in labels and explanations; only the coach chat uses one. When there is no concrete reason to give, the text stays general.
* **Your mistakes become training positions.** Solving one brings it back after 1, 3, 7, 21 and then 60
  days; missing it starts the schedule again. Any move about as good as the best one is accepted.
* **Bot ratings are rough.** They map to the engine's strength limiter, not to a rating pool.
* **What needs the internet.** Importing by username uses the public chess.com and Lichess APIs, and
  tactics come from the Lichess puzzle API. Only the username or puzzle theme is sent. The coach chat uses
  ChatGPT, and Tempo asks GitHub whether there is a newer version. Everything else works offline.

## The AI coach

The coach uses [Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source), so it
runs on your own ChatGPT plan: no API key and no separate bill. It counts toward your plan's usage, which you
can see under **Manage usage**.

* **The engine checks the chess.** With each question, ChatGPT gets the position, the engine's evaluation
  and best lines, and an engine check of any moves you mention. It is told to rely on those, not on its own
  calculation. It can still be wrong; the board and the engine's evaluation are the reference.
* **It learns how you think.** When your explanation shows a habit worth fixing, it is noted under *How you
  think* in Insights and used in later conversations. You can remove any of them.
* **What is sent to OpenAI:** your messages in that conversation, the game or position you ask about, and a
  short list of your most common mistakes and habits. Nothing is sent until you sign in and write something.
* **Where the sign-in is kept:** in a file only your user account can read (`~/.config/tempo`, or
  `%APPDATA%\Tempo` on Windows), never in the project or data folder. Signing out deletes the sign-in.

To work on the coach without an account, run the stand-in server and point Tempo at it:

```bash
cd backend && uv run python -m tests.fake_openai
TEMPO_FAKE_OPENAI=http://127.0.0.1:8399 TEMPO_CONFIG_DIR=/tmp/tempo-dev ./scripts/dev.sh
```

## Your data

| | Installed app: games, training, pieces and conversations are in `data` inside |
|---|---|
| Mac | `~/Library/Application Support/Tempo` |
| Windows | `%LOCALAPPDATA%\Tempo` |
| Linux | `~/.local/share/tempo` |

When run from source, it is `./data`. To move to another computer or make a backup, quit Tempo and copy that
`data` folder.

## Publishing a new version

1. Raise `__version__` in `backend/chesslab/__init__.py` and commit.
2. Push a tag with the same number: `git tag v0.3.3 && git push origin main v0.3.3`.

GitHub then builds the engine and the site for Mac (Apple and Intel), Windows and Linux, runs the tests,
installs and updates each one the way a user would, and publishes the release
(`.github/workflows/release.yml`). Installed copies notice it within a few hours.

## Variant Lab

| Page | What it does |
|---|---|
| **Play** | Any variant: human vs engine, human vs human, engine vs engine. Eval bar, move classification, undo/redo, FEN import/export, adjustable strength and time. |
| **Pieces** | Create pieces from movement *components* (leap / slide / lame leap / cannon hop / grasshopper, per-direction toggles, range limits, move-only / capture-only), or type Betza notation. Each piece is verified against the engine's real move generator before it can be saved. |
| **Board editor** | Any board from 4×4 to 12×10, different armies for each side, castling, promotion, repetition, stalemate and capture rules, with live validation. |
| **Experiments** | Automated engine-vs-engine matches that measure how strong a piece or army is, with Elo difference, 95% CI, charts and CSV export. |

### Custom pieces: what is supported, and why validation is strict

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

#### How the engine evaluates custom pieces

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

Reviews label each move like chess.com does; in the Variant Lab, tick **Move classification**. Labels appear
next to the move in the move list, on the board on the moved piece's square, and in a per-side
summary. A separate engine process analyses every position once (MultiPV 2, 250k nodes) in the
background. Results are cached per move sequence, so undo/redo and new moves never redo earlier work.
This works for custom variants too.

A move is judged by its *expected-points loss*: the drop in the mover's winning probability
(lichess's logistic curve over the engine score) from the best line before the move to the
position after it.

| Label | Rule |
|---|---|
| Book 📖 | a known opening position (reviews of standard chess only) |
| Miss ✕ | the opponent had just gone wrong and this move let them off (reviews of standard chess only) |
| Forced □ | the only legal move |
| Brilliant !! | best (or nearly best) move that gives up ≥ 2 pawns of material, either lost in the expected line or left capturable (offering a piece the opponent shouldn't take counts too). It must leave the mover not worse, and either force mate or be needed: you wouldn't have been winning anyway with the second-best move |
| Great ! | the engine's best move when the second-best move would lose ≥ 15% winning chance, unless it is a plain recapture |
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

User data lives in `data/` as one JSON file per game, piece, variant, position and experiment, so it is easy
to back up or version. The REST API is documented at http://localhost:8000/docs (OpenAPI). Key routes:
`/api/pieces`, `/api/betza/analyze`, `/api/betza/compose`, `/api/variants/compile`, `/api/games`
(+ `/ws` for live updates), `/api/experiments` (+ `/csv`); for coaching, `/api/library`, `/api/position`, `/api/training`,
`/api/insights`, `/api/chatgpt` and `/api/tutor`.

## Testing

`backend/tests` covers:
* the Betza parser, composer and rejections;
* engine cross-checks for 20+ pieces;
* custom movement, custom captures, check and checkmate by custom pieces;
* promotion to custom pieces, stalemate, repetition, castling and en passant;
* royal custom pieces, large boards and invalid configurations;
* the UCI client (legal moves in custom variants, custom-material awareness, cancellation, crash recovery);
* PGN import, game review, explanations, opening lessons, spaced repetition and endgame drills;
* signing in with ChatGPT, token renewal, conversations and their error cases, against a stand-in server;
* a small colour-swapped match, the statistics, and the HTTP API.

`frontend/src/lib/*.test.ts` covers FEN, move and formatting helpers. `scripts/check_install.sh` installs a
packaged build, updates it from inside the app and checks that data is kept.

## Licence

GPL-3.0-or-later (see `LICENSE`). Fairy-Stockfish, pyffish and python-chess are GPL-3.0. The engine is built from its
official source by `scripts/setup_engine.sh`; the release downloads include that unmodified build. Piece images
are Colin M.L. Burnett's *cburnett* set (GPLv2+, via the lichess project); see `NOTICE.md`.
