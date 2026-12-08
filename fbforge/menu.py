# fbforge/fbforge/menu.py
import json
import shutil
from pathlib import Path

from . import freephone, tempmail, xlsx
from .runner import run_all

BANNER = r"""
  ______ ____  ____ _____ ____  _____ ______
 |  ____|  _ \|  _ \_   _/ __ \|  __ \  ____|
 | |__  | |_) | |_) || || |  | | |__) | |__
 |  __| |  _ <|  _ < | || |  | |  _  /|  __|
 | |    | |_) | |_) || || |__| | | \ \| |____
 |_|    |____/|____/_____\____/|_|  \_\______|
        fast signup engine  ·  persona-locked
"""


def ask(prompt, default=""):
    try:
        value = input(prompt).strip()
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
    ask("\nenter to continue ")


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


def show(rec):
    print()
    print(f"  status    {rec.get('status')}")
    if rec.get("email"):
        print(f"  email     {rec['email']}")
    if rec.get("phone"):
        print(f"  phone     {rec['phone']}")
    print(f"  password  {rec.get('password')}")
    if rec.get("uid"):
        print(f"  uid       {rec['uid']}")
    if rec.get("url"):
        print(f"  url       {rec['url']}")
    if rec.get("cookie_header"):
        print(f"  cookie    {rec['cookie_header']}")
    if rec.get("cookies"):
        print(f"  file      {rec['cookies']}")
    if rec.get("export"):
        print(f"  export    {rec['export']}")
    if rec.get("notes"):
        print(f"  notes     {', '.join(rec['notes'])}")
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


def manual(cfg):
    print("\nmanual account")
    contact = ""
    while not contact:
        contact = ask("email or phone: ")
        if contact and "@" in contact and "." not in contact.split("@")[-1]:
            print("  invalid email domain")
            contact = ""
    email = contact if "@" in contact else ""
    phone = "" if email else contact
    password = ask("password (blank = generate): ")
    proxy = ask("proxy (blank = none): ")
    print("\notp delivery")
    print("  1  manual (you paste the code)")
    print("  2  imap (reads your inbox)")
    mode = ask("choose [1]: ", "1")
    if mode == "2":
        cfg.setdefault("otp", {})["mode"] = "imap"
        imap = cfg["otp"].setdefault("imap", {})
        imap["host"] = ask("imap host [imap.gmail.com]: ", imap.get("host") or "imap.gmail.com")
        imap["user"] = ask("imap user: ", imap.get("user") or email)
        imap["password"] = ask("imap app password: ", imap.get("password") or "")
    else:
        cfg.setdefault("otp", {})["mode"] = "manual"
    account = {"email": email, "phone": phone, "password": password, "proxy": proxy}
    run_one(account, cfg)


def _signup_batch(cfg, provider, target, label):
    limit = max(target * 3, target + 10)
    made = 0
    attempt = 0
    while made < target and attempt < limit:
        attempt += 1
        try:
            box = tempmail.create(provider)
        except Exception as exc:
            print(f"  [{label} {attempt}] inbox failed: {type(exc).__name__}: {exc}")
            continue
        print(f"  [{label} {attempt}] create {made + 1}/{target} · {box['email']} via {box['provider']}")
        account = {
            "email": box["email"],
            "password": "",
            "proxy": "",
            "mailbox": box,
        }
        rec = run_one(account, cfg)
        if rec.get("status") == "created" and rec.get("uid"):
            made += 1
            print(f"  progress {label} {made}/{target} · uid {rec['uid']}")
        else:
            print(f"  miss · {rec.get('status')} · next")
    return made, attempt


def auto_mail(cfg):
    print("\nautomatic signup · disposable email · sequential")
    target = ask_int("accounts per loop [1]: ", 1, 1, 500)
    loops = ask_int("loops [1]: ", 1, 1, 100)
    print("  provider: 1 auto  2 mail.tm  3 inboxes.com  4 guerrillamail")
    pick = ask("choose [1]: ", "1")
    provider = {"1": "auto", "2": "mail.tm", "3": "inboxes.com", "4": "guerrillamail"}.get(pick, "auto")
    cfg.setdefault("otp", {})["mode"] = "tempmail"
    cfg["concurrency"] = 1
    total_made = 0
    total_attempts = 0
    print(f"  {loops} loop(s) × {target} account(s), one at a time\n")
    for index in range(1, loops + 1):
        print(f"  loop {index}/{loops}")
        made, attempt = _signup_batch(cfg, provider, target, f"{index}")
        total_made += made
        total_attempts += attempt
        print(f"  loop {index} done · {made}/{target} created · attempts {attempt}\n")
        if made < target:
            print("  loop hit the attempt cap, moving on")
    print(f"  finished {total_made}/{loops * target} across {loops} loop(s) · attempts {total_attempts}")


