#!/usr/bin/env python3
"""Generic analytic isometric 2:1 tile renderer using flat-shaded boxes, balls, and cones.

Tile space: x goes bottom-right, y goes bottom-left (0..32 spans one tile), z goes up in pixels.
Projection: screen_x = 32 + x - y, screen_y = 32 + (x + y) / 2 - z. View ray is (1, 1, 1).
"""

from __future__ import annotations

import numpy as np
from PIL import Image

_raw_light = np.array([-0.09, 0.63, 0.77], dtype=float)
DEFAULT_LIGHT: np.ndarray = _raw_light / np.linalg.norm(_raw_light)


def rgb(hex_color: str) -> list[int]:
    """Parse a #RRGGBB hex color into an [r, g, b] integer list."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        raise ValueError(f"Expected #RRGGBB color, got {hex_color!r}")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


class IsoPalette:
    """Material ramp table for isometric tiles: (light, middle, dark, line) per material."""

    def __init__(
        self,
        materials: dict[str, tuple[str, str, str, str]],
        outline_hex: str = "#150e0d",
    ) -> None:
        for name, ramp in materials.items():
            if len(ramp) != 4:
                raise ValueError(f"Material {name!r} must have 4 hex colors (light, mid, dark, line)")
        self.materials = dict(materials)
        self.outline_hex = outline_hex
        self.outline_rgb: np.ndarray = np.array(rgb(outline_hex), dtype=np.uint8)
        self.outline_idx: int = 1
        self.lut: np.ndarray = np.array(
            [[0, 0, 0]] + [rgb(outline_hex)] + [rgb(c) for ramp in materials.values() for c in ramp],
            dtype=np.uint8,
        )
        self.code: dict[str, int] = {m: 2 + 4 * i for i, m in enumerate(materials.keys())}

    def to_image(self, grid: np.ndarray) -> Image.Image:
        """Convert an indexed tile array into an RGBA PIL Image (alpha strictly 0 or 255)."""
        alpha = np.where(grid > 0, 255, 0).astype(np.uint8)
        return Image.fromarray(np.dstack([self.lut[grid], alpha]))


# ---------- shapes ----------
def box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, mat: str, tex=None):
    """Axis-aligned box primitive with optional tile-space texture callback."""
    return ("box", (x0, y0, z0), (x1, y1, z1), mat, tex)


def ball(x: float, y: float, z: float, r: float, rz: float, mat: str, ry: float | None = None):
    """Axis-aligned ellipsoid primitive."""
    return ("ball", (x, y, z), (r, r if ry is None else ry, rz), mat, None)


def cone(x: float, y: float, z0: float, z1: float, r0: float, r1: float, mat: str, tex=None):
    """Vertical truncated cone (or cylinder when r0 == r1) with optional texture callback."""
    return ("cone", (x, y, z0), (r0, r1, z1), mat, tex)


def swap(shapes: list) -> list:
    """Mirror right-wall (_r) shapes into left-wall (_l) shapes by swapping x and y."""
    def _sw(v):
        return (v[1], v[0], v[2])

    out = []
    for kind, a, b, mat, tex in shapes:
        swapped_tex = (
            (lambda p, f, t=tex: t(p[..., [1, 0, 2]], np.where(f < 2, 1 - f, f)))
            if tex is not None
            else None
        )
        out.append((kind, _sw(a), b if kind == "cone" else _sw(b), mat, swapped_tex))
    return out


# ---------- analytic ray casting ----------
def nb4(mask: np.ndarray) -> np.ndarray:
    """Return boolean mask of pixels adjacent (4-connected) to True entries in mask."""
    out = np.zeros_like(mask, dtype=bool)
    out[1:] |= mask[:-1]
    out[:-1] |= mask[1:]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def hit(shape, o: np.ndarray, light: np.ndarray = DEFAULT_LIGHT):
    """Intersect ray o + t * (1, 1, 1) with shape.

    Returns (t, face, tone) where face is 0 (+x), 1 (+y), 2 (top) and tone is 0/1/2.
    """
    kind, a, b, *_ = shape
    if kind == "box":
        t1 = np.array(b, dtype=float) - o
        t0 = np.array(a, dtype=float) - o
        t = t1.min(axis=-1)
        face = t1.argmin(axis=-1)
        return np.where(t > t0.max(axis=-1) + 1e-9, t, -np.inf), face, 2 - face
    if kind == "ball":
        rad = np.array(b, dtype=float)
        q = (o - np.array(a, dtype=float)) / rad
        inv_r = 1.0 / rad
        A = (inv_r * inv_r).sum()
        B = (q * inv_r).sum(axis=-1)
        C = (q * q).sum(axis=-1) - 1.0
        D = B * B - A * C
        t = np.where(D > 0, (-B + np.sqrt(np.maximum(D, 0.0))) / A, -np.inf)
        n = (q + np.where(D > 0, t, 0.0)[..., None] * inv_r) * inv_r
    else:
        (cx, cy, z0), (r0, r1, z1) = a, b
        k = (r1 - r0) / (z1 - z0)
        X = o[..., 0] - cx
        Y = o[..., 1] - cy
        c = r0 - k * z0
        A = 2.0 - k * k
        B = X + Y - k * c
        C = X * X + Y * Y - c * c
        D = B * B - A * C
        t = (-B + np.sqrt(np.maximum(D, 0.0))) / A
        t = np.where((D > 0) & (t > z0) & (t < z1), t, -np.inf)
        f = np.where(np.isfinite(t), t, 0.0)
        n = np.stack([X + f, Y + f, np.full_like(X, -k * r0)], axis=-1)
        cap = (X + z1) ** 2 + (Y + z1) ** 2 < r1 * r1
        t = np.where(cap, z1, t)
        n[cap] = (0.0, 0.0, 1.0)
    n = n / np.array([1.414, 1.414, 1.155])
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-9
    ndl = n @ light
    return t, np.where(n[..., 2] > 0.9, 2, 1), np.where(ndl > 0.72, 0, np.where(ndl > 0.22, 1, 2))


def draw(
    shapes: list,
    palette: IsoPalette,
    outline: str | None = "K",
    joins: tuple[tuple[int, int], ...] | list[tuple[int, int]] = (),
    cell: int = 64,
    pad: int = 16,
    light: np.ndarray = DEFAULT_LIGHT,
    crease_threshold: float = 3.2,
) -> tuple[np.ndarray, int]:
    """Render isometric shapes into a (cell, cell) palette-index array.

    outline: 'K' (global outline), a material name (uses its line color), or None.
    joins: screen offsets (dx, dy) of neighbor tiles where the outer outline is omitted.
    Returns (grid, lost_pixel_count_in_pad_margin).
    """
    n = cell + 2 * pad
    j, i = np.mgrid[:n, :n]
    half = cell / 2.0
    u = i + 0.5 - pad - half
    v = j + 0.5 - pad - half
    o = np.stack([v + u / 2.0, v - u / 2.0, np.zeros_like(u)], axis=-1)
    best = np.full((n, n), -np.inf)
    img = np.zeros((n, n), dtype=int)
    pid = np.full((n, n), -1, dtype=int)
    line = np.zeros((n, n), dtype=int)
    code = palette.code
    for idx, shape in enumerate(shapes):
        t, face, tone = hit(shape, o, light=light)
        win = t > best + 1e-6
        p = o + np.where(np.isfinite(t), t, 0.0)[..., None]
        base_code = code[shape[3]]
        col = base_code + np.clip(tone, 0, 3)
        tex = shape[4]
        if tex is not None:
            for sel, val in tex(p, face):
                if isinstance(val, int):
                    col = np.where(sel, base_code + np.clip(tone + val, 0, 3), col)
                else:
                    col = np.where(sel, code[val[0]] + np.clip(tone + val[1], 0, 3), col)
        best = np.where(win, t, best)
        img = np.where(win, col, img)
        pid = np.where(win, idx, pid)
        line = np.where(win, base_code + 3, line)
    mask = pid >= 0
    crease = np.zeros_like(mask)
    for ax in (0, 1):
        for sh in (1, -1):
            q = np.roll(best, sh, ax)
            crease |= (
                mask
                & np.isfinite(q)
                & (q - np.where(mask, best, 0.0) > crease_threshold)
                & (np.roll(pid, sh, ax) != pid)
            )
    img = np.where(crease, line, img)
    if outline:
        edge = nb4(mask) & ~mask
        for dx, dy in joins:
            edge &= ~np.roll(mask, (dy, dx), axis=(0, 1))
        img[edge] = palette.outline_idx if outline == "K" else code[outline] + 3
    if pad > 0:
        inner = img[pad:-pad, pad:-pad]
    else:
        inner = img
    lost = int((img > 0).sum() - (inner > 0).sum())
    return inner, lost


# ---------- layout helpers and tiling self-tests ----------
def carpet_tiles(name: str, cells: set[tuple[int, int]]) -> dict[tuple[int, int], str]:
    """Resolve 4-neighbor auto-tiling carpet names (row-1=1, col+1=2, row+1=4, col-1=8)."""
    return {
        (c, r): f"{name}_{((c, r - 1) in cells) + 2 * ((c + 1, r) in cells) + 4 * ((c, r + 1) in cells) + 8 * ((c - 1, r) in cells):02d}"
        for c, r in cells
    }


def collision_poly(x0: float, y0: float, x1: float, y1: float, tile_height: float = 32.0) -> list[float]:
    """Convert a tile-space rectangle to a screen-space diamond collision polygon."""
    half_h = tile_height / 2.0
    return [
        v
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        for v in (x - y, (x + y) / 2.0 - half_h)
    ]


def check_floor_tiling(tile_grid: np.ndarray, cell: int = 64) -> None:
    """Assert a 3x3 isometric floor patch covers its interior exactly once with zero gaps."""
    step_x = cell // 2
    step_y = cell // 4
    canvas = np.zeros((160, 224), dtype=int)
    for c in range(3):
        for r in range(3):
            x = 80 + (c - r) * step_x
            y = (c + r) * step_y
            canvas[y:y + cell, x:x + cell] += tile_grid > 0
    if canvas.max() != 1 or not (canvas[48:80, 100:124] == 1).all():
        raise AssertionError("floor tiles leave gaps or overlap")


def check_wall_join(
    low_img: Image.Image,
    high_img: Image.Image,
    outline_rgb: np.ndarray | tuple[int, int, int],
    level: int = 28,
) -> None:
    """Assert consecutive low+high wall modules join without a vertical outline seam."""
    w = Image.new("RGBA", (160, 160))
    for c in range(3):
        w.alpha_composite(low_img, (c * 32, 40 + c * 16))
        w.alpha_composite(high_img, (c * 32, 40 + c * 16 - level))
    arr = np.array(w)
    target = np.asarray(outline_rgb, dtype=np.uint8)
    outline_mask = (arr[..., :3] == target).all(axis=-1) & (arr[..., 3] > 0)
    if outline_mask[:, 40:110].sum(axis=0).max() > 2:
        raise AssertionError("outline between wall modules")


def check_carpet_tiling(tiles_by_name: dict[str, np.ndarray], name: str, cell: int = 64) -> None:
    """Assert a 3x3 auto-tiled carpet patch joins with zero gaps and zero overlaps."""
    step_x = cell // 2
    step_y = cell // 4
    canvas = np.zeros((160, 224), dtype=int)
    cells = {(c, r) for c in range(3) for r in range(3)}
    for (c, r), tile_name in carpet_tiles(name, cells).items():
        x = 80 + (c - r) * step_x
        y = (c + r) * step_y
        canvas[y:y + cell, x:x + cell] += tiles_by_name[tile_name] > 0
    if canvas.max() != 1 or not (canvas[50:110, 100:124] == 1).all():
        raise AssertionError(f"carpet tiles for {name!r} do not join cleanly")
