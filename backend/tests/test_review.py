"""Move classification: classifier rules and an end-to-end game review."""
import asyncio

import pytest

from chesslab import config
from chesslab.games import GameManager, PlayerConfig
from chesslab.models import VariantSpec
from chesslab.review import (PositionEval, classify, game_accuracy, material_balance, move_accuracy, piece_values,
                             wp_white)
from chesslab.standard import STANDARD_BY_ID
from chesslab.variants import compile_variant


def ev(cp=None, mate=None, best="e2e4", second=None, legal=20):
    return PositionEval(best=best, score={"cp": cp, "mate": mate}, second=second, legal_count=legal)


def test_win_probability_curve():
    assert wp_white({"cp": 0, "mate": None}) == pytest.approx(0.5)
    assert wp_white({"cp": None, "mate": 3}) == 1.0 and wp_white({"cp": None, "mate": -1}) == 0.0
    assert wp_white({"cp": 300, "mate": None}) > 0.7


@pytest.mark.parametrize("after_cp, label", [
    (20, "best"),         # same evaluation (wp 51.8%)
    (0, "excellent"),     # loss 1.8%
    (-20, "good"),        # loss 3.6%
    (-60, "inaccuracy"),  # loss 7.3%
    (-150, "mistake"),    # loss 15.2%
    (-600, "blunder"),    # loss 42%
])
def test_threshold_labels_for_white(after_cp, label):
    c = classify("d2d4", "white", ev(cp=20), ev(cp=after_cp, best="x"))
    assert c["label"] == label


def test_black_perspective():
    # Black plays a move after which White is much better: a blunder for Black
    c = classify("e7e5", "black", ev(cp=0, best="d7d5"), ev(cp=700))
    assert c["label"] == "blunder" and c["best"] == "d7d5"


def test_engine_best_move_is_best_even_with_noise():
    c = classify("e2e4", "white", ev(cp=30), ev(cp=0))
    assert c["label"] == "best"


def test_forced():
    assert classify("e1f1", "white", ev(cp=-50, best="e1f1", legal=1), ev(cp=-50))["label"] == "forced"


def test_great_only_good_move():
    # best keeps equality, second-best line loses a lot
    c = classify("e2e4", "white", ev(cp=0, second={"cp": -400, "mate": None}), ev(cp=0))
    assert c["label"] == "great"


def test_brilliant_sacrifice():
    # best move that gives up 3 pawns of material in the expected line while staying better
    c = classify("e2e4", "white", ev(cp=150), ev(cp=160), material_before=0.0, material_after_line=-3.0)
    assert c["label"] == "brilliant"
    # same sacrifice in an already totally won position is just "best"
    c = classify("e2e4", "white", ev(cp=2000), ev(cp=2000), material_before=0.0, material_after_line=-3.0)
    assert c["label"] == "best"


def test_material_balance_with_custom_piece():
    from chesslab.models import PieceDef
    letters = {"k": STANDARD_BY_ID["king"], "p": STANDARD_BY_ID["pawn"],
               "a": PieceDef(id="a", name="A", letter="a", betza="BN")}
    vals = piece_values(letters)
    assert vals["p"] == 1.0 and "k" not in vals and vals["a"] > 6
    fen = "4k3/8/8/8/8/8/P7/A3K3 w - - 0 1"
    assert material_balance(fen, 8, 8, vals, "white") == pytest.approx(1 + vals["a"])
    assert material_balance(fen, 8, 8, vals, "black") == pytest.approx(-(1 + vals["a"]))


@pytest.mark.skipif(config.engine_path() is None, reason="engine not installed")
async def test_review_of_a_short_game():
    config.ensure_dirs()
    gm = GameManager()
    cv = compile_variant(VariantSpec(), STANDARD_BY_ID.get)
    g = await gm.create(cv, PlayerConfig(), PlayerConfig(), analysis=False, review=True)
    try:
        for m in ["e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f7"]:
            await gm.move(g.id, m)
        for _ in range(200):
            if g.review_pending() == 0:
                break
            await asyncio.sleep(0.1)
        labels = [m["classification"]["label"] for m in g.to_dict()["moves"]]
        assert labels[5] == "blunder"  # 3...Nf6?? allows mate
        assert labels[6] == "best"  # 4.Qxf7#
        acc = g.to_dict()["accuracy"]
        assert acc["complete"] and acc["black"] < acc["white"]
        # undo + redo reuses the cached analysis (no new positions to analyse)
        await gm.undo(g.id)
        assert g.review_pending() == 0
        await gm.redo(g.id)
        assert g.to_dict()["moves"][-1]["classification"]["label"] == "best"
    finally:
        await gm.shutdown()


def test_move_accuracy_curve():
    assert move_accuracy(50, 50) == 100.0
    assert move_accuracy(50, 60) == 100.0  # improving never costs accuracy
    assert 64 < move_accuracy(60, 50) < 65  # a 10-point drop
    assert move_accuracy(90, 10) < 5


def test_game_accuracy_per_side():
    # White keeps the balance, Black throws the game away on its second move
    wins = [50, 50, 50, 50, 95, 95]
    acc = game_accuracy(wins, "white")
    assert acc["white"] > 95 and acc["black"] < 50
    # black to move first: moves alternate starting with Black
    acc = game_accuracy([50, 90, 90], "black")
    assert acc["black"] < 30 and acc["white"] == 100.0
    assert game_accuracy([50], "white") == {"white": None, "black": None}
