"""Variant compilation and authoritative rules (custom movement, captures, check, promotion)."""
import pytest

from chesslab import rules
from chesslab.fen import mirror_fen
from chesslab.models import PieceDef, VariantRules, VariantSpec
from chesslab.standard import STANDARD_BY_ID
from chesslab.variants import VariantError, compile_variant

STD = {"p": "pawn", "n": "knight", "b": "bishop", "r": "rook", "q": "queen", "k": "king"}


@pytest.fixture
def lib():
    d = dict(STANDARD_BY_ID)
    for pid, letter, b in [("qmover", "x", "mQcN"), ("archbishop", "a", "BN"), ("camel", "l", "C"),
                           ("lancer", "f", "fRfBsW"), ("shortrook", "s", "R3")]:
        d[pid] = PieceDef(id=pid, name=pid.title(), letter=letter, betza=b)
    d["guard"] = PieceDef(id="guard", name="Guard", letter="g", betza="KN", royal=True)
    d["camelrider"] = PieceDef(id="camelrider", name="Camel rider", letter="c", betza="CC")
    return d


def compile_(lib, fen, extra=None, **rules_kw):
    spec = VariantSpec(fen=fen, pieces={**STD, **(extra or {})}, rules=VariantRules(**rules_kw))
    return compile_variant(spec, lib.get)


def moves_from(cv, fen, sq, history=()):
    return sorted(m[len(sq):] for m in rules.legal_moves(cv.key, fen, list(history))
                  if m.startswith(sq) and not m[len(sq)].isdigit())


