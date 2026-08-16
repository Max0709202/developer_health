"""Pure-standard-library icon rasteriser and PNG/ICO encoder.

The application icon is drawn from geometry rather than shipped as an opaque
binary, so it can be regenerated at any size and reviewed as source.  Nothing
here imports Pillow: the build script must be able to produce ``app.ico``
before dependencies are installed, and the app must still have an icon if
Pillow is missing at runtime.

The artwork is a shield (protection) carrying a heartbeat trace (health).
"""

from __future__ import annotations

import struct
import zlib
from typing import List, Sequence, Tuple

Color = Tuple[int, int, int, int]
Point = Tuple[float, float]

MASTER = 512          # rasterisation size; all icons are downsampled from this
SHIELD = (14, 165, 233, 255)
SHIELD_EDGE = (2, 132, 199, 255)
TRACE = (255, 255, 255, 255)


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def _shield_polygon(size: int, inset: float = 0.0) -> List[Point]:
    margin = size * 0.085 + inset
    width = size - 2 * margin
    centre = size / 2.0
    return [
        (margin, margin + width * 0.13),
        (centre, margin),
        (size - margin, margin + width * 0.13),
        (size - margin, margin + width * 0.60),
        (centre, size - margin),
        (margin, margin + width * 0.60),
    ]


def _heartbeat_points(size: int) -> List[Point]:
    margin = size * 0.085
    width = size - 2 * margin
    baseline = margin + width * 0.42
    step = width / 10.0
    # A stylised ECG complex: flat, small deflection, tall spike, undershoot,
    # small rebound, flat.
    return [
        (margin + step * 1.0, baseline),
        (margin + step * 3.3, baseline),
        (margin + step * 3.9, baseline - width * 0.055),
        (margin + step * 4.5, baseline - width * 0.20),
        (margin + step * 5.2, baseline + width * 0.13),
        (margin + step * 5.8, baseline),
        (margin + step * 6.5, baseline - width * 0.05),
        (margin + step * 7.1, baseline),
        (margin + step * 9.0, baseline),
    ]


def _point_in_polygon(x: float, y: float, polygon: Sequence[Point]) -> bool:
    """Standard ray-casting test."""
    inside = False
    count = len(polygon)
    j = count - 1
    for i in range(count):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > y) != (yj > y):
            if x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
                inside = not inside
        j = i
    return inside


def _distance_to_segment(px: float, py: float, ax: float, ay: float,
                         bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq <= 1e-9:
        return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    cx, cy = ax + t * dx, ay + t * dy
    return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5


# ---------------------------------------------------------------------------
# Rasterisation
# ---------------------------------------------------------------------------
def render_master(size: int = MASTER) -> bytearray:
    """Rasterise the icon once at high resolution as RGBA bytes."""
    pixels = bytearray(size * size * 4)

    outer = _shield_polygon(size)
    inner = _shield_polygon(size, inset=size * 0.045)
    trace = _heartbeat_points(size)
    half_width = size * 0.024

    # Bounding box of the shield keeps the per-pixel work to the useful area.
    min_x = int(min(p[0] for p in outer))
    max_x = int(max(p[0] for p in outer)) + 1
    min_y = int(min(p[1] for p in outer))
    max_y = int(max(p[1] for p in outer)) + 1

    segments = list(zip(trace, trace[1:]))

    for y in range(min_y, max_y):
        cy = y + 0.5
        row = y * size * 4
        # Only test the trace on rows it can possibly touch.
        trace_row = any(
            min(a[1], b[1]) - half_width <= cy <= max(a[1], b[1]) + half_width
            for a, b in segments
        )
        for x in range(min_x, max_x):
            cx = x + 0.5
            if not _point_in_polygon(cx, cy, outer):
                continue

            color = SHIELD
            if not _point_in_polygon(cx, cy, inner):
                color = SHIELD_EDGE
            elif trace_row:
                for (ax, ay), (bx, by) in segments:
                    if _distance_to_segment(cx, cy, ax, ay, bx, by) <= half_width:
                        color = TRACE
                        break

            offset = row + x * 4
            pixels[offset:offset + 4] = bytes(color)
    return pixels


def downsample(pixels: bytearray, source_size: int, target_size: int) -> bytearray:
    """Box-filter downscale - this is what gives the icon its antialiasing."""
    if target_size == source_size:
        return pixels
    factor = source_size / target_size
    out = bytearray(target_size * target_size * 4)

    for ty in range(target_size):
        y0 = int(ty * factor)
        y1 = max(y0 + 1, int((ty + 1) * factor))
        for tx in range(target_size):
            x0 = int(tx * factor)
            x1 = max(x0 + 1, int((tx + 1) * factor))

            r = g = b = a = 0
            count = 0
            for sy in range(y0, y1):
                base = sy * source_size * 4
                for sx in range(x0, x1):
                    offset = base + sx * 4
                    alpha = pixels[offset + 3]
                    # Premultiply so transparent pixels do not darken the edge.
                    r += pixels[offset] * alpha
                    g += pixels[offset + 1] * alpha
                    b += pixels[offset + 2] * alpha
                    a += alpha
                    count += 1

            offset = (ty * target_size + tx) * 4
            if a:
                out[offset] = min(255, r // a)
                out[offset + 1] = min(255, g // a)
                out[offset + 2] = min(255, b // a)
                out[offset + 3] = a // count
    return out


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def encode_png(pixels: bytes, size: int) -> bytes:
    """Minimal RGBA PNG encoder (filter type 0 on every scanline)."""
    raw = bytearray()
    stride = size * 4
    for y in range(size):
        raw.append(0)
        raw.extend(pixels[y * stride:(y + 1) * stride])

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def encode_ico(images: Sequence[Tuple[int, bytes]]) -> bytes:
    """Pack PNG-compressed images into a Windows .ico container.

    Vista and later accept PNG payloads inside ICO, which keeps the file small
    and avoids hand-rolling a BMP with an AND mask.
    """
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    directory = bytearray()
    payload = bytearray()
    offset = 6 + 16 * count

    for size, data in images:
        directory += struct.pack(
            "<BBBBHHII",
            0 if size >= 256 else size,   # 0 means 256
            0 if size >= 256 else size,
            0, 0, 1, 32, len(data), offset,
        )
        payload += data
        offset += len(data)
    return header + bytes(directory) + bytes(payload)


def build_icon_set(sizes: Sequence[int] = (16, 24, 32, 48, 64, 128, 256)):
    """Return ``(ico_bytes, {size: png_bytes})`` for the whole icon family."""
    master = render_master(MASTER)
    pngs = {}
    for size in sorted(sizes):
        scaled = downsample(master, MASTER, size)
        pngs[size] = encode_png(bytes(scaled), size)
    ico = encode_ico([(size, pngs[size]) for size in sorted(sizes)])
    return ico, pngs
