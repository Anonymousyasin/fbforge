# fbforge/fbforge/runner.py
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from .captcha import CapSolver, inject_token
from .fingerprint import build_fingerprint, summary as fingerprint_summary
from .identity import build_profile
from .otp import build_otp
from .xlsx import append_account as xlsx_append
from .stealth import (
    BULK_FILL_JS,
    CHECKPOINT_JS,
    CLICK_SEX_JS,
    FILL_OTP_JS,
    OPEN_COMBO_JS,
    PICK_OPTION_JS,
    SET_SELECT_JS,
    SET_VALUE_JS,
    STATE_PROBE_JS,
    SUBMIT_JS,
    USERNAME_JS,
    build_stealth,
)

CODE_SELECTORS = [
    'input[name="code"]',
    "input#code",
    'input[autocomplete="one-time-code"]',
    'input[aria-label*="code" i]',
    'input[aria-label*="confirmation" i]',
    'input[placeholder*="code" i]',
    'input[placeholder*="confirmation" i]',
    'input[inputmode="numeric"]',
    'input[data-testid*="code" i]',
    '[contenteditable="true"][aria-label*="code" i]',
    '[role="textbox"][aria-label*="code" i]',
    '[contenteditable="true"]',
]

CODE_HINTS = (
    "confirmation code",
    "enter the code",
    "enter that code",
    "sent a code",
    "code we sent",
    "code we've sent",
    "digit code",
    "security code",
    "verification code",
    "confirm your account",
    "get a code",
)

OTP_BUTTON_TEXTS = ("Continue", "Confirm", "Next", "Verify", "Submit", "Done")

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

CAPTCHA_IFRAMES = (
    'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], '
    'iframe[src*="arkose"], iframe[src*="funcaptcha"]'
)

PREFIX = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")


def _default_binary():
    for candidate in (Path(PREFIX) / "bin/chromium-browser", Path(PREFIX) / "bin/chromium"):
        if candidate.exists():
            return str(candidate)
    return ""


def _default_driver():
    candidate = Path(PREFIX) / "bin/chromedriver"
    return str(candidate) if candidate.exists() else ""


def _norm_proxy(value):
    value = (value or "").strip()
    if not value:
        return ""
    return value if "://" in value else "http://" + value


def _pick_proxy(cfg, account):
    value = account.get("proxy")
    if value:
        return _norm_proxy(value)
    pools = cfg.get("proxies") or []
    return _norm_proxy(random.choice(pools)) if pools else ""


def build_driver(cfg, account, fp=None):
    fp = fp or build_fingerprint(cfg, account)
    options = Options()
    binary = cfg.get("chrome_binary") or _default_binary()
    if binary:
        options.binary_location = binary
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--no-first-run")
    options.add_argument("--no-default-browser-check")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-background-timer-throttling")
    options.add_argument("--disable-backgrounding-occluded-windows")
    options.add_argument("--disable-renderer-backgrounding")
    options.add_argument("--disable-background-networking")
    options.add_argument("--disable-component-update")
    options.add_argument("--disable-default-apps")
    options.add_argument("--disable-domain-reliability")
    options.add_argument("--disable-client-side-phishing-detection")
    options.add_argument("--disable-breakpad")
    options.add_argument("--disable-hang-monitor")
    options.add_argument("--disable-prompt-on-repost")
    options.add_argument("--disable-ipc-flooding-protection")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-sync")
    options.add_argument("--mute-audio")
    options.add_argument("--no-pings")
    options.add_argument("--metrics-recording-only")
    options.add_argument("--hide-scrollbars")
    options.add_argument("--force-color-profile=srgb")
    options.add_argument("--webrtc-ip-handling-policy=disable_non_proxied_udp")
    options.add_argument("--enforce-webrtc-ip-permission-check")
    options.add_argument(f"--window-size={fp['width']},{fp['height']}")
    options.add_argument("--lang=en-US")
    options.add_argument(f"--user-agent={fp['ua']}")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    if cfg.get("fast", True):
        options.page_load_strategy = "none"
    proxy = _pick_proxy(cfg, account)
    if proxy:
        options.add_argument(f"--proxy-server={proxy}")
    if cfg.get("headless", True):
        options.add_argument("--headless=new")
    prefs = {"intl.accept_languages": "en-US,en"}
    if cfg.get("block_assets"):
        prefs["profile.managed_default_content_settings.images"] = 2
    options.add_experimental_option("prefs", prefs)
    driver = webdriver.Chrome(
        service=Service(cfg.get("chromedriver") or _default_driver()),
        options=options,
    )
    driver.set_page_load_timeout(int(cfg.get("page_load_timeout", 30)))
    driver.set_script_timeout(30)
    driver.implicitly_wait(0)
    try:
        driver.execute_cdp_cmd(
            "Network.setUserAgentOverride",
            {
                "userAgent": fp["ua"],
                "acceptLanguage": fp["lang_header"],
                "platform": fp["platform"],
                "userAgentMetadata": {
                    "brands": fp["brands"],
                    "fullVersion": f"{fp['major']}.0.0.0",
                    "fullVersionList": fp["brands"],
                    "platform": fp["ua_platform"],
                    "platformVersion": fp["platform_version"],
                    "architecture": "x86",
                    "model": "",
                    "mobile": False,
                    "bitness": "64",
                    "wow64": False,
                },
            },
        )
        driver.execute_cdp_cmd(
            "Emulation.setTimezoneOverride", {"timezoneId": fp["timezone"]}
        )
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument", {"source": build_stealth(fp)}
        )
    except WebDriverException:
        try:
            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument", {"source": build_stealth(fp)}
            )
        except WebDriverException:
            pass
    return driver


