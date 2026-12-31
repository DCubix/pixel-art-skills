#!/usr/bin/env python3
"""Zero-dependency exporters for CompiledModel: glTF 2.0 .glb, .obj/.mtl, .bbmodel, .pxt, and UV guide."""

from __future__ import annotations

import base64
import io
import json
import math
import struct
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from p3d_core import (
    CompiledModel,
    det_uuid,
    euler_xyz_to_quat,
    rgba_to_hex,
    srgb_to_linear,
    v_add,
    v_scale,
)

GLB_MAGIC = 0x46546C67
GLB_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _image_png_bytes(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _pad4(data: bytes, fill: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


# ---------------------------------------------------------------------------
# glTF 2.0 Binary (.glb) Exporter
# ---------------------------------------------------------------------------

def build_glb_bytes(model: CompiledModel, include_outline: bool | None = None) -> bytes:
    use_outline = model.outline_enabled if include_outline is None else include_outline
    scale = model.unit_scale
    bin_buf = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    extensions_used: set[str] = set()

    def add_bytes(raw: bytes, target: int | None = None) -> int:
        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)
        offset = len(bin_buf)
        bin_buf.extend(raw)
        bv: dict[str, Any] = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw)}
        if target is not None:
            bv["target"] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    def add_vec3_accessor(vecs: list[tuple[float, float, float]], target: int | None = 34962, with_minmax: bool = False) -> int:
        raw = bytearray()
        mn = [1e30, 1e30, 1e30]
        mx = [-1e30, -1e30, -1e30]
        for x, y, z in vecs:
            raw.extend(struct.pack("<fff", x, y, z))
            if with_minmax:
                if x < mn[0]: mn[0] = x
                if y < mn[1]: mn[1] = y
                if z < mn[2]: mn[2] = z
                if x > mx[0]: mx[0] = x
                if y > mx[1]: mx[1] = y
                if z > mx[2]: mx[2] = z
        bv_idx = add_bytes(bytes(raw), target)
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "componentType": 5126,  # FLOAT
            "count": len(vecs),
            "type": "VEC3",
        }
        if with_minmax and vecs:
            acc["min"] = [round(v, 6) for v in mn]
            acc["max"] = [round(v, 6) for v in mx]
        idx = len(accessors)
        accessors.append(acc)
        return idx

    def add_vec4_accessor(vecs: list[tuple[float, float, float, float]]) -> int:
        raw = bytearray()
        for x, y, z, w in vecs:
            raw.extend(struct.pack("<ffff", x, y, z, w))
        bv_idx = add_bytes(bytes(raw), None)
        idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx,
            "componentType": 5126,
            "count": len(vecs),
            "type": "VEC4",
        })
        return idx

    def add_vec2_accessor(vecs: list[tuple[float, float]], target: int | None = 34962) -> int:
        raw = bytearray()
        for u, v in vecs:
            raw.extend(struct.pack("<ff", u, v))
        bv_idx = add_bytes(bytes(raw), target)
        idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx,
            "componentType": 5126,
            "count": len(vecs),
            "type": "VEC2",
        })
        return idx

    def add_scalar_accessor(vals: list[float]) -> int:
        raw = bytearray()
        for v in vals:
            raw.extend(struct.pack("<f", v))
        bv_idx = add_bytes(bytes(raw), None)
        idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx,
            "componentType": 5126,
            "count": len(vals),
            "type": "SCALAR",
            "min": [round(min(vals), 6)] if vals else [0.0],
            "max": [round(max(vals), 6)] if vals else [0.0],
        })
        return idx

    def add_index_accessor(indices: list[int]) -> int:
        max_i = max(indices) if indices else 0
        if max_i < 65535:
            raw = struct.pack(f"<{len(indices)}H", *indices)
            ctype = 5123  # UNSIGNED_SHORT
        else:
            raw = struct.pack(f"<{len(indices)}I", *indices)
            ctype = 5125  # UNSIGNED_INT
        bv_idx = add_bytes(raw, 34963)
        idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx,
            "componentType": ctype,
            "count": len(indices),
            "type": "SCALAR",
        })
        return idx

    # Images, sampler, textures
    samplers = [{
        "magFilter": 9728,  # NEAREST
        "minFilter": 9728,  # NEAREST
        "wrapS": 33071,     # CLAMP_TO_EDGE
        "wrapT": 33071,     # CLAMP_TO_EDGE
    }]

    atlas_bytes = _image_png_bytes(model.atlas_im)
    atlas_bv = add_bytes(atlas_bytes, None)
    images = [{"bufferView": atlas_bv, "mimeType": "image/png", "name": f"{model.name}_atlas"}]
    textures = [{"sampler": 0, "source": 0}]

    emissive_tex_idx: int | None = None
    if model.emissive_im is not None:
        em_bytes = _image_png_bytes(model.emissive_im)
        em_bv = add_bytes(em_bytes, None)
        images.append({"bufferView": em_bv, "mimeType": "image/png", "name": f"{model.name}_emissive"})
        emissive_tex_idx = len(textures)
        textures.append({"sampler": 0, "source": 1})

    # Materials
    def _make_mat(name: str, alpha_mask: bool, double_sided: bool) -> dict[str, Any]:
        mat: dict[str, Any] = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": 0},
                "metallicFactor": 0.0,
                "roughnessFactor": 0.92,
            },
            "doubleSided": double_sided,
        }
        if alpha_mask:
            mat["alphaMode"] = "MASK"
            mat["alphaCutoff"] = 0.5
        if emissive_tex_idx is not None:
            mat["emissiveTexture"] = {"index": emissive_tex_idx}
            mat["emissiveFactor"] = [1.0, 1.0, 1.0]
        if model.style == "unlit":
            extensions_used.add("KHR_materials_unlit")
            mat["extensions"] = {"KHR_materials_unlit": {}}
        return mat

    materials: list[dict[str, Any]] = []
    mat_idx_map: dict[tuple[bool, bool], int] = {}

    def get_mat(alpha_mask: bool, double_sided: bool) -> int:
        key = (alpha_mask, double_sided)
        if key not in mat_idx_map:
            lbl = ("cutout" if alpha_mask else "opaque") + ("_2s" if double_sided else "")
            mat_idx_map[key] = len(materials)
            materials.append(_make_mat(f"{model.name}_{lbl}", alpha_mask, double_sided))
        return mat_idx_map[key]

    outline_mat_idx: int | None = None
    has_outline_geom = use_outline and any(
        (not p.alpha_mask and not p.no_outline and p.indices)
        for n in model.nodes for p in n.primitives
    )
    if has_outline_geom:
        extensions_used.add("KHR_materials_unlit")
        oc = model.outline_color
        outline_mat_idx = len(materials)
        materials.append({
            "name": f"{model.name}_outline",
            "pbrMetallicRoughness": {
                "baseColorFactor": [
                    round(srgb_to_linear(oc[0] / 255.0), 5),
                    round(srgb_to_linear(oc[1] / 255.0), 5),
                    round(srgb_to_linear(oc[2] / 255.0), 5),
                    1.0,
                ],
                "metallicFactor": 0.0,
                "roughnessFactor": 1.0,
            },
            "extensions": {"KHR_materials_unlit": {}},
            "doubleSided": False,
        })

    # Meshes & Nodes
    meshes: list[dict[str, Any]] = []
    gltf_nodes: list[dict[str, Any]] = []
    node_idx_by_id = {n.id: i for i, n in enumerate(model.nodes)}

    for node in model.nodes:
        gnode: dict[str, Any] = {
            "name": node.id,
            "translation": [round(c * scale, 6) for c in node.local_translation],
        }
        if any(abs(a) > 1e-6 for a in node.rest_rotation):
            q = euler_xyz_to_quat(*node.rest_rotation)
            gnode["rotation"] = [round(c, 6) for c in q]
        if node.children:
            gnode["children"] = [node_idx_by_id[cid] for cid in node.children]

        g_prims: list[dict[str, Any]] = []
        for prim in node.primitives:
            if not prim.indices:
                continue
            pos_scaled = [(p[0] * scale, p[1] * scale, p[2] * scale) for p in prim.positions]
            pos_acc = add_vec3_accessor(pos_scaled, 34962, with_minmax=True)
            norm_acc = add_vec3_accessor(prim.normals, 34962, with_minmax=False)
            uv_acc = add_vec2_accessor(prim.uvs, 34962)
            idx_acc = add_index_accessor(prim.indices)
            mat_i = get_mat(prim.alpha_mask, prim.double_sided)
            g_prims.append({
                "attributes": {
                    "POSITION": pos_acc,
                    "NORMAL": norm_acc,
                    "TEXCOORD_0": uv_acc,
                },
                "indices": idx_acc,
                "material": mat_i,
            })

            if has_outline_geom and outline_mat_idx is not None and not prim.alpha_mask and not prim.no_outline:
                ow = model.outline_width * scale
                out_pos = [
                    ((p[0] * scale) + n[0] * ow, (p[1] * scale) + n[1] * ow, (p[2] * scale) + n[2] * ow)
                    for p, n in zip(prim.positions, prim.outline_normals)
                ]
                out_norms = [(-n[0], -n[1], -n[2]) for n in prim.outline_normals]
                rev_idx: list[int] = []
                for ti in range(0, len(prim.indices), 3):
                    rev_idx.extend([prim.indices[ti], prim.indices[ti + 2], prim.indices[ti + 1]])
                op_acc = add_vec3_accessor(out_pos, 34962, with_minmax=True)
                on_acc = add_vec3_accessor(out_norms, 34962, with_minmax=False)
                oi_acc = add_index_accessor(rev_idx)
                g_prims.append({
                    "attributes": {"POSITION": op_acc, "NORMAL": on_acc},
                    "indices": oi_acc,
                    "material": outline_mat_idx,
                })

        if g_prims:
            gnode["mesh"] = len(meshes)
            meshes.append({"name": f"{node.id}_mesh", "primitives": g_prims})

        gltf_nodes.append(gnode)

    # Animations
    gltf_anims: list[dict[str, Any]] = []
    for anim in model.animations:
        samplers_a: list[dict[str, Any]] = []
        channels_a: list[dict[str, Any]] = []
        for tr in anim.tracks:
            in_acc = add_scalar_accessor(tr.times)
            if tr.path == "rotation":
                out_acc = add_vec4_accessor(tr.values)  # type: ignore[arg-type]
                target_path = "rotation"
            elif tr.path == "position":
                scaled_v = [(v[0] * scale, v[1] * scale, v[2] * scale) for v in tr.values]
                out_acc = add_vec3_accessor(scaled_v, None, with_minmax=False)
                target_path = "translation"
            else:
                out_acc = add_vec3_accessor(tr.values, None, with_minmax=False)  # type: ignore[arg-type]
                target_path = "scale"
            si = len(samplers_a)
            samplers_a.append({
                "input": in_acc,
                "output": out_acc,
                "interpolation": tr.interpolation,
            })
            channels_a.append({
                "sampler": si,
                "target": {"node": node_idx_by_id[tr.node_id], "path": target_path},
            })
        if channels_a:
            gltf_anims.append({"name": anim.name, "samplers": samplers_a, "channels": channels_a})

    doc: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "pixel-art-3d"},
        "scene": 0,
        "scenes": [{"name": model.name, "nodes": [node_idx_by_id[rid] for rid in model.root_nodes]}],
        "nodes": gltf_nodes,
        "materials": materials,
        "meshes": meshes,
        "textures": textures,
        "images": images,
        "samplers": samplers,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_buf)}],
    }
    if extensions_used:
        doc["extensionsUsed"] = sorted(extensions_used)
    if gltf_anims:
        doc["animations"] = gltf_anims

    json_bytes = _pad4(json.dumps(doc, separators=(",", ":")).encode("utf-8"), b" ")
    bin_bytes = _pad4(bytes(bin_buf), b"\x00")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)

    out = bytearray()
    out.extend(struct.pack("<III", GLB_MAGIC, GLB_VERSION, total_len))
    out.extend(struct.pack("<II", len(json_bytes), CHUNK_JSON))
    out.extend(json_bytes)
    out.extend(struct.pack("<II", len(bin_bytes), CHUNK_BIN))
    out.extend(bin_bytes)
    return bytes(out)


