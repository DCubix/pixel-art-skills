#!/usr/bin/env python3
"""Render pixel-perfect seamless textures and UV-mapped textures from .pxt files with bleed, seam analysis, and 4-panel QA."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from analyze_uv import UVAnalysis, analyze_uv_layout, render_wireframe_overlay  # noqa: E402

NAMED_PALETTES: dict[str, list[str]] = {
    "db16": [
        "#140c1c",
        "#442434",
        "#30346d",
        "#4e4a4e",
        "#854c30",
        "#346524",
        "#d04648",
        "#757161",
        "#597dce",
        "#d27d2c",
        "#8595a1",
        "#6daa2c",
        "#d2aa99",
        "#6dc2ca",
        "#dad45e",
        "#deeed6",
    ],
    "pico8": [
        "#000000",
        "#1d2b53",
        "#7e2553",
        "#008751",
        "#ab5236",
        "#5f574f",
        "#c2c3c7",
        "#fff1e8",
        "#ff004d",
        "#ffa300",
        "#ffec27",
        "#00e436",
        "#29adff",
        "#83769c",
        "#ff77a8",
        "#ffccaa",
    ],
    "sweetie16": [
        "#1a1c2c",
        "#5d275d",
        "#b13e53",
        "#ef7d57",
        "#ffcd75",
        "#a7f070",
        "#38b764",
        "#257179",
        "#29366f",
        "#3b5dc9",
        "#41a6f6",
        "#73eff7",
        "#f4f4f4",
        "#94b0c2",
        "#566c86",
        "#333c57",
    ],
    "gameboy": [
        "#0f380f",
        "#306230",
        "#8bac0f",
        "#9bbc0f",
    ],
}

VALID_MODES = {"seamless", "seamless_x", "seamless_y", "uv"}
HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
SECTION_HEADER_RE = re.compile(r"^\[(.+)\]$")
REPEAT_RE = re.compile(r"^(\d+)x(\d+)$", re.IGNORECASE)


@dataclass
class FrameData:
    index: int
    name: str
    duration_ms: int
    grid: list[str]


@dataclass
class TextureData:
    name: str
    width: int
    height: int
    palette: dict[str, tuple[int, int, int, int]]
    meta: dict[str, str]
    frames: list[FrameData]
    source_path: Path
    loop: int
    mode: str
    tile: tuple[int, int]
    uv_layout: str | None
    bleed: int


def _iter_pixels(im: Image.Image):
    """Iterate image pixel tuples using Pillow's non-deprecated API."""
    getter = getattr(im, "get_flattened_data", None)
    if getter is not None:
        return getter()
    return im.getdata()


def parse_color(token: str) -> tuple[int, int, int, int]:
    """Parse a hex color (#RRGGBB or #RRGGBBAA) or transparent keyword to RGBA."""
    lower = token.lower()
    if lower in {"transparent", "none", "empty"}:
        return (0, 0, 0, 0)
    match = HEX_COLOR_RE.match(token)
    if not match:
        raise ValueError(
            f"Invalid color {token!r}; expected #RRGGBB, #RRGGBBAA, or transparent"
        )
    hex_digits = match.group(1)
    r = int(hex_digits[0:2], 16)
    g = int(hex_digits[2:4], 16)
    b = int(hex_digits[4:6], 16)
    a = int(hex_digits[6:8], 16) if len(hex_digits) == 8 else 255
    return (r, g, b, a)


def rgba_to_hex(rgba: tuple[int, int, int, int]) -> str:
    """Format an RGBA tuple as lowercase #rrggbb (or #rrggbbaa if translucent)."""
    r, g, b, a = rgba
    if a == 255:
        return f"#{r:02x}{g:02x}{b:02x}"
    return f"#{r:02x}{g:02x}{b:02x}{a:02x}"


def parse_repeat(spec: str) -> tuple[int, int]:
    m = REPEAT_RE.match(spec.strip())
    if not m:
        raise ValueError(f"Invalid repeat {spec!r}; expected RxC (e.g. 2x2 or 3x3)")
    rx, ry = int(m.group(1)), int(m.group(2))
    if rx < 1 or ry < 1 or rx > 16 or ry > 16:
        raise ValueError(f"Repeat counts must be in 1..16, got {rx}x{ry}")
    return (rx, ry)


def parse_palette_key(raw_key: str) -> str:
    """Parse the left-hand key of a [palette] mapping line."""
    stripped = raw_key.strip()
    if len(stripped) == 3 and stripped[0] == stripped[2] and stripped[0] in {"'", '"'}:
        return stripped[1]
    if stripped.lower() == "space":
        return " "
    if stripped == "" and raw_key != "":
        return " "
    if len(stripped) != 1:
        raise ValueError(
            f"Palette key {raw_key!r} must be a single character (or 'space')"
        )
    return stripped


def _parse_frame_header(attrs_str: str, default_duration: int, frame_idx: int) -> tuple[str, int]:
    """Parse optional attributes in a [frame ...] header."""
    name = f"frame_{frame_idx:02d}"
    duration_ms = default_duration
    tokens = attrs_str.strip().split()
    for token in tokens:
        if "=" in token:
            k, v = token.split("=", 1)
            kl = k.strip().lower()
            vs = v.strip().strip("'\"")
            if kl in {"duration", "duration_ms", "ms"}:
                duration_ms = int(vs)
            elif kl == "name":
                name = vs
            else:
                raise ValueError(f"Unknown [frame] attribute {k!r}")
        elif token.isdigit():
            duration_ms = int(token)
        else:
            name = token
    if duration_ms < 1:
        raise ValueError(f"Frame {frame_idx} duration must be >= 1 ms, got {duration_ms}")
    return name, duration_ms


def _get_default_duration_ms(meta: dict[str, str]) -> int:
    if "duration_ms" in meta:
        val = int(meta["duration_ms"])
        if val < 1:
            raise ValueError(f"meta duration_ms must be >= 1, got {val}")
        return val
    if "fps" in meta:
        fps = float(meta["fps"])
        if fps <= 0:
            raise ValueError(f"meta fps must be > 0, got {fps}")
        return max(1, round(1000.0 / fps))
    return 140


def _trim_outer_blank_lines(lines: list[str]) -> list[str]:
    start = 0
    end = len(lines)
    while start < end and lines[start] == "":
        start += 1
    while end > start and lines[end - 1] == "":
        end -= 1
    return lines[start:end]


def resolve_uv_layout_path(raw: str | None, pxt_path: Path) -> Path | None:
    """Resolve uv_layout path across absolute, CWD, pxt parent, and an optional upload fallback."""
    if not raw:
        return None
    cand = Path(raw)
    if cand.is_file():
        return cand
    rel_pxt = pxt_path.parent / raw
    if rel_pxt.is_file():
        return rel_pxt
    upload_cand = Path("/home/antigravity/upload") / cand.name
    if upload_cand.is_file():
        return upload_cand
    return None


