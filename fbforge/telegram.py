# fbforge/fbforge/telegram.py
"""Full remote control of fbforge through a Telegram bot."""
import hmac
import io
import json
import os
import queue
import secrets
import sys
import threading
import time
import traceback
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import backfill as backfill_module
from . import menu, xlsx
from . import totp as totp_engine
from .runner import run_all

API = "https://api.telegram.org/bot{token}/{method}"
FILE_API = "https://api.telegram.org/file/bot{token}/{path}"
MAX_TEXT = 4000

COMMANDS = [
    ("/menu", "button panel"),
    ("/panel", "persistent keyboard"),
    ("/create N [pass]", "make N accounts, one by one, xlsx"),
    ("/manual first last [pass]", "one temp-inbox account, nothing saved"),
    ("/phone", "public sms number attempt"),
    ("/run", "reply to an accounts jsonl/csv file"),
    ("/template N", "print an empty accounts file"),
    ("/status", "config, counts, job state"),
    ("/settings", "current settings"),
    ("/set key value", "change a setting"),
    ("/accounts [N]", "last N created accounts"),
    ("/cookie UID", "full cookie header for a uid"),
    ("/totp [secret|uid]", "authenticator code"),
    ("/export", "send the xlsx workbook"),
    ("/merge out.xlsx a.xlsx b.xlsx", "merge workbooks into one"),
    ("/backfill", "rebuild xlsx from disk"),
    ("/stop", "stop the running job"),
    ("/logout", "lock this chat"),
]

SETTABLE = {
    "headless": bool,
    "concurrency": int,
    "entrypoints": list,
    "xlsx": bool,
    "xlsx_path": str,
    "block_assets": bool,
    "poll_interval": float,
    "state_timeout": int,
    "form_timeout": int,
    "otp_attempts": int,
    "output": str,
    "exports": str,
    "profiles_dir": str,
    "screenshots": bool,
    "resolve_username": bool,
    "fingerprint_store": str,
    "proxies": list,
    "otp.mode": str,
    "twofa.enroll": bool,
    "profile_picture": bool,
}

PANEL = [
    ["📊 Stats", "📋 Tasks"],
    ["📤 Export", "🆘 Support"],
    ["👥 Accounts", "🤖 I am New?"],
    ["🛒 Proxies", "⚙ Settings"],
]


class _Tee(io.TextIOBase):
    """Captures fbforge prints into a queue while still writing to the console."""

    def __init__(self, console, sink):
        self.console = console
        self.sink = sink
        self.buffer = ""

    def write(self, text):
        self.console.write(text)
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            line = line.rstrip()
            if line:
                self.sink.put(line)
        return len(text)

    def flush(self):
        line = self.buffer.strip()
        self.buffer = ""
        if line:
            self.sink.put(line)
        self.console.flush()


