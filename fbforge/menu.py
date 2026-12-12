# fbforge/fbforge/menu.py
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import freephone, tempmail, xlsx
from .runner import build_driver, run_all

BANNER = r"""
  ______ ____  ____ _____ ____  _____ ______
 |  ____|  _ \|  _ \_   _/ __ \|  __ \  ____|
 | |__  | |_) | |_) || || |  | | |__) | |__
 |  __| |  _ <|  _ < | || |  | |  _  /|  __|
 | |    | |_) | |_) || || |__| | | \ \| |____
 |_|    |____/|____/_____\____/|_|  \_\______|
"""


class Palette:
    CLAY = "\033[38;5;130m"
    MOSS = "\033[38;5;65m"
    SAND = "\033[38;5;180m"
    BONE = "\033[38;5;230m"
    MUTED = "\033[38;5;138m"
    RULE = "\033[38;5;137m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RESET = "\033[0m"


_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def paint(text, *styles):
    if not _COLOR or not styles:
        return str(text)
    return "".join(styles) + str(text) + Palette.RESET


def rule(width=58):
    return paint("─" * width, Palette.RULE)


def section(title, hint=""):
    line = f"  {paint(title, Palette.BOLD, Palette.BONE)}"
    if hint:
        line += f"  {paint(hint, Palette.DIM, Palette.MUTED)}"
    return line


def field(key, value, width=11):
    return f"  {paint(f'{key:<{width}}', Palette.MUTED)}{paint(value, Palette.BONE)}"


def ask(prompt, default=""):
    arrow = paint("›", Palette.CLAY)
    text = paint(prompt, Palette.SAND)
    try:
        value = input(f"  {arrow} {text}").strip()
    except EOFError:
        return default
    return value or default


def ask_int(prompt, default=1, low=1, high=50):
    value = ask(prompt, str(default))
    try:
        number = int(value)
    except ValueError:
        return default
    return max(low, min(high, number))


def press_enter():
    ask(paint("enter to continue", Palette.DIM))


def find_config(path="config.json"):
    target = Path(path)
    if target.exists():
        return target
    example = Path("config.example.json")
    if example.exists():
        shutil.copyfile(example, target)
        return target
    raise SystemExit("config.json missing")


def load_config(path="config.json"):
    return json.loads(find_config(path).read_text(encoding="utf-8"))


STATUS_COLORS = {
    "created": Palette.MOSS,
    "pending": Palette.SAND,
    "checkpoint": Palette.SAND,
    "captcha_blocked": Palette.SAND,
    "otp_failed": Palette.CLAY,
    "form_error": Palette.CLAY,
    "timeout": Palette.CLAY,
    "error": Palette.CLAY,
    "failed": Palette.CLAY,
}


def show(rec):
    status = str(rec.get("status") or "")
    color = STATUS_COLORS.get(status, Palette.BONE)
    print()
    print(f"  {paint(f'{status:<16}', color)} {paint(rec.get('email') or rec.get('phone') or '', Palette.BONE)}")
    if rec.get("email") and rec.get("phone"):
        print(field("phone", rec["phone"]))
    if rec.get("password"):
        print(field("password", rec["password"]))
    if rec.get("uid"):
        print(field("uid", rec["uid"]))
    if rec.get("url"):
        print(field("url", rec["url"]))
    if rec.get("cookie_header"):
        print(field("cookie", rec["cookie_header"]))
    if rec.get("cookies"):
        print(field("file", rec["cookies"]))
    if rec.get("export"):
        print(field("export", rec["export"]))
    if rec.get("twofa_secret"):
        print(field("2fa", rec["twofa_secret"]))
    if rec.get("twofa_code"):
        print(field("2fa code", rec["twofa_code"]))
    if rec.get("notes"):
        print(field("notes", ", ".join(rec["notes"])))
    print()


def last_record(path):
    rows = Path(path).read_text(encoding="utf-8").strip().splitlines()
    return json.loads(rows[-1]) if rows else {}


def run_one(account, cfg, quiet=False):
    cfg = dict(cfg)
    cfg["concurrency"] = 1
    out = run_all([account], cfg)
    rec = last_record(out)
    if not quiet:
        show(rec)
    return rec


def manual_run(cfg, first_name, last_name, password="", save=False):
    try:
        box = tempmail.create("auto")
    except Exception as exc:
        print(f"  {paint('inbox failed', Palette.CLAY)} {paint(type(exc).__name__ + ': ' + str(exc), Palette.MUTED)}")
        return {}
    print(f"  {paint('inbox', Palette.MUTED)} {paint(box['email'], Palette.BONE)} {paint('via ' + box['provider'], Palette.DIM, Palette.MUTED)}")
    cfg.setdefault("otp", {})["mode"] = "tempmail"
    cfg["concurrency"] = 1
    if not save:
        cfg["xlsx"] = False
        cfg["export_enabled"] = False
        cfg["save_session_files"] = False
        cfg.setdefault("twofa", {})["save_secret"] = False
    account = {
        "email": box["email"],
        "password": password,
        "first_name": first_name,
        "last_name": last_name,
        "mailbox": box,
    }
    return run_one(account, cfg)


def manual(cfg):
    print()
    print(section("manual account", "one at a time · temp inbox · nothing saved"))
    print(rule())
    first_name = ask("first name")
    last_name = ask("last name")
    password = ask("password (blank = generate)")
    manual_run(cfg, first_name, last_name, password, save=False)


def _results_offset():
    target = Path("results.jsonl")
    return len(target.read_text(encoding="utf-8").splitlines()) if target.exists() else 0


def _created_since(offset):
    target = Path("results.jsonl")
    if not target.exists():
        return 0
    lines = target.read_text(encoding="utf-8").splitlines()[offset:]
    made = 0
    for line in lines:
        try:
            if json.loads(line).get("status") == "created":
                made += 1
        except json.JSONDecodeError:
            continue
    return made


def quick_create(cfg, target, stop_event=None, password=""):
    made_total = 0
    attempt_total = 0
    cap = max(target * 3, target + 10)
    driver = None
    misses = 0
    inbox_misses = 0
    while made_total < target and attempt_total < cap:
        if stop_event is not None and stop_event.is_set():
            print(f"  {paint('stopped', Palette.CLAY)}")
            break
        attempt_total += 1
        try:
            box = tempmail.create("auto")
            inbox_misses = 0
        except Exception as exc:
            inbox_misses += 1
            print(f"  {paint('inbox failed', Palette.CLAY)} {paint(str(exc)[:200], Palette.MUTED)}")
            wait = min(30, 2 * inbox_misses)
            if made_total < target and attempt_total < cap:
                print(f"  {paint('retry', Palette.MUTED)} in {wait}s")
                if stop_event is not None:
                    stop_event.wait(wait)
                else:
                    time.sleep(wait)
            continue
        account = {
            "email": box["email"],
            "password": password,
            "mailbox": box,
        }
        print(
            f"  {paint(f'[{made_total + 1}/{target}]', Palette.MUTED)} "
            f"{paint(box['email'], Palette.BONE)} {paint('via ' + box['provider'], Palette.DIM, Palette.MUTED)}"
        )
        if cfg.get("reuse_driver") and driver is None:
            driver = build_driver(cfg, account)
            cfg["_shared_driver"] = driver
        before = _results_offset()
        run_all([account], cfg)
        made = _created_since(before)
        made_total += made
        if made:
            misses = 0
        elif made_total < target and attempt_total < cap:
            misses += 1
            wait = min(60, 8 * misses)
            print(f"  {paint('miss', Palette.CLAY)} · backoff {wait}s before the next one")
            if stop_event is not None:
                stop_event.wait(wait)
            else:
                time.sleep(wait)
    if driver is not None:
        cfg.pop("_shared_driver", None)
        try:
            driver.quit()
        except Exception:
            pass
    return made_total, attempt_total


def fast_settings(cfg):
    cfg.setdefault("otp", {})["mode"] = "tempmail"
    cfg["concurrency"] = 1
    cfg["xlsx"] = True
    cfg["xlsx_batch"] = True
    cfg["reuse_driver"] = True
    cfg["block_assets"] = True
    cfg["entrypoints"] = ["www"]
    cfg["page_load_timeout"] = min(int(cfg.get("page_load_timeout", 30)), 12)
    cfg["poll_interval"] = min(float(cfg.get("poll_interval", 0.12)), 0.05)
    cfg["state_timeout"] = max(int(cfg.get("state_timeout", 25)), 30)
    cfg["form_timeout"] = min(int(cfg.get("form_timeout", 12)), 10)
    cfg["otp_attempts"] = 1


def quick_run(cfg, target, stop_event=None, password=""):
    fast_settings(cfg)
    started = time.time()
    made, attempts = quick_create(cfg, target, stop_event, password)
    elapsed = time.time() - started
    rate = made / elapsed * 60 if elapsed > 0 and made else 0
    return {
        "made": made,
        "target": target,
        "attempts": attempts,
        "seconds": round(elapsed, 1),
        "per_minute": round(rate, 1),
        "path": cfg.get("xlsx_path", "exports/accounts.xlsx"),
    }


def auto_mail(cfg):
    print()
    print(section("quick create", "disposable email · one by one · xlsx on"))
    print(rule())
    target = ask_int("how many accounts", 1, 1, 500)
    shared_password = ask("password for all (blank = random each)")
    print(
        f"  {paint(str(target), Palette.BONE)} account(s) · sequential · "
        f"{paint(cfg.get('xlsx_path', 'exports/accounts.xlsx'), Palette.MUTED)}"
    )
    print()
    result = quick_run(cfg, target, password=shared_password)
    print()
    print(rule())
    made = result["made"]
    total = result["target"]
    attempts = result["attempts"]
    seconds = result["seconds"]
    rate = result["per_minute"]
    print(
        f"  {paint('done', Palette.MOSS)}  {paint(f'{made}/{total} created', Palette.BONE)}"
        f"  {paint(f'{attempts} attempts', Palette.MUTED)}"
        f"  {paint(f'{seconds}s', Palette.MUTED)}"
        f"  {paint(f'{rate}/min', Palette.MUTED)}"
    )
    print(f"  {paint('saved to', Palette.MUTED)} {paint(result['path'], Palette.BONE)}")


def phone_run(cfg):
    try:
        box = freephone.create()
    except Exception as exc:
        print(f"  {paint('number lookup failed', Palette.CLAY)} {paint(type(exc).__name__ + ': ' + str(exc), Palette.MUTED)}")
        return {}
    print(field("number", box["number"]))
    cfg.setdefault("otp", {})["mode"] = "freesms"
    account = {"phone": box["number"], "password": "", "sms_box": box}
    cfg["concurrency"] = 1
    return run_one(account, cfg)


def auto_phone(cfg):
    print()
    print(section("automatic phone", "public sms number · experimental"))
    print(rule())
    phone_run(cfg)


def settings(cfg):
    print()
    print(section("settings"))
    print(rule())
    print(field("config", "config.json"))
    print(field("headless", cfg.get("headless")))
    print(field("concurrency", cfg.get("concurrency")))
    print(field("entrypoints", ", ".join(cfg.get("entrypoints") or [])))
    print(field("otp mode", (cfg.get("otp") or {}).get("mode")))
    print(field("export", cfg.get("exports")))
    print(field("xlsx save", cfg.get("xlsx", False)))
    print(field("xlsx path", cfg.get("xlsx_path", "exports/accounts.xlsx")))
    print(field("personas", cfg.get("fingerprint_store")))
    for path in ("exports/accounts.jsonl", "results.jsonl"):
        target = Path(path)
        total = len(target.read_text(encoding="utf-8").splitlines()) if target.exists() else 0
        print(field(path, f"{total} records", width=22))
    xlsx_total = xlsx.count(cfg.get("xlsx_path", "exports/accounts.xlsx"))
    print(field("xlsx accounts", f"{xlsx_total} rows", width=22))
    twofa_cfg = cfg.get("twofa") or {}
    from .totp import SecretStore

    twofa_store = SecretStore(twofa_cfg.get("store", "state/2fa.json"))
    print(field("2fa store", f"{twofa_store.path} · {twofa_store.count()} secrets", width=22))
    print(field("2fa enroll", twofa_cfg.get("enroll", False), width=22))
    print()
    print(rule())
    print(f"  {paint('1', Palette.CLAY)}  toggle headless")
    print(f"  {paint('2', Palette.CLAY)}  change concurrency")
    print(f"  {paint('3', Palette.CLAY)}  change entrypoints")
    print(f"  {paint('4', Palette.CLAY)}  toggle xlsx save")
    print(f"  {paint('5', Palette.CLAY)}  rebuild xlsx from existing accounts")
    print(f"  {paint('6', Palette.CLAY)}  view or generate a totp code")
    print(f"  {paint('7', Palette.CLAY)}  toggle 2fa enrollment during signup")
    print(f"  {paint('8', Palette.CLAY)}  toggle profile picture upload")
    pick = ask("choose (blank = back)")
    if pick == "1":
        cfg["headless"] = not bool(cfg.get("headless"))
        print(f"  headless -> {paint(cfg['headless'], Palette.BONE)}")
    elif pick == "2":
        cfg["concurrency"] = ask_int("concurrency [4]", int(cfg.get("concurrency", 4)), 1, 16)
    elif pick == "3":
        raw = ask("entrypoints (comma separated) [www,mbasic]", ",".join(cfg.get("entrypoints") or []))
        cfg["entrypoints"] = [part.strip() for part in raw.split(",") if part.strip()]
    elif pick == "4":
        cfg["xlsx"] = not bool(cfg.get("xlsx", False))
        cfg.setdefault("xlsx_path", "exports/accounts.xlsx")
        print(f"  xlsx save -> {paint(cfg['xlsx'], Palette.BONE)}")
        print(f"  {paint('columns: uid · pass · 2fa secret · code · cookies', Palette.MUTED)}")
    elif pick == "5":
        from .backfill import run as backfill_run

        result = backfill_run(cfg.get("xlsx_path", "exports/accounts.xlsx"))
        print(
            f"  imported {paint(result['added'], Palette.BONE)} · already there "
            f"{paint(result['skipped'], Palette.MUTED)} · total {paint(result['rows'], Palette.BONE)} rows"
        )
    elif pick == "6":
        from .totp import build_otpauth, code_info, is_secret

        target = ask("uid, email or base32 secret")
        record = twofa_store.find(uid=target, email=target) or {}
        secret = target if is_secret(target) else record.get("secret", "")
        if not secret:
            print(f"  {paint('nothing stored for that account and it is not a secret', Palette.CLAY)}")
        else:
            info = code_info(
                secret,
                period=int(record.get("period") or 30),
                digits=int(record.get("digits") or 6),
                algorithm=record.get("algorithm") or "SHA1",
            )
            print(field("code", info["code"]))
            print(field("remaining", f"{info['remaining']}s / {info['period']}s"))
            print(field("secret", secret))
            print(field("uri", build_otpauth(secret, record.get("account") or target)))
    elif pick == "7":
        twofa_cfg = cfg.setdefault("twofa", {})
        twofa_cfg["enroll"] = not bool(twofa_cfg.get("enroll", False))
        print(f"  2fa enroll -> {paint(twofa_cfg['enroll'], Palette.BONE)}")
    elif pick == "8":
        cfg["profile_picture"] = not bool(cfg.get("profile_picture", False))
        cfg.setdefault("profile_picture_dir", "profiles/pfp")
        print(f"  profile picture -> {paint(cfg['profile_picture'], Palette.BONE)}")
    if pick in ("1", "2", "3", "4", "7", "8"):
        Path("config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        print(f"  {paint('saved to config.json', Palette.MUTED)}")


def merge_xlsx(cfg):
    print()
    print(section("merge xlsx", "many workbooks into one"))
    print(rule())
    raw = ask("xlsx files (comma separated)")
    sources = [part.strip() for part in raw.split(",") if part.strip()]
    if not sources:
        print(f"  {paint('no files given', Palette.CLAY)}")
        return
    missing = [path for path in sources if not Path(path).exists()]
    if missing:
        print(f"  {paint('missing', Palette.CLAY)} {', '.join(missing)}")
        return
    target = ask("output file", "exports/merged.xlsx")
    dedupe = ask("drop duplicate uids [y]", "y").lower() not in ("n", "no")
    result = xlsx.merge(target, sources, dedupe=dedupe)
    print(field("merged", f"{result['rows']} rows from {len(result['sources'])} file(s)"))
    print(field("saved", result["target"]))


def loop(cfg_path="config.json"):
    print(paint(BANNER, Palette.MOSS))
    print(f"  {paint('fast signup engine', Palette.CLAY)}  {paint('·', Palette.RULE)}  {paint('persona-locked', Palette.MUTED)}")
    print(rule())
    while True:
        cfg = load_config(cfg_path)
        print(f"  {paint('1', Palette.CLAY)}  manual account      {paint('your own email or phone', Palette.MUTED)}")
        print(f"  {paint('2', Palette.CLAY)}  quick create        {paint('enter how many · one by one · xlsx', Palette.MUTED)}")
        print(f"  {paint('3', Palette.CLAY)}  automatic phone     {paint('public sms number, experimental', Palette.MUTED)}")
        print(f"  {paint('4', Palette.CLAY)}  settings")
        print(f"  {paint('5', Palette.CLAY)}  telegram bot       {paint('remote control', Palette.MUTED)}")
        print(f"  {paint('6', Palette.CLAY)}  merge xlsx         {paint('many files into one', Palette.MUTED)}")
        print(f"  {paint('0', Palette.CLAY)}  exit")
        choice = ask("\nselect")
        try:
            if choice == "1":
                manual(cfg)
            elif choice == "2":
                auto_mail(cfg)
            elif choice == "3":
                auto_phone(cfg)
            elif choice == "4":
                settings(cfg)
            elif choice == "5":
                from .telegram import run as telegram_run

                telegram_run(cfg, cfg_path)
            elif choice == "6":
                merge_xlsx(cfg)
            elif choice in ("0", "q", "quit", "exit"):
                print(f"  {paint('bye.', Palette.MUTED)}")
                return
            else:
                continue
        except KeyboardInterrupt:
            print(f"\n  {paint('interrupted.', Palette.MUTED)}")
            return
        except Exception as exc:
            print(f"\n  {paint('error', Palette.CLAY)} {paint(type(exc).__name__ + ': ' + str(exc), Palette.MUTED)}")
        if choice in ("1", "2", "3"):
            press_enter()
