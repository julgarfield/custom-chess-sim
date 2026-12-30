"""Sign in with ChatGPT, and requests that use the person's own ChatGPT plan.

Follows OpenAI's flow for open-source, locally run apps (https://developers.openai.com/siwc):
OAuth with PKCE in the browser and a loopback callback, then the public Responses API with the
resulting access token. There is no API key and no server of ours in between.

Credentials live in one owner-only file in the user's config folder, outside the project and
outside the app's data folder. Tokens never reach the web page.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import json
import logging
import os
import secrets
import time
import uuid
from pathlib import Path
from typing import AsyncIterator, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import jwt

log = logging.getLogger("chesslab.chatgpt")

ISSUER = "https://auth.openai.com"
API = "https://api.openai.com/v1"
APP = "Tempo"
NEW_CLIENT = "dynamic_agent_client"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_SCOPE}"
CALLBACK = "/auth/callback"
SIGN_IN_SECONDS = 600
USAGE_URL = "https://chatgpt.com/settings/usage"
DEAD_TOKEN = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
              "refresh_token_invalidated", "refresh_token_reused"}


class ChatGPTError(Exception):
    """``code``: signin | plan | limit | retry | error. The page picks its buttons from it."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


SIGN_IN_AGAIN = "Your ChatGPT sign-in has ended. Sign in again to keep talking to the coach."


