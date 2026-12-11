# fbforge/fbforge/otp.py
import email
import imaplib
import json
import re
import threading
import time
from email.header import decode_header
from urllib.request import Request, urlopen

from . import freephone, tempmail, totp as totp_engine

CODE_RE = re.compile(r"(?<!\d)(\d{5,8})(?!\d)")


def _decode(value):
    out = []
    for chunk, enc in decode_header(value or ""):
        out.append(chunk.decode(enc or "utf-8", "ignore") if isinstance(chunk, bytes) else chunk)
    return "".join(out)


def _body_text(msg):
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.get_content_type() == "text/plain":
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", "ignore")
    for part in parts:
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True) or b""
            raw = payload.decode(part.get_content_charset() or "utf-8", "ignore")
            return re.sub(r"<[^>]+>", " ", raw)
    payload = msg.get_payload(decode=True) or b""
    return payload.decode(msg.get_content_charset() or "utf-8", "ignore")


def _label(account):
    return account.get("email") or account.get("phone") or account.get("id") or "account"


class ManualOTP:
    def __init__(self):
        self._lock = threading.Lock()

    def get(self, account, cfg):
        with self._lock:
            try:
                code = input(f"\n[otp] code sent to {_label(account)}: ")
            except EOFError:
                return ""
        return (code or "").strip()


class IMAPOTP:
    def __init__(self):
        self._used = set()
        self._lock = threading.Lock()

    def get(self, account, cfg):
        base = (cfg.get("otp") or {}).get("imap") or {}
        creds = {
            "host": account.get("imap_host") or base.get("host") or "",
            "port": int(account.get("imap_port") or base.get("port") or 993),
            "user": account.get("imap_user") or base.get("user") or account.get("email") or "",
            "password": account.get("imap_password") or base.get("password") or "",
        }
        if not (creds["host"] and creds["user"] and creds["password"]):
            return ManualOTP().get(account, cfg)
        sender = (base.get("sender_filter") or "facebook").lower()
        target_email = (account.get("email") or "").strip().lower()
        timeout = float(base.get("timeout", 240))
        interval = float(base.get("poll_interval", 2))
        deadline = time.time() + timeout
        while time.time() < deadline:
            code = self._scan(creds, sender, target_email)
            if code:
                return code
            time.sleep(interval)
        return ""

    def _scan(self, creds, sender, target_email):
        box = imaplib.IMAP4_SSL(creds["host"], creds["port"])
        try:
            box.login(creds["user"], creds["password"])
            box.select("INBOX")
            typ, data = box.search(None, "ALL")
            if typ != "OK":
                return ""
            ids = data[0].split()[-15:]
            for mid in reversed(ids):
                typ, hdr_data = box.fetch(mid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT TO)])")
                if typ != "OK" or not hdr_data or not hdr_data[0]:
                    continue
                hdr = email.message_from_bytes(hdr_data[0][1])
                blob = (_decode(hdr.get("From", "")) + " " + _decode(hdr.get("Subject", ""))).lower()
                if sender not in blob:
                    continue
                recipient = _decode(hdr.get("To", "")).lower()
                if target_email and recipient and target_email not in recipient:
                    continue
                typ, body_data = box.fetch(mid, "(BODY.PEEK[])")
                if typ != "OK" or not body_data or not body_data[0]:
                    continue
                body = email.message_from_bytes(body_data[0][1])
                match = CODE_RE.search(_body_text(body))
                if match:
                    code = match.group(1)
                    with self._lock:
                        if code in self._used:
                            continue
                        self._used.add(code)
                    return code
        except Exception:
            return ""
        finally:
            try:
                box.logout()
            except Exception:
                pass
        return ""


class HTTPOTP:
    def get(self, account, cfg):
        base = (cfg.get("otp") or {}).get("http") or {}
        template = base.get("url") or ""
        if not template:
            return ManualOTP().get(account, cfg)
        url = template.format(account=account.get("email") or account.get("phone") or "")
        timeout = float(base.get("timeout", 240))
        interval = float(base.get("poll_interval", 2))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                req = Request(url, headers={"Accept": "application/json"})
                with urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8", "ignore"))
                if isinstance(data, dict):
                    code = data.get("code") or data.get("otp") or ""
                    if code:
                        return re.sub(r"\D", "", str(code))
            except Exception:
                pass
            time.sleep(interval)
        return ""


class TempMailOTP:
    def get(self, account, cfg):
        box = account.get("mailbox")
        if not box:
            return ManualOTP().get(account, cfg)
        base = (cfg.get("otp") or {}).get("tempmail") or {}
        timeout = float(base.get("timeout", 240))
        sender = base.get("sender_filter", "facebook")
        return tempmail.read_code(box, timeout=timeout, sender=sender)


class FreeSMSOTP:
    def get(self, account, cfg):
        box = account.get("sms_box")
        if not box:
            return ManualOTP().get(account, cfg)
        base = (cfg.get("otp") or {}).get("freesms") or {}
        timeout = float(base.get("timeout", 300))
        return freephone.read_code(box, timeout=timeout)


class TOTPOTP:
    """Generates the rolling authenticator code from a stored 2fa secret."""

    def get(self, account, cfg):
        base = (cfg.get("otp") or {}).get("totp") or {}
        store_path = (
            base.get("store")
            or (cfg.get("twofa") or {}).get("store")
            or "state/2fa.json"
        )
        store = totp_engine.SecretStore(store_path)
        record = store.find(account) or {}
        secret = (
            account.get("twofa_secret")
            or record.get("secret")
            or ""
        )
        if not totp_engine.is_secret(secret):
            return ManualOTP().get(account, cfg)
        return totp_engine.totp(
            secret,
            period=int(account.get("twofa_period") or record.get("period") or base.get("period") or 30),
            digits=int(account.get("twofa_digits") or record.get("digits") or base.get("digits") or 6),
            algorithm=(
                account.get("twofa_algorithm")
                or record.get("algorithm")
                or base.get("algorithm")
                or "SHA1"
            ),
        )


def build_otp(cfg):
    mode = ((cfg.get("otp") or {}).get("mode") or "manual").lower()
    if mode == "totp":
        return TOTPOTP()
    if mode == "imap":
        return IMAPOTP()
    if mode == "http":
        return HTTPOTP()
    if mode == "tempmail":
        return TempMailOTP()
    if mode in ("freesms", "sms"):
        return FreeSMSOTP()
    return ManualOTP()
