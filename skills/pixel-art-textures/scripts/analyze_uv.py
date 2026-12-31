#!/usr/bin/env python3
"""Parse UV layout wireframe images into island metadata, visual guides, wireframe overlays, and starter .pxt templates."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE_RE = re.compile(r"^(\d+)x(\d+)$", re.IGNORECASE)
ISLAND_KEYS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

# High-contrast distinct island preview colors (used on guide cards & starter .pxt placeholders)
ISLAND_COLORS: list[tuple[int, int, int]] = [
    (89, 125, 206),   # cornflower blue
    (210, 125, 44),   # warm orange
    (109, 170, 44),   # leaf green
    (208, 70, 72),    # crimson red
    (109, 194, 202),  # cyan
    (218, 212, 94),   # yellow
    (177, 102, 196),  # violet
    (210, 170, 153),  # peach
    (65, 166, 246),   # sky blue
    (239, 125, 87),   # coral
    (56, 183, 100),   # emerald
    (255, 119, 168),  # pink
    (133, 149, 161),  # cool slate
    (167, 240, 112),  # lime
    (131, 118, 156),  # lavender
    (255, 205, 117),  # amber
]


@dataclass
class IslandInfo:
    id: int
    key: str
    bbox: tuple[int, int, int, int]  # inclusive (x0, y0, x1, y1) in target texels
    size: tuple[int, int]            # (w, h)
    pixel_count: int
    center: tuple[float, float]
    fill_ratio: float
    shape: str                       # rect | tri | strip | poly


@dataclass
class UVAnalysis:
    source_path: Path
    source_size: tuple[int, int]     # original (w, h)
    work_size: tuple[int, int]       # working resolution (w, h)
    target_size: tuple[int, int]     # target texel grid (w, h)
    bg_mode: str                     # "alpha" | "solid:#rrggbb"
    fill_style: str                  # "translucent_fill" | "hollow_wire" | "opaque_faces"
    source_rgba: Image.Image         # source resized to work_size (RGBA)
    work_wire_mask: bytearray        # 1 = wireframe edge at work_size
    work_island_mask: bytearray      # 1 = inside any UV island at work_size
    target_island_map: list[int]     # length tw * th, values 0 = gutter or island.id
    target_island_mask: bytearray    # length tw * th, 1 = covered by an island
    islands: list[IslandInfo]
    coverage_pct: float


def _iter_pixels(im: Image.Image):
    getter = getattr(im, "get_flattened_data", None)
    if getter is not None:
        return getter()
    return im.getdata()


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _rgba_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _sanitize_name(stem: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_").lower()
    return cleaned or "uv_texture"


def parse_target_size(spec: str, src_w: int, src_h: int) -> tuple[int, int]:
    """Parse --size auto or WxH into integer texel dimensions."""
    clean = spec.strip().lower()
    if clean == "auto":
        if max(src_w, src_h) <= 128:
            return (max(1, src_w), max(1, src_h))
        if src_w >= src_h:
            tw = 64
            th = max(8, round(64 * src_h / src_w))
        else:
            th = 64
            tw = max(8, round(64 * src_w / src_h))
        return (tw, th)
    m = SIZE_RE.match(clean)
    if not m:
        raise ValueError(f"Invalid --size {spec!r}; expected 'auto' or WxH (e.g. 64x64)")
    tw, th = int(m.group(1)), int(m.group(2))
    if tw < 4 or th < 4 or tw > 512 or th > 512:
        raise ValueError(f"--size dimensions must be in 4..512, got {tw}x{th}")
    return (tw, th)


def _block_max_downsample_rgba(im: Image.Image, max_side: int = 1024) -> Image.Image:
    """Downsample RGBA > max_side while preserving thin 1px wireframe strokes."""
    sw, sh = im.size
    if max(sw, sh) <= max_side:
        return im
    if sw >= sh:
        ww = max_side
        wh = max(1, round(max_side * sh / sw))
    else:
        wh = max_side
        ww = max(1, round(max_side * sw / sh))

    src_px = list(_iter_pixels(im))
    # Detect alpha usage quickly so we know whether to preserve highest alpha or max contrast
    alpha_bg = sum(1 for p in src_px if p[3] < 12)
    use_alpha = alpha_bg >= len(src_px) * 0.05

    bg_rgb = (255, 255, 255)
    if not use_alpha:
        bg_rgb = _detect_border_bg_rgb(src_px, sw, sh)

    out_px: list[tuple[int, int, int, int]] = [(0, 0, 0, 0)] * (ww * wh)
    for wy in range(wh):
        sy0 = int(math.floor(wy * sh / wh))
        sy1 = max(sy0 + 1, min(sh, int(math.ceil((wy + 1) * sh / wh))))
        for wx in range(ww):
            sx0 = int(math.floor(wx * sw / ww))
            sx1 = max(sx0 + 1, min(sw, int(math.ceil((wx + 1) * sw / ww))))
            best = src_px[sy0 * sw + sx0]
            if use_alpha:
                best_score = best[3]
                for sy in range(sy0, sy1):
                    roff = sy * sw
                    for sx in range(sx0, sx1):
                        p = src_px[roff + sx]
                        if p[3] > best_score:
                            best_score = p[3]
                            best = p
            else:
                best_score = max(
                    abs(best[0] - bg_rgb[0]),
                    abs(best[1] - bg_rgb[1]),
                    abs(best[2] - bg_rgb[2]),
                )
                for sy in range(sy0, sy1):
                    roff = sy * sw
                    for sx in range(sx0, sx1):
                        p = src_px[roff + sx]
                        score = max(
                            abs(p[0] - bg_rgb[0]),
                            abs(p[1] - bg_rgb[1]),
                            abs(p[2] - bg_rgb[2]),
                        )
                        if score > best_score:
                            best_score = score
                            best = p
            out_px[wy * ww + wx] = best

    out = Image.new("RGBA", (ww, wh))
    out.putdata(out_px)
    return out


def _detect_border_bg_rgb(
    pixels: list[tuple[int, int, int, int]],
    w: int,
    h: int,
) -> tuple[int, int, int]:
    border: list[tuple[int, int, int]] = []
    step_x = max(1, w // 256)
    step_y = max(1, h // 256)
    for x in range(0, w, step_x):
        p0 = pixels[x]
        p1 = pixels[(h - 1) * w + x]
        border.append((p0[0], p0[1], p0[2]))
        if h > 1:
            border.append((p1[0], p1[1], p1[2]))
    for y in range(1, h - 1, step_y):
        p0 = pixels[y * w]
        p1 = pixels[y * w + (w - 1)]
        border.append((p0[0], p0[1], p0[2]))
        if w > 1:
            border.append((p1[0], p1[1], p1[2]))
    if not border:
        return (255, 255, 255)
    bins: Counter[tuple[int, int, int]] = Counter((r >> 3, g >> 3, b >> 3) for r, g, b in border)
    dom = bins.most_common(1)[0][0]
    cluster = [rgb for rgb in border if (rgb[0] >> 3, rgb[1] >> 3, rgb[2] >> 3) == dom]
    return (
        round(sum(c[0] for c in cluster) / len(cluster)),
        round(sum(c[1] for c in cluster) / len(cluster)),
        round(sum(c[2] for c in cluster) / len(cluster)),
    )


def _virtual_ring_exterior_bfs(fg_mask: bytearray, w: int, h: int) -> bytearray:
    """4-connected BFS from a 1px virtual ring outside the canvas through non-fg pixels.

    Because exterior flood uses 4-connectivity, 8-connected 1px diagonal wireframe edges
    seal polygons cleanly without leaking inside.
    """
    pw = w + 2
    ph = h + 2
    visited = bytearray(pw * ph)
    q: deque[tuple[int, int]] = deque()
    visited[0] = 1
    q.append((0, 0))

    while q:
        vx, vy = q.popleft()
        for nx, ny in ((vx - 1, vy), (vx + 1, vy), (vx, vy - 1), (vx, vy + 1)):
            if nx < 0 or nx >= pw or ny < 0 or ny >= ph:
                continue
            vidx = ny * pw + nx
            if visited[vidx]:
                continue
            if 1 <= nx <= w and 1 <= ny <= h:
                if fg_mask[(ny - 1) * w + (nx - 1)]:
                    continue
            visited[vidx] = 1
            q.append((nx, ny))

    exterior = bytearray(w * h)
    for y in range(h):
        vrow = (y + 1) * pw + 1
        row = y * w
        for x in range(w):
            exterior[row + x] = visited[vrow + x]
    return exterior


def _extract_edge_mask_from_color(
    pixels: list[tuple[int, int, int, int]],
    island_mask: bytearray,
    w: int,
    h: int,
    threshold: int = 28,
) -> bytearray:
    """Detect outer island boundaries plus sharp internal face-color boundaries."""
    wire = bytearray(w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            idx = row + x
            if not island_mask[idx]:
                continue
            p = pixels[idx]
            is_edge = False
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if nx < 0 or nx >= w or ny < 0 or ny >= h:
                    is_edge = True
                    break
                nidx = ny * w + nx
                if not island_mask[nidx]:
                    is_edge = True
                    break
                np = pixels[nidx]
                if (
                    abs(p[0] - np[0]) >= threshold
                    or abs(p[1] - np[1]) >= threshold
                    or abs(p[2] - np[2]) >= threshold
                    or abs(p[3] - np[3]) >= 40
                ):
                    is_edge = True
                    break
            if is_edge:
                wire[idx] = 1
    return wire


def _label_islands(island_mask: bytearray, w: int, h: int) -> tuple[list[int], list[tuple[int, int, int, int, int, int]]]:
    """Label 4-connected islands in reading order, filtering tiny noise specks."""
    total = w * h
    min_area = max(4, int(total * 0.0002))
    labels = [0] * total
    raw_comps: list[tuple[int, int, int, int, int, int]] = []  # (min_x, min_y, max_x, max_y, area, raw_id)
    next_id = 1
    q: deque[int] = deque()

    for start in range(total):
        if not island_mask[start] or labels[start]:
            continue
        labels[start] = next_id
        q.append(start)
        min_x = w
        min_y = h
        max_x = 0
        max_y = 0
        area = 0
        while q:
            idx = q.popleft()
            x = idx % w
            y = idx // w
            area += 1
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if x > 0:
                ni = idx - 1
                if island_mask[ni] and not labels[ni]:
                    labels[ni] = next_id
                    q.append(ni)
            if x + 1 < w:
                ni = idx + 1
                if island_mask[ni] and not labels[ni]:
                    labels[ni] = next_id
                    q.append(ni)
            if y > 0:
                ni = idx - w
                if island_mask[ni] and not labels[ni]:
                    labels[ni] = next_id
                    q.append(ni)
            if y + 1 < h:
                ni = idx + w
                if island_mask[ni] and not labels[ni]:
                    labels[ni] = next_id
                    q.append(ni)
        raw_comps.append((min_x, min_y, max_x, max_y, area, next_id))
        next_id += 1

    keep = [c for c in raw_comps if c[4] >= min_area]
    if not keep and raw_comps:
        keep = [max(raw_comps, key=lambda c: c[4])]

    band_h = max(1, h // 16)
    keep.sort(key=lambda c: (c[1] // band_h, c[0], c[1]))
    remap = {c[5]: new_i + 1 for new_i, c in enumerate(keep)}

    clean_labels = [remap.get(lbl, 0) for lbl in labels]
    sorted_comps = [
        (c[0], c[1], c[2], c[3], c[4], new_i + 1)
        for new_i, c in enumerate(keep)
    ]
    return clean_labels, sorted_comps


def _infer_shape(w: int, h: int, fill_ratio: float) -> str:
    aspect = max(w / max(1, h), h / max(1, w))
    if fill_ratio >= 0.88:
        return "strip" if aspect >= 3.2 else "rect"
    if 0.36 <= fill_ratio <= 0.64:
        return "tri"
    if aspect >= 3.5 and fill_ratio >= 0.65:
        return "strip"
    return "poly"


def _island_key(island_id: int) -> str:
    idx = island_id - 1
    if 0 <= idx < len(ISLAND_KEYS):
        return ISLAND_KEYS[idx]
    return "+"


def analyze_uv_layout(
    uv_path: Path,
    target_size: tuple[int, int] | None = None,
) -> UVAnalysis:
    """Analyze a UV layout wireframe image (Blender RGBA, hollow wire, Blockbench, or solid BG)."""
    with Image.open(uv_path) as raw:
        src_im = ImageOps.exif_transpose(raw).convert("RGBA")
    src_w, src_h = src_im.size
    if target_size is None:
        tw, th = parse_target_size("auto", src_w, src_h)
    else:
        tw, th = target_size

    work_im = _block_max_downsample_rgba(src_im, max_side=1024)
    ww, wh = work_im.size
    total = ww * wh
    pixels = list(_iter_pixels(work_im))

    transparent_count = sum(1 for p in pixels if p[3] < 12)
    if total > 0 and (transparent_count / total) >= 0.05:
        bg_mode = "alpha"
        fg_mask = bytearray(1 if p[3] >= 12 else 0 for p in pixels)
    else:
        bg_rgb = _detect_border_bg_rgb(pixels, ww, wh)
        bg_mode = f"solid:{_rgba_hex(bg_rgb)}"
        fg_mask = bytearray(
            1
            if max(abs(p[0] - bg_rgb[0]), abs(p[1] - bg_rgb[1]), abs(p[2] - bg_rgb[2])) >= 22
            else 0
            for p in pixels
        )

    exterior = _virtual_ring_exterior_bfs(fg_mask, ww, wh)
    island_mask = bytearray(0 if exterior[i] else 1 for i in range(total))

    fg_count = sum(fg_mask)
    island_count = sum(island_mask)
    # Guard against a full-canvas outer border box trapping the entire empty canvas as one island
    if total > 0 and (island_count / total) > 0.98 and (fg_count / total) < 0.40:
        trimmed_fg = bytearray(fg_mask)
        for y in range(wh):
            for x in range(ww):
                if x < 2 or x >= ww - 2 or y < 2 or y >= wh - 2:
                    trimmed_fg[y * ww + x] = 0
        exterior = _virtual_ring_exterior_bfs(trimmed_fg, ww, wh)
        island_mask = bytearray(0 if exterior[i] else 1 for i in range(total))
        island_count = sum(island_mask)

    # Wireframe extraction
    if bg_mode == "alpha":
        translucent_fg = sum(1 for p in pixels if 12 <= p[3] <= 200)
        opaque_fg = sum(1 for p in pixels if p[3] > 200)
        if fg_count > 0 and (translucent_fg / fg_count) >= 0.05 and opaque_fg > 0:
            fill_style = "translucent_fill"
            wire_mask = bytearray(1 if p[3] > 200 else 0 for p in pixels)
        elif total > 0 and (fg_count / total) < 0.35:
            fill_style = "hollow_wire"
            wire_mask = bytearray(fg_mask)
        else:
            fill_style = "opaque_faces"
            wire_mask = _extract_edge_mask_from_color(pixels, island_mask, ww, wh, threshold=28)
    else:
        if total > 0 and (fg_count / total) < 0.35:
            fill_style = "hollow_wire"
            wire_mask = bytearray(fg_mask)
        else:
            fill_style = "opaque_faces"
            wire_mask = _extract_edge_mask_from_color(pixels, island_mask, ww, wh, threshold=28)

    work_labels, sorted_comps = _label_islands(island_mask, ww, wh)
    clean_island_mask = bytearray(1 if lbl > 0 else 0 for lbl in work_labels)

    # Downsample island labels to target (tw, th) texel grid
    target_map = [0] * (tw * th)
    target_mask = bytearray(tw * th)
    for gy in range(th):
        sy0 = int(math.floor(gy * wh / th))
        sy1 = max(sy0 + 1, min(wh, int(math.ceil((gy + 1) * wh / th))))
        cy = min(wh - 1, (sy0 + sy1 - 1) // 2)
        for gx in range(tw):
            sx0 = int(math.floor(gx * ww / tw))
            sx1 = max(sx0 + 1, min(ww, int(math.ceil((gx + 1) * ww / tw))))
            cx = min(ww - 1, (sx0 + sx1 - 1) // 2)

            votes: Counter[int] = Counter()
            cell_total = 0
            covered = 0
            for sy in range(sy0, sy1):
                roff = sy * ww
                for sx in range(sx0, sx1):
                    cell_total += 1
                    lbl = work_labels[roff + sx]
                    if lbl > 0:
                        covered += 1
                        votes[lbl] += 1

            center_lbl = work_labels[cy * ww + cx]
            if votes and ((covered / max(1, cell_total)) >= 0.25 or center_lbl > 0):
                # Prefer dominant island ID (tie-break to center label if tied)
                best_cnt = votes.most_common(1)[0][1]
                tied = [k for k, v in votes.items() if v == best_cnt]
                chosen = center_lbl if center_lbl in tied else min(tied)
                target_map[gy * tw + gx] = chosen
                target_mask[gy * tw + gx] = 1

    # Ensure every detected work-space island retains at least its centroid texel on coarse grids
    present_ids = set(target_map) - {0}
    for min_x, min_y, max_x, max_y, _, iid in sorted_comps:
        if iid not in present_ids:
            cx = min(tw - 1, max(0, int(((min_x + max_x) / 2.0) * tw / ww)))
            cy = min(th - 1, max(0, int(((min_y + max_y) / 2.0) * th / wh)))
            if target_map[cy * tw + cx] == 0:
                target_map[cy * tw + cx] = iid
                target_mask[cy * tw + cx] = 1

    # Build per-island stats at target resolution
    by_id: dict[int, list[tuple[int, int]]] = {}
    for gy in range(th):
        row = gy * tw
        for gx in range(tw):
            iid = target_map[row + gx]
            if iid > 0:
                by_id.setdefault(iid, []).append((gx, gy))

    islands: list[IslandInfo] = []
    for _, _, _, _, _, old_id in sorted_comps:
        pts = by_id.get(old_id)
        if not pts:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        iw = x1 - x0 + 1
        ih = y1 - y0 + 1
        cnt = len(pts)
        fill = cnt / max(1, iw * ih)
        cx = sum(xs) / cnt
        cy = sum(ys) / cnt
        new_id = len(islands) + 1
        # Keep IDs contiguous if any island dropped
        if new_id != old_id:
            for idx, v in enumerate(target_map):
                if v == old_id:
                    target_map[idx] = -new_id
        islands.append(
            IslandInfo(
                id=new_id,
                key=_island_key(new_id),
                bbox=(x0, y0, x1, y1),
                size=(iw, ih),
                pixel_count=cnt,
                center=(round(cx, 1), round(cy, 1)),
                fill_ratio=round(fill, 3),
                shape=_infer_shape(iw, ih, fill),
            )
        )
    target_map = [-v if v < 0 else v for v in target_map]

    cov_pct = (sum(target_mask) / max(1, tw * th)) * 100.0
    return UVAnalysis(
        source_path=uv_path,
        source_size=(src_w, src_h),
        work_size=(ww, wh),
        target_size=(tw, th),
        bg_mode=bg_mode,
        fill_style=fill_style,
        source_rgba=work_im,
        work_wire_mask=wire_mask,
        work_island_mask=clean_island_mask,
        target_island_map=target_map,
        target_island_mask=target_mask,
        islands=islands,
        coverage_pct=round(cov_pct, 2),
    )


def _wire_mask_to_size(
    work_wire_mask: bytearray,
    work_size: tuple[int, int],
    out_size: tuple[int, int],
) -> bytearray:
    """Block-OR downsample or nearest-upsample wireframe mask so thin lines stay unbroken."""
    ww, wh = work_size
    ow, oh = out_size
    out = bytearray(ow * oh)
    if ow <= ww and oh <= wh:
        for oy in range(oh):
            sy0 = int(math.floor(oy * wh / oh))
            sy1 = max(sy0 + 1, min(wh, int(math.ceil((oy + 1) * wh / oh))))
            orow = oy * ow
            for ox in range(ow):
                sx0 = int(math.floor(ox * ww / ow))
                sx1 = max(sx0 + 1, min(ww, int(math.ceil((ox + 1) * ww / ow))))
                hit = 0
                for sy in range(sy0, sy1):
                    wrow = sy * ww
                    for sx in range(sx0, sx1):
                        if work_wire_mask[wrow + sx]:
                            hit = 1
                            break
                    if hit:
                        break
                out[orow + ox] = hit
    else:
        # Map each source wire pixel into out_size with thin stroke
        for wy in range(wh):
            oy0 = int(math.floor(wy * oh / wh))
            oy1 = min(oh - 1, max(oy0, int(math.floor((wy + 1) * oh / wh)) - 1))
            wrow = wy * ww
            for wx in range(ww):
                if not work_wire_mask[wrow + wx]:
                    continue
                ox0 = int(math.floor(wx * ow / ww))
                ox1 = min(ow - 1, max(ox0, int(math.floor((wx + 1) * ow / ww)) - 1))
                # Draw a crisp 1px line at the center of mapped cell when upscaling
                cy = (oy0 + oy1) // 2
                cx = (ox0 + ox1) // 2
                out[cy * ow + cx] = 1
                if oy1 > oy0 and wx + 1 < ww and work_wire_mask[wrow + wx + 1]:
                    out[cy * ow + ox1] = 1
                if ox1 > ox0 and wy + 1 < wh and work_wire_mask[(wy + 1) * ww + wx]:
                    out[oy1 * ow + cx] = 1
    return out


def render_wireframe_overlay(
    analysis: UVAnalysis,
    out_size: tuple[int, int],
    color: tuple[int, int, int, int] = (0, 245, 255, 235),
    halo: tuple[int, int, int, int] = (16, 20, 28, 170),
) -> Image.Image:
    """Render a transparent wireframe PNG with dark halo for crisp contrast over any texture."""
    ow, oh = out_size
    wire = _wire_mask_to_size(analysis.work_wire_mask, analysis.work_size, out_size)
    pixels: list[tuple[int, int, int, int]] = [(0, 0, 0, 0)] * (ow * oh)

    if halo[3] > 0:
        for y in range(oh):
            row = y * ow
            for x in range(ow):
                if wire[row + x]:
                    continue
                near = False
                if x > 0 and wire[row + x - 1]:
                    near = True
                elif x + 1 < ow and wire[row + x + 1]:
                    near = True
                elif y > 0 and wire[row - ow + x]:
                    near = True
                elif y + 1 < oh and wire[row + ow + x]:
                    near = True
                if near:
                    pixels[row + x] = halo

    for i in range(ow * oh):
        if wire[i]:
            pixels[i] = color

    im = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    im.putdata(pixels)
    return im


def _island_color(island_id: int) -> tuple[int, int, int]:
    return ISLAND_COLORS[(island_id - 1) % len(ISLAND_COLORS)]


def _draw_coord_ticks(
    draw: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    panel_w: int,
    panel_h: int,
    tw: int,
    th: int,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    step_x = 8 if tw <= 64 else (16 if tw <= 128 else 32)
    step_y = 8 if th <= 64 else (16 if th <= 128 else 32)
    tick_color = (148, 163, 184, 255)
    for tx in range(0, tw + 1, step_x):
        px = x0 + round(tx * panel_w / tw)
        draw.line([(px, y0 - 4), (px, y0 - 1)], fill=tick_color)
        if tx < tw:
            draw.text((px + 1, y0 - 15), str(tx), fill=tick_color, font=font)
    for ty in range(0, th + 1, step_y):
        py = y0 + round(ty * panel_h / th)
        draw.line([(x0 - 4, py), (x0 - 1, py)], fill=tick_color)
        if ty < th:
            lbl = str(ty)
            bbox = draw.textbbox((0, 0), lbl, font=font)
            lw = bbox[2] - bbox[0]
            draw.text((x0 - lw - 6, py - 5), lbl, fill=tick_color, font=font)


def render_uv_guide_card(analysis: UVAnalysis, out_path: Path) -> None:
    """Render a side-by-side dark slate UV analysis card with island badges and texel legend."""
    tw, th = analysis.target_size
    panel_base = 304
    scale_x = panel_base / tw
    scale_y = panel_base / th
    fit_scale = min(scale_x, scale_y)
    pw = max(128, round(tw * fit_scale))
    ph = max(128, round(th * fit_scale))

    pad = 20
    tick_l = 28
    tick_t = 22
    header_h = 52
    panel_cap_h = 22
    gap = 28

    font_title = _load_font(15)
    font_sub = _load_font(11)
    font_cap = _load_font(12)
    font_tick = _load_font(9)
    font_badge = _load_font(11)
    font_tbl = _load_font(10)

    max_legend_rows = min(24, len(analysis.islands))
    legend_cols = 2 if len(analysis.islands) > 8 else 1
    legend_rows = math.ceil(max_legend_rows / legend_cols) if max_legend_rows > 0 else 1
    legend_row_h = 18
    extra_note_h = 18 if len(analysis.islands) > max_legend_rows else 0
    legend_h = 28 + legend_rows * legend_row_h + extra_note_h

    canvas_w = pad * 2 + tick_l * 2 + pw * 2 + gap
    canvas_h = pad + header_h + panel_cap_h + tick_t + ph + 18 + legend_h + pad

    card = Image.new("RGBA", (canvas_w, canvas_h), (22, 25, 34, 255))
    draw = ImageDraw.Draw(card)

    # Header
    draw.text(
        (pad, pad),
        f"UV Layout: {analysis.source_path.name} ({analysis.source_size[0]}x{analysis.source_size[1]} -> {tw}x{th})",
        fill=(238, 241, 246, 255),
        font=font_title,
    )
    draw.text(
        (pad, pad + 24),
        f"{len(analysis.islands)} island(s)  |  coverage: {analysis.coverage_pct:.1f}%  |  bg: {analysis.bg_mode}  |  style: {analysis.fill_style}",
        fill=(158, 168, 186, 255),
        font=font_sub,
    )

    lx = pad + tick_l
    rx = lx + pw + gap + tick_l
    cap_y = pad + header_h
    py = cap_y + panel_cap_h + tick_t

    draw.text((lx, cap_y), "Source UV + Islands & Badges", fill=(212, 218, 230, 255), font=font_cap)
    draw.text((rx, cap_y), f"Target Texel Grid ({tw}x{th})", fill=(212, 218, 230, 255), font=font_cap)

    # Subtle dark checker background behind both panels
    for bx in (lx, rx):
        for cy in range(0, ph, 8):
            for cx in range(0, pw, 8):
                c = (38, 42, 54, 255) if ((cx // 8) + (cy // 8)) % 2 == 0 else (30, 34, 44, 255)
                draw.rectangle([bx + cx, py + cy, bx + min(cx + 8, pw) - 1, py + min(cy + 8, ph) - 1], fill=c)

    # Left panel: tinted islands at panel size + wireframe overlay
    left_tint = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    tint_px = []
    for iid in analysis.target_island_map:
        if iid > 0:
            col = _island_color(iid)
            tint_px.append((col[0], col[1], col[2], 125))
        else:
            tint_px.append((0, 0, 0, 0))
    left_tint.putdata(tint_px)
    left_tint_scaled = left_tint.resize((pw, ph), resample=Image.Resampling.NEAREST)
    card.alpha_composite(left_tint_scaled, (lx, py))

    # Overlay source wireframe in crisp cyan with dark halo
    wire_ov = render_wireframe_overlay(analysis, (pw, ph), color=(0, 245, 255, 235), halo=(10, 12, 18, 170))
    card.alpha_composite(wire_ov, (lx, py))

    # Island number badges on left panel
    for isl in analysis.islands:
        bx = lx + round((isl.center[0] + 0.5) * pw / tw)
        by = py + round((isl.center[1] + 0.5) * ph / th)
        lbl = str(isl.id)
        bbox = draw.textbbox((0, 0), lbl, font=font_badge)
        bw = bbox[2] - bbox[0]
        bh = bbox[3] - bbox[1]
        r = max(7, max(bw, bh) // 2 + 4)
        col = _island_color(isl.id)
        draw.ellipse([bx - r, by - r, bx + r, by + r], fill=(16, 20, 28, 225), outline=(col[0], col[1], col[2], 255), width=2)
        draw.text((bx - bw / 2 - bbox[0], by - bh / 2 - bbox[1]), lbl, fill=(248, 250, 252, 255), font=font_badge)

    # Right panel: exact target texel island footprints + texel grid + thin wireframe
    right_im = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    right_px = []
    for iid in analysis.target_island_map:
        if iid > 0:
            col = _island_color(iid)
            right_px.append((col[0], col[1], col[2], 225))
        else:
            right_px.append((0, 0, 0, 0))
    right_im.putdata(right_px)
    right_scaled = right_im.resize((pw, ph), resample=Image.Resampling.NEAREST)
    card.alpha_composite(right_scaled, (rx, py))

    # Texel gridlines (bold every 8 texels)
    step_px = pw / tw
    if step_px >= 3.0:
        for tx in range(tw + 1):
            gx = rx + round(tx * pw / tw)
            col = (255, 255, 255, 78) if tx % 8 == 0 else (255, 255, 255, 24)
            draw.line([(gx, py), (gx, py + ph - 1)], fill=col)
        for ty in range(th + 1):
            gy = py + round(ty * ph / th)
            col = (255, 255, 255, 78) if ty % 8 == 0 else (255, 255, 255, 24)
            draw.line([(rx, gy), (rx + pw - 1, gy)], fill=col)
    else:
        for tx in range(0, tw + 1, 8):
            gx = rx + round(tx * pw / tw)
            draw.line([(gx, py), (gx, py + ph - 1)], fill=(255, 255, 255, 70))
        for ty in range(0, th + 1, 8):
            gy = py + round(ty * ph / th)
            draw.line([(rx, gy), (rx + pw - 1, gy)], fill=(255, 255, 255, 70))

    wire_right = render_wireframe_overlay(analysis, (pw, ph), color=(255, 255, 255, 165), halo=(0, 0, 0, 0))
    card.alpha_composite(wire_right, (rx, py))

    for bx in (lx, rx):
        draw.rectangle([bx - 1, py - 1, bx + pw, py + ph], outline=(100, 116, 139, 255))
        _draw_coord_ticks(draw, bx, py, pw, ph, tw, th, font_tick)

    # Legend table
    ly0 = py + ph + 18
    draw.text((pad, ly0), "Key  #ID   BBox (x0,y0..x1,y1)   Size    Px     Shape", fill=(148, 163, 184, 255), font=font_tbl)
    col_w = (canvas_w - pad * 2) // legend_cols
    if legend_cols == 2:
        draw.text((pad + col_w, ly0), "Key  #ID   BBox (x0,y0..x1,y1)   Size    Px     Shape", fill=(148, 163, 184, 255), font=font_tbl)

    for idx in range(max_legend_rows):
        isl = analysis.islands[idx]
        c_idx = idx // legend_rows
        r_idx = idx % legend_rows
        tx = pad + c_idx * col_w
        ty = ly0 + 18 + r_idx * legend_row_h
        col = _island_color(isl.id)
        draw.rectangle([tx, ty + 2, tx + 11, ty + 13], fill=(col[0], col[1], col[2], 255), outline=(71, 85, 105, 255))
        x0, y0, x1, y1 = isl.bbox
        iw, ih = isl.size
        line = f" {isl.key}   #{isl.id:<3d} ({x0:>2d},{y0:>2d}..{x1:>2d},{y1:>2d})      {iw:>2d}x{ih:<2d}  {isl.pixel_count:>4d}   {isl.shape}"
        draw.text((tx + 14, ty + 2), line, fill=(226, 232, 240, 255), font=font_tbl)

    if len(analysis.islands) > max_legend_rows:
        draw.text(
            (pad, ly0 + 18 + legend_rows * legend_row_h + 2),
            f"... +{len(analysis.islands) - max_legend_rows} more islands (see --json-out or stdout)",
            fill=(148, 163, 184, 255),
            font=font_tbl,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    card.save(out_path, format="PNG")


def build_starter_pxt(analysis: UVAnalysis, pxt_path: Path) -> str:
    """Generate a starter .pxt file with exact island footprints mapped to distinct placeholder keys."""
    tw, th = analysis.target_size
    try:
        rel_uv = analysis.source_path.resolve().as_posix()
    except OSError:
        rel_uv = str(analysis.source_path)

    lines = [
        "[meta]",
        f"name = {_sanitize_name(analysis.source_path.stem)}",
        f"width = {tw}",
        f"height = {th}",
        "mode = uv",
        f"uv_layout = {rel_uv}",
        "bleed = 2",
        "",
        "[palette]",
        ". = transparent",
    ]
    used_keys: set[str] = set()
    for isl in analysis.islands:
        if isl.key in used_keys:
            continue
        used_keys.add(isl.key)
        col = _island_color(isl.id)
        x0, y0, x1, y1 = isl.bbox
        lines.append(f"{isl.key} = {_rgba_hex(col)}  # island #{isl.id} ({x0},{y0}..{x1},{y1} {isl.shape})")

    lines.extend(["", "[grid]"])
    id_to_key = {isl.id: isl.key for isl in analysis.islands}
    for gy in range(th):
        row_chars = []
        roff = gy * tw
        for gx in range(tw):
            iid = analysis.target_island_map[roff + gx]
            row_chars.append(id_to_key[iid] if iid > 0 else ".")
        lines.append("".join(row_chars))

    content = "\n".join(lines) + "\n"
    pxt_path.parent.mkdir(parents=True, exist_ok=True)
    pxt_path.write_text(content, encoding="utf-8")
    return content


def analysis_to_dict(analysis: UVAnalysis) -> dict:
    return {
        "source": str(analysis.source_path),
        "sourceSize": list(analysis.source_size),
        "workSize": list(analysis.work_size),
        "targetSize": list(analysis.target_size),
        "bgMode": analysis.bg_mode,
        "fillStyle": analysis.fill_style,
        "coveragePct": analysis.coverage_pct,
        "islandCount": len(analysis.islands),
        "islands": [
            {
                "id": isl.id,
                "key": isl.key,
                "bbox": list(isl.bbox),
                "size": list(isl.size),
                "pixelCount": isl.pixel_count,
                "center": list(isl.center),
                "fillRatio": isl.fill_ratio,
                "shape": isl.shape,
            }
            for isl in analysis.islands
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze a UV layout wireframe image into island bboxes, guide PNG, wireframe overlay, and starter .pxt."
    )
    parser.add_argument("uv_image", type=Path, help="Input UV layout wireframe image (PNG, JPG, WEBP)")
    parser.add_argument("--size", type=str, default="auto", help="Target texel grid size: 'auto' or WxH (e.g. 64x64)")
    parser.add_argument("--guide-preview", type=Path, default=None, help="Output PNG path for labeled visual UV guide card")
    parser.add_argument("--wireframe-out", type=Path, default=None, help="Output PNG path for transparent wireframe overlay")
    parser.add_argument("--pxt-out", type=Path, default=None, help="Output starter .pxt path with exact island footprints")
    parser.add_argument("--json-out", type=Path, default=None, help="Output JSON path for structured island metadata")
    args = parser.parse_args(argv)

    try:
        if not args.uv_image.is_file():
            raise FileNotFoundError(f"UV layout image not found: {args.uv_image}")
        with Image.open(args.uv_image) as raw:
            sw, sh = ImageOps.exif_transpose(raw).size
        target_size = parse_target_size(args.size, sw, sh)
        analysis = analyze_uv_layout(args.uv_image, target_size=target_size)

        if args.guide_preview is not None:
            render_uv_guide_card(analysis, args.guide_preview)
        if args.wireframe_out is not None:
            ov = render_wireframe_overlay(analysis, analysis.target_size)
            args.wireframe_out.parent.mkdir(parents=True, exist_ok=True)
            ov.save(args.wireframe_out, format="PNG")
        if args.pxt_out is not None:
            build_starter_pxt(analysis, args.pxt_out)
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(analysis_to_dict(analysis), indent=2) + "\n", encoding="utf-8")

        tw, th = analysis.target_size
        print(
            f"# UV: {args.uv_image.name} ({sw}x{sh} -> {tw}x{th}) | "
            f"islands: {len(analysis.islands)} | coverage: {analysis.coverage_pct:.1f}% | "
            f"bg: {analysis.bg_mode} | style: {analysis.fill_style}"
        )
        print("key  #id  bbox (x0,y0..x1,y1)   size    px    fill   shape")
        for isl in analysis.islands:
            x0, y0, x1, y1 = isl.bbox
            iw, ih = isl.size
            print(
                f" {isl.key}   #{isl.id:<2d}  ({x0:>3d},{y0:>3d}..{x1:>3d},{y1:>3d})  "
                f"{iw:>3d}x{ih:<3d} {isl.pixel_count:>5d}  {isl.fill_ratio:>5.2f}  {isl.shape}"
            )
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
