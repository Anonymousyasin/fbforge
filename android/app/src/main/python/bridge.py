# fbforge/android/app/src/main/python/bridge.py
"""Chaquopy entrypoint: runs the fbforge telegram bot and local tools on Android."""
import io
import json
import os
import sys
import threading
from collections import deque
from pathlib import Path

_home = Path(".")
_logs = deque(maxlen=800)
_log_lock = threading.Lock()
_bot = None
_bot_thread = None

DEFAULT_CONFIG = {
    "entrypoints": ["www", "mbasic"],
    "concurrency": 1,
    "headless": True,
    "fast": True,
    "page_load_timeout": 20,
    "state_timeout": 30,
    "form_timeout": 10,
    "poll_interval": 0.05,
    "block_assets": True,
    "fingerprint_store": "state/fingerprints.json",
    "proxies": [],
    "otp": {
        "mode": "tempmail",
        "tempmail": {"sender_filter": "facebook", "timeout": 240},
        "totp": {"store": "state/2fa.json", "digits": 6, "period": 30, "algorithm": "SHA1"},
    },
    "twofa": {
        "store": "state/2fa.json",
        "save_secret": True,
        "enroll": False,
        "issuer": "Facebook",
        "digits": 6,
        "period": 30,
        "algorithm": "SHA1",
    },
    "telegram": {
        "token": "",
        "password": "",
        "allowed_chat_ids": ["7851847174", "6204756326"],
        "session_minutes": 120,
    },
    "xlsx": True,
    "xlsx_batch": True,
    "reuse_driver": True,
    "xlsx_path": "exports/accounts.xlsx",
    "exports": "exports/accounts.jsonl",
    "profiles_dir": "profiles",
    "output": "results.jsonl",
    "profile_picture": True,
    "profile_picture_dir": "profiles/pfp",
}


class _Sink(io.TextIOBase):
    def write(self, text):
        text = str(text)
        with _log_lock:
            for line in text.splitlines():
                if line.strip():
                    _logs.append(line.rstrip())
        return len(text)

    def flush(self):
        pass


def _config_path():
    return _home / "config.json"


def configure(home):
    global _home
    _home = Path(home)
    _home.mkdir(parents=True, exist_ok=True)
    os.chdir(_home)
    for folder in ("exports", "profiles", "state"):
        (_home / folder).mkdir(exist_ok=True)
    if not _config_path().exists():
        _config_path().write_text(json.dumps(DEFAULT_CONFIG, indent=2) + "\n", encoding="utf-8")
    return str(_home)


def get_config():
    if not _config_path().exists():
        configure(str(_home))
    return _config_path().read_text(encoding="utf-8")


def save_config(token, password):
    cfg = json.loads(get_config())
    telegram = cfg.setdefault("telegram", {})
    telegram["token"] = (token or "").strip()
    telegram["password"] = password or ""
    _config_path().write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return "saved token + password to config.json"


def start_bot():
    global _bot, _bot_thread
    if _bot_thread is not None and _bot_thread.is_alive():
        return "already running"
    from fbforge.telegram import TelegramBot

    cfg = json.loads(get_config())
    _bot = TelegramBot(cfg, str(_config_path()))
    sink = _Sink()
    previous = sys.stdout

    def work():
        global _bot_thread
        sys.stdout = sink
        try:
            _bot.run()
        except Exception as exc:
            with _log_lock:
                _logs.append(f"bot crashed: {type(exc).__name__}: {exc}")
        finally:
            sys.stdout = previous

    _bot_thread = threading.Thread(target=work, daemon=True)
    _bot_thread.start()
    return "bot started"


def stop_bot():
    global _bot
    if _bot is not None:
        _bot.running = False
    return "stopping bot"


def bot_running():
    return bool(_bot_thread is not None and _bot_thread.is_alive())


def logs():
    with _log_lock:
        text = "\n".join(_logs)
        _logs.clear()
    return text


def totp(secret):
    from fbforge.totp import code_info, is_secret, normalize_secret

    secret = normalize_secret(secret or "")
    if not is_secret(secret):
        return "not a valid base32 secret"
    info = code_info(secret)
    return f"{info['code']}   {info['remaining']}s left"


def accounts(limit=5):
    cfg = json.loads(get_config())
    path = _home / cfg.get("exports", "exports/accounts.jsonl")
    if not path.exists():
        return "no accounts yet"
    rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    out = []
    for line in rows[-max(1, int(limit)):]:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        out.append(
            f"{rec.get('uid') or '-'}  {rec.get('email') or rec.get('phone') or '-'}\n"
            f"  pass {rec.get('password') or '-'}   2fa {rec.get('twofa_secret') or '-'}"
        )
    return "\n".join(out) or "no accounts yet"


def export_xlsx():
    cfg = json.loads(get_config())
    return str((_home / cfg.get("xlsx_path", "exports/accounts.xlsx")).resolve())


def backfill():
    from fbforge.backfill import run

    return json.dumps(run(export_xlsx()))


def merge(files):
    from fbforge.xlsx import merge as merge_xlsx

    sources = [part.strip() for part in (files or "").split(",") if part.strip()]
    if not sources:
        return "give comma separated xlsx paths"
    sources = [str((_home / path).resolve()) if not os.path.isabs(path) else path for path in sources]
    missing = [path for path in sources if not os.path.exists(path)]
    if missing:
        return "missing: " + ", ".join(missing)
    target = str((_home / "exports/merged.xlsx").resolve())
    return json.dumps(merge_xlsx(target, sources))
