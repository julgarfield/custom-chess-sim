"""Start Tempo the way an app starts: one copy in the background, opened in the browser.

    python -m chesslab.launch              start if needed, then open the page
    python -m chesslab.launch --no-browser the same without opening the page
    python -m chesslab.launch --stop       stop the running copy
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

from . import __version__, config

PORT = int(os.environ.get("TEMPO_PORT", 8377))
NOTE = config.DATA_DIR / "running.json"


def call(port: int, path: str, method: str = "GET") -> Optional[dict]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a system proxy
    try:
        with opener.open(urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method), timeout=3) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


def running() -> Optional[tuple[int, dict]]:
    try:
        port = int(json.loads(NOTE.read_text(encoding="utf-8"))["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    v = call(port, "/api/version")
    return (port, v) if v and v.get("app") == "tempo" else None


def stop() -> None:
    now = running()
    if not now:
        return
    call(now[0], "/api/quit", "POST")
    for _ in range(60):
        if not _taken(now[0]):
            return
        time.sleep(0.25)
    raise SystemExit("The running copy of Tempo did not stop. Restart the computer and try again.")


def _taken(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def serve(port: int) -> None:
    import uvicorn

    from .api import app as app_api
    from .main import app

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="info", access_log=False,
                                           timeout_graceful_shutdown=3))

    def leave() -> None:
        server.should_exit = True

    app_api.on_quit = leave
    server.run()


def start() -> int:
    port = next((p for p in range(PORT, PORT + 20) if not _taken(p)), None)
    if port is None:
        raise SystemExit("Tempo could not find a free port.")
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    extra = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    # python.exe with a hidden console, not pythonw.exe: without one, every engine would open a window
    exe = str(Path(sys.executable).with_name("python.exe")) if os.name == "nt" else sys.executable
    log_path = config.DATA_DIR / "tempo.log"
    with open(log_path, "w", encoding="utf-8") as log:
        p = subprocess.Popen([exe, "-m", "chesslab.launch", "--serve", str(port)], cwd=config.BACKEND_DIR,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, **extra)
    for _ in range(240):
        if call(port, "/api/version"):
            NOTE.write_text(json.dumps({"port": port, "pid": p.pid}), encoding="utf-8")
            return port
        if p.poll() is not None:
            break
        time.sleep(0.25)
    raise SystemExit(f"Tempo did not start. Details are in {log_path}")


def main(args: list[str]) -> None:
    if args[:1] == ["--serve"]:
        return serve(int(args[1]))
    if "--stop" in args:
        return stop()
    now = running()
    if now and now[1]["version"] != __version__:
        stop()
        now = None
    port = now[0] if now else start()
    url = f"http://localhost:{port}"
    print(f"Tempo is running at {url}")
    if "--no-browser" not in args:
        webbrowser.open(url)


if __name__ == "__main__":
    main(sys.argv[1:])
