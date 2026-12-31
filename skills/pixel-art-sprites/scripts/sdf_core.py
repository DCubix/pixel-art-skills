#!/usr/bin/env python3
"""Generic 3D signed-distance-field renderer for modular 8-direction pixel-art characters.

Character space is (f, r, z) = (forward, right, up) with ground at z = 0.
One unit equals one pixel before the orthographic camera tilt.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

DIRS: dict[str, int] = {
    "S": 90,
    "SE": 45,
    "E": 0,
    "NE": -45,
    "N": -90,
    "NW": -135,
    "W": 180,
    "SW": 135,
}
ELEV: float = math.radians(36)
SE_: float = math.sin(ELEV)
CE_: float = math.cos(ELEV)
DEFAULT_W: int = 28

_raw_light = np.array([-0.55, 0.42, 0.85], dtype=float)
DEFAULT_LIGHT: np.ndarray = _raw_light / np.linalg.norm(_raw_light)


def _hex_to_rgba(hex_color: str) -> list[int]:
    h = hex_color.lstrip("#")
    if len(h) == 6:
        return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255]
    if len(h) == 8:
        return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16)]
    raise ValueError(f"Invalid hex color {hex_color!r}; expected #RRGGBB or #RRGGBBAA")


class Palette:
    """Indexed color palette with 3-tone material ramps (light, middle, dark)."""

    def __init__(
        self,
        hex_colors: dict[str, str],
        ramps: dict[str, tuple[str, str, str]],
        outline_key: str = "K",
    ) -> None:
        if outline_key not in hex_colors:
            raise ValueError(f"outline_key {outline_key!r} is missing from hex_colors")
        for mat, ramp in ramps.items():
            if len(ramp) != 3:
                raise ValueError(f"Material ramp {mat!r} must have exactly 3 colors, got {len(ramp)}")
            for code in ramp:
                if code not in hex_colors:
                    raise ValueError(f"Material ramp {mat!r} references unknown color key {code!r}")

        self.hex_colors = dict(hex_colors)
        self.ramps = dict(ramps)
        self.outline_key = outline_key
        self.codes: list[str | None] = [None] + list(hex_colors.keys())
        self.idx: dict[str, int] = {c: i for i, c in enumerate(hex_colors.keys(), start=1)}
        self.outline_idx: int = self.idx[outline_key]
        self.rgba: np.ndarray = np.array(
            [[0, 0, 0, 0]] + [_hex_to_rgba(h) for h in hex_colors.values()],
            dtype=np.uint8,
        )
        self.ramp_idx: dict[str, np.ndarray] = {
            m: np.array([self.idx[c] for c in r], dtype=np.uint8) for m, r in ramps.items()
        }

    def to_rgba(self, grid: np.ndarray) -> np.ndarray:
        """Convert an integer index grid to an RGBA uint8 array."""
        return self.rgba[grid]


# ---------- math, projection, and pose helpers ----------
def rot(pitch: float = 0.0, yaw: float = 0.0, roll: float = 0.0) -> np.ndarray:
    """Build Y @ P @ R rotation matrix in degrees.

    pitch > 0 raises the nose, yaw > 0 turns to character's right, roll > 0 lowers right side.
    """
    p, y, r = map(math.radians, (pitch, yaw, roll))
    P = np.array([[math.cos(p), 0.0, -math.sin(p)], [0.0, 1.0, 0.0], [math.sin(p), 0.0, math.cos(p)]])
    Y = np.array([[math.cos(y), -math.sin(y), 0.0], [math.sin(y), math.cos(y), 0.0], [0.0, 0.0, 1.0]])
    R = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(r), math.sin(r)], [0.0, -math.sin(r), math.cos(r)]])
    return Y @ P @ R


def project(v, d: str, elev: float = ELEV) -> tuple[float, float]:
    """Project character-space point (f, r, z) to screen offsets (x, y)."""
    a = math.radians(DIRS[d])
    f, r, z = v
    x = f * math.cos(a) - r * math.sin(a)
    y = f * math.sin(a) + r * math.cos(a)
    return float(x), float(y * math.sin(elev) - z * math.cos(elev))


def facing(v, d: str, elev: float = ELEV) -> float:
    """Dot product of character-space direction vector with the camera view vector."""
    a = math.radians(DIRS[d])
    f, r, z = v
    return float((f * math.sin(a) + r * math.cos(a)) * math.cos(elev) + z * math.sin(elev))


def iround(v: float) -> int:
    """Round half up to the nearest integer."""
    return int(math.floor(v + 0.5))


def mix(a, b, t: float):
    """Recursively linearly interpolate dicts, tuples, lists, and scalars."""
    if isinstance(a, dict):
        return {k: mix(a[k], b[k], t) for k in a}
    if isinstance(a, tuple):
        return tuple(x + (y - x) * t for x, y in zip(a, b))
    if isinstance(a, list):
        return [x + (y - x) * t for x, y in zip(a, b)]
    return a + (b - a) * t


def gait(ph: float, stance: float, front: float, back: float, lift: float) -> tuple[float, float]:
    """Compute stride (forward_offset, lift_z) for phase ph in [0, 1)."""
    ph %= 1.0
    if ph < stance:
        return front - (front + back) * ph / stance, 0.0
    t = (ph - stance) / (1.0 - stance)
    return -back + (front + back) * (0.5 - 0.5 * math.cos(math.pi * t)), lift * math.sin(math.pi * t)


def mirror_frame(fr: dict) -> dict:
    """Mirror pose data left-to-right so one-sided actions stay on the camera-facing side."""
    sw = {"l": "r", "r": "l"}
    out = dict(fr)
    if "body" in fr:
        b = fr["body"]
        out["body"] = {
            **b,
            "r": -b.get("r", 0),
            "roll": -b.get("roll", 0),
            "yaw": -b.get("yaw", 0),
        }
    if "tail" in fr:
        t = fr["tail"]
        out["tail"] = (-t[0], *t[1:])
    if "legs" in fr:
        out["legs"] = {
            (k[:-1] + sw[k[-1]] if k and k[-1] in sw else k): (f, -r, z)
            for k, (f, r, z) in fr["legs"].items()
        }
    if "head" in fr:
        pose, off = fr["head"]
        new_pose = pose[:-1] + sw[pose[-1]] if pose[-2:] in ("_l", "_r") else pose
        out["head"] = (new_pose, (off[0], -off[1], off[2]))
    return out


def ik_two_bone(
    target,
    l1: float,
    l2: float,
    bend_dir,
    ankle_offset=(0.0, 0.0, 0.0),
) -> tuple[np.ndarray, np.ndarray]:
    """Solve two-bone inverse kinematics for a leg relative to the hip pivot.

    Returns (knee_pos, ankle_pos).
    """
    ft = np.asarray(target, dtype=float)
    an = ft + np.asarray(ankle_offset, dtype=float)
    L = float(np.linalg.norm(an))
    c = min(L, l1 + l2 - 0.05)
    if c < 1e-9:
        return np.zeros(3, dtype=float), an
    u = an / (L + 1e-9)
    x = (l1 * l1 - l2 * l2 + c * c) / (2.0 * c)
    h = math.sqrt(max(l1 * l1 - x * x, 0.0))
    fw = np.asarray(bend_dir, dtype=float)
    n = fw - (fw @ u) * u
    n /= np.linalg.norm(n) + 1e-9
    kn = u * x * (L / c) + n * h
    return kn, an


# ---------- SDF primitives ----------
def ell(c, radii, R=None, mat: str = "default"):
    """Ellipsoid primitive centered at c with semi-axes radii and rotation matrix R."""
    rot_m = np.eye(3, dtype=float) if R is None else np.asarray(R, dtype=float)
    return ("e", np.asarray(c, dtype=float), np.asarray(radii, dtype=float), rot_m, mat)


def cap(a, b, ra: float, rb: float, mat: str = "default"):
    """Tapered round-cone/capsule primitive from a (radius ra) to b (radius rb)."""
    return ("c", np.asarray(a, dtype=float), np.asarray(b, dtype=float), (float(ra), float(rb)), mat)


def dist(prims: list, p: np.ndarray, k: float) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate SDF primitives joined with smooth union parameter k (hard min if k <= 0)."""
    ds: list[np.ndarray] = []
    for q in prims:
        if q[0] == "e":
            local = (p - q[1]) @ q[3]
            k0 = np.linalg.norm(local / q[2], axis=-1)
            k1 = np.linalg.norm(local / (q[2] ** 2), axis=-1) + 1e-6
            ds.append(k0 * (k0 - 1.0) / k1)
        else:
            ba = q[2] - q[1]
            h = np.clip(((p - q[1]) @ ba) / (ba @ ba + 1e-9), 0.0, 1.0)
            rad = q[3][0] + (q[3][1] - q[3][0]) * h
            ds.append(np.linalg.norm(p - q[1] - h[..., None] * ba, axis=-1) - rad)
    out = ds[0]
    if k > 0.0:
        for e in ds[1:]:
            h = np.clip(0.5 + 0.5 * (out - e) / k, 0.0, 1.0)
            out = out * (1.0 - h) + e * h - k * h * (1.0 - h)
    else:
        for e in ds[1:]:
            out = np.minimum(out, e)
    return out, np.stack(ds)