def _wait(driver, selector, timeout=12):
    return WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, selector))
    )


def _exists(driver, selector):
    try:
        return bool(driver.find_elements(By.CSS_SELECTOR, selector))
    except WebDriverException:
        return False


def _click(driver, selector):
    try:
        elements = driver.find_elements(By.CSS_SELECTOR, selector)
    except WebDriverException:
        return False
    if not elements:
        return False
    element = elements[0]
    try:
        element.click()
    except WebDriverException:
        try:
            driver.execute_script("arguments[0].click();", element)
        except WebDriverException:
            return False
    return True


def _click_xpath(driver, xpath):
    elements = driver.find_elements(By.XPATH, xpath)
    if not elements:
        return False
    driver.execute_script(
        "arguments[0].scrollIntoView({block:'center'}); arguments[0].click();", elements[0]
    )
    return True


def _click_text(driver, labels):
    for label in labels:
        xpath = (
            '//*[@role="button" or self::button or @type="submit"]'
            f'[normalize-space(.)="{label}"]'
        )
        if _click_xpath(driver, xpath):
            return True
    return False


def _visible(elements):
    for element in elements:
        try:
            if element.is_displayed():
                return element
        except WebDriverException:
            continue
    return None


def _fill(element, value):
    try:
        if element.parent.execute_script(SET_VALUE_JS, element, value):
            return
    except Exception:
        pass
    element.clear()
    element.send_keys(value)


def _first(driver, selectors, timeout=12):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for selector in selectors:
            try:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
            except WebDriverException:
                elements = []
            found = _visible(elements)
            if found:
                return found
        time.sleep(0.08)
    raise TimeoutException(f"missing fields: {selectors}")


def dismiss_consent(driver):
    for selector in (
        'button[data-cookiebanner="accept_button"]',
        'button[title="Allow all cookies"]',
        'button[aria-label="Allow all cookies"]',
        'button[data-testid="cookie-policy-manage-dialog-accept-button"]',
    ):
        if _exists(driver, selector):
            _click(driver, selector)
            return
    for label in ("Allow all cookies", "Only allow essential cookies", "Accept all"):
        if _click_xpath(driver, f'//div[@role="button" and normalize-space(.)="{label}"]'):
            return


