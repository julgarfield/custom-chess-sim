"""Coach: openings, explanations, PGN import, game review, training and insights."""
import os
import tempfile
import time

import chess
import pytest

os.environ.setdefault("CHESSLAB_DATA_DIR", tempfile.mkdtemp(prefix="chesslab-test-"))

from fastapi.testclient import TestClient  # noqa: E402

from chesslab import config  # noqa: E402
from chesslab.coach import explain as ex  # noqa: E402
from chesslab.coach import insights, library, openings, training  # noqa: E402
from chesslab.main import create_app  # noqa: E402

needs_engine = pytest.mark.skipif(config.engine_path() is None, reason="engine not installed")

SCHOLARS = """[Event "Casual"]
[Site "local"]
[Date "2026.12.01"]
[White "Ann"]
[Black "Ben"]
[Result "1-0"]

1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0
"""


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def cp(v):
    return {"cp": v, "mate": None}


def tell(fen, move, best, best_line, reply_line, label="blunder", before=cp(0), after=cp(0), ply=30):
    return ex.explain(chess.Board(fen), move, label, best, best_line, reply_line, before, after, 0.5, 0.2, ply)


# ------------------------------------------------------------------------------- openings
def test_every_book_line_and_lesson_is_legal():
    names, known = openings._index()
    assert len(names) > 100 and len(known) > len(names)
    for lesson in openings.LESSONS:
        full = openings.lesson_public(lesson, full=True)
        assert len(full["steps"]) == len(lesson.line)
        mine = [s for i, s in enumerate(full["steps"]) if (i % 2 == 0) == (lesson.side == "white")]
        assert all(s["uci"] in s["legal"] for s in full["steps"])
        assert len(mine) >= 5


def test_opening_detection_uses_deepest_name_and_transpositions():
    d = openings.detect(chess.STARTING_FEN, ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "a2a3"])
    assert d["name"] == "Italian Game: Giuoco Piano" and d["ply"] == 6
    t = openings.detect(chess.STARTING_FEN, ["c2c4", "e7e6", "d2d4", "d7d5"])
    assert t["name"] == "Queen's Gambit Declined"
    assert openings.detect("4k3/8/8/8/8/8/8/4K2R w K - 0 1", ["h1h2"]) is None


# ------------------------------------------------------------------------------- explanations
def test_explains_hanging_piece():
    # the knight leaves c3, where it was protecting the bishop on d5
    fen = "3rk3/8/8/3B4/8/2N5/8/4K3 w - - 0 1"
    e = tell(fen, "c3a4", "d5b3", ["d5b3"], ["d8d5"])
    assert e["themes"] == ["hanging-piece"]
    assert "bishop on d5 undefended" in e["text"] and "Rxd5" in e["text"]


def test_explains_missed_fork_only_when_it_wins_material():
    fen = "r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1"
    e = tell(fen, "d5e3", "d5c7", ["d5c7", "e8d7", "c7a8"], ["a8a1"], label="mistake")
    assert e["themes"] == ["fork"] and "forks the king on e8 and the rook on a8" in e["better"]
    quiet = tell(fen, "d5e3", "d5c7", ["d5c7", "e8d7"], ["a8a1"], label="mistake")
    assert "fork" not in quiet["themes"] and "forks" not in quiet["better"]


def test_explains_mates():
    start = chess.Board()
    for m in ("f2f3", "e7e5"):
        start.push_uci(m)
    e = tell(start.fen(), "g2g4", "d2d4", ["d2d4"], ["d8h4"], after={"cp": None, "mate": -1}, ply=2)
    assert e["themes"] == ["allowed-mate"] and "Qh4#" in e["text"]
    m = tell("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "g1f1", "a1a8", ["a1a8"], ["h7h6"],
             before={"cp": None, "mate": 1}, after=cp(500))
    assert m["themes"] == ["missed-mate"] and m["better"] == "Ra8# is checkmate."


def test_pin_skewer_and_discovery_geometry():
    pin = chess.Board("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1")
    assert ex.motif(pin, chess.Move.from_uci("f1b5"))[0] == "pin"
    skewer = chess.Board("4q3/8/4k3/8/8/8/8/R5K1 w - - 0 1")
    assert ex.motif(skewer, chess.Move.from_uci("a1e1"))[0] == "skewer"
    disc = chess.Board("4q1k1/8/8/8/4N3/8/8/4R1K1 w - - 0 1")
    assert ex.motif(disc, chess.Move.from_uci("e4c3"))[0] == "discovered-attack"


