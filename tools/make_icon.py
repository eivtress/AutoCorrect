"""
make_icon.py - tegner ikonene (blå = på, grå = av) og lagrer dem som .ico. Ingen pakker trengs.
  python tools/make_icon.py
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "autokorrektur" / "assets"
SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
SS = 4                                     # supersampling for glatte kanter


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def render(size: int, bg: tuple[int, int, int]) -> bytes:
    """Returnerer BGRA-piksler, nederste rad først (BMP-rekkefølge)."""
    r = 0.22                                # hjørneradius (andel)
    check = [(0.26, 0.53), (0.43, 0.70), (0.75, 0.33)]
    width = 0.115
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            acc_bg = acc_fg = 0
            for sy in range(SS):
                for sx in range(SS):
                    u = (x + (sx + 0.5) / SS) / size
                    v = (y + (sy + 0.5) / SS) / size
                    # avrundet firkant med litt marg
                    m = 0.04
                    cx = min(max(u, m + r), 1 - m - r)
                    cy = min(max(v, m + r), 1 - m - r)
                    inside = math.hypot(u - cx, v - cy) <= r
                    if not inside:
                        continue
                    acc_bg += 1
                    d = min(_seg_dist(u, v, *check[0], *check[1]), _seg_dist(u, v, *check[1], *check[2]))
                    if d <= width / 2:
                        acc_fg += 1
            n = SS * SS
            a = acc_bg / n
            f = acc_fg / max(acc_bg, 1)
            col = [round(bg[i] * (1 - f) + 255 * f) for i in range(3)]
            row += bytes((col[2], col[1], col[0], round(255 * a)))
        rows.append(bytes(row))
    return b"".join(reversed(rows))


def ico(bg) -> bytes:
    images = []
    for s in SIZES:
        pixels = render(s, bg)
        mask_row = ((s + 31) // 32) * 4
        header = struct.pack("<IiiHHIIiiII", 40, s, s * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
        images.append(header + pixels + b"\x00" * (mask_row * s))
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, data in zip(SIZES, images):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(images)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "icon_on.ico").write_bytes(ico((0x2F, 0x6F, 0xDE)))
    (OUT / "icon_off.ico").write_bytes(ico((0x8A, 0x8F, 0x98)))
    print("Skrev", OUT / "icon_on.ico", "og", OUT / "icon_off.ico")
