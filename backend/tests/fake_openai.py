"""A stand-in for OpenAI's sign-in and Responses API, following the documented flow.

Used by the tests, and runnable for trying the app without a ChatGPT account:
    uv run python -m tests.fake_openai   (then start Tempo with TEMPO_FAKE_OPENAI=http://127.0.0.1:8399)
"""
import base64
import hashlib
import json
import socket
import sys
import threading
import time
from urllib.parse import parse_qs, urlencode

import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse

ANSWER = ("Your idea of putting the knight on a better square makes sense. The trouble is that it leaves the piece on **d4** "
          "loose, and White can simply take it. What did you expect White to play next?")


class Fake:
    def __init__(self, port: int = 0):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.app = FastAPI()
        self.codes: dict[str, dict] = {}
        self.access, self.refresh = "", ""
        self.n = 0
        self.requests: list[dict] = []
        self.authorizations: list[dict] = []
        self.revoked: list[str] = []
        self.answer, self.fail, self.deny = ANSWER, None, False
        self.scope, self.subject, self.bad_nonce, self.delay = None, "user-1", False, 0.0
        self._routes()
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error"))

    def start(self):
        threading.Thread(target=self.server.run, daemon=True).start()
        while not self.server.started:
            time.sleep(0.02)
        return self

    def tokens(self, client: str, nonce: str, scope: str) -> dict:
        self.n += 1
        self.access, self.refresh = f"access-{self.n}", f"refresh-{self.n}"
        now = int(time.time())
        idt = jwt.encode({"iss": self.url, "sub": self.subject, "aud": client, "exp": now + 3600, "iat": now, "email": "player@example.com",
                          "nonce": "wrong" if self.bad_nonce else nonce}, self.key, "RS256", {"kid": "k1"})
        return {"access_token": self.access, "refresh_token": self.refresh, "id_token": idt, "token_type": "Bearer",
                "expires_in": 3600, "scope": scope}

    def _routes(self):
        app = self.app

        @app.get("/.well-known/jwks.json")
        def jwks():
            return {"keys": [{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key())), "kid": "k1", "alg": "RS256"}]}

        @app.get("/api/accounts/authorize")
        def authorize(request: Request):
            q = dict(request.query_params)
            self.authorizations.append(q)
            assert q["code_challenge_method"] == "S256" and q["ext_agent_host_id"].startswith("urn:uuid:")
            assert q["redirect_uri"].startswith("http://127.0.0.1:")
            if self.deny:
                return RedirectResponse(f"{q['redirect_uri']}?{urlencode({'error': 'access_denied', 'state': q['state']})}")
            new = q["client_id"] == "dynamic_agent_client"
            client = "oaiapp_test" if new else q["client_id"]
            code = f"code-{len(self.codes)}"
            self.codes[code] = {**q, "client": client}
            back = {"code": code, "state": q["state"], **({"client_id": client} if new else {})}
            return RedirectResponse(f"{q['redirect_uri']}?{urlencode(back)}")

        @app.post("/api/accounts/oauth/token")
        async def token(request: Request):
            f = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
            if f["grant_type"] == "refresh_token":
                if f["refresh_token"] != self.refresh:
                    return JSONResponse({"error": "invalid_grant"}, 400)
                t = self.tokens(f["client_id"], "", "")
                return {k: t[k] for k in ("access_token", "refresh_token", "expires_in")}
            c = self.codes.pop(f["code"], None)
            digest = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if not c or digest != c["code_challenge"] or f["client_id"] != c["client"] or f["redirect_uri"] != c["redirect_uri"]:
                return JSONResponse({"error": "invalid_grant"}, 400)
            return self.tokens(c["client"], c["nonce"], self.scope or c["scope"])

        @app.post("/api/accounts/oauth/revoke")
        async def revoke(request: Request):
            self.revoked.append(parse_qs((await request.body()).decode())["token"][0])
            return Response()

        def allowed(request: Request) -> bool:
            return request.headers.get("authorization") == f"Bearer {self.access}"

        @app.get("/v1/models")
        def models(request: Request):
            if not allowed(request):
                return JSONResponse({"detail": "unauthorized"}, 401)
            return {"models": [{"slug": "gpt-main", "display_name": "GPT Main", "visibility": "list"},
                               {"slug": "gpt-quick", "display_name": "GPT Quick", "visibility": "list"},
                               {"slug": "hidden", "display_name": "Hidden", "visibility": "hide"}]}

        @app.post("/v1/responses")
        async def responses(request: Request):
            body = await request.json()
            self.requests.append(body)
            if not allowed(request):
                return JSONResponse({"detail": "unauthorized"}, 401)
            assert body["store"] is False and body["stream"] is True
            assert set(body) == {"model", "instructions", "input", "store", "stream"}  # the route rejects most other fields
            if self.fail and self.fail != "midway":
                return JSONResponse({"error": {"code": self.fail, "message": "no"}}, 429 if "limit" in self.fail else 403)

            def events():
                for i in range(0, len(self.answer), 7):
                    time.sleep(self.delay)
                    yield f"event: response.output_text.delta\ndata: {json.dumps({'type': 'response.output_text.delta', 'delta': self.answer[i:i + 7]})}\n\n"
                    if self.fail == "midway":
                        err = {"type": "response.failed", "response": {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}}
                        yield f"data: {json.dumps(err)}\n\n"
                        return
                yield f"data: {json.dumps({'type': 'response.completed', 'response': {}})}\n\n"

            return StreamingResponse(events(), media_type="text/event-stream")


if __name__ == "__main__":
    f = Fake(int(sys.argv[1]) if len(sys.argv) > 1 else 8399)
    f.delay = 0.03
    f.answer += "\n<habit>You plan your own move before checking what the last one left loose</habit>"
    print(f"Fake OpenAI at {f.url}")
    f.server.run()
