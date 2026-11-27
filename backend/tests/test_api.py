"""HTTP API smoke tests (isolated data directory)."""
import os
import tempfile
import time

import pytest

os.environ.setdefault("CHESSLAB_DATA_DIR", tempfile.mkdtemp(prefix="chesslab-test-"))

from fastapi.testclient import TestClient  # noqa: E402

from chesslab import config  # noqa: E402
from chesslab.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


def test_pieces_seeded_and_crud(client):
    ids = [p["id"] for p in client.get("/api/pieces").json()]
    assert {"pawn", "king", "archbishop", "camel"} <= set(ids)
    r = client.post("/api/pieces", json={"name": "Wide Knight", "letter": "w", "betza": "fsN"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    r = client.post("/api/pieces", json={"name": "Bad", "letter": "y", "betza": "CC"})
    assert r.status_code == 422 and "ride" in r.json()["detail"]["errors"][0]
    r = client.post("/api/pieces", json={"name": "Bad letter", "letter": "q", "betza": "W"})
    assert r.status_code == 422
    assert client.put("/api/pieces/pawn", json={"name": "x", "letter": "p", "betza": "W"}).status_code == 400
    assert client.delete(f"/api/pieces/{pid}").json()["ok"]


def test_analyze_and_compose(client):
    a = client.post("/api/betza/analyze", json={"betza": "mQcN", "origin": "d4"}).json()
    assert a["ok"] and "d8" in a["moves"] and "e6" in a["captureReach"] and "d8" not in a["captureReach"]
    bad = client.post("/api/betza/analyze", json={"betza": "pN"}).json()
    assert not bad["ok"]
    c = client.post("/api/betza/compose", json={"components": [{"atom": [1, 0], "kind": "ride", "range": 3, "vectors": []}]}).json()
    assert c == {"ok": True, "betza": "R3"}


def test_variant_compile_errors_are_reported(client):
    r = client.post("/api/variants/compile", json={"fen": "8/8/8/8/8/8/8/8 w - - 0 1"})
    assert r.status_code == 422 and r.json()["detail"]["errors"]


@pytest.mark.skipif(config.engine_path() is None, reason="engine not installed")
def test_game_flow_vs_engine(client):
    v = client.get("/api/variants/archbishop-knights").json()
    g = client.post("/api/games", json={"variant": v, "white": {"kind": "human"},
                                       "black": {"kind": "engine", "engine": {"movetimeMs": 100}}, "analysis": False}).json()
    gid = g["id"]
    assert client.post(f"/api/games/{gid}/move", json={"uci": "e2e5"}).status_code == 400
    g = client.post(f"/api/games/{gid}/move", json={"uci": "b1c3"}).json()
    assert g["moves"][0]["san"].startswith("A")
    for _ in range(50):
        g = client.get(f"/api/games/{gid}").json()
        if len(g["moves"]) == 2:
            break
        time.sleep(0.1)
    assert len(g["moves"]) == 2 and g["turn"] == "white"
    g = client.post(f"/api/games/{gid}/undo").json()
    assert len(g["moves"]) == 0 and g["redo"] == 2
    g = client.post(f"/api/games/{gid}/redo").json()
    assert len(g["moves"]) == 2
    assert "[Variant" in client.get(f"/api/games/{gid}/pgn").text
