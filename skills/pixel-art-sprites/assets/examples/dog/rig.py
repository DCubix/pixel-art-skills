#!/usr/bin/env python3
"""Modular dog rig data: colors, anchors, part shapes, stamps, and effects.

Uses the generic renderer in scripts/sdf_core.py.
"""

from __future__ import annotations

import math
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from sdf_core import (  # noqa: E402
    Palette,
    cap,
    clear_joint_outline,
    ell,
    facing,
    ik_two_bone,
    nb4,
    outline,
    project,
    render_on_head,
    rot,
    shade,
    stamp,
    trace,
)

W = 28  # part render window is 2W x 2W, pivot in the center

HEX = {
    "K": "#150e0d",
    "c0": "#fcf3dc", "c1": "#ecd9bb", "c2": "#c9ab8d",              # cream fur
    "t0": "#e8c390", "t1": "#d7a86f", "t2": "#b17d4f", "t3": "#7d5138",  # tan fur
    "f0": "#a18673", "f1": "#7f6757", "f2": "#5f4b42",              # shaded far legs
    "r0": "#cf4048", "r1": "#962836", "g0": "#f4c84c",              # collar, tag
    "n0": "#241a1c", "n1": "#6d5c60", "w0": "#ffffff",              # eye, nose, glint
    "m0": "#6b1d2b", "p0": "#f58f98", "p1": "#cf5f74",              # mouth, tongue
    "b0": "#8fd3f0",                                                # water drops
}
RAMP = {
    "cream": ("c0", "c1", "c2"),
    "tan": ("t0", "t1", "t2"),
    "ear": ("t1", "t2", "t2"),
    "far": ("f0", "f1", "f2"),
    "collar": ("r0", "r1", "r1"),
    "tag": ("g0", "g0", "t1"),
    "tongue": ("p0", "p0", "p1"),
    "mouth": ("m0", "m0", "m0"),
}
PALETTE = Palette(HEX, RAMP, outline_key="K")
STAMP_KEY = {
    "k": "n0", "h": "w0", "g": "n1", "b": "t3", "t": "t2",
    "m": "m0", "p": "p0", "q": "p1", "d": "b0", "K": "K", "l": "c1",
}

ANCHOR = {
    "neck": (9.5, 0, 3.5),
    "tail": (-13, 0, 4.5),
    "fl": (8, -4.6, -2.5),
    "fr": (8, 4.6, -2.5),
    "bl": (-8.5, -4.1, -1.5),
    "br": (-8.5, 4.1, -1.5),
}

EYES = {
    "open": (["khk", "kkk", "kkk"], ["hk", "kk", "kk"]),
    "half": (["...", "ttt", "kkk"], ["..", "tt", "kk"]),
    "closed": (["...", "k.k", ".k."], ["..", "k.", ".k"]),
    "happy": ([".k.", "k.k", "..."], [".k", "k.", ".."]),
}

EARS = {
    "rest": (0, 0),
    "out_s": (10, 0),
    "out": (32, 0),
    "wide": (68, 0),
    "back": (14, -28),
    "fwd": (6, 18),
    "perk": (24, 10),
}

MOUTH = {
    "closed": None,
    "smile": (12, 0),
    "pant": (24, 5),
    "pant2": (28, 6.6),
    "bark": (40, 0),
    "yawn": (62, 0),
    "lick": (8, 4),
}

FX = {
    "bark1": ["KK.", "...", "KKK", "...", "KK."],
    "bark2": ["..K", "KK.", "...", ".KK", "...", "KK.", "..K"],
    "z1": ["hhhh", "..h.", ".h..", "hhhh"],
    "z2": [
        ".....hhhhh",
        "........h.",
        ".......h..",
        "......h...",
        ".....hhhhh",
        "..........",
        "hhhh......",
        "..h.......",
        ".h........",
        "hhhh......",
    ],
    "drops1": ["......dd......", "......dd......", "..............", "dd..........dd", "dd..........dd"],
    "drops2": [
        "..dd......dd..",
        "..dd......dd..",
        "..............",
        "..............",
        "..............",
        "d............d",
        "d............d",
    ],
}


@lru_cache(None)
def body(d: str, pitch: float = 0, roll: float = 0, yaw: float = 0) -> np.ndarray:
    R = rot(pitch, yaw, roll)
    prims = [
        ell(R @ (7, 0, 0.3), (8, 7.8, 8.2), R, "cream"),
        cap(R @ (5, 0, -0.3), R @ (-6, 0, 0), 6.9, 6.7, "cream"),
        ell(R @ (-7.5, 0, 0.2), (7.6, 7.5, 7.6), R, "cream"),
    ]
    tr = trace(prims, d, 3, w=W)

    def mat(q, m):
        local = q @ R
        f, r, z = local[..., 0], local[..., 1], local[..., 2]
        wave = np.sin(r * 0.7 + 1) * 0.7
        patch_a = (np.abs(f - 2.6 - 0.28 * z - wave) < 2.5) & (z > -2.5)
        patch_b = (np.abs(f + 5.6 - 0.30 * z + wave) < 2.7) & (z > 0.5)
        return np.where(patch_a | patch_b, "tan", m)

    return outline(shade(prims, tr, PALETTE, mat), tr[0], PALETTE)


