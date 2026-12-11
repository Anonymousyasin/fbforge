#!/usr/bin/env bash
set -uo pipefail

REPO="Anonymousyasin/fbforge"
BRANCH="main"
TARGET="${FBFORGE_HOME:-$HOME/.fbforge}"
LOCAL_DIR=""

if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

say() { printf '\033[1;36m[fbforge]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[fbforge]\033[0m %s\n' "$*"; }

if ! command -v python3 >/dev/null 2>&1; then
  if command -v pkg >/dev/null 2>&1; then
    say "installing python"
    pkg install -y python || warn "python install failed"
  elif command -v apt-get >/dev/null 2>&1; then
    SUDO=""
    [ "$(id -u)" -ne 0 ] && SUDO="sudo"
    $SUDO apt-get update -qq || true
    $SUDO apt-get install -y -qq python3 python3-pip || warn "python install failed"
  fi
fi
if ! command -v python3 >/dev/null 2>&1; then
  warn "python3 is required but was not found"
fi

if command -v pkg >/dev/null 2>&1; then
  say "termux detected, installing chromium (best effort)"
  pkg install -y chromium >/dev/null 2>&1 || warn "chromium package failed; install it manually"
  pkg install -y chromium-chromedriver >/dev/null 2>&1 || warn "chromium-chromedriver unavailable, using bundled driver if present"
elif command -v apt-get >/dev/null 2>&1; then
  say "debian detected, installing chromium and driver (best effort)"
  SUDO=""
  [ "$(id -u)" -ne 0 ] && SUDO="sudo"
  $SUDO apt-get update -qq || true
  $SUDO apt-get install -y -qq python3 python3-pip >/dev/null 2>&1 || warn "python packages failed"
  $SUDO apt-get install -y -qq chromium chromium-driver >/dev/null 2>&1 || \
    warn "chromium install failed; install a browser and driver manually"
else
  warn "unknown package manager, checking for an existing browser"
fi

for name in chromium chromium-browser google-chrome google-chrome-stable; do
  if command -v "$name" >/dev/null 2>&1; then
    say "browser: $(command -v "$name")"
    break
  fi
done
if ! command -v chromedriver >/dev/null 2>&1; then
  warn "chromedriver not on PATH, set it in config.json"
fi

if [ -n "$LOCAL_DIR" ] && [ -f "$LOCAL_DIR/fbforge/__init__.py" ]; then
  TARGET="$LOCAL_DIR"
  say "installing from $TARGET"
else
  say "downloading $REPO"
  mkdir -p "$TARGET"
  ARCHIVE_URL="https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$ARCHIVE_URL" | tar -xz -C "$TARGET" --strip-components=1
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- "$ARCHIVE_URL" | tar -xz -C "$TARGET" --strip-components=1
  else
    warn "need curl or wget to download the repo"
    exit 1
  fi
fi

cd "$TARGET" || exit 1
python3 -m pip install --quiet --upgrade pip >/dev/null 2>&1 || true
python3 -m pip install --quiet -r requirements.txt || warn "some python packages failed to install"

if [ ! -f config.json ] && [ -f config.example.json ]; then
  cp config.example.json config.json
  say "created config.json"
fi

mkdir -p state profiles exports
python3 -m compileall -q fbforge || warn "compile check reported issues"

say "ready"
say "run: cd $TARGET && python3 -m fbforge"
