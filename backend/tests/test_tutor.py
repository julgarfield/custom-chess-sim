"""AI coach: ChatGPT sign-in, plan requests, engine-grounded context, conversations and app endpoints."""
import json
import os
import stat
import tempfile
import time

import chess
import httpx
import pytest

os.environ.setdefault("CHESSLAB_DATA_DIR", tempfile.mkdtemp(prefix="chesslab-test-"))
os.environ["TEMPO_CONFIG_DIR"] = tempfile.mkdtemp(prefix="tempo-config-")

from fastapi.testclient import TestClient  # noqa: E402

from chesslab import config  # noqa: E402
from chesslab.api import app as app_api  # noqa: E402
from chesslab.api.deps import state  # noqa: E402
from chesslab.coach import tutor  # noqa: E402
from chesslab.coach.chatgpt import failure  # noqa: E402
from chesslab.main import create_app  # noqa: E402

from .fake_openai import Fake  # noqa: E402

needs_engine = pytest.mark.skipif(config.engine_path() is None, reason="engine not installed")
PGN = '[White "Ann"]\n[Black "Ben"]\n[WhiteElo "1100"]\n[Result "0-1"]\n\n1. e4 e5 2. Nf3 Nc6 3. Nxe5 Nxe5 4. d4 Ng6 0-1\n'


@pytest.fixture(scope="module")
def fake():
    return Fake().start()


@pytest.fixture(scope="module")
def client(fake):
    os.environ["TEMPO_FAKE_OPENAI"] = fake.url
    with TestClient(create_app()) as c:
        yield c
    del os.environ["TEMPO_FAKE_OPENAI"]


@pytest.fixture(autouse=True)
def reset(fake):
    fake.fail, fake.deny, fake.scope, fake.bad_nonce, fake.subject = None, False, None, False, "user-1"


def sign_in(client, **body):
    url = client.post("/api/chatgpt/signin", json=body, headers={"origin": "http://localhost:5173"}).json()["url"]
    page = httpx.get(url, follow_redirects=True)
    return page, client.get("/api/chatgpt").json()


def ask(client, message, **about):
    r = client.post("/api/tutor/ask", json={"about": about, "message": message})
    assert r.status_code == 200, r.text
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def said(events):
    return "".join(e["text"] for e in events if e["type"] == "delta")


# ------------------------------------------------------------------------------- account
def test_nothing_works_signed_out(client):
    assert client.get("/api/chatgpt").json()["signedIn"] is False
    assert client.get("/api/chatgpt/models").status_code == 401
    assert ask(client, "hi", kind="analysis")[-1]["code"] == "signin"


def test_declining_and_tampering_connect_nothing(client, fake):
    fake.deny = True
    page, st = sign_in(client)
    assert page.status_code == 400 and not st["signedIn"] and "didn't allow" in st["error"] and not st["pending"]
    fake.deny, fake.bad_nonce = False, True
    page, st = sign_in(client)
    assert not st["signedIn"] and "verified" in st["error"]
    fake.bad_nonce = False
    url = client.post("/api/chatgpt/signin", json={}).json()["url"]
    back = httpx.URL(url).params["redirect_uri"]
    assert httpx.get(back, params={"code": "x", "state": "guess"}).status_code == 400
    assert client.get("/api/chatgpt").json()["pending"] is True  # a forged callback doesn't end the real attempt
    client.post("/api/chatgpt/cancel")


def test_sign_in_keeps_tokens_private(client, fake):
    page, st = sign_in(client, returnTo="/settings")
    assert "signed in" in page.text and "http://localhost:5173/settings" in page.text
    assert st["signedIn"] and st["planAllowed"] and st["email"] == "player@example.com"
    first = fake.authorizations[-1]
    assert first["agent_name_hint"] == "Tempo" and "chatgpt.tokens.use.direct" in first["scope"]
    path = config.private_dir() / "chatgpt.json"
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert config.DATA_DIR not in path.parents
    assert "access-" not in json.dumps(st) and "refresh-" not in json.dumps(st)
    m = client.get("/api/chatgpt/models").json()
    assert [x["id"] for x in m["models"]] == ["gpt-main", "gpt-quick"] and m["selected"] == "gpt-main"


def test_tokens_are_refreshed_and_rotated(client, fake):
    gpt = state().tutor.chatgpt
    old = fake.refresh
    gpt.data["account"]["expires_at"] = time.time() - 5
    gpt._write()
    assert said(ask(client, "hello", kind="analysis"))
    assert fake.refresh != old and gpt.account["refresh_token"] == fake.refresh
    assert "chatgpt.tokens.use.direct" in gpt.account["scopes"]  # kept when the refresh doesn't repeat them
    fake.access = "changed-on-the-server"  # rejected early: refresh once and carry on
    assert said(ask(client, "hello again", kind="analysis"))


