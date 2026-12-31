#!/usr/bin/env python3
"""Isometric 64x64 house tileset example (111 tiles).

Uses the generic renderer in scripts/iso_core.py and exporter in scripts/atlas_core.py.
Usage:
    python3 -B build_house.py [--out DIR] [--dog-frames DIR] [--no-preview]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from atlas_core import export_tileset  # noqa: E402
from iso_core import (  # noqa: E402
    IsoPalette,
    ball,
    box,
    carpet_tiles,
    check_carpet_tiling,
    check_floor_tiling,
    check_wall_join,
    collision_poly,
    cone,
    draw,
    nb4,
    swap,
)

LEVEL = 28  # height of one wall level: draw upper level 28 px higher
T = 4       # wall thickness
K = "#150e0d"

# material: (light/top, middle/+y, dark/+x, line)
MAT = {
    "trim": ("#fcf3dc", "#ecd9bb", "#c9ab8d", "#8a6a55"),
    "wood": ("#d09a63", "#b57a48", "#8f5a38", "#5f3a2a"),
    "floor": ("#bd8a5e", "#b07d53", "#9c6b46", "#7d5238"),
    "blue": ("#9dbfbd", "#8bb0b1", "#6b9096", "#43626c"),
    "brick": ("#cf8262", "#bd6d52", "#8f4c40", "#6a3634"),
    "red": ("#cf4048", "#b3343f", "#962836", "#5e1a2a"),
    "navy": ("#5688a4", "#456f90", "#33516f", "#22344c"),
    "gold": ("#f4c84c", "#dba53a", "#b17d2f", "#7d5138"),
    "green": ("#8fb85a", "#6b9a4c", "#4a7440", "#2f4d35"),
    "glass": ("#d6f0f2", "#9fd3e0", "#74b0c8", "#4c7f9c"),
    "stone": ("#c9c2b8", "#aca59f", "#8a8385", "#5f5a62"),
    "steel": ("#f4f1ea", "#d5d4d0", "#aeb0b4", "#6d6f78"),
    "dark": ("#4a3c3e", "#352a2d", "#241a1c", "#150e0d"),
    "glow": ("#fff3b0", "#f9dc7c", "#f4c84c", "#b17d2f"),
}
PALETTE = IsoPalette(MAT, outline_hex=K)
DRAW_ORDER = ["floor", "carpet", "wall", "furniture"]


# ---------- tile-space textures ----------
def planks(p, f):
    x, y = p[..., 0], p[..., 1]
    row = np.floor(y / 8).astype(int) % 4
    off = np.array([5, 21, 13, 29])[row]
    g = (
        (np.floor(y) % 8 == np.array([3, 5, 2, 4])[row])
        & ((x + off * 3) % 32 > 6)
        & ((x + off * 3) % 32 < np.array([15, 19, 13, 17])[row])
    )
    return [((row % 2 == 1), 1), (g, 2), (((x - off) % 32 < 1) | (y % 8 < 1), 3)]


def checker(p, f):
    x, y = p[..., 0], p[..., 1]
    c = (np.floor(x / 16) + np.floor(y / 16)) % 2 == 1
    return [(c, ("blue", 1)), ((x % 16 < 1) | (y % 16 < 1), ("stone", 1))]


def slabs(p, f):
    x, y = p[..., 0], p[..., 1]
    r = np.floor(y / 16)
    xx = x + 8 * (r % 2)
    return [((np.floor(xx / 16) + r) % 2 == 1, 1), ((xx % 16 < 1) | (y % 16 < 1), 2)]


def grass(p, f):
    x, y = p[..., 0], p[..., 1]
    s = np.zeros(x.shape, dtype=bool)
    h = s.copy()
    for a, b in ((5, 9), (13, 25), (22, 6), (27, 18), (15, 14), (4, 28)):
        u, v = (x - y) - (a - b), (x + y) / 2 - (a + b) / 2
        s |= (np.abs(u) < 1.6) & (np.abs(v) < 0.6)
        h |= ((np.abs(u - 2) < 0.6) | (np.abs(u + 2) < 0.6)) & (np.abs(v + 1) < 0.6)
    return [(np.ones_like(s), 1), (s, 2), (h, 0)]


def wall_tex(kind: str, level: int):
    def tex(p, f):
        a, z = p[..., 0], p[..., 2]
        side = f == 1
        out = [(f == 2, ("trim", 0))]
        if kind == "blue":
            out.append((side & (a % 8 < 3), ("blue", 0)))
            out.append((side & (a % 8 >= 7), ("blue", 1)))
        if kind == "brick":
            zz = z + (LEVEL if level else 0)
            r = np.floor(zz / 7)
            b = a + 8 * (r % 2)
            out += [
                (side & ((np.floor(b / 16) * 5 + r * 3) % 4 == 1), -1),
                (side & ((zz % 7 < 1) | (b % 16 < 1)), 1),
            ]
        if level == 0:
            out += [((f < 2) & (z < 4), ("trim", 0)), ((f < 2) & (z >= 4) & (z < 5), (kind, 2))]
        else:
            out += [((f < 2) & (z > 25), ("trim", 0)), ((f < 2) & (z > 24) & (z <= 25), (kind, 2))]
        return out

    return tex


def books(p, f):
    a, z = p[..., 0], p[..., 2]
    s = np.floor(z / 10)
    u = np.floor((a - 5) / 2.5)
    h = (u * 7 + s * 5) % 5
    inside = (f == 1) & (a > 5) & (a < 27) & (z > 2) & (z < 31)
    lz = z % 10
    out = [(inside, ("dark", 0))]
    for k, m in enumerate(("red", "navy", "gold", "green", "trim")):
        out.append((inside & (h == k) & (lz > 1) & (lz < 7 + (u * 3 + s) % 3), (m, 0)))
    return out + [(inside & (lz < 2), ("wood", -1))]


def stove_tex(p, f):
    a, y, z = p[..., 0], p[..., 1], p[..., 2]

    def ring(r):
        return sum((np.hypot(a - u, y - v) < r) for u in (9, 23) for v in (7.5, 15.5)) > 0

    return [
        ((f == 1) & (np.abs(a - 16) < 10) & (z > 3) & (z < 13), ("dark", 0)),
        ((f == 1) & (np.abs(a - 16) < 7) & (z > 5) & (z < 11), ("glow", 1)),
        ((f == 1) & (z > 15.5) & (z < 18.5) & (np.floor(a) % 6 < 2) & (a > 5) & (a < 27), ("red", 0)),
        ((f == 2) & ring(3.2), ("dark", 0)),
        ((f == 2) & ring(1.6), ("red", 0)),
    ]


# ---------- tile catalog ----------
TILES: dict[str, tuple[np.ndarray, str]] = {}


def add(name: str, shapes: list, both: bool = False, group: str = "furniture", joins=(), **kw) -> None:
    variants = (
        (("_r", shapes, joins), ("_l", swap(shapes), [(-x, y) for x, y in joins]))
        if both
        else (("", shapes, joins),)
    )
    for suffix, s, jn in variants:
        img, lost = draw(s, PALETTE, joins=jn, **kw)
        if group == "wall":
            cols = () if "front" in name else (0, 63) if "corner" in name else (63,) if suffix == "_r" else (0,)
            for x in cols:
                img[img[:, x] > 0, x] = PALETTE.outline_idx
            if "front" in name:
                img[63, img[63] > 0] = PALETTE.outline_idx
            lost = 0 if lost < 60 else lost
        if lost:
            raise AssertionError(f"{name}{suffix}: {lost} px outside the 64x64 cell")
        TILES[name + suffix] = (img, group)


def _floor(name: str, mat: str, tex, both: bool = False) -> None:
    add(name, [box(0, 0, -0.001, 32, 32, 0, mat, tex)], both, "floor", outline=None)


def _build_carpet(name: str, mat: str, inner: str) -> None:
    for n in range(16):
        c = [bool(n & b) for b in (1, 2, 4, 8)]
        x0, x1 = (0 if c[3] else 2), (32 if c[1] else 30)
        y0, y1 = (0 if c[0] else 2), (32 if c[2] else 30)

        def tex(p, f, _c=c, _x0=x0, _x1=x1, _y0=y0, _y1=y1):
            x, y = p[..., 0], p[..., 1]
            far = np.full(x.shape, 99.0)
            dist = np.minimum.reduce(
                [far if _c[3] else x - _x0, far if _c[1] else _x1 - x, far if _c[0] else y - _y0, far if _c[2] else _y1 - y]
            )
            q = np.abs(x - 16) + np.abs(y - 16)
            top = f == 2
            return [
                (top & (dist < 2), 2),
                (top & (dist >= 3) & (dist < 5), ("gold", 0)),
                (top & (dist > 7) & (q < 8), 2),
                (top & (dist > 7) & (q < 6), (inner, 0)),
                (top & (dist > 7) & (q < 3), 0),
            ]

        img, _ = draw([box(x0, y0, -0.001, x1, y1, 0, mat, tex)], PALETTE, outline=None)
        full = draw([box(0, 0, -0.001, 32, 32, 0, mat)], PALETTE, outline=None)[0] > 0
        edge = nb4(img > 0) & (img == 0) & full
        img[edge] = PALETTE.code[mat] + 3
        TILES[f"{name}_{n:02d}"] = (img, "carpet")


def build_catalog() -> dict[str, tuple[np.ndarray, str]]:
    TILES.clear()
    _floor("floor_wood", "floor", planks, True)
    _floor("floor_checker", "trim", checker)
    _floor("floor_stone", "stone", slabs)
    _floor("grass", "green", grass)
    add(
        "foundation",
        [box(0, 0, 0, 32, 32, 8, "stone", lambda p, f: [((f < 2) & (p[..., 2] < 1), 1), ((f < 2) & (p[..., 2] > 7), -1)])],
        group="floor",
        outline=None,
    )
    add(
        "doormat",
        [
            box(
                5, 8, 0, 27, 24, 1, "wood",
                lambda p, f: [((f == 2) & (np.floor(p[..., 0]) % 4 < 2), 1), ((f == 2) & ((p[..., 1] < 10) | (p[..., 1] > 22)), 2)],
            )
        ],
        True,
        "carpet",
        outline="wood",
    )

    for kind in ("blue", "brick"):
        for lv, level in enumerate(("low", "high")):
            tx = wall_tex(kind, lv)
            jn = [(-32, -16)] + ([(0, LEVEL)] if lv else [])

            def wall_box(x0, x1, z0=0, z1=LEVEL, _k=kind, _tx=tx):
                return box(x0, 0, z0, x1, T, z1, _k, _tx)

            def put(n, shapes, _k=kind, _lv=level, _jn=jn):
                add(f"wall_{_k}_{n}_{_lv}", shapes, True, "wall", _jn)

            put("plain", [wall_box(0, 32)])
            corner = [wall_box(0, 32)] + swap([wall_box(0, 32)])
            add(f"wall_{kind}_corner_{level}", corner, group="wall", joins=[(0, LEVEL)] if lv else [])

            def trim_box(*a):
                return box(*a, "trim")

            panel = lambda p, f: [
                (
                    (f == 1)
                    & (np.abs(p[..., 0] - 16) > 3)
                    & (np.abs(p[..., 0] - 16) < 8)
                    & (((p[..., 2] > 4) & (p[..., 2] < 13)) | ((p[..., 2] > 17) & (p[..., 2] < 27))),
                    1,
                )
            ]
            if lv == 0:
                jambs = [trim_box(4, 0, 0, 7, T + 1, LEVEL), trim_box(25, 0, 0, 28, T + 1, LEVEL)]
                put("arch", [wall_box(0, 5), wall_box(27, 32)] + jambs)
                put(
                    "door",
                    [wall_box(0, 5), wall_box(27, 32), box(7, 1, 0, 25, 3, LEVEL, "wood", panel), ball(22, 3.5, 15, 1.3, 1.6, "gold")]
                    + jambs,
                )
            else:
                top = [
                    wall_box(0, 5),
                    wall_box(27, 32),
                    wall_box(4, 28, 18, LEVEL),
                    trim_box(4, 0, 0, 7, T + 1, 16),
                    trim_box(25, 0, 0, 28, T + 1, 16),
                    trim_box(4, 0, 15, 28, T + 1, 18),
                ]
                put("arch", top)
                put(
                    "door",
                    top
                    + [
                        box(
                            7, 1, 0, 25, 3, 16, "wood",
                            lambda p, f: [((f == 1) & (np.abs(p[..., 0] - 16) < 6) & (p[..., 2] > 3) & (p[..., 2] < 12), ("glass", 0))],
                        )
                    ],
                )
                sky = lambda p, f: [((f == 1) & ((p[..., 0] + p[..., 2] * 0.8) % 14 < 3.5), ("glass", -1))]
                put(
                    "window",
                    [
                        wall_box(0, 6), wall_box(26, 32), wall_box(5, 27, 0, 3), wall_box(5, 27, 22, LEVEL),
                        box(6, 0, 3, 26, 2, 22, "glass", sky),
                        trim_box(6, 0, 3, 26, T, 5), trim_box(6, 0, 20, 26, T, 22),
                        trim_box(6, 0, 3, 8, T, 22), trim_box(24, 0, 3, 26, T, 22),
                        trim_box(15, 0, 3, 17, 3, 22), trim_box(5, 0, 2, 27, T + 2, 4),
                    ],
                )
                if kind == "blue":
                    fold = lambda p, f: [((f == 1) & (np.floor(p[..., 0]) % 3 == 0), 1)]
                    put(
                        "curtain",
                        [
                            wall_box(0, 6), wall_box(26, 32), wall_box(5, 27, 0, 3), wall_box(5, 27, 22, LEVEL),
                            box(6, 0, 3, 26, 2, 22, "glass", sky),
                            trim_box(15, 0, 3, 17, 3, 22), trim_box(5, 0, 2, 27, T + 1, 4),
                            box(4, T, 2, 10, T + 2, 23, "red", fold),
                            box(22, T, 2, 28, T + 2, 23, "red", fold),
                            box(3, T, 22, 29, T + 2.5, 24, "gold"),
                        ],
                    )
                    art = lambda p, f: [
                        ((f == 1) & (p[..., 2] < 11 + 2 * np.sin(p[..., 0] * 0.7)), ("green", 0)),
                        ((f == 1) & (np.hypot(p[..., 0] - 19, p[..., 2] - 17) < 2), ("gold", -1)),
                    ]
                    put(
                        "picture",
                        [wall_box(0, 32), box(8, T, 5, 24, T + 1, 21, "wood"), box(10, T, 7, 22, T + 1.2, 19, "glass", art)],
                    )
        add(
            f"halfwall_{kind}",
            [box(0, 0, 0, 32, T, 10, kind, lambda p, f: [(f == 2, ("trim", 0)), ((f < 2) & (p[..., 2] > 8), ("trim", 0))])],
            True,
            "wall",
            [(-32, -16)],
        )
        front = [box(0, 28, 0, 32, 32, 10, kind, lambda p, f: [(f == 2, ("trim", 0)), ((f < 2) & (p[..., 2] > 8), ("trim", 0))])]
        add(f"halfwall_{kind}_front", front, True, "wall", [(-32, -16)])
        add(f"halfwall_{kind}_front_corner", front + swap(front), group="wall", joins=[(-32, -16), (32, -16)])

    _build_carpet("carpet_red", "red", "trim")
    _build_carpet("carpet_navy", "navy", "trim")

    # furniture
    def legs(x0, y0, x1, y1, h, m="wood", w=3):
        return [box(a, b, 0, a + w, b + w, h, m) for a in (x0, x1 - w) for b in (y0, y1 - w)]

    add(
        "table",
        legs(5, 5, 27, 27, 15)
        + [
            box(3, 3, 15, 29, 29, 18, "wood", lambda p, f: [((f == 2) & (np.floor(p[..., 1]) % 9 == 2), 1)]),
            cone(16, 16, 18, 19, 5, 5, "trim"),
            ball(15, 16, 21, 2.2, 2.6, "red"),
            ball(18.5, 15, 21, 2.2, 2.6, "green"),
        ],
    )
    add(
        "chair",
        legs(9, 8, 23, 22, 10, w=2.5)
        + [
            box(8, 8, 10, 24, 23, 13, "red"),
            box(8, 7, 10, 24, 10, 29, "wood", lambda p, f: [((f == 1) & (np.abs(p[..., 0] - 16) < 5) & (p[..., 2] > 16) & (p[..., 2] < 26), 1)]),
        ],
        True,
    )
    add(
        "sofa",
        [
            box(2, 5, 2, 30, 26, 10, "navy"),
            box(6, 10, 10, 16, 26, 14, "navy", lambda p, f: [(f == 2, 0)]),
            box(16, 10, 10, 26, 26, 14, "navy"),
            box(2, 5, 8, 30, 11, 26, "navy"),
            box(1, 5, 2, 6, 27, 18, "navy"),
            box(26, 5, 2, 31, 27, 18, "navy"),
            box(17, 11, 14, 25, 14, 22, "gold"),
        ]
        + legs(3, 7, 29, 26, 2),
        True,
    )
    add("bookshelf", [box(3, 2, 0, 29, 12, 33, "wood", books)], True)
    add("lamp", [cone(16, 16, 0, 2, 5, 5, "wood"), cone(16, 16, 2, 28, 1, 1, "wood"), cone(16, 16, 26, 38, 7.5, 4.5, "glow")])
    add(
        "plant",
        [cone(16, 16, 0, 10, 4.5, 6, "brick"), cone(16, 16, 9, 10.2, 5, 5, "dark")]
        + [ball(16 + a, 16 + b, z, r, r * 1.3, "green") for a, b, z, r in ((0, 0, 20, 5.5), (-5, 3, 17, 4), (5, -3, 18, 4), (3, 5, 16, 4), (-3, -4, 24, 4), (2, 0, 28, 4))],
    )
    add(
        "dog_bed",
        [
            cone(16, 16, 0, 5, 14, 14.5, "red"),
            cone(16, 16, 3, 5.4, 11, 11, "trim", lambda p, f: [(np.hypot(p[..., 0] - 14, p[..., 1] - 14) > 9.5, 1)]),
            box(12, 28, 0, 20, 30.2, 3, "red"),
        ],
        outline="K",
    )
    add("dog_bowl", [cone(16, 16, 0, 5, 7, 5.5, "navy"), cone(16, 16, 4, 5.3, 4.2, 4.2, "wood")])
    add(
        "bone",
        [cone(16, 16, 0, 2, 0.1, 0.1, "trim"), box(12, 15, 0, 20, 17.4, 2, "trim")]
        + [ball(a, b, 1.6, 1.9, 2, "trim") for a in (11.5, 20.5) for b in (14.6, 17.8)],
        True,
    )
    sheet_tex = lambda p, f: [((f == 2) & (np.floor(p[..., 1]) % 8 == 7), 1)]
    add(
        "bed_head",
        [
            box(3, 1, 0, 29, 4, 26, "wood"),
            box(4, 4, 3, 28, 32, 10, "trim"),
            box(7, 6, 10, 25, 14, 13, "steel"),
            box(3.4, 19, 4, 28.6, 32, 11.4, "red", sheet_tex),
            box(3.4, 17, 4, 28.6, 20, 12, "trim"),
        ],
        True,
        joins=[(-32, 16)],
    )
    add(
        "bed_foot",
        [
            box(4, 0, 3, 28, 27, 10, "trim"),
            box(3.4, 0, 4, 28.6, 27.4, 11.4, "red", sheet_tex),
            box(3, 27, 0, 29, 30, 16, "wood"),
        ],
        True,
        joins=[(32, -16)],
    )
    doors_tex = lambda p, f: [
        ((f == 1) & (p[..., 2] < 16) & (p[..., 2] > 2) & (np.abs(p[..., 0] % 16 - 8) < 6), -1),
        ((f == 1) & (p[..., 0] % 16 < 1), 2),
        ((f == 1) & (p[..., 2] > 10) & (p[..., 2] < 13) & (np.abs(p[..., 0] - 16) > 3) & (np.abs(p[..., 0] - 16) < 5), ("dark", 0)),
    ]
    add("counter", [box(0, 2, 0, 32, 20, 18, "wood", doors_tex), box(0, 2, 18, 32, 21, 21, "steel")], True, joins=[(-32, -16)])
    add(
        "sink",
        [
            box(0, 2, 0, 32, 20, 18, "wood", doors_tex),
            box(
                0, 2, 18, 32, 21, 21, "steel",
                lambda p, f: [
                    ((f == 2) & (np.abs(p[..., 0] - 16) < 9) & (np.abs(p[..., 1] - 13) < 5), 2),
                    ((f == 2) & (np.abs(p[..., 0] - 16) < 8) & (np.abs(p[..., 1] - 13.5) < 3.8), ("glass", 1)),
                ],
            ),
            box(15, 4, 21, 17, 6, 29, "steel"),
            box(15, 4, 28, 17, 11, 30, "steel"),
        ],
        True,
        joins=[(-32, -16)],
    )
    add("stove", [box(1, 2, 0, 31, 21, 21, "steel", stove_tex), box(1, 2, 21, 31, 4, 27, "steel")], True)
    add(
        "fridge",
        [
            box(
                4, 2, 0, 28, 21, 33, "steel",
                lambda p, f: [
                    ((f == 1) & (np.abs(p[..., 2] - 20) < 0.8), 2),
                    ((f == 1) & (np.abs(p[..., 0] - 24) < 1) & (np.abs(p[..., 2] - 20) > 3) & (np.abs(p[..., 2] - 20) < 9), ("dark", 0)),
                    ((f == 1) & (np.abs(p[..., 0] - 11) < 2) & (np.abs(p[..., 2] - 27) < 2), ("red", 0)),
                ],
            )
        ],
        True,
    )
    return TILES


# collision area of furniture in tile units (x0, y0, x1, y1), for the "_r" version
SOLID = {
    "table": (4, 4, 28, 28),
    "chair": (8, 7, 24, 23),
    "sofa": (1, 5, 31, 27),
    "bookshelf": (3, 2, 29, 12),
    "lamp": (11, 11, 21, 21),
    "plant": (10, 10, 22, 22),
    "dog_bowl": (10, 10, 22, 22),
    "bed_head": (3, 1, 29, 32),
    "bed_foot": (3, 0, 29, 30),
    "counter": (0, 2, 32, 21),
    "sink": (0, 2, 32, 21),
    "stove": (1, 2, 31, 21),
    "fridge": (4, 2, 28, 21),
}


def game_data(name: str) -> dict:
    group = TILES[name][1]
    left = name.endswith("_l")
    out: dict = {}
    areas: list[tuple[float, float, float, float]] = []
    if name == "foundation":
        out["raise"] = -8
    if group == "wall":
        high, front = "_high" in name, "front" in name
        if high:
            out["raise"] = LEVEL
        out["y_sort"] = -14 if high else 12 if front else -7 if name.startswith("half") else -15
        if not high:
            areas = [(0, 0, 7, 5), (25, 0, 32, 5)] if "arch" in name else [(0, 28, 32, 32) if front else (0, 0, 32, T)]
    elif group == "furniture":
        area = SOLID.get(re.sub(r"_[lr]$", "", name))
        if area:
            areas = [area]
            out["y_sort"] = sum(area) // 4 - 16
    elif re.search(r"_\d\d$", name):
        out["terrain"] = {"name": name[:-3], "sides": int(name[-2:])}
    if left:
        areas = [(b, a, d, c) for a, b, c, d in areas]
    if "corner" in name:
        areas += [(b, a, d, c) for a, b, c, d in areas]
    if areas:
        out["solid"] = [collision_poly(*rect) for rect in areas]
    return out


def run_self_tests() -> None:
    check_floor_tiling(TILES["floor_stone"][0])
    check_wall_join(
        PALETTE.to_image(TILES["wall_blue_plain_low_r"][0]),
        PALETTE.to_image(TILES["wall_blue_plain_high_r"][0]),
        PALETTE.outline_rgb,
        level=LEVEL,
    )
    carpet_grids = {k: v[0] for k, v in TILES.items() if v[1] == "carpet"}
    for name in ("carpet_red", "carpet_navy"):
        check_carpet_tiling(carpet_grids, name)
    print("self-test ok")


def render_preview(out_dir: Path, dog_frames_dir: Path | None = None) -> None:
    C, Rw = 10, 5
    jt = json.loads((out_dir / "house_tiles.json").read_text(encoding="utf-8"))["tiles"]
    sheet = Image.open(out_dir / "house_tiles.png")

    def tile(n: str) -> Image.Image:
        r = jt[n]
        return sheet.crop((r["x"], r["y"], r["x"] + 64, r["y"] + 64))

    ox, oy = (Rw + 1) * 32 + 4, 60
    size = ((C + Rw + 2) * 32 + 8, (C + Rw + 2) * 16 + oy + 28)
    up = 8

    def at(c: int, r: int, z: int = 0) -> tuple[int, int]:
        return (int(ox + (c - r) * 32), int(oy + (c + r) * 16 - z))

    back = Image.new("RGBA", size, "#8fc3d6")
    for c in range(-1, C + 1):
        for r in range(-1, Rw + 1):
            back.alpha_composite(tile("grass"), at(c, r))
    for c in range(C):
        for r in range(Rw):
            back.alpha_composite(tile("foundation"), at(c, r))
    for c in range(C):
        for r in range(Rw):
            back.alpha_composite(tile("floor_checker" if c < 3 else "floor_wood_r" if c < 7 else "floor_wood_l"), at(c, r, up))
    red = carpet_tiles("carpet_red", {(c, r) for c in (4, 5) for r in (1, 2, 3)})
    navy = carpet_tiles("carpet_navy", {(c, r) for c in (7, 8, 9) for r in (1, 2)})
    for (c, r), n in {**red, **navy, (4, 4): "doormat_r"}.items():
        back.alpha_composite(tile(n), at(c, r, up))

    items: list[tuple] = []

    def put(n, c, r, depth, z=0):
        items.append((c + r + depth, len(items), tile(n), at(c, r, up + z)))

    def wall(kind, side, c, r, low="plain", high="plain"):
        s = "" if low == "corner" else "_" + side
        put(f"wall_{kind}_{low}_low{s}", c, r, 0.3)
        put(f"wall_{kind}_{high}_high{s}", c, r, 0.3, LEVEL)

    wall("blue", "r", 0, 0, "corner", "corner")
    for c, h in enumerate(("plain", "window", "plain", "picture", "curtain", "plain", "plain", "curtain", "picture"), 1):
        wall("blue", "r", c, 0, "plain", h)
    for r, (l, h) in enumerate((("plain", "window"), ("door", "door"), ("plain", "picture"), ("plain", "window")), 1):
        wall("blue", "l", 0, r, l, h)
    for c in (3, 7):
        for r in (0, 1, 3, 4):
            put("halfwall_blue_l", c, r, 0.3)
    put("halfwall_brick_front_corner", C - 1, Rw - 1, 1.4)
    for c in range(C - 1):
        if c != 4:
            put("halfwall_brick_front_r", c, Rw - 1, 1.4)
    for r in range(Rw - 1):
        put("halfwall_brick_front_l", C - 1, r, 1.41)
    for n, c, r in (
        ("fridge_r", 0, 0), ("counter_r", 1, 0), ("sink_r", 2, 0), ("stove_l", 0, 1),
        ("table", 1, 3), ("chair_l", 0, 3), ("dog_bowl", 2, 2), ("bookshelf_r", 3, 0),
        ("sofa_r", 5, 0), ("lamp", 6, 0), ("plant", 4, 0), ("bed_head_r", 8, 0),
        ("bed_foot_r", 8, 1), ("lamp", 9, 0), ("plant", 3, 4), ("dog_bed", 8, 3), ("bone_r", 6, 3),
    ):
        put(n, c, r, 1 if n != "dog_bed" else 0.6)

    dog_json_path = dog_frames_dir / "dog_frames.json" if dog_frames_dir else None
    dog_png_path = dog_frames_dir / "dog_frames.png" if dog_frames_dir else None
    if dog_json_path and dog_png_path and dog_json_path.is_file() and dog_png_path.is_file():
        dog = json.loads(dog_json_path.read_text(encoding="utf-8"))
        dsheet = Image.open(dog_png_path)

        def dog_at(anim, d, t, u, v):
            fr = dog["animations"][anim]["directions"][d]
            t %= sum(m for _, m in fr)
            for idx, m in fr:
                if t < m:
                    break
                t -= m
            x = (idx % dog["columns"]) * 64
            y = (idx // dog["columns"]) * 64
            px = ox + 32 + (u - v) * 32
            py = oy + 32 + (u + v) * 16 - up
            return u + v, 999, dsheet.crop((x, y, x + 64, y + 64)), (round(px) - dog["origin"][0], round(py) - dog["origin"][1])

        frames, N, step = [], 96, 90
        for k in range(N):
            t, h = k * step, N // 2
            go = k < h
            u = 3.4 + 2.9 * (k if go else N - k) / h
            dogs = [
                dog_at("happy_walk", "SE" if go else "NW", t, u, 3.9),
                dog_at("sit_happy", "S", t, 5, 2.4),
                dog_at("sleep", "SW", t, 8.55, 3.6),
                dog_at("sniff", "SE", t, 1.75, 2.45),
            ]
            im = back.copy()
            for _, _, s, p in sorted(items + dogs, key=lambda q: q[:2]):
                im.alpha_composite(s, p)
            frames.append(im.resize((im.width * 2, im.height * 2), Image.Resampling.NEAREST).convert("RGB"))
        pal = frames[0].quantize(96, dither=0)
        gif = [f.quantize(palette=pal, dither=0) for f in frames]
        gif[0].save(out_dir / "house_preview.gif", save_all=True, append_images=gif[1:], duration=step, loop=0)
        frames[20].save(out_dir / "house_preview.png")
        print(f"preview {frames[0].size} (with dog animation)")
    else:
        im = back.copy()
        for _, _, s, p in sorted(items, key=lambda q: q[:2]):
            im.alpha_composite(s, p)
        scaled = im.resize((im.width * 2, im.height * 2), Image.Resampling.NEAREST).convert("RGB")
        scaled.save(out_dir / "house_preview.png")
        print(f"preview {scaled.size} (static, no dog_frames provided)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the isometric house tileset example.")
    parser.add_argument("--out", default=str(HERE), help="Output directory for PNG/JSON/preview files.")
    parser.add_argument("--dog-frames", default=None, help="Optional folder containing dog_frames.json and dog_frames.png.")
    parser.add_argument("--no-preview", action="store_true", help="Skip generating preview images.")
    args = parser.parse_args()

    out = Path(args.out)
    build_catalog()
    run_self_tests()
    export_tileset(
        tiles=TILES,
        palette=PALETTE,
        game_data_fn=game_data,
        out_dir=out,
        name="house_tiles",
        draw_order=DRAW_ORDER,
        cell=64,
        cols=16,
        grid={"tile_width": 64, "tile_height": 32, "wall_level": LEVEL, "foundation_height": 8},
        terrain_sides={"row_minus_1": 1, "col_plus_1": 2, "row_plus_1": 4, "col_minus_1": 8},
        placement=(
            "screen_x = (col - row) * 32, screen_y = (col + row) * 16; "
            "draw the 64x64 cell with its top-left corner there. Tile center on the ground = cell pixel (32, 48)."
        ),
    )
    if not args.no_preview:
        dog_dir = Path(args.dog_frames) if args.dog_frames else (HERE.parent / "dog")
        render_preview(out, dog_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
