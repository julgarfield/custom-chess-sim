"""Strict Betza parser, composer and engine cross-check."""
import pytest

from chesslab import betza
from chesslab.variants import verify_betza


def rel(piece, size=15):
    return betza.empty_board_reach(piece, size)


def test_queen_moves_knight_captures():
    p = betza.parse("mQcN")
    reach = rel(p)
    assert [2, 1] not in reach["move"] and [7, 7] in reach["move"]
    assert sorted(reach["capture"]) == sorted([[2, 1], [1, 2], [-1, 2], [-2, 1], [-2, -1], [-1, -2], [1, -2], [2, -1]])


def test_archbishop_is_bishop_plus_knight():
    reach = rel(betza.parse("BN"))
    assert [2, 1] in reach["move"] and [5, 5] in reach["move"] and [1, 0] not in reach["move"]


def test_limited_rook():
    reach = rel(betza.parse("R3"))
    assert [3, 0] in reach["move"] and [4, 0] not in reach["move"] and len(reach["move"]) == 12


def test_camel_three_one_leaper():
    reach = rel(betza.parse("C"))
    assert sorted(reach["move"]) == sorted([[3, 1], [3, -1], [-3, 1], [-3, -1], [1, 3], [1, -3], [-1, 3], [-1, -3]])


def test_forward_only_piece_never_moves_backward():
    reach = rel(betza.parse("fRfBsW"))
    assert all(v[0] >= 0 for v in reach["move"])
    assert [0, 1] in reach["move"] and [0, 2] not in reach["move"]


def test_black_directions_are_mirrored():
    p = betza.parse("fW")
    assert betza.destinations(p, (3, 3), 8, 8, color="white")["move"] == {(4, 3)}
    assert betza.destinations(p, (3, 3), 8, 8, color="black")["move"] == {(2, 3)}


def test_blocking_and_hoppers():
    rook = betza.parse("R")
    d = betza.destinations(rook, (0, 0), 8, 8, {(0, 3): "enemy"})
    assert (0, 3) in d["capture"] and (0, 4) not in d["move"]
    cannon = betza.parse("mRcpR")
    d = betza.destinations(cannon, (0, 0), 8, 8, {(0, 3): "own", (0, 6): "enemy"})
    assert d["capture"] == {(0, 6)} and (0, 4) not in d["move"]


def test_lame_knight_blocked():
    horse = betza.parse("nN")
    free = betza.destinations(horse, (3, 3), 8, 8)["move"]
    blocked = betza.destinations(horse, (3, 3), 8, 8, {(4, 3): "own"})["move"]
    assert (5, 4) in free and (5, 4) not in blocked and (5, 2) not in blocked


@pytest.mark.parametrize("bad, fragment", [
    ("CC", "only wazir/rook"),
    ("AA", "only wazir/rook"),
    ("xyz", "not supported"),
    ("iW", "initial"),
    ("pN", "hoppers"),
    ("nW", "lame leapers"),
    ("fs", "not followed by an atom"),
    ("R0", "range 0"),
    ("(N)", "bracket"),
    ("", "empty"),
])
def test_unsupported_is_rejected_with_explanation(bad, fragment):
    with pytest.raises(betza.BetzaError) as e:
        betza.parse(bad)
    assert fragment in str(e.value)


@pytest.mark.parametrize("b", ["mQcN", "BN", "R3", "C", "fRfBsW", "mRcpR", "gQ", "NN", "N2", "nN", "nA", "nZ", "nD",
                               "fsW", "ffN", "frN", "hlN", "K2", "fmWfcF", "vRsW", "Z", "G", "H"])
def test_engine_crosscheck_agrees(b):
    assert verify_betza(b) == []


@pytest.mark.parametrize("comp, expected", [
    ({"atom": [1, 0], "kind": "ride", "range": 3, "modality": "both", "vectors": [[1, 0], [0, 1], [0, -1]]}, "fsR3"),
    ({"atom": [2, 1], "kind": "leap", "modality": "capture", "vectors": []}, "cN"),
    ({"atom": [1, 1], "kind": "ride", "modality": "move", "vectors": [[1, 1], [1, -1]]}, "mfB"),
    ({"atom": [2, 1], "kind": "ride", "modality": "both", "vectors": []}, "NN"),
    ({"atom": [1, 0], "kind": "hop", "modality": "capture", "vectors": []}, "cpR"),
])
def test_compose(comp, expected):
    assert betza.compose([comp]) == expected


def test_compose_roundtrip_every_single_vector():
    """Every individual direction of every atom can be expressed exactly."""
    for atom in betza.ATOM_FOR_VECTOR:
        for v in betza.atom_vectors(atom, []):
            s = betza.compose([{"atom": list(atom), "kind": "leap", "vectors": [list(v)]}])
            p = betza.parse(s)
            assert set(p.steps["move"]) == {v}, (atom, v, s)


def test_decompose_then_compose_is_equivalent():
    for b in ["mQcN", "fRfBsW", "R3N", "mRcpR"]:
        p = betza.parse(b)
        again = betza.parse(betza.compose(betza.decompose(p)))
        for table in ("steps", "sliders", "hoppers"):
            assert getattr(p, table) == getattr(again, table), b


def test_value_estimate_orders_pieces_sensibly():
    v = lambda s: betza.engine_value_estimate(betza.parse(s))["mg"]  # noqa: E731
    assert v("W") < v("N") < v("BN") < v("QN")


def test_compose_roundtrip_every_direction_subset():
    """Any subset of an atom's directions composes to Betza selecting exactly that subset."""
    import itertools as it
    for atom in [(1, 0), (1, 1), (2, 1), (3, 1)]:
        imgs = betza.atom_vectors(atom, [])
        for k in range(1, len(imgs) + 1):
            for subset in it.combinations(imgs, k):
                for kind in ("leap", "ride") if atom in ((1, 0), (1, 1), (2, 1)) else ("leap",):
                    s = betza.compose([{"atom": list(atom), "kind": kind, "vectors": [list(v) for v in subset]}])
                    p = betza.parse(s)
                    table = p.steps if kind == "leap" else p.sliders
                    assert set(table["move"]) == set(subset), (atom, subset, s)


def test_forward_knight_regression():
    s = betza.compose([{"atom": [2, 1], "kind": "leap", "vectors": [[2, 1], [2, -1], [1, 2], [1, -2]]}])
    assert set(betza.parse(s).steps["move"]) == {(2, 1), (2, -1), (1, 2), (1, -2)}