def export_glb(model: CompiledModel, out_path: Path, include_outline: bool | None = None) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(build_glb_bytes(model, include_outline=include_outline))
    return out_path


# ---------------------------------------------------------------------------
# Wavefront OBJ + MTL Exporter
# ---------------------------------------------------------------------------

def export_obj_mtl(
    model: CompiledModel,
    obj_path: Path,
    mtl_path: Path | None = None,
    atlas_png_name: str | None = None,
    emissive_png_name: str | None = None,
) -> tuple[Path, Path]:
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    if mtl_path is None:
        mtl_path = obj_path.with_suffix(".mtl")
    atlas_name = atlas_png_name or f"{model.name}_atlas.png"
    scale = model.unit_scale

    has_cutout = any(p.alpha_mask and p.indices for n in model.nodes for p in n.primitives)
    mtl_lines = [
        f"# Exported by pixel-art-3d: {model.name}",
        "newmtl mat_opaque",
        "Ka 1.000 1.000 1.000",
        "Kd 1.000 1.000 1.000",
        "Ks 0.000 0.000 0.000",
        "d 1.0",
        "illum 1",
        f"map_Kd {atlas_name}",
    ]
    if emissive_png_name and model.emissive_im is not None:
        mtl_lines.append(f"map_Ke {emissive_png_name}")
    if has_cutout:
        mtl_lines += [
            "",
            "newmtl mat_cutout",
            "Ka 1.000 1.000 1.000",
            "Kd 1.000 1.000 1.000",
            "Ks 0.000 0.000 0.000",
            "d 1.0",
            "illum 1",
            f"map_Kd {atlas_name}",
            f"map_d {atlas_name}",
        ]
        if emissive_png_name and model.emissive_im is not None:
            mtl_lines.append(f"map_Ke {emissive_png_name}")
    mtl_path.write_text("\n".join(mtl_lines) + "\n", encoding="utf-8")

    obj_lines = [
        f"# Exported by pixel-art-3d: {model.name} (texel_density={model.texel_density} px/m)",
        f"mtllib {mtl_path.name}",
    ]
    v_off = 1
    for node in model.nodes:
        obj_lines.append(f"o {node.id}")
        px, py, pz = node.pivot
        for prim in node.primitives:
            if not prim.indices:
                continue
            obj_lines.append(f"usemtl {'mat_cutout' if prim.alpha_mask else 'mat_opaque'}")
            for x, y, z in prim.positions:
                obj_lines.append(f"v {(x + px) * scale:.5f} {(y + py) * scale:.5f} {(z + pz) * scale:.5f}")
            for u, v in prim.uvs:
                obj_lines.append(f"vt {u:.6f} {1.0 - v:.6f}")
            for nx, ny, nz in prim.normals:
                obj_lines.append(f"vn {nx:.5f} {ny:.5f} {nz:.5f}")
            for i in range(0, len(prim.indices), 3):
                a = v_off + prim.indices[i]
                b = v_off + prim.indices[i + 1]
                c = v_off + prim.indices[i + 2]
                obj_lines.append(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}")
            v_off += len(prim.positions)

    obj_path.write_text("\n".join(obj_lines) + "\n", encoding="utf-8")
    return obj_path, mtl_path


