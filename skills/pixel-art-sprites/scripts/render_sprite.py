#!/usr/bin/env python3
"""Render pixel-perfect RGBA PNG sprites, animations, sheets, and ZIP bundles from .spr files."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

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

HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
SECTION_HEADER_RE = re.compile(r"^\[(.+)\]$")


@dataclass
class FrameData:
    index: int
    name: str
    duration_ms: int
    grid: list[str]


@dataclass
class SpriteData:
    name: str
    width: int
    height: int
    palette: dict[str, tuple[int, int, int, int]]
    meta: dict[str, str]
    frames: list[FrameData]
    source_path: Path
    loop: int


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
    return 100


def _trim_outer_blank_lines(lines: list[str]) -> list[str]:
    start = 0
    end = len(lines)
    while start < end and lines[start] == "":
        start += 1
    while end > start and lines[end - 1] == "":
        end -= 1
    return lines[start:end]


def parse_sprite_file(path: Path) -> SpriteData:
    """Parse a single-frame ([grid]) or multi-frame ([frame ...]) .spr file."""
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
    return SpriteData(
        name=name,
        width=expected_width,
        height=expected_height,
        palette=palette,
        meta=meta,
        frames=frames,
        source_path=path,
        loop=loop,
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


def render_sprite(
    sprite: SpriteData,
) -> tuple[list[Image.Image], list[int], list[str]]:
    """Render all frames in a SpriteData object."""
    images: list[Image.Image] = []
    opaque_counts: list[int] = []
    used_colors: set[str] = set()
    for frame in sprite.frames:
        img, count, colors = render_frame(sprite.palette, frame.grid)
        images.append(img)
        opaque_counts.append(count)
        used_colors.update(colors)
    return images, opaque_counts, sorted(used_colors)


def verify_colors_in_palette(used_colors: list[str], palette_name: str) -> list[str]:
    """Return any used non-transparent hex colors missing from the named palette."""
    key = palette_name.lower()
    if key not in NAMED_PALETTES:
        available = ", ".join(sorted(NAMED_PALETTES))
        raise ValueError(f"Unknown palette {palette_name!r}; available: {available}")
    allowed = {c.lower() for c in NAMED_PALETTES[key]}
    return [c for c in used_colors if c.lower() not in allowed]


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

    flat_palette: list[int] = [0, 0, 0]  # index 0 reserved for transparency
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


def build_sprite_sheet(
    rgba_frames: list[Image.Image],
    columns: int | None = None,
) -> tuple[Image.Image, list[tuple[int, int]]]:
    """Assemble frames into a horizontal strip or multi-row RGBA sprite sheet."""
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


def build_contact_sheet(
    sprite: SpriteData,
    rgba_frames: list[Image.Image],
    scale: int = 8,
    columns: int = 4,
) -> Image.Image:
    """Render a scaled nearest-neighbor contact sheet with checkerboard tiles and captions."""
    count = len(rgba_frames)
    cols = max(1, min(columns, count))
    rows = math.ceil(count / cols)
    fw = sprite.width * scale
    fh = sprite.height * scale
    pad = 12
    caption_h = 20
    cell_w = fw
    cell_h = fh + caption_h

    canvas_w = pad + cols * (cell_w + pad)
    canvas_h = pad + rows * (cell_h + pad)
    sheet = Image.new("RGBA", (canvas_w, canvas_h), (244, 244, 245, 255))
    draw = ImageDraw.Draw(sheet)

    chk = max(4, scale)
    c1 = (228, 228, 231, 255)
    c2 = (212, 212, 216, 255)

    for i, (frame_meta, frame_im) in enumerate(zip(sprite.frames, rgba_frames)):
        col = i % cols
        row = i // cols
        x0 = pad + col * (cell_w + pad)
        y0 = pad + row * (cell_h + pad)

        label = f"{frame_meta.index}: {frame_meta.name} ({frame_meta.duration_ms}ms)"
        draw.text((x0 + 2, y0 + 3), label[:36], fill=(24, 24, 27, 255))

        fy = y0 + caption_h
        for cy in range(0, fh, chk):
            for cx in range(0, fw, chk):
                color = c1 if (((cx // chk) + (cy // chk)) % 2 == 0) else c2
                draw.rectangle(
                    [x0 + cx, fy + cy, x0 + min(cx + chk, fw) - 1, fy + min(cy + chk, fh) - 1],
                    fill=color,
                )

        scaled = frame_im.resize((fw, fh), resample=Image.Resampling.NEAREST)
        sheet.paste(scaled, (x0, fy), scaled)
        draw.rectangle([x0, fy, x0 + fw - 1, fy + fh - 1], outline=(161, 161, 170, 255))

    return sheet


def build_qa_sheet(
    sprite: SpriteData,
    frame_im: Image.Image,
    scale: int,
) -> Image.Image:
    """Build a 4-panel QA diagnostic PNG: Color (1x+Nx), Grayscale, Silhouette, H-Flip."""
    fw = sprite.width * scale
    fh = sprite.height * scale
    cols = 2 if fw > 260 else 4
    rows = math.ceil(4 / cols)
    pad = 12
    caption_h = 22
    min_cell_w = max(fw, 140)
    cell_w = min_cell_w
    cell_h = fh + caption_h

    sheet_w = pad + cols * (cell_w + pad)
    sheet_h = pad + rows * (cell_h + pad)
    sheet = Image.new("RGBA", (sheet_w, sheet_h), (244, 244, 245, 255))
    draw = ImageDraw.Draw(sheet)

    chk = max(4, scale // 2) if scale >= 8 else max(4, scale)
    c1 = (228, 228, 231, 255)
    c2 = (204, 204, 210, 255)

    # Rec. 709 perceptual grayscale preserving alpha
    gray_im = Image.new("RGBA", frame_im.size, (0, 0, 0, 0))
    gray_px = []
    sil_px = []
    for r, g, b, a in _iter_pixels(frame_im):
        if a == 0:
            gray_px.append((0, 0, 0, 0))
        else:
            lum = int(round(0.2126 * r + 0.7152 * g + 0.0722 * b))
            gray_px.append((lum, lum, lum, a))
        sil_px.append((20, 20, 24, 255) if a >= 128 else (0, 0, 0, 0))
    gray_im.putdata(gray_px)

    sil_im = Image.new("RGBA", frame_im.size, (0, 0, 0, 0))
    sil_im.putdata(sil_px)

    flip_im = frame_im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    panels = [
        (f"Color (1x+{scale}x)", frame_im, "checker", True),
        ("Grayscale Values", gray_im, "midgray", False),
        ("Silhouette", sil_im, "light", False),
        ("H-Flip", flip_im, "checker", False),
    ]

    for i, (label, panel_im, bg_kind, show_native) in enumerate(panels):
        col = i % cols
        row = i // cols
        x0 = pad + col * (cell_w + pad)
        y0 = pad + row * (cell_h + pad)
        draw.text((x0 + 2, y0 + 4), label, fill=(24, 24, 27, 255))

        fy = y0 + caption_h
        fx = x0 + (cell_w - fw) // 2

        if bg_kind == "checker":
            for cy in range(0, fh, chk):
                for cx in range(0, fw, chk):
                    color = c1 if (((cx // chk) + (cy // chk)) % 2 == 0) else c2
                    draw.rectangle(
                        [fx + cx, fy + cy, fx + min(cx + chk, fw) - 1, fy + min(cy + chk, fh) - 1],
                        fill=color,
                    )
        elif bg_kind == "midgray":
            draw.rectangle([fx, fy, fx + fw - 1, fy + fh - 1], fill=(128, 128, 128, 255))
        else:
            draw.rectangle([fx, fy, fx + fw - 1, fy + fh - 1], fill=(244, 244, 246, 255))

        scaled = panel_im.resize((fw, fh), resample=Image.Resampling.NEAREST)
        sheet.paste(scaled, (fx, fy), scaled)
        draw.rectangle([fx, fy, fx + fw - 1, fy + fh - 1], outline=(161, 161, 170, 255))

        # Native 1x readability stamp tucked cleanly at top-right of panel header
        if show_native and sprite.height <= 48 and sprite.width <= 48:
            nx = x0 + cell_w - sprite.width - 2
            ny = max(y0 + 1, fy - sprite.height - 2) if sprite.height <= caption_h - 2 else fy + 2
            if ny >= fy:
                nx = fx + fw - sprite.width - 2
            draw.rectangle(
                [nx - 1, ny - 1, nx + sprite.width, ny + sprite.height],
                fill=(236, 236, 240, 255),
                outline=(120, 120, 130, 255),
            )
            sheet.paste(panel_im, (nx, ny), panel_im)

    return sheet


def build_metadata(
    sprite: SpriteData,
    used_colors: list[str],
    offsets: list[tuple[int, int]],
    frame_filenames: list[str],
) -> dict:
    """Build structured JSON metadata for static or animated sprites."""
    palette_map: dict[str, str | None] = {}
    for k, rgba in sprite.palette.items():
        if k == " ":
            continue
        palette_map[k] = None if rgba[3] == 0 else rgba_to_hex(rgba)

    frames_meta = []
    for frame, (ox, oy), fname in zip(sprite.frames, offsets, frame_filenames):
        frames_meta.append(
            {
                "index": frame.index,
                "name": frame.name,
                "file": fname,
                "x": ox,
                "y": oy,
                "w": sprite.width,
                "h": sprite.height,
                "duration_ms": frame.duration_ms,
            }
        )

    return {
        "name": sprite.name,
        "size": [sprite.width, sprite.height],
        "palette": {
            "name": sprite.meta.get("palette"),
            "colorsUsed": used_colors,
            "map": palette_map,
        },
        "frameCount": len(sprite.frames),
        "totalDurationMs": sum(f.duration_ms for f in sprite.frames),
        "loop": sprite.loop,
        "frames": frames_meta,
    }


def frame_filename(sprite_name: str, index: int, total: int) -> str:
    digits = max(2, len(str(total)))
    return f"{sprite_name}_{index:0{digits}d}.png"


def write_sprite_bundle_files(
    sprite: SpriteData,
    rgba_frames: list[Image.Image],
    used_colors: list[str],
    out_dir: Path,
    scale: int,
    columns: int | None,
    create_zip: Path | None = None,
) -> list[Path]:
    """Export all rendered artifacts for a sprite into out_dir, optionally zipping them."""
    out_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    durations = [f.duration_ms for f in sprite.frames]
    n = len(sprite.frames)

    if n == 1:
        png_path = out_dir / f"{sprite.name}.png"
        rgba_frames[0].save(png_path, format="PNG")
        generated.append(png_path)

        prev_path = out_dir / f"{sprite.name}_preview.png"
        rgba_frames[0].resize(
            (sprite.width * scale, sprite.height * scale),
            resample=Image.Resampling.NEAREST,
        ).save(prev_path, format="PNG")
        generated.append(prev_path)

        meta = build_metadata(sprite, used_colors, [(0, 0)], [png_path.name])
    else:
        frames_dir = out_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)
        frame_names: list[str] = []
        for frame, im in zip(sprite.frames, rgba_frames):
            fname = frame_filename(sprite.name, frame.index, n)
            fpath = frames_dir / fname
            im.save(fpath, format="PNG")
            generated.append(fpath)
            frame_names.append(f"frames/{fname}")

        sheet, offsets = build_sprite_sheet(rgba_frames, columns=columns)
        sheet_path = out_dir / f"{sprite.name}_sheet.png"
        sheet.save(sheet_path, format="PNG")
        generated.append(sheet_path)

        gif_path = out_dir / f"{sprite.name}.gif"
        save_transparent_gif(rgba_frames, durations, gif_path, loop=sprite.loop, scale=1)
        generated.append(gif_path)

        preview_gif_path = out_dir / f"{sprite.name}_preview.gif"
        save_transparent_gif(rgba_frames, durations, preview_gif_path, loop=sprite.loop, scale=scale)
        generated.append(preview_gif_path)

        apng_path = out_dir / f"{sprite.name}_anim.png"
        save_apng(rgba_frames, durations, apng_path, loop=sprite.loop)
        generated.append(apng_path)

        meta = build_metadata(sprite, used_colors, offsets, frame_names)

    json_path = out_dir / f"{sprite.name}.json"
    json_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    generated.append(json_path)

    spr_copy = out_dir / sprite.source_path.name
    if spr_copy.resolve() != sprite.source_path.resolve():
        spr_copy.write_bytes(sprite.source_path.read_bytes())
        generated.append(spr_copy)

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
        description="Convert plain-text .spr pixel grids/animations into PNG, GIF, APNG, sprite sheets, and ZIP bundles."
    )
    parser.add_argument("inputs", nargs="*", type=Path, help="Input .spr file(s)")
    parser.add_argument("-o", "--output", type=Path, help="Path for native 1x RGBA PNG output (single-sprite mode)")
    parser.add_argument("--preview", type=Path, help="Optional path for nearest-neighbor upscaled preview PNG")
    parser.add_argument("--scale", type=int, default=10, help="Integer nearest-neighbor scale factor (default: 10)")
    parser.add_argument("--columns", type=int, help="Number of columns for sprite sheet / contact sheet layout")
    parser.add_argument("--gif", type=Path, help="Path for native 1x transparent animated GIF output")
    parser.add_argument("--preview-gif", type=Path, help="Path for scaled transparent animated GIF output")
    parser.add_argument("--apng", type=Path, help="Path for lossless RGBA animated PNG output")
    parser.add_argument("--sheet", type=Path, help="Path for RGBA sprite sheet output")
    parser.add_argument("--contact", type=Path, help="Path for scaled nearest-neighbor QA contact sheet PNG")
    parser.add_argument("--qa-sheet", type=Path, help="Path for 4-panel QA diagnostic PNG (Color | Grayscale | Silhouette | H-Flip)")
    parser.add_argument("--frames-dir", type=Path, help="Directory to write individual 1x RGBA frame PNGs")
    parser.add_argument("--meta-json", type=Path, help="Path for structured JSON sprite/animation metadata")
    parser.add_argument("--export-all", type=Path, help="Directory to export all assets plus <name>_bundle.zip")
    parser.add_argument("--bulk-zip", type=Path, help="Bundle one or more .spr files into a single ZIP")
    parser.add_argument("--verify-palette", type=str, help="Verify non-transparent colors against a built-in palette")
    parser.add_argument("--term-preview", action="store_true", help="Print a 24-bit ANSI half-block preview to stdout")
    parser.add_argument("--list-palettes", action="store_true", help="List built-in named palettes and exit")
    return parser


def _load_and_verify(
    input_path: Path,
    verify_palette_arg: str | None,
) -> tuple[SpriteData, list[Image.Image], list[int], list[str], str]:
    sprite = parse_sprite_file(input_path)
    rgba_frames, opaque_counts, used_colors = render_sprite(sprite)
    verify_name = verify_palette_arg or sprite.meta.get("palette")
    verify_status = "skipped"
    if verify_name:
        invalid = verify_colors_in_palette(used_colors, verify_name)
        if invalid:
            raise ValueError(
                f"Palette verification FAILED ({verify_name}) for {input_path}: "
                f"out-of-palette colors: {', '.join(invalid)}"
            )
        verify_status = f"PASS ({verify_name})"
    return sprite, rgba_frames, opaque_counts, used_colors, verify_status


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.list_palettes:
        for name, colors in sorted(NAMED_PALETTES.items()):
            print(f"{name} ({len(colors)} colors): {' '.join(colors)}")
        return 0

    if not args.inputs:
        parser.error("at least one input .spr file is required unless --list-palettes is used")

    if args.scale < 1:
        parser.error("--scale must be an integer >= 1")

    if args.bulk_zip:
        try:
            args.bulk_zip.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory() as tmp:
                tmp_root = Path(tmp)
                total_files = 0
                with zipfile.ZipFile(args.bulk_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for input_path in args.inputs:
                        sprite, rgba_frames, opaque_counts, used_colors, verify_status = _load_and_verify(
                            input_path, args.verify_palette
                        )
                        sub_dir = tmp_root / sprite.name
                        generated = write_sprite_bundle_files(
                            sprite,
                            rgba_frames,
                            used_colors,
                            sub_dir,
                            scale=args.scale,
                            columns=args.columns,
                            create_zip=None,
                        )
                        for item in generated:
                            arcname = f"{sprite.name}/{item.relative_to(sub_dir).as_posix()}"
                            zf.write(item, arcname=arcname)
                            total_files += 1
                        print(
                            f"Bundled:  {sprite.name} ({sprite.width}x{sprite.height}, "
                            f"{len(sprite.frames)} frame(s), {len(used_colors)} colors, "
                            f"palette={verify_status})"
                        )
                print(f"Bulk ZIP: {args.bulk_zip} ({total_files} files)")
            return 0
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if len(args.inputs) > 1:
        parser.error("multiple input .spr files require --bulk-zip")

    input_path: Path = args.inputs[0]
    try:
        sprite, rgba_frames, opaque_counts, used_colors, verify_status = _load_and_verify(
            input_path, args.verify_palette
        )
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    durations = [f.duration_ms for f in sprite.frames]
    n = len(sprite.frames)
    any_explicit_output = any(
        [
            args.output,
            args.preview,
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
            rgba_frames[0].save(output_path, format="PNG")
            print(f"Rendered: {output_path}")

        if args.preview:
            args.preview.parent.mkdir(parents=True, exist_ok=True)
            upscaled = rgba_frames[0].resize(
                (sprite.width * args.scale, sprite.height * args.scale),
                resample=Image.Resampling.NEAREST,
            )
            upscaled.save(args.preview, format="PNG")
            print(f"Preview:  {args.preview} ({upscaled.width}x{upscaled.height}, {args.scale}x)")

        if args.gif:
            save_transparent_gif(rgba_frames, durations, args.gif, loop=sprite.loop, scale=1)
            print(f"GIF:      {args.gif} ({sprite.width}x{sprite.height}, {n} frames)")

        if args.preview_gif:
            save_transparent_gif(
                rgba_frames, durations, args.preview_gif, loop=sprite.loop, scale=args.scale
            )
            print(
                f"PrevGIF:  {args.preview_gif} "
                f"({sprite.width * args.scale}x{sprite.height * args.scale}, {args.scale}x)"
            )

        if args.apng:
            save_apng(rgba_frames, durations, args.apng, loop=sprite.loop)
            print(f"APNG:     {args.apng} ({sprite.width}x{sprite.height}, {n} frames)")

        sheet_offsets: list[tuple[int, int]] | None = None
        if args.sheet:
            sheet, sheet_offsets = build_sprite_sheet(rgba_frames, columns=args.columns)
            args.sheet.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(args.sheet, format="PNG")
            print(f"Sheet:    {args.sheet} ({sheet.width}x{sheet.height})")

        if args.contact:
            cols = args.columns if args.columns else 4
            contact = build_contact_sheet(sprite, rgba_frames, scale=args.scale, columns=cols)
            args.contact.parent.mkdir(parents=True, exist_ok=True)
            contact.save(args.contact, format="PNG")
            print(f"Contact:  {args.contact} ({contact.width}x{contact.height})")

        if args.qa_sheet:
            qa = build_qa_sheet(sprite, rgba_frames[0], scale=args.scale)
            args.qa_sheet.parent.mkdir(parents=True, exist_ok=True)
            qa.save(args.qa_sheet, format="PNG")
            print(f"QA Sheet: {args.qa_sheet} ({qa.width}x{qa.height})")

        frame_names: list[str] = []
        if args.frames_dir:
            args.frames_dir.mkdir(parents=True, exist_ok=True)
            for frame, im in zip(sprite.frames, rgba_frames):
                fname = frame_filename(sprite.name, frame.index, n)
                fpath = args.frames_dir / fname
                im.save(fpath, format="PNG")
                frame_names.append(fname)
            print(f"Frames:   {args.frames_dir} ({n} PNG files)")

        if args.meta_json:
            if sheet_offsets is None:
                _, sheet_offsets = build_sprite_sheet(rgba_frames, columns=args.columns)
            if not frame_names:
                frame_names = [frame_filename(sprite.name, f.index, n) for f in sprite.frames]
            meta = build_metadata(sprite, used_colors, sheet_offsets, frame_names)
            args.meta_json.parent.mkdir(parents=True, exist_ok=True)
            args.meta_json.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
            print(f"Metadata: {args.meta_json}")

        if args.export_all:
            bundle_zip = args.export_all / f"{sprite.name}_bundle.zip"
            write_sprite_bundle_files(
                sprite,
                rgba_frames,
                used_colors,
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
        if n > 1 and sprite.width <= 16:
            shown = rgba_frames[:3]
            gap = 1
            strip_w = sum(f.width for f in shown) + gap * (len(shown) - 1)
            strip = Image.new("RGBA", (strip_w, sprite.height), (0, 0, 0, 0))
            ox = 0
            for f in shown:
                strip.paste(f, (ox, 0), f)
                ox += f.width + gap
            print(render_ansi_halfblock(strip, max_cols=48))
        else:
            print(render_ansi_halfblock(rgba_frames[0], max_cols=48))

    print(f"Size:     {sprite.width}x{sprite.height}")
    if n == 1:
        print(f"Opaque:   {opaque_counts[0]} / {sprite.width * sprite.height} pixels")
    else:
        print(f"Frames:   {n} (total {sum(durations)} ms, loop={sprite.loop})")
        print(f"Timing:   {durations}")
        print(f"Opaque:   {opaque_counts}")
    print(f"Colors:   {len(used_colors)} ({', '.join(used_colors)})")
    print(f"Palette:  {verify_status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
