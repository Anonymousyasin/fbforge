# fbforge/fbforge/backfill.py
import glob
import json
from pathlib import Path

from .xlsx import append_account, count, read_rows
from . import totp as totp_engine


def _header(cookies):
    parts = []
    for cookie in cookies or []:
        if not isinstance(cookie, dict):
            continue
        name = cookie.get("name")
        value = cookie.get("value")
        if name and value:
            parts.append(f"{name}={value}")
    return "; ".join(parts)


def _uid(cookies):
    for cookie in cookies or []:
        if isinstance(cookie, dict) and cookie.get("name") == "c_user" and cookie.get("value"):
            return str(cookie["value"])
    return ""


def _cookies(record):
    raw = record.get("cookies")
    if isinstance(raw, list) and raw and all(isinstance(item, dict) for item in raw):
        return raw
    if isinstance(raw, str):
        path = Path(raw)
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    return loaded
            except (OSError, json.JSONDecodeError):
                pass
    return []


def _load(path):
    target = Path(path)
    if not target.exists():
        return []
    rows = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def collect(exports="exports/accounts.jsonl", results="results.jsonl", profiles="profiles", twofa="state/2fa.json"):
    found = {}
    store = totp_engine.SecretStore(twofa)
    secrets = store.load()
    for record in _load(exports) + _load(results):
        cookies = _cookies(record)
        uid = str(record.get("uid") or _uid(cookies) or "").strip()
        password = record.get("password") or ""
        if not uid or not password:
            continue
        email = str(record.get("email") or "")
        if email.endswith("@example.com"):
            continue
        if cookies and all(
            isinstance(item, dict) and item.get("domain") in ("127.0.0.1", "localhost")
            for item in cookies
        ):
            continue
        if not _uid(cookies):
            continue
        header = record.get("cookie_header") or _header(cookies)
        if not header or "c_user=" not in header:
            header = _header(cookies)
        secret = record.get("twofa_secret") or ""
        if not secret:
            entry = secrets.get(uid) or {}
            if not entry:
                for candidate in secrets.values():
                    if isinstance(candidate, dict) and str(candidate.get("uid") or "") == uid:
                        entry = candidate
                        break
            secret = entry.get("secret") or ""
        found.setdefault(uid, {"uid": uid, "password": password, "header": header, "secret": secret})
    for path in glob.glob(str(Path(profiles) / "*.cookies.json")):
        try:
            cookies = json.load(open(path, encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        uid = _uid(cookies)
        if not uid:
            continue
        header = _header(cookies)
        if uid in found:
            if not found[uid]["header"]:
                found[uid]["header"] = header
            continue
        entry = secrets.get(uid) or {}
        found[uid] = {"uid": uid, "password": "", "header": header, "secret": entry.get("secret") or ""}
    return found


def run(target="exports/accounts.xlsx", **paths):
    existing = {str(row[0]) for row in read_rows(target)[1:]}
    found = collect(**paths)
    added = 0
    skipped = 0
    for uid, item in found.items():
        if uid in existing:
            skipped += 1
            continue
        code = totp_engine.totp(item["secret"]) if totp_engine.is_secret(item.get("secret")) else ""
        if append_account(target, uid, item["password"], item["header"], item.get("secret", ""), code):
            existing.add(uid)
            added += 1
    return {"target": target, "found": len(found), "added": added, "skipped": skipped, "rows": count(target)}


if __name__ == "__main__":
    print(run())