# ---------- ray tracing, shading, outlines, stamps ----------
def trace(
    prims: list,
    d: str,
    k: float = 2.0,
    shift: tuple[float, float] = (0.0, 0.0),
    w: int = DEFAULT_W,
    elev: float = ELEV,
    light: np.ndarray = DEFAULT_LIGHT,
    steps: int = 48,
    ray_extent: float = 45.0,
):
    """Orthographic sphere trace on a 2w x 2w window centered on the pivot.

    Returns (hit_mask, depth, world_points, normal_dot_light, nearest_prim_index).
    """
    a = math.radians(DIRS[d])
    ca, sa = math.cos(a), math.sin(a)
    se, ce = math.sin(elev), math.cos(elev)
    j, i = np.mgrid[-w:w, -w:w]
    sx, sy = i + 0.5 - shift[0], j + 0.5 - shift[1]

    def to_char(x, y, z):
        return np.stack([x * ca + y * sa, -x * sa + y * ca, z], axis=-1)

    p = to_char(sx, sy * se, -sy * ce).reshape(-1, 3)
    cam = to_char(np.array(0.0), np.array(ce), np.array(se))
    t = np.full(len(p), float(ray_extent), dtype=float)
    hit = np.zeros(len(p), dtype=bool)
    live = np.ones(len(p), dtype=bool)
    for _ in range(steps):
        ix = np.nonzero(live)[0]
        if not len(ix):
            break
        dd, _ = dist(prims, p[ix] + t[ix, None] * cam, k)
        t[ix] -= dd * 0.9
        hit[ix[dd < 0.04]] = True
        live[ix[(dd < 0.04) | (t[ix] < -ray_extent)]] = False
    q = p + t[:, None] * cam
    ndl = np.zeros(len(p), dtype=float)
    near = np.zeros(len(p), dtype=int)
    if hit.any():
        h = q[hit]
        eps = 0.35
        grad = np.stack(
            [dist(prims, h + v, k)[0] - dist(prims, h - v, k)[0] for v in np.eye(3) * eps],
            axis=-1,
        )
        grad /= np.linalg.norm(grad, axis=-1, keepdims=True) + 1e-9
        ndl[hit] = grad @ to_char(*map(np.array, light))
        near[hit] = dist(prims, h, k)[1].argmin(axis=0)
    shape = (2 * w, 2 * w)
    return (
        hit.reshape(shape),
        np.where(hit, t, -99.0).reshape(shape),
        q.reshape(shape + (3,)),
        ndl.reshape(shape),
        near.reshape(shape),
    )