def auto_phone(cfg):
    print("\nautomatic signup · public sms number (experimental)")
    print("  public numbers are shared and often already blocked by facebook.")
    proxy = ask("proxy (blank = none): ")
    try:
        box = freephone.create()
    except Exception as exc:
        print(f"  number lookup failed: {type(exc).__name__}: {exc}")
        return
    print(f"  number {box['number']}")
    cfg.setdefault("otp", {})["mode"] = "freesms"
    account = {"phone": box["number"], "password": "", "proxy": proxy, "sms_box": box}
    run_one(account, cfg)


def settings(cfg):
    print("\nsettings")
    print(f"  config       config.json")
    print(f"  headless     {cfg.get('headless')}")
    print(f"  concurrency  {cfg.get('concurrency')}")
    print(f"  entrypoints  {', '.join(cfg.get('entrypoints') or [])}")
    print(f"  otp mode     {(cfg.get('otp') or {}).get('mode')}")
    print(f"  export       {cfg.get('exports')}")
    print(f"  xlsx save    {cfg.get('xlsx', False)}")
    print(f"  xlsx path    {cfg.get('xlsx_path', 'exports/accounts.xlsx')}")
    print(f"  personas     {cfg.get('fingerprint_store')}")
    for path in ("exports/accounts.jsonl", "results.jsonl"):
        target = Path(path)
        total = len(target.read_text(encoding="utf-8").splitlines()) if target.exists() else 0
        print(f"  {path:<22} {total} records")
    xlsx_total = xlsx.count(cfg.get("xlsx_path", "exports/accounts.xlsx"))
    print(f"  xlsx accounts          {xlsx_total} rows")
    print("\n  1  toggle headless")
    print("  2  change concurrency")
    print("  3  change entrypoints")
    print("  4  toggle xlsx save")
    print("  5  rebuild xlsx from existing accounts")
    pick = ask("choose (blank = back): ")
    if pick == "1":
        cfg["headless"] = not bool(cfg.get("headless"))
        print(f"  headless -> {cfg['headless']}")
    elif pick == "2":
        cfg["concurrency"] = ask_int("concurrency [4]: ", int(cfg.get("concurrency", 4)), 1, 16)
    elif pick == "3":
        raw = ask("entrypoints (comma separated) [www,mbasic]: ", ",".join(cfg.get("entrypoints") or []))
        cfg["entrypoints"] = [part.strip() for part in raw.split(",") if part.strip()]
    elif pick == "4":
        cfg["xlsx"] = not bool(cfg.get("xlsx", False))
        cfg.setdefault("xlsx_path", "exports/accounts.xlsx")
        print(f"  xlsx save -> {cfg['xlsx']}")
        print("  created accounts are written: uid - pass - cookies")
    elif pick == "5":
        from .backfill import run as backfill_run

        result = backfill_run(cfg.get("xlsx_path", "exports/accounts.xlsx"))
        print(
            f"  imported {result['added']} · already there {result['skipped']} "
            f"· total {result['rows']} rows"
        )
    if pick in ("1", "2", "3", "4"):
        Path("config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        print("  saved to config.json")


def loop(cfg_path="config.json"):
    print(BANNER)
    while True:
        cfg = load_config(cfg_path)
        print("  1  manual account       your own email or phone")
        print("  2  automatic account    free tempmail, no input")
        print("  3  automatic phone      public sms number, experimental")
        print("  4  settings")
        print("  0  exit")
        choice = ask("\nselect: ")
        try:
            if choice == "1":
                manual(cfg)
            elif choice == "2":
                auto_mail(cfg)
            elif choice == "3":
                auto_phone(cfg)
            elif choice == "4":
                settings(cfg)
            elif choice in ("0", "q", "quit", "exit"):
                print("bye.")
                return
            else:
                continue
        except KeyboardInterrupt:
            print("\ninterrupted.")
            return
        except Exception as exc:
            print(f"\n  error: {type(exc).__name__}: {exc}")
        if choice in ("1", "2", "3"):
            press_enter()