def _pick_option(driver, labels, candidates, combo_timeout=5.0, option_timeout=3.0):
    deadline = time.time() + combo_timeout
    opened = False
    last_open = 0.0
    while time.time() < deadline:
        now = time.time()
        if not opened or now - last_open > 0.9:
            try:
                opened = bool(driver.execute_script(OPEN_COMBO_JS, labels))
                last_open = now
            except WebDriverException:
                opened = False
            if not opened:
                time.sleep(0.05)
                continue
        try:
            if driver.execute_script(PICK_OPTION_JS, candidates):
                return True
        except WebDriverException:
            pass
        time.sleep(0.035)
    for element in driver.find_elements(By.CSS_SELECTOR, 'div[role="combobox"]'):
        try:
            aria = (element.get_attribute("aria-label") or "").lower()
            if not any(label.lower() in aria for label in labels):
                continue
            element.send_keys(candidates[0])
            time.sleep(0.05)
            element.send_keys(Keys.ENTER)
            return True
        except Exception:
            continue
    return False


def _select_dob(driver, profile):
    month_name = MONTHS[int(profile.month) - 1]
    gender = "Female" if profile.sex == "1" else "Male"
    has_combo = bool(driver.find_elements(By.CSS_SELECTOR, 'div[role="combobox"]'))
    if has_combo:
        _pick_option(driver, ["Month", "month"], [month_name, month_name[:3]])
        _pick_option(driver, ["Day", "day"], [str(int(profile.day)), f"{int(profile.day):02d}"])
        _pick_option(driver, ["Year", "year"], [profile.year])
        if not _pick_option(driver, ["Gender", "gender"], [gender]):
            try:
                driver.execute_script(CLICK_SEX_JS, profile.sex)
            except WebDriverException:
                pass
        return
    res = {}
    try:
        res = driver.execute_script(
            SET_SELECT_JS,
            {"month": profile.month, "day": profile.day, "year": profile.year},
        ) or {}
    except WebDriverException:
        res = {}
    if not (res.get("month") and res.get("day") and res.get("year")):
        _pick_option(driver, ["Month", "month"], [month_name, month_name[:3]])
        _pick_option(driver, ["Day", "day"], [str(int(profile.day)), f"{int(profile.day):02d}"])
        _pick_option(driver, ["Year", "year"], [profile.year])
        if not _pick_option(driver, ["Gender", "gender"], [gender]):
            try:
                driver.execute_script(CLICK_SEX_JS, profile.sex)
            except WebDriverException:
                pass
    try:
        driver.execute_script(CLICK_SEX_JS, profile.sex)
    except WebDriverException:
        pass


def _legacy_fill(driver, profile, sel, timeout):
    identity = profile.email or profile.phone
    first = _wait(driver, sel["first"], timeout)
    _fill(first, profile.first_name)
    last = _wait(driver, sel["last"], timeout)
    _fill(last, profile.last_name)
    email = _wait(driver, sel["email"], timeout)
    _fill(email, identity)
    if _exists(driver, sel["email2"]):
        _fill(driver.find_element(By.CSS_SELECTOR, sel["email2"]), identity)
    password = _wait(driver, sel["password"], timeout)
    _fill(password, profile.password)
    month = driver.find_elements(By.CSS_SELECTOR, sel["month"])
    if month:
        Select(month[0]).select_by_value(profile.month)
        Select(_wait(driver, sel["day"], timeout)).select_by_value(profile.day)
        Select(_wait(driver, sel["year"], timeout)).select_by_value(profile.year)
    else:
        _select_dob(driver, profile)
    sex_selector = sel["sex"].format(sex=profile.sex)
    if _exists(driver, sex_selector):
        _click(driver, sex_selector)
    elif not month:
        pass
    else:
        label = "Female" if profile.sex == "1" else "Male"
        for element in driver.find_elements(By.XPATH, f'//*[text()="{label}"]'):
            try:
                element.click()
                break
            except WebDriverException:
                continue


def fill_form(driver, profile, sel, timeout=12):
    payload = {
        "first": profile.first_name,
        "last": profile.last_name,
        "email": profile.email or profile.phone,
        "email2": profile.email or profile.phone,
        "password": profile.password,
    }
    result = {}
    try:
        result = driver.execute_script(BULK_FILL_JS, payload) or {}
    except WebDriverException:
        result = {}
    missing = set(result.get("missing") or [])
    critical = {"first", "last", "email", "password"}
    if not (missing & critical):
        _select_dob(driver, profile)
        return True
    _legacy_fill(driver, profile, sel, timeout)
    return True


