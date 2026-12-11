# fbforge/fbforge/__main__.py
import argparse
import csv
import json
import sys
from pathlib import Path

from .menu import loop as menu_loop
from .runner import run_all


def load_accounts(path):
    source = Path(path)
    raw = source.read_text(encoding="utf-8")
    if source.suffix.lower() == ".csv":
        rows = list(csv.DictReader(raw.splitlines()))
    else:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    return [row for row in rows if (row.get("email") or row.get("phone") or "").strip()]


def write_template(path, count):
    rows = [
        {
            "email": "",
            "phone": "",
            "password": "",
            "imap_password": "",
            "twofa_secret": "",
            "proxy": "",
            "persona_seed": "",
        }
        for _ in range(count)
    ]
    Path(path).write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def _ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def apply_otp_args(cfg, args):
    otp = cfg.setdefault("otp", {})
    imap = otp.setdefault("imap", {})
    if getattr(args, "otp_mode", None):
        otp["mode"] = args.otp_mode
    if getattr(args, "imap_user", None):
        imap["user"] = args.imap_user
        otp["mode"] = "imap"
    if getattr(args, "imap_password", None):
        imap["password"] = args.imap_password
        otp["mode"] = "imap"
    if getattr(args, "imap_host", None):
        imap["host"] = args.imap_host
    if getattr(args, "imap_port", None):
        imap["port"] = args.imap_port


def add_otp_args(parser):
    parser.add_argument("--otp-mode", choices=["manual", "imap", "http", "tempmail", "freesms", "totp"])
    parser.add_argument("--imap-user")
    parser.add_argument("--imap-password")
    parser.add_argument("--imap-host")
    parser.add_argument("--imap-port", type=int)
    parser.add_argument("--twofa-secret", help="base32 totp secret for --otp-mode totp")


def print_account(rec):
    print(f"status:   {rec.get('status')}")
    if rec.get("email"):
        print(f"email:    {rec['email']}")
    if rec.get("phone"):
        print(f"phone:    {rec['phone']}")
    print(f"password: {rec.get('password')}")
    if rec.get("uid"):
        print(f"uid:      {rec['uid']}")
    if rec.get("url"):
        print(f"url:      {rec['url']}")
    if rec.get("username"):
        print(f"username: {rec['username']}")
    if rec.get("twofa_secret"):
        print(f"2fa:      {rec['twofa_secret']}")
    if rec.get("twofa_code"):
        print(f"2fa code: {rec['twofa_code']}")
    if rec.get("twofa_uri"):
        print(f"2fa uri:  {rec['twofa_uri']}")
    if rec.get("cookie_header"):
        print(f"cookie:   {rec['cookie_header']}")
    if rec.get("cookies"):
        print(f"cookies:  {rec['cookies']}")
    if rec.get("cookie_file"):
        print(f"cookiefile: {rec['cookie_file']}")
    if rec.get("export"):
        print(f"export:   {rec['export']}")
    if rec.get("screenshot"):
        print(f"shot:     {rec['screenshot']}")


def interactive_create(cfg, args):
    print("fbforge create - fast headless signup with live OTP prompt")
    contact = getattr(args, "email", None) or getattr(args, "phone", None) or ""
    while not contact:
        contact = _ask("email or phone for this account (OTP is sent there): ")
        if contact and "@" in contact and "." not in contact.split("@")[-1]:
            print("  that email has no domain, try again")
            contact = ""
    email = contact if "@" in contact else ""
    phone = "" if email else contact
    password = getattr(args, "password", None) or _ask("password (blank = generate): ")
    proxy = getattr(args, "proxy", None) or _ask("proxy (blank = none): ")

    cfg["headless"] = not args.headed
    cfg["concurrency"] = 1
    apply_otp_args(cfg, args)

    account = {
        "email": email,
        "phone": phone,
        "password": password,
        "proxy": proxy,
        "twofa_secret": getattr(args, "twofa_secret", "") or "",
    }
    print(f"[fbforge] contact: {contact}")
    mode = (cfg.get("otp") or {}).get("mode", "manual")
    if mode == "manual":
        print("[fbforge] filling and submitting headless; paste the OTP when asked", flush=True)
    else:
        print(f"[fbforge] filling and submitting headless; OTP auto via {mode}", flush=True)

    out = run_all([account], cfg)
    rows = Path(out).read_text(encoding="utf-8").strip().splitlines()
    rec = json.loads(rows[-1]) if rows else {}
    print(f"results -> {out}")
    print_account(rec)
    return out


