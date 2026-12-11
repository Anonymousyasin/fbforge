# fbforge/fbforge/totp.py
"""RFC 6238 TOTP engine, otpauth parsing and a persistent secret store."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
ALGOS = {"SHA1": hashlib.sha1, "SHA256": hashlib.sha256, "SHA512": hashlib.sha512}
DEFAULT_PERIOD = 30
DEFAULT_DIGITS = 6
DEFAULT_ALGORITHM = "SHA1"


# --- secret handling -------------------------------------------------------

def normalize_secret(secret):
    raw = "".join(ch for ch in (secret or "").upper() if ch in B32 or ch == "=")
    raw = raw.rstrip("=")
    return raw + "=" * ((-len(raw)) % 8)


def decode_secret(secret):
    return base64.b32decode(normalize_secret(secret), casefold=True)


def encode_secret(key):
    return base64.b32encode(key).decode("ascii").rstrip("=")


def generate_secret(length=20):
    return encode_secret(secrets.token_bytes(max(10, int(length))))


def is_secret(value):
    try:
        decode_secret(value)
        return len(normalize_secret(value).rstrip("=")) >= 16
    except Exception:
        return False


# --- hotp / totp -----------------------------------------------------------

def hotp(secret, counter, digits=DEFAULT_DIGITS, algorithm=DEFAULT_ALGORITHM):
    key = decode_secret(secret)
    digest = hmac.new(
        key, struct.pack(">Q", int(counter)), ALGOS[(algorithm or DEFAULT_ALGORITHM).upper()]
    ).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** int(digits))).zfill(int(digits))


def counter_at(moment=None, period=DEFAULT_PERIOD):
    moment = time.time() if moment is None else moment
    return int(moment // int(period))


def totp(secret, moment=None, period=DEFAULT_PERIOD, digits=DEFAULT_DIGITS, algorithm=DEFAULT_ALGORITHM):
    return hotp(secret, counter_at(moment, period), digits, algorithm)


def remaining(period=DEFAULT_PERIOD, moment=None):
    moment = time.time() if moment is None else moment
    return int(period) - (moment % int(period))


def code_info(secret, moment=None, period=DEFAULT_PERIOD, digits=DEFAULT_DIGITS, algorithm=DEFAULT_ALGORITHM):
    moment = time.time() if moment is None else moment
    left = remaining(period, moment)
    return {
        "code": totp(secret, moment, period, digits, algorithm),
        "period": int(period),
        "remaining": round(left, 1),
        "progress": round(1 - left / float(period), 4),
        "counter": counter_at(moment, period),
    }


def verify(secret, code, window=1, moment=None, period=DEFAULT_PERIOD, digits=DEFAULT_DIGITS, algorithm=DEFAULT_ALGORITHM):
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not code or not is_secret(secret):
        return False
    base = counter_at(moment, period)
    for step in range(-abs(int(window)), abs(int(window)) + 1):
        if hmac.compare_digest(hotp(secret, base + step, digits, algorithm), code.zfill(digits)):
            return True
    return False


# --- otpauth uris ----------------------------------------------------------

def parse_otpauth(uri):
    parsed = urlparse((uri or "").strip())
    if parsed.scheme.lower() != "otpauth":
        raise ValueError("not an otpauth uri")
    kind = (parsed.netloc or parsed.path.split("/", 1)[0] or "totp").lower()
    params = {key: value[0] for key, value in parse_qs(parsed.query).items()}
    label = unquote(parsed.path.lstrip("/"))
    if kind in label.lower().split(":", 1)[0]:
        label = label.split(":", 1)[1] if ":" in label else label
    issuer = params.get("issuer") or ""
    account = label
    if ":" in label:
        head, tail = label.split(":", 1)
        issuer = issuer or head
        account = tail
    secret = normalize_secret(params.get("secret", ""))
    if not secret:
        raise ValueError("otpauth uri without secret")
    return {
        "kind": kind,
        "secret": secret,
        "issuer": issuer.strip(),
        "account": account.strip(),
        "algorithm": (params.get("algorithm") or DEFAULT_ALGORITHM).upper(),
        "digits": int(params.get("digits") or DEFAULT_DIGITS),
        "period": int(params.get("period") or DEFAULT_PERIOD),
    }


def build_otpauth(secret, account="", issuer="Facebook", digits=DEFAULT_DIGITS, period=DEFAULT_PERIOD, algorithm=DEFAULT_ALGORITHM):
    label = quote(f"{issuer}:{account}" if issuer and account else (account or issuer))
    query = (
        f"secret={normalize_secret(secret).rstrip('=')}"
        f"&issuer={quote(issuer or '')}"
        f"&algorithm={algorithm.upper()}&digits={int(digits)}&period={int(period)}"
    )
    return f"otpauth://totp/{label}?{query}"


# --- persistent secret store ----------------------------------------------

class SecretStore:
    """JSON ledger of 2fa secrets keyed by uid, email or phone."""

    def __init__(self, path="state/2fa.json"):
        self.path = Path(path)
        self._lock = threading.Lock()

    def load(self):
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self.path)

    def get(self, key):
        key = str(key or "").strip()
        return self.load().get(key) if key else None

    def put(self, key, record):
        key = str(key or "").strip()
        if not key:
            return None
        with self._lock:
            data = self.load()
            data[key] = dict(record)
            self.save(data)
        return data[key]

    def remove(self, key):
        with self._lock:
            data = self.load()
            removed = data.pop(str(key or "").strip(), None)
            self.save(data)
        return removed

    def find(self, account=None, uid=None, email=None):
        uid = str(uid or "").strip()
        email = (email or (account or {}).get("email") or "").strip().lower()
        phone = ((account or {}).get("phone") or "").strip()
        data = self.load()
        for key in (uid, email, phone):
            if key and key in data:
                return data[key]
        for key, record in data.items():
            if not isinstance(record, dict):
                continue
            if uid and str(record.get("uid") or "") == uid:
                return record
            if email and (record.get("account") or "").strip().lower() == email:
                return record
        return None

    def ensure(self, key, uid="", account="", issuer="Facebook", digits=DEFAULT_DIGITS, period=DEFAULT_PERIOD, algorithm=DEFAULT_ALGORITHM):
        record = self.get(key) or (self.find(uid=uid, email=account) if (uid or account) else None)
        if record and record.get("secret"):
            return record
        record = {
            "secret": generate_secret(),
            "issuer": issuer,
            "account": account,
            "uid": str(uid or ""),
            "algorithm": algorithm.upper(),
            "digits": int(digits),
            "period": int(period),
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        record["uri"] = build_otpauth(
            record["secret"], account or uid, issuer, digits, period, algorithm
        )
        return self.put(key or uid or account, record)

    def count(self):
        return len(self.load())


def record_code(record, moment=None):
    record = record or {}
    secret = record.get("secret") or ""
    if not is_secret(secret):
        return ""
    return totp(
        secret,
        moment,
        int(record.get("period") or DEFAULT_PERIOD),
        int(record.get("digits") or DEFAULT_DIGITS),
        record.get("algorithm") or DEFAULT_ALGORITHM,
    )


def selftest():
    # RFC 6238 appendix B vectors (SHA1, 8 digits, seed 12345678901234567890)
    secret = encode_secret(b"12345678901234567890")
    vectors = {
        59: "94287082",
        1111111109: "07081804",
        1111111111: "14050471",
        1234567890: "89005924",
        2000000000: "69279037",
        20000000000: "65353130",
    }
    for moment, expected in vectors.items():
        got = hotp(secret, int(moment // 30), 8)
        if got != expected:
            raise AssertionError(f"vector {moment}: {got} != {expected}")
    uri = build_otpauth(secret, "test@example.com")
    parsed = parse_otpauth(uri)
    assert parsed["secret"].rstrip("=") == secret
    assert verify(secret, totp(secret), digits=DEFAULT_DIGITS)
    return True
