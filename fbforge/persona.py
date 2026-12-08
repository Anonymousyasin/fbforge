# fbforge/fbforge/persona.py
import hashlib
import json
import os
import re
import secrets
import subprocess
import threading
import time
from pathlib import Path

_LOCK = threading.RLock()
_VERSION_CACHE = {}

PROFILES = [
    {
        "ua_platform": "Windows NT 10.0; Win64; x64",
        "js_platform": "Win32",
        "ua_platform_name": "Windows",
        "platform_version": "10.0.0",
        "screens": [
            (1280, 720), (1366, 768), (1440, 900), (1536, 864), (1600, 900),
            (1680, 1050), (1920, 1080), (2560, 1440),
        ],
        "core_pool": [4, 8, 12, 16],
        "memory_pool": [8, 16],
        "timezones": [
            "America/New_York", "America/Chicago", "America/Denver",
            "America/Los_Angeles", "America/Phoenix", "America/Detroit",
        ],
        "gpus": [
            {
                "vendor": "Google Inc. (Intel)",
                "renderer": "ANGLE (Intel, Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0, D3D11)",
            },
            {
                "vendor": "Google Inc. (Intel)",
                "renderer": "ANGLE (Intel, Intel(R) Iris(R) Xe Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)",
            },
            {
                "vendor": "Google Inc. (AMD)",
                "renderer": "ANGLE (AMD, AMD Radeon RX 580 8GB Direct3D11 vs_5_0 ps_5_0, D3D11)",
            },
            {
                "vendor": "Google Inc. (NVIDIA)",
                "renderer": "ANGLE (NVIDIA, NVIDIA GeForce GTX 1650 Direct3D11 vs_5_0 ps_5_0, D3D11)",
            },
            {
                "vendor": "Google Inc. (NVIDIA)",
                "renderer": "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
            },
            {
                "vendor": "Google Inc. (Intel)",
                "renderer": "ANGLE (Intel, Intel(R) HD Graphics 530 Direct3D11 vs_5_0 ps_5_0, D3D11)",
            },
        ],
    },
    {
        "ua_platform": "Macintosh; Intel Mac OS X 10_15_7",
        "js_platform": "MacIntel",
        "ua_platform_name": "macOS",
        "platform_version": "14.4.0",
        "screens": [(1440, 900), (1512, 982), (1728, 1117), (1920, 1080), (2560, 1440)],
        "core_pool": [8, 10, 12],
        "memory_pool": [8, 16],
        "timezones": ["America/Los_Angeles", "America/New_York", "America/Phoenix", "America/Denver"],
        "gpus": [
            {"vendor": "Google Inc. (Apple)", "renderer": "ANGLE (Apple, Apple M1, OpenGL 4.1)"},
            {"vendor": "Google Inc. (Apple)", "renderer": "ANGLE (Apple, Apple M2, OpenGL 4.1)"},
            {"vendor": "Google Inc. (Apple)", "renderer": "ANGLE (Apple, Apple M1 Pro, OpenGL 4.1)"},
        ],
    },
    {
        "ua_platform": "X11; Linux x86_64",
        "js_platform": "Linux x86_64",
        "ua_platform_name": "Linux",
        "platform_version": "6.6.0",
        "screens": [(1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440)],
        "core_pool": [4, 8, 12, 16],
        "memory_pool": [8, 16],
        "timezones": ["America/New_York", "America/Chicago", "America/Denver", "America/Phoenix"],
        "gpus": [
            {
                "vendor": "Google Inc. (Intel)",
                "renderer": "ANGLE (Intel, Mesa Intel(R) UHD Graphics 620 (KBL GT2), OpenGL 4.6)",
            },
            {
                "vendor": "Google Inc. (AMD)",
                "renderer": "ANGLE (AMD, AMD Radeon RX 580 (POLARIS10, DRM 3.49, 6.1.0), OpenGL 4.6)",
            },
            {
                "vendor": "Google Inc. (Intel)",
                "renderer": "ANGLE (Intel, Mesa Intel(R) Xe Graphics (TGL GT2), OpenGL 4.6)",
            },
        ],
    },
]