def parse_texture_file(path: Path) -> TextureData:
    """Parse a single-frame ([grid]) or multi-frame ([frame ...]) .pxt file."""
    text = path.read_text(encoding="utf-8")
    raw_lines = text.splitlines()

    meta: dict[str, str] = {}
    palette: dict[str, tuple[int, int, int, int]] = {
        ".": (0, 0, 0, 0),
        " ": (0, 0, 0, 0),
    }

    raw_frames: list[tuple[str, int, list[str], int]] = []
    current_lines: list[str] | None = None
    section: str | None = None

    def flush_frame() -> None:
        nonlocal current_lines
        if section in {"grid", "frame"} and current_lines is not None:
            tag, line_no_h, _, fidx = raw_frames[-1]
            raw_frames[-1] = (tag, line_no_h, _trim_outer_blank_lines(current_lines), fidx)
            current_lines = None

    for line_no, raw_line in enumerate(raw_lines, start=1):
        stripped = raw_line.strip()

        header_match = SECTION_HEADER_RE.match(stripped)
        if header_match:
            header_body = header_match.group(1).strip()
            parts = header_body.split(None, 1)
            head = parts[0].lower()
            rest = parts[1] if len(parts) > 1 else ""
            if head in {"meta", "palette", "grid", "frame"}:
                flush_frame()
                section = head
                if head in {"grid", "frame"}:
                    raw_frames.append((f"{head}:{rest}", line_no, [], len(raw_frames) + 1))
                    current_lines = []
                continue

        if section in {"grid", "frame"}:
            assert current_lines is not None
            current_lines.append(raw_line.rstrip("\r\n"))
            continue

        if not stripped or stripped.startswith("#"):
            continue

        if section is None:
            raise ValueError(
                f"{path}:{line_no}: Unexpected content outside a section: {raw_line!r}"
            )

        if "=" not in raw_line:
            raise ValueError(
                f"{path}:{line_no}: Expected 'key = value' in [{section}]: {raw_line!r}"
            )

        raw_key, raw_value = raw_line.split("=", 1)

        if section == "meta":
            key = raw_key.strip().lower()
            value_part = re.split(r"\s+#", raw_value.strip(), maxsplit=1)[0].strip()
            meta[key] = value_part
        elif section == "palette":
            key = parse_palette_key(raw_key)
            tokens = raw_value.strip().split()
            if not tokens:
                raise ValueError(
                    f"{path}:{line_no}: Missing color value for key {key!r}"
                )
            token = tokens[0]
            try:
                palette[key] = parse_color(token)
            except ValueError as exc:
                raise ValueError(f"{path}:{line_no}: {exc}") from exc

    flush_frame()

    if not raw_frames:
        raise ValueError(f"{path}: [grid] or [frame] section is missing or empty")

    default_duration = _get_default_duration_ms(meta)
    loop = int(meta.get("loop", "0"))
    if loop < 0:
        raise ValueError(f"{path}: meta loop must be >= 0, got {loop}")

    mode = meta.get("mode", "seamless").strip().lower()
    if mode not in VALID_MODES:
        allowed = ", ".join(sorted(VALID_MODES))
        raise ValueError(f"{path}: invalid meta mode {mode!r}; expected one of: {allowed}")

    uv_layout = meta.get("uv_layout") or None
    if "bleed" in meta:
        bleed = int(meta["bleed"])
        if bleed < 0 or bleed > 16:
            raise ValueError(f"{path}: meta bleed must be in 0..16, got {bleed}")
    else:
        bleed = 2 if mode == "uv" else 0

    frames: list[FrameData] = []
    for raw_tag, header_line, lines, frame_idx in raw_frames:
        if not lines:
            raise ValueError(f"{path}:{header_line}: Frame {frame_idx} is empty")
        head, _, attrs = raw_tag.partition(":")
        if head == "frame":
            try:
                frame_name, duration_ms = _parse_frame_header(attrs, default_duration, frame_idx)
            except ValueError as exc:
                raise ValueError(f"{path}:{header_line}: {exc}") from exc
        else:
            frame_name = f"frame_{frame_idx:02d}"
            duration_ms = default_duration
        frames.append(FrameData(index=frame_idx, name=frame_name, duration_ms=duration_ms, grid=lines))

    expected_width = int(meta["width"]) if "width" in meta else len(frames[0].grid[0])
    expected_height = int(meta["height"]) if "height" in meta else len(frames[0].grid)

    if "tile" in meta:
        tile = parse_repeat(meta["tile"])
    elif mode == "seamless_x":
        tile = (3, 1)
    elif mode == "seamless_y":
        tile = (1, 3)
    elif mode == "uv":
        tile = (1, 1)
    else:
        tile = (3, 3) if max(expected_width, expected_height) <= 24 else (2, 2)

    for frame in frames:
        if len(frame.grid) != expected_height:
            raise ValueError(
                f"{path}: Frame {frame.index} ({frame.name}) height mismatch: "
                f"got {len(frame.grid)} rows, expected {expected_height}"
            )
        for row_idx, row in enumerate(frame.grid):
            if len(row) != expected_width:
                raise ValueError(
                    f"{path}: Frame {frame.index} ({frame.name}) row {row_idx + 1} width mismatch: "
                    f"got {len(row)} chars, expected {expected_width}"
                )
            for col_idx, ch in enumerate(row):
                if ch not in palette:
                    raise ValueError(
                        f"{path}: Frame {frame.index} ({frame.name}) unknown palette character "
                        f"{ch!r} at (x={col_idx}, y={row_idx})"
                    )

    name = meta.get("name") or path.stem
    return TextureData(
        name=name,
        width=expected_width,
        height=expected_height,
        palette=palette,
        meta=meta,
        frames=frames,
        source_path=path,
        loop=loop,
        mode=mode,
        tile=tile,
        uv_layout=uv_layout,
        bleed=bleed,
    )


def render_frame(
    palette: dict[str, tuple[int, int, int, int]],
    grid: list[str],
) -> tuple[Image.Image, int, set[str]]:
    """Render a single frame grid to a native 1x RGBA Pillow image."""
    height = len(grid)
    width = len(grid[0])
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pixels = img.load()

    opaque_count = 0
    used_colors: set[str] = set()
    for y, row in enumerate(grid):
        for x, ch in enumerate(row):
            rgba = palette[ch]
            pixels[x, y] = rgba
            if rgba[3] > 0:
                opaque_count += 1
                used_colors.add(rgba_to_hex(rgba))

    return img, opaque_count, used_colors


def dilate_rgba_palette_exact(im: Image.Image, bleed: int) -> Image.Image:
    """Synchronous multi-pass edge dilation filling transparent gutter texels with exact neighbor palette colors."""
    if bleed <= 0:
        return im.copy()
    w, h = im.size
    cur = list(_iter_pixels(im))
    cardinals = ((-1, 0), (1, 0), (0, -1), (0, 1))
    diagonals = ((-1, -1), (1, -1), (-1, 1), (1, 1))

    for _ in range(bleed):
        nxt = list(cur)
        changed = False
        for y in range(h):
            row = y * w
            for x in range(w):
                idx = row + x
                if cur[idx][3] > 0:
                    continue
                card_hits: list[tuple[int, int, int, int]] = []
                for dx, dy in cardinals:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        p = cur[ny * w + nx]
                        if p[3] > 0:
                            card_hits.append(p)
                if card_hits:
                    counts = Counter(card_hits)
                    top = max(counts.values())
                    chosen = sorted(c for c, n in counts.items() if n == top)[0]
                    nxt[idx] = chosen
                    changed = True
                    continue
                diag_hits: list[tuple[int, int, int, int]] = []
                for dx, dy in diagonals:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        p = cur[ny * w + nx]
                        if p[3] > 0:
                            diag_hits.append(p)
                if diag_hits:
                    counts = Counter(diag_hits)
                    top = max(counts.values())
                    chosen = sorted(c for c, n in counts.items() if n == top)[0]
                    nxt[idx] = chosen
                    changed = True
        cur = nxt
        if not changed:
            break

    out = Image.new("RGBA", (w, h))
    out.putdata(cur)
    return out


def render_texture(
    tex: TextureData,
    bleed_override: int | None = None,
) -> tuple[list[Image.Image], list[Image.Image], list[int], list[str], int]:
    """Return (raw_frames, final_frames, opaque_counts, used_colors, effective_bleed)."""
    raw_frames: list[Image.Image] = []
    final_frames: list[Image.Image] = []
    opaque_counts: list[int] = []
    used_colors: set[str] = set()
    eff_bleed = tex.bleed if bleed_override is None else max(0, bleed_override)

    for frame in tex.frames:
        raw_im, count, colors = render_frame(tex.palette, frame.grid)
        raw_frames.append(raw_im)
        opaque_counts.append(count)
        used_colors.update(colors)
        if tex.mode == "uv" and eff_bleed > 0:
            final_frames.append(dilate_rgba_palette_exact(raw_im, eff_bleed))
        else:
            final_frames.append(raw_im.copy())

    return raw_frames, final_frames, opaque_counts, sorted(used_colors), eff_bleed


def verify_colors_in_palette(used_colors: list[str], palette_name: str) -> list[str]:
    """Return any used non-transparent hex colors missing from the named palette."""
    key = palette_name.lower()
    if key not in NAMED_PALETTES:
        available = ", ".join(sorted(NAMED_PALETTES))
        raise ValueError(f"Unknown palette {palette_name!r}; available: {available}")
    allowed = {c.lower() for c in NAMED_PALETTES[key]}
    return [c for c in used_colors if c.lower() not in allowed]


def tile_image(im: Image.Image, repeat_x: int, repeat_y: int) -> Image.Image:
    """Repeat an image seamlessly repeat_x by repeat_y times."""
    w, h = im.size
    out = Image.new("RGBA", (w * repeat_x, h * repeat_y), (0, 0, 0, 0))
    for ry in range(repeat_y):
        for rx in range(repeat_x):
            out.paste(im, (rx * w, ry * h))
    return out


