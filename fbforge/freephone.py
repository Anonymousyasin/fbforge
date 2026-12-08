# fbforge/fbforge/freephone.py
import html
import random
import re
import time
import urllib.request

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
BASE = "https://receive-sms-free.cc"
LIST_PATH = "/Free-USA-Phone-Number/"
CODE_RE = re.compile(r"(?<!\d)(\d{5,8})(?!\d)")
SENDER_RE = re.compile(r"facebook|meta platforms|\bfb\b", re.I)


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "ignore")


def _clean(raw):
    raw = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw or "", flags=re.S | re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def list_numbers(limit=40):
    raw = _get(BASE + LIST_PATH)
    found = re.findall(r'href="' + re.escape(LIST_PATH) + r'(\d{7,15})/?"', raw)
    numbers = []
    for digits in dict.fromkeys(found):
        numbers.append(
            {
                "provider": "receive-sms-free",
                "number": "+" + digits,
                "digits": digits,
                "url": f"{BASE}{LIST_PATH}{digits}/",
            }
        )
        if len(numbers) >= limit:
            break
    return numbers


def create(country="us"):
    numbers = list_numbers()
    if not numbers:
        raise RuntimeError("receive-sms-free returned no numbers")
    box = random.choice(numbers)
    box["seen"] = []
    return box


def _messages(raw):
    chunks = raw.split('class="sms-item')
    out = []
    for chunk in chunks[1:]:
        chunk = chunk[:4000]
        sender = re.search(r'class="sender-badge"[^>]*>(.*?)</span>', chunk, re.S)
        body = re.search(r'class="sms-content[^"]*"[^>]*>(.*?)</p>', chunk, re.S)
        if not body:
            continue
        out.append((_clean(sender.group(1)) if sender else "", _clean(body.group(1))))
    return out


def read_code(box, timeout=240, sender="facebook"):
    url = box.get("url") or f"{BASE}{LIST_PATH}{box['digits']}/"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            raw = _get(url)
            for who, text in _messages(raw):
                key = f"{who}|{text}"
                if key in box["seen"]:
                    continue
                box["seen"].append(key)
                if not (SENDER_RE.search(who) or SENDER_RE.search(text) or sender == ""):
                    continue
                match = CODE_RE.search(text)
                if match:
                    return match.group(1)
        except Exception:
            pass
        time.sleep(2.0)
    return ""