# ------------------------------------------------------------------------------- conversations
@needs_engine
def test_review_talk_is_grounded_and_remembered(client, fake):
    gid = client.post("/api/library/import", json={"source": "pgn", "pgn": PGN, "color": "white"}).json()["first"]
    for _ in range(300):
        if client.get(f"/api/library/{gid}").json()["analysisState"] == "done":
            break
        time.sleep(0.1)
    about = {"kind": "review", "id": gid, "ply": 5}
    fake.answer = "You saw the pawn was free. Look at who guards it.\n<habit>You grab material without counting defenders</habit>"
    ev = ask(client, "I thought the pawn was free. Was d4 or bb5 better?", **about)
    assert said(ev).strip() == "You saw the pawn was free. Look at who guards it."
    assert ev[-1]["habit"]["text"] == "You grab material without counting defenders" and ev[-1]["habit"]["ply"] == 5
    sent = fake.requests[-1]["input"]
    ctx = next(m["content"] for m in sent if m["role"] == "developer")
    for part in ("3.Nxe5", "blunder", "3...Nxe5", "own", "about 1100", "White: king e1", "- 3.d4", "- 3.Bb5"):
        assert part in ctx, part
    assert sent[-1] == {"role": "user", "content": "I thought the pawn was free. Was d4 or bb5 better?"}
    # the same talk continues, and a habit is noted only once
    ev = ask(client, "ok", **about)
    assert ev[-1]["habit"] is None and "already noted: You grab material" in fake.requests[-1]["input"][-2]["content"]
    assert fake.requests[-1]["input"][0]["content"].startswith("[About 3.Nxe5]")
    msgs = client.post("/api/tutor/thread", json=about).json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"] * 2 and "<habit>" not in json.dumps(msgs)
    hid = client.get("/api/tutor/habits").json()[0]["id"]
    assert client.delete(f"/api/tutor/habits/{hid}").json() == []

    # a training position doesn't give the answer away before it is solved
    item = client.get("/api/training/mistakes").json()[0]
    ask(client, "give me a hint", kind="mistake", id=item["id"])
    assert "NOT found the answer yet" in fake.requests[-1]["input"][-2]["content"]
    ask(client, "why?", kind="mistake", id=item["id"], revealed=True)
    assert "NOT found" not in fake.requests[-1]["input"][-2]["content"]

    client.delete(f"/api/library/{gid}")
    assert state().tutor.thread(f"game-{gid}").messages == []


@needs_engine
def test_talk_during_a_game_and_on_a_side_line(client, fake):
    human, bot = {"kind": "human"}, {"kind": "engine", "engine": {"elo": 800, "movetimeMs": 50}}
    g = client.post("/api/games", json={"white": human, "black": bot}).json()
    ask(client, "what should I think about?", kind="play", id=g["id"])
    assert "still going" in fake.requests[-1]["input"][-2]["content"]
    ask(client, "and this?", kind="analysis", baseFen=chess.STARTING_FEN, line=["f2f3", "e7e5", "g2g4"])
    ctx = fake.requests[-1]["input"][-2]["content"]
    assert "2.g4" in ctx and "Black has forced mate in 1" in ctx
    bad = client.post("/api/tutor/ask", json={"about": {"kind": "analysis", "line": ["e2e5"], "baseFen": chess.STARTING_FEN}, "message": "x"})
    assert bad.status_code == 400


def test_errors_are_explained_and_not_saved(client, fake):
    client.post("/api/tutor/clear", json={"kind": "analysis"})
    fake.fail = "subscription_sharing_usage_limit_exceeded"
    assert ask(client, "hi", kind="analysis")[-1]["code"] == "limit"
    assert client.post("/api/tutor/thread", json={"kind": "analysis"}).json()["messages"] == []
    fake.fail = "midway"
    assert ask(client, "hi", kind="analysis")[-1]["code"] == "limit"
    assert failure(403, {"error": {"code": "subscription_sharing_user_not_eligible"}}).code == "plan"
    assert failure(503, {"detail": "x"}).code == "retry" and failure(401, None).code == "signin"


def test_moves_named_in_plain_text():
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq - 0 1")
    found = [b.san(m) for _, m in tutor.mentioned("I wanted nf3, then qh5+ or bxf7. Not Ke4 or bed", [b])]
    assert found == ["Nf3", "Qh5", "Bxf7+"]


def test_habit_tag_never_shows_while_streaming():
    f = tutor.HabitFilter()
    out = "".join(f.feed(x) for x in ["a < b <ha", "bit>You ru", "sh</habit>"]) + f.feed("", final=True)
    assert out == "a < b " and f.habit == "You rush" and f.text == "a < b"


# ------------------------------------------------------------------------------- signing out, and the app itself
def test_sign_out_and_back_in(client, fake):
    r = client.post("/api/chatgpt/signout").json()
    assert not r["signedIn"] and r["confirmed"] and r["remembered"] == "player@example.com" and fake.revoked
    assert "refresh-" not in (config.private_dir() / "chatgpt.json").read_text(encoding="utf-8")
    _, st = sign_in(client)
    again = fake.authorizations[-1]
    assert st["signedIn"] and again["client_id"] == "oaiapp_test" and "agent_name_hint" not in again
    fake.subject = "someone-else"
    _, st = sign_in(client)
    assert "different ChatGPT account" in st["error"]
    _, st = sign_in(client, otherAccount=True)
    assert st["signedIn"] and state().tutor.chatgpt.account["subject"] == "someone-else"
    fake.scope = "openid email offline_access"
    _, st = sign_in(client)
    assert st["signedIn"] and not st["planAllowed"]
    assert ask(client, "hi", kind="analysis")[-1]["code"] == "plan"


def test_other_websites_are_refused(client):
    assert client.post("/api/chatgpt/signout", headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/version", headers={"host": "evil.example"}).status_code == 403
    assert client.get("/api/version", headers={"origin": "http://localhost:5173"}).status_code == 200


def test_version_order_and_source_copies_dont_self_update(client):
    assert app_api.newer("v0.10.0", "0.9.3") and not app_api.newer("0.3.0", "0.3.0")
    assert client.post("/api/update").status_code == 409 and client.post("/api/quit").status_code == 409