FONT_POOL = {
    "Windows": ["Arial", "Calibri", "Cambria", "Consolas", "Georgia", "Segoe UI", "Tahoma", "Times New Roman", "Trebuchet MS", "Verdana"],
    "macOS": ["Helvetica Neue", "Menlo", "Monaco", "Optima", "San Francisco", "SF Pro Text", "Times New Roman", "Arial"],
    "Linux": ["DejaVu Sans", "Liberation Sans", "Noto Sans", "Ubuntu", "Cantarell", "FreeSans"],
}


def _pick(rng, seq):
    return rng.choice(seq) if rng is not None else secrets.choice(seq)


def _randint(rng, lo, hi):
    if rng is not None:
        return rng.randint(lo, hi)
    return secrets.randbelow(hi - lo + 1) + lo


def _randf(rng):
    if rng is not None:
        return round(rng.random(), 6)
    return round(secrets.randbelow(10_000_000) / 10_000_000.0, 6)


def _chrome_major(binary):
    if not binary:
        return "158"
    if binary in _VERSION_CACHE:
        return _VERSION_CACHE[binary]
    major = "158"
    try:
        out = subprocess.check_output(
            [binary, "--version"], stderr=subprocess.STDOUT, timeout=8
        ).decode("utf-8", "ignore")
        match = re.search(r"(\d+)\.", out)
        if match:
            major = match.group(1)
    except Exception:
        pass
    _VERSION_CACHE[binary] = major
    return major


def _default_binary(cfg):
    binary = cfg.get("chrome_binary") or os.environ.get("FB_CHROME", "")
    if binary:
        return binary
    prefix = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")
    for candidate in ("chromium-browser", "chromium"):
        path = os.path.join(prefix, "bin", candidate)
        if os.path.exists(path):
            return path
    return ""


def _account_id(account):
    if not account:
        return ""
    value = (
        account.get("id")
        or account.get("email")
        or account.get("phone")
        or ""
    )
    return str(value).strip().lower()


def _rng_for(account, aid):
    seed = (
        (account or {}).get("persona_seed")
        or (account or {}).get("seed")
        or aid
    )
    if not seed:
        return None
    digest = hashlib.sha256(str(seed).encode("utf-8")).digest()
    import random as _random

    return _random.Random(int.from_bytes(digest[:16], "big"))