def failure(status: int, body: object) -> ChatGPTError:
    """Turn an OpenAI error (either documented shape) into something the user can act on."""
    err = body.get("error") if isinstance(body, dict) else None
    code = (err.get("code") or "") if isinstance(err, dict) else ""
    detail = (err.get("message") if isinstance(err, dict) else None) or (body.get("detail") if isinstance(body, dict) else None)
    if code == "subscription_sharing_usage_limit_exceeded" or (status == 429 and not code):
        return ChatGPTError("limit", "You've reached a usage limit on your ChatGPT plan, or the limit set for this app.")
    if code == "subscription_sharing_user_not_eligible":
        return ChatGPTError("plan", "This ChatGPT account can't be used in other apps. It may need a paid plan, or a workspace admin may have turned it off.")
    if code.startswith("chatpass_v2"):
        return ChatGPTError("plan", "ChatGPT plan use isn't allowed for this sign-in. Sign in again and allow Tempo to use your plan.")
    if status == 401 or code == "subscription_sharing_invalid_user":
        return ChatGPTError("signin", SIGN_IN_AGAIN)
    if status in (500, 502, 503, 504, 529) or code.endswith("_unavailable"):
        return ChatGPTError("retry", "ChatGPT is not available right now. Try again in a moment.")
    return ChatGPTError("error", f"ChatGPT refused the request: {str(detail or code or f'HTTP {status}')[:300]}")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class ChatGPT:
    def __init__(self, folder: Path, issuer: str = ISSUER, api: str = API):
        self.path = folder / "chatgpt.json"
        self.issuer, self.api = issuer, api
        self.data: dict = {}
        self._stamp: Optional[int] = None
        self._read()
        self._refreshing = asyncio.Lock()
        self._models: tuple[float, str, list[dict]] = (0.0, "", [])
        self._server: Optional[asyncio.base_events.Server] = None
        self._timer: Optional[asyncio.TimerHandle] = None
        self._attempt: Optional[dict] = None
        self.last_error: Optional[str] = None

    # ------------------------------------------------------------------ credential file
    def _read(self) -> None:
        """Load the file, again if another copy of the app has rewritten it (refresh tokens rotate)."""
        try:
            stamp = self.path.stat().st_mtime_ns
            if stamp != self._stamp:
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
                self._stamp = stamp
        except (OSError, ValueError):
            pass

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)
        self._stamp = self.path.stat().st_mtime_ns

    @property
    def account(self) -> Optional[dict]:
        a = self.data.get("account")
        return a if a and a.get("refresh_token") else None

    def _host_id(self) -> str:
        if not self.data.get("host_id"):
            self.data["host_id"] = f"urn:uuid:{uuid.uuid4()}"
            self._write()
        return self.data["host_id"]

    def status(self) -> dict:
        self._read()
        a = self.account
        return {
            "signedIn": bool(a), "email": a.get("email") if a else None,
            "planAllowed": bool(a) and PLAN_SCOPE in a.get("scopes", []),
            "pending": self._attempt is not None, "error": self.last_error,
            "remembered": None if a else (self.data.get("registration") or {}).get("email"),
            "welcomed": bool(self.data.get("welcomed")), "model": self.data.get("model"), "usageUrl": USAGE_URL,
        }

    def update(self, **values) -> None:
        self._read()
        self.data.update(values)
        self._write()

    # ------------------------------------------------------------------ signing in
    async def begin(self, return_to: str, other_account: bool = False) -> str:
        """Start listening for the callback and return the address to open in the browser."""
        await self.cancel()
        self._read()
        self.last_error = None
        reg = None if other_account else self.data.get("registration")
        host = self._host_id()
        self._server = await asyncio.start_server(self._callback, "127.0.0.1", 0)
        port = self._server.sockets[0].getsockname()[1]
        verifier = _b64(secrets.token_bytes(48))
        a = self._attempt = {
            "state": _b64(secrets.token_bytes(24)), "nonce": _b64(secrets.token_bytes(24)), "verifier": verifier,
            "redirect": f"http://127.0.0.1:{port}{CALLBACK}", "registration": reg, "return_to": return_to,
        }
        self._timer = asyncio.get_running_loop().call_later(SIGN_IN_SECONDS, self._expire)
        q = {
            "client_id": reg["client_id"] if reg else NEW_CLIENT, "ext_agent_host_id": host, "response_type": "code",
            "redirect_uri": a["redirect"], "scope": SCOPES, "resource": API, "state": a["state"], "nonce": a["nonce"],
            "code_challenge_method": "S256", "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
        }
        if reg:
            if reg.get("email"):
                q["login_hint"] = reg["email"]
            current = self.account
            if current and current.get("id_token") and current["client_id"] == reg["client_id"]:
                q["id_token_hint"] = current["id_token"]
                if PLAN_SCOPE not in current.get("scopes", []):
                    q["prompt"] = "consent"  # the user is turning plan use on after declining it
        else:
            q["agent_name_hint"] = APP
        return f"{self.issuer}/api/accounts/authorize?{urlencode(q)}"

    def _expire(self) -> None:
        self.last_error = "The sign-in took too long. Try again."
        self._close()

    def _close(self) -> None:
        if self._timer:
            self._timer.cancel()
        if self._server:
            self._server.close()
        self._server = self._timer = self._attempt = None

    async def cancel(self) -> None:
        self._close()

    async def _callback(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        status, title, text, back = 400, "Something went wrong", "", None
        try:
            line = (await asyncio.wait_for(reader.readline(), 10)).decode("latin-1").split()
            url = urlsplit(line[1]) if len(line) >= 2 and line[0] == "GET" else None
            a = self._attempt
            q = {k: v[0] for k, v in parse_qs(url.query).items()} if url else {}
            if not url or url.path != CALLBACK or not a:
                status, title = 404, "Nothing here"
            elif not hmac.compare_digest(q.get("state", "").encode(), a["state"].encode()):
                text = "This page doesn't belong to the sign-in Tempo started. Go back to Tempo and try again."
            else:
                back = a["return_to"]
                self._attempt = {**a, "state": secrets.token_hex(16)}  # one use only
                try:
                    await self._finish(a, q)
                    status, title, text = 200, "You're signed in", "You can close this tab and go back to Tempo."
                    self.last_error = None
                except ChatGPTError as e:
                    self.last_error = text = e.message
                except Exception:
                    log.exception("ChatGPT sign-in failed")
                    self.last_error = text = "The sign-in could not be completed. Try again."
                finally:
                    self._close()
        except (asyncio.TimeoutError, ConnectionError, ValueError):
            text = "The request could not be read."
        link = f'<p><a href="{html.escape(back)}">Back to Tempo</a></p>' if back else ""
        body = (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{title}</title>'
                '<style>body{background:#1c1a18;color:#f0eee9;font:17px/1.5 system-ui;display:grid;place-content:center;'
                'min-height:90vh;text-align:center;padding:20px}a{color:#8cc863}</style>'
                f"<h1>{title}</h1><p>{html.escape(text)}</p>{link}").encode()
        try:
            writer.write(f"HTTP/1.1 {status} OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {len(body)}\r\n"
                         "Cache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n".encode() + body)
            await writer.drain()
            writer.close()
        except ConnectionError:
            pass

    async def _finish(self, a: dict, q: dict) -> None:
        if q.get("error") == "access_denied":
            raise ChatGPTError("plan", "You didn't allow access, so nothing was connected.")
        if q.get("error") or not q.get("code"):
            raise ChatGPTError("error", "ChatGPT did not complete the sign-in. Try again.")
        if q.get("iss", self.issuer) != self.issuer:
            raise ChatGPTError("error", "The answer did not come from ChatGPT.")
        reg = a["registration"]
        client = reg["client_id"] if reg else q.get("client_id")
        if not client or client == NEW_CLIENT or q.get("client_id", client) != client:
            raise ChatGPTError("error", "ChatGPT did not finish registering Tempo. Try again.")
        async with httpx.AsyncClient(timeout=30) as http:
            t = await self._token(http, {"grant_type": "authorization_code", "client_id": client, "code": q["code"],
                                         "code_verifier": a["verifier"], "redirect_uri": a["redirect"], "resource": API})
            claims = await self._verify(http, t["id_token"], client, a["nonce"])
        if reg and reg.get("subject") != claims["sub"]:
            raise ChatGPTError("error", "That's a different ChatGPT account. Choose “Use a different account” to switch.")
        if not t.get("refresh_token"):
            raise ChatGPTError("error", "ChatGPT did not give Tempo a lasting sign-in. Try again.")
        self._read()
        who = {"client_id": client, "subject": claims["sub"], "email": claims.get("email", "")}
        self.data["registration"] = who
        self.data["account"] = {**who, "issuer": self.issuer, "ext_agent_host_id": self.data["host_id"], **self._tokens(t)}
        self._write()

    @staticmethod
    def _tokens(t: dict) -> dict:
        out = {"access_token": t["access_token"], "token_type": "Bearer", "saved_at": time.time(),
               "expires_at": time.time() + float(t.get("expires_in", 3600))}
        for k in ("refresh_token", "id_token"):
            if t.get(k):
                out[k] = t[k]
        if t.get("scope"):
            out["scopes"] = sorted(t["scope"].split())
        return out

    async def _token(self, http: httpx.AsyncClient, form: dict) -> dict:
        try:
            r = await http.post(f"{self.issuer}/api/accounts/oauth/token", data=form)
        except httpx.HTTPError:
            raise ChatGPTError("retry", "Can't reach ChatGPT. Check your internet connection.")
        if r.status_code == 200:
            return r.json()
        try:
            err = r.json().get("error")
            code = err.get("code") if isinstance(err, dict) else err
        except (ValueError, AttributeError):
            code = None
        if code in DEAD_TOKEN:
            raise ChatGPTError("signin", SIGN_IN_AGAIN)
        if r.status_code >= 500 or r.status_code == 429:
            raise ChatGPTError("retry", "ChatGPT is not available right now. Try again in a moment.")
        raise ChatGPTError("error", f"ChatGPT refused the sign-in ({code or r.status_code}).")

    async def _verify(self, http: httpx.AsyncClient, token: str, client: str, nonce: str) -> dict:
        try:
            keys = jwt.PyJWKSet.from_dict((await http.get(f"{self.issuer}/.well-known/jwks.json")).raise_for_status().json())
            key = keys[jwt.get_unverified_header(token)["kid"]]
            claims = jwt.decode(token, key.key, algorithms=["RS256", "ES256", "EdDSA"], audience=client, issuer=self.issuer,
                                leeway=60, options={"require": ["exp", "sub", "iss", "aud"]})
        except httpx.HTTPError:
            raise ChatGPTError("retry", "Can't reach ChatGPT. Check your internet connection.")
        except (jwt.PyJWTError, KeyError):
            raise ChatGPTError("error", "The sign-in from ChatGPT could not be verified.")
        if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
            raise ChatGPTError("error", "The sign-in from ChatGPT could not be verified.")
        return claims

    async def sign_out(self) -> bool:
        """Forget the tokens. Returns whether OpenAI confirmed that the session was ended."""
        await self.cancel()
        self._read()
        a, confirmed = self.account, False
        if a:
            async with httpx.AsyncClient(timeout=10) as http:
                for wait in (0, 1, 2):
                    await asyncio.sleep(wait)
                    try:
                        r = await http.post(f"{self.issuer}/api/accounts/oauth/revoke", data={
                            "token": a["refresh_token"], "token_type_hint": "refresh_token", "client_id": a["client_id"]})
                    except httpx.HTTPError:
                        continue
                    if r.status_code < 500:
                        confirmed = r.status_code == 200
                        break
        self.data.pop("account", None)
        self._write()
        self._models = (0.0, "", [])
        return confirmed

    # ------------------------------------------------------------------ using the plan
    async def access_token(self, force: bool = False) -> str:
        used = (self.account or {}).get("access_token")
        async with self._refreshing:  # refresh tokens rotate: one refresh at a time
            self._read()
            a = self.account
            if not a:
                raise ChatGPTError("signin", "Sign in with ChatGPT to talk to the coach.")
            if PLAN_SCOPE not in a.get("scopes", []):
                raise ChatGPTError("plan", "You're signed in, but Tempo isn't allowed to use your ChatGPT plan yet.")
            stale = a["expires_at"] < time.time() + 120 or (force and a["access_token"] == used)
            if stale:
                async with httpx.AsyncClient(timeout=30) as http:
                    try:
                        t = await self._token(http, {"grant_type": "refresh_token", "client_id": a["client_id"],
                                                     "refresh_token": a["refresh_token"], "resource": API})
                    except ChatGPTError as e:
                        if e.code == "signin":
                            self.data.pop("account", None)
                            self._write()
                        raise
                a.update(self._tokens(t))
                self._write()
            return a["access_token"]

    async def models(self) -> list[dict]:
        token = await self.access_token()
        at, sub, known = self._models
        subject = self.account["subject"]
        if known and sub == subject and time.time() - at < 3600:
            return known
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.get(f"{self.api}/models", headers={"Authorization": f"Bearer {token}"})
                if r.status_code == 401:
                    token = await self.access_token(force=True)
                    r = await http.get(f"{self.api}/models", headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError:
            raise ChatGPTError("retry", "Can't reach ChatGPT. Check your internet connection.")
        body = _json(r.content)
        if r.status_code != 200:
            raise failure(r.status_code, body)
        found = [{"id": m["slug"], "name": m.get("display_name") or m["slug"]}
                 for m in (body or {}).get("models", []) if m.get("visibility") == "list"]
        if not found:
            raise ChatGPTError("plan", "This ChatGPT account has no models available to other apps.")
        self._models = (time.time(), subject, found)
        return found

    async def model(self) -> str:
        """The chosen model, or the account's first one if that choice is not available to it."""
        ids = [m["id"] for m in await self.models()]
        chosen = self.data.get("model")
        return chosen if chosen in ids else ids[0]

    async def stream(self, instructions: str, messages: list[dict]) -> AsyncIterator[str]:
        """Text of one answer, piece by piece. Raises ChatGPTError unless the answer completes."""
        payload = {"model": await self.model(), "instructions": instructions, "input": messages, "store": False, "stream": True}
        token = await self.access_token()
        timeout = httpx.Timeout(20, read=180)
        try:
            async with httpx.AsyncClient(timeout=timeout) as http:
                for attempt in (0, 1):
                    async with http.stream("POST", f"{self.api}/responses", json=payload,
                                           headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"}) as r:
                        if r.status_code == 401 and attempt == 0:
                            token = await self.access_token(force=True)
                            continue
                        if r.status_code != 200:
                            log.warning("ChatGPT answered %s (request %s)", r.status_code, r.headers.get("x-request-id"))
                            raise failure(r.status_code, _json(await r.aread()))
                        async for ev in _events(r):
                            kind = ev.get("type")
                            if kind == "response.output_text.delta":
                                yield ev.get("delta", "")
                            elif kind == "response.completed":
                                return
                            elif kind == "response.failed":
                                raise failure(0, {"error": (ev.get("response") or {}).get("error")})
                            elif kind == "error":
                                raise failure(0, {"error": ev.get("error") or ev})
                            elif kind == "response.incomplete":
                                raise ChatGPTError("retry", "ChatGPT stopped before finishing its answer. Try again.")
                        raise ChatGPTError("retry", "The connection to ChatGPT was cut off. Try again.")
        except httpx.HTTPError:
            raise ChatGPTError("retry", "The connection to ChatGPT was cut off. Try again.")


def _json(raw: bytes) -> Optional[dict]:
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else None
    except ValueError:
        return None


async def _events(r: httpx.Response) -> AsyncIterator[dict]:
    data: list[str] = []
    async for line in r.aiter_lines():
        if line.startswith("data:"):
            data.append(line[5:].strip())
        elif not line and data:
            ev = _json("\n".join(data).encode())
            data = []
            if ev:
                yield ev
    if data and (ev := _json("\n".join(data).encode())):
        yield ev
