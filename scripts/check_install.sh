#!/usr/bin/env bash
# Installs release/tempo-<platform>.tar.gz into a temporary folder the way a user would, then updates
# from inside the app, and checks that everything works and that data is kept.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLATFORM="$1"
TMP="$(mktemp -d)"
PY="$(command -v python3 || command -v python)"
native() { if command -v cygpath >/dev/null; then cygpath -m "$1"; else echo "$1"; fi; }
sha() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

SITE="$TMP/site/latest/download"
mkdir -p "$SITE"
cp "$ROOT/release/tempo-$PLATFORM.tar.gz" "$ROOT/scripts/install.sh" "$ROOT/scripts/install.ps1" "$SITE/"
(cd "$SITE" && sha *.tar.gz >SHA256SUMS)
# A download server that freezes halfway through the next archive whenever a file called "freeze" is put beside it
cat >"$TMP/server.py" <<'PYTHON'
import os, sys, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
os.chdir(sys.argv[1])

class Handler(SimpleHTTPRequestHandler):
    def copyfile(self, source, out):
        if self.path.endswith(".tar.gz") and os.path.exists("freeze"):
            os.remove("freeze")
            out.write(source.read(1_000_000))
            out.flush()
            time.sleep(600)
        else:
            super().copyfile(source, out)

server = ThreadingHTTPServer(("127.0.0.1", 8455), Handler)
server.daemon_threads = True
server.serve_forever()
PYTHON
"$PY" "$(native "$TMP/server.py")" "$(native "$TMP/site")" >"$TMP/server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT
for _ in $(seq 60); do curl -fsS -o /dev/null http://127.0.0.1:8455/latest/download/SHA256SUMS 2>/dev/null && break; sleep 1; done
curl -fsS -o /dev/null http://127.0.0.1:8455/latest/download/SHA256SUMS || { echo "FAILED: the test download server did not start"; cat "$TMP/server.log"; exit 1; }

export TEMPO_HOME="$(native "$TMP")/Tempo home" TEMPO_APPS_DIR="$(native "$TMP")/Apps" TEMPO_CONFIG_DIR="$(native "$TMP")/config"
export TEMPO_RELEASES=http://127.0.0.1:8455 TEMPO_LATEST=http://127.0.0.1:8455/none TEMPO_PORT=8477 TEMPO_NO_OPEN=1
API=http://127.0.0.1:8477/api

logs() { cat "$TEMPO_HOME/update.log" "$TEMPO_HOME/data/tempo.log" 2>/dev/null || true; }
die() { echo "FAILED: $1"; logs; exit 1; }
healthy() {
  local health
  health="$(curl -fsS "$API/health")" || die "Tempo does not answer"
  echo "$health"
  [[ "$health" == *'"ok":true'* ]] || die "the engine does not run"
  curl -fsS http://127.0.0.1:8477/review | grep -q '<div id="root">' || die "the page is missing"
}

echo "== install"
if [[ "$PLATFORM" == windows* ]]; then
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm $TEMPO_RELEASES/latest/download/install.ps1 | iex" || die "install"
else
  curl -fsSL "$TEMPO_RELEASES/latest/download/install.sh" | bash || die "install"
fi
healthy
curl -fsS -X PUT -H 'Content-Type: application/json' -d '{"name":"Kept"}' "$API/profile" >/dev/null

echo "== update from inside the app, with a download that freezes the first time"
touch "$TMP/site/freeze"
curl -fsS -X POST "$API/update"
for _ in $(seq 180); do sleep 1; grep -q "Done\." "$TEMPO_HOME/update.log" && break; done
grep -q "Done\." "$TEMPO_HOME/update.log" || die "update"
grep -q "Trying again" "$TEMPO_HOME/update.log" || die "the frozen download was not noticed"
healthy
curl -fsS "$API/profile" | grep -q Kept || die "data was lost"
[[ ! -e "$TEMPO_HOME/app.old" ]] || die "the previous version was left behind"

echo "== quit"
curl -fsS -X POST "$API/quit"
sleep 5
! curl -fsS "$API/version" 2>/dev/null || die "still running"
echo; echo "Everything works."