def test_settled_gain_ignores_unfinished_exchanges():
    # RxN is answered by PxR: the exchange must be counted to its end
    b = chess.Board("4k3/2p5/3n4/8/8/8/8/3RK3 w - - 0 1")
    assert ex.settled_gain(b, ["d1d6", "c7d6", "e1e2"], chess.WHITE) == 3 - 5
    assert ex.settled_gain(b, ["d1d6"], chess.WHITE) == 0


# ------------------------------------------------------------------------------- PGN
def test_pgn_import_sides_ids_and_errors():
    games, skipped = library.parse_pgn(SCHOLARS + "\n" + SCHOLARS.replace("Ann", "Zoe"), "pgn", {"ben"})
    assert not skipped and [g.userColor for g in games] == ["black", "black"]
    assert games[0].id != games[1].id and games[0].reason == "checkmate"
    assert library.parse_pgn(SCHOLARS, "pgn", set())[0][0].id == games[0].id
    bad, why = library.parse_pgn('[Variant "Atomic"]\n\n1. e4 e5 *', "pgn", set())
    assert not bad and "only standard chess" in why[0]
    bad, why = library.parse_pgn("1. e4 e5 2. Ke3 *", "pgn", set())
    assert not bad and why
    again, _ = library.parse_pgn(library.to_pgn(games[0]), "pgn", set())
    assert [m.uci for m in again[0].moves] == [m.uci for m in games[0].moves]


# ------------------------------------------------------------------------------- training data
def test_drills_are_legal_and_lichess_puzzle_parses():
    for d in training.DRILLS:
        b = chess.Board(d.fen)
        assert b.is_valid() and not b.is_game_over(), d.id
        assert ("white" if b.turn else "black") == d.side
    raw = {"game": {"pgn": "e4 e5 Bc4 Nc6 Qh5 Nf6"},
           "puzzle": {"id": "x", "initialPly": 5, "rating": 600, "themes": ["mateIn1"], "solution": ["h5f7"]}}
    p = training.parse_tactic(raw, "mateIn1")
    assert p["side"] == "white" and p["lastMove"] == "g8f6" and p["steps"][0]["alsoOk"] == ["h5f7"]


def wait_done(client, gid, secs=60):
    for _ in range(secs * 5):
        g = client.get(f"/api/library/{gid}").json()
        if g["analysisState"] in ("done", "error"):
            return g
        time.sleep(0.2)
    raise AssertionError("analysis did not finish")


@needs_engine
def test_import_review_train_and_insights(client):
    r = client.post("/api/library/import", json={"source": "pgn", "pgn": SCHOLARS, "color": "black"}).json()
    gid = r["added"][0]
    g = wait_done(client, gid)
    assert g["analysisState"] == "done", g["analysisError"]
    a = g["analysis"]
    assert len(a["moves"]) == 7 and len(a["scores"]) == 8
    nf6 = a["moves"][5]
    assert nf6["label"] == "blunder" and "Qxf7#" in nf6["coach"]["text"] and nf6["coach"]["themes"] == ["allowed-mate"]
    assert a["moves"][0]["label"] == "book" and "checkmate" in a["moves"][6]["coach"]["text"]
    assert client.post("/api/library/import", json={"source": "pgn", "pgn": SCHOLARS}).json()["duplicates"] == 1

    items = client.get("/api/training/mistakes", params={"game": gid}).json()
    assert [i["playedSan"] for i in items] == ["Nf6"]
    iid, fen = items[0]["id"], items[0]["fen"]
    assert client.post("/api/position/judge", json={"fen": fen, "move": items[0]["best"]}).json()["correct"]
    wrong = client.post("/api/position/judge", json={"fen": fen, "move": "g8f6"}).json()
    assert not wrong["correct"] and wrong["label"] == "blunder"
    done = client.post(f"/api/training/mistakes/{iid}/result", json={"success": True}).json()
    assert done["box"] == 1 and done["dueAt"] > time.time() + 80000
    assert iid not in [i["id"] for i in client.get("/api/training/mistakes").json()]
    lapsed = client.post(f"/api/training/mistakes/{iid}/result", json={"success": False}).json()
    assert lapsed["box"] == 0

    ins = client.get("/api/insights").json()
    assert ins["analysed"] == 1 and ins["themes"][0]["id"] == "allowed-mate" and ins["results"]["black"]["loss"] == 1

    # reviewing from the other side replaces the training set
    client.patch(f"/api/library/{gid}", json={"userColor": "white"})
    white_items = client.get("/api/training/mistakes", params={"game": gid}).json()
    assert iid not in [i["id"] for i in white_items] and all(" w " in i["fen"] for i in white_items)
    client.delete(f"/api/library/{gid}")
    assert client.get(f"/api/library/{gid}").status_code == 404


