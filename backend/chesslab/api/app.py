"""The app itself: version, updates, quitting, and keeping other websites out."""
from __future__ import annotations

import os
import subprocess
import time
from typing import Callable, Optional
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import __version__, config

router = APIRouter(prefix="/api")

REPO = "julgarfield/custom-chess-sim"
RELEASES = os.environ.get("TEMPO_RELEASES", f"https://github.com/{REPO}/releases")
LATEST = os.environ.get("TEMPO_LATEST", f"https://api.github.com/repos/{REPO}/releases/latest")
CHECK_EVERY = 6 * 3600
LOCAL = {"localhost", "127.0.0.1", "::1", "testserver"}

on_quit: Optional[Callable[[], None]] = None  # set by the launcher, which owns the server
_latest: tuple[float, Optional[str]] = (0.0, None)


async def only_from_this_computer(request: Request, call_next):
    """Tempo listens on this computer only, but any web page could still send requests to it. Refuse
    ones that come from another site, or through a foreign host name (DNS rebinding)."""
    host = urlsplit(f"//{request.headers.get('host', '')}").hostname
    origin = request.headers.get("origin")
    if host not in LOCAL or (origin and urlsplit(origin).hostname not in LOCAL):
        return JSONResponse({"detail": "Tempo only answers this computer."}, status_code=403)
    return await call_next(request)


def newer(a: str, b: str) -> bool:
    def key(v: str) -> tuple:
        return tuple(int(x) if x.isdigit() else 0 for x in v.lstrip("v").split("-")[0].split("."))
    return key(a) > key(b)


@router.get("/version")
async def version(check: bool = False):
    """``check`` looks at GitHub for a newer release (at most every few hours)."""
    global _latest
    if check and time.time() - _latest[0] > CHECK_EVERY:
        found = None
        try:
            async with httpx.AsyncClient(timeout=6, follow_redirects=True) as http:
                r = await http.get(LATEST, headers={"User-Agent": "tempo-chess"})
            if r.status_code == 200:
                found = str(r.json().get("tag_name", "")).lstrip("v") or None
        except (httpx.HTTPError, ValueError):
            pass
        _latest = (time.time() if found else time.time() - CHECK_EVERY + 300, found or _latest[1])
    latest = _latest[1]
    return {"app": "tempo", "version": __version__, "installed": config.INSTALLED, "canQuit": on_quit is not None,
            "update": latest if latest and newer(latest, __version__) else None, "releases": RELEASES}


@router.post("/quit")
async def quit_app():
    if not on_quit:
        raise HTTPException(409, "Stop Tempo in the terminal it was started from.")
    on_quit()
    return {"ok": True}


@router.post("/update")
async def update():
    """Run the installer that came with this copy. It downloads the new version, then restarts Tempo."""
    if not config.INSTALLED:
        raise HTTPException(409, "This copy runs from the source code. Update it with git pull.")
    scripts, home = config.PROJECT_ROOT / "scripts", config.PROJECT_ROOT.parent
    env = {**os.environ, "TEMPO_UPDATE": "1", "TEMPO_HOME": str(home)}
    with open(home / "update.log", "w", encoding="utf-8") as out:
        if os.name == "nt":
            subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(scripts / "install.ps1")],
                             cwd=home, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                             creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
        else:
            subprocess.Popen(["/bin/bash", str(scripts / "install.sh")], cwd=home, env=env, stdin=subprocess.DEVNULL,
                             stdout=out, stderr=out, start_new_session=True)
    return {"ok": True}
