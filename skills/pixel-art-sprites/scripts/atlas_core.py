#!/usr/bin/env python3
"""Atlas packing, pixel-atlas v1 validation, modular character runtime, and preview builders."""

from __future__ import annotations

import argparse
import json
import re
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw

ALLOWED_TYPES = {"character", "tileset", "frames"}
REQUIRED_TERRAIN_SIDES = ("row_minus_1", "col_plus_1", "row_plus_1", "col_minus_1")


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def save_json(data: dict, path: str | Path) -> Path:
    """Write indented JSON keeping innermost lists and objects on a single line."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2)
    text = re.sub(r"[\[{][^\[\]{}]*[\]}]", lambda m: re.sub(r"\s*\n\s*", " ", m[0]), text)
    out.write_text(text + "\n", encoding="utf-8")
    return out


def pack_rects(
    items: dict[Any, tuple[int, int]],
    width: int,
    gap: int = 1,
) -> tuple[dict[Any, tuple[int, int]], int]:
    """Shelf-pack rectangles {key: (height, width)} into a sheet of fixed width."""
    pos: dict[Any, tuple[int, int]] = {}
    x = gap
    y = gap
    row = 0
    for key, (h, w) in sorted(items.items(), key=lambda q: (-q[1][0], -q[1][1])):
        if w + 2 * gap > width:
            raise ValueError(f"Item {key!r} with width {w} exceeds atlas width {width} (gap={gap})")
        if x + w + gap > width:
            x = gap
            y += row + gap
            row = 0
        pos[key] = (x, y)
        x += w + gap
        row = max(row, h)
    return pos, y + row + gap


def _check_alpha_binary(im: Image.Image, label: str, errors: list[str]) -> None:
    arr = np.asarray(im.convert("RGBA"))
    alphas = np.unique(arr[..., 3])
    bad = [int(a) for a in alphas if a not in (0, 255)]
    if bad:
        errors.append(f"{label}: alpha values must be 0 or 255 only, found {bad[:10]}")


# ---------- pixel-atlas v1 validator ----------
def validate_atlas(
    data: Any,
    base_dir: str | Path | None = None,
    check_image: bool = True,
) -> list[str]:
    """Validate a pixel-atlas v1 JSON object. Returns a list of error strings (empty = valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Top-level JSON value must be an object"]

    if data.get("format") != "pixel-atlas":
        errors.append(f"format must be 'pixel-atlas', got {data.get('format')!r}")
    if not _is_int(data.get("version")) or data.get("version") != 1:
        errors.append(f"version must be integer 1, got {data.get('version')!r}")
    atype = data.get("type")
    if atype not in ALLOWED_TYPES:
        errors.append(f"type must be one of {sorted(ALLOWED_TYPES)}, got {atype!r}")
        return errors
    image_name = data.get("image")
    if not isinstance(image_name, str) or not image_name:
        errors.append("image must be a non-empty filename string")

    img_obj: Image.Image | None = None
    if check_image and base_dir is not None and isinstance(image_name, str) and image_name:
        img_path = Path(base_dir) / image_name
        if not img_path.is_file():
            errors.append(f"Referenced image file does not exist: {img_path}")
        else:
            img_obj = Image.open(img_path).convert("RGBA")
            _check_alpha_binary(img_obj, image_name, errors)

    if atype == "character":
        _validate_character(data, img_obj, errors)
    elif atype == "tileset":
        _validate_tileset(data, img_obj, errors)
    elif atype == "frames":
        _validate_frames(data, img_obj, errors)
    return errors


def _validate_character(data: dict, img_obj: Image.Image | None, errors: list[str]) -> None:
    size = data.get("size")
    if not (isinstance(size, list) and len(size) == 2 and all(_is_int(v) and v > 0 for v in size)):
        errors.append(f"size must be [width>0, height>0], got {size!r}")
        sw = sh = 0
    else:
        sw, sh = size
        if img_obj is not None and list(img_obj.size) != size:
            errors.append(f"PNG size {list(img_obj.size)} does not match declared size {size}")

    canvas = data.get("canvas")
    if not (_is_int(canvas) and canvas > 0):
        errors.append(f"canvas must be a positive integer, got {canvas!r}")

    origin = data.get("origin")
    if not (isinstance(origin, list) and len(origin) == 2 and all(_is_int(v) for v in origin)):
        errors.append(f"origin must be [int, int], got {origin!r}")

    directions = data.get("directions")
    if not (isinstance(directions, list) and directions and all(isinstance(d, str) for d in directions)):
        errors.append("directions must be a non-empty list of strings")
        directions = []
    elif len(set(directions)) != len(directions):
        errors.append("directions must not contain duplicate names")

    z_order = data.get("z_order")
    if not isinstance(z_order, dict):
        errors.append("z_order must be an object mapping direction -> part list")
        z_order = {}
    else:
        for d in directions:
            order = z_order.get(d)
            if not (isinstance(order, list) and order and all(isinstance(p, str) for p in order)):
                errors.append(f"z_order[{d!r}] must be a non-empty list of part names")
            elif len(set(order)) != len(order):
                errors.append(f"z_order[{d!r}] contains duplicate part names")

    channels = data.get("channels")
    all_channel_parts: set[str] = set()
    if not isinstance(channels, dict):
        errors.append("channels must be an object mapping channel -> track list")
        channels = {}
    else:
        for ch, parts in channels.items():
            if not (isinstance(parts, list) and all(isinstance(p, str) for p in parts)):
                errors.append(f"channels[{ch!r}] must be a list of track names")
            else:
                all_channel_parts.update(parts)

    face_parts = data.get("face_parts")
    if not isinstance(face_parts, dict):
        errors.append("face_parts must be an object mapping part -> track name")
        face_parts = {}
    else:
        for part, trk in face_parts.items():
            if not isinstance(trk, str):
                errors.append(f"face_parts[{part!r}] must be a track name string")
            for d in directions:
                order = z_order.get(d)
                if isinstance(order, list) and part not in order:
                    errors.append(f"face_parts entry {part!r} missing from z_order[{d!r}]")

    sprites = data.get("sprites")
    if not isinstance(sprites, dict):
        errors.append("sprites must be an object")
        sprites = {}
    else:
        for sname, rect in sprites.items():
            if not isinstance(rect, dict):
                errors.append(f"sprites[{sname!r}] must be an object")
                continue
            for key in ("x", "y", "w", "h", "ox", "oy"):
                if not _is_int(rect.get(key)):
                    errors.append(f"sprites[{sname!r}].{key} must be an integer")
            if all(_is_int(rect.get(k)) for k in ("x", "y", "w", "h")):
                x, y, w, h = rect["x"], rect["y"], rect["w"], rect["h"]
                if w < 0 or h < 0 or x < 0 or y < 0:
                    errors.append(f"sprites[{sname!r}] has negative geometry: {x, y, w, h}")
                elif sw and sh and (x + w > sw or y + h > sh):
                    errors.append(f"sprites[{sname!r}] exceeds image bounds {sw}x{sh}")
            if "anchors" in rect:
                an = rect["anchors"]
                if not isinstance(an, dict):
                    errors.append(f"sprites[{sname!r}].anchors must be an object")
                else:
                    for ak, av in an.items():
                        if not (isinstance(av, list) and len(av) == 2 and all(_is_int(v) for v in av)):
                            errors.append(f"sprites[{sname!r}].anchors[{ak!r}] must be [int, int]")

    faces = data.get("faces")
    face_states: dict[str, set[str]] = {}
    if not isinstance(faces, dict):
        errors.append("faces must be an object")
        faces = {}
    else:
        for d in directions:
            dfaces = faces.get(d)
            if not isinstance(dfaces, dict):
                errors.append(f"faces[{d!r}] must be an object")
                continue
            for pose, entry in dfaces.items():
                if not isinstance(entry, dict):
                    errors.append(f"faces[{d!r}][{pose!r}] must be an object")
                    continue
                hs = entry.get("head")
                if hs not in sprites:
                    errors.append(f"faces[{d!r}][{pose!r}].head references missing sprite {hs!r}")
                for fp, trk in face_parts.items():
                    fmap = entry.get(fp)
                    if not isinstance(fmap, dict):
                        errors.append(f"faces[{d!r}][{pose!r}][{fp!r}] must be an object")
                        continue
                    face_states.setdefault(trk, set()).update(fmap.keys())
                    for st, sn in fmap.items():
                        if sn is not None and sn not in sprites:
                            errors.append(
                                f"faces[{d!r}][{pose!r}][{fp!r}][{st!r}] references missing sprite {sn!r}"
                            )

    face_tracks = set(face_parts.values())
    clips = data.get("clips")
    if not isinstance(clips, dict):
        errors.append("clips must be an object")
        clips = {}
    else:
        for cname, clip in clips.items():
            if not isinstance(clip, dict):
                errors.append(f"clips[{cname!r}] must be an object")
                continue
            kind = clip.get("kind")
            if kind not in ("base", "overlay"):
                errors.append(f"clips[{cname!r}].kind must be 'base' or 'overlay', got {kind!r}")
            if not isinstance(clip.get("loop"), bool):
                errors.append(f"clips[{cname!r}].loop must be a boolean")
            ms = clip.get("ms")
            if not (isinstance(ms, list) and ms and all(_is_int(v) and v > 0 for v in ms)):
                errors.append(f"clips[{cname!r}].ms must be a non-empty list of positive ints")
                nframes = 0
            else:
                nframes = len(ms)
            pb = clip.get("preview_base")
            if pb is not None:
                if pb not in clips or clips[pb].get("kind") != "base":
                    errors.append(f"clips[{cname!r}].preview_base must be null or a base clip name, got {pb!r}")
            z_ov = clip.get("z")
            if not isinstance(z_ov, dict):
                errors.append(f"clips[{cname!r}].z must be an object")
            else:
                for zd, zmap in z_ov.items():
                    if zd not in directions:
                        errors.append(f"clips[{cname!r}].z has unknown direction {zd!r}")
                    if not isinstance(zmap, dict):
                        errors.append(f"clips[{cname!r}].z[{zd!r}] must be an object")
                    else:
                        for zp, zv in zmap.items():
                            if not _is_num(zv):
                                errors.append(f"clips[{cname!r}].z[{zd!r}][{zp!r}] must be a number")
            tracks = clip.get("tracks")
            if not isinstance(tracks, dict):
                errors.append(f"clips[{cname!r}].tracks must be an object")
                continue
            for d in directions:
                dtr = tracks.get(d)
                if not isinstance(dtr, dict):
                    errors.append(f"clips[{cname!r}].tracks[{d!r}] must be an object")
                    continue
                for part, seq in dtr.items():
                    if not isinstance(seq, list):
                        errors.append(f"clips[{cname!r}].tracks[{d!r}][{part!r}] must be a list")
                        continue
                    if nframes and len(seq) != nframes:
                        errors.append(
                            f"clips[{cname!r}].tracks[{d!r}][{part!r}] has {len(seq)} entries, expected {nframes} (len(ms))"
                        )
                    for fi, val in enumerate(seq):
                        if part == "body":
                            if not (
                                isinstance(val, list)
                                and len(val) == 3
                                and val[0] in sprites
                                and isinstance(sprites[val[0]].get("anchors"), dict)
                                and _is_int(val[1])
                                and _is_int(val[2])
                            ):
                                errors.append(f"clips[{cname!r}].tracks[{d!r}].body[{fi}] invalid entry {val!r}")
                        elif part == "head":
                            dfaces = faces.get(d, {})
                            if not (
                                isinstance(val, list)
                                and len(val) == 3
                                and val[0] in dfaces
                                and _is_int(val[1])
                                and _is_int(val[2])
                            ):
                                errors.append(f"clips[{cname!r}].tracks[{d!r}].head[{fi}] invalid entry {val!r}")
                        elif part in face_tracks:
                            if not isinstance(val, str) or val not in face_states.get(part, set()):
                                errors.append(f"clips[{cname!r}].tracks[{d!r}][{part!r}][{fi}] unknown state {val!r}")
                        elif part == "fx":
                            if val is not None and val not in sprites:
                                errors.append(f"clips[{cname!r}].tracks[{d!r}].fx[{fi}] missing sprite {val!r}")
                        else:
                            if not (
                                isinstance(val, list)
                                and len(val) == 3
                                and (val[0] is None or val[0] in sprites)
                                and _is_int(val[1])
                                and _is_int(val[2])
                            ):
                                errors.append(
                                    f"clips[{cname!r}].tracks[{d!r}][{part!r}][{fi}] invalid entry {val!r}"
                                )

    combos = data.get("combos")
    if not isinstance(combos, dict):
        errors.append("combos must be an object")
    else:
        def _check_combo(name: str, stack: set[str]) -> None:
            if name in stack:
                errors.append(f"combos cycle detected involving {name!r}")
                return
            layers = combos[name]
            if not isinstance(layers, list):
                errors.append(f"combos[{name!r}] must be a list")
                return
            for entry in layers:
                if isinstance(entry, str):
                    if entry in clips:
                        continue
                    if entry in combos:
                        _check_combo(entry, stack | {name})
                    else:
                        errors.append(f"combos[{name!r}] references unknown clip or combo {entry!r}")
                elif isinstance(entry, dict):
                    cn = entry.get("clip")
                    if cn not in clips:
                        errors.append(f"combos[{name!r}] references unknown clip {cn!r}")
                    only = entry.get("only")
                    if not (isinstance(only, list) and all(isinstance(ch, str) and ch in channels for ch in only)):
                        errors.append(f"combos[{name!r}] has invalid 'only' channels: {only!r}")
                else:
                    errors.append(f"combos[{name!r}] has invalid layer entry {entry!r}")

        for combo_name in combos:
            _check_combo(combo_name, set())


def _validate_tileset(data: dict, img_obj: Image.Image | None, errors: list[str]) -> None:
    size = data.get("size")
    if not (isinstance(size, list) and len(size) == 2 and all(_is_int(v) and v > 0 for v in size)):
        errors.append(f"size must be [width>0, height>0], got {size!r}")
        sw = sh = 0
    else:
        sw, sh = size
        if img_obj is not None and list(img_obj.size) != size:
            errors.append(f"PNG size {list(img_obj.size)} does not match declared size {size}")

    cell = data.get("cell")
    if not (_is_int(cell) and cell > 0):
        errors.append(f"cell must be a positive integer, got {cell!r}")
    columns = data.get("columns")
    if not (_is_int(columns) and columns > 0):
        errors.append(f"columns must be a positive integer, got {columns!r}")

    grid = data.get("grid")
    if not isinstance(grid, dict):
        errors.append("grid must be an object")
    else:
        for key in ("tile_width", "tile_height", "wall_level", "foundation_height"):
            if not (_is_int(grid.get(key)) and grid[key] > 0):
                errors.append(f"grid.{key} must be a positive integer, got {grid.get(key)!r}")

    draw_order = data.get("draw_order")
    if not (isinstance(draw_order, list) and draw_order and all(isinstance(g, str) for g in draw_order)):
        errors.append("draw_order must be a non-empty list of group strings")
        draw_order = []

    ts = data.get("terrain_sides")
    if not isinstance(ts, dict):
        errors.append("terrain_sides must be an object")
    else:
        for side in REQUIRED_TERRAIN_SIDES:
            if not _is_int(ts.get(side)):
                errors.append(f"terrain_sides.{side} must be an integer")

    tiles = data.get("tiles")
    if not isinstance(tiles, dict) or not tiles:
        errors.append("tiles must be a non-empty object")
        return
    for name, tile in tiles.items():
        if not isinstance(tile, dict):
            errors.append(f"tiles[{name!r}] must be an object")
            continue
        for key in ("x", "y", "w", "h"):
            if not _is_int(tile.get(key)):
                errors.append(f"tiles[{name!r}].{key} must be an integer")
        if all(_is_int(tile.get(k)) for k in ("x", "y", "w", "h")):
            x, y, w, h = tile["x"], tile["y"], tile["w"], tile["h"]
            if w <= 0 or h <= 0 or x < 0 or y < 0 or (sw and sh and (x + w > sw or y + h > sh)):
                errors.append(f"tiles[{name!r}] rectangle {(x, y, w, h)} out of bounds for {sw}x{sh}")
        if tile.get("group") not in draw_order:
            errors.append(f"tiles[{name!r}].group {tile.get('group')!r} not in draw_order")
        if "raise" in tile and not _is_int(tile["raise"]):
            errors.append(f"tiles[{name!r}].raise must be an integer")
        if "y_sort" in tile and not _is_int(tile["y_sort"]):
            errors.append(f"tiles[{name!r}].y_sort must be an integer")
        if "solid" in tile:
            polys = tile["solid"]
            if not isinstance(polys, list):
                errors.append(f"tiles[{name!r}].solid must be a list of polygons")
            else:
                for pi, poly in enumerate(polys):
                    if not (
                        isinstance(poly, list)
                        and len(poly) >= 6
                        and len(poly) % 2 == 0
                        and all(_is_num(v) for v in poly)
                    ):
                        errors.append(f"tiles[{name!r}].solid[{pi}] must have even >=6 numbers")
        if "terrain" in tile:
            ter = tile["terrain"]
            if not (
                isinstance(ter, dict)
                and isinstance(ter.get("name"), str)
                and bool(ter["name"])
                and _is_int(ter.get("sides"))
                and 0 <= ter["sides"] <= 15
            ):
                errors.append(f"tiles[{name!r}].terrain invalid: {ter!r}")


def _validate_frames(data: dict, img_obj: Image.Image | None, errors: list[str]) -> None:
    fs = data.get("frame_size")
    if not (_is_int(fs) and fs > 0):
        errors.append(f"frame_size must be a positive integer, got {fs!r}")
        fs = 0
    cols = data.get("columns")
    if not (_is_int(cols) and cols > 0):
        errors.append(f"columns must be a positive integer, got {cols!r}")
        cols = 0
    origin = data.get("origin")
    if not (isinstance(origin, list) and len(origin) == 2 and all(_is_int(v) for v in origin)):
        errors.append(f"origin must be [int, int], got {origin!r}")

    anims = data.get("animations")
    if not isinstance(anims, dict) or not anims:
        errors.append("animations must be a non-empty object")
        return

    max_index = -1
    for name, anim in anims.items():
        if not isinstance(anim, dict):
            errors.append(f"animations[{name!r}] must be an object")
            continue
        if not isinstance(anim.get("loop"), bool):
            errors.append(f"animations[{name!r}].loop must be a boolean")
        dirs = anim.get("directions")
        if not isinstance(dirs, dict) or not dirs:
            errors.append(f"animations[{name!r}].directions must be a non-empty object")
            continue
        for d, seq in dirs.items():
            if not (isinstance(seq, list) and seq):
                errors.append(f"animations[{name!r}].directions[{d!r}] must be a non-empty list")
                continue
            for fi, entry in enumerate(seq):
                if not (
                    isinstance(entry, list)
                    and len(entry) == 2
                    and _is_int(entry[0])
                    and entry[0] >= 0
                    and _is_int(entry[1])
                    and entry[1] > 0
                ):
                    errors.append(f"animations[{name!r}].directions[{d!r}][{fi}] invalid entry {entry!r}")
                else:
                    max_index = max(max_index, entry[0])

    if img_obj is not None and fs and cols and max_index >= 0:
        iw, ih = img_obj.size
        fx = (max_index % cols) * fs
        fy = (max_index // cols) * fs
        if fx + fs > iw or fy + fs > ih:
            errors.append(
                f"Frame index {max_index} at {(fx, fy)} exceeds PNG size {iw}x{ih} (frame_size={fs}, columns={cols})"
            )


def validate_atlas_file(json_path: str | Path, check_image: bool = True) -> dict:
    """Load and validate a pixel-atlas v1 JSON file, raising ValueError on any error."""
    path = Path(json_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_atlas(data, base_dir=path.parent, check_image=check_image)
    if errors:
        joined = "\n  - ".join(errors)
        raise ValueError(f"Invalid pixel-atlas {path}:\n  - {joined}")
    return data


# ---------- modular character runtime ----------
class CharacterAtlas:
    """Generic runtime that composites any pixel-atlas v1 JSON of type 'character'."""

    def __init__(self, atlas_json_path: str | Path) -> None:
        self.path = Path(atlas_json_path)
        self.data: dict = json.loads(self.path.read_text(encoding="utf-8"))
        self.png: Image.Image = Image.open(self.path.parent / self.data["image"]).convert("RGBA")
        self.channels: dict[str, list[str]] = self.data["channels"]
        self.face_parts: dict[str, str] = self.data["face_parts"]

    def layers(self, spec: str | list) -> list[dict]:
        """Expand a comma-separated string, combo name, or layer list into [{'clip', ...}]."""
        if isinstance(spec, str):
            spec = spec.split(",")
        out: list[dict] = []
        combos = self.data["combos"]
        for entry in spec:
            if isinstance(entry, str) and entry in combos:
                out.extend(self.layers(combos[entry]))
            else:
                out.append({"clip": entry} if isinstance(entry, str) else entry)
        return out

    @staticmethod
    def frame_at(clip: dict, t: float) -> int:
        """Return frame index for clip at time t (milliseconds)."""
        ms = clip["ms"]
        total = sum(ms)
        rem = t % total if clip["loop"] else min(t, total - 1)
        for i, dur in enumerate(ms):
            if rem < dur:
                return i
            rem -= dur
        return len(ms) - 1

    def render(self, spec: str | list, d: str, t: float, speed: list[float] | None = None) -> Image.Image:
        """Composite layers at time t (ms) for direction d."""
        order: list[str] = self.data["z_order"][d]
        order_idx = {p: i for i, p in enumerate(order)}
        pick: dict[str, Any] = {}
        z: dict[str, float] = {}
        for n, layer in enumerate(self.layers(spec)):
            clip = self.data["clips"][layer["clip"]]
            frame = self.frame_at(clip, t * (speed[n] if speed else 1.0))
            allowed = {p for ch in layer.get("only", self.channels) for p in self.channels[ch]}
            clip_z = clip.get("z", {}).get(d, {})
            for part, track in clip["tracks"][d].items():
                if part in allowed:
                    pick[part] = track[frame]
                    z[part] = clip_z.get(part, order_idx.get(part, 0))
        if "body" not in pick:
            raise ValueError(f"Layers {spec!r} do not include a 'body' track")

        canvas = self.data["canvas"]
        img = Image.new("RGBA", (canvas, canvas))
        b_sprite, bx, by = pick["body"]
        anchors: dict[str, list[int]] = self.data["sprites"][b_sprite]["anchors"]
        draw: list[tuple[float, str, int, int]] = [(z["body"], b_sprite, bx, by)]
        for part, (ax, ay) in anchors.items():
            if part in pick:
                s, x, y = pick[part]
                if s is not None:
                    draw.append((z[part], s, bx + ax + x, by + ay + y))
        if "head" in pick:
            pose, x, y = pick["head"]
            nx, ny = anchors.get("neck", (0, 0))
            hx, hy = bx + nx + x, by + ny + y
            face = self.data["faces"][d][pose]
            if face["head"] is not None:
                draw.append((z["head"], face["head"], hx, hy))
            for fp, trk in self.face_parts.items():
                if trk in pick:
                    fsprite = face[fp][pick[trk]]
                    if fsprite is not None:
                        draw.append((order_idx[fp], fsprite, hx, hy))
            if "fx" in pick and pick["fx"] is not None:
                draw.append((z["fx"], pick["fx"], hx, hy))
        sprites = self.data["sprites"]
        for _, sname, x, y in sorted(draw, key=lambda q: q[0]):
            r = sprites[sname]
            if r["w"] > 0 and r["h"] > 0:
                crop = self.png.crop((r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]))
                img.alpha_composite(crop, (x + r["ox"], y + r["oy"]))
        return img

    def bake(self, spec: str | list, d: str) -> list[tuple[Image.Image, int]]:
        """Flatten layered clips to [(image, ms)], retiming overlays to a whole loop multiple."""
        layer_clips = [self.data["clips"][l["clip"]] for l in self.layers(spec)]
        totals = [sum(c["ms"]) for c in layer_clips]
        T = totals[0]
        while T < max(totals) * 0.75:
            T += totals[0]
        speed = [1.0] + [max(1, round(T / tot)) * tot / T for tot in totals[1:]]
        cuts = {0, T}
        for clip, spd, _ in zip(layer_clips, speed, totals):
            t = 0
            while t < T * spd - 0.5:
                for dur in clip["ms"]:
                    t += dur
                    if t < T * spd - 0.5:
                        cuts.add(round(t / spd / 10) * 10)
        cuts_sorted = sorted(cuts)
        out: list[tuple[Image.Image, int]] = []
        for a, b in zip(cuts_sorted, cuts_sorted[1:]):
            im = self.render(spec, d, a + min(5, (b - a) / 2), speed)
            if out and out[-1][0].tobytes() == im.tobytes():
                out[-1] = (im, out[-1][1] + (b - a))
            else:
                out.append((im, b - a))
        return out

    def default_anims(self) -> dict[str, list]:
        """Return mapping of all clip names (with preview_base) plus all combo names."""
        out: dict[str, list] = {
            name: ([c["preview_base"]] if c.get("preview_base") else []) + [name]
            for name, c in self.data["clips"].items()
        }
        out.update(self.data["combos"])
        return out


# ---------- character build helpers ----------
class SpriteCollector:
    """Crops, checks render-window margins, and deduplicates sprites within one direction."""

    def __init__(self, direction: str, w: int) -> None:
        self.direction = direction
        self.w = w
        self.reg: dict[str, tuple[np.ndarray, int, int, dict[str, list[int]] | None]] = {}
        self._names: dict[tuple, str] = {}
        self._counts: dict[str, int] = {}

    def add(
        self,
        part: str,
        img: np.ndarray,
        anchors: dict[str, tuple[int, int] | list[int]] | None = None,
    ) -> str | None:
        """Crop img to non-zero pixels, check margins, and return its sprite ID (or None if empty)."""
        ys, xs = np.nonzero(img)
        if len(ys):
            y0, y1 = int(ys.min()), int(ys.max())
            x0, x1 = int(xs.min()), int(xs.max())
            if not (y0 > 0 and x0 > 0 and y1 < 2 * self.w - 1 and x1 < 2 * self.w - 1):
                raise AssertionError(f"{part} {self.direction}: part leaves its render window")
            crop = img[y0:y1 + 1, x0:x1 + 1]
        else:
            if not anchors:
                return None
            y0 = x0 = self.w
            crop = img[:0, :0]
        norm_anchors = {k: [int(v[0]), int(v[1])] for k, v in anchors.items()} if anchors else None
        key = (part, crop.shape, crop.tobytes(), x0, y0, json.dumps(norm_anchors, sort_keys=True))
        if key not in self._names:
            idx = self._counts.get(part, 0)
            self._counts[part] = idx + 1
            sname = f"{part}/{self.direction}/{idx:02d}"
            self._names[key] = sname
            self.reg[sname] = (crop.copy(), x0 - self.w, y0 - self.w, norm_anchors)
        return self._names[key]


def expand_z_order(
    base_z: dict[str, list[str]],
    face_parts: list[str],
    fx_part: str | None = "fx",
    swap_map: dict[str, str] | None = None,
    mirror_pairs: tuple[tuple[str, str], ...] = (("SW", "SE"), ("W", "E"), ("NW", "NE")),
    head_part: str = "head",
) -> dict[str, list[str]]:
    """Mirror base z-orders to opposite directions and splice face/fx parts right after head."""
    orders = {d: list(parts) for d, parts in base_z.items()}
    smap = swap_map or {}
    for dst, src in mirror_pairs:
        if dst not in orders and src in orders:
            orders[dst] = [smap.get(p, p) for p in orders[src]]
    tail = list(face_parts) + ([fx_part] if fx_part else [])
    return {
        d: [q for p in parts for q in (([p] + tail) if p == head_part else [p])]
        for d, parts in orders.items()
    }


def resolve_z_overrides(
    z_order: dict[str, list[str]],
    clip_z: dict[str, dict[str, str | int | float]],
) -> dict[str, dict[str, int | float]]:
    """Convert symbolic z overrides ({dir: {part: target_part}}) to numeric indices (+0.5)."""
    out: dict[str, dict[str, int | float]] = {}
    for d, overrides in clip_z.items():
        order = z_order[d]
        out[d] = {
            part: (order.index(target) + 0.5 if isinstance(target, str) else target)
            for part, target in overrides.items()
        }
    return out


def assemble_character_atlas(
    dir_results: list[tuple[str, dict, dict, dict]],
    palette,
    out_dir: str | Path,
    name: str,
    canvas: int,
    origin: list[int] | tuple[int, int],
    directions: list[str] | tuple[str, ...],
    z_order: dict[str, list[str]],
    channels: dict[str, list[str]],
    face_parts: dict[str, str],
    clips: dict[str, dict],
    combos: dict[str, list],
    atlas_width: int = 1024,
) -> tuple[Path, Path]:
    """Deduplicate rendered sprites across directions, shelf-pack PNG, write & validate JSON."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sprites_ref: dict[str, tuple[tuple, int, int, dict | None]] = {}
    uniq: dict[tuple, np.ndarray] = {}
    for *_, reg in dir_results:
        for sname, (crop, ox, oy, an) in reg.items():
            key = (crop.shape, crop.tobytes())
            uniq[key] = crop
            sprites_ref[sname] = (key, ox, oy, an)

    pos, height = pack_rects({k: k[0] for k in uniq}, atlas_width, gap=1)
    sheet = np.zeros((height, atlas_width), dtype=np.uint8)
    for key, (x, y) in pos.items():
        h, w = key[0]
        if h and w:
            sheet[y:y + h, x:x + w] = uniq[key]

    png_name = f"{name}_atlas.png"
    json_name = f"{name}_atlas.json"
    png_path = out / png_name
    json_path = out / json_name
    Image.fromarray(palette.to_rgba(sheet)).save(png_path, optimize=True)

    tracks_by_clip = {
        cname: {d: t[cname] for d, _, t, _ in dir_results}
        for cname in clips
    }
    data = {
        "format": "pixel-atlas",
        "version": 1,
        "type": "character",
        "image": png_name,
        "size": [atlas_width, height],
        "canvas": canvas,
        "origin": [int(origin[0]), int(origin[1])],
        "directions": list(directions),
        "z_order": z_order,
        "channels": channels,
        "face_parts": face_parts,
        "combos": combos,
        "clips": {
            cname: {
                "kind": c["kind"],
                "loop": c["loop"],
                "ms": c["ms"],
                "preview_base": c["base_on"],
                "z": resolve_z_overrides(z_order, c.get("z", {})),
                "tracks": tracks_by_clip[cname],
            }
            for cname, c in clips.items()
        },
        "faces": {d: f for d, f, _, _ in dir_results},
        "sprites": {
            sname: {
                "x": pos[k][0],
                "y": pos[k][1],
                "w": k[0][1],
                "h": k[0][0],
                "ox": ox,
                "oy": oy,
                **({"anchors": an} if an is not None else {}),
            }
            for sname, (k, ox, oy, an) in sprites_ref.items()
        },
    }
    save_json(data, json_path)
    validate_atlas_file(json_path)
    print(f"atlas {atlas_width}x{height}, {len(sprites_ref)} sprites, {len(uniq)} unique images")
    return png_path, json_path


def _bake_worker(args: tuple[str, str]) -> tuple[str, dict[str, list[tuple[bytes, int]]]]:
    atlas_path, d = args
    atlas = CharacterAtlas(atlas_path)
    return d, {
        name: [(im.tobytes(), ms) for im, ms in atlas.bake(spec, d)]
        for name, spec in atlas.default_anims().items()
    }


def bake_character_frames(
    atlas_json_path: str | Path,
    out_dir: str | Path,
    name: str,
    cols: int = 64,
    edge_margin: int = 1,
    workers: int | None = None,
) -> tuple[Path, Path, dict[str, dict[str, list[tuple[Image.Image, int]]]]]:
    """Bake all clips and combos into a flattened frames sprite sheet and validate edge margins."""
    atlas_path = Path(atlas_json_path)
    atlas = CharacterAtlas(atlas_path)
    data = atlas.data
    canvas = data["canvas"]
    directions = data["directions"]
    anims = atlas.default_anims()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    tasks = [(str(atlas_path), d) for d in directions]
    if workers == 1:
        raw_res = [_bake_worker(t) for t in tasks]
    else:
        with Pool(processes=workers) as pool:
            raw_res = pool.map(_bake_worker, tasks, 1)

    baked_by_dir: dict[str, dict[str, list[tuple[Image.Image, int]]]] = {
        d: {
            aname: [(Image.frombytes("RGBA", (canvas, canvas), raw), ms) for raw, ms in seq]
            for aname, seq in anim_map.items()
        }
        for d, anim_map in raw_res
    }

    uniq: dict[bytes, int] = {}
    meta: dict[str, dict] = {}
    bad: list[tuple[str, str, Any]] = []
    for aname in anims:
        loop = data["clips"][aname]["loop"] if aname in data["clips"] else True
        meta[aname] = {"loop": loop, "directions": {}}
        for d in directions:
            frames_meta = []
            for im, ms in baked_by_dir[d][aname]:
                bb = im.getbbox()
                if bb is None:
                    bad.append((aname, d, None))
                elif min(bb[:2]) < edge_margin or max(bb[2:]) > canvas - edge_margin:
                    bad.append((aname, d, bb))
                raw = im.tobytes()
                idx = uniq.setdefault(raw, len(uniq))
                frames_meta.append([idx, int(ms)])
            meta[aname]["directions"][d] = frames_meta

    if bad:
        raise AssertionError(f"frames touch the canvas edge: {bad}")

    rows = -(-len(uniq) // cols)
    sheet = Image.new("RGBA", (cols * canvas, rows * canvas))
    for raw, idx in uniq.items():
        sheet.paste(Image.frombytes("RGBA", (canvas, canvas), raw), ((idx % cols) * canvas, (idx // cols) * canvas))

    alpha_errors: list[str] = []
    _check_alpha_binary(sheet, f"{name}_frames.png", alpha_errors)
    if alpha_errors:
        raise AssertionError("; ".join(alpha_errors))

    png_name = f"{name}_frames.png"
    json_name = f"{name}_frames.json"
    png_path = out / png_name
    json_path = out / json_name
    sheet.save(png_path, optimize=True)
    save_json(
        {
            "format": "pixel-atlas",
            "version": 1,
            "type": "frames",
            "image": png_name,
            "frame_size": canvas,
            "columns": cols,
            "origin": data["origin"],
            "frame_format": f"[index, ms]; x = index % columns * {canvas}, y = index // columns * {canvas}",
            "animations": meta,
        },
        json_path,
    )
    validate_atlas_file(json_path)
    print(f"frames {sheet.size}, {len(uniq)} unique frames, {len(meta)} animations")
    return png_path, json_path, baked_by_dir


def test_character_atlas(atlas_json_path: str | Path, edge_margin: int = 1) -> dict:
    """Validate character JSON and render every overlay on every base in every direction."""
    data = validate_atlas_file(atlas_json_path)
    atlas = CharacterAtlas(atlas_json_path)
    canvas = data["canvas"]
    for cname, clip in data["clips"].items():
        for d in data["directions"]:
            if not all(len(t) == len(clip["ms"]) for t in clip["tracks"][d].values()):
                raise AssertionError(f"Track length mismatch in {(cname, d)}")
    bases = [n for n, c in data["clips"].items() if c["kind"] == "base"]
    overlays = [n for n, c in data["clips"].items() if c["kind"] == "overlay"]
    colors: set[tuple[int, int, int, int]] = set()
    edge: set[tuple[str, str]] = set()
    count = 0
    for b in bases:
        for o in overlays:
            ms = data["clips"][o]["ms"]
            for d in data["directions"]:
                for i in range(len(ms)):
                    im = atlas.render([b, o], d, sum(ms[:i]))
                    count += 1
                    col_list = im.getcolors(maxcolors=canvas * canvas)
                    if col_list is None:
                        raise AssertionError(f"Too many colors in {(b, o, d, i)}")
                    colors |= {rgba for _, rgba in col_list}
                    bb = im.getbbox()
                    if bb is None:
                        raise AssertionError(f"Empty composite for {(b, o, d, i)}")
                    x0, y0, x1, y1 = bb
                    if x0 < edge_margin or y0 < edge_margin or x1 > canvas - edge_margin or y1 > canvas - edge_margin:
                        edge.add((b, o))
    bad_alpha = [c for c in colors if c[3] not in (0, 255)]
    if bad_alpha:
        raise AssertionError(f"semi-transparent pixels found: {bad_alpha[:10]}")
    edge_sorted = sorted(edge)
    num_colors = len([c for c in colors if c[3] == 255])
    print(f"{count} composites ok, {len(bases)} bases x {len(overlays)} overlays, {num_colors} colors")
    print("pairs that reach the canvas edge:", edge_sorted)
    return {
        "composites": count,
        "bases": len(bases),
        "overlays": len(overlays),
        "colors": num_colors,
        "edge_pairs": edge_sorted,
    }


# ---------- tileset export ----------
def export_tileset(
    tiles: dict[str, tuple[np.ndarray, str]],
    palette,
    game_data_fn: Callable[[str], dict],
    out_dir: str | Path,
    name: str,
    draw_order: list[str],
    cell: int = 64,
    cols: int = 16,
    grid: dict[str, int] | None = None,
    terrain_sides: dict[str, int] | None = None,
    placement: str | None = None,
) -> tuple[Path, Path]:
    """Pack isometric tiles into a PNG sheet, write pixel-atlas v1 JSON, and validate it."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    order = [tname for grp in draw_order for tname in tiles if tiles[tname][1] == grp]
    if len(order) != len(tiles):
        missing = sorted(set(tiles) - set(order))
        raise ValueError(f"Tiles with group not in draw_order: {missing}")
    rows = -(-len(order) // cols)
    sheet = Image.new("RGBA", (cols * cell, rows * cell))
    tiles_meta: dict[str, dict] = {}
    for i, tname in enumerate(order):
        x, y = (i % cols) * cell, (i // cols) * cell
        arr, grp = tiles[tname]
        sheet.paste(palette.to_image(arr), (x, y))
        tiles_meta[tname] = {"x": x, "y": y, "w": cell, "h": cell, "group": grp, **game_data_fn(tname)}

    png_name = f"{name}.png"
    json_name = f"{name}.json"
    png_path = out / png_name
    json_path = out / json_name
    sheet.save(png_path, optimize=True)

    meta_grid = grid or {
        "tile_width": cell,
        "tile_height": cell // 2,
        "wall_level": 28,
        "foundation_height": 8,
    }
    meta_sides = terrain_sides or {
        "row_minus_1": 1,
        "col_plus_1": 2,
        "row_plus_1": 4,
        "col_minus_1": 8,
    }
    payload: dict[str, Any] = {
        "format": "pixel-atlas",
        "version": 1,
        "type": "tileset",
        "image": png_name,
        "size": list(sheet.size),
        "cell": cell,
        "columns": cols,
        "grid": meta_grid,
        "draw_order": draw_order,
        "terrain_sides": meta_sides,
        "tiles": tiles_meta,
    }
    if placement:
        payload["placement"] = placement
    save_json(payload, json_path)
    validate_atlas_file(json_path)
    col_list = sheet.getcolors(maxcolors=9999)
    n_colors = (len(col_list) - 1) if col_list else -1
    print(f"{png_name} {sheet.size}, {len(order)} tiles, {n_colors} colors")
    return png_path, json_path


# ---------- preview GIF and contact sheet ----------
def _labeled_grid(
    cells: list[Image.Image],
    labels: list[str],
    cols: int,
    canvas: int = 64,
    bg: str = "#7fa86a",
    scale: int = 2,
) -> Image.Image:
    rows = -(-len(cells) // cols)
    cell_h = canvas + 8
    grid_img = Image.new("RGBA", (cols * canvas, rows * cell_h), bg)
    for i, cell in enumerate(cells):
        grid_img.alpha_composite(cell, ((i % cols) * canvas, (i // cols) * cell_h + 8))
    grid_img = grid_img.resize((grid_img.width * scale, grid_img.height * scale), Image.Resampling.NEAREST)
    dr = ImageDraw.Draw(grid_img)
    for i, label in enumerate(labels):
        dr.text(
            ((i % cols) * canvas * scale + canvas * scale // 2, (i // cols) * cell_h * scale + 9),
            label,
            fill="#1c2a18",
            anchor="mm",
        )
    return grid_img


def build_preview_gif(
    baked_by_dir: dict[str, dict[str, list[tuple[Image.Image, int]]]],
    anim_names: list[str],
    directions: list[str] | tuple[str, ...],
    out_path: str | Path,
    canvas: int = 64,
    cols: int = 7,
    step: int = 50,
    per_dir: int = 1800,
    bg: str = "#7fa86a",
    scale: int = 2,
) -> Path:
    """Build an animated multi-cell preview GIF cycling through all directions."""
    def _at(seq: list[tuple[Image.Image, int]], t: int) -> Image.Image:
        t %= sum(m for _, m in seq)
        for im, dur in seq:
            if t < dur:
                return im
            t -= dur
        return seq[-1][0]

    frames: list[Image.Image] = []
    for d in directions:
        for t in range(0, per_dir, step):
            cells = [_at(baked_by_dir[d][n], t) for n in anim_names]
            frames.append(_labeled_grid(cells, anim_names, cols, canvas=canvas, bg=bg, scale=scale).convert("RGB"))
    pal = frames[0].quantize(64, dither=0)
    frames = [f.quantize(palette=pal, dither=0) for f in frames]
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=step, loop=0, optimize=False)
    print(f"preview {frames[0].size}, {len(frames)} frames")
    return out


def build_contact_sheet(
    atlas_or_path: CharacterAtlas | str | Path,
    names: list[str],
    dirs: list[str],
    out_path: str | Path,
    scale: int = 4,
    max_frames: int = 8,
    bg: str = "#7fa86a",
    label_rows: bool = True,
) -> Path:
    """Create a contact sheet (1 row per animation/direction, 1 column per frame) for visual QA."""
    atlas = atlas_or_path if isinstance(atlas_or_path, CharacterAtlas) else CharacterAtlas(atlas_or_path)
    canvas = atlas.data["canvas"]
    specs = atlas.default_anims()
    rows: list[tuple[str, list[Image.Image]]] = []
    for name in names:
        spec = specs[name] if name in specs else name
        for d in dirs:
            frames = [im for im, _ in atlas.bake(spec, d)][:max_frames]
            rows.append((f"{name} {d}", frames))
    max_cols = max(len(fr) for _, fr in rows)
    grid_img = Image.new("RGBA", (canvas * max_cols, canvas * len(rows)), bg)
    for y, (_, frames) in enumerate(rows):
        for x, im in enumerate(frames):
            grid_img.alpha_composite(im, (x * canvas, y * canvas))
    grid_img = grid_img.resize((grid_img.width * scale, grid_img.height * scale), Image.Resampling.NEAREST)
    if label_rows:
        gutter = 128
        sheet = Image.new("RGBA", (gutter + grid_img.width, grid_img.height), bg)
        sheet.paste(grid_img, (gutter, 0))
        dr = ImageDraw.Draw(sheet)
        for y, (lbl, _) in enumerate(rows):
            dr.text((10, y * canvas * scale + canvas * scale // 2), lbl, fill="#1c2a18", anchor="lm")
    else:
        sheet = grid_img
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(f"contact {sheet.size}: {out}")
    return out


# ---------- CLI ----------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tools for pixel-atlas v1 character and tileset atlases.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate a pixel-atlas v1 JSON file.")
    p_val.add_argument("json_path", help="Path to the pixel-atlas JSON file.")
    p_val.add_argument("--no-image", action="store_true", help="Skip PNG existence, size, and alpha checks.")

    p_test = sub.add_parser("test", help="Test every overlay on every base in every direction.")
    p_test.add_argument("json_path", help="Path to a character pixel-atlas JSON file.")
    p_test.add_argument("--edge-margin", type=int, default=1, help="Minimum transparent pixel margin.")

    p_con = sub.add_parser("contact", help="Render a contact sheet PNG for visual inspection.")
    p_con.add_argument("json_path", help="Path to a character pixel-atlas JSON file.")
    p_con.add_argument("names", help="Comma-separated clip or combo names.")
    p_con.add_argument("dirs", help="Comma-separated directions, e.g. S,E,N,SE.")
    p_con.add_argument("out_png", help="Output PNG path.")
    p_con.add_argument("--scale", type=int, default=4)
    p_con.add_argument("--max-frames", type=int, default=8)
    p_con.add_argument("--bg", default="#7fa86a")
    p_con.add_argument("--no-labels", action="store_true")

    p_ren = sub.add_parser("render", help="Render a clip/combo specification to an animated GIF.")
    p_ren.add_argument("json_path", help="Path to a character pixel-atlas JSON file.")
    p_ren.add_argument("spec", help="Comma-separated clip/combo spec, e.g. walk,pant,wag.")
    p_ren.add_argument("direction", help="Direction name, e.g. SE.")
    p_ren.add_argument("out_gif", help="Output GIF path.")
    p_ren.add_argument("--scale", type=int, default=4)

    args = parser.parse_args(argv)
    if args.cmd == "validate":
        validate_atlas_file(args.json_path, check_image=not args.no_image)
        print(f"VALID: {args.json_path}")
        return 0
    if args.cmd == "test":
        test_character_atlas(args.json_path, edge_margin=args.edge_margin)
        return 0
    if args.cmd == "contact":
        build_contact_sheet(
            args.json_path,
            [n.strip() for n in args.names.split(",") if n.strip()],
            [d.strip() for d in args.dirs.split(",") if d.strip()],
            args.out_png,
            scale=args.scale,
            max_frames=args.max_frames,
            bg=args.bg,
            label_rows=not args.no_labels,
        )
        return 0
    if args.cmd == "render":
        atlas = CharacterAtlas(args.json_path)
        canvas = atlas.data["canvas"]
        frames = atlas.bake(args.spec, args.direction)
        big = [im.resize((canvas * args.scale, canvas * args.scale), Image.Resampling.NEAREST) for im, _ in frames]
        out = Path(args.out_gif)
        out.parent.mkdir(parents=True, exist_ok=True)
        big[0].save(
            out,
            save_all=True,
            append_images=big[1:],
            duration=[m for _, m in frames],
            loop=0,
            disposal=2,
        )
        print(f"rendered {len(frames)} frames: {out}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