def submit_form(driver, sel):
    clicked = ""
    try:
        clicked = driver.execute_script(
            SUBMIT_JS, ["Submit", "Sign up", "Create account", "Next", "Continue"]
        ) or ""
    except WebDriverException:
        clicked = ""
    if not clicked and not _click(driver, sel["submit"]):
        _click_text(driver, ("Submit", "Sign up", "Create account", "Next"))
    return clicked


def _has_session(driver):
    try:
        return any(cookie.get("name") == "c_user" for cookie in driver.get_cookies())
    except WebDriverException:
        return False


def detect_state(driver, cfg):
    probe = {}
    try:
        probe = driver.execute_script(
            STATE_PROBE_JS, {"selectors": CODE_SELECTORS, "hints": list(CODE_HINTS)}
        ) or {}
    except WebDriverException:
        probe = {}
    url = (probe.get("url") or "").lower()
    if _has_session(driver) and "/reg" not in url and "/r.php" not in url:
        return "landed"
    if probe.get("code"):
        return "code"
    if probe.get("checkpoint") or "checkpoint" in url:
        return "checkpoint"
    if probe.get("captcha"):
        return "captcha"
    if probe.get("error"):
        return "error"
    token = (cfg.get("success_url_contains") or "facebook.com").lower()
    blocked = ("/r.php", "/reg", "/login", "confirmemail", "/confirm", "checkpoint")
    if token in url and not any(part in url for part in blocked) and _has_session(driver):
        return "landed"
    return "pending"


def await_state(driver, cfg, budget=None):
    budget = float(budget or cfg.get("state_timeout", 25))
    interval = float(cfg.get("poll_interval", 0.12))
    deadline = time.time() + budget
    while time.time() < deadline:
        state = detect_state(driver, cfg)
        if state != "pending":
            return state
        time.sleep(interval)
    return "timeout"


def handle_captcha(driver, cfg):
    cap = cfg.get("captcha") or {}
    if not cap.get("api_key"):
        return False
    sitekey = ""
    for frame in driver.find_elements(By.CSS_SELECTOR, CAPTCHA_IFRAMES):
        src = frame.get_attribute("src") or ""
        match = re.search(r"[?&]k=([A-Za-z0-9_\-]+)", src) or re.search(
            r"sitekey=([A-Za-z0-9_\-]+)", src
        )
        if match:
            sitekey = match.group(1)
            break
    if not sitekey:
        elements = driver.find_elements(By.CSS_SELECTOR, "[data-sitekey]")
        if elements:
            sitekey = elements[0].get_attribute("data-sitekey") or ""
    if not sitekey:
        return False
    solver = CapSolver(
        cap["api_key"],
        cap.get("type", "ReCaptchaV2TaskProxyLess"),
        int(cap.get("timeout", 180)),
    )
    token = solver.solve(driver.current_url, sitekey)
    if not token:
        return False
    inject_token(driver, token)
    time.sleep(0.8)
    return True


def assist_checkpoint(driver, cfg, rounds=3):
    for _ in range(max(1, rounds)):
        if _has_session(driver):
            return "landed"
        try:
            clicked = driver.execute_script(CHECKPOINT_JS) or ""
        except WebDriverException:
            clicked = ""
        time.sleep(0.35)
        if _has_session(driver):
            return "landed"
        state = await_state(driver, cfg, 2.5)
        if state == "landed":
            return "landed"
        if state != "checkpoint":
            return state
        if not clicked:
            return "checkpoint"
    return "checkpoint"


def enter_otp(driver, sel, otp, account, cfg):
    code = otp.get(account, cfg)
    digits = re.sub(r"\D", "", code or "")
    if not digits:
        return False
    result = {}
    try:
        result = driver.execute_script(FILL_OTP_JS, digits, CODE_SELECTORS) or {}
    except WebDriverException:
        result = {}
    if not result.get("filled"):
        return False
    if not result.get("submitted"):
        if not _click(driver, sel["code_submit"]):
            _click_text(driver, OTP_BUTTON_TEXTS)
    return True


def _cookie_stem(identity):
    return re.sub(r"[^a-z0-9]+", "_", (identity or "").lower())[:60] or "account"


