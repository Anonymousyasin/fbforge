#!/usr/bin/env bash
set -uo pipefail

REPO="Anonymousyasin/fbforge"
BRANCH="main"
TARGET="${FBFORGE_HOME:-$HOME/.fbforge}"
LOCAL_DIR=""
PREFIX="${PREFIX:-/usr}"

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
  if ! command -v chromium-browser >/dev/null 2>&1 && ! command -v chromium >/dev/null 2>&1; then
    say "termux detected, installing chromium + chromedriver (x11)"
    ARCH="$(uname -m)"
    case "$ARCH" in
      aarch64|x86_64) ;;
      *) warn "this termux is $ARCH (32-bit); chromium is 64-bit only — use 64-bit termux for fbforge" ;;
    esac
    pkg install -y x11-repo >/dev/null 2>&1 || warn "x11-repo install failed; run: pkg install x11-repo"
    pkg update -y >/dev/null 2>&1 || true
    pkg install -y chromium >/dev/null 2>&1 || \
      warn "chromium install failed; run: pkg install x11-repo chromium"
  else
    say "browser already installed"
  fi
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
  if [ -x "$PREFIX/lib/chromium/chromedriver" ]; then
    say "driver: $PREFIX/lib/chromium/chromedriver"
  else
    warn "chromedriver not found; run: pkg install x11-repo chromium"
  fi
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

python3 - <<'PY' || true
import json, os, shutil
path = "config.json"
if os.path.exists(path):
    try:
        cfg = json.load(open(path))
    except Exception:
        cfg = None
    if isinstance(cfg, dict):
        prefix = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")
        browser = ""
        for name in ("chromium-browser", "chromium", "google-chrome", "google-chrome-stable"):
            found = shutil.which(name)
            if found:
                browser = found
                break
        lib_driver = os.path.join(prefix, "lib/chromium/chromedriver")
        driver = shutil.which("chromedriver") or (lib_driver if os.path.exists(lib_driver) else "")
        changed = False
        current_browser = str(cfg.get("chrome_binary") or "")
        if browser and (not current_browser or not os.path.exists(current_browser)):
            cfg["chrome_binary"] = browser
            changed = True
        current_driver = str(cfg.get("chromedriver") or "")
        if driver and (not current_driver or not os.path.exists(current_driver)):
            cfg["chromedriver"] = driver
            changed = True
        if changed:
            with open(path, "w") as handle:
                json.dump(cfg, handle, indent=2)
            print("[fbforge] config wired: %s + %s" % (browser, driver))
PY

mkdir -p state profiles exports
python3 -m compileall -q fbforge || warn "compile check reported issues"

say "ready"
say "run: cd $TARGET && python3 -m fbforge"
