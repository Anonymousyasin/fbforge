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

fbforge needs 64-bit Termux (`aarch64` or `x86_64`) because Termux's chromium
package is 64-bit. The installer enables `x11-repo`, installs `chromium` (which
ships `chromedriver`), and wires both paths into `config.json`.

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
# Termux (64-bit only)
pkg install -y python x11-repo chromium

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

### if chromedriver exits with status 1

That means the driver crashed on startup, almost always because the chromium
package is missing or half-installed. Check both binaries yourself:

```bash
chromium --version
chromedriver --version
```

If either fails:

```bash
pkg update
pkg upgrade -y
dpkg --configure -a
pkg install -y x11-repo chromium
```

A half-upgraded Termux (stale `libplacebo`/`ffmpeg`) leaves chromium unconfigured,
so `pkg upgrade` first is what actually fixes it. `chromium` ships the browser and
`chromedriver` together. If the package is not found in the mirror, run
`termux-change-repo`, pick a working mirror, and retry. 32-bit Termux (`arm`,
`i686`) cannot install chromium at all.

## menu

```bash
python3 -m fbforge
```

```
1  manual account       your own email or phone
2  quick create         enter how many · one by one · xlsx
3  automatic phone      public sms number, experimental
4  settings
0  exit
```

Settings includes a `xlsx save` toggle. When on, every account that reaches
`status: created` is written straight to `exports/accounts.xlsx` as
`uid | pass | 2fa secret | code | cookies`. No extra profile request, no live check delay.

Manual mode asks only for first name, last name and password. It creates a
disposable inbox exactly like automatic mode and runs one signup with that
address, then prints the result. No proxy prompt, no OTP menu, and nothing is
saved afterwards: no xlsx, no exports, no cookie files. Automatic mode asks for
two things: how many accounts, and an optional shared password for all of them
(blank = a random password per account). It then creates them strictly one at a time, never in
parallel, with the xlsx save forced on, driver reuse, blocked assets and tight
polling for maximum speed. Each attempt builds one disposable inbox, runs it
sequentially, counts the successes and retries until the target is reached or the
attempt cap is hit. No proxy prompt.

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
uid | pass | 2fa secret | code | cookies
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
| `totp` | rolling authenticator code from a stored 2fa secret |

Automatic email mode uses mail.tm first, then inboxes.com, then guerrillamail.
Automatic phone mode is best-effort: public numbers are shared, frequently rate
limited and often already registered.

## totp 2fa

`fbforge` can keep an authenticator secret per account and generate the rolling
code whenever it is needed. Secrets live in `state/2fa.json` (chmod 600), keyed by
uid, email or phone.

```bash
python3 -m fbforge totp                          # generate a fresh secret
python3 -m fbforge totp JBSWY3DPEHPK3PXP          # code for a secret
python3 -m fbforge totp --uri 'otpauth://totp/Facebook:me@x.com?secret=...&issuer=Facebook'
python3 -m fbforge totp --account 6159...         # code from the store
python3 -m fbforge totp --selftest                # RFC 6238 vectors
```

Every created account gets a secret written to the store and the current code
written to `rec["twofa_code"]`, `exports/accounts.jsonl` and the workbook. Set
`twofa.enroll` to `true` (menu `settings -> 7`) to also visit the 2FA setup page
after signup, scrape the `otpauth://` secret, enter the generated code and save it.
`otp.mode: "totp"` makes the signup OTP step use the stored authenticator code
instead of email or SMS.

## telegram

The whole toolkit is controllable from Telegram. Fill `telegram.token` and
`telegram.password` in `config.json`, then:

```bash
python3 -m fbforge telegram
# or menu -> 5
```

The bot refuses to start without a password. `telegram.allowed_chat_ids` is an
optional whitelist of chat IDs that skip the password entirely; leave it empty
to let any chat try the password. Sessions expire after `session_minutes`
(default 120).

`/start` shows a persistent reply keyboard (`/panel` reopens it):

```
📊 Stats        📋 Tasks
📤 Export       🆘 Support
👥 Accounts     🤖 I am New?
🛒 Proxies      ⚙ Settings
```