def save_cookies(driver, cfg, identity, cookies=None):
    directory = Path(cfg.get("profiles_dir", "profiles"))
    directory.mkdir(parents=True, exist_ok=True)
    stem = _cookie_stem(identity)
    cookies = cookies if cookies is not None else driver.get_cookies()
    target = directory / f"{stem}.cookies.json"
    target.write_text(json.dumps(cookies, indent=2), encoding="utf-8")
    header = "; ".join(
        f"{c.get('name')}={c.get('value')}" for c in cookies if c.get("name")
    )
    text_target = directory / f"{stem}.cookie.txt"
    text_target.write_text(header + "\n", encoding="utf-8")
    return str(target), str(text_target), cookies, header


def export_account(cfg, rec, cookies, lock):
    target = Path(cfg.get("exports", "exports/accounts.jsonl"))
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "ts": rec.get("ts"),
        "email": rec.get("email"),
        "phone": rec.get("phone"),
        "password": rec.get("password"),
        "first": rec.get("first"),
        "last": rec.get("last"),
        "uid": rec.get("uid"),
        "url": rec.get("url"),
        "username": rec.get("username"),
        "cookie_header": rec.get("cookie_header"),
        "cookie_file": rec.get("cookie_file"),
        "persona": rec.get("persona"),
        "cookies": cookies,
        "ua": rec.get("fingerprint", {}).get("ua"),
        "timezone": rec.get("fingerprint", {}).get("timezone"),
    }
    with lock:
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return str(target)


def save_shot(driver, cfg, rec):
    directory = Path(cfg.get("profiles_dir", "profiles"))
    directory.mkdir(parents=True, exist_ok=True)
    stem = _cookie_stem(str(rec.get("email") or "account"))[:50]
    target = directory / f"{stem}_{int(time.time())}.png"
    try:
        driver.save_screenshot(str(target))
        rec["screenshot"] = str(target)
    except Exception:
        pass