@needs_engine
def test_resigned_game_is_saved_for_review(client):
    g = client.post("/api/games", json={"white": {"kind": "human"}, "black": {"kind": "engine", "engine": {"movetimeMs": 50}},
                                        "analysis": False}).json()
    client.post(f"/api/games/{g['id']}/move", json={"uci": "e2e4"})
    time.sleep(0.6)
    over = client.post(f"/api/games/{g['id']}/resign").json()
    assert over["status"]["result"] == "0-1" and over["status"]["reason"] == "resignation"
    sid = client.post(f"/api/games/{g['id']}/save", json={"opponent": "Bot"}).json()["id"]
    saved = client.get(f"/api/library/{sid}").json()
    assert saved["black"] == "Bot" and saved["userColor"] == "white" and saved["outcome"] == "loss"
    back = client.post(f"/api/games/{g['id']}/undo").json()
    assert not back["status"]["over"]


def test_position_endpoint_rejects_illegal_input(client):
    assert client.post("/api/position", json={"fen": "nonsense"}).status_code == 400
    assert client.post("/api/position", json={"fen": chess.STARTING_FEN, "move": "e2e5"}).status_code == 400
    ok = client.post("/api/position", json={"fen": chess.STARTING_FEN, "move": "e2e4"}).json()
    assert ok["san"] == "e4" and ok["turn"] == "black" and len(ok["legal"]) == 20


def _online(n: int, start: int = 1_790_000_000) -> dict:
    """A chess.com game as its API gives it. Game ``n`` is played n hours after ``start``."""
    at = start + n * 3600
    stamp = time.gmtime(at)
    pgn = (f'[White "Newbie_{n}"]\n[Black "ImportMe"]\n[Result "1-0"]\n[Link "https://www.chess.com/game/live/{10**9 + n}"]\n'
           f'[UTCDate "{time.strftime("%Y.%m.%d", stamp)}"]\n[UTCTime "{time.strftime("%H:%M:%S", stamp)}"]\n\n1. e4 e5 1-0\n')
    return {"rules": "chess", "pgn": pgn, "end_time": at + 600, "month": time.strftime("%Y/%m", stamp)}


def test_import_new_continues_from_the_newest_game(client, monkeypatch):
    import httpx

    site: list[dict] = [_online(n) for n in range(12)]
    down = False

    def answer(req: httpx.Request) -> httpx.Response:
        base = "https://api.chess.com/pub/player/importme/games/"
        if down:
            return httpx.Response(503)
        if req.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": [base + m for m in sorted({g["month"] for g in site})]})
        return httpx.Response(200, json={"games": [g for g in site if str(req.url).endswith(g["month"])]})

    real = httpx.AsyncClient
    monkeypatch.setattr(library.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    before = client.get("/api/profile").json()
    new = lambda: client.post("/api/library/import/new")  # noqa: E731
    added: list[str] = []
    try:
        client.put("/api/profile", json={**before, "chesscom": "", "lichess": ""})
        assert new().status_code == 400  # no username yet
        client.put("/api/profile", json={**before, "chesscom": "ImportMe", "lichess": ""})

        first = new().json()  # nothing to continue from: the last ten
        added += first["added"]
        assert len(first["added"]) == 10 and not first["more"]
        assert new().json()["added"] == []

        # an older game the user deleted stays deleted; new ones arrive, across a month boundary too
        oldest = min(added, key=lambda i: client.get(f"/api/library/{i}").json()["playedAt"])
        client.delete(f"/api/library/{oldest}")
        added.remove(oldest)
        site += [_online(12), _online(24 * 40)]
        r = new().json()
        added += r["added"]
        assert len(r["added"]) == 2 and client.get(f"/api/library/{r['added'][0]}").json()["userColor"] == "black"

        # more than one import can hold: the oldest come first, so clicking again leaves no gap
        site += [_online(24 * 40 + n) for n in range(1, 121)]
        r = new().json()
        added += r["added"]
        assert r["more"]
        r2 = new().json()
        added += r2["added"]
        assert len(r["added"]) + len(r2["added"]) == 120 and not r2["more"]

        down = True
        assert new().status_code == 400
    finally:
        for i in added:
            client.delete(f"/api/library/{i}")
        client.put("/api/profile", json=before)
