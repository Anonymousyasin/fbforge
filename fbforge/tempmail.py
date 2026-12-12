# fbforge/fbforge/tempmail.py
import json
import random
import re
import string
import time
import urllib.error
import urllib.parse
import urllib.request

CODE_RE = re.compile(r"(?<!\d)(\d{5,8})(?!\d)")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_SENDER = "facebook"


def _request(url, data=None, headers=None, timeout=15, method=None):
    hdrs = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    hdrs.update(headers or {})
    body = None
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
        body = json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method or ("POST" if body else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")[:200].strip()
        raise RuntimeError(f"HTTP {exc.code} from {urllib.parse.urlsplit(url).netloc}: {detail}") from exc
    try:
        return json.loads(raw)
    except Exception:
        return raw.decode("utf-8", "ignore")


def _slug(n=12):
    alphabet = string.ascii_lowercase + string.digits
    return "".join(random.choices(alphabet, k=n))


def _password(n=18):
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    return "".join(random.choices(alphabet, k=n))


def _flatten(value):
    if isinstance(value, list):
        return value
    return (
        value.get("hydra:member")
        or value.get("items")
        or value.get("msgs")
        or value.get("messages")
        or value.get("emails")
        or []
    )


def _html_text(raw):
    raw = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw or "", flags=re.S | re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", raw)


def _code_from(text, sender=DEFAULT_SENDER):
    text = _html_text(text or "")
    low = text.lower()
    if sender and sender.lower() not in low:
        return ""
    match = CODE_RE.search(text)
    return match.group(1) if match else ""


class MailTM:
    name = "mail.tm"
    base = "https://api.mail.tm"

    def create(self):
        domains = _flatten(_request(f"{self.base}/domains"))
        domains = [d for d in domains if d.get("isActive", True) and not d.get("isPrivate")]
        if not domains:
            raise RuntimeError("mail.tm has no public domain")
        domain = random.choice(domains)["domain"]
        email = f"{_slug(10)}{random.randint(10, 99)}@{domain}"
        password = _password()
        _request(f"{self.base}/accounts", {"address": email, "password": password})
        token = _request(f"{self.base}/token", {"address": email, "password": password})["token"]
        return {
            "provider": self.name,
            "email": email,
            "password": password,
            "token": token,
            "seen": [],
        }

    def poll(self, box, sender, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data = _request(
                    f"{self.base}/messages?page=1",
                    headers={"Authorization": f"Bearer {box['token']}"},
                )
                for msg in _flatten(data):
                    mid = msg.get("id")
                    if not mid or mid in box["seen"]:
                        continue
                    box["seen"].append(mid)
                    full = _request(
                        f"{self.base}/messages/{mid}",
                        headers={"Authorization": f"Bearer {box['token']}"},
                    )
                    blob = " ".join(
                        str(full.get(k) or "")
                        for k in ("from", "subject", "intro", "text", "html")
                    )
                    code = _code_from(blob, sender)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(0.5)
        return ""


class Inboxes:
    name = "inboxes.com"
    base = "https://inboxes.com/api/v2"

    def create(self):
        data = _request(f"{self.base}/inbox", {})
        email = data.get("inbox") or data.get("email") or ""
        if not email:
            raise RuntimeError("inboxes.com returned no address")
        return {"provider": self.name, "email": email, "seen": []}

    def poll(self, box, sender, timeout):
        encoded = urllib.parse.quote(box["email"], safe="@")
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data = _request(f"{self.base}/inbox/{encoded}")
                for msg in _flatten(data) if isinstance(data, dict) else []:
                    mid = str(msg.get("id") or msg.get("uid") or "")
                    if not mid or mid in box["seen"]:
                        continue
                    box["seen"].append(mid)
                    blob = json.dumps(msg)
                    if not msg.get("content") and not msg.get("body"):
                        try:
                            blob += json.dumps(
                                _request(f"{self.base}/message/{urllib.parse.quote(mid, safe='')}")
                            )
                        except Exception:
                            pass
                    code = _code_from(blob, sender)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(0.5)
        return ""


class GuerrillaMail:
    name = "guerrillamail"
    base = "https://api.guerrillamail.com/ajax.php"

    def create(self):
        data = _request(
            f"{self.base}?f=get_email_address&ip=127.0.0.1&agent=fbforge",
        )
        email = data.get("email_addr") or ""
        sid = data.get("sid_token") or ""
        if not (email and sid):
            raise RuntimeError("guerrillamail returned no mailbox")
        return {"provider": self.name, "email": email, "sid": sid, "seen": []}

    def poll(self, box, sender, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                data = _request(
                    f"{self.base}?f=check_email&seq=0&sid_token={box['sid']}",
                )
                for msg in _flatten(data) if isinstance(data, dict) else []:
                    mid = str(msg.get("mail_id") or "")
                    if not mid or mid in box["seen"]:
                        continue
                    box["seen"].append(mid)
                    full = _request(
                        f"{self.base}?f=fetch_email&email_id={mid}&sid_token={box['sid']}",
                    )
                    blob = json.dumps(full)
                    code = _code_from(blob, sender)
                    if code:
                        return code
            except Exception:
                pass
            time.sleep(0.8)
        return ""


PROVIDERS = (MailTM(), Inboxes(), GuerrillaMail())
_BY_NAME = {p.name: p for p in PROVIDERS}


def create(provider="auto"):
    errors = []
    order = PROVIDERS if provider in ("", "auto") else [_BY_NAME.get(provider)]
    order = [p for p in order if p]
    if provider not in ("", "auto") and not order:
        raise ValueError(f"unknown tempmail provider: {provider}")
    for item in order:
        try:
            box = item.create()
            box["provider"] = item.name
            return box
        except Exception as exc:
            errors.append(f"{item.name}: {type(exc).__name__}: {str(exc)[:120]}")
    raise RuntimeError("no tempmail provider available (" + " | ".join(errors) + ")")


def read_code(box, timeout=240, sender=DEFAULT_SENDER):
    provider = _BY_NAME.get((box or {}).get("provider", ""))
    if not provider or not box.get("email"):
        return ""
    return provider.poll(box, sender, timeout)
