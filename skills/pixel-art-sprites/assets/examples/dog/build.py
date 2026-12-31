#!/usr/bin/env python3
"""Build the modular dog atlas, flattened frames sheet, and preview GIF.

Usage:
    python3 -B build.py [--out DIR] [--no-preview] [--no-test]
"""

from __future__ import annotations

import argparse
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parents[2] / "scripts"
for p in (HERE, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import rig  # noqa: E402
from atlas_core import (  # noqa: E402
    SpriteCollector,
    assemble_character_atlas,
    bake_character_frames,
    build_preview_gif,
    expand_z_order,
    test_character_atlas,
)
from clips import CLIPS, COMBOS, HEAD, mirrored  # noqa: E402
from sdf_core import DIRS, SE_, iround, project, rot  # noqa: E402

CANVAS = 64
ORIGIN = [32, 49]
SHIFT = np.array([-1.5, 0, 0])  # shifts dog back so muzzle and tail share the canvas margin
FACE = ["mouth", "eyes", "ear_l", "ear_r"]
BASE_Z = {
    "S": ["tail", "bl", "br", "body", "fl", "fr", "neck", "head"],
    "SE": ["bl", "tail", "body", "br", "fl", "fr", "neck", "head"],
    "E": ["fl", "bl", "tail", "body", "fr", "br", "neck", "head"],
    "NE": ["fl", "neck", "head", "body", "fr", "bl", "br", "tail"],
    "N": ["fl", "fr", "neck", "head", "body", "bl", "br", "tail"],
}
SWAP = {"fl": "fr", "fr": "fl", "bl": "br", "br": "bl"}
_expanded_z = expand_z_order(BASE_Z, FACE, "fx", SWAP)
Z = {d: _expanded_z[d] for d in DIRS}

CHANNELS = {
    "body": ["body"],
    "legs": ["fl", "fr", "bl", "br"],
    "tail": ["tail"],
    "head": ["neck", "head"],
    "ears": ["ears"],
    "eyes": ["eyes"],
    "mouth": ["mouth"],
    "fx": ["fx"],
}
FACE_PARTS = {"mouth": "mouth", "eyes": "eyes", "ear_l": "ears", "ear_r": "ears"}


def render_dir(d: str):
    """Render all face sprites and clip tracks for one direction."""
    col = SpriteCollector(d, rig.W)
    faces = {}
    for pname, pose in HEAD.items():
        faces[pname] = {
            "head": col.add("head", rig.head(d, pose)),
            "eyes": {s: col.add("eyes", rig.eyes(d, pose, s)) for s in rig.EYES},
            "mouth": {s: col.add("mouth", rig.mouth(d, pose, s)) for s in rig.MOUTH},
            "ear_l": {s: col.add("ear_l", rig.ear(d, pose, "l", s)) for s in rig.EARS},
            "ear_r": {s: col.add("ear_r", rig.ear(d, pose, "r", s)) for s in rig.EARS},
        }
    tracks = {}
    for name, c in CLIPS.items():
        tr: dict[str, list] = {}
        tracks[name] = tr
        for fr in c["frames"]:
            if d in c["mirror"]:
                fr = mirrored(fr)
            full = fr if "body" in fr else CLIPS[c["base_on"]]["frames"][0]
            B = full["body"]
            ang = (round(B["pitch"], 1), round(B["roll"], 1), round(B["yaw"], 1))
            R = rot(ang[0], ang[2], ang[1])
            ctr = SHIFT + [B["f"], B["r"], B["z"]]
            bp = tuple(iround(v) for v in project(ctr, d))
            an = {k: tuple(iround(v) for v in project(R @ v0, d)) for k, v0 in rig.ANCHOR.items()}
            if "body" in fr:
                tr.setdefault("body", []).append(
                    [col.add("body", rig.body(d, *ang), an), ORIGIN[0] + bp[0], ORIGIN[1] + bp[1]]
                )
            for k, foot in fr.get("legs", {}).items():
                hip = ctr + R @ rig.ANCHOR[k]
                p = project(hip, d)
                sh = tuple(round(p[n] - bp[n] - an[k][n], 2) for n in (0, 1))
                rel = tuple(round(float(v), 2) for v in np.array(foot) + SHIFT - hip)
                far = project((rig.ANCHOR[k][0], rig.ANCHOR[k][1], 0), d)[1] / SE_ < -4 and k not in c["z"].get(d, {})
                tr.setdefault(k, []).append(
                    [col.add(k, rig.leg(d, k, rel, sh, far, (ang, (-an[k][0], -an[k][1])))), 0, 0]
                )
            if "tail" in fr:
                tr.setdefault("tail", []).append(
                    [col.add("tail", rig.tail(d, *(round(v, 2) for v in fr["tail"]))), 0, 0]
                )
            if "head" in fr:
                pose, off = fr["head"]
                off = tuple(round(v, 2) for v in off)
                tr.setdefault("neck", []).append([col.add("neck", rig.neck(d, off)), 0, 0])
                tr.setdefault("head", []).append([pose] + [iround(v) for v in project(off, d)])
            for ch in ("ears", "eyes", "mouth"):
                if ch in fr:
                    tr.setdefault(ch, []).append(fr[ch])
            if "fx" in fr:
                tr.setdefault("fx", []).append(col.add("fx", rig.fx(d, fr["fx"])) if fr["fx"] else None)
    return d, faces, tracks, col.reg


def build(out_dir: str | Path, make_preview: bool = True, run_test: bool = True) -> None:
    out = Path(out_dir)
    with Pool() as pool:
        res = pool.map(render_dir, list(DIRS), 1)
    _, atlas_json = assemble_character_atlas(
        dir_results=res,
        palette=rig.PALETTE,
        out_dir=out,
        name="dog",
        canvas=CANVAS,
        origin=ORIGIN,
        directions=list(DIRS),
        z_order=Z,
        channels=CHANNELS,
        face_parts=FACE_PARTS,
        clips=CLIPS,
        combos=COMBOS,
        atlas_width=1024,
    )
    _, _, baked = bake_character_frames(atlas_json, out, "dog", cols=64, edge_margin=1)
    if make_preview:
        anim_names = list(CLIPS) + list(COMBOS)
        build_preview_gif(
            baked,
            anim_names,
            ("S", "SE", "E", "NE", "N", "NW", "W", "SW"),
            out / "dog_preview.gif",
            canvas=CANVAS,
            cols=7,
        )
    if run_test:
        test_character_atlas(atlas_json, edge_margin=1)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the modular dog example atlas.")
    parser.add_argument("--out", default=str(HERE), help="Output directory for generated PNG/JSON/GIF files.")
    parser.add_argument("--no-preview", action="store_true", help="Skip generating dog_preview.gif.")
    parser.add_argument("--no-test", action="store_true", help="Skip overlay x base compatibility test.")
    args = parser.parse_args()
    build(args.out, make_preview=not args.no_preview, run_test=not args.no_test)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