Each key drives a real function: stats reads account/xlsx/2fa counts, tasks
opens the job buttons, export sends the workbook, proxies edits the proxy
pool, accounts lists recent accounts, and the rest open help or settings.
Telegram does not let bots choose button colors; the emoji labels in a two
column keyboard are the closest the Bot API allows.

Commands: `/login <pass>`, `/menu`, `/create N`, `/manual first last [pass]`,
`/phone`, `/run` (then send an accounts jsonl/csv file), `/template N`,
`/status`, `/settings`, `/set key value`, `/accounts [N]`, `/cookie UID`,
`/totp [secret|uid]`, `/export`, `/backfill`, `/stop`, `/logout`.

Jobs run in the background one at a time; their console output streams back to
the chat. `/stop` halts between accounts.

## hosting 24/7

Three ways to keep the bot online, all in `deploy/`.

**vps with systemd (recommended)**

```bash
scp -r fbforge config.json root@your-server:/root/
ssh root@your-server
cd /root/fbforge && ./deploy/deploy.sh
journalctl -u fbforge-bot -f
```

`deploy.sh` installs to `/opt/fbforge`, creates the service, enables it on boot
and restarts it on crashes. Tokens can live in `/opt/fbforge/.env` instead of
`config.json`:

```
FBFORGE_TG_TOKEN=...
FBFORGE_TG_PASSWORD=...
```

**docker**

```bash
cd fbforge
cp deploy/.env.example deploy/.env   # fill it
docker compose -f deploy/docker-compose.yml up -d --build
docker logs -f fbforge-bot
```

`restart: unless-stopped` brings it back after reboots.

**phone with termux**

```bash
pkg install termux-boot
cp deploy/termux-boot.sh ~/.termux/boot/fbforge-bot.sh
chmod +x ~/.termux/boot/fbforge-bot.sh
```

Termux:Boot runs it after each reboot and the script holds a wake lock.

Nowhere to run it yet? Give me SSH access or a hosting token and I deploy it
straight from here.

## profile pictures

`profile_picture: true` makes every created account try to set a unique avatar
after the session lands. Avatars are generated locally with zero dependencies
(`avatar.py` writes real PNGs) and cached under `profile_picture_dir`
(default `profiles/pfp/`). The runner opens the profile picture editor, feeds the
file input, and clicks save when a button appears. It is best effort: the result
is recorded as `pfp` in the account record and `pfp:*` in `notes`. Toggle it from
menu `settings -> 8` or the Telegram settings panel.

## android apk

`android/` is a standalone Android app for the same package, built with
Chaquopy (embedded Python). It keeps the CLI untouched and adds a GUI for the
parts that make sense on a phone:

- run the Telegram bot as a foreground service, 24/7 with a notification
- edit the bot token and password in-app
- TOTP code generator
- recent accounts viewer
- export the xlsx workbook through the Android share sheet
- backfill and multi-file merge
- live console of the bot output

Build it with the GitHub workflow (`android apk` in
`.github/workflows/android.yml`, artifact `fbforge-debug-apk`), or locally:

```bash
cd android
./sync_python.sh
gradle assembleDebug
```

Install `android/app/build/outputs/apk/debug/app-debug.apk` on the phone.

What it does not do: the account signup itself. That needs Selenium driving
Chrome, which is the desktop/Termux CLI path (`python3 -m fbforge`). The APK is
the always-on bot and toolbox; `fbview/` is the WebView session app.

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
| `xlsx_batch` | `false` | buffer workbook rows and flush once at the end |
| `reuse_driver` | `false` | keep one Chrome alive across sequential accounts |
| `xlsx_path` | `exports/accounts.xlsx` | workbook location |
| `otp_attempts` | `2` | retries for a rejected code |
| `twofa.store` | `state/2fa.json` | authenticator secret ledger |
| `twofa.enroll` | `false` | visit the 2FA setup page after signup |
| `twofa.save_secret` | `true` | write a secret for every created account |
| `twofa.digits` | `6` | totp code length |
| `twofa.period` | `30` | totp window in seconds |
| `twofa.algorithm` | `SHA1` | totp hmac hash |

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
  otp.py          manual, imap, http, tempmail, freesms, totp
  totp.py         rfc 6238 engine, otpauth parsing, secret store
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
