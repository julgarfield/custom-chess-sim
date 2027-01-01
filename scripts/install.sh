#!/usr/bin/env bash
# Installs Tempo, or updates it. Your games, training and sign-in are kept.
#
#   curl -fsSL https://github.com/julgarfield/custom-chess-sim/releases/latest/download/install.sh | bash
#
# Everything goes into one folder in your home directory; no password is needed.
set -euo pipefail
WORK="" LOCK="" WHERE=""

main() {
  local releases="${TEMPO_RELEASES:-https://github.com/julgarfield/custom-chess-sim/releases}"
  local os home platform
  os="$(uname -s)"
  case "$os" in
    Darwin)
      home="${TEMPO_HOME:-$HOME/Library/Application Support/Tempo}"
      if [[ "$(uname -m)" == arm64 || "$(sysctl -n hw.optional.arm64 2>/dev/null)" == 1 ]]; then platform=macos-arm64; else platform=macos-x64; fi ;;
    Linux)
      home="${TEMPO_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/tempo}"
      [[ "$(uname -m)" == x86_64 ]] || fail "On Linux, Tempo's installer supports 64-bit Intel and AMD only. See the README for running it from source."
      platform=linux-x64 ;;
    *) fail "This installer is for macOS and Linux. On Windows, use install.ps1 (see the README)." ;;
  esac

  mkdir -p "$home"
  # One install at a time. A lock left by an install that was cut off is ignored.
  LOCK="$home/.installing"
  if ! (set -C; echo $$ >"$LOCK") 2>/dev/null; then
    kill -0 "$(cat "$LOCK" 2>/dev/null)" 2>/dev/null && fail "Tempo is already being installed or updated. Wait for that to finish."
    echo $$ >"$LOCK"
  fi
  trap 'rm -rf "$WORK" "$LOCK"' EXIT
  WORK="$(mktemp -d "$home/.install.XXXXXX")"

  local file="tempo-$platform.tar.gz"
  echo "Downloading Tempo..."
  download "$releases/latest/download/$file" "$WORK/$file" || fail "The download failed. Check your internet connection and try again."
  download "$releases/latest/download/SHA256SUMS" "$WORK/SHA256SUMS" || fail "The download failed. Check your internet connection and try again."
  local want got
  want="$(awk -v f="$file" '$2 == f || $2 == "*" f { print $1 }' "$WORK/SHA256SUMS")"
  if command -v shasum >/dev/null; then got="$(shasum -a 256 "$WORK/$file" | awk '{print $1}')"; else got="$(sha256sum "$WORK/$file" | awk '{print $1}')"; fi
  [[ -n "$want" && "$want" == "$got" ]] || fail "The download was damaged. Try again."

  tar -xzf "$WORK/$file" -C "$WORK"
  local new="$WORK/tempo"
  echo "Setting up..."
  # A private Python and its packages, separate from anything else on this computer.
  unset VIRTUAL_ENV PYTHONPATH PYTHONHOME UV_PROJECT_ENVIRONMENT
  export UV_PYTHON_INSTALL_DIR="$home/python" UV_CACHE_DIR="$home/cache" UV_NO_CONFIG=1
  (cd "$new/backend" && "$new/bin/uv" sync --quiet --frozen --no-dev --no-install-project --managed-python --python 3.12) \
    || fail "Setting up failed. Check your internet connection and try again."
  rm -rf "$home/cache"

  # Switch over: stop the running copy, swap folders, start the new one. Undo that if it doesn't start.
  if [[ -x "$home/app/backend/.venv/bin/python" ]]; then
    (cd "$home/app/backend" && .venv/bin/python -m chesslab.launch --stop) || fail "Tempo is still running. Quit it in Settings and try again."
    rm -rf "$home/app.old"
    mv "$home/app" "$home/app.old"
  fi
  mv "$new" "$home/app"
  if ! (cd "$home/app/backend" && .venv/bin/python -m chesslab.launch --no-browser); then
    if [[ -d "$home/app.old" ]]; then
      rm -rf "$home/app" && mv "$home/app.old" "$home/app"
      (cd "$home/app/backend" && .venv/bin/python -m chesslab.launch --no-browser) || true
      fail "The new version did not start, so the previous one was put back."
    fi
    fail "Tempo was installed but did not start. Details are in $home/data/tempo.log"
  fi
  rm -rf "$home/app.old"

  if [[ "$os" == Darwin ]]; then mac_app "$home"; else linux_app "$home"; fi
  # During an in-app update the page that asked for it is still open, and reloads itself.
  if [[ -z "${TEMPO_UPDATE:-}" && -z "${TEMPO_NO_OPEN:-}" ]]; then (cd "$home/app/backend" && .venv/bin/python -m chesslab.launch); fi
  echo
  echo "Done. $WHERE"
}

fail() { echo; echo "$1" >&2; exit 1; }

# A connection can die without closing. Give up on one that delivers nothing for 20 seconds, and start over.
download() {
  local try
  for try in 1 2 3 4; do
    curl -fL --connect-timeout 15 --speed-limit 1000 --speed-time 20 --progress-bar -o "$2" "$1" && return 0
    if [[ $try != 4 ]]; then echo "The download was interrupted. Trying again..."; sleep 2; fi
  done
  return 1
}

mac_app() {
  local dir="${TEMPO_APPS_DIR:-$HOME/Applications}" version
  version="$(sed -n 's/.*"\(.*\)".*/\1/p' "$1/app/backend/chesslab/__init__.py")"
  local app="$dir/Tempo.app"
  rm -rf "$app"
  mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
  cp "$1/app/packaging/tempo.icns" "$app/Contents/Resources/tempo.icns"
  cat >"$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Tempo</string>
  <key>CFBundleIdentifier</key><string>io.github.julgarfield.tempo</string>
  <key>CFBundleExecutable</key><string>Tempo</string>
  <key>CFBundleIconFile</key><string>tempo</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST
  {
    echo '#!/bin/bash'
    printf 'cd %q || exit 1\n' "$1/app/backend"
    echo 'out="$(.venv/bin/python -m chesslab.launch 2>&1)" && exit 0'
    echo 'osascript -e "on run argv" -e "display alert \"Tempo could not start\" message (item 1 of argv)" -e "end run" "$out"'
  } >"$app/Contents/MacOS/Tempo"
  chmod +x "$app/Contents/MacOS/Tempo"
  WHERE="Open Tempo any time from Spotlight or from the Applications folder in your home folder."
}

linux_app() {
  local bin="${TEMPO_APPS_DIR:-$HOME/.local}"
  mkdir -p "$bin/bin" "$bin/share/applications"
  { echo '#!/bin/bash'; printf 'cd %q && exec .venv/bin/python -m chesslab.launch "$@"\n' "$1/app/backend"; } >"$bin/bin/tempo-chess"
  chmod +x "$bin/bin/tempo-chess"
  printf '[Desktop Entry]\nType=Application\nName=Tempo\nComment=Improve at chess\nExec="%s"\nIcon=%s\nCategories=Game;BoardGame;\n' \
    "$bin/bin/tempo-chess" "$1/app/packaging/tempo.png" >"$bin/share/applications/tempo-chess.desktop"
  WHERE="Open Tempo any time from your applications menu, or run tempo-chess."
}

main "$@"