def offset_image(im: Image.Image, dx: int, dy: int) -> Image.Image:
    """Toroidally wrap-shift an image by (dx, dy) pixels."""
    w, h = im.size
    sx = dx % w
    sy = dy % h
    if sx == 0 and sy == 0:
        return im.copy()
    src = list(_iter_pixels(im))
    dst = [(0, 0, 0, 0)] * (w * h)
    for y in range(h):
        ny = (y + sy) % h
        srow = y * w
        drow = ny * w
        for x in range(w):
            nx = (x + sx) % w
            dst[drow + nx] = src[srow + x]
    out = Image.new("RGBA", (w, h))
    out.putdata(dst)
    return out


# ---------------------------------------------------------------------------
# Oklab seam & UV coverage analysis
# ---------------------------------------------------------------------------

def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def _rgb_to_oklab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r = _srgb_to_linear(rgb[0] / 255.0)
    g = _srgb_to_linear(rgb[1] / 255.0)
    b = _srgb_to_linear(rgb[2] / 255.0)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.0873969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = _cbrt(l), _cbrt(m), _cbrt(s)
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _oklab_dist(c1: tuple[float, float, float], c2: tuple[float, float, float]) -> float:
    return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)


def _rec709_lum(rgb: tuple[int, int, int]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def analyze_seams(im: Image.Image, mode: str) -> dict:
    """Measure Oklab wrap-edge seam ratios vs interior gradients and detect uniform dark frame borders."""
    if mode == "uv":
        return {"applicable": False, "xRatio": None, "yRatio": None, "warnings": []}

    w, h = im.size
    px = list(_iter_pixels(im))
    lab_cache: dict[tuple[int, int, int], tuple[float, float, float]] = {}

    def get_lab(rgba: tuple[int, int, int, int]) -> tuple[float, float, float]:
        rgb = (rgba[0], rgba[1], rgba[2])
        val = lab_cache.get(rgb)
        if val is None:
            val = _rgb_to_oklab(rgb)
            lab_cache[rgb] = val
        return val

    def pair_diff(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
        if a[3] == 0 and b[3] == 0:
            return 0.0
        if (a[3] == 0) != (b[3] == 0):
            return 1.0
        return _oklab_dist(get_lab(a), get_lab(b))

    check_x = mode in {"seamless", "seamless_x"} and w >= 4
    check_y = mode in {"seamless", "seamless_y"} and h >= 4

    x_ratio: float | None = None
    y_ratio: float | None = None
    x_seam = 0.0
    x_int = 0.0
    y_seam = 0.0
    y_int = 0.0
    warnings: list[str] = []

    if check_x:
        x_seam = sum(pair_diff(px[y * w + (w - 1)], px[y * w]) for y in range(h)) / h
        interior_diffs = [
            pair_diff(px[y * w + x], px[y * w + x + 1])
            for y in range(h)
            for x in range(w - 1)
        ]
        x_int = sum(interior_diffs) / max(1, len(interior_diffs))
        if x_int < 1e-4:
            x_ratio = 1.0 if x_seam < 1e-4 else 9.99
        else:
            x_ratio = x_seam / x_int
        if x_ratio > 1.85 and x_seam > 0.04:
            warnings.append(f"X wrap seam jump ratio={x_ratio:.2f} (seam={x_seam:.3f} vs interior={x_int:.3f})")

    if check_y:
        y_seam = sum(pair_diff(px[(h - 1) * w + x], px[x]) for x in range(w)) / w
        interior_diffs = [
            pair_diff(px[y * w + x], px[(y + 1) * w + x])
            for y in range(h - 1)
            for x in range(w)
        ]
        y_int = sum(interior_diffs) / max(1, len(interior_diffs))
        if y_int < 1e-4:
            y_ratio = 1.0 if y_seam < 1e-4 else 9.99
        else:
            y_ratio = y_seam / y_int
        if y_ratio > 1.85 and y_seam > 0.04:
            warnings.append(f"Y wrap seam jump ratio={y_ratio:.2f} (seam={y_seam:.3f} vs interior={y_int:.3f})")

    # Uniform dark border frame detector (catches accidental boxed tiles even if both edges match)
    opaque_lums = [_rec709_lum((p[0], p[1], p[2])) for p in px if p[3] > 0]
    if opaque_lums:
        mean_lum = sum(opaque_lums) / len(opaque_lums)
        dark_thresh = min(mean_lum * 0.62, max(24.0, mean_lum - 30.0))

        def is_dark_line(samples: list[tuple[int, int, int, int]]) -> bool:
            lums = [_rec709_lum((p[0], p[1], p[2])) for p in samples if p[3] > 0]
            if len(lums) < max(3, int(len(samples) * 0.8)):
                return False
            dark_frac = sum(1 for v in lums if v <= dark_thresh) / len(lums)
            return dark_frac >= 0.85

        if check_x and w >= 6:
            interior_dark_cols = sum(
                1 for x in range(2, w - 2) if is_dark_line([px[y * w + x] for y in range(h)])
            )
            if interior_dark_cols == 0:
                left_dark = is_dark_line([px[y * w] for y in range(h)])
                right_dark = is_dark_line([px[y * w + (w - 1)] for y in range(h)])
                if left_dark and right_dark:
                    warnings.append("Uniform dark border detected on x=0 and x=W-1 (double-thick seam when tiled)")
                elif left_dark or right_dark:
                    side = "x=0" if left_dark else "x=W-1"
                    warnings.append(f"Uniform dark edge detected on {side} (grid line when tiled)")

        if check_y and h >= 6:
            interior_dark_rows = sum(
                1 for y in range(2, h - 2) if is_dark_line([px[y * w + x] for x in range(w)])
            )
            if interior_dark_rows == 0:
                top_dark = is_dark_line([px[x] for x in range(w)])
                bot_dark = is_dark_line([px[(h - 1) * w + x] for x in range(w)])
                if top_dark and bot_dark:
                    warnings.append("Uniform dark border detected on y=0 and y=H-1 (double-thick seam when tiled)")
                elif top_dark or bot_dark:
                    side = "y=0" if top_dark else "y=H-1"
                    warnings.append(f"Uniform dark edge detected on {side} (grid line when tiled)")

    return {
        "applicable": True,
        "xRatio": round(x_ratio, 2) if x_ratio is not None else None,
        "yRatio": round(y_ratio, 2) if y_ratio is not None else None,
        "warnings": warnings,
    }


def audit_uv_coverage(raw_im: Image.Image, analysis: UVAnalysis) -> dict:
    """Compare raw painted opaque pixels against target UV island footprint mask."""
    tw, th = analysis.target_size
    if raw_im.size != (tw, th):
        raise ValueError(
            f"UV analysis size {tw}x{th} does not match texture size {raw_im.width}x{raw_im.height}"
        )
    px = list(_iter_pixels(raw_im))
    mask = analysis.target_island_mask
    island_total = 0
    covered = 0
    missing_coords: list[tuple[int, int]] = []
    outside_painted = 0
    for y in range(th):
        row = y * tw
        for x in range(tw):
            idx = row + x
            in_island = bool(mask[idx])
            painted = px[idx][3] > 0
            if in_island:
                island_total += 1
                if painted:
                    covered += 1
                else:
                    missing_coords.append((x, y))
            elif painted:
                outside_painted += 1
    pct = (covered / max(1, island_total)) * 100.0 if island_total > 0 else 100.0
    return {
        "islandPixels": island_total,
        "coveredPixels": covered,
        "missingPixels": len(missing_coords),
        "coveragePct": round(pct, 2),
        "outsidePaintedPixels": outside_painted,
        "missingCoords": missing_coords,
    }


# ---------------------------------------------------------------------------
# Animation & Sheet Exporters
# ---------------------------------------------------------------------------

def save_transparent_gif(
    rgba_frames: list[Image.Image],
    durations: list[int],
    path: Path,
    loop: int = 0,
    scale: int = 1,
) -> None:
    """Save a crisp transparent animated GIF with a shared global palette and disposal=2."""
    scaled_frames = (
        [
            im.resize((im.width * scale, im.height * scale), resample=Image.Resampling.NEAREST)
            for im in rgba_frames
        ]
        if scale > 1
        else rgba_frames
    )

    unique_rgb: set[tuple[int, int, int]] = set()
    for im in scaled_frames:
        for r, g, b, a in _iter_pixels(im):
            if a > 0:
                unique_rgb.add((r, g, b))

    if len(unique_rgb) > 255:
        raise ValueError(
            f"GIF supports at most 255 opaque colors + 1 transparent index; found {len(unique_rgb)}"
        )

    sorted_rgb = sorted(unique_rgb)
    color_to_idx = {rgb: idx + 1 for idx, rgb in enumerate(sorted_rgb)}

    flat_palette: list[int] = [0, 0, 0]
    for r, g, b in sorted_rgb:
        flat_palette.extend([r, g, b])
    while len(flat_palette) < 768:
        flat_palette.extend([0, 0, 0])

    p_frames: list[Image.Image] = []
    for im in scaled_frames:
        indices = [0 if a == 0 else color_to_idx[(r, g, b)] for r, g, b, a in _iter_pixels(im)]
        p_im = Image.new("P", im.size)
        p_im.putpalette(flat_palette)
        p_im.putdata(indices)
        p_im.info["transparency"] = 0
        p_frames.append(p_im)

    path.parent.mkdir(parents=True, exist_ok=True)
    p_frames[0].save(
        path,
        format="GIF",
        save_all=True,
        append_images=p_frames[1:],
        duration=durations,
        loop=loop,
        transparency=0,
        background=0,
        disposal=2,
        optimize=False,
    )


def save_apng(
    rgba_frames: list[Image.Image],
    durations: list[int],
    path: Path,
    loop: int = 0,
) -> None:
    """Save a lossless RGBA animated PNG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rgba_frames[0].save(
        path,
        format="PNG",
        save_all=True,
        append_images=rgba_frames[1:],
        duration=durations,
        loop=loop,
        disposal=1,
        blend=0,
    )


def build_frame_sheet(
    rgba_frames: list[Image.Image],
    columns: int | None = None,
) -> tuple[Image.Image, list[tuple[int, int]]]:
    """Assemble frames into a horizontal strip or multi-row RGBA sheet."""
    count = len(rgba_frames)
    w, h = rgba_frames[0].size
    cols = count if (columns is None or columns < 1) else min(columns, count)
    rows = math.ceil(count / cols)
    sheet = Image.new("RGBA", (w * cols, h * rows), (0, 0, 0, 0))
    offsets: list[tuple[int, int]] = []
    for i, frame in enumerate(rgba_frames):
        ox = (i % cols) * w
        oy = (i // cols) * h
        sheet.paste(frame, (ox, oy))
        offsets.append((ox, oy))
    return sheet, offsets


def _draw_checker(draw: ImageDraw.ImageDraw, x0: int, y0: int, w: int, h: int, chk: int = 8) -> None:
    c1 = (228, 228, 231, 255)
    c2 = (206, 206, 212, 255)
    for cy in range(0, h, chk):
        for cx in range(0, w, chk):
            col = c1 if (((cx // chk) + (cy // chk)) % 2 == 0) else c2
            draw.rectangle([x0 + cx, y0 + cy, x0 + min(cx + chk, w) - 1, y0 + min(cy + chk, h) - 1], fill=col)


def _to_grayscale_rgba(im: Image.Image) -> Image.Image:
    gray = Image.new("RGBA", im.size, (0, 0, 0, 0))
    px = []
    for r, g, b, a in _iter_pixels(im):
        if a == 0:
            px.append((0, 0, 0, 0))
        else:
            lum = int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))
            px.append((lum, lum, lum, a))
    gray.putdata(px)
    return gray


def build_contact_sheet(
    tex: TextureData,
    rgba_frames: list[Image.Image],
    scale: int = 6,
    columns: int = 4,
) -> Image.Image:
    """Render a scaled contact sheet; seamless frames are shown tiled 2x2/3x1/1x3 when small."""
    count = len(rgba_frames)
    cols = max(1, min(columns, count))
    rows = math.ceil(count / cols)

    if tex.mode == "seamless" and max(tex.width, tex.height) <= 32:
        rx, ry = 2, 2
    elif tex.mode == "seamless_x" and tex.width <= 32:
        rx, ry = 2, 1
    elif tex.mode == "seamless_y" and tex.height <= 32:
        rx, ry = 1, 2
    else:
        rx, ry = 1, 1

    cell_img_w = tex.width * rx * scale
    cell_img_h = tex.height * ry * scale
    max_cell = 280
    if max(cell_img_w, cell_img_h) > max_cell:
        ratio = max_cell / max(cell_img_w, cell_img_h)
        cell_img_w = max(32, round(cell_img_w * ratio))
        cell_img_h = max(32, round(cell_img_h * ratio))

    pad = 12
    caption_h = 20
    canvas_w = pad + cols * (cell_img_w + pad)
    canvas_h = pad + rows * (cell_img_h + caption_h + pad)
    sheet = Image.new("RGBA", (canvas_w, canvas_h), (244, 244, 245, 255))
    draw = ImageDraw.Draw(sheet)

    for i, (frame_meta, frame_im) in enumerate(zip(tex.frames, rgba_frames)):
        col = i % cols
        row = i // cols
        x0 = pad + col * (cell_img_w + pad)
        y0 = pad + row * (cell_img_h + caption_h + pad)
        label = f"{frame_meta.index}: {frame_meta.name} ({frame_meta.duration_ms}ms)"
        if rx > 1 or ry > 1:
            label += f" [{rx}x{ry}]"
        draw.text((x0 + 2, y0 + 3), label[:42], fill=(24, 24, 27, 255))
        fy = y0 + caption_h
        _draw_checker(draw, x0, fy, cell_img_w, cell_img_h, chk=8)
        tiled = tile_image(frame_im, rx, ry)
        scaled = tiled.resize((cell_img_w, cell_img_h), resample=Image.Resampling.NEAREST)
        sheet.paste(scaled, (x0, fy), scaled)
        draw.rectangle([x0, fy, x0 + cell_img_w - 1, fy + cell_img_h - 1], outline=(161, 161, 170, 255))
    return sheet


def _fit_panel_image(im: Image.Image, box_w: int, box_h: int) -> Image.Image:
    """Scale image up with crisp integer nearest-neighbor when possible to fit inside (box_w, box_h)."""
    iw, ih = im.size
    if iw == 0 or ih == 0:
        return im
    scale = min(box_w / iw, box_h / ih)
    if scale >= 1.0:
        int_s = max(1, int(scale))
        nw, nh = iw * int_s, ih * int_s
    else:
        nw = max(1, round(iw * scale))
        nh = max(1, round(ih * scale))
    return im.resize((nw, nh), resample=Image.Resampling.NEAREST)


def build_qa_sheet(
    tex: TextureData,
    raw_im: Image.Image,
    final_im: Image.Image,
    scale: int,
    uv_analysis: UVAnalysis | None = None,
    uv_cov: dict | None = None,
    eff_bleed: int = 0,
) -> Image.Image:
    """Build a mode-aware 4-panel QA diagnostic PNG."""
    box_w = max(240, min(320, max(tex.width, tex.height) * min(scale, 8)))
    box_h = box_w
    pad = 16
    margin_tick = 8
    caption_h = 22
    cell_w = box_w + margin_tick * 2
    cell_h = box_h + margin_tick * 2 + caption_h

    sheet_w = pad + 2 * (cell_w + pad)
    sheet_h = pad + 2 * (cell_h + pad)
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (244, 244, 245, 255))
    draw = ImageDraw.Draw(sheet)

    def place_panel(idx: int, label: str, bg: str = "checker") -> tuple[int, int]:
        col = idx % 2
        row = idx // 2
        x0 = pad + col * (cell_w + pad)
        y0 = pad + row * (cell_h + pad)
        draw.text((x0 + 2, y0 + 4), label, fill=(24, 24, 27, 255))
        px = x0 + margin_tick
        py = y0 + caption_h + margin_tick
        if bg == "checker":
            _draw_checker(draw, px, py, box_w, box_h, chk=8)
        elif bg == "midgray":
            draw.rectangle([px, py, px + box_w - 1, py + box_h - 1], fill=(128, 128, 128, 255))
        else:
            draw.rectangle([px, py, px + box_w - 1, py + box_h - 1], fill=(236, 236, 240, 255))
        return px, py

    def paste_centered(px: int, py: int, im: Image.Image) -> tuple[int, int, int, int]:
        ox = px + (box_w - im.width) // 2
        oy = py + (box_h - im.height) // 2
        sheet.paste(im, (ox, oy), im)
        draw.rectangle([ox - 1, oy - 1, ox + im.width, oy + im.height], outline=(113, 113, 122, 255))
        return ox, oy, im.width, im.height

    def draw_edge_ticks(ox: int, oy: int, pw: int, ph: int, nx: int, ny: int, color: tuple[int, int, int, int]) -> None:
        if nx > 1:
            for i in range(1, nx):
                tx = ox + round(i * pw / nx)
                draw.line([(tx, oy - 6), (tx, oy - 2)], fill=color, width=2)
                draw.line([(tx, oy + ph + 1), (tx, oy + ph + 5)], fill=color, width=2)
        if ny > 1:
            for i in range(1, ny):
                ty = oy + round(i * ph / ny)
                draw.line([(ox - 6, ty), (ox - 2, ty)], fill=color, width=2)
                draw.line([(ox + pw + 1, ty), (ox + pw + 5, ty)], fill=color, width=2)

    if tex.mode == "seamless":
        rep = 3 if max(tex.width, tex.height) <= 24 else 2
        tiled = tile_image(final_im, rep, rep)

        # Panel 1: Tiled repeat with subtle join ticks
        px, py = place_panel(0, f"Tiled {rep}x{rep} (joins marked)")
        p1 = _fit_panel_image(tiled, box_w, box_h)
        ox, oy, pw, ph = paste_centered(px, py, p1)
        draw_edge_ticks(ox, oy, pw, ph, rep, rep, (71, 85, 105, 255))

        # Panel 2: Half-offset toroidal roll with bright seam ticks at center
        off_im = offset_image(final_im, tex.width // 2, tex.height // 2)
        px, py = place_panel(1, f"Half-Offset (+{tex.width // 2}, +{tex.height // 2}) Seam Check")
        p2 = _fit_panel_image(off_im, box_w, box_h)
        ox, oy, pw, ph = paste_centered(px, py, p2)
        draw_edge_ticks(ox, oy, pw, ph, 2, 2, (220, 38, 38, 255))

        # Panel 3: Grayscale Tiled
        px, py = place_panel(2, f"Grayscale Values ({rep}x{rep})", bg="midgray")
        p3 = _fit_panel_image(_to_grayscale_rgba(tiled), box_w, box_h)
        paste_centered(px, py, p3)

        # Panel 4: Left = Zoomed 4-way corner wrap junction; Right = Native 1x wall swatch
        px, py = place_panel(3, "4-Way Corner Wrap + 1x Wall", bg="light")
        half_w = (box_w - 10) // 2
        corner_im = offset_image(final_im, tex.width // 2, tex.height // 2)
        cw = min(tex.width, max(8, tex.width // 2))
        ch = min(tex.height, max(8, tex.height // 2))
        cx0 = max(0, tex.width // 2 - cw // 2)
        cy0 = max(0, tex.height // 2 - ch // 2)
        crop = corner_im.crop((cx0, cy0, cx0 + cw, cy0 + ch))
        zoom_crop = _fit_panel_image(crop, half_w, box_h - 8)
        zx = px + (half_w - zoom_crop.width) // 2
        zy = py + (box_h - zoom_crop.height) // 2
        sheet.paste(zoom_crop, (zx, zy), zoom_crop)
        draw.rectangle([zx - 1, zy - 1, zx + zoom_crop.width, zy + zoom_crop.height], outline=(220, 38, 38, 255))
        draw_edge_ticks(zx, zy, zoom_crop.width, zoom_crop.height, 2, 2, (220, 38, 38, 255))

        rx_panel = px + half_w + 10
        wall_rep_x = max(2, min(6, half_w // max(1, tex.width)))
        wall_rep_y = max(2, min(6, (box_h - 8) // max(1, tex.height)))
        wall = tile_image(final_im, wall_rep_x, wall_rep_y)
        wx = rx_panel + (half_w - wall.width) // 2
        wy = py + (box_h - wall.height) // 2
        if wall.width > half_w or wall.height > box_h - 8:
            wall = _fit_panel_image(wall, half_w, box_h - 8)
            wx = rx_panel + (half_w - wall.width) // 2
            wy = py + (box_h - wall.height) // 2
        sheet.paste(wall, (wx, wy), wall)
        draw.rectangle([wx - 1, wy - 1, wx + wall.width, wy + wall.height], outline=(113, 113, 122, 255))

    elif tex.mode in {"seamless_x", "seamless_y"}:
        horiz = tex.mode == "seamless_x"
        rep_x, rep_y = (3, 1) if horiz else (1, 3)
        tiled = tile_image(final_im, rep_x, rep_y)

        px, py = place_panel(0, f"Tiled {rep_x}x{rep_y} ({'H' if horiz else 'V'}-strip)")
        p1 = _fit_panel_image(tiled, box_w, box_h)
        ox, oy, pw, ph = paste_centered(px, py, p1)
        draw_edge_ticks(ox, oy, pw, ph, rep_x, rep_y, (71, 85, 105, 255))

        dx, dy = (tex.width // 2, 0) if horiz else (0, tex.height // 2)
        off_im = offset_image(final_im, dx, dy)
        px, py = place_panel(1, f"Half-Offset (+{dx}, +{dy}) Seam Check")
        p2 = _fit_panel_image(off_im, box_w, box_h)
        ox, oy, pw, ph = paste_centered(px, py, p2)
        draw_edge_ticks(ox, oy, pw, ph, 2 if horiz else 1, 1 if horiz else 2, (220, 38, 38, 255))

        px, py = place_panel(2, f"Grayscale Tiled {rep_x}x{rep_y}", bg="midgray")
        p3 = _fit_panel_image(_to_grayscale_rgba(tiled), box_w, box_h)
        paste_centered(px, py, p3)

        px, py = place_panel(3, "1x Native Strip + Zoomed Seam", bg="light")
        native = tile_image(final_im, rep_x, rep_y)
        if native.width > box_w - 8 or native.height > box_h // 2:
            native = _fit_panel_image(native, box_w - 8, max(32, box_h // 3))
        nx = px + (box_w - native.width) // 2
        ny = py + 12
        sheet.paste(native, (nx, ny), native)
        draw.rectangle([nx - 1, ny - 1, nx + native.width, ny + native.height], outline=(113, 113, 122, 255))

        if horiz:
            sw = min(tex.width, max(8, tex.width // 2))
            crop = off_im.crop((tex.width // 2 - sw // 2, 0, tex.width // 2 + sw // 2, tex.height))
        else:
            sh = min(tex.height, max(8, tex.height // 2))
            crop = off_im.crop((0, tex.height // 2 - sh // 2, tex.width, tex.height // 2 + sh // 2))
        zcrop = _fit_panel_image(crop, box_w - 8, max(48, box_h - native.height - 32))
        zx = px + (box_w - zcrop.width) // 2
        zy = py + native.height + 24 + max(0, (box_h - native.height - 28 - zcrop.height) // 2)
        sheet.paste(zcrop, (zx, zy), zcrop)
        draw.rectangle([zx - 1, zy - 1, zx + zcrop.width, zy + zcrop.height], outline=(220, 38, 38, 255))
        draw_edge_ticks(zx, zy, zcrop.width, zcrop.height, 2 if horiz else 1, 1 if horiz else 2, (220, 38, 38, 255))

    else:
        # UV mode 4-panel QA
        # Panel 1: Texture + UV Wireframe
        px, py = place_panel(0, "Texture + UV Wireframe")
        p1 = _fit_panel_image(raw_im, box_w, box_h)
        ox, oy, pw, ph = paste_centered(px, py, p1)
        if uv_analysis is not None:
            ov = render_wireframe_overlay(uv_analysis, (pw, ph), color=(0, 245, 255, 235), halo=(16, 20, 28, 175))
            sheet.alpha_composite(ov, (ox, oy))

        # Panel 2: Clean game-ready texture (with bleed) + 1x stamp
        lbl2 = f"Clean Texture (bleed={eff_bleed}px)" if eff_bleed > 0 else "Clean Texture (raw)"
        px, py = place_panel(1, lbl2)
        p2 = _fit_panel_image(final_im, box_w, box_h)
        ox, oy, pw, ph = paste_centered(px, py, p2)
        if max(tex.width, tex.height) <= 64:
            sx = px + box_w - tex.width - 2
            sy = py + box_h - tex.height - 2
            draw.rectangle([sx - 1, sy - 1, sx + tex.width, sy + tex.height], fill=(24, 24, 27, 255), outline=(255, 255, 255, 220))
            sheet.paste(final_im, (sx, sy), final_im)

        # Panel 3: UV Coverage Audit (magenta = missing island texels) OR Raw vs Bleed diff
        if uv_analysis is not None and uv_cov is not None:
            px, py = place_panel(2, f"UV Coverage: {uv_cov['coveragePct']:.1f}% ({uv_cov['missingPixels']} missing)")
            audit_im = Image.new("RGBA", raw_im.size, (0, 0, 0, 0))
            raw_px = list(_iter_pixels(raw_im))
            mask = uv_analysis.target_island_mask
            out_px = []
            for i, p in enumerate(raw_px):
                in_isl = bool(mask[i])
                if in_isl and p[3] == 0:
                    out_px.append((255, 0, 255, 255))
                elif in_isl and p[3] > 0:
                    out_px.append((int(p[0] * 0.65), int(p[1] * 0.65), int(p[2] * 0.65), 255))
                elif p[3] > 0:
                    # Painted outside detected UV island (subtle amber tint)
                    out_px.append((min(255, int(p[0] * 0.6 + 90)), int(p[1] * 0.6 + 50), int(p[2] * 0.3), 210))
                else:
                    out_px.append((0, 0, 0, 0))
            audit_im.putdata(out_px)
            p3 = _fit_panel_image(audit_im, box_w, box_h)
            ox, oy, pw, ph = paste_centered(px, py, p3)
            ov3 = render_wireframe_overlay(uv_analysis, (pw, ph), color=(255, 255, 255, 160), halo=(0, 0, 0, 0))
            sheet.alpha_composite(ov3, (ox, oy))
        else:
            px, py = place_panel(2, f"Bleed Mask (cyan = +{eff_bleed}px bleed)")
            raw_px = list(_iter_pixels(raw_im))
            fin_px = list(_iter_pixels(final_im))
            diff_im = Image.new("RGBA", raw_im.size, (0, 0, 0, 0))
            diff_px = []
            for rp, fp in zip(raw_px, fin_px):
                if rp[3] > 0:
                    diff_px.append((rp[0], rp[1], rp[2], 255))
                elif fp[3] > 0:
                    diff_px.append((0, 220, 255, 220))
                else:
                    diff_px.append((0, 0, 0, 0))
            diff_im.putdata(diff_px)
            p3 = _fit_panel_image(diff_im, box_w, box_h)
            paste_centered(px, py, p3)

        # Panel 4: Grayscale Values
        px, py = place_panel(3, "Grayscale Values", bg="midgray")
        p4 = _fit_panel_image(_to_grayscale_rgba(final_im), box_w, box_h)
        paste_centered(px, py, p4)

    return sheet


def build_metadata(
    tex: TextureData,
    used_colors: list[str],
    offsets: list[tuple[int, int]],
    frame_filenames: list[str],
    eff_bleed: int,
    seam_info: dict,
    uv_cov: dict | None,
) -> dict:
    palette_map: dict[str, str | None] = {}
    for k, rgba in tex.palette.items():
        if k == " ":
            continue
        palette_map[k] = None if rgba[3] == 0 else rgba_to_hex(rgba)

    frames_meta = []
    for frame, (ox, oy), fname in zip(tex.frames, offsets, frame_filenames):
        frames_meta.append(
            {
                "index": frame.index,
                "name": frame.name,
                "file": fname,
                "x": ox,
                "y": oy,
                "w": tex.width,
                "h": tex.height,
                "duration_ms": frame.duration_ms,
            }
        )

    out: dict = {
        "name": tex.name,
        "size": [tex.width, tex.height],
        "mode": tex.mode,
        "tile": list(tex.tile),
        "bleed": eff_bleed,
        "uvLayout": tex.uv_layout,
        "palette": {
            "name": tex.meta.get("palette"),
            "colorsUsed": used_colors,
            "map": palette_map,
        },
        "frameCount": len(tex.frames),
        "totalDurationMs": sum(f.duration_ms for f in tex.frames),
        "loop": tex.loop,
        "seams": seam_info,
        "frames": frames_meta,
    }
    if uv_cov is not None:
        out["uvCoverage"] = {
            "islandPixels": uv_cov["islandPixels"],
            "coveredPixels": uv_cov["coveredPixels"],
            "missingPixels": uv_cov["missingPixels"],
            "coveragePct": uv_cov["coveragePct"],
            "outsidePaintedPixels": uv_cov["outsidePaintedPixels"],
        }
    return out


def frame_filename(tex_name: str, index: int, total: int) -> str:
    digits = max(2, len(str(total)))
    return f"{tex_name}_{index:0{digits}d}.png"


def write_texture_bundle_files(
    tex: TextureData,
    raw_frames: list[Image.Image],
    final_frames: list[Image.Image],
    used_colors: list[str],
    eff_bleed: int,
    seam_info: dict,
    uv_analysis: UVAnalysis | None,
    uv_cov: dict | None,
    out_dir: Path,
    scale: int,
    columns: int | None,
    create_zip: Path | None = None,
) -> list[Path]:
    """Export all rendered artifacts for a texture into out_dir, optionally zipping them."""
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    durations = [f.duration_ms for f in tex.frames]
    n = len(tex.frames)

    if n == 1:
        png_path = out_dir / f"{tex.name}.png"
        final_frames[0].save(png_path, format="PNG")
        generated.append(png_path)

        prev_path = out_dir / f"{tex.name}_preview.png"
        final_frames[0].resize(
            (tex.width * scale, tex.height * scale),
            resample=Image.Resampling.NEAREST,
        ).save(prev_path, format="PNG")
        generated.append(prev_path)

        if tex.mode == "uv":
            if eff_bleed > 0:
                raw_path = out_dir / f"{tex.name}_raw.png"
                raw_frames[0].save(raw_path, format="PNG")
                generated.append(raw_path)
            if uv_analysis is not None:
                comp = raw_frames[0].copy()
                ov = render_wireframe_overlay(uv_analysis, comp.size)
                comp.alpha_composite(ov)
                ov_path = out_dir / f"{tex.name}_uv_overlay.png"
                comp.save(ov_path, format="PNG")
                generated.append(ov_path)
        else:
            rx, ry = tex.tile
            tiled_path = out_dir / f"{tex.name}_tiled_{rx}x{ry}.png"
            tile_image(final_frames[0], rx, ry).save(tiled_path, format="PNG")
            generated.append(tiled_path)

        meta = build_metadata(tex, used_colors, [(0, 0)], [png_path.name], eff_bleed, seam_info, uv_cov)
    else:
        frames_dir = out_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        frame_names: list[str] = []
        for frame, im in zip(tex.frames, final_frames):
            fname = frame_filename(tex.name, frame.index, n)
            fpath = frames_dir / fname
            im.save(fpath, format="PNG")
            generated.append(fpath)
            frame_names.append(f"frames/{fname}")

        sheet, offsets = build_frame_sheet(final_frames, columns=columns)
        sheet_path = out_dir / f"{tex.name}_sheet.png"
        sheet.save(sheet_path, format="PNG")
        generated.append(sheet_path)

        gif_path = out_dir / f"{tex.name}.gif"
        save_transparent_gif(final_frames, durations, gif_path, loop=tex.loop, scale=1)
        generated.append(gif_path)

        prev_gif_path = out_dir / f"{tex.name}_preview.gif"
        save_transparent_gif(final_frames, durations, prev_gif_path, loop=tex.loop, scale=scale)
        generated.append(prev_gif_path)

        apng_path = out_dir / f"{tex.name}_anim.png"
        save_apng(final_frames, durations, apng_path, loop=tex.loop)
        generated.append(apng_path)

        if tex.mode != "uv":
            rx, ry = tex.tile
            tiled_path = out_dir / f"{tex.name}_tiled_{rx}x{ry}.png"
            tile_image(final_frames[0], rx, ry).save(tiled_path, format="PNG")
            generated.append(tiled_path)

        meta = build_metadata(tex, used_colors, offsets, frame_names, eff_bleed, seam_info, uv_cov)

    json_path = out_dir / f"{tex.name}.json"
    json_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    generated.append(json_path)

    pxt_copy = out_dir / tex.source_path.name
    if pxt_copy.resolve() != tex.source_path.resolve():
        pxt_copy.write_bytes(tex.source_path.read_bytes())
        generated.append(pxt_copy)

    if create_zip is not None:
        create_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(create_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in generated:
                arcname = item.relative_to(out_dir).as_posix()
                zf.write(item, arcname=arcname)
    return generated


def render_ansi_halfblock(im: Image.Image, max_cols: int = 48) -> str:
    """Render an RGBA image using UTF-8 half-blocks and 24-bit ANSI truecolor escapes."""
    rgba = im.convert("RGBA")
    if rgba.width > max_cols:
        new_w = max_cols
        new_h = max(2, round(rgba.height * max_cols / rgba.width))
        rgba = rgba.resize((new_w, new_h), resample=Image.Resampling.NEAREST)
    w, h = rgba.size
    px = rgba.load()
    lines: list[str] = []
    for y in range(0, h, 2):
        parts: list[str] = []
        for x in range(w):
            tr, tg, tb, ta = px[x, y]
            if y + 1 < h:
                br, bg, bb, ba = px[x, y + 1]
            else:
                br, bg, bb, ba = 0, 0, 0, 0
            top_on = ta >= 128
            bot_on = ba >= 128
            if not top_on and not bot_on:
                parts.append("\x1b[0m ")
            elif top_on and not bot_on:
                parts.append(f"\x1b[38;2;{tr};{tg};{tb}m\x1b[49m▀")
            elif not top_on and bot_on:
                parts.append(f"\x1b[38;2;{br};{bg};{bb}m\x1b[49m▄")
            else:
                parts.append(f"\x1b[38;2;{tr};{tg};{tb};48;2;{br};{bg};{bb}m▀")
        parts.append("\x1b[0m")
        lines.append("".join(parts))
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert plain-text .pxt texture grids/animations into seamless or UV-mapped PNGs, GIFs, APNGs, sheets, QA diagnostics, and ZIP bundles."
    )
    parser.add_argument("inputs", nargs="*", type=Path, help="Input .pxt file(s)")
    parser.add_argument("-o", "--output", type=Path, help="Path for native 1x game-ready PNG output (with bleed for uv mode)")
    parser.add_argument("--raw-output", type=Path, help="Optional path for pre-bleed 1x PNG output (uv mode)")
    parser.add_argument("--preview", type=Path, help="Optional path for nearest-neighbor upscaled preview PNG")
    parser.add_argument("--tiled", type=Path, help="Optional path for tiled repeat PNG")
    parser.add_argument("--repeat", type=str, default=None, help="Repeat count RxC for --tiled (e.g. 3x3)")
    parser.add_argument("--offset-preview", type=Path, help="Optional path for half-offset toroidal seam-check PNG")
    parser.add_argument("--uv-layout", type=Path, default=None, help="Override UV layout wireframe image path")
    parser.add_argument("--uv-overlay-out", type=Path, help="Optional path for texture composited with UV wireframe overlay")
    parser.add_argument("--bleed", type=int, default=None, help="Override UV palette-exact edge bleed passes (0..16)")
    parser.add_argument("--scale", type=int, default=8, help="Integer nearest-neighbor scale factor (default: 8)")
    parser.add_argument("--columns", type=int, help="Number of columns for sheet / contact sheet layout")
    parser.add_argument("--gif", type=Path, help="Path for native 1x transparent animated GIF output")
    parser.add_argument("--preview-gif", type=Path, help="Path for scaled transparent animated GIF output")
    parser.add_argument("--apng", type=Path, help="Path for lossless RGBA animated PNG output")
    parser.add_argument("--sheet", type=Path, help="Path for RGBA frame sheet output")
    parser.add_argument("--contact", type=Path, help="Path for scaled nearest-neighbor contact sheet PNG")
    parser.add_argument("--qa-sheet", type=Path, help="Path for mode-aware 4-panel QA diagnostic PNG")
    parser.add_argument("--frames-dir", type=Path, help="Directory to write individual 1x RGBA frame PNGs")
    parser.add_argument("--meta-json", type=Path, help="Path for structured JSON texture metadata")
    parser.add_argument("--export-all", type=Path, help="Directory to export all assets plus <name>_bundle.zip")
    parser.add_argument("--bulk-zip", type=Path, help="Bundle one or more .pxt files into a single ZIP")
    parser.add_argument("--verify-palette", type=str, help="Verify non-transparent colors against a built-in palette")
    parser.add_argument("--term-preview", action="store_true", help="Print a 24-bit ANSI half-block preview to stdout")
    parser.add_argument("--list-palettes", action="store_true", help="List built-in named palettes and exit")
    return parser


def _load_and_verify(
    input_path: Path,
    verify_palette_arg: str | None,
    bleed_override: int | None,
    uv_layout_override: Path | None,
) -> tuple[TextureData, list[Image.Image], list[Image.Image], list[int], list[str], int, str, dict, UVAnalysis | None, dict | None]:
    tex = parse_texture_file(input_path)
    raw_frames, final_frames, opaque_counts, used_colors, eff_bleed = render_texture(tex, bleed_override=bleed_override)

    # Also collect any colors present after dilation (should match exact input palette, defensive check)
    all_final_colors: set[str] = set(used_colors)
    for im in final_frames:
        for r, g, b, a in _iter_pixels(im):
            if a > 0:
                all_final_colors.add(rgba_to_hex((r, g, b, a)))
    used_colors = sorted(all_final_colors)

    verify_name = verify_palette_arg or tex.meta.get("palette")
    verify_status = "skipped"
    if verify_name:
        invalid = verify_colors_in_palette(used_colors, verify_name)
        if invalid:
            raise ValueError(
                f"Palette verification FAILED ({verify_name}) for {input_path}: "
                f"out-of-palette colors: {', '.join(invalid)}"
            )
        verify_status = f"PASS ({verify_name})"

    seam_info = analyze_seams(final_frames[0], tex.mode)

    uv_analysis: UVAnalysis | None = None
    uv_cov: dict | None = None
    uv_path = uv_layout_override if uv_layout_override is not None else resolve_uv_layout_path(tex.uv_layout, input_path)
    if tex.mode == "uv" and uv_path is not None:
        uv_analysis = analyze_uv_layout(uv_path, target_size=(tex.width, tex.height))
        uv_cov = audit_uv_coverage(raw_frames[0], uv_analysis)

    return tex, raw_frames, final_frames, opaque_counts, used_colors, eff_bleed, verify_status, seam_info, uv_analysis, uv_cov


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.list_palettes:
        for name, colors in sorted(NAMED_PALETTES.items()):
            print(f"{name} ({len(colors)} colors): {' '.join(colors)}")
        return 0

    if not args.inputs:
        parser.error("at least one input .pxt file is required unless --list-palettes is used")

    if args.scale < 1:
        parser.error("--scale must be an integer >= 1")
    if args.bleed is not None and (args.bleed < 0 or args.bleed > 16):
        parser.error("--bleed must be in 0..16")

    if args.bulk_zip:
        try:
            args.bulk_zip.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory() as tmp:
                tmp_root = Path(tmp)
                total_files = 0
                with zipfile.ZipFile(args.bulk_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for input_path in args.inputs:
                        (
                            tex,
                            raw_frames,
                            final_frames,
                            _opaque_counts,
                            used_colors,
                            eff_bleed,
                            verify_status,
                            seam_info,
                            uv_analysis,
                            uv_cov,
                        ) = _load_and_verify(input_path, args.verify_palette, args.bleed, args.uv_layout)
                        sub_dir = tmp_root / tex.name
                        generated = write_texture_bundle_files(
                            tex,
                            raw_frames,
                            final_frames,
                            used_colors,
                            eff_bleed,
                            seam_info,
                            uv_analysis,
                            uv_cov,
                            sub_dir,
                            scale=args.scale,
                            columns=args.columns,
                            create_zip=None,
                        )
                        for item in generated:
                            arcname = f"{tex.name}/{item.relative_to(sub_dir).as_posix()}"
                            zf.write(item, arcname=arcname)
                            total_files += 1
                        print(
                            f"Bundled:  {tex.name} ({tex.width}x{tex.height}, mode={tex.mode}, "
                            f"{len(tex.frames)} frame(s), {len(used_colors)} colors, palette={verify_status})"
                        )
                print(f"Bulk ZIP: {args.bulk_zip} ({total_files} files)")
            return 0
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if len(args.inputs) > 1:
        parser.error("multiple input .pxt files require --bulk-zip")

    input_path: Path = args.inputs[0]
    try:
        (
            tex,
            raw_frames,
            final_frames,
            opaque_counts,
            used_colors,
            eff_bleed,
            verify_status,
            seam_info,
            uv_analysis,
            uv_cov,
        ) = _load_and_verify(input_path, args.verify_palette, args.bleed, args.uv_layout)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    durations = [f.duration_ms for f in tex.frames]
    n = len(tex.frames)
    any_explicit_output = any(
        [
            args.output,
            args.raw_output,
            args.preview,
            args.tiled,
            args.offset_preview,
            args.uv_overlay_out,
            args.gif,
            args.preview_gif,
            args.apng,
            args.sheet,
            args.contact,
            args.qa_sheet,
            args.frames_dir,
            args.meta_json,
            args.export_all,
        ]
    )

    try:
        if args.output or not any_explicit_output:
            output_path = args.output or input_path.with_suffix(".png")
            output_path.parent.mkdir(parents=True, exist_ok=True)
            final_frames[0].save(output_path, format="PNG")
            print(f"Rendered: {output_path}")

        if args.raw_output:
            args.raw_output.parent.mkdir(parents=True, exist_ok=True)
            raw_frames[0].save(args.raw_output, format="PNG")
            print(f"Raw PNG:  {args.raw_output}")

        if args.preview:
            args.preview.parent.mkdir(parents=True, exist_ok=True)
            upscaled = final_frames[0].resize(
                (tex.width * args.scale, tex.height * args.scale),
                resample=Image.Resampling.NEAREST,
            )
            upscaled.save(args.preview, format="PNG")
            print(f"Preview:  {args.preview} ({upscaled.width}x{upscaled.height}, {args.scale}x)")

        if args.tiled:
            rx, ry = parse_repeat(args.repeat) if args.repeat else tex.tile
            tiled = tile_image(final_frames[0], rx, ry)
            args.tiled.parent.mkdir(parents=True, exist_ok=True)
            tiled.save(args.tiled, format="PNG")
            print(f"Tiled:    {args.tiled} ({tiled.width}x{tiled.height}, {rx}x{ry})")

        if args.offset_preview:
            dx = tex.width // 2 if tex.mode in {"seamless", "seamless_x"} else 0
            dy = tex.height // 2 if tex.mode in {"seamless", "seamless_y"} else 0
            off = offset_image(final_frames[0], dx, dy)
            args.offset_preview.parent.mkdir(parents=True, exist_ok=True)
            off.save(args.offset_preview, format="PNG")
            print(f"Offset:   {args.offset_preview} (+{dx}, +{dy})")

        if args.uv_overlay_out:
            if uv_analysis is None:
                raise ValueError("--uv-overlay-out requires mode = uv and a valid uv_layout path")
            comp = raw_frames[0].copy()
            ov = render_wireframe_overlay(uv_analysis, comp.size)
            comp.alpha_composite(ov)
            args.uv_overlay_out.parent.mkdir(parents=True, exist_ok=True)
            comp.save(args.uv_overlay_out, format="PNG")
            print(f"UV Over:  {args.uv_overlay_out}")

        if args.gif:
            save_transparent_gif(final_frames, durations, args.gif, loop=tex.loop, scale=1)
            print(f"GIF:      {args.gif} ({tex.width}x{tex.height}, {n} frames)")

        if args.preview_gif:
            save_transparent_gif(final_frames, durations, args.preview_gif, loop=tex.loop, scale=args.scale)
            print(f"PrevGIF:  {args.preview_gif} ({tex.width * args.scale}x{tex.height * args.scale}, {args.scale}x)")

        if args.apng:
            save_apng(final_frames, durations, args.apng, loop=tex.loop)
            print(f"APNG:     {args.apng} ({tex.width}x{tex.height}, {n} frames)")

        sheet_offsets: list[tuple[int, int]] | None = None
        if args.sheet:
            sheet, sheet_offsets = build_frame_sheet(final_frames, columns=args.columns)
            args.sheet.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(args.sheet, format="PNG")
            print(f"Sheet:    {args.sheet} ({sheet.width}x{sheet.height})")

        if args.contact:
            cols = args.columns if args.columns else 4
            contact = build_contact_sheet(tex, final_frames, scale=args.scale, columns=cols)
            args.contact.parent.mkdir(parents=True, exist_ok=True)
            contact.save(args.contact, format="PNG")
            print(f"Contact:  {args.contact} ({contact.width}x{contact.height})")

        if args.qa_sheet:
            qa = build_qa_sheet(
                tex,
                raw_frames[0],
                final_frames[0],
                scale=args.scale,
                uv_analysis=uv_analysis,
                uv_cov=uv_cov,
                eff_bleed=eff_bleed,
            )
            args.qa_sheet.parent.mkdir(parents=True, exist_ok=True)
            qa.save(args.qa_sheet, format="PNG")
            print(f"QA Sheet: {args.qa_sheet} ({qa.width}x{qa.height})")

        frame_names: list[str] = []
        if args.frames_dir:
            args.frames_dir.mkdir(parents=True, exist_ok=True)
            for frame, im in zip(tex.frames, final_frames):
                fname = frame_filename(tex.name, frame.index, n)
                fpath = args.frames_dir / fname
                im.save(fpath, format="PNG")
                frame_names.append(fname)
            print(f"Frames:   {args.frames_dir} ({n} PNG files)")

        if args.meta_json:
            if sheet_offsets is None:
                _, sheet_offsets = build_frame_sheet(final_frames, columns=args.columns)
            if not frame_names:
                frame_names = [frame_filename(tex.name, f.index, n) for f in tex.frames]
            meta = build_metadata(tex, used_colors, sheet_offsets, frame_names, eff_bleed, seam_info, uv_cov)
            args.meta_json.parent.mkdir(parents=True, exist_ok=True)
            args.meta_json.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
            print(f"Metadata: {args.meta_json}")

        if args.export_all:
            bundle_zip = args.export_all / f"{tex.name}_bundle.zip"
            write_texture_bundle_files(
                tex,
                raw_frames,
                final_frames,
                used_colors,
                eff_bleed,
                seam_info,
                uv_analysis,
                uv_cov,
                args.export_all,
                scale=args.scale,
                columns=args.columns,
                create_zip=bundle_zip,
            )
            print(f"Exported: {args.export_all}")
            print(f"Bundle:   {bundle_zip}")
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.term_preview:
        prev_im = final_frames[0]
        if tex.mode == "seamless" and tex.width <= 24 and tex.height <= 24:
            prev_im = tile_image(prev_im, 2, 2)
        elif tex.mode == "seamless_x" and tex.width <= 24 and tex.height <= 24:
            prev_im = tile_image(prev_im, 2, 1)
        elif tex.mode == "seamless_y" and tex.width <= 24 and tex.height <= 24:
            prev_im = tile_image(prev_im, 1, 2)
        print(render_ansi_halfblock(prev_im, max_cols=48))

    print(f"Size:     {tex.width}x{tex.height}")
    print(f"Mode:     {tex.mode}" + (f" (bleed={eff_bleed}px)" if tex.mode == "uv" else f" (tile={tex.tile[0]}x{tex.tile[1]})"))
    if n == 1:
        print(f"Opaque:   {opaque_counts[0]} / {tex.width * tex.height} pixels (raw)")
    else:
        print(f"Frames:   {n} (total {sum(durations)} ms, loop={tex.loop})")
        print(f"Timing:   {durations}")
        print(f"Opaque:   {opaque_counts}")

    if seam_info["applicable"]:
        parts = []
        if seam_info["xRatio"] is not None:
            parts.append(f"X ratio={seam_info['xRatio']:.2f}")
        if seam_info["yRatio"] is not None:
            parts.append(f"Y ratio={seam_info['yRatio']:.2f}")
        status = "OK" if not seam_info["warnings"] else "WARN"
        print(f"Seams:    {status} ({', '.join(parts) if parts else 'n/a'})")
        for w in seam_info["warnings"]:
            print(f"  WARN: {w}")

    if uv_cov is not None:
        print(
            f"UV Cov:   {uv_cov['coveragePct']:.1f}% "
            f"({uv_cov['coveredPixels']}/{uv_cov['islandPixels']} island px, "
            f"{uv_cov['missingPixels']} missing, {uv_cov['outsidePaintedPixels']} outside)"
        )
    elif tex.mode == "uv" and tex.uv_layout:
        print(f"UV Cov:   skipped (layout not found: {tex.uv_layout})")

    print(f"Colors:   {len(used_colors)} ({', '.join(used_colors)})")
    print(f"Palette:  {verify_status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