def _make(cfg, rng, explicit=None):
    explicit = explicit or {}
    profile = _pick(rng, PROFILES)
    width, height = _pick(rng, profile["screens"])
    gpu = _pick(rng, profile["gpus"])
    binary = _default_binary(cfg)
    major = _chrome_major(binary)
    locked_tz = cfg.get("timezone") if cfg.get("randomize_timezone") is False else ""
    timezone = locked_tz or _pick(rng, profile["timezones"])
    cores = _pick(rng, profile["core_pool"])
    memory = _pick(rng, profile["memory_pool"])
    brands = [
        {"brand": "Chromium", "version": major},
        {"brand": "Google Chrome", "version": major},
        {"brand": "Not-A.Brand", "version": "99"},
    ]
    fp = {
        "seed": _randint(rng, 1, 2**48 - 1),
        "ua": (
            f"Mozilla/5.0 ({profile['ua_platform']}) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
        ),
        "platform": profile["js_platform"],
        "ua_platform": profile["ua_platform_name"],
        "platform_version": profile["platform_version"],
        "vendor": gpu["vendor"],
        "renderer": gpu["renderer"],
        "webgl_vendor": gpu["vendor"],
        "webgl_renderer": gpu["renderer"],
        "width": width,
        "height": height,
        "avail_width": width,
        "avail_height": height - 40,
        "inner_width": width,
        "inner_height": height - 79,
        "outer_width": width,
        "outer_height": height,
        "cores": cores,
        "memory": memory,
        "timezone": timezone,
        "languages": ["en-US", "en"],
        "lang_header": "en-US,en;q=0.9",
        "major": major,
        "brands": brands,
        "canvas_seed": _randf(rng),
        "audio_seed": _randf(rng),
        "rect_seed": _randint(rng, 1, 2**31 - 1),
        "font_seed": _randint(rng, 1, 2**31 - 1),
        "fonts": FONT_POOL.get(profile["ua_platform_name"], FONT_POOL["Linux"]),
        "color_depth": 24,
        "pixel_ratio": 1,
        "touch_points": 0,
        "created": int(time.time()),
    }
    if explicit:
        allowed = {
            "ua", "platform", "ua_platform", "platform_version", "vendor",
            "renderer", "webgl_vendor", "webgl_renderer", "width", "height",
            "cores", "memory", "timezone", "languages", "canvas_seed",
            "audio_seed", "rect_seed", "pixel_ratio", "touch_points",
        }
        for key, value in explicit.items():
            if key in allowed and value not in (None, ""):
                fp[key] = value
        if "ua" in explicit and "major" in explicit:
            fp["major"] = str(explicit["major"])
        fp["avail_width"] = fp["width"]
        fp["avail_height"] = max(400, fp["height"] - 40)
        fp["inner_width"] = fp["width"]
        fp["inner_height"] = max(400, fp["height"] - 79)
        fp["outer_width"] = fp["width"]
        fp["outer_height"] = fp["height"]
    return fp


def _key(fp):
    raw = "|".join(
        str(fp.get(k, ""))
        for k in (
            "ua", "width", "height", "timezone", "cores", "memory",
            "webgl_vendor", "webgl_renderer", "canvas_seed", "audio_seed",
            "rect_seed", "platform", "pixel_ratio", "touch_points",
        )
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _store_path(cfg):
    raw = cfg.get("fingerprint_store") or "state/fingerprints.json"
    return Path(raw)


def _load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("keys", [])
    data.setdefault("bindings", {})
    if not isinstance(data["keys"], list):
        data["keys"] = []
    if not isinstance(data["bindings"], dict):
        data["bindings"] = {}
    return data


def _save(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def build(cfg, account=None):
    account = account or {}
    path = _store_path(cfg)
    aid = _account_id(account)
    with _LOCK:
        store = _load(path)
        if aid and aid in store["bindings"]:
            saved = store["bindings"][aid]
            if isinstance(saved, dict) and saved.get("ua"):
                return saved
        rng = _rng_for(account, aid)
        explicit = account.get("persona") if isinstance(account.get("persona"), dict) else None
        candidate = None
        for _ in range(96):
            candidate = _make(cfg, rng, explicit)
            if _key(candidate) not in store["keys"]:
                break
        key = _key(candidate)
        candidate["persona_key"] = key
        store["keys"].append(key)
        if len(store["keys"]) > 20000:
            store["keys"] = store["keys"][-20000:]
        if aid:
            store["bindings"][aid] = candidate
            if len(store["bindings"]) > 5000:
                excess = len(store["bindings"]) - 5000
                for old in list(store["bindings"].keys())[:excess]:
                    del store["bindings"][old]
        _save(path, store)
        return candidate


def summary_text(fp):
    return json.dumps(
        {
            "persona": fp.get("persona_key"),
            "ua": fp.get("ua"),
            "platform": fp.get("platform"),
            "screen": f"{fp.get('width')}x{fp.get('height')}",
            "timezone": fp.get("timezone"),
            "cores": fp.get("cores"),
            "memory": fp.get("memory"),
            "gpu": fp.get("webgl_renderer"),
            "canvas": fp.get("canvas_seed"),
        },
        ensure_ascii=False,
    )