def totp_command(args):
    from . import totp as engine

    if args.selftest:
        engine.selftest()
        print("totp selftest: ok")
        return

    secret = (args.secret or "").strip()
    record = {}
    if args.account:
        record = engine.SecretStore(args.store).find(uid=args.account, email=args.account) or {}
        secret = secret or record.get("secret", "")
        if not secret:
            print(f"no stored 2fa secret for {args.account}")
            return
    if args.uri:
        parsed = engine.parse_otpauth(args.uri)
        secret = secret or parsed["secret"]
        record = {**parsed, **record}
    if not secret:
        secret = engine.generate_secret()
        print(f"secret:   {secret}")
        print(f"uri:      {engine.build_otpauth(secret, args.account or 'account')}")
    digits = int(args.digits or record.get("digits") or 6)
    period = int(args.period or record.get("period") or 30)
    algorithm = (args.algorithm or record.get("algorithm") or "SHA1").upper()
    info = engine.code_info(secret, period=period, digits=digits, algorithm=algorithm)
    if args.json:
        print(json.dumps({"secret": secret, **info}))
        return
    print(f"code:     {info['code']}")
    print(f"period:   {info['period']}s  remaining {info['remaining']}s")
    print(f"secret:   {secret}")


def main():
    if len(sys.argv) == 1:
        menu_loop()
        return

    parser = argparse.ArgumentParser(prog="fbforge")
    sub = parser.add_subparsers(dest="cmd", required=True)

    menu = sub.add_parser("menu", help="interactive menu")
    menu.add_argument("-c", "--config", default="config.json")

    run = sub.add_parser("run", help="create accounts from a jsonl/csv file")
    run.add_argument("accounts")
    run.add_argument("-c", "--config", default="config.json")
    run.add_argument("--concurrency", type=int)
    run.add_argument("--headless", action="store_true")
    run.add_argument("--headed", action="store_true")
    add_otp_args(run)

    template = sub.add_parser("template", help="write an empty accounts scaffold")
    template.add_argument("path", nargs="?", default="accounts.jsonl")
    template.add_argument("-n", "--count", type=int, default=5)

    backfill = sub.add_parser("backfill", help="import already created accounts into xlsx")
    backfill.add_argument("-c", "--config", default="config.json")
    backfill.add_argument("--target")

    telegram = sub.add_parser("telegram", help="control fbforge from a telegram bot")
    telegram.add_argument("-c", "--config", default="config.json")

    merge = sub.add_parser("merge", help="merge xlsx files into one workbook")
    merge.add_argument("target")
    merge.add_argument("sources", nargs="+")
    merge.add_argument("--keep-duplicates", action="store_true")

    totp = sub.add_parser("totp", help="generate or inspect totp 2fa codes")
    totp.add_argument("secret", nargs="?")
    totp.add_argument("--uri")
    totp.add_argument("--account")
    totp.add_argument("--store", default="state/2fa.json")
    totp.add_argument("--digits", type=int)
    totp.add_argument("--period", type=int)
    totp.add_argument("--algorithm", choices=["SHA1", "SHA256", "SHA512"])
    totp.add_argument("--json", action="store_true")
    totp.add_argument("--selftest", action="store_true")

    create = sub.add_parser("create", help="create one account fast, headless, OTP prompt")
    create.add_argument("-c", "--config", default="config.json")
    create.add_argument("--headed", action="store_true")
    create.add_argument("--email")
    create.add_argument("--phone")
    create.add_argument("--password")
    create.add_argument("--proxy")
    add_otp_args(create)

    args = parser.parse_args()

    if args.cmd == "menu":
        menu_loop(args.config)
        return

    if args.cmd == "template":
        write_template(args.path, args.count)
        print(args.path)
        return

    if args.cmd == "totp":
        totp_command(args)
        return

    if args.cmd == "merge":
        from .xlsx import merge as xlsx_merge

        result = xlsx_merge(args.target, args.sources, dedupe=not args.keep_duplicates)
        print(json.dumps(result))
        return

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    if args.cmd == "telegram":
        from .telegram import run as telegram_run

        telegram_run(cfg, args.config)
        return
    if args.cmd == "backfill":
        from .backfill import run as backfill_run

        result = backfill_run(args.target or cfg.get("xlsx_path", "exports/accounts.xlsx"))
        print(json.dumps(result))
        return
    if args.cmd == "create":
        interactive_create(cfg, args)
        return

    apply_otp_args(cfg, args)
    if args.concurrency:
        cfg["concurrency"] = args.concurrency
    if args.headless:
        cfg["headless"] = True
    if args.headed:
        cfg["headless"] = False

    accounts = load_accounts(args.accounts)
    if not accounts:
        raise SystemExit("no rows with email or phone in input file")

    out_path = run_all(accounts, cfg)
    print(f"results -> {out_path}")


if __name__ == "__main__":
    main()
