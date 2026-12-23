"""Draw the desktop icon: a document with a question mark.

    python scripts/make_icon.py [assets/app.ico]

Pure Python (no Pillow): every shape is a signed distance function, sampled
once per pixel, which gives smooth edges at every size. Writes a Windows .ico
(bitmaps at 16-128 px, PNG at 256 px), plus a 256 px PNG preview next to it.
"""

from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

PAPER = (255, 255, 255)
EDGE = (120, 132, 148)
FOLD = (214, 221, 230)
MARK = (26, 115, 232)
SHADOW = (0, 0, 0)

# Shapes in unit coordinates: x right, y down, the icon is the square 0..1.
DOC = [(0.18, 0.05), (0.60, 0.05), (0.84, 0.29), (0.84, 0.95), (0.18, 0.95)]
FOLD_TRI = [(0.60, 0.05), (0.60, 0.29), (0.84, 0.29)]
HOOK_CENTER, HOOK_RADIUS = (0.51, 0.41), 0.135
STEM_END = (0.51, 0.645)
DOT_CENTER, DOT_RADIUS = (0.51, 0.795), 0.062


def sd_polygon(px: float, py: float, pts: list[tuple[float, float]]) -> float:
    """Signed distance to a polygon: negative inside."""
    d = (px - pts[0][0]) ** 2 + (py - pts[0][1]) ** 2
    sign = 1.0
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[i - 1]
        ex, ey = bx - ax, by - ay
        wx, wy = px - ax, py - ay
        t = max(0.0, min(1.0, (wx * ex + wy * ey) / (ex * ex + ey * ey)))
        qx, qy = wx - ex * t, wy - ey * t
        d = min(d, qx * qx + qy * qy)
        c1, c2, c3 = py >= ay, py < by, ex * wy > ey * wx
        if (c1 and c2 and c3) or not (c1 or c2 or c3):
            sign = -sign
    return sign * math.sqrt(d)


def sd_segment(px, py, ax, ay, bx, by) -> float:
    ex, ey = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    t = max(0.0, min(1.0, (wx * ex + wy * ey) / (ex * ex + ey * ey)))
    return math.hypot(wx - ex * t, wy - ey * t)


def question_mark_path() -> list[tuple[float, float]]:
    """Centre line of the question mark: an arc over the top, then down to the stem."""
    cx, cy = HOOK_CENTER
    pts = []
    for k in range(25):  # from left, over the top, round to the lower right
        a = math.radians(195 - k * (195 + 55) / 24)
        pts.append((cx + HOOK_RADIUS * math.cos(a), cy - HOOK_RADIUS * math.sin(a)))
    pts.append((STEM_END[0], STEM_END[1] - 0.07))
    pts.append(STEM_END)
    return pts


def render(size: int) -> bytes:
    """RGBA pixels, row by row."""
    px_unit = 1.0 / size
    edge_w = max(1.0, size / 48) * px_unit  # document outline, at least 1 px
    stroke = max(0.052, 1.15 * px_unit)  # half-width of the question mark
    radius = 0.035
    path = question_mark_path()
    out = bytearray()

    def cover(dist: float) -> float:  # signed distance -> pixel coverage
        return max(0.0, min(1.0, 0.5 - dist / px_unit))

    for j in range(size):
        y = (j + 0.5) * px_unit
        for i in range(size):
            x = (i + 0.5) * px_unit
            r = g = b = a = 0.0

            def over(color, alpha):
                nonlocal r, g, b, a
                if alpha <= 0:
                    return
                r = color[0] * alpha + r * (1 - alpha)
                g = color[1] * alpha + g * (1 - alpha)
                b = color[2] * alpha + b * (1 - alpha)
                a = alpha + a * (1 - alpha)

            if size >= 32:  # soft shadow
                ds = sd_polygon(x - 0.015, y - 0.02, DOC) - radius
                over(SHADOW, 0.22 * max(0.0, min(1.0, 0.5 - ds / 0.04)))
            d_doc = sd_polygon(x, y, DOC) - radius * 0.5
            over(PAPER, cover(d_doc))
            over(EDGE, cover(abs(d_doc + edge_w / 2) - edge_w / 2) * (1 if d_doc < 0.01 else 0))
            d_fold = sd_polygon(x, y, FOLD_TRI)
            over(FOLD, cover(d_fold))
            over(EDGE, cover(abs(d_fold) - edge_w / 2) * cover(d_doc))
            d_mark = min(sd_segment(x, y, *path[k], *path[k + 1]) for k in range(len(path) - 1)) - stroke
            d_mark = min(d_mark, math.hypot(x - DOT_CENTER[0], y - DOT_CENTER[1]) - DOT_RADIUS)
            over(MARK, cover(d_mark))

            if a > 0:
                out += bytes((round(r / a), round(g / a), round(b / a), round(a * 255)))
            else:
                out += b"\0\0\0\0"
    return bytes(out)


def png(size: int, rgba: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    stride = size * 4
    raw = b"".join(b"\0" + rgba[y * stride:(y + 1) * stride] for y in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def dib(size: int, rgba: bytes) -> bytes:
    """Icon bitmap: BGRA rows bottom-up, then an all-clear AND mask. Older Windows code reads only this below 256 px."""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    stride = size * 4
    rows = []
    for y in reversed(range(size)):
        row = rgba[y * stride:(y + 1) * stride]
        rows.append(b"".join(bytes((row[k + 2], row[k + 1], row[k], row[k + 3])) for k in range(0, stride, 4)))
    mask_row = b"\0" * (((size + 31) // 32) * 4)
    return header + b"".join(rows) + mask_row * size


def ico(images: dict[int, bytes]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images.items():
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    return header + entries + blobs


def main() -> int:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "assets/app.ico")
    target.parent.mkdir(parents=True, exist_ok=True)
    pixels = {s: render(s) for s in SIZES}
    images = {s: png(s, px) if s >= 256 else dib(s, px) for s, px in pixels.items()}
    target.write_bytes(ico(images))
    target.with_suffix(".png").write_bytes(images[256])
    print(f"wrote {target} ({', '.join(map(str, SIZES))} px) and {target.with_suffix('.png')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