def nb4(mask: np.ndarray) -> np.ndarray:
    """Return boolean mask of pixels adjacent (4-connected) to True entries in mask."""
    out = np.zeros_like(mask, dtype=bool)
    out[1:] |= mask[:-1]
    out[:-1] |= mask[1:]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def despeckle(img: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Replace isolated pixels that match none of their 4 in-mask neighbors."""
    h, w = img.shape
    out = img.copy()
    for y, x in zip(*np.nonzero(mask)):
        neighbors = [
            img[y + dy, x + dx]
            for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0))
            if 0 <= y + dy < h and 0 <= x + dx < w and mask[y + dy, x + dx]
        ]
        if len(neighbors) > 1 and img[y, x] not in neighbors:
            out[y, x] = max(set(neighbors), key=neighbors.count)
    return out


def shade(
    prims: list,
    tr,
    palette: Palette,
    matfn: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None,
    lo: float = 0.02,
    mid: float = 0.30,
    texture_amp: float = 0.07,
) -> np.ndarray:
    """Shade a traced SDF part into 3 flat tones per material, then despeckle."""
    mask, _, q, ndl, near = tr
    if texture_amp:
        tex = (
            texture_amp
            * np.sin(q[..., 0] * 1.3 + q[..., 2] * 0.9)
            * np.sin(q[..., 1] * 1.1 - q[..., 2] * 1.2)
        )
    else:
        tex = 0.0
    tone = np.where(ndl + tex > mid, 0, np.where(ndl + tex > lo, 1, 2))
    mats = np.array([p[-1] for p in prims], dtype=object)[near]
    if matfn is not None:
        mats = matfn(q, mats)
    img = np.zeros(mask.shape, dtype=np.uint8)
    for m in set(mats[mask]):
        sel = mask & (mats == m)
        img[sel] = palette.ramp_idx[m][tone[sel]]
    return despeckle(img, mask)


def _resolve_outline_idx(palette_or_idx: Palette | int) -> int:
    return palette_or_idx.outline_idx if isinstance(palette_or_idx, Palette) else int(palette_or_idx)


def outline(
    img: np.ndarray,
    mask: np.ndarray,
    palette_or_idx: Palette | int,
    open_: np.ndarray | None = None,
) -> np.ndarray:
    """Add a 1 px 4-neighbor outline outside mask, leaving open_ joint edges unoutlined."""
    edge = nb4(mask if open_ is None else mask & ~open_) & ~mask
    if open_ is not None:
        edge &= ~nb4(open_)
    img[edge] = _resolve_outline_idx(palette_or_idx)
    return img


def stamp(
    img: np.ndarray,
    d: str,
    v,
    rows: list[str],
    palette: Palette,
    key_map: dict[str, str],
    flip: bool = False,
    mask: np.ndarray | None = None,
    elev: float = ELEV,
) -> np.ndarray:
    """Stamp a small hand-drawn pixel cluster centered on the projection of v.

    '.' entries are transparent. Raises ValueError if a solid pixel falls outside img.
    """
    if flip:
        rows = [row[::-1] for row in rows]
    x, y = project(v, d, elev=elev)
    h, w = len(rows), len(rows[0])
    img_h, img_w = img.shape
    x0 = iround(x - w / 2.0 + 1e-4) + img_w // 2
    y0 = iround(y - h / 2.0) + img_h // 2
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch == ".":
                continue
            py, px = y0 + j, x0 + i
            if not (0 <= py < img_h and 0 <= px < img_w):
                raise ValueError(f"Stamp pixel ({px}, {py}) outside render window {img_w}x{img_h}")
            if mask is None or mask[py, px]:
                img[py, px] = palette.idx[key_map[ch]]
    return img


def render_on_head(
    prims: list,
    head_trace,
    d: str,
    k: float,
    palette: Palette,
    rim: str | None = None,
    matfn: Callable[[np.ndarray, np.ndarray], np.ndarray] | None = None,
    depth_bias: float = 0.3,
    **trace_kw,
) -> np.ndarray:
    """Render an attachment against head depth so only visible pixels are kept."""
    tr = trace(prims, d, k, **trace_kw)
    vis = tr[0] & (tr[1] > head_trace[1] - depth_bias)
    img = np.where(vis, shade(prims, tr, palette, matfn=matfn), 0).astype(np.uint8)
    if rim is not None:
        img[vis & nb4(head_trace[0] & ~vis)] = palette.idx[rim]
    img[nb4(vis) & ~vis & ~head_trace[0]] = palette.outline_idx
    return img


def clear_joint_outline(
    img: np.ndarray,
    body_img: np.ndarray,
    body_offset: tuple[int, int],
    radius: float,
    palette_or_idx: Palette | int,
) -> np.ndarray:
    """Remove outline pixels where a limb overlaps the body within radius of the joint pivot."""
    bx, by = body_offset
    on_body = np.roll(body_img > 0, (by, bx), axis=(0, 1))
    h, w = img.shape
    j, i = np.mgrid[-(h // 2):h - (h // 2), -(w // 2):w - (w // 2)]
    oidx = _resolve_outline_idx(palette_or_idx)
    img[(img == oidx) & on_body & (np.hypot(i, j) < radius)] = 0
    return img
