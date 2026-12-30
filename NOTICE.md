# Third-party notices

| Component | Use | Licence |
|---|---|---|
| [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish) (Fabian Fichter and contributors, derived from Stockfish) | Chess engine, run as a separate process over UCI. Built unmodified from commit [5283883](https://github.com/fairy-stockfish/Fairy-Stockfish/tree/5283883) by `scripts/setup_engine.sh`. Not in this repository, but included in the release downloads, whose complete source is that commit plus that script. | GPL-3.0 |
| [pyffish](https://pypi.org/project/pyffish/) | Rules and move generation (Python bindings to Fairy-Stockfish) | GPL-3.0 |
| [python-chess](https://github.com/niklasf/python-chess) (Niklas Fiekas) | PGN parsing and standard-chess board analysis | GPL-3.0-or-later |
| [Lichess](https://lichess.org) and [chess.com](https://www.chess.com) public APIs | Game import at the user's request; Lichess puzzles. No data from either is included in this repository. | Lichess puzzles are CC0 |
| cburnett chess piece set by Colin M.L. Burnett (`frontend/src/assets/pieces/*.svg`, obtained from the [lichess](https://github.com/lichess-org/lila) repository) | Standard piece images | GPLv2+ (also available under BSD/GFDL on Wikimedia Commons) |
| FastAPI, Starlette, Pydantic, Uvicorn | Backend web framework | MIT / BSD |
| HTTPX | HTTP client | BSD |
| PyJWT, cryptography | Checking ChatGPT sign-ins | MIT / Apache-2.0 or BSD |
| [uv](https://github.com/astral-sh/uv) | Sets up Python in the release downloads | Apache-2.0 or MIT |
| ChatGPT logo (`frontend/src/assets/chatgpt-logo-white.svg`) | The sign-in button, as OpenAI's guidelines ask | OpenAI trademark; not covered by this project's licence |
| React, React Router, Recharts, Vite | Frontend | MIT |

This project as a whole is distributed under GPL-3.0-or-later, which is compatible with all of the above.
