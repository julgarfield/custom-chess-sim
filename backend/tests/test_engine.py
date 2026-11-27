"""Fairy-Stockfish integration: custom variants, validation of engine output, cancellation, crash recovery."""
import asyncio

import pytest

from chesslab import config, rules
from chesslab.engine.uci import EngineError, UciEngine, parse_info
from chesslab.experiments.match import MatchContext, MatchSettings, play_match
from chesslab.experiments.stats import summarize
from chesslab.models import EngineSettings, PieceDef, VariantRules, VariantSpec
from chesslab.standard import STANDARD_BY_ID
from chesslab.variants import compile_variant, ini_path

pytestmark = pytest.mark.skipif(config.engine_path() is None, reason="Fairy-Stockfish not installed")
STD = {"p": "pawn", "n": "knight", "b": "bishop", "r": "rook", "q": "queen", "k": "king"}
FAST = EngineSettings(movetimeMs=100, hashMb=16)


def lib():
    d = dict(STANDARD_BY_ID)
    d["archbishop"] = PieceDef(id="archbishop", name="Archbishop", letter="a", betza="BN")
    d["qmover"] = PieceDef(id="qmover", name="Phantom", letter="x", betza="mQcN")
    return d


def test_parse_info_converts_to_white_pov():
    i = parse_info("info depth 10 seldepth 12 multipv 1 score cp 50 nodes 100 nps 10 time 5 pv e7e5 g1f3", white_to_move=False)
    assert i.score.cp == -50 and i.depth == 10 and i.pv == ["e7e5", "g1f3"]
    j = parse_info("info depth 3 score mate 2 pv a1a8", white_to_move=True)
    assert j.score.mate == 2


async def test_engine_plays_legal_moves_in_custom_variant():
    spec = VariantSpec(fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RXBQKBXR w KQkq - 0 1", pieces={**STD, "x": "qmover"})
    cv = compile_variant(spec, lib().get)
    eng = UciEngine()
    try:
        await eng.configure(cv.key, ini_path(cv), FAST)
        moves = []
        for _ in range(6):
            res = await eng.search(cv.fen, moves, FAST)
            assert res.bestmove in rules.legal_moves(cv.key, cv.fen, moves)
            moves.append(res.bestmove)
    finally:
        await eng.quit()


async def test_engine_sees_custom_piece_material():
    """The engine must value an extra archbishop as a large advantage (classical eval knows the piece)."""
    spec = VariantSpec(fen="4k3/pppppppp/8/8/8/8/PPPPPPPP/A3K3 w - - 0 1", pieces={**STD, "a": "archbishop"},
                       rules=VariantRules(castling=False))
    cv = compile_variant(spec, lib().get)
    eng = UciEngine()
    try:
        await eng.configure(cv.key, ini_path(cv), FAST)
        res = await eng.search(cv.fen, [], EngineSettings(movetimeMs=300))
        assert res.info.score.cp is not None and res.info.score.cp > 500
    finally:
        await eng.quit()


async def test_search_can_be_cancelled():
    eng = UciEngine()
    try:
        await eng.configure("chess", None, FAST)
        task = asyncio.create_task(eng.search("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [],
                                              EngineSettings(movetimeMs=60000)))
        await asyncio.sleep(0.3)
        await eng.stop()
        res = await asyncio.wait_for(task, timeout=3)
        assert res.cancelled and res.bestmove
        # hard cancellation of the task also leaves the engine usable
        task2 = asyncio.create_task(eng.search("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [],
                                               EngineSettings(movetimeMs=60000)))
        await asyncio.sleep(0.2)
        task2.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task2
        res3 = await eng.search("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", ["e2e4"], FAST)
        assert res3.bestmove in rules.legal_moves("chess", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", ["e2e4"])
    finally:
        await eng.quit()


async def test_engine_restarts_after_crash():
    eng = UciEngine()
    try:
        await eng.configure("chess", None, FAST)
        eng.proc.kill()
        await eng.proc.wait()
        res = await eng.search("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [], FAST)
        assert res.bestmove and eng.crash_count == 1
    finally:
        await eng.quit()


async def test_unknown_variant_is_rejected():
    eng = UciEngine()
    try:
        with pytest.raises(EngineError):
            await eng.configure("cs_doesnotexist", None, FAST)
    finally:
        await eng.quit()


async def test_small_match_runs_with_colour_swap():
    spec = VariantSpec(fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RABQKBAR w KQkq - 0 1", pieces={**STD, "a": "archbishop"})
    cv = compile_variant(spec, lib().get)
    cfg = MatchSettings(games=4, concurrency=2, maxPlies=60, engine=EngineSettings(movetimeMs=50, nodes=3000, hashMb=16))
    games = await play_match(cv, cfg, MatchContext())
    assert len(games) == 4
    assert {g["aColor"] for g in games} == {"white", "black"}
    s = summarize(games)
    assert s["games"] == 4 and s["score"] is not None


def test_stats():
    games = [{"scoreA": 1, "aColor": "white", "plies": 10}, {"scoreA": 0.5, "aColor": "black", "plies": 20},
             {"scoreA": 0, "aColor": "white", "plies": 30}, {"scoreA": 1, "aColor": "black", "plies": 40}] * 10
    s = summarize(games)
    assert s["wins"] == 20 and s["games"] == 40
    s = summarize(games[:4])
    assert s["eloHigh"] is None  # upper bound of the CI reaches 100%: reported as unbounded
    s = summarize(games)
    assert s["draws"] == 10 and s["losses"] == 10 and abs(s["score"] - 0.625) < 1e-9
    assert s["elo"] > 0 and s["eloLow"] < s["elo"] < s["eloHigh"] and s["avgPlies"] == 25
    assert summarize([{"scoreA": 1, "aColor": "white"}] * 3)["eloCensored"]


def test_stats_perfect_score_interval_is_ordered():
    s = summarize([{"scoreA": 1, "aColor": "white"}] * 12)
    assert s["eloCensored"] and s["eloHigh"] is None and s["eloLow"] < s["elo"]