class TelegramBot:
    def __init__(self, cfg, cfg_path="config.json"):
        self.cfg = cfg
        self.cfg_path = Path(cfg_path)
        settings = dict(cfg.get("telegram") or {})
        self.settings = settings
        self.token = os.environ.get("FBFORGE_TG_TOKEN") or settings.get("token") or ""
        self.password = str(settings.get("password") or os.environ.get("FBFORGE_TG_PASSWORD") or "")
        self.allowed = {str(item) for item in (settings.get("allowed_chat_ids") or [])}
        self.session_seconds = float(settings.get("session_minutes", 120)) * 60
        self.sessions = {}
        self.failures = {}
        self.pending = {}
        self.create_counts = {}
        self.offset = None
        self.running = True
        self.job = None
        self.stop_event = None
        self.me = {}
        self._send_lock = threading.Lock()

    # --- transport ---------------------------------------------------

    def _call(self, method, payload=None, timeout=40):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        request = Request(
            API.format(token=self.token, method=method),
            data=data,
            headers=headers,
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", "ignore"))
        except HTTPError as exc:
            try:
                return json.loads(exc.read().decode("utf-8", "ignore"))
            except Exception:
                return {"ok": False, "description": str(exc)}
        except (URLError, TimeoutError, OSError):
            return {"ok": False, "description": "network"}

    def send(self, chat_id, text, keyboard=None, reply=False, parse=None):
        text = str(text or "")
        if len(text) > MAX_TEXT:
            text = text[: MAX_TEXT - 20] + "\n... truncated"
        payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if parse:
            payload["parse_mode"] = parse
        if keyboard:
            if reply:
                payload["reply_markup"] = {
                    "keyboard": [[{"text": label} for label in row] for row in keyboard],
                    "resize_keyboard": True,
                    "is_persistent": True,
                    "input_field_placeholder": "pick an option or type a command",
                }
            else:
                payload["reply_markup"] = {"inline_keyboard": keyboard}
        with self._send_lock:
            return self._call("sendMessage", payload)

    def send_document(self, chat_id, path, caption=""):
        path = Path(path)
        if not path.exists():
            self.send(chat_id, f"missing file: {path}")
            return
        boundary = "----fbforge" + secrets.token_hex(10)
        body = bytearray()

        def field(name, value):
            body.extend(f"--{boundary}\r\n".encode())
            body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            body.extend(str(value).encode() + b"\r\n")

        field("chat_id", chat_id)
        if caption:
            field("caption", caption)
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            (
                f'Content-Disposition: form-data; name="document"; filename="{path.name}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode()
        )
        body.extend(path.read_bytes() + b"\r\n")
        body.extend(f"--{boundary}--\r\n".encode())
        request = Request(
            API.format(token=self.token, method="sendDocument"),
            data=bytes(body),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urlopen(request, timeout=120) as response:
                return json.loads(response.read().decode("utf-8", "ignore"))
        except (HTTPError, URLError, TimeoutError, OSError):
            return {"ok": False}

    def download(self, file_id):
        info = self._call("getFile", {"file_id": file_id})
        file_path = ((info or {}).get("result") or {}).get("file_path")
        if not file_path:
            return None
        target = Path(os.environ.get("TMPDIR", ".")) / f"fbforge-tg-{secrets.token_hex(6)}-{Path(file_path).name}"
        try:
            with urlopen(FILE_API.format(token=self.token, path=file_path), timeout=60) as response:
                target.write_bytes(response.read())
        except (HTTPError, URLError, TimeoutError, OSError):
            return None
        return target

    # --- auth --------------------------------------------------------

    def _chat_allowed(self, chat_id):
        return not self.allowed or str(chat_id) in self.allowed

    def _authed(self, chat_id):
        if str(chat_id) in self.allowed:
            return True
        return self.sessions.get(str(chat_id), 0) > time.time()

    def _login(self, chat_id, password):
        chat_id = str(chat_id)
        if not self.password:
            self.send(chat_id, "no bot password configured. set telegram.password in config.json.")
            return
        since = self.failures.get("_since_" + chat_id, 0)
        if self.failures.get(chat_id, 0) >= 5 and since < time.time() - 60:
            self.failures[chat_id] = 0
        if self.failures.get(chat_id, 0) >= 5:
            self.send(chat_id, "too many wrong passwords. wait a minute.")
            return
        if hmac.compare_digest(str(password or ""), self.password):
            self.failures[chat_id] = 0
            self.pending.pop(chat_id, None)
            self.sessions[chat_id] = time.time() + self.session_seconds
            self.send(chat_id, "unlocked. /menu to start.", self._main_menu())
            self._panel(chat_id)
        else:
            self.failures[chat_id] = self.failures.get(chat_id, 0) + 1
            self.failures["_since_" + chat_id] = time.time()
            self.pending[chat_id] = "login"
            self.send(chat_id, "wrong password. try again:")

    def _gate(self, chat_id):
        if self._authed(chat_id):
            return True
        self.pending[str(chat_id)] = "login"
        self.send(chat_id, "locked.\nsend the bot password to unlock:")
        return False

    # --- keyboards ---------------------------------------------------

    def _main_menu(self):
        return [
            [{"text": "quick create", "callback_data": "cmd:create"}, {"text": "manual", "callback_data": "cmd:manual"}],
            [{"text": "phone", "callback_data": "cmd:phone"}, {"text": "settings", "callback_data": "cmd:settings"}],
            [{"text": "status", "callback_data": "cmd:status"}, {"text": "accounts", "callback_data": "cmd:accounts"}],
            [{"text": "totp", "callback_data": "cmd:totp"}, {"text": "backfill", "callback_data": "cmd:backfill"}],
            [{"text": "export xlsx", "callback_data": "cmd:export"}, {"text": "stop", "callback_data": "cmd:stop"}],
        ]

    def _settings_menu(self):
        return [
            [{"text": "toggle headless", "callback_data": "set:headless"}, {"text": "toggle xlsx", "callback_data": "set:xlsx"}],
            [{"text": "toggle 2fa enroll", "callback_data": "set:twofa.enroll"}, {"text": "toggle block assets", "callback_data": "set:block_assets"}],
            [{"text": "toggle pfp upload", "callback_data": "set:profile_picture"}, {"text": "concurrency", "callback_data": "prompt:concurrency"}],
            [{"text": "entrypoints", "callback_data": "prompt:entrypoints"}, {"text": "back", "callback_data": "cmd:menu"}],
        ]

    # --- job runner --------------------------------------------------

    def _job_running(self):
        return self.job is not None and self.job.is_alive()

    def _start_job(self, chat_id, label, work):
        chat_id = str(chat_id)
        if self._job_running():
            self.send(chat_id, "a job is already running. /stop it first.")
            return False
        sink = queue.Queue()
        self.stop_event = threading.Event()
        stop_event = self.stop_event

        def sender():
            batch = []
            size = 0
            last = 0.0
            while True:
                try:
                    line = sink.get(timeout=0.5)
                except queue.Empty:
                    line = ""
                if line is None:
                    break
                batch.append(line)
                size += len(line) + 1
                now = time.time()
                if size >= 3500 or now - last > 1.2:
                    self.send(chat_id, "\n".join(batch))
                    batch, size, last = [], 0, now
            if batch:
                self.send(chat_id, "\n".join(batch))

        def worker():
            console = sys.stdout
            tee = _Tee(console, sink)
            sys.stdout = tee
            started = time.time()
            result = None
            error = ""
            try:
                result = work(stop_event)
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                traceback.print_exc(file=tee)
            finally:
                sys.stdout = console
                tee.flush()
            elapsed = round(time.time() - started, 1)
            summary = f"{label} finished in {elapsed}s"
            if error:
                summary += f"\nerror: {error}"
            elif isinstance(result, dict):
                summary += "\n" + json.dumps(result, ensure_ascii=False, indent=1)
            sink.put(summary)
            sink.put(None)

        threading.Thread(target=sender, daemon=True).start()
        self.job = threading.Thread(target=worker, daemon=True)
        self.job.start()
        self.send(chat_id, f"{label} started.")
        return True

    # --- config ------------------------------------------------------

    def _save(self):
        self.cfg_path.write_text(json.dumps(self.cfg, indent=2) + "\n", encoding="utf-8")

    def _set(self, key, value):
        parts = key.split(".")
        node = self.cfg
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
        self._save()

    def _cast(self, key, raw):
        kind = SETTABLE.get(key)
        if kind is bool:
            return str(raw).lower() in ("1", "true", "on", "yes", "y")
        if kind is int:
            return int(raw)
        if kind is float:
            return float(raw)
        if kind is list:
            return [part.strip() for part in str(raw).split(",") if part.strip()]
        return str(raw)

    def _summary(self):
        cfg = self.cfg
        lines = [
            f"headless      {cfg.get('headless')}",
            f"concurrency   {cfg.get('concurrency')}",
            f"entrypoints   {', '.join(cfg.get('entrypoints') or [])}",
            f"otp mode      {(cfg.get('otp') or {}).get('mode')}",
            f"xlsx          {cfg.get('xlsx')}  {cfg.get('xlsx_path', 'exports/accounts.xlsx')}",
            f"xlsx rows     {xlsx.count(cfg.get('xlsx_path', 'exports/accounts.xlsx'))}",
            f"exports       {cfg.get('exports')}",
            f"profiles      {cfg.get('profiles_dir')}",
            f"concurrency   {cfg.get('concurrency')}",
            f"poll          {cfg.get('poll_interval')}s  state {cfg.get('state_timeout')}s  form {cfg.get('form_timeout')}s",
            f"2fa enroll    {(cfg.get('twofa') or {}).get('enroll', False)}",
            f"2fa store     {totp_engine.SecretStore((cfg.get('twofa') or {}).get('store', 'state/2fa.json')).count()} secrets",
            f"job           {'running' if self._job_running() else 'idle'}",
        ]
        return "\n".join(lines)

    # --- commands ----------------------------------------------------

    def _accounts(self, count=5):
        path = Path(self.cfg.get("exports", "exports/accounts.jsonl"))
        if not path.exists():
            return "no accounts yet."
        rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        out = []
        for line in rows[-max(1, count):]:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            out.append(
                f"{rec.get('uid') or '-'}  {rec.get('email') or rec.get('phone') or '-'}\n"
                f"  pass {rec.get('password') or '-'}  2fa {rec.get('twofa_secret') or '-'}"
            )
        return "\n".join(out) or "no accounts yet."

    def _cookie(self, uid):
        path = Path(self.cfg.get("exports", "exports/accounts.jsonl"))
        if not path.exists():
            return "no exports file."
        for line in reversed(path.read_text(encoding="utf-8").splitlines()):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(rec.get("uid")) == str(uid):
                return rec.get("cookie_header") or "record has no cookie header."
        return f"uid {uid} not found."

    def _totp(self, target):
        store = totp_engine.SecretStore((self.cfg.get("twofa") or {}).get("store", "state/2fa.json"))
        record = store.find(uid=target, email=target) or {}
        secret = target if totp_engine.is_secret(target) else record.get("secret", "")
        if not secret:
            return "no secret for that account and it is not a base32 secret."
        info = totp_engine.code_info(
            secret,
            period=int(record.get("period") or 30),
            digits=int(record.get("digits") or 6),
            algorithm=record.get("algorithm") or "SHA1",
        )
        return (
            f"code      {info['code']}\n"
            f"left      {info['remaining']}s / {info['period']}s\n"
            f"secret    {secret}\n"
            f"uri       {totp_engine.build_otpauth(secret, record.get('account') or target)}"
        )

    def _balance(self):
        exports = Path(self.cfg.get("exports", "exports/accounts.jsonl"))
        accounts = 0
        if exports.exists():
            accounts = sum(1 for line in exports.read_text(encoding="utf-8").splitlines() if line.strip())
        store = totp_engine.SecretStore((self.cfg.get("twofa") or {}).get("store", "state/2fa.json"))
        lines = [
            "fbforge balance",
            "",
            f"accounts     {accounts}",
            f"xlsx rows    {xlsx.count(self.cfg.get('xlsx_path', 'exports/accounts.xlsx'))}",
            f"2fa secrets  {store.count()}",
            f"job          {'running' if self._job_running() else 'idle'}",
            f"bot          @{self.me.get('username') or '-'}",
        ]
        return "\n".join(lines)

    def _panel(self, chat_id):
        self.send(
            chat_id,
            "<b>fbforge control panel</b>\ntap an option below, or send /help",
            PANEL,
            reply=True,
            parse="HTML",
        )

    def _panel_action(self, chat_id, label):
        if label == "📊 Stats":
            self.send(chat_id, self._balance())
        elif label == "📋 Tasks":
            self.send(
                chat_id,
                "tasks",
                [
                    [{"text": "quick create", "callback_data": "cmd:create"}, {"text": "manual", "callback_data": "cmd:manual"}],
                    [{"text": "phone", "callback_data": "cmd:phone"}, {"text": "run file", "callback_data": "task:run"}],
                    [{"text": "stop job", "callback_data": "cmd:stop"}, {"text": "accounts", "callback_data": "cmd:accounts"}],
                ],
            )
        elif label == "📤 Export":
            self.send_document(chat_id, self.cfg.get("xlsx_path", "exports/accounts.xlsx"), "accounts workbook")
        elif label == "🆘 Support":
            self.send(chat_id, "\n".join(f"{name}  {desc}" for name, desc in COMMANDS))
        elif label == "👥 Accounts":
            self.send(chat_id, self._accounts(10))
        elif label == "🤖 I am New?":
            self.send(
                chat_id,
                "welcome to fbforge remote.\n\n"
                "1. quick create makes accounts one by one and saves them to xlsx\n"
                "2. manual makes one account in a temp inbox and saves nothing\n"
                "3. tasks has the job buttons\n"
                "4. export sends you the xlsx file\n"
                "5. proxies sets the proxy pool\n\n"
                "type /help for every command.",
            )
        elif label == "🛒 Proxies":
            proxies = self.cfg.get("proxies") or []
            self.pending[str(chat_id)] = "set:proxies"
            self.send(
                chat_id,
                f"proxy pool: {', '.join(proxies) if proxies else 'empty'}\n"
                "send the new list (comma separated) or 'none' to clear.",
            )
        elif label == "⚙ Settings":
            self.send(chat_id, self._summary(), self._settings_menu())

    def _handle_command(self, chat_id, text):
        chat_id = str(chat_id)
        parts = text.split()
        command = parts[0].split("@", 1)[0].lower()
        args = parts[1:]

        if command == "/start":
            if self._authed(chat_id):
                self._panel(chat_id)
            else:
                self.pending[chat_id] = "login"
                self.send(chat_id, "fbforge remote.\nsend the bot password to unlock:")
            return
        if command == "/login":
            if args:
                self._login(chat_id, " ".join(args))
            else:
                self.pending[chat_id] = "login"
                self.send(chat_id, "send the bot password:")
            return
        if command == "/logout":
            self.sessions.pop(chat_id, None)
            self.send(chat_id, "locked.")
            return
        if command == "/help":
            if self._authed(chat_id):
                self.send(chat_id, "\n".join(f"{name}  {desc}" for name, desc in COMMANDS))
            else:
                self.send(chat_id, "/login <password> then /help for everything.")
            return
        if not self._gate(chat_id):
            return

        if command == "/menu":
            self.send(chat_id, "control panel", self._main_menu())
        elif command == "/panel":
            self._panel(chat_id)
        elif command == "/create":
            count = int(args[0]) if args and args[0].isdigit() else 1
            count = max(1, min(500, count))
            shared = args[1] if len(args) > 1 else ""
            self._start_job(
                chat_id,
                f"quick create x{count}",
                lambda stop: menu.quick_run(dict(self.cfg), count, stop, shared),
            )
        elif command == "/manual":
            if len(args) < 2:
                self.send(chat_id, "usage: /manual first last [password]")
                return
            first, last = args[0], args[1]
            password = args[2] if len(args) > 2 else ""
            self._start_job(
                chat_id,
                f"manual {first} {last}",
                lambda stop: menu.manual_run(dict(self.cfg), first, last, password, save=False),
            )
        elif command == "/phone":
            self._start_job(chat_id, "phone signup", lambda stop: menu.phone_run(dict(self.cfg)))
        elif command == "/run":
            self.pending[chat_id] = "run"
            self.send(chat_id, "send the accounts jsonl/csv file as a document now.")
        elif command == "/template":
            count = int(args[0]) if args and args[0].isdigit() else 5
            row = {
                "email": "",
                "phone": "",
                "password": "",
                "imap_password": "",
                "twofa_secret": "",
                "proxy": "",
                "persona_seed": "",
            }
            self.send(chat_id, "\n".join(json.dumps(row) for _ in range(max(1, min(100, count)))))
        elif command == "/status":
            self.send(chat_id, self._summary())
        elif command == "/settings":
            self.send(chat_id, self._summary(), self._settings_menu())
        elif command == "/set":
            if len(args) < 2:
                self.send(chat_id, "usage: /set key value\nkeys: " + ", ".join(SETTABLE))
                return
            key = args[0]
            raw = " ".join(args[1:])
            if key not in SETTABLE:
                self.send(chat_id, "unknown key. options: " + ", ".join(SETTABLE))
                return
            if key == "proxies" and raw.strip().lower() in ("none", "clear", ""):
                value = []
            else:
                try:
                    value = self._cast(key, raw)
                except ValueError:
                    self.send(chat_id, f"bad value for {key}")
                    return
            self._set(key, value)
            self.send(chat_id, f"{key} -> {value}")
        elif command == "/accounts":
            count = int(args[0]) if args and args[0].isdigit() else 5
            self.send(chat_id, self._accounts(count))
        elif command == "/cookie":
            if not args:
                self.send(chat_id, "usage: /cookie UID")
                return
            self.send(chat_id, self._cookie(args[0]))
        elif command == "/totp":
            self.send(chat_id, self._totp(" ".join(args)))
        elif command == "/export":
            self.send_document(chat_id, self.cfg.get("xlsx_path", "exports/accounts.xlsx"), "accounts workbook")
        elif command == "/merge":
            if len(args) < 2:
                self.send(chat_id, "usage: /merge out.xlsx a.xlsx b.xlsx ...")
                return
            target = args[0]
            sources = args[1:]
            missing = [path for path in sources if not Path(path).exists()]
            if missing:
                self.send(chat_id, "missing: " + ", ".join(missing))
                return
            result = xlsx.merge(target, sources)
            self.send(chat_id, json.dumps(result, indent=1))
            self.send_document(chat_id, target, "merged workbook")
        elif command == "/backfill":
            self._start_job(
                chat_id,
                "backfill xlsx",
                lambda stop: backfill_module.run(
                    self.cfg.get("xlsx_path", "exports/accounts.xlsx")
                ),
            )
        elif command == "/stop":
            if self.stop_event is not None:
                self.stop_event.set()
                self.send(chat_id, "stop requested. the current account finishes, then it halts.")
            else:
                self.send(chat_id, "nothing is running.")
        else:
            self.send(chat_id, "unknown command. /help")

    def _handle_callback(self, callback):
        chat_id = str((callback.get("message") or {}).get("chat", {}).get("id"))
        data = callback.get("data") or ""
        self._call("answerCallbackQuery", {"callback_query_id": callback.get("id")})
        if not self._chat_allowed(chat_id):
            return
        if not self._authed(chat_id):
            self.pending[chat_id] = "login"
            self.send(chat_id, "locked.\nsend the bot password to unlock:")
            return
        if data.startswith("cmd:"):
            name = data.split(":", 1)[1]
            if name == "create":
                self.pending[chat_id] = "create"
                self.send(chat_id, "how many accounts. send a number.")
            elif name == "manual":
                self.pending[chat_id] = "manual"
                self.send(chat_id, "send: first last password")
            elif name == "phone":
                self._handle_command(chat_id, "/phone")
            elif name == "settings":
                self._handle_command(chat_id, "/settings")
            elif name == "status":
                self._handle_command(chat_id, "/status")
            elif name == "accounts":
                self._handle_command(chat_id, "/accounts")
            elif name == "totp":
                self.pending[chat_id] = "totp"
                self.send(chat_id, "send a uid, email or base32 secret.")
            elif name == "backfill":
                self._handle_command(chat_id, "/backfill")
            elif name == "export":
                self._handle_command(chat_id, "/export")
            elif name == "stop":
                self._handle_command(chat_id, "/stop")
            elif name == "menu":
                self.send(chat_id, "control panel", self._main_menu())
        elif data.startswith("task:"):
            name = data.split(":", 1)[1]
            if name == "run":
                self.pending[chat_id] = "run"
                self.send(chat_id, "send the accounts jsonl/csv file as a document now.")
        elif data.startswith("set:"):
            key = data.split(":", 1)[1]
            if key == "twofa.enroll":
                node = self.cfg.setdefault("twofa", {})
                node["enroll"] = not bool(node.get("enroll", False))
                self._save()
                self.send(chat_id, f"twofa.enroll -> {node['enroll']}")
            elif key == "block_assets":
                self.cfg["block_assets"] = not bool(self.cfg.get("block_assets", False))
                self._save()
                self.send(chat_id, f"block_assets -> {self.cfg['block_assets']}")
            elif key in ("headless", "xlsx", "profile_picture"):
                self.cfg[key] = not bool(self.cfg.get(key, False))
                self._save()
                self.send(chat_id, f"{key} -> {self.cfg[key]}")
            elif key == "proxies":
                self.pending[chat_id] = "set:proxies"
                self.send(chat_id, "send the proxy list (comma separated) or 'none'.")
                return
            self.send(chat_id, self._summary(), self._settings_menu())
        elif data.startswith("prompt:"):
            key = data.split(":", 1)[1]
            self.pending[chat_id] = "set:" + key
            self.send(chat_id, f"send the new value for {key}.")

    def _handle_document(self, chat_id, document):
        chat_id = str(chat_id)
        if not self._authed(chat_id):
            return
        if self.pending.get(chat_id) != "run":
            return
        self.pending.pop(chat_id, None)
        path = self.download(document.get("file_id"))
        if not path:
            self.send(chat_id, "download failed.")
            return
        try:
            if path.suffix.lower() == ".csv":
                import csv

                rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
            else:
                rows = [
                    json.loads(line)
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
        except Exception as exc:
            self.send(chat_id, f"bad file: {type(exc).__name__}: {exc}")
            return
        rows = [row for row in rows if (row.get("email") or row.get("phone") or "").strip()]
        if not rows:
            self.send(chat_id, "no rows with email or phone.")
            return
        self._start_job(
            chat_id,
            f"file run x{len(rows)}",
            lambda stop: {"output": str(run_all(rows, dict(self.cfg)))},
        )

    def _handle_message(self, message):
        chat_id = str((message.get("chat") or {}).get("id"))
        if not self._chat_allowed(chat_id):
            return
        if message.get("document"):
            self._handle_document(chat_id, message["document"])
            return
        text = (message.get("text") or "").strip()
        if not text:
            return
        if text.startswith("/"):
            self._handle_command(chat_id, text)
            return
        if not self._authed(chat_id) and self.pending.get(chat_id) == "login":
            self._login(chat_id, text)
            return
        if not self._gate(chat_id):
            return
        labels = {label for row in PANEL for label in row}
        if text in labels:
            self.pending.pop(chat_id, None)
            self._panel_action(chat_id, text)
            return
        pending = self.pending.pop(chat_id, None)
        if pending == "create":
            count = int(text) if text.isdigit() else 1
            count = max(1, min(500, count))
            self.create_counts[chat_id] = count
            self.pending[chat_id] = "create_password"
            self.send(chat_id, f"{count} account(s).\nfacebook password for all (send '-' for random each):")
        elif pending == "create_password":
            count = self.create_counts.pop(chat_id, 1)
            shared = "" if text.strip() in ("-", "random", "none") else text
            self._handle_command(chat_id, f"/create {count} {shared}".strip())
        elif pending == "manual":
            self._handle_command(chat_id, f"/manual {text}")
        elif pending == "totp":
            self._handle_command(chat_id, f"/totp {text}")
        elif pending and pending.startswith("set:"):
            self._handle_command(chat_id, f"/set {pending.split(':', 1)[1]} {text}")
        else:
            self.send(chat_id, "command? /help")

    # --- loop --------------------------------------------------------

    def run(self):
        if not self.token:
            print("telegram.token missing (config.json or FBFORGE_TG_TOKEN)")
            return
        if not self.password:
            print("telegram.password missing; refusing to run an open bot")
            return
        me = self._call("getMe", {})
        self.me = (me or {}).get("result") or {}
        if not me.get("ok"):
            print(f"telegram getMe failed: {me.get('description')}")
            return
        print(f"telegram bot @{self.me.get('username')} online. ctrl+c to stop.")
        while self.running:
            update = self._call(
                "getUpdates",
                {
                    "offset": self.offset,
                    "timeout": 25,
                    "allowed_updates": ["message", "callback_query"],
                },
                timeout=40,
            )
            if not update.get("ok"):
                time.sleep(3)
                continue
            for item in update.get("result") or []:
                self.offset = item.get("update_id", 0) + 1
                try:
                    if item.get("message"):
                        self._handle_message(item["message"])
                    elif item.get("callback_query"):
                        self._handle_callback(item["callback_query"])
                except Exception:
                    traceback.print_exc()


def run(cfg, cfg_path="config.json"):
    TelegramBot(cfg, cfg_path).run()