def test_standard_uses_builtin_engine_variant(lib):
    cv = compile_(lib, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1")
    assert cv.builtin and cv.key == "chess"
    assert len(rules.legal_moves("chess", cv.fen, [])) == 20


def test_asymmetric_armies_custom_knights(lib):
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RXBQKBXR w KQkq - 0 1"
    cv = compile_(lib, fen, {"x": "qmover"})
    assert cv.key.startswith("cs_") and "customPiece1 = x:mQcN" in cv.ini
    assert moves_from(cv, cv.fen, "b1") == []  # blocked quiet, no knight captures available
    st = rules.status(cv.key, cv.fen, [])
    assert not st.over and len(st.legal) == 16


def test_custom_capture_pattern(lib):
    # queen-mover on d4 may capture e6 (knight jump) but not d7 (queen line)
    fen = "4k3/3p4/4p3/8/3X4/8/8/4K3 w - - 0 1"
    cv = compile_(lib, fen, {"x": "qmover"}, castling=False)
    dests = moves_from(cv, cv.fen, "d4")
    assert "e6" in dests and "d7" not in dests and "d6" in dests and "h8" in dests


def test_short_rook_range(lib):
    cv = compile_(lib, "4k3/8/8/8/8/8/8/S3K3 w - - 0 1", {"s": "shortrook"}, castling=False)
    assert moves_from(cv, cv.fen, "a1") == sorted(["a2", "a3", "a4", "b1", "c1", "d1"])


def test_forward_only_piece(lib):
    cv = compile_(lib, "4k3/8/8/8/3F4/8/8/4K3 w - - 0 1", {"f": "lancer"}, castling=False)
    d = moves_from(cv, cv.fen, "d4")
    assert "d3" not in d and "c3" not in d and "d8" in d and "c4" in d and "b4" not in d


def test_check_detection_by_custom_piece(lib):
    # camel on e5 attacks f8? (3,1): e5 -> f8 yes -> black king in check
    cv = compile_(lib, "5k2/8/8/4L3/8/8/8/4K3 b - - 0 1", {"l": "camel"}, castling=False)
    assert rules.in_check(cv.key, cv.fen, [])
    # only check evasions are legal: the king steps out of the camel's (3,1) attack
    legal = set(rules.legal_moves(cv.key, cv.fen, []))
    assert legal == {"f8e8", "f8g8", "f8e7", "f8f7", "f8g7"}
    # a camel on d5 attacks e8, so the king may not step there
    cv2 = compile_(lib, "5k2/8/8/3L4/8/8/8/4K3 b - - 0 1", {"l": "camel"}, castling=False)
    assert "f8e8" not in rules.legal_moves(cv2.key, cv2.fen, []) and "f8g8" in rules.legal_moves(cv2.key, cv2.fen, [])


def test_checkmate_with_custom_piece(lib):
    # archbishop delivers mate: Ag6? use known pattern: black king h8, white archbishop f7 + king g6
    cv = compile_(lib, "7k/5A2/6K1/8/8/8/8/8 b - - 0 1", {"a": "archbishop"}, castling=False)
    st = rules.status(cv.key, cv.fen, [])
    assert st.over and st.reason == "checkmate" and st.result == "1-0"


def test_promotion_to_custom_piece(lib):
    cv = compile_(lib, "4k3/P7/8/8/8/8/8/4K3 w - - 0 1", {}, castling=False,
                  promotionWhite=["archbishop", "queen"], promotionBlack=["queen"])
    promos = sorted(m for m in rules.legal_moves(cv.key, cv.fen, []) if m.startswith("a7a8"))
    letter = next(l for l, p in cv.letters.items() if p.id == "archbishop")
    assert promos == sorted([f"a7a8{letter}", "a7a8q"])


def test_stalemate_and_draws(lib):
    cv = compile_(lib, "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", {}, castling=False)
    st = rules.status(cv.key, cv.fen, [])
    assert st.over and st.reason == "stalemate" and st.result == "1/2-1/2"
    cv2 = compile_(lib, "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", {}, castling=False, stalemate="loss")
    st2 = rules.status(cv2.key, cv2.fen, [])
    assert st2.result == "1-0"


def test_repetition_draw():
    start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    moves = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    st = rules.status("chess", start, moves)
    assert st.over and st.reason == "repetition"


def test_castling_and_en_passant_standard():
    start = "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1"
    legal = rules.legal_moves("chess", start, [])
    assert "e1g1" in legal and "e1c1" in legal
    ep = rules.legal_moves("chess", "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", [])
    assert "e5d6" in ep


def test_royal_custom_piece(lib):
    spec = VariantSpec(fen="4k3/8/8/8/8/8/8/4K3 w - - 0 1", pieces={"k": "guard"}, rules=VariantRules(castling=False))
    cv = compile_variant(spec, lib.get)
    assert "king = k:KN" in cv.ini
    assert "e1f3" in rules.legal_moves(cv.key, cv.fen, [])  # royal knight jump


def test_invalid_configurations_are_explained(lib):
    with pytest.raises(VariantError) as e:
        compile_(lib, "4k3/8/8/8/8/8/8/C3K3 w - - 0 1", {"c": "camelrider"}, castling=False)
    assert any("Camel rider" in m and "ride" in m for m in e.value.errors)
    with pytest.raises(VariantError) as e:
        compile_(lib, "8/8/8/8/8/8/8/4K3 w - - 0 1", castling=False)
    assert any("Black must have exactly one royal" in m for m in e.value.errors)
    with pytest.raises(VariantError) as e:
        compile_(lib, "4k3/8/8/8/8/8/8/Z3K3 w - - 0 1", castling=False)
    assert any("'z'" in m for m in e.value.errors)


def test_castling_rights_are_sanitized(lib):
    cv = compile_(lib, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/SNBQKBNR w KQkq - 0 1", {"s": "shortrook"})
    assert cv.fen.split()[2] == "Kkq" and cv.warnings


def test_large_board(lib):
    spec = VariantSpec(width=10, height=8, fen="rlnbqkbnlr/pppppppppp/10/10/10/10/PPPPPPPPPP/RLNBQKBNLR w - - 0 1",
                       pieces={**STD, "l": "camel"}, rules=VariantRules(castling=False))
    cv = compile_variant(spec, lib.get)
    assert len(rules.legal_moves(cv.key, cv.fen, [])) > 20


def test_mirror_fen_swaps_armies_keeps_turn():
    m = mirror_fen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RXBQKBXR w KQkq - 0 1", 8, 8)
    assert m.startswith("rxbqkbxr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq")