# ---------------------------------------------------------------------------
# Blockbench Generic Model (.bbmodel) Exporter
# ---------------------------------------------------------------------------

def build_bbmodel_dict(model: CompiledModel) -> dict[str, Any]:
    aw, ah = model.atlas_width, model.atlas_height
    atlas_b64 = base64.b64encode(_image_png_bytes(model.atlas_im)).decode("ascii")
    tex_uuid = det_uuid(f"{model.name}.texture.0")

    elements: list[dict[str, Any]] = []
    node_elem_uuids: dict[str, list[str]] = {n.id: [] for n in model.nodes}

    for rec in model.bb_elements:
        nid = rec["node_id"]
        pid = rec["part_id"]
        part = rec["part"]
        faces = rec["faces"]
        ptype = str(part.get("type", "box")).lower()
        has_rot = any(abs(float(c)) > 1e-5 for c in part.get("rotation", [0, 0, 0]))
        is_mir = bool(part.get("mirror_x", False))

        # Clean axis-aligned single boxes map natively to Blockbench cubes
        if ptype == "box" and not has_rot and not is_mir and len(faces) > 0:
            euuid = det_uuid(f"{model.name}.elem.{nid}.{pid}")
            f0 = part["from"]
            t0 = part["to"]
            inf = float(part.get("inflate", 0.0))
            bb_faces: dict[str, Any] = {}
            face_name_map = {
                "front": "south", "back": "north",
                "right": "east", "left": "west",
                "top": "up", "bottom": "down",
            }
            for f in faces:
                bf = face_name_map.get(f.face_name)
                if not bf:
                    continue
                us = [uv[0] * aw for uv in f.atlas_uvs]
                vs = [uv[1] * ah for uv in f.atlas_uvs]
                bb_faces[bf] = {
                    "uv": [round(min(us), 3), round(min(vs), 3), round(max(us), 3), round(max(vs), 3)],
                    "texture": 0,
                }
            elements.append({
                "name": pid,
                "type": "cube",
                "box_uv": False,
                "rescale": False,
                "locked": False,
                "from": [min(f0[0], t0[0]) - inf, min(f0[1], t0[1]) - inf, min(f0[2], t0[2]) - inf],
                "to": [max(f0[0], t0[0]) + inf, max(f0[1], t0[1]) + inf, max(f0[2], t0[2]) + inf],
                "origin": list(model.node_map[nid].pivot),
                "faces": bb_faces,
                "uuid": euuid,
            })
            node_elem_uuids[nid].append(euuid)
        elif faces:
            euuid = det_uuid(f"{model.name}.elem.{nid}.{pid}")
            pivot = model.node_map[nid].pivot
            verts_dict: dict[str, list[float]] = {}
            faces_dict: dict[str, Any] = {}
            v_counter = 0
            for fi, f in enumerate(faces):
                vkeys: list[str] = []
                uv_map: dict[str, list[float]] = {}
                for vi, wp in enumerate(f.vertices):
                    vk = f"v{v_counter}"
                    v_counter += 1
                    verts_dict[vk] = [round(wp[0] - pivot[0], 4), round(wp[1] - pivot[1], 4), round(wp[2] - pivot[2], 4)]
                    u_px, v_px = f.atlas_uvs[vi]
                    uv_map[vk] = [round(u_px * aw, 3), round(v_px * ah, 3)]
                    vkeys.append(vk)
                faces_dict[f"f{fi}"] = {
                    "vertices": vkeys,
                    "uv": uv_map,
                    "texture": 0,
                }
            elements.append({
                "name": pid,
                "type": "mesh",
                "locked": False,
                "origin": list(pivot),
                "rotation": [0, 0, 0],
                "vertices": verts_dict,
                "faces": faces_dict,
                "uuid": euuid,
            })
            node_elem_uuids[nid].append(euuid)

    def build_outliner_node(nid: str) -> dict[str, Any]:
        node = model.node_map[nid]
        children: list[Any] = list(node_elem_uuids[nid])
        for cid in node.children:
            children.append(build_outliner_node(cid))
        return {
            "name": node.id,
            "origin": list(node.pivot),
            "color": 0,
            "uuid": det_uuid(f"{model.name}.bone.{node.id}"),
            "export": True,
            "isOpen": True,
            "locked": False,
            "visibility": True,
            "autouv": 0,
            "children": children,
        }

    outliner = [build_outliner_node(rid) for rid in model.root_nodes]

    bb_anims: list[dict[str, Any]] = []
    for anim in model.animations:
        animators: dict[str, Any] = {}
        for nid, channels in anim.raw_tracks.items():
            if nid not in model.node_map:
                continue
            buuid = det_uuid(f"{model.name}.bone.{nid}")
            kfs: list[dict[str, Any]] = []
            for ch_name, pts in channels.items():
                for ki, (t_val, vec) in enumerate(pts):
                    kfs.append({
                        "channel": ch_name,
                        "data_points": [{"x": str(vec[0]), "y": str(vec[1]), "z": str(vec[2])}],
                        "uuid": det_uuid(f"{model.name}.kf.{anim.name}.{nid}.{ch_name}.{ki}"),
                        "time": float(t_val),
                        "color": -1,
                        "interpolation": "linear",
                    })
            if kfs:
                animators[buuid] = {"name": nid, "type": "bone", "keyframes": kfs}
        bb_anims.append({
            "uuid": det_uuid(f"{model.name}.anim.{anim.name}"),
            "name": anim.name,
            "loop": "loop" if anim.loop else "once",
            "override": False,
            "length": anim.duration,
            "snapping": 24,
            "animators": animators,
        })

    return {
        "meta": {"format_version": "4.10", "model_format": "free", "box_uv": False},
        "name": model.name,
        "resolution": {"width": aw, "height": ah},
        "elements": elements,
        "outliner": outliner,
        "textures": [{
            "name": f"{model.name}_atlas.png",
            "id": "0",
            "uuid": tex_uuid,
            "width": aw,
            "height": ah,
            "uv_width": aw,
            "uv_height": ah,
            "mode": "bitmap",
            "saved": True,
            "keep_size": True,
            "source": f"data:image/png;base64,{atlas_b64}",
        }],
        "animations": bb_anims,
    }