@lru_cache(None)
def neck(d: str, off: tuple[float, float, float]) -> np.ndarray:
    o = np.array(off, float)
    u = o / np.linalg.norm(o)
    m = o * 0.30
    ax = np.linalg.svd(u[None])[2]
    B = np.stack([ax[1], ax[2], u], 1)
    prims = [
        cap(-u * 1.5, o * 0.8, 6.4, 5.8, "cream") if u[2] > 0.2 else cap(u, o * 0.8, 4.2, 5.4, "cream"),
        ell(m, (7.6, 7.6, 1.7), B, "collar"),
        ell(
            m + rot(math.degrees(math.atan2(u[2], u[0])) - 90) @ (8.2, 0, -1.6) + (0, 0, -1.6),
            (1.5, 1.6, 1.9),
            None,
            "tag",
        ),
    ]
    tr = trace(prims, d, 0.3, w=W)
    return outline(shade(prims, tr, PALETTE), tr[0], PALETTE, tr[0] & (tr[2] @ u < o @ u * 0.12))


def head_prims(R: np.ndarray) -> list:
    return [
        ell(R @ (0, 0, 0), (9, 9.6, 8.8), R, "cream"),
        ell(R @ (1.5, 0, -3.2), (8.2, 8.6, 6.2), R, "cream"),
        ell(R @ (8.2, 0, -3.2), (5, 5, 4), R, "cream"),
    ]


@lru_cache(None)
def _head_trace(d: str, pose: tuple[float, float, float]):
    return trace(head_prims(rot(*pose)), d, 2, w=W)


def stamp_nose(img: np.ndarray, d: str, R: np.ndarray) -> np.ndarray:
    v = R @ (12.6, 0, -1.4)
    if facing(R @ (1, 0, 0.15), d) < -0.12:
        return img
    turn = abs(project(R @ (1, 0, 0), d)[0])
    rows = ["kggk", "kkkk", ".kk."] if turn < 0.4 else ["kgk", "kkk", ".k."] if turn < 0.85 else ["gk", "kk"]
    return stamp(img, d, v, rows, PALETTE, STAMP_KEY, flip=project(v, d)[0] > 0)


@lru_cache(None)
def head(d: str, pose: tuple[float, float, float]) -> np.ndarray:
    R = rot(*pose)
    tr = _head_trace(d, pose)

    def mat(q, m):
        local = q @ R
        f, r, z = local[..., 0], np.abs(local[..., 1]), local[..., 2]
        side = (r > 5.6 - 0.2 * z) & (f < 3.6) & (z > -4)
        return np.where(side, "tan", m)

    img = shade(head_prims(R), tr, PALETTE, mat)
    muz = tr[0] & (tr[4] == 2)
    img[nb4(muz) & ~muz & (img == PALETTE.idx["c0"])] = PALETTE.idx["c1"]
    return stamp_nose(outline(img, tr[0], PALETTE), d, R)


@lru_cache(None)
def eyes(d: str, pose: tuple[float, float, float], state: str) -> np.ndarray:
    R = rot(*pose)
    img = np.zeros((2 * W, 2 * W), dtype=np.uint8)
    mask = _head_trace(d, pose)[0]
    for s in (-1, 1):
        v = R @ (8.1, s * 4.7, 1.0)
        n = R @ (0.85, s * 0.5, 0.2)
        if facing(n, d) < 0.12:
            continue
        side = abs(project(n, d)[0]) > 0.8
        stamp(img, d, v, EYES[state][1 if side else 0], PALETTE, STAMP_KEY, flip=project(v, d)[0] < 0 and side, mask=mask)
    return img


@lru_cache(None)
def ear(d: str, pose: tuple[float, float, float], side: str, state: str) -> np.ndarray:
    s = -1 if side == "l" else 1
    out_ang, sw = EARS[state]
    R = rot(*pose)
    E = R @ rot(sw, 0, -s * out_ang)
    base = R @ (-1.2, s * 7.7, 3.2)
    prims = [
        ell(base + E @ (0, s * 1.4, -6.2), (4.3, 2.3, 7.4), E, "ear"),
        ell(base + E @ (0, 0, -1), (3.2, 2.4, 3), E, "ear"),
    ]
    return render_on_head(prims, _head_trace(d, pose), d, 1.5, PALETTE, rim="t3", w=W)


