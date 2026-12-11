# fbforge/fbforge/avatar.py
"""Dependency-free deterministic avatar generator (PNG via zlib)."""
import hashlib
import struct
import zlib
from pathlib import Path

PALETTES = [
    ((242, 235, 221), (163, 74, 42)),
    ((235, 227, 210), (78, 91, 63)),
    ((247, 232, 219), (176, 106, 74)),
    ((232, 229, 213), (101, 118, 86)),
    ((243, 222, 208), (140, 62, 51)),
    ((225, 232, 226), (58, 96, 82)),
    ((246, 238, 223), (183, 130, 66)),
    ((228, 220, 214), (94, 74, 62)),
]


def _png(path, width, height, rows):
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(kind, payload):
        body = kind + payload
        return (
            struct.pack(">I", len(payload))
            + body
            + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_avatar(path, seed, size=512):
    digest = hashlib.sha256(str(seed).encode()).digest()
    background, accent = PALETTES[digest[0] % len(PALETTES)]
    second = PALETTES[digest[1] % len(PALETTES)][1]
    rings = [(size * (0.20 + digest[2] / 255 * 0.18), size * 0.28, accent, 0.55)]
    rings.append((size * (0.12 + digest[3] / 255 * 0.16), size * 0.62, second, 0.45))
    rings.append((size * (0.06 + digest[4] / 255 * 0.10), size * 0.78, accent, 0.35))
    cx1 = size * (0.25 + digest[5] / 255 * 0.5)
    cy1 = size * (0.22 + digest[6] / 255 * 0.3)
    cx2 = size * (0.3 + digest[7] / 255 * 0.4)
    cy2 = size * (0.55 + digest[8] / 255 * 0.3)

    rows = []
    for y in range(size):
        row = bytearray()
        tint = y / max(1, size - 1)
        base = tuple(
            int(background[i] * (1 - tint * 0.25) + accent[i] * tint * 0.18)
            for i in range(3)
        )
        for x in range(size):
            r, g, b = base
            d1 = ((x - cx1) ** 2 + (y - cy1) ** 2) ** 0.5
            d2 = ((x - cx2) ** 2 + (y - cy2) ** 2) ** 0.5
            if d1 < rings[0][0]:
                alpha = rings[0][3] * (1 - d1 / rings[0][0])
                r, g, b = (
                    int(r + (rings[0][2][0] - r) * alpha),
                    int(g + (rings[0][2][1] - g) * alpha),
                    int(b + (rings[0][2][2] - b) * alpha),
                )
            if d2 < rings[1][0]:
                alpha = rings[1][3] * (1 - d2 / rings[1][0])
                r, g, b = (
                    int(r + (rings[1][2][0] - r) * alpha),
                    int(g + (rings[1][2][1] - g) * alpha),
                    int(b + (rings[1][2][2] - b) * alpha),
                )
            ring_d = abs(d1 - rings[2][0])
            if ring_d < 3:
                alpha = rings[2][3] * (1 - ring_d / 3)
                r, g, b = (
                    int(r + (rings[2][2][0] - r) * alpha),
                    int(g + (rings[2][2][1] - g) * alpha),
                    int(b + (rings[2][2][2] - b) * alpha),
                )
            row.extend((max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))))
        rows.append(bytes(row))
    return _png(path, size, size, rows)


def ensure_avatar(directory, identity, size=512):
    import re

    stem = re.sub(r"[^a-z0-9]+", "_", (identity or "").lower())[:60] or "account"
    path = Path(directory) / f"{stem}.png"
    if not path.exists():
        make_avatar(path, identity or stem, size)
    return path


def selftest():
    import tempfile

    target = Path(tempfile.mkdtemp()) / "a.png"
    make_avatar(target, "test@example.com", 64)
    raw = target.read_bytes()
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    assert b"IHDR" in raw and b"IEND" in raw
    return True
