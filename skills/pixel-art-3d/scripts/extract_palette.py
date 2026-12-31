#!/usr/bin/env python3
"""Extract clean, ramp-sorted pixel art texture palettes and draft guides from reference images."""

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

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from render_texture import NAMED_PALETTES, _iter_pixels, parse_color, rgba_to_hex  # noqa: E402

FORBIDDEN_KEYS = {".", " ", "#", "[", "]", "="}
FALLBACK_KEYS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz1234567890"
GUIDE_SIZE_RE = re.compile(r"^(\d+)x(\d+)$", re.IGNORECASE)

HUE_FAMILY_ORDER = {
    "red": 0,
    "orange": 1,
    "brown": 2,
    "tan": 3,
    "yellow": 4,
    "green": 5,
    "cyan": 6,
    "blue": 7,
    "purple": 8,
    "magenta": 9,
}

ROLE_KEY_POOLS = {
    "dark outline": "KDXx",
    "deep shadow": "DKXx",
    "highlight": "WHIQ",
    "white": "WHIQ",
    "light gray": "SLlI",
    "gray": "SLsl",
    "dark gray": "SDsL",
    "red": "RrEe",
    "orange": "OoAa",
    "brown": "NnTt",
    "tan": "TtNn",
    "yellow": "YyJj",
    "green": "GgFf",
    "cyan": "CcQq",
    "blue": "BbUu",
    "purple": "PpVv",
    "magenta": "MmZz",
}


@dataclass
class Candidate:
    rgb: tuple[int, int, int]
    lab: tuple[float, float, float]
    weight: float
    is_accent: bool = False


@dataclass
class PaletteEntry:
    key: str
    rgb: tuple[int, int, int]
    hex: str
    lab: tuple[float, float, float]
    role: str
    coverage_pct: float
    is_accent: bool = False


# ---------------------------------------------------------------------------
# Oklab color math (Björn Ottosson)
# ---------------------------------------------------------------------------

def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def rgb_to_oklab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r = _srgb_to_linear(rgb[0] / 255.0)
    g = _srgb_to_linear(rgb[1] / 255.0)
    b = _srgb_to_linear(rgb[2] / 255.0)

    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.0873969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b

    l_ = _cbrt(l)
    m_ = _cbrt(m)
    s_ = _cbrt(s)

    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def oklab_to_rgb(lab: tuple[float, float, float]) -> tuple[int, int, int]:
    L, a, b = lab
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b

    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_

    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bl = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s

    return (
        int(round(_linear_to_srgb(r) * 255.0)),
        int(round(_linear_to_srgb(g) * 255.0)),
        int(round(_linear_to_srgb(bl) * 255.0)),
    )


def oklab_dist(c1: tuple[float, float, float], c2: tuple[float, float, float]) -> float:
    dL = c1[0] - c2[0]
    da = c1[1] - c2[1]
    db = c1[2] - c2[2]
    return math.sqrt(dL * dL + da * da + db * db)


def oklab_lch(lab: tuple[float, float, float]) -> tuple[float, float, float]:
    L, a, b = lab
    C = math.sqrt(a * a + b * b)
    H = math.degrees(math.atan2(b, a)) % 360.0
    return (L, C, H)


# ---------------------------------------------------------------------------
# Background detection & flood-fill masking
# ---------------------------------------------------------------------------

def _flood_mask_border(
    pixels: list[tuple[int, int, int, int]],
    w: int,
    h: int,
    fg_mask: bytearray,
    bg_lab: tuple[float, float, float],
    bg_tol: float,
    lab_cache: dict[tuple[int, int, int], tuple[float, float, float]],
) -> tuple[bytearray, int]:
    """Return a copy of fg_mask with border-connected bg pixels cleared."""
    out = bytearray(fg_mask)
    visited = bytearray(w * h)
    q: deque[int] = deque()

    def get_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
        lab = lab_cache.get(rgb)
        if lab is None:
            lab = rgb_to_oklab(rgb)
            lab_cache[rgb] = lab
        return lab

    def try_seed(x: int, y: int) -> None:
        idx = y * w + x
        if visited[idx]:
            return
        px = pixels[idx]
        if px[3] < 128 or oklab_dist(get_lab((px[0], px[1], px[2])), bg_lab) <= bg_tol:
            visited[idx] = 1
            out[idx] = 0
            q.append(idx)

    for x in range(w):
        try_seed(x, 0)
        if h > 1:
            try_seed(x, h - 1)
    for y in range(1, h - 1):
        try_seed(0, y)
        if w > 1:
            try_seed(w - 1, y)

    cleared = 0
    while q:
        idx = q.popleft()
        cleared += 1
        x = idx % w
        y = idx // w
        if x > 0:
            ni = idx - 1
            if not visited[ni]:
                px = pixels[ni]
                if px[3] < 128 or oklab_dist(get_lab((px[0], px[1], px[2])), bg_lab) <= bg_tol:
                    visited[ni] = 1
                    out[ni] = 0
                    q.append(ni)
        if x + 1 < w:
            ni = idx + 1
            if not visited[ni]:
                px = pixels[ni]
                if px[3] < 128 or oklab_dist(get_lab((px[0], px[1], px[2])), bg_lab) <= bg_tol:
                    visited[ni] = 1
                    out[ni] = 0
                    q.append(ni)
        if y > 0:
            ni = idx - w
            if not visited[ni]:
                px = pixels[ni]
                if px[3] < 128 or oklab_dist(get_lab((px[0], px[1], px[2])), bg_lab) <= bg_tol:
                    visited[ni] = 1
                    out[ni] = 0
                    q.append(ni)
        if y + 1 < h:
            ni = idx + w
            if not visited[ni]:
                px = pixels[ni]
                if px[3] < 128 or oklab_dist(get_lab((px[0], px[1], px[2])), bg_lab) <= bg_tol:
                    visited[ni] = 1
                    out[ni] = 0
                    q.append(ni)

    return out, cleared