def export_bbmodel(model: CompiledModel, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = build_bbmodel_dict(model)
    out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return out_path


# ---------------------------------------------------------------------------
# .pxt Atlas Exporter (Full interop with pixel-art-textures)
# ---------------------------------------------------------------------------

def build_atlas_pxt_text(model: CompiledModel) -> str:
    used_keys = set(ch for row in model.atlas_grid for ch in row)
    lines = [
        "[meta]",
        f"name = {model.name}_atlas",
        f"width = {model.atlas_width}",
        f"height = {model.atlas_height}",
        "mode = uv",
        f"bleed = {model.bleed}",
    ]
    if model.palette_name and all(
        k in (".", " ") or model.palette[k][3] == 0
        for k in used_keys
        if k not in model.palette
    ):
        # Only set palette header if strictly using built-in colors
        from p3d_core import NAMED_PALETTES
        allowed = {h.lower() for h in NAMED_PALETTES.get(model.palette_name.lower(), [])}
        if allowed and all(
            model.palette[k][3] == 0 or rgba_to_hex(model.palette[k]).lower()[:7] in allowed
            for k in used_keys if k in model.palette
        ):
            lines.append(f"palette = {model.palette_name.lower()}")
    lines.append("")
    lines.append("[palette]")
    lines.append(". = transparent")
    for k in sorted(used_keys):
        if k in (".", " "):
            continue
        rgba = model.palette[k]
        lines.append(f"{k} = {'transparent' if rgba[3] == 0 else rgba_to_hex(rgba)}")
    lines.append("")
    lines.append("[grid]")
    lines.extend(model.atlas_grid)
    return "\n".join(lines) + "\n"


def export_atlas_pxt(model: CompiledModel, pxt_path: Path) -> Path:
    pxt_path.parent.mkdir(parents=True, exist_ok=True)
    pxt_path.write_text(build_atlas_pxt_text(model), encoding="utf-8")
    return pxt_path


# ---------------------------------------------------------------------------
# UV Guide PNG (Nearest-Upscaled Atlas + Cyan Island Boxes)
# ---------------------------------------------------------------------------

def render_uv_guide_image(model: CompiledModel, target_size: int = 280) -> Image.Image:
    aw, ah = model.atlas_width, model.atlas_height
    scale = max(1, min(12, target_size // max(aw, ah)))
    uw, uh = aw * scale, ah * scale
    canvas = Image.new("RGBA", (uw, uh), (24, 28, 36, 255))
    draw_bg = ImageDraw.Draw(canvas)
    chk = max(4, scale * 2)
    for y in range(0, uh, chk):
        for x in range(0, uw, chk):
            c = (38, 42, 52, 255) if ((x // chk + y // chk) % 2 == 0) else (28, 32, 40, 255)
            draw_bg.rectangle([x, y, x + chk - 1, y + chk - 1], fill=c)

    up = model.atlas_im.resize((uw, uh), Image.Resampling.NEAREST)
    canvas.alpha_composite(up)

    draw = ImageDraw.Draw(canvas)
    for isl in model.islands:
        x0 = isl.x * scale
        y0 = isl.y * scale
        x1 = (isl.x + isl.w) * scale - 1
        y1 = (isl.y + isl.h) * scale - 1
        color = (120, 255, 160, 220) if isl.alpha_mask else (0, 235, 255, 210)
        draw.rectangle([x0, y0, max(x0, x1), max(y0, y1)], outline=color, width=1)
    return canvas


def export_uv_guide(model: CompiledModel, out_path: Path, target_size: int = 280) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    render_uv_guide_image(model, target_size=target_size).save(out_path, format="PNG")
    return out_path