@lru_cache(None)
def mouth(d: str, pose: tuple[float, float, float], state: str) -> np.ndarray:
    R = rot(*pose)
    if MOUTH[state] is None:
        img = np.zeros((2 * W, 2 * W), dtype=np.uint8)
        x = project(R @ (1, 0, 0), d)[0]
        if facing(R @ (1, 0, -0.1), d) > 0.1:
            stamp(
                img,
                d,
                R @ (12.2, 0, -4.9),
                ["t..t", ".tt."] if abs(x) < 0.4 else ["..t", "tt."],
                PALETTE,
                STAMP_KEY,
                flip=x < 0,
                mask=_head_trace(d, pose)[0],
            )
        return img
    ang, ton = MOUTH[state]
    J = R @ rot(-ang)
    hinge = R @ (4.5, 0, -5)
    H = R @ rot(-ang / 2)
    prims = [
        ell(hinge + J @ (3.2, 0, -0.9), (5, 4, 1.9), J, "cream"),
        ell(hinge + J @ (3.4, 0, 0.3), (4.3, 3.2, 1.5), J, "mouth"),
        ell(hinge + H @ (3.6, 0, 0.4), (3.6, 3.0, 0.6 + ang * 0.035), H, "mouth"),
        ell(hinge + J @ (3.6, 0, 1.2 + ang * 0.014), (3.6, 2.0, 1.3), J, "tongue"),
    ]
    if ton:
        tip = hinge + J @ (7.2, 0, 1.2)
        prims.append(cap(tip, tip + R @ (1.6, 0, 0) + np.array([0, 0, -ton * 0.75]), 2, 1.9, "tongue"))
    return render_on_head(prims, _head_trace(d, pose), d, 0.3, PALETTE, w=W)


@lru_cache(None)
def tail(d: str, side: float = 0, curl: float = 1.0, lift: float = 0) -> np.ndarray:
    p = np.zeros(3)
    pts = [p]
    ang = 128.0 - lift
    for i in range(9):
        p = p + 2.25 * np.array([math.cos(math.radians(ang)), 0.0, math.sin(math.radians(ang))])
        pts.append(p)
        ang -= curl * (8 + 4.2 * i)
    S = rot(0, side * 0.5, side)
    pts = [S @ q for q in pts]
    rad = [2.6, 2.9, 3.2, 3.5, 3.7, 3.7, 3.5, 3.1, 2.6, 2.0]
    prims = [cap(pts[i], pts[i + 1], rad[i], rad[i + 1], "cream") for i in range(9)]
    tr = trace(prims, d, 0.8, w=W)
    near0 = np.linalg.norm(tr[2], axis=-1) < 4.2
    return outline(shade(prims, tr, PALETTE), tr[0], PALETTE, tr[0] & near0)


@lru_cache(None)
def leg(
    d: str,
    which: str,
    foot: tuple[float, float, float],
    shift: tuple[float, float] = (0, 0),
    far: bool = False,
    inside=None,
) -> np.ndarray:
    """Render one leg with two-bone IK placing the paw at foot (relative to the hip pivot)."""
    hind = which[0] == "b"
    ft = np.array(foot, float)
    l1, l2 = (7.2, 7.4) if hind else (6.6, 6.8)
    bend = np.array([1.0, 0.0, 0.25 if hind else 0.0]) * (1 if hind else -1)
    kn, an = ik_two_bone(ft, l1, l2, bend, ankle_offset=(-0.6, 0.0, 1.6))
    mat = "far" if far else "cream"
    prims = [
        cap((0, 0, 0), kn, 4.7 if hind else 4.0, 3.5 if hind else 3.1, mat),
        cap(kn, an, 3.1, 2.7, mat),
        ell(ft + (1.0, 0, 1.9), (3.7, 3.0, 2.3), None, mat),
    ]
    tr = trace(prims, d, 1.5, shift=shift, w=W)
    img = outline(shade(prims, tr, PALETTE), tr[0], PALETTE)
    if inside:
        bimg = body(d, *inside[0])
        seam_r = max(8.2, 0.5 * math.hypot(*project(ft, d)))
        clear_joint_outline(img, bimg, inside[1], seam_r, PALETTE)
    return img


@lru_cache(None)
def fx(d: str, name: str) -> np.ndarray:
    """Render effect stamps relative to the head pivot."""
    img = np.zeros((2 * W, 2 * W), dtype=np.uint8)
    rows = FX[name]
    if name.startswith("bark"):
        x, y = project((16, 0, 1), d)
        if abs(x) < 1:
            rows = ["K..K..K", "K..K..K"] if name == "bark1" else ["K..K..K", ".K.K.K."][::1 if y < 0 else -1]
            stamp(img, d, (21 if y > 0 else 13, 0, 1), rows, PALETTE, STAMP_KEY)
        else:
            stamp(img, d, (16, 0, 1), rows, PALETTE, STAMP_KEY, flip=x < 0)
        return img
    stamp(img, d, (0, 0, 0), rows, PALETTE, STAMP_KEY)
    img = np.roll(img, (-16, 6) if name[0] == "z" else (-14, 0), axis=(0, 1))
    return outline(img, img > 0, PALETTE)