def detect_and_mask_bg(
    im: Image.Image,
    ignore_bg: str,
    bg_tol: float,
) -> tuple[list[tuple[int, int, int, int]], bytearray, str | None, float]:
    """Return (rgba_pixels, fg_mask, detected_bg_hex_or_none, bg_masked_pct)."""
    w, h = im.size
    total = w * h
    pixels = list(_iter_pixels(im))
    fg_mask = bytearray(1 if px[3] >= 128 else 0 for px in pixels)
    alpha_bg_count = total - sum(fg_mask)
    mode = ignore_bg.strip().lower()

    if mode == "none":
        return pixels, fg_mask, None, (alpha_bg_count / total) * 100.0 if total else 0.0

    lab_cache: dict[tuple[int, int, int], tuple[float, float, float]] = {}

    if mode != "auto":
        rgba_target = parse_color(ignore_bg.strip())
        target_rgb = (rgba_target[0], rgba_target[1], rgba_target[2])
        target_lab = rgb_to_oklab(target_rgb)
        new_mask, cleared = _flood_mask_border(pixels, w, h, fg_mask, target_lab, bg_tol, lab_cache)
        if cleared == 0:
            # Fallback to tight global chroma-key removal when no border pixel matches
            tight = bg_tol * 0.75
            new_mask = bytearray(fg_mask)
            for i, px in enumerate(pixels):
                if new_mask[i]:
                    rgb = (px[0], px[1], px[2])
                    lab = lab_cache.get(rgb)
                    if lab is None:
                        lab = rgb_to_oklab(rgb)
                        lab_cache[rgb] = lab
                    if oklab_dist(lab, target_lab) <= tight:
                        new_mask[i] = 0
                        cleared += 1
        masked = total - sum(new_mask)
        return pixels, new_mask, rgba_to_hex((target_rgb[0], target_rgb[1], target_rgb[2], 255)), (masked / total) * 100.0

    # auto mode: skip border stripping if image already uses alpha transparency (>= 2%)
    if total > 0 and (alpha_bg_count / total) >= 0.02:
        return pixels, fg_mask, "alpha", (alpha_bg_count / total) * 100.0

    border_rgbs: list[tuple[int, int, int]] = []
    step_x = max(1, w // 256)
    step_y = max(1, h // 256)
    for x in range(0, w, step_x):
        p0 = pixels[x]
        p1 = pixels[(h - 1) * w + x]
        if p0[3] >= 128:
            border_rgbs.append((p0[0], p0[1], p0[2]))
        if h > 1 and p1[3] >= 128:
            border_rgbs.append((p1[0], p1[1], p1[2]))
    for y in range(1, h - 1, step_y):
        p0 = pixels[y * w]
        p1 = pixels[y * w + (w - 1)]
        if p0[3] >= 128:
            border_rgbs.append((p0[0], p0[1], p0[2]))
        if w > 1 and p1[3] >= 128:
            border_rgbs.append((p1[0], p1[1], p1[2]))

    if not border_rgbs:
        return pixels, fg_mask, None, 0.0

    bins: Counter[tuple[int, int, int]] = Counter((r >> 3, g >> 3, b >> 3) for r, g, b in border_rgbs)
    dom_bin = bins.most_common(1)[0][0]
    cluster = [rgb for rgb in border_rgbs if (rgb[0] >> 3, rgb[1] >> 3, rgb[2] >> 3) == dom_bin]
    bg_rgb = (
        round(sum(c[0] for c in cluster) / len(cluster)),
        round(sum(c[1] for c in cluster) / len(cluster)),
        round(sum(c[2] for c in cluster) / len(cluster)),
    )
    bg_lab = rgb_to_oklab(bg_rgb)

    matching_border = 0
    for rgb in border_rgbs:
        lab = lab_cache.get(rgb)
        if lab is None:
            lab = rgb_to_oklab(rgb)
            lab_cache[rgb] = lab
        if oklab_dist(lab, bg_lab) <= 0.06:
            matching_border += 1

    if matching_border / len(border_rgbs) < 0.40:
        return pixels, fg_mask, None, (alpha_bg_count / total) * 100.0 if total else 0.0

    new_mask, cleared = _flood_mask_border(pixels, w, h, fg_mask, bg_lab, bg_tol, lab_cache)
    if total > 0 and (cleared / total) > 0.96:
        # Abort so solid color tiles or near-blank swatches aren't completely erased
        return pixels, fg_mask, None, (alpha_bg_count / total) * 100.0

    masked = total - sum(new_mask)
    return pixels, new_mask, rgba_to_hex((bg_rgb[0], bg_rgb[1], bg_rgb[2], 255)), (masked / total) * 100.0


# ---------------------------------------------------------------------------
# Color extraction, accent rescue, dedup & refinement
# ---------------------------------------------------------------------------

def _stride_sample(items: list[tuple[int, int, int]], max_count: int) -> list[tuple[int, int, int]]:
    n = len(items)
    if n <= max_count:
        return items
    step = n / max_count
    return [items[int(i * step)] for i in range(max_count)]


def _try_exact_palette(
    pixels: list[tuple[int, int, int, int]],
    fg_mask: bytearray,
    w: int,
    h: int,
    exact_limit: int,
) -> list[Candidate] | None:
    if max(w, h) > 256:
        return None
    counts: Counter[tuple[int, int, int]] = Counter()
    for i, flag in enumerate(fg_mask):
        if flag:
            px = pixels[i]
            counts[(px[0], px[1], px[2])] += 1
            if len(counts) > exact_limit:
                return None
    if not counts:
        return None
    return [
        Candidate(rgb=rgb, lab=rgb_to_oklab(rgb), weight=float(cnt), is_accent=False)
        for rgb, cnt in counts.most_common()
    ]


def _quantize_candidates(
    sample: list[tuple[int, int, int]],
    k_cand: int,
) -> list[Candidate]:
    n = len(sample)
    side = max(1, math.ceil(math.sqrt(n)))
    padded = sample + [sample[-1]] * (side * side - n)
    flat_im = Image.new("RGB", (side, side))
    flat_im.putdata(padded)
    q_im = flat_im.quantize(colors=k_cand, method=Image.Quantize.MEDIANCUT)
    raw_pal = q_im.getpalette() or []
    counts = q_im.getcolors(maxcolors=max(256, k_cand + 16)) or []
    candidates: list[Candidate] = []
    for cnt, idx in sorted(counts, reverse=True):
        base = idx * 3
        if base + 2 >= len(raw_pal):
            continue
        rgb = (raw_pal[base], raw_pal[base + 1], raw_pal[base + 2])
        candidates.append(Candidate(rgb=rgb, lab=rgb_to_oklab(rgb), weight=float(cnt), is_accent=False))
    return candidates


def _rescue_accents(
    fg_pixels: list[tuple[int, int, int]],
    base_labs: list[tuple[float, float, float]],
    max_accents: int = 3,
) -> list[Candidate]:
    scan = _stride_sample(fg_pixels, 40_000)
    total_scanned = len(scan)
    if total_scanned == 0 or not base_labs:
        return []

    min_bucket_count = max(3, int(total_scanned * 0.0005))
    has_dark_base = any(bl[0] < 0.28 for bl in base_labs)
    has_light_base = any(bl[0] > 0.85 for bl in base_labs)
    buckets: dict[tuple[int, int, int], list[tuple[int, int, int]]] = {}
    lab_cache: dict[tuple[int, int, int], tuple[float, float, float]] = {}

    for rgb in scan:
        lab = lab_cache.get(rgb)
        if lab is None:
            lab = rgb_to_oklab(rgb)
            lab_cache[rgb] = lab
        L, a, b = lab
        C = math.sqrt(a * a + b * b)
        is_vivid = C > 0.10
        is_missing_light = L > 0.88 and not has_light_base
        is_missing_dark = L < 0.15 and not has_dark_base
        if not (is_vivid or is_missing_light or is_missing_dark):
            continue
        min_d = min(oklab_dist(lab, bl) for bl in base_labs)
        if min_d <= 0.115:
            continue
        key = (round(L * 10), round(a * 12), round(b * 12))
        buckets.setdefault(key, []).append(rgb)

    # Merge nearby outlier buckets within Oklab 0.08 so JPEG-softened small accents stay unified
    raw_groups: list[tuple[tuple[float, float, float], list[tuple[int, int, int]]]] = []
    for members in sorted(buckets.values(), key=len, reverse=True):
        m_lab = rgb_to_oklab(
            (
                round(sum(c[0] for c in members) / len(members)),
                round(sum(c[1] for c in members) / len(members)),
                round(sum(c[2] for c in members) / len(members)),
            )
        )
        merged = False
        for gi, (g_lab, g_members) in enumerate(raw_groups):
            if oklab_dist(m_lab, g_lab) <= 0.08:
                g_members.extend(members)
                raw_groups[gi] = (g_lab, g_members)
                merged = True
                break
        if not merged:
            raw_groups.append((m_lab, list(members)))

    qualifying: list[tuple[float, Candidate]] = []
    for _, members in raw_groups:
        if len(members) < min_bucket_count:
            continue
        # Anchor to the median/top-chroma core so JPEG edge pixels don't mute the accent
        scored = []
        for rgb in members:
            lab = lab_cache.get(rgb) or rgb_to_oklab(rgb)
            L, C, _ = oklab_lch(lab)
            punch = C + (0.18 if L > 0.88 else 0.0) + (0.15 if L < 0.15 else 0.0)
            scored.append((punch, rgb, lab))
        scored.sort(key=lambda x: x[0], reverse=True)
        core = scored[: max(1, len(scored) // 3)]
        avg_rgb = (
            round(sum(x[1][0] for x in core) / len(core)),
            round(sum(x[1][1] for x in core) / len(core)),
            round(sum(x[1][2] for x in core) / len(core)),
        )
        avg_lab = rgb_to_oklab(avg_rgb)
        _, avg_C, _ = oklab_lch(avg_lab)
        rank_score = len(members) * (1.0 + 3.0 * avg_C)
        qualifying.append(
            (rank_score, Candidate(rgb=avg_rgb, lab=avg_lab, weight=float(len(members)), is_accent=True))
        )

    qualifying.sort(key=lambda x: x[0], reverse=True)
    chosen: list[Candidate] = []
    for _, cand in qualifying:
        if all(oklab_dist(cand.lab, c.lab) > 0.09 for c in chosen):
            chosen.append(cand)
        if len(chosen) >= max_accents:
            break
    return chosen


def _dedup_candidates(
    candidates: list[Candidate],
    min_dist: float,
) -> list[Candidate]:
    ordered = sorted(
        candidates,
        key=lambda c: (1 if c.is_accent else 0, c.weight),
        reverse=True,
    )
    kept: list[Candidate] = []
    for cand in ordered:
        hit_idx = -1
        hit_dist = 1e9
        for i, k in enumerate(kept):
            d = oklab_dist(cand.lab, k.lab)
            if d < min_dist and d < hit_dist:
                hit_dist = d
                hit_idx = i
        if hit_idx == -1:
            kept.append(Candidate(rgb=cand.rgb, lab=cand.lab, weight=cand.weight, is_accent=cand.is_accent))
        else:
            target = kept[hit_idx]
            if target.is_accent and not cand.is_accent:
                # Never dilute a rescued focal accent with a nearby dull tone
                target.weight += cand.weight
            elif target.is_accent and cand.is_accent:
                if cand.weight > target.weight:
                    target.rgb = cand.rgb
                    target.lab = cand.lab
                target.weight += cand.weight
            else:
                tot = target.weight + cand.weight
                new_lab = (
                    (target.lab[0] * target.weight + cand.lab[0] * cand.weight) / tot,
                    (target.lab[1] * target.weight + cand.lab[1] * cand.weight) / tot,
                    (target.lab[2] * target.weight + cand.lab[2] * cand.weight) / tot,
                )
                target.lab = new_lab
                target.rgb = oklab_to_rgb(new_lab)
                target.weight = tot
    return kept


def _reduce_to_n(candidates: list[Candidate], target_n: int) -> list[Candidate]:
    items = [Candidate(rgb=c.rgb, lab=c.lab, weight=c.weight, is_accent=c.is_accent) for c in candidates]
    while len(items) > target_n:
        best_pair: tuple[int, int] | None = None
        best_dist = 1e9
        # Prefer merging non-accent pairs first
        for require_non_accent in (True, False):
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    if require_non_accent and (items[i].is_accent or items[j].is_accent):
                        continue
                    d = oklab_dist(items[i].lab, items[j].lab)
                    if d < best_dist:
                        best_dist = d
                        best_pair = (i, j)
            if best_pair is not None:
                break
        if best_pair is None:
            break
        i, j = best_pair
        a, b = items[i], items[j]
        if a.is_accent and not b.is_accent:
            a.weight += b.weight
            items.pop(j)
        elif b.is_accent and not a.is_accent:
            b.weight += a.weight
            items.pop(i)
        else:
            tot = a.weight + b.weight
            new_lab = (
                (a.lab[0] * a.weight + b.lab[0] * b.weight) / tot,
                (a.lab[1] * a.weight + b.lab[1] * b.weight) / tot,
                (a.lab[2] * a.weight + b.lab[2] * b.weight) / tot,
            )
            a.lab = new_lab
            a.rgb = oklab_to_rgb(new_lab)
            a.weight = tot
            a.is_accent = a.is_accent or b.is_accent
            items.pop(j)
    return items


def _refine_and_count(
    fg_pixels: list[tuple[int, int, int]],
    selected: list[Candidate],
    passes: int = 3,
) -> list[Candidate]:
    sample = _stride_sample(fg_pixels, 20_000)
    lab_cache: dict[tuple[int, int, int], tuple[float, float, float]] = {}
    sample_labs: list[tuple[float, float, float]] = []
    for rgb in sample:
        lab = lab_cache.get(rgb)
        if lab is None:
            lab = rgb_to_oklab(rgb)
            lab_cache[rgb] = lab
        sample_labs.append(lab)

    items = [Candidate(rgb=c.rgb, lab=c.lab, weight=0.0, is_accent=c.is_accent) for c in selected]
    k = len(items)
    if k == 0 or not sample_labs:
        return items

    for _ in range(passes):
        sums = [[0.0, 0.0, 0.0, 0] for _ in range(k)]
        for lab in sample_labs:
            best_i = 0
            best_d = 1e9
            for i in range(k):
                d = (
                    (lab[0] - items[i].lab[0]) ** 2
                    + (lab[1] - items[i].lab[1]) ** 2
                    + (lab[2] - items[i].lab[2]) ** 2
                )
                if d < best_d:
                    best_d = d
                    best_i = i
            acc = sums[best_i]
            acc[0] += lab[0]
            acc[1] += lab[1]
            acc[2] += lab[2]
            acc[3] += 1

        for i in range(k):
            cnt = sums[i][3]
            items[i].weight = float(cnt)
            if cnt >= 10 and not items[i].is_accent:
                new_lab = (sums[i][0] / cnt, sums[i][1] / cnt, sums[i][2] / cnt)
                items[i].lab = new_lab
                items[i].rgb = oklab_to_rgb(new_lab)

    # Deduplicate any colors that rounded onto the exact same RGB
    unique: list[Candidate] = []
    by_rgb: dict[tuple[int, int, int], Candidate] = {}
    for c in sorted(items, key=lambda x: (1 if x.is_accent else 0, x.weight), reverse=True):
        if c.weight <= 0 and not c.is_accent:
            continue
        prev = by_rgb.get(c.rgb)
        if prev is not None:
            prev.weight += c.weight
            prev.is_accent = prev.is_accent or c.is_accent
        else:
            by_rgb[c.rgb] = c
            unique.append(c)
    return unique


def _ensure_outline(items: list[Candidate], explicit_n: int | None) -> list[Candidate]:
    if not items:
        return items
    darkest = min(items, key=lambda c: c.lab[0])
    if darkest.lab[0] <= 0.24:
        return items
    # Synthesize deep cool hue-shifted outline biased subtly toward darkest source hue
    out_lab = (
        0.14,
        max(-0.08, min(0.08, 0.015 + 0.12 * darkest.lab[1])),
        max(-0.08, min(0.08, -0.03 + 0.12 * darkest.lab[2])),
    )
    outline = Candidate(rgb=oklab_to_rgb(out_lab), lab=out_lab, weight=0.0, is_accent=True)
    result = list(items)
    if explicit_n is not None and len(result) >= explicit_n:
        non_accents = [i for i, c in enumerate(result) if not c.is_accent]
        if non_accents:
            drop_idx = min(non_accents, key=lambda i: result[i].weight)
            result.pop(drop_idx)
        else:
            drop_idx = min(range(len(result)), key=lambda i: result[i].weight)
            result.pop(drop_idx)
    result.append(outline)
    return result


def _snap_to_named(items: list[Candidate], palette_name: str) -> list[Candidate]:
    named_rgbs = []
    for hx in NAMED_PALETTES[palette_name]:
        rgba = parse_color(hx)
        rgb = (rgba[0], rgba[1], rgba[2])
        named_rgbs.append((rgb, rgb_to_oklab(rgb)))

    snapped: dict[tuple[int, int, int], Candidate] = {}
    for c in items:
        best_rgb, best_lab = min(named_rgbs, key=lambda pair: oklab_dist(c.lab, pair[1]))
        prev = snapped.get(best_rgb)
        if prev is not None:
            prev.weight += c.weight
            prev.is_accent = prev.is_accent or c.is_accent
        else:
            snapped[best_rgb] = Candidate(rgb=best_rgb, lab=best_lab, weight=c.weight, is_accent=c.is_accent)
    return list(snapped.values())


# ---------------------------------------------------------------------------
# Ramp classification, sorting & semantic .spr key assignment
# ---------------------------------------------------------------------------

def _classify_color(lab: tuple[float, float, float]) -> tuple[tuple[int, int, float], str]:
    L, C, H = oklab_lch(lab)
    if L < 0.22 and C < 0.08:
        return ((0, 0, L), "dark outline" if L < 0.17 else "deep shadow")
    if C < 0.045:
        if L >= 0.86:
            return ((2, 0, L), "highlight" if L < 0.94 else "white")
        if L >= 0.62:
            return ((2, 0, L), "light gray")
        if L >= 0.38:
            return ((2, 0, L), "gray")
        return ((2, 0, L), "dark gray")

    # Chromatic hue buckets (Oklab hue degrees)
    if H < 38 or H >= 342:
        family = "red"
    elif H < 74:
        family = "brown" if L < 0.54 else "orange"
        if L >= 0.72 and C < 0.10:
            family = "tan"
    elif H < 118:
        family = "yellow"
    elif H < 172:
        family = "green"
    elif H < 228:
        family = "cyan"
    elif H < 285:
        family = "blue"
    elif H < 322:
        family = "purple"
    else:
        family = "magenta"
    return ((1, HUE_FAMILY_ORDER[family], L), family)


def assign_roles_and_keys(candidates: list[Candidate]) -> list[PaletteEntry]:
    total_w = sum(c.weight for c in candidates)
    classified = []
    for c in candidates:
        sort_key, role = _classify_color(c.lab)
        classified.append((sort_key, role, c))
    classified.sort(key=lambda item: item[0])

    used_keys: set[str] = set(FORBIDDEN_KEYS)
    entries: list[PaletteEntry] = []
    for _, role, c in classified:
        pool = ROLE_KEY_POOLS.get(role, "") + FALLBACK_KEYS
        chosen = None
        for ch in pool:
            if ch not in used_keys:
                chosen = ch
                break
        if chosen is None:
            raise ValueError("Ran out of single-character .pxt palette keys")
        used_keys.add(chosen)
        cov = (c.weight / total_w) * 100.0 if total_w > 0 else 0.0
        hx = rgba_to_hex((c.rgb[0], c.rgb[1], c.rgb[2], 255))
        entries.append(
            PaletteEntry(
                key=chosen,
                rgb=c.rgb,
                hex=hx,
                lab=c.lab,
                role=role,
                coverage_pct=round(cov, 2),
                is_accent=c.is_accent,
            )
        )
    return entries


# ---------------------------------------------------------------------------
# Swatch card PNG & proportion draft guide
# ---------------------------------------------------------------------------

def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _draw_checkerboard(draw: ImageDraw.ImageDraw, x0: int, y0: int, size: int, cell: int = 8) -> None:
    c1 = (66, 72, 86, 255)
    c2 = (46, 50, 62, 255)
    for y in range(0, size, cell):
        for x in range(0, size, cell):
            col = c1 if ((x // cell) + (y // cell)) % 2 == 0 else c2
            draw.rectangle([x0 + x, y0 + y, min(x0 + size - 1, x0 + x + cell - 1), min(y0 + size - 1, y0 + y + cell - 1)], fill=col)


def render_swatch_card(
    entries: list[PaletteEntry],
    out_path: Path,
    source_name: str,
    src_size: tuple[int, int],
    bg_label: str | None,
    exact_mode: bool,
    snapped_to: str | None,
) -> None:
    items = [("trans", None)] + [("color", e) for e in entries]
    cols = min(4, max(2, len(items)))
    rows = math.ceil(len(items) / cols)

    pad = 18
    header_h = 52
    cell_w = 186
    cell_h = 66
    gap = 10

    img_w = pad * 2 + cols * cell_w + (cols - 1) * gap
    img_h = pad * 2 + header_h + rows * cell_h + (rows - 1) * gap

    im = Image.new("RGBA", (img_w, img_h), (22, 25, 34, 255))
    draw = ImageDraw.Draw(im)

    font_title = _load_font(15)
    font_sub = _load_font(11)
    font_key = _load_font(18)
    font_hex = _load_font(13)
    font_meta = _load_font(10)

    mode_str = f"snap:{snapped_to}" if snapped_to else ("exact" if exact_mode else "oklab-quant")
    bg_str = bg_label if bg_label else "none"
    draw.text((pad, pad), f"Palette: {source_name} ({src_size[0]}x{src_size[1]})", fill=(238, 241, 246, 255), font=font_title)
    draw.text(
        (pad, pad + 24),
        f"{len(entries)} colors  |  mode: {mode_str}  |  bg masked: {bg_str}",
        fill=(158, 168, 186, 255),
        font=font_sub,
    )

    for idx, (kind, payload) in enumerate(items):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (cell_w + gap)
        y0 = pad + header_h + r * (cell_h + gap)
        draw.rounded_rectangle([x0, y0, x0 + cell_w, y0 + cell_h], radius=6, fill=(32, 36, 48, 255), outline=(52, 58, 74, 255))

        sw_x = x0 + 10
        sw_y = y0 + 11
        sw_s = 44
        if kind == "trans":
            _draw_checkerboard(draw, sw_x, sw_y, sw_s, cell=11)
            draw.rectangle([sw_x, sw_y, sw_x + sw_s - 1, sw_y + sw_s - 1], outline=(90, 98, 118, 255))
            draw.text((sw_x + 18, sw_y + 11), ".", fill=(255, 255, 255, 255), font=font_key)
            draw.text((sw_x + sw_s + 12, y0 + 14), "transparent", fill=(224, 228, 236, 255), font=font_hex)
            draw.text((sw_x + sw_s + 12, y0 + 34), "alpha / space", fill=(144, 154, 174, 255), font=font_meta)
        else:
            e = payload
            assert isinstance(e, PaletteEntry)
            draw.rectangle([sw_x, sw_y, sw_x + sw_s, sw_y + sw_s], fill=(e.rgb[0], e.rgb[1], e.rgb[2], 255), outline=(72, 78, 96, 255))
            key_fill = (16, 16, 22, 255) if e.lab[0] > 0.62 else (246, 248, 252, 255)
            bbox = draw.textbbox((0, 0), e.key, font=font_key)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text((sw_x + (sw_s - tw) / 2 - bbox[0], sw_y + (sw_s - th) / 2 - bbox[1]), e.key, fill=key_fill, font=font_key)
            draw.text((sw_x + sw_s + 12, y0 + 14), e.hex, fill=(238, 241, 246, 255), font=font_hex)
            accent_tag = " *" if e.is_accent else ""
            draw.text((sw_x + sw_s + 12, y0 + 34), f"{e.role}{accent_tag}", fill=(176, 186, 206, 255), font=font_meta)
            draw.text((sw_x + sw_s + 12, y0 + 47), f"{e.coverage_pct:.1f}%", fill=(128, 140, 164, 255), font=font_meta)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG")


def parse_guide_size(spec: str) -> tuple[int, int]:
    m = GUIDE_SIZE_RE.match(spec.strip())
    if not m:
        raise ValueError(f"Invalid --guide size {spec!r}; expected WxH (e.g. 32x32)")
    gw, gh = int(m.group(1)), int(m.group(2))
    if gw < 1 or gh < 1 or gw > 256 or gh > 256:
        raise ValueError(f"--guide dimensions must be in 1..256, got {gw}x{gh}")
    return gw, gh


def build_proportion_guide(
    pixels: list[tuple[int, int, int, int]],
    fg_mask: bytearray,
    src_w: int,
    src_h: int,
    entries: list[PaletteEntry],
    guide_w: int,
    guide_h: int,
    padding: int,
) -> list[str]:
    min_x, min_y = src_w, src_h
    max_x, max_y = -1, -1
    for y in range(src_h):
        row_off = y * src_w
        for x in range(src_w):
            if fg_mask[row_off + x]:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    if max_x < min_x or max_y < min_y:
        raise ValueError("Cannot build --guide: no foreground pixels remain after masking")

    crop_w = max_x - min_x + 1
    crop_h = max_y - min_y + 1
    avail_w = max(1, guide_w - 2 * padding)
    avail_h = max(1, guide_h - 2 * padding)
    scale = min(avail_w / crop_w, avail_h / crop_h)
    fit_w = max(1, min(avail_w, round(crop_w * scale)))
    fit_h = max(1, min(avail_h, round(crop_h * scale)))
    off_x = (guide_w - fit_w) // 2
    off_y = (guide_h - fit_h) // 2

    lab_cache: dict[tuple[int, int, int], tuple[float, float, float]] = {}
    key_cache: dict[tuple[int, int, int], str] = {}

    def nearest_key(rgb: tuple[int, int, int]) -> str:
        k = key_cache.get(rgb)
        if k is not None:
            return k
        lab = lab_cache.get(rgb)
        if lab is None:
            lab = rgb_to_oklab(rgb)
            lab_cache[rgb] = lab
        best = min(entries, key=lambda e: (lab[0] - e.lab[0]) ** 2 + (lab[1] - e.lab[1]) ** 2 + (lab[2] - e.lab[2]) ** 2)
        key_cache[rgb] = best.key
        return best.key

    entry_by_key = {e.key: e for e in entries}
    rows: list[str] = []
    for gy in range(guide_h):
        if gy < off_y or gy >= off_y + fit_h:
            rows.append("." * guide_w)
            continue
        ry = gy - off_y
        sy0 = min_y + int(math.floor(ry * crop_h / fit_h))
        sy1 = min_y + int(math.ceil((ry + 1) * crop_h / fit_h))
        sy1 = max(sy0 + 1, min(max_y + 1, sy1))

        chars: list[str] = []
        for gx in range(guide_w):
            if gx < off_x or gx >= off_x + fit_w:
                chars.append(".")
                continue
            rx = gx - off_x
            sx0 = min_x + int(math.floor(rx * crop_w / fit_w))
            sx1 = min_x + int(math.ceil((rx + 1) * crop_w / fit_w))
            sx1 = max(sx0 + 1, min(max_x + 1, sx1))

            fg_rgbs: list[tuple[int, int, int]] = []
            total_cell = 0
            for sy in range(sy0, sy1):
                row_off = sy * src_w
                for sx in range(sx0, sx1):
                    total_cell += 1
                    idx = row_off + sx
                    if fg_mask[idx]:
                        px = pixels[idx]
                        fg_rgbs.append((px[0], px[1], px[2]))

            if total_cell == 0 or (len(fg_rgbs) / total_cell) < 0.45:
                chars.append(".")
                continue

            votes = Counter(nearest_key(rgb) for rgb in fg_rgbs)
            top_count = votes.most_common(1)[0][1]
            tied = [k for k, cnt in votes.items() if cnt == top_count]
            if len(tied) == 1:
                chars.append(tied[0])
            else:
                labs = [lab_cache[rgb] for rgb in fg_rgbs]
                Ls = sorted(l[0] for l in labs)
                As = sorted(l[1] for l in labs)
                Bs = sorted(l[2] for l in labs)
                mid = len(labs) // 2
                med_lab = (Ls[mid], As[mid], Bs[mid])
                chars.append(min(tied, key=lambda k: oklab_dist(med_lab, entry_by_key[k].lab)))
        rows.append("".join(chars))
    return rows


def render_guide_preview(grid: list[str], entries: list[PaletteEntry], out_path: Path) -> None:
    gh = len(grid)
    gw = len(grid[0]) if gh else 0
    scale = max(1, min(16, round(320 / max(gw, gh))))
    pw, ph = gw * scale, gh * scale
    checker = max(4, scale // 2) if scale >= 8 else 4

    im = Image.new("RGBA", (pw, ph), (28, 30, 38, 255))
    draw = ImageDraw.Draw(im)
    for y in range(0, ph, checker):
        for x in range(0, pw, checker):
            col = (54, 58, 68, 255) if ((x // checker) + (y // checker)) % 2 == 0 else (38, 41, 50, 255)
            draw.rectangle([x, y, min(pw - 1, x + checker - 1), min(ph - 1, y + checker - 1)], fill=col)

    color_map = {e.key: (e.rgb[0], e.rgb[1], e.rgb[2], 255) for e in entries}
    for gy, row in enumerate(grid):
        for gx, ch in enumerate(row):
            col = color_map.get(ch)
            if col is not None:
                draw.rectangle(
                    [gx * scale, gy * scale, (gx + 1) * scale - 1, (gy + 1) * scale - 1],
                    fill=col,
                )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG")


def format_palette_block(entries: list[PaletteEntry]) -> str:
    lines = ["[palette]", ". = transparent"]
    for e in entries:
        accent_note = " accent" if e.is_accent else ""
        lines.append(f"{e.key} = {e.hex}  # {e.role}{accent_note} ({e.coverage_pct:.1f}%)")
    return "\n".join(lines)


def sanitize_name(stem: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_").lower()
    return cleaned or "texture_draft"


# ---------------------------------------------------------------------------
# Main extraction pipeline
# ---------------------------------------------------------------------------

def extract_palette(
    image_path: Path,
    colors_arg: str = "auto",
    max_colors: int = 16,
    ignore_bg: str = "none",
    bg_tol: float = 0.07,
    min_dist: float = 0.055,
    preserve_accents: bool = True,
    ensure_outline: bool = False,
    snap_to: str | None = None,
) -> tuple[list[PaletteEntry], dict]:
    if colors_arg.strip().lower() == "auto":
        explicit_n: int | None = None
        cap = max_colors
        exact_limit = 24
    else:
        explicit_n = int(colors_arg)
        if explicit_n < 2 or explicit_n > 48:
            raise ValueError(f"--colors must be 'auto' or an integer in 2..48, got {explicit_n}")
        cap = explicit_n
        exact_limit = explicit_n

    with Image.open(image_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGBA")

    w, h = im.size
    pixels, fg_mask, bg_label, bg_masked_pct = detect_and_mask_bg(im, ignore_bg, bg_tol)

    exact = _try_exact_palette(pixels, fg_mask, w, h, exact_limit)
    exact_mode = False
    if exact is not None:
        candidates = exact
        exact_mode = True
    else:
        fg_pixels = [(pixels[i][0], pixels[i][1], pixels[i][2]) for i, flag in enumerate(fg_mask) if flag]
        if not fg_pixels:
            raise ValueError("No foreground pixels remain after background masking; try --ignore-bg none")
        sample = _stride_sample(fg_pixels, 20_000)
        k_cand = min(64, max(cap * 3, 28))
        raw_cands = _quantize_candidates(sample, k_cand)

        accents: list[Candidate] = []
        if preserve_accents:
            base_labs = [c.lab for c in raw_cands[: min(cap, len(raw_cands))]]
            accents = _rescue_accents(fg_pixels, base_labs, max_accents=3)

        combined = accents + raw_cands
        deduped = _dedup_candidates(combined, min_dist)

        if explicit_n is not None:
            # Relax min_dist if aggressive dedup left fewer colors than requested
            trial_dist = min_dist
            while len(deduped) < explicit_n and len(combined) >= explicit_n and trial_dist > 0.025:
                trial_dist = max(0.025, trial_dist - 0.01)
                deduped = _dedup_candidates(combined, trial_dist)
            selected = _reduce_to_n(deduped, explicit_n) if len(deduped) > explicit_n else deduped
        else:
            total_w = sum(c.weight for c in deduped)
            deduped.sort(key=lambda c: (1 if c.is_accent else 0, c.weight), reverse=True)
            selected = [
                c
                for c in deduped
                if c.is_accent or (total_w > 0 and (c.weight / total_w) >= 0.005)
            ]
            if len(selected) < min(6, len(deduped)):
                selected = deduped[: min(6, len(deduped))]
            if len(selected) > max_colors:
                selected = _reduce_to_n(selected, max_colors)

        candidates = _refine_and_count(fg_pixels, selected, passes=3)

    if ensure_outline:
        candidates = _ensure_outline(candidates, explicit_n)

    if snap_to is not None:
        candidates = _snap_to_named(candidates, snap_to)

    entries = assign_roles_and_keys(candidates)
    meta = {
        "source": str(image_path),
        "source_size": [w, h],
        "bg_hex": bg_label,
        "bg_masked_pct": round(bg_masked_pct, 2),
        "exact_mode": exact_mode,
        "snapped_to": snap_to,
        "colors": [
            {
                "key": e.key,
                "hex": e.hex,
                "role": e.role,
                "oklab": [round(e.lab[0], 4), round(e.lab[1], 4), round(e.lab[2], 4)],
                "coverage_pct": e.coverage_pct,
                "is_accent": e.is_accent,
            }
            for e in entries
        ],
    }
    return entries, meta, pixels, fg_mask, (w, h)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract clean pixel-art palettes and optional proportion draft guides from reference images."
    )
    parser.add_argument("image", type=Path, help="Input reference image (PNG, JPG, WEBP, GIF, BMP)")
    parser.add_argument("--colors", type=str, default="auto", help="'auto' or integer count (2..48)")
    parser.add_argument("--max-colors", type=int, default=16, help="Cap for --colors auto in non-exact mode")
    parser.add_argument("--ignore-bg", type=str, default="none", help="'none' (default for textures), 'auto', or '#RRGGBB'")
    parser.add_argument("--bg-tol", type=float, default=0.07, help="Oklab tolerance for background flood-fill")
    parser.add_argument("--min-dist", type=float, default=0.055, help="Minimum Oklab distance for deduplication")
    parser.add_argument(
        "--preserve-accents",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Preserve small high-chroma or extreme-lightness focal accents",
    )
    parser.add_argument(
        "--ensure-outline",
        action="store_true",
        help="Synthesize a dark hue-shifted outline if darkest color has Oklab L > 0.24",
    )
    parser.add_argument(
        "--snap-to",
        choices=sorted(NAMED_PALETTES.keys()),
        default=None,
        help="Perceptually snap extracted colors to a built-in palette",
    )
    parser.add_argument("--swatch-out", type=Path, default=None, help="Output PNG path for labeled swatch card")
    parser.add_argument("--guide", type=str, default=None, help="Draft proportion guide size WxH (e.g. 32x32)")
    parser.add_argument("--padding", type=int, default=0, help="Transparent margin in pixels for --guide (default: 0 for textures)")
    parser.add_argument("--guide-preview", type=Path, default=None, help="Output PNG preview of --guide draft")
    parser.add_argument("--pxt-out", "--spr-out", dest="pxt_out", type=Path, default=None, help="Output .pxt file ([meta], [palette], optional [grid])")
    parser.add_argument("--json-out", type=Path, default=None, help="Output JSON metadata path")
    args = parser.parse_args(argv)

    try:
        if not args.image.is_file():
            raise FileNotFoundError(f"Image not found: {args.image}")
        entries, meta, pixels, fg_mask, (w, h) = extract_palette(
            image_path=args.image,
            colors_arg=args.colors,
            max_colors=args.max_colors,
            ignore_bg=args.ignore_bg,
            bg_tol=args.bg_tol,
            min_dist=args.min_dist,
            preserve_accents=args.preserve_accents,
            ensure_outline=args.ensure_outline,
            snap_to=args.snap_to,
        )

        guide_grid: list[str] | None = None
        guide_dims: tuple[int, int] | None = None
        if args.guide is not None:
            guide_dims = parse_guide_size(args.guide)
            guide_grid = build_proportion_guide(
                pixels, fg_mask, w, h, entries, guide_dims[0], guide_dims[1], max(0, args.padding)
            )
            if args.guide_preview is not None:
                render_guide_preview(guide_grid, entries, args.guide_preview)
        elif args.guide_preview is not None:
            raise ValueError("--guide-preview requires --guide WxH")

        if args.swatch_out is not None:
            render_swatch_card(
                entries,
                args.swatch_out,
                source_name=args.image.name,
                src_size=(w, h),
                bg_label=meta["bg_hex"],
                exact_mode=meta["exact_mode"],
                snapped_to=args.snap_to,
            )

        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

        pal_block = format_palette_block(entries)
        if args.pxt_out is not None:
            args.pxt_out.parent.mkdir(parents=True, exist_ok=True)
            gw, gh = guide_dims if guide_dims is not None else (32, 32)
            pxt_lines = [
                "[meta]",
                f"name = {sanitize_name(args.image.stem)}",
                f"width = {gw}",
                f"height = {gh}",
                "mode = seamless",
            ]
            if args.snap_to is not None:
                pxt_lines.append(f"palette = {args.snap_to}")
            pxt_lines.extend(["", pal_block])
            if guide_grid is not None:
                pxt_lines.extend(["", "[grid]"])
                pxt_lines.extend(guide_grid)
            args.pxt_out.write_text("\n".join(pxt_lines) + "\n", encoding="utf-8")

        mode_label = f"snap:{args.snap_to}" if args.snap_to else ("exact" if meta["exact_mode"] else "oklab-quant")
        print(f"# source: {args.image.name} ({w}x{h}) | mode: {mode_label} | colors: {len(entries)} | bg: {meta['bg_hex'] or 'none'} ({meta['bg_masked_pct']:.1f}%)")
        print(pal_block)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