def _http_live(uid, cookies, timeout=8.0):
    ua = (
        "Mozilla/5.0 (Linux; U; Android 2.2; en-us; Nexus One Build/FRF91) "
        "AppleWebKit/533.1 (KHTML, like Gecko) Version/4.0 Mobile Safari/533.1"
    )
    header = "; ".join(
        f"{cookie.get('name')}={cookie.get('value')}"
        for cookie in cookies
        if cookie.get("name") and cookie.get("value")
    )
    request = urllib.request.Request(
        f"https://mbasic.facebook.com/{uid}",
        headers={
            "User-Agent": ua,
            "Cookie": header,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(request, timeout=max(3.0, float(timeout))) as response:
        final = (response.geturl() or "").lower()
        body = response.read(400000).decode("utf-8", "ignore").lower()
    if any(mark in final for mark in ("confirmemail", "checkpoint", "login", "recover")):
        return False
    if any(
        mark in body
        for mark in (
            "this content isn't available",
            "content isn't available right now",
            "account has been disabled",
            "you're temporarily blocked",
            "we suspended your account",
        )
    ):
        return False
    if "/p/" in final or f"profile.php?id={uid}" in final:
        return True
    return None


def account_live(driver, uid, timeout=9.0):
    uid = str(uid or "").strip()
    if not driver or not uid:
        return False
    try:
        cookies = driver.get_cookies()
    except WebDriverException:
        cookies = []
    if cookies:
        try:
            verdict = _http_live(uid, cookies, timeout)
            if verdict is not None:
                return verdict
        except Exception:
            pass
    deadline = time.time() + max(2.0, float(timeout))
    try:
        driver.get(f"https://www.facebook.com/profile.php?id={uid}")
    except WebDriverException:
        return False
    dead_url = ("checkpoint", "login", "confirmemail", "recover", "help/contact")
    dead_text = (
        "this content isn't available",
        "content isn't available right now",
        "account has been disabled",
        "you're temporarily blocked",
        "confirm your email",
        "we suspended your account",
    )
    live_text = ("add friend", "message", "followers", "photos", "about")
    while time.time() < deadline:
        try:
            url = (driver.current_url or "").lower()
            if any(mark in url for mark in dead_url):
                return False
            body = driver.execute_script(
                "return document.body ? document.body.innerText : ''"
            ) or ""
            low = body.lower()
            if any(mark in low for mark in dead_text):
                return False
            if any(mark in low for mark in live_text):
                return True
        except WebDriverException:
            pass
        time.sleep(0.35)
    return _has_session(driver)


def _finalize(driver, cfg, rec, identity, lock, sink):
    cookies = driver.get_cookies()
    uid = ""
    for cookie in cookies:
        if cookie.get("name") == "c_user":
            uid = str(cookie.get("value") or "")
            break
    cookie_json, cookie_txt, cookies, header = save_cookies(driver, cfg, identity, cookies)
    rec["cookies"] = cookie_json
    rec["cookie_file"] = cookie_txt
    rec["cookie_count"] = len(cookies)
    rec["cookie_header"] = header
    if uid:
        rec["uid"] = uid
        rec["url"] = f"https://www.facebook.com/profile.php?id={uid}"
    if cfg.get("resolve_username"):
        try:
            resolved = driver.execute_async_script(USERNAME_JS) or ""
            match = re.search(r"facebook\.com/([A-Za-z0-9._\-]+)/?$", resolved)
            if match and match.group(1) not in ("profile.php", "me"):
                rec["username"] = match.group(1)
        except WebDriverException:
            pass
    if uid:
        rec["export"] = export_account(cfg, rec, cookies, lock)
    if cfg.get("xlsx") and uid:
        try:
            live = account_live(driver, uid, cfg.get("live_check_timeout", 9))
        except Exception:
            live = False
        rec["live"] = "active" if live else "banned"
        if live:
            target = cfg.get("xlsx_path", "exports/accounts.xlsx")
            if xlsx_append(target, uid, rec.get("password"), header):
                rec["xlsx"] = target
            else:
                rec["xlsx"] = "duplicate"
        else:
            rec["xlsx"] = "skipped_not_live"
    return rec


def create_account(account, cfg, otp, sink, sink_lock):
    profile = build_profile(account)
    identity = profile.email or profile.phone
    rec = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "email": profile.email,
        "phone": profile.phone,
        "password": profile.password,
        "first": profile.first_name,
        "last": profile.last_name,
        "sex": profile.sex,
        "dob": f"{profile.year}-{int(profile.month):02d}-{int(profile.day):02d}",
        "status": "pending",
    }
    driver = None
    state = "pending"
    otp_tried = False
    fp = build_fingerprint(cfg, account)
    rec["fingerprint"] = json.loads(fingerprint_summary(fp))
    rec["persona"] = fp.get("persona_key")
    form_timeout = float(cfg.get("form_timeout", 12))
    try:
        driver = build_driver(cfg, account, fp)
        for entry in cfg.get("entrypoints", ["www", "mbasic"]):
            sel = SEL.get(entry)
            if not sel:
                continue
            url = (cfg.get("urls") or {}).get(entry) or sel["url"]
            print(f"[{entry}] navigate -> {url}", flush=True)
            try:
                driver.get(url)
            except TimeoutException:
                rec.setdefault("notes", []).append(f"{entry}:nav_slow")
            except WebDriverException:
                rec.setdefault("notes", []).append(f"{entry}:nav_failed")
                print(f"[{entry}] nav_failed", flush=True)
                continue
            try:
                _first(
                    driver,
                    ['input[name="firstname"], input[autocomplete="given-name"]'],
                    form_timeout,
                )
            except TimeoutException:
                rec.setdefault("notes", []).append(f"{entry}:fields_timeout")
                print(f"[{entry}] fields_timeout", flush=True)
                state = await_state(driver, cfg, 6)
                if state in ("captcha", "checkpoint", "code"):
                    break
                state = "pending"
                continue
            dismiss_consent(driver)
            try:
                fill_form(driver, profile, sel, form_timeout)
            except Exception as exc:
                rec.setdefault("notes", []).append(f"{entry}:fill_failed")
                print(f"[{entry}] fill_failed: {type(exc).__name__}", flush=True)
                continue
            print(f"[{entry}] form filled", flush=True)
            submit_form(driver, sel)
            print(f"[{entry}] submitted", flush=True)
            state = await_state(driver, cfg)
            print(f"[{entry}] state: {state}", flush=True)
            if state == "checkpoint":
                state = assist_checkpoint(driver, cfg)
                print(f"[{entry}] checkpoint assist -> {state}", flush=True)
            if state == "captcha" and handle_captcha(driver, cfg):
                state = await_state(driver, cfg)
            if state == "code":
                attempts = max(1, int(cfg.get("otp_attempts", 2)))
                otp_tried = True
                for attempt in range(attempts):
                    print(
                        f"[otp] code required for {identity} (attempt {attempt + 1}/{attempts})",
                        flush=True,
                    )
                    if not enter_otp(driver, sel, otp, account, cfg):
                        rec.setdefault("notes", []).append("otp_empty")
                        break
                    state = await_state(driver, cfg)
                    if state == "captcha" and handle_captcha(driver, cfg):
                        state = await_state(driver, cfg)
                    if state != "code":
                        break
                if state == "code":
                    rec.setdefault("notes", []).append("otp_rejected")
            if state == "checkpoint":
                state = assist_checkpoint(driver, cfg)
                print(f"[{entry}] checkpoint assist -> {state}", flush=True)
            if state == "landed":
                break
            if state in ("checkpoint", "captcha", "timeout", "otp_failed"):
                break
            if state == "error" and otp_tried:
                break

        if driver and _has_session(driver):
            if state != "landed":
                rec.setdefault("notes", []).append(f"session_with_{state}")
                state = "landed"

        if state == "landed":
            _finalize(driver, cfg, rec, identity, sink_lock, sink)

        rec["status"] = {
            "landed": "created",
            "captcha": "captcha_blocked",
            "checkpoint": "checkpoint",
            "code": "otp_failed",
            "error": "form_error",
            "timeout": "timeout",
        }.get(state, state or "failed")
        if otp_tried and state in ("error", "code"):
            rec["status"] = "otp_failed"

        if cfg.get("screenshots", False) and rec["status"] != "created" and driver:
            save_shot(driver, cfg, rec)
    except Exception as exc:
        rec["status"] = "error"
        rec["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        if cfg.get("screenshots", False) and driver:
            save_shot(driver, cfg, rec)
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
        with sink_lock:
            sink.write(json.dumps(rec, ensure_ascii=False) + "\n")
            sink.flush()
        print(
            f"[{rec['status']:<15}] {identity or '?'}"
            + (f" uid={rec['uid']} url={rec['url']}" if rec.get("uid") else ""),
            flush=True,
        )
        if rec.get("cookie_header"):
            print(f"[cookie] {rec['cookie_header']}", flush=True)
    return rec


def run_all(accounts, cfg):
    otp = build_otp(cfg)
    output = Path(cfg.get("output", "results.jsonl"))
    output.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    workers = max(1, int(cfg.get("concurrency", 4)))
    with open(output, "a", encoding="utf-8") as sink:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(create_account, account, cfg, otp, sink, lock)
                for account in accounts
            ]
            for future in as_completed(futures):
                future.result()
    return output


SEL = {
    "www": {
        "url": "https://www.facebook.com/r.php?locale=en_US",
        "first": 'input[name="firstname"]',
        "last": 'input[name="lastname"]',
        "email": 'input[name="reg_email__"]',
        "email2": 'input[name="reg_email_confirmation__"]',
        "password": 'input[name="reg_passwd__"]',
        "month": 'select[name="birthday_month"]',
        "day": 'select[name="birthday_day"]',
        "year": 'select[name="birthday_year"]',
        "sex": 'input[name="sex"][value="{sex}"]',
        "submit": 'button[name="websubmit"]',
        "code_submit": 'button[name="confirm"], button[type="submit"]',
    },
    "mbasic": {
        "url": "https://mbasic.facebook.com/reg/",
        "first": 'input[name="firstname"]',
        "last": 'input[name="lastname"]',
        "email": 'input[name="reg_email__"]',
        "email2": 'input[name="reg_email_confirmation__"]',
        "password": 'input[name="reg_passwd__"]',
        "month": 'select[name="birthday_month"]',
        "day": 'select[name="birthday_day"]',
        "year": 'select[name="birthday_year"]',
        "sex": 'input[name="sex"][value="{sex}"]',
        "submit": 'input[name="submit"], button[name="submit"], button[type="submit"]',
        "code_submit": 'input[name="submit"], button[name="submit"], button[type="submit"], button[name="confirm"]',
    },
}
