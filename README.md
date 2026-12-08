# fbforge

Fast, persona-locked account creation engine for testing and automation workflows.
Every account gets a unique browser fingerprint from a persistent ledger, a full
registration flow, automatic OTP retrieval, and a cookie export ready for reuse.

```
  ______ ____  ____ _____ ____  _____ ______
 |  ____|  _ \|  _ \_   _/ __ \|  __ \  ____|
 | |__  | |_) | |_) || || |  | | |__) | |__
 |  __| |  _ <|  _ < | || |  | |  _  /|  __|
 | |    | |_) | |_) || || |__| | | \ \| |____
 |_|    |____/|____/_____\____/|_|  \_\______|
```

## install

one line:

```bash
curl -fsSL https://raw.githubusercontent.com/Anonymousyasin/fbforge/main/install.sh | bash
```

Then:

```bash
cd ~/.fbforge && python3 -m fbforge
```

## manual setup

```bash
git clone https://github.com/Anonymousyasin/fbforge.git ~/.fbforge
cd ~/.fbforge
python3 -m pip install -r requirements.txt
cp config.example.json config.json
python3 -m fbforge
```

Install a browser and driver if the script did not:

```bash
# Termux
pkg install -y python chromium chromium-chromedriver

# Debian / Ubuntu
sudo apt install -y chromium chromium-driver python3-pip
```

Set explicit paths if auto-detection misses them:

```json
{
  "chrome_binary": "/usr/bin/chromium",
  "chromedriver": "/usr/bin/chromedriver"
}
```

## menu

```bash
python3 -m fbforge
```

```
1  manual account       your own email or phone
2  automatic account    free tempmail, no input
3  automatic phone      public sms number, experimental
4  settings
0  exit
```

Settings includes a `xlsx save` toggle. When on, every account that reaches
`status: created` is written straight to `exports/accounts.xlsx` as
`uid | pass | cookies`. No extra profile request, no live check delay.

Manual mode asks for an email or phone, an optional password and proxy, then runs
the signup with either a pasted OTP or an IMAP inbox. Automatic mode asks for two
numbers: accounts per loop and how many loops. Each loop creates one disposable
inbox and one account at a time until that loop's target is reached or its attempt
cap is hit, then the next loop starts. No proxy prompt. It never runs a batch in
parallel; each success counts toward the target and failures are retried
automatically.

## cli

```bash
python3 -m fbforge create
python3 -m fbforge create --email you@mail.com --password 'Passw0rd!'
python3 -m fbforge create --email you@mail.com --otp-mode imap \
  --imap-user you@mail.com --imap-password 'app-password'
python3 -m fbforge run accounts.jsonl --concurrency 4
python3 -m fbforge template accounts.jsonl -n 5
```

## output

Each successful account prints:

```
status:   created
email:    user@mail.tm
password: ...
uid:      6159...
url:      https://www.facebook.com/profile.php?id=6159...
cookie:   datr=...; sb=...; c_user=...
cookies:  profiles/user_mail_tm.cookies.json
export:   exports/accounts.jsonl
```

Files:

| path | content |
| --- | --- |
| `profiles/<account>.cookies.json` | full cookie list as JSON |
| `profiles/<account>.cookie.txt` | one-line cookie header |
| `exports/accounts.jsonl` | one JSON record per created account |
| `exports/accounts.xlsx` | `uid`, `pass`, `cookies` rows from created accounts |
| `results.jsonl` | every run, including failures |
| `state/fingerprints.json` | fingerprint ledger and account bindings |

The xlsx file is a real workbook written without extra dependencies. It is only
touched when `xlsx` is enabled in settings or `config.json`.

## xlsx save

`settings -> 4` toggles the workbook. The runner reads `c_user` from the session
cookies the moment the signup reports `created`, then appends the row. Duplicate
UIDs are ignored. The final columns are exactly:

```
uid | pass | cookies
```

`settings -> 5` rebuilds the sheet from accounts already on disk. It scans
`exports/accounts.jsonl`, `results.jsonl` and `profiles/*.cookies.json`, pulls
`c_user` out of every cookie set, rebuilds the header when an old record has no
cookie string, and appends only UIDs missing from the workbook. Same job from
the CLI:

```bash
python3 -m fbforge backfill
```

## fingerprints

Each account is bound to a deterministic persona generated from its email or
phone. The persona includes user agent, Chrome version, platform, screen, cores,
memory, timezone, GPU, canvas seed, audio seed and language headers. The ledger
at `state/fingerprints.json` refuses to hand the same persona to a second
account, while a rerun of the same account keeps its original persona.

Delete `state/fingerprints.json` only when you intentionally want a fresh
persona pool.

## signup flow

1. create a persona and start Chrome with matching UA, timezone and CDP overrides
2. navigate to the signup entrypoint
3. fill first name, last name, contact, password and birthday in one JS call
4. pick birthday and gender from the combobox layer when the Bloks form is served
5. submit, poll state, solve captcha through CapSolver when configured
6. retrieve the OTP from manual input, IMAP, tempmail or public SMS
7. detect `c_user`, save cookies, print UID and profile URL
8. append the account to `exports/accounts.jsonl`

## otp providers

| mode | source |
| --- | --- |
| `manual` | terminal prompt |
| `imap` | any IMAP inbox |
| `http` | JSON endpoint at `otp.http.url` |
| `tempmail` | mail.tm, inboxes.com, guerrillamail |
| `freesms` | receive-sms-free.cc public numbers |

Automatic email mode uses mail.tm first, then inboxes.com, then guerrillamail.
Automatic phone mode is best-effort: public numbers are shared, frequently rate
limited and often already registered.

## config

| key | default | purpose |
| --- | --- | --- |
| `concurrency` | `4` | parallel CLI `run` sessions; automatic menu is always sequential |
| `headless` | `true` | run without a display |
| `fast` | `true` | `page_load_strategy = none` |
| `poll_interval` | `0.12` | state probe interval in seconds |
| `state_timeout` | `25` | max wait after submit |
| `form_timeout` | `12` | max wait for signup fields |
| `entrypoints` | `www,mbasic` | fallback order |
| `randomize_timezone` | `true` | pick timezone from persona |
| `proxies` | `[]` | proxy pool |
| `fingerprint_store` | `state/fingerprints.json` | persona ledger |
| `screenshots` | `false` | save failure screenshots |
| `xlsx` | `false` | write created accounts to the workbook |
| `xlsx_path` | `exports/accounts.xlsx` | workbook location |
| `otp_attempts` | `2` | retries for a rejected code |

## project layout

```
fbforge/
  __main__.py     cli and menu entrypoint
  menu.py         interactive menu
  runner.py       browser flow and account output
  persona.py      deterministic fingerprint engine
  stealth.py      stealth patches and page scripts
  fingerprint.py  compatibility wrapper
  identity.py     names, birthdays, passwords
  otp.py          manual, imap, http, tempmail, freesms
  tempmail.py     disposable inbox providers
  freephone.py    public sms number provider
  xlsx.py         dependency-free xlsx writer
  captcha.py      capsolver client
  config.json     runtime configuration
```

## troubleshooting

| symptom | fix |
| --- | --- |
| `chromedriver` not found | set `chromedriver` in `config.json` |
| fields timeout | try `"entrypoints": ["mbasic", "www"]` |
| checkpoint after OTP | runner saves the session if `c_user` exists; check `notes` |
| no OTP mail | provider may be slow; rerun or switch tempmail provider |
| captcha loop | add a CapSolver key under `captcha.api_key` |
| proxy rejected | use a residential proxy, not a datacenter range |

## license

MIT
