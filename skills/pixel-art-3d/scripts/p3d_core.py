#!/usr/bin/env python3
"""Core compiler for .p3d.json low-poly pixel-art 3D models.

Handles right-handed Y-up geometry primitives, rest-space bone hierarchy,
mirroring, integer-snapped UV atlas packing, palette-verified pixel painting,
.pxt interoperability, emissive extraction, welded smooth outline normals,
animation quaternion compilation, forward kinematics, and automated auditing.
"""

from __future__ import annotations

import json
import math
import random
import re
import statistics
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

NAMED_PALETTES: dict[str, list[str]] = {
    "db16": [
        "#140c1c", "#442434", "#30346d", "#4e4a4e",
        "#854c30", "#346524", "#d04648", "#757161",
        "#597dce", "#d27d2c", "#8595a1", "#6daa2c",
        "#d2aa99", "#6dc2ca", "#dad45e", "#deeed6",
    ],
    "pico8": [
        "#000000", "#1d2b53", "#7e2553", "#008751",
        "#ab5236", "#5f574f", "#c2c3c7", "#fff1e8",
        "#ff004d", "#ffa300", "#ffec27", "#00e436",
        "#29adff", "#83769c", "#ff77a8", "#ffccaa",
    ],
    "sweetie16": [
        "#1a1c2c", "#5d275d", "#b13e53", "#ef7d57",
        "#ffcd75", "#a7f070", "#38b764", "#257179",
        "#29366f", "#3b5dc9", "#41a6f6", "#73eff7",
        "#f4f4f4", "#94b0c2", "#566c86", "#333c57",
    ],
    "gameboy": [
        "#0f380f", "#306230", "#8bac0f", "#9bbc0f",
    ],
}

# Default single-char keys for built-in palettes if user omits dict mapping
DEFAULT_PALETTE_KEYS = "KDBRGPOTMLACYWVX0123456789abcdef"

HEX_RE = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
SECTION_HEADER_RE = re.compile(r"^\[(.+)\]$")
ATLAS_CANDIDATES = [
    (32, 32), (64, 32), (64, 64), (128, 64),
    (128, 128), (256, 128), (256, 256), (512, 256), (512, 512),
]

Vec3 = tuple[float, float, float]
Vec2 = tuple[float, float]
Quat = tuple[float, float, float, float]
Mat4 = list[float]  # column-major 16 floats (OpenGL/glTF order)


# ---------------------------------------------------------------------------
# Vector, Quaternion & Matrix Math (column-major, right-handed Y-up)
# ---------------------------------------------------------------------------

def v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_len(a: Vec3) -> float:
    return math.sqrt(v_dot(a, a))


def v_norm(a: Vec3, fallback: Vec3 = (0.0, 1.0, 0.0)) -> Vec3:
    l = v_len(a)
    if l < 1e-8:
        return fallback
    return (a[0] / l, a[1] / l, a[2] / l)


def v_lerp(a: Vec3, b: Vec3, t: float) -> Vec3:
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def tri_normal(p0: Vec3, p1: Vec3, p2: Vec3) -> tuple[Vec3, float]:
    c = v_cross(v_sub(p1, p0), v_sub(p2, p0))
    area2 = v_len(c)
    if area2 < 1e-9:
        return (0.0, 1.0, 0.0), 0.0
    return (c[0] / area2, c[1] / area2, c[2] / area2), 0.5 * area2


def q_mul(a: Quat, b: Quat) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def q_norm(q: Quat) -> Quat:
    l = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if l < 1e-12:
        return (0.0, 0.0, 0.0, 1.0)
    return (q[0] / l, q[1] / l, q[2] / l, q[3] / l)


def euler_xyz_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> Quat:
    """Extrinsic XYZ = intrinsic ZYX: q = qz * qy * qx."""
    hx = math.radians(rx_deg) * 0.5
    hy = math.radians(ry_deg) * 0.5
    hz = math.radians(rz_deg) * 0.5
    qx: Quat = (math.sin(hx), 0.0, 0.0, math.cos(hx))
    qy: Quat = (0.0, math.sin(hy), 0.0, math.cos(hy))
    qz: Quat = (0.0, 0.0, math.sin(hz), math.cos(hz))
    return q_norm(q_mul(qz, q_mul(qy, qx)))


def q_rotate_vec(q: Quat, v: Vec3) -> Vec3:
    qx, qy, qz, qw = q
    u = (qx, qy, qz)
    t = v_scale(v_cross(u, v), 2.0)
    return v_add(v_add(v, v_scale(t, qw)), v_cross(u, t))


def q_slerp(q0: Quat, q1: Quat, t: float) -> Quat:
    dot = q0[0] * q1[0] + q0[1] * q1[1] + q0[2] * q1[2] + q0[3] * q1[3]
    x1, y1, z1, w1 = q1
    if dot < 0.0:
        dot = -dot
        x1, y1, z1, w1 = -x1, -y1, -z1, -w1
    if dot > 0.9995:
        return q_norm((
            q0[0] + (x1 - q0[0]) * t,
            q0[1] + (y1 - q0[1]) * t,
            q0[2] + (z1 - q0[2]) * t,
            q0[3] + (w1 - q0[3]) * t,
        ))
    theta0 = math.acos(max(-1.0, min(1.0, dot)))
    theta = theta0 * t
    sin0 = math.sin(theta0)
    s0 = math.sin(theta0 - theta) / sin0
    s1 = math.sin(theta) / sin0
    return q_norm((
        q0[0] * s0 + x1 * s1,
        q0[1] * s0 + y1 * s1,
        q0[2] * s0 + z1 * s1,
        q0[3] * s0 + w1 * s1,
    ))


def mat4_identity() -> Mat4:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def mat4_mul(a: Mat4, b: Mat4) -> Mat4:
    out = [0.0] * 16
    for col in range(4):
        bc = col * 4
        b0, b1, b2, b3 = b[bc], b[bc + 1], b[bc + 2], b[bc + 3]
        out[bc + 0] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3
        out[bc + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3
        out[bc + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3
        out[bc + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3
    return out


def mat4_from_trs(t: Vec3, q: Quat, s: Vec3 = (1.0, 1.0, 1.0)) -> Mat4:
    x, y, z, w = q
    x2, y2, z2 = x + x, y + y, z + z
    xx, xy, xz = x * x2, x * y2, x * z2
    yy, yz, zz = y * y2, y * z2, z * z2
    wx, wy, wz = w * x2, w * y2, w * z2
    sx, sy, sz = s
    return [
        (1.0 - (yy + zz)) * sx, (xy + wz) * sx, (xz - wy) * sx, 0.0,
        (xy - wz) * sy, (1.0 - (xx + zz)) * sy, (yz + wx) * sy, 0.0,
        (xz + wy) * sz, (yz - wx) * sz, (1.0 - (xx + yy)) * sz, 0.0,
        t[0], t[1], t[2], 1.0,
    ]


def mat4_transform_point(m: Mat4, p: Vec3) -> Vec3:
    x, y, z = p
    return (
        m[0] * x + m[4] * y + m[8] * z + m[12],
        m[1] * x + m[5] * y + m[9] * z + m[13],
        m[2] * x + m[6] * y + m[10] * z + m[14],
    )


def mat4_perspective(fov_y_deg: float, aspect: float, near: float, far: float) -> Mat4:
    f = 1.0 / math.tan(math.radians(fov_y_deg) * 0.5)
    nf = 1.0 / (near - far)
    return [
        f / aspect, 0.0, 0.0, 0.0,
        0.0, f, 0.0, 0.0,
        0.0, 0.0, (far + near) * nf, -1.0,
        0.0, 0.0, (2.0 * far * near) * nf, 0.0,
    ]


def mat4_look_at(eye: Vec3, target: Vec3, up: Vec3 = (0.0, 1.0, 0.0)) -> Mat4:
    f = v_norm(v_sub(target, eye), (0.0, 0.0, -1.0))
    s = v_norm(v_cross(f, up), (1.0, 0.0, 0.0))
    u = v_cross(s, f)
    return [
        s[0], u[0], -f[0], 0.0,
        s[1], u[1], -f[1], 0.0,
        s[2], u[2], -f[2], 0.0,
        -v_dot(s, eye), -v_dot(u, eye), v_dot(f, eye), 1.0,
    ]


def mat3_normal_from_mat4(m: Mat4) -> list[float]:
    """Return column-major 3x3 inverse-transpose of upper-left of mat4."""
    a00, a10, a20 = m[0], m[1], m[2]
    a01, a11, a21 = m[4], m[5], m[6]
    a02, a12, a22 = m[8], m[9], m[10]
    b01 = a22 * a11 - a12 * a21
    b11 = -a22 * a01 + a02 * a21
    b21 = a12 * a01 - a02 * a11
    det = a00 * b01 + a10 * b11 + a20 * b21
    if abs(det) < 1e-12:
        return [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    inv = 1.0 / det
    # Inverse transpose in column-major order
    return [
        b01 * inv,
        b11 * inv,
        b21 * inv,
        (-a22 * a10 + a12 * a20) * inv,
        (a22 * a00 - a02 * a20) * inv,
        (-a12 * a00 + a02 * a10) * inv,
        (a21 * a10 - a11 * a20) * inv,
        (-a21 * a00 + a01 * a20) * inv,
        (a11 * a00 - a01 * a10) * inv,
    ]


def det_uuid(namespace_key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"pixel-art-3d.{namespace_key}"))


# ---------------------------------------------------------------------------
# Color & .pxt Interop
# ---------------------------------------------------------------------------

def parse_color(token: str) -> tuple[int, int, int, int]:
    lower = token.strip().lower()
    if lower in {"transparent", "none", "empty"}:
        return (0, 0, 0, 0)
    m = HEX_RE.match(token.strip())
    if not m:
        raise ValueError(f"Invalid color {token!r}; expected #RRGGBB, #RRGGBBAA, or transparent")
    hd = m.group(1)
    r = int(hd[0:2], 16)
    g = int(hd[2:4], 16)
    b = int(hd[4:6], 16)
    a = int(hd[6:8], 16) if len(hd) == 8 else 255
    return (r, g, b, a)


def rgba_to_hex(rgba: tuple[int, int, int, int]) -> str:
    r, g, b, a = rgba
    return f"#{r:02x}{g:02x}{b:02x}" if a == 255 else f"#{r:02x}{g:02x}{b:02x}{a:02x}"


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def parse_pxt_file(path: Path) -> tuple[dict[str, tuple[int, int, int, int]], int, int, list[str], dict[str, str]]:
    """Parse a .pxt texture file (first frame if animated)."""
    text = path.read_text(encoding="utf-8")
    section: str | None = None
    meta: dict[str, str] = {}
    palette: dict[str, tuple[int, int, int, int]] = {".": (0, 0, 0, 0), " ": (0, 0, 0, 0)}
    grid_lines: list[str] = []
    collecting_first_grid = False
    got_grid = False

    for raw in text.splitlines():
        s = raw.strip()
        if not s and section != "grid":
            continue
        if s.startswith("#") and section in (None, "meta", "palette"):
            continue
        hm = SECTION_HEADER_RE.match(s)
        if hm:
            hdr = hm.group(1).strip()
            if hdr == "meta":
                section = "meta"
                collecting_first_grid = False
            elif hdr == "palette":
                section = "palette"
                collecting_first_grid = False
            elif hdr == "grid" or hdr.startswith("frame"):
                if not got_grid:
                    section = "grid"
                    collecting_first_grid = True
                    got_grid = True
                else:
                    section = "skip"
                    collecting_first_grid = False
            else:
                section = "skip"
                collecting_first_grid = False
            continue
        if section == "meta" and "=" in s:
            k, v = s.split("=", 1)
            meta[k.strip()] = v.split("#", 1)[0].strip()
        elif section == "palette" and "=" in s:
            k, v = s.split("=", 1)
            key = k.strip()
            if key in {"space", "' '", '" "'}:
                key = " "
            elif key in {"dot", "'.'", '"."'}:
                key = "."
            palette[key] = parse_color(v.split("#", 1)[0].strip() if not v.strip().startswith("#") else v.strip().split()[0])
        elif section == "grid" and collecting_first_grid:
            if raw.strip():
                grid_lines.append(raw.rstrip("\r\n"))

    w = int(meta.get("width", len(grid_lines[0]) if grid_lines else 0))
    h = int(meta.get("height", len(grid_lines)))
    if len(grid_lines) != h:
        raise ValueError(f"{path}: expected {h} grid rows, got {len(grid_lines)}")
    for idx, row in enumerate(grid_lines):
        if len(row) != w:
            raise ValueError(f"{path}: row {idx} has length {len(row)}, expected {w}")
    return palette, w, h, grid_lines, meta


def _resolve_palette(meta: dict[str, Any]) -> tuple[dict[str, tuple[int, int, int, int]], str | None]:
    """Build single-char palette map and optional named palette for compliance checks."""
    pal_spec = meta.get("palette", "db16")
    pal_name: str | None = meta.get("palette_name")
    palette: dict[str, tuple[int, int, int, int]] = {".": (0, 0, 0, 0), " ": (0, 0, 0, 0)}

    if isinstance(pal_spec, str):
        key = pal_spec.lower()
        if key not in NAMED_PALETTES:
            raise ValueError(f"Unknown palette {pal_spec!r}; choose from {sorted(NAMED_PALETTES)}")
        pal_name = pal_name or key
        for i, hx in enumerate(NAMED_PALETTES[key]):
            if i < len(DEFAULT_PALETTE_KEYS):
                palette[DEFAULT_PALETTE_KEYS[i]] = parse_color(hx)
    elif isinstance(pal_spec, dict):
        for k, v in pal_spec.items():
            if len(k) != 1:
                raise ValueError(f"Palette key {k!r} must be a single character")
            palette[k] = parse_color(str(v))
    else:
        raise ValueError("meta.palette must be a built-in palette name or dict")

    overrides = meta.get("palette_overrides")
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if len(k) != 1:
                raise ValueError(f"palette_overrides key {k!r} must be a single character")
            palette[k] = parse_color(str(v))
    return palette, pal_name


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class FaceSpec:
    """A single polygon face (tri or quad) generated by a primitive in rest space."""
    part_id: str
    face_name: str
    vertices: list[Vec3]          # 3 or 4 vertices in unified model rest space
    local_uvs: list[Vec2]         # [0..w, 0..h] texel coords (or [0..1] for unit quad)
    island_w: int
    island_h: int
    normal: Vec3                  # geometric flat normal
    custom_normals: list[Vec3] | None = None
    tex_name: str | None = None
    paint: dict[str, Any] | None = None
    uv_ref: str | None = None
    uv_flip_x: bool = False
    alpha_mask: bool = False
    double_sided: bool = False
    no_outline: bool = False
    is_tile: bool = False
    island_key: str = ""
    # Assigned during UV packing:
    atlas_uvs: list[Vec2] = field(default_factory=list)
    # Original primitive metadata for Blockbench export:
    raw_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class AtlasIsland:
    key: str
    w: int
    h: int
    x: int = 0
    y: int = 0
    tex_name: str | None = None
    paint: dict[str, Any] | None = None
    alpha_mask: bool = False
    is_tile: bool = False
    grid: list[str] = field(default_factory=list)


@dataclass
class CompiledPrimitive:
    """Geometry for a single material bucket inside a node."""
    alpha_mask: bool
    double_sided: bool
    no_outline: bool
    positions: list[Vec3]          # node-local rest space (v_rest - pivot)
    normals: list[Vec3]            # shading normals
    outline_normals: list[Vec3]    # welded smooth normals (rest space / local)
    uvs: list[Vec2]                # glTF V-down [0..1]
    indices: list[int]             # triangles
    face_sources: list[str] = field(default_factory=list)


@dataclass
class CompiledNode:
    id: str
    parent: str | None
    children: list[str]
    pivot: Vec3                    # rest space
    local_translation: Vec3        # pivot - parent.pivot
    rest_rotation: Vec3            # degrees (kept 0 if parts are in rest space unless explicit)
    primitives: list[CompiledPrimitive]
    raw_parts: list[dict[str, Any]]  # expanded parts for bbmodel export
    rest_aabb: tuple[Vec3, Vec3] | None = None
    # Packed local vertices for convenient rendering & export


@dataclass
class CompiledTrack:
    node_id: str
    path: str                      # "rotation" | "position" | "scale"
    times: list[float]
    values: list[tuple[float, ...]]  # quat (4), vec3 (3)
    interpolation: str             # "LINEAR" | "STEP"


@dataclass
class CompiledAnimation:
    name: str
    duration: float
    loop: bool
    tracks: list[CompiledTrack]
    raw_tracks: dict[str, Any]     # original Euler degrees for bbmodel export


@dataclass
class CompiledModel:
    name: str
    source_path: Path
    texel_density: float
    unit_scale: float
    style: str
    outline_enabled: bool
    outline_color: tuple[int, int, int, int]
    outline_width: float
    palette: dict[str, tuple[int, int, int, int]]
    palette_name: str | None
    emissive_keys: set[str]
    atlas_width: int
    atlas_height: int
    bleed: int
    padding: int
    atlas_grid: list[str]
    atlas_raw_im: Image.Image
    atlas_im: Image.Image
    emissive_im: Image.Image | None
    islands: list[AtlasIsland]
    nodes: list[CompiledNode]
    node_map: dict[str, CompiledNode]
    root_nodes: list[str]
    animations: list[CompiledAnimation]
    audit: dict[str, Any]
    raw_json: dict[str, Any]
    bb_elements: list[dict[str, Any]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Transform & Mirror Helpers
# ---------------------------------------------------------------------------

def _apply_part_rotation(p: Vec3, origin: Vec3, rot_deg: Vec3) -> Vec3:
    if abs(rot_deg[0]) < 1e-6 and abs(rot_deg[1]) < 1e-6 and abs(rot_deg[2]) < 1e-6:
        return p
    q = euler_xyz_to_quat(rot_deg[0], rot_deg[1], rot_deg[2])
    return v_add(origin, q_rotate_vec(q, v_sub(p, origin)))


def _rotate_dir(d: Vec3, rot_deg: Vec3) -> Vec3:
    if abs(rot_deg[0]) < 1e-6 and abs(rot_deg[1]) < 1e-6 and abs(rot_deg[2]) < 1e-6:
        return d
    q = euler_xyz_to_quat(rot_deg[0], rot_deg[1], rot_deg[2])
    return v_norm(q_rotate_vec(q, d), d)


def _ensure_ccw_outward(verts: list[Vec3], expected_dir: Vec3) -> tuple[list[Vec3], Vec3]:
    """Ensure polygon winding points along expected_dir; return (verts, flat_normal)."""
    n, _ = tri_normal(verts[0], verts[1], verts[2])
    if v_dot(n, expected_dir) < 0.0:
        verts = list(reversed(verts))
        n, _ = tri_normal(verts[0], verts[1], verts[2])
    return verts, n


def _quad_uv_px(w: float, h: float, tex_obj: dict[str, Any] | None = None) -> tuple[int, int]:
    if tex_obj is not None:
        return int(tex_obj["width"]), int(tex_obj["height"])
    return max(1, int(round(abs(w)))), max(1, int(round(abs(h))))


def _mirror_face_x(face: FaceSpec, suffix: str = "_mirror") -> FaceSpec:
    mir_verts = [(-v[0], v[1], v[2]) for v in reversed(face.vertices)]
    mir_uvs = list(reversed(face.local_uvs))
    # Flip U horizontally across the island so mirrored decals look symmetric
    mir_uvs = [(1.0 - uv[0], uv[1]) for uv in mir_uvs]
    mir_n = (-face.normal[0], face.normal[1], face.normal[2])
    mir_cn = [(-cn[0], cn[1], cn[2]) for cn in reversed(face.custom_normals)] if face.custom_normals else None
    new_part_id = f"{face.part_id}{suffix}"
    # Share the original island if no explicit uv_ref was set
    uv_ref = face.uv_ref or f"{face.part_id}:{face.face_name}"
    if face.tex_name:
        uv_ref = None
    return FaceSpec(
        part_id=new_part_id,
        face_name=face.face_name,
        vertices=mir_verts,
        local_uvs=mir_uvs,
        island_w=face.island_w,
        island_h=face.island_h,
        normal=mir_n,
        custom_normals=mir_cn,
        tex_name=face.tex_name,
        paint=None,
        uv_ref=uv_ref,
        uv_flip_x=not face.uv_flip_x,
        alpha_mask=face.alpha_mask,
        double_sided=face.double_sided,
        no_outline=face.no_outline,
        is_tile=face.is_tile,
    )


# ---------------------------------------------------------------------------
# 7 Low-Poly Primitives (all in unified model rest space, CCW outward)
# ---------------------------------------------------------------------------

def _unit_quad_uvs() -> list[Vec2]:
    # (0,0)=top-left? Note: we map v=0 to TOP row of island image and v=1 to BOTTOM row
    # to match natural pixel-art grid authoring & glTF top-left origin!
    # So vertices ordered [bottom-left, bottom-right, top-right, top-left] have UVs:
    return [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]


def _build_box_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    f0 = part["from"]
    t0 = part["to"]
    inf = float(part.get("inflate", 0.0))
    x0, y0, z0 = min(f0[0], t0[0]) - inf, min(f0[1], t0[1]) - inf, min(f0[2], t0[2]) - inf
    x1, y1, z1 = max(f0[0], t0[0]) + inf, max(f0[1], t0[1]) + inf, max(f0[2], t0[2]) + inf
    return _build_hexahedron_faces(
        part, part_id, textures,
        v000=(x0, y0, z0), v100=(x1, y0, z0), v110=(x1, y1, z0), v010=(x0, y1, z0),
        v001=(x0, y0, z1), v101=(x1, y0, z1), v111=(x1, y1, z1), v011=(x0, y1, z1),
    )


def _build_taper_box_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    f0 = part["from"]
    t0 = part["to"]
    x0, y0, z0 = min(f0[0], t0[0]), min(f0[1], t0[1]), min(f0[2], t0[2])
    x1, y1, z1 = max(f0[0], t0[0]), max(f0[1], t0[1]), max(f0[2], t0[2])
    cx, cz = (x0 + x1) * 0.5, (z0 + z1) * 0.5
    hx, hz = (x1 - x0) * 0.5, (z1 - z0) * 0.5
    ts = part.get("top_scale", [1.0, 1.0])
    bs = part.get("bottom_scale", [1.0, 1.0])
    to = part.get("top_offset", [0.0, 0.0])
    bo = part.get("bottom_offset", [0.0, 0.0])
    bx0, bx1 = cx + bo[0] - hx * bs[0], cx + bo[0] + hx * bs[0]
    bz0, bz1 = cz + bo[1] - hz * bs[1], cz + bo[1] + hz * bs[1]
    tx0, tx1 = cx + to[0] - hx * ts[0], cx + to[0] + hx * ts[0]
    tz0, tz1 = cz + to[1] - hz * ts[1], cz + to[1] + hz * ts[1]
    return _build_hexahedron_faces(
        part, part_id, textures,
        v000=(bx0, y0, bz0), v100=(bx1, y0, bz0), v110=(tx1, y1, tz0), v010=(tx0, y1, tz0),
        v001=(bx0, y0, bz1), v101=(bx1, y0, bz1), v111=(tx1, y1, tz1), v011=(tx0, y1, tz1),
    )


def _edge_avg_len(a0: Vec3, a1: Vec3, b0: Vec3, b1: Vec3) -> float:
    return 0.5 * (v_len(v_sub(a1, a0)) + v_len(v_sub(b1, b0)))


def _build_hexahedron_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
    v000: Vec3, v100: Vec3, v110: Vec3, v010: Vec3,
    v001: Vec3, v101: Vec3, v111: Vec3, v011: Vec3,
) -> list[FaceSpec]:
    # Order each face as [bottom-left, bottom-right, top-right, top-left] looking AT face from outside
    face_defs = [
        ("front",  [v001, v101, v111, v011], (0.0, 0.0, 1.0)),
        ("back",   [v100, v000, v010, v110], (0.0, 0.0, -1.0)),
        ("right",  [v101, v100, v110, v111], (1.0, 0.0, 0.0)),
        ("left",   [v000, v001, v011, v010], (-1.0, 0.0, 0.0)),
        ("top",    [v011, v111, v110, v010], (0.0, 1.0, 0.0)),
        ("bottom", [v000, v100, v101, v001], (0.0, -1.0, 0.0)),
    ]
    cull = set(part.get("cull_faces") or [])
    face_tex = part.get("face_tex") or {}
    face_paint = part.get("face_paint") or {}
    base_tex = part.get("tex")
    base_paint = part.get("paint")
    base_uv_ref = part.get("uv_ref")
    alpha_mask = bool(part.get("alpha_mask", False))
    double_sided = bool(part.get("double_sided", False))
    no_outline = bool(part.get("no_outline", False))
    rot = tuple(float(c) for c in part.get("rotation", [0.0, 0.0, 0.0]))
    center = v_scale(v_add(v_add(v000, v110), v_add(v001, v111)), 0.25)
    origin = tuple(float(c) for c in part.get("origin", center))

    out: list[FaceSpec] = []
    for fname, verts, exp_dir in face_defs:
        if fname in cull:
            continue
        w = _edge_avg_len(verts[0], verts[1], verts[3], verts[2])
        h = _edge_avg_len(verts[0], verts[3], verts[1], verts[2])
        if w < 1e-4 or h < 1e-4:
            continue
        rverts = [_apply_part_rotation(v, origin, rot) for v in verts]
        rdir = _rotate_dir(exp_dir, rot)
        rverts, n = _ensure_ccw_outward(rverts, rdir)

        tname = face_tex.get(fname, base_tex)
        tobj = textures.get(tname) if tname else None
        iw, ih = _quad_uv_px(w, h, tobj)
        f_paint = face_paint.get(fname, base_paint)
        uv_ref = None
        if isinstance(base_uv_ref, str):
            uv_ref = f"{base_uv_ref}:{fname}"
        elif isinstance(base_uv_ref, dict) and fname in base_uv_ref:
            uv_ref = base_uv_ref[fname]
        is_tile = bool(tobj.get("tile", False)) if tobj else False
        uvs = _unit_quad_uvs()
        if part.get("uv_flip_x"):
            uvs = [(1.0 - u, v) for u, v in uvs]
        if is_tile and tobj:
            uvs = [(u * (w / tobj["width"]), v * (h / tobj["height"])) for u, v in uvs]
        out.append(FaceSpec(
            part_id=part_id,
            face_name=fname,
            vertices=rverts,
            local_uvs=uvs,
            island_w=iw,
            island_h=ih,
            normal=n,
            tex_name=tname,
            paint=f_paint,
            uv_ref=uv_ref,
            uv_flip_x=bool(part.get("uv_flip_x", False)),
            alpha_mask=alpha_mask or (bool(tobj.get("alpha_mask", False)) if tobj else False),
            double_sided=double_sided,
            no_outline=no_outline,
            is_tile=is_tile,
        ))
    return out


def _build_wedge_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    f0 = part["from"]
    t0 = part["to"]
    x0, y0, z0 = min(f0[0], t0[0]), min(f0[1], t0[1]), min(f0[2], t0[2])
    x1, y1, z1 = max(f0[0], t0[0]), max(f0[1], t0[1]), max(f0[2], t0[2])
    slope = str(part.get("slope", "+z")).lower()

    v000, v100 = (x0, y0, z0), (x1, y0, z0)
    v001, v101 = (x0, y0, z1), (x1, y0, z1)
    v010, v110 = (x0, y1, z0), (x1, y1, z0)
    v011, v111 = (x0, y1, z1), (x1, y1, z1)

    if slope == "+z":
        polys = [
            ("slope",  [v001, v101, v110, v010], (0.0, 0.7, 0.7)),
            ("back",   [v100, v000, v010, v110], (0.0, 0.0, -1.0)),
            ("bottom", [v000, v100, v101, v001], (0.0, -1.0, 0.0)),
            ("right",  [v101, v100, v110],       (1.0, 0.0, 0.0)),
            ("left",   [v000, v001, v010],       (-1.0, 0.0, 0.0)),
        ]
    elif slope == "-z":
        polys = [
            ("slope",  [v100, v000, v011, v111], (0.0, 0.7, -0.7)),
            ("front",  [v001, v101, v111, v011], (0.0, 0.0, 1.0)),
            ("bottom", [v000, v100, v101, v001], (0.0, -1.0, 0.0)),
            ("right",  [v101, v100, v111],       (1.0, 0.0, 0.0)),
            ("left",   [v000, v001, v011],       (-1.0, 0.0, 0.0)),
        ]
    elif slope == "+x":
        polys = [
            ("slope",  [v101, v100, v010, v011], (0.7, 0.7, 0.0)),
            ("left",   [v000, v001, v011, v010], (-1.0, 0.0, 0.0)),
            ("bottom", [v000, v100, v101, v001], (0.0, -1.0, 0.0)),
            ("front",  [v001, v101, v011],       (0.0, 0.0, 1.0)),
            ("back",   [v100, v000, v010],       (0.0, 0.0, -1.0)),
        ]
    elif slope == "-x":
        polys = [
            ("slope",  [v000, v001, v111, v110], (-0.7, 0.7, 0.0)),
            ("right",  [v101, v100, v110, v111], (1.0, 0.0, 0.0)),
            ("bottom", [v000, v100, v101, v001], (0.0, -1.0, 0.0)),
            ("front",  [v001, v101, v111],       (0.0, 0.0, 1.0)),
            ("back",   [v100, v000, v110],       (0.0, 0.0, -1.0)),
        ]
    else:
        raise ValueError(f"{part_id}: invalid wedge slope {slope!r}")

    cull = set(part.get("cull_faces") or [])
    face_tex = part.get("face_tex") or {}
    face_paint = part.get("face_paint") or {}
    base_tex = part.get("tex")
    base_paint = part.get("paint")
    rot = tuple(float(c) for c in part.get("rotation", [0.0, 0.0, 0.0]))
    origin = tuple(float(c) for c in part.get("origin", [(x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5]))
    out: list[FaceSpec] = []

    for fname, verts, exp_dir in polys:
        if fname in cull:
            continue
        rverts = [_apply_part_rotation(v, origin, rot) for v in verts]
        rdir = _rotate_dir(exp_dir, rot)
        rverts, n = _ensure_ccw_outward(rverts, rdir)
        tname = face_tex.get(fname, base_tex)
        tobj = textures.get(tname) if tname else None
        if len(rverts) == 4:
            w = _edge_avg_len(rverts[0], rverts[1], rverts[3], rverts[2])
            h = _edge_avg_len(rverts[0], rverts[3], rverts[1], rverts[2])
            uvs = _unit_quad_uvs()
        else:
            w = v_len(v_sub(rverts[1], rverts[0]))
            h = max(v_len(v_sub(rverts[2], rverts[0])), v_len(v_sub(rverts[2], rverts[1])))
            uvs = [(0.0, 1.0), (1.0, 1.0), (0.0, 0.0)]
            if v_dot(v_sub(rverts[2], rverts[1]), v_sub(rverts[1], rverts[0])) < 0:
                uvs = [(0.0, 1.0), (1.0, 1.0), (0.5, 0.0)]
        iw, ih = _quad_uv_px(w, h, tobj)
        out.append(FaceSpec(
            part_id=part_id,
            face_name=fname,
            vertices=rverts,
            local_uvs=uvs,
            island_w=iw,
            island_h=ih,
            normal=n,
            tex_name=tname,
            paint=face_paint.get(fname, base_paint),
            alpha_mask=bool(part.get("alpha_mask", False)),
            double_sided=bool(part.get("double_sided", False)),
            no_outline=bool(part.get("no_outline", False)),
        ))
    return out


def _orthonormal_frame(axis: Vec3) -> tuple[Vec3, Vec3, Vec3]:
    t = v_norm(axis, (0.0, 1.0, 0.0))
    ref = (1.0, 0.0, 0.0) if abs(t[0]) < 0.8 else (0.0, 0.0, 1.0)
    u = v_norm(v_cross(t, ref))
    v = v_norm(v_cross(t, u))
    return u, v, t


def _build_tube_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    """Multi-segment tapered tube using parallel-transport frames (for trunks/branches/tails)."""
    rings_in = part["rings"]
    if len(rings_in) < 2:
        raise ValueError(f"{part_id}: tube requires at least 2 rings")
    sides = max(3, int(part.get("sides", 5)))
    cap_start = bool(part.get("cap_start", True))
    cap_end = bool(part.get("cap_end", True))
    twist_deg = float(part.get("twist_deg", 0.0))
    rot = tuple(float(c) for c in part.get("rotation", [0.0, 0.0, 0.0]))
    positions = [tuple(float(c) for c in r["pos"]) for r in rings_in]
    origin = tuple(float(c) for c in part.get("origin", positions[0]))

    # Compute tangents and parallel-transport frames
    tangents: list[Vec3] = []
    for i in range(len(positions)):
        if i == 0:
            tangents.append(v_norm(v_sub(positions[1], positions[0])))
        elif i == len(positions) - 1:
            tangents.append(v_norm(v_sub(positions[-1], positions[-2])))
        else:
            t0 = v_norm(v_sub(positions[i], positions[i - 1]))
            t1 = v_norm(v_sub(positions[i + 1], positions[i]))
            tangents.append(v_norm(v_add(t0, t1), t1))

    frames: list[tuple[Vec3, Vec3, Vec3]] = []
    u0, v0, t0 = _orthonormal_frame(tangents[0])
    frames.append((u0, v0, t0))
    for i in range(1, len(positions)):
        up, vp, tp = frames[-1]
        ti = tangents[i]
        # Parallel transport: project previous u onto plane perpendicular to ti
        proj = v_sub(up, v_scale(ti, v_dot(up, ti)))
        if v_len(proj) < 1e-6:
            ui, vi, _ = _orthonormal_frame(ti)
        else:
            ui = v_norm(proj)
            vi = v_norm(v_cross(ti, ui))
        frames.append((ui, vi, ti))

    ring_verts: list[list[Vec3]] = []
    cum_len = [0.0]
    for i in range(1, len(positions)):
        cum_len.append(cum_len[-1] + v_len(v_sub(positions[i], positions[i - 1])))
    total_len = max(0.01, cum_len[-1])
    avg_r = sum(float(r.get("radius", r.get("rx", 1.0))) for r in rings_in) / len(rings_in)
    perim = max(2.0, 2.0 * math.pi * avg_r)

    for i, rspec in enumerate(rings_in):
        pos = positions[i]
        rx = float(rspec.get("rx", rspec.get("radius", 1.0)))
        rz = float(rspec.get("rz", rspec.get("radius", 1.0)))
        ui, vi, _ = frames[i]
        tw = math.radians(twist_deg * (i / max(1, len(rings_in) - 1)))
        pts: list[Vec3] = []
        for s in range(sides):
            ang = tw + (2.0 * math.pi * s) / sides
            p = v_add(pos, v_add(v_scale(ui, math.cos(ang) * rx), v_scale(vi, math.sin(ang) * rz)))
            pts.append(_apply_part_rotation(p, origin, rot))
        ring_verts.append(pts)

    base_tex = part.get("tex")
    base_paint = part.get("paint")
    tobj = textures.get(base_tex) if base_tex else None
    iw = int(tobj["width"]) if tobj else max(sides, int(round(perim)))
    ih = int(tobj["height"]) if tobj else max(2, int(round(total_len)))
    is_tile = bool(tobj.get("tile", False)) if tobj else False
    out: list[FaceSpec] = []

    for i in range(len(positions) - 1):
        v_bot = 1.0 - (cum_len[i] / total_len)
        v_top = 1.0 - (cum_len[i + 1] / total_len)
        c_mid = v_scale(v_add(positions[i], positions[i + 1]), 0.5)
        c_mid = _apply_part_rotation(c_mid, origin, rot)
        for s in range(sides):
            s_next = (s + 1) % sides
            p0 = ring_verts[i][s]
            p1 = ring_verts[i][s_next]
            p2 = ring_verts[i + 1][s_next]
            p3 = ring_verts[i + 1][s]
            f_center = v_scale(v_add(v_add(p0, p1), v_add(p2, p3)), 0.25)
            out_dir = v_norm(v_sub(f_center, c_mid))
            verts, n = _ensure_ccw_outward([p0, p1, p2, p3], out_dir)
            u0_c = s / sides
            u1_c = (s + 1) / sides
            if verts == [p0, p1, p2, p3]:
                uvs = [(u0_c, v_bot), (u1_c, v_bot), (u1_c, v_top), (u0_c, v_top)]
            else:
                uvs = [(u0_c, v_top), (u1_c, v_top), (u1_c, v_bot), (u0_c, v_bot)]
            if is_tile and tobj:
                uvs = [(u * (perim / tobj["width"]), v * (total_len / tobj["height"])) for u, v in uvs]
            out.append(FaceSpec(
                part_id=part_id,
                face_name="side",
                vertices=verts,
                local_uvs=uvs,
                island_w=iw,
                island_h=ih,
                normal=n,
                tex_name=base_tex,
                paint=base_paint,
                uv_ref=f"{part_id}:side" if (i > 0 or s > 0) and not base_tex else part.get("uv_ref"),
                alpha_mask=bool(part.get("alpha_mask", False)),
                double_sided=bool(part.get("double_sided", False)),
                no_outline=bool(part.get("no_outline", False)),
                is_tile=is_tile,
            ))

    cap_tex = (part.get("face_tex") or {}).get("cap", base_tex)
    cap_paint = (part.get("face_paint") or {}).get("cap", base_paint)
    cap_tobj = textures.get(cap_tex) if cap_tex else None
    r_start = float(rings_in[0].get("radius", rings_in[0].get("rx", 1.0)))
    r_end = float(rings_in[-1].get("radius", rings_in[-1].get("rx", 1.0)))

    if cap_start and r_start > 1e-4:
        pts = ring_verts[0]
        c = _apply_part_rotation(positions[0], origin, rot)
        exp_dir = v_scale(_rotate_dir(tangents[0], rot), -1.0)
        cw = int(cap_tobj["width"]) if cap_tobj else max(2, int(round(r_start * 2.0)))
        ch = int(cap_tobj["height"]) if cap_tobj else max(2, int(round(r_start * 2.0)))
        for s in range(sides):
            sn = (s + 1) % sides
            tri, n = _ensure_ccw_outward([c, pts[sn], pts[s]], exp_dir)
            out.append(FaceSpec(
                part_id=part_id,
                face_name="cap_bottom",
                vertices=tri,
                local_uvs=[(0.5, 0.5), (0.5 + 0.45 * math.cos(2 * math.pi * sn / sides), 0.5 + 0.45 * math.sin(2 * math.pi * sn / sides)), (0.5 + 0.45 * math.cos(2 * math.pi * s / sides), 0.5 + 0.45 * math.sin(2 * math.pi * s / sides))],
                island_w=cw,
                island_h=ch,
                normal=n,
                tex_name=cap_tex,
                paint=cap_paint,
                uv_ref=f"{part_id}:cap_bottom" if s > 0 and not cap_tex else None,
                no_outline=bool(part.get("no_outline", False)),
            ))

    if cap_end and r_end > 1e-4:
        pts = ring_verts[-1]
        c = _apply_part_rotation(positions[-1], origin, rot)
        exp_dir = _rotate_dir(tangents[-1], rot)
        cw = int(cap_tobj["width"]) if cap_tobj else max(2, int(round(r_end * 2.0)))
        ch = int(cap_tobj["height"]) if cap_tobj else max(2, int(round(r_end * 2.0)))
        for s in range(sides):
            sn = (s + 1) % sides
            tri, n = _ensure_ccw_outward([c, pts[s], pts[sn]], exp_dir)
            out.append(FaceSpec(
                part_id=part_id,
                face_name="cap_top",
                vertices=tri,
                local_uvs=[(0.5, 0.5), (0.5 + 0.45 * math.cos(2 * math.pi * s / sides), 0.5 + 0.45 * math.sin(2 * math.pi * s / sides)), (0.5 + 0.45 * math.cos(2 * math.pi * sn / sides), 0.5 + 0.45 * math.sin(2 * math.pi * sn / sides))],
                island_w=cw,
                island_h=ch,
                normal=n,
                tex_name=cap_tex,
                paint=cap_paint,
                uv_ref=f"{part_id}:cap_top" if s > 0 and not cap_tex else None,
                no_outline=bool(part.get("no_outline", False)),
            ))
    return out


def _build_prism_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    """Cylinder / cone / octagonal barrel implemented as a 2-ring tube."""
    tube_part = dict(part)
    tube_part["rings"] = [
        {"pos": part["base"], "radius": float(part.get("r_bottom", part.get("radius", 1.0)))},
        {"pos": part["top"], "radius": float(part.get("r_top", part.get("radius", 1.0)))},
    ]
    tube_part["sides"] = int(part.get("sides", 6))
    tube_part["cap_start"] = bool(part.get("cap_bottom", True))
    tube_part["cap_end"] = bool(part.get("cap_top", True))
    return _build_tube_faces(tube_part, part_id, textures)


def _make_card_quads(
    pos: Vec3,
    size: tuple[float, float],
    rot_deg: Vec3,
    bend: float,
    part_id: str,
    face_name: str,
    tex_name: str | None,
    paint: dict[str, Any] | None,
    tobj: dict[str, Any] | None,
    alpha_mask: bool,
    double_sided: bool,
    no_outline: bool,
    spherize_center: Vec3 | None = None,
    normal_mode: str = "flat",
) -> list[FaceSpec]:
    w, h = size
    hw, hh = w * 0.5, h * 0.5
    iw, ih = _quad_uv_px(w, h, tobj)

    if abs(bend) > 1e-4:
        # 2x1 angled V-quad so leaf card reads from grazing/edge-on angles
        l_pts = [(-hw, -hh, bend), (0.0, -hh, 0.0), (0.0, hh, 0.0), (-hw, hh, bend)]
        r_pts = [(0.0, -hh, 0.0), (hw, -hh, bend), (hw, hh, bend), (0.0, hh, 0.0)]
        quads = [
            (l_pts, [(0.0, 1.0), (0.5, 1.0), (0.5, 0.0), (0.0, 0.0)]),
            (r_pts, [(0.5, 1.0), (1.0, 1.0), (1.0, 0.0), (0.5, 0.0)]),
        ]
    else:
        pts = [(-hw, -hh, 0.0), (hw, -hh, 0.0), (hw, hh, 0.0), (-hw, hh, 0.0)]
        quads = [(pts, _unit_quad_uvs())]

    out: list[FaceSpec] = []
    for qi, (qpts, quvs) in enumerate(quads):
        wverts = [v_add(pos, _apply_part_rotation(p, (0.0, 0.0, 0.0), rot_deg)) for p in qpts]
        n, _ = tri_normal(wverts[0], wverts[1], wverts[2])
        cn: list[Vec3] | None = None
        if normal_mode == "spherize" and spherize_center is not None:
            cn = [v_norm(v_lerp(v_norm(v_sub(v, spherize_center)), (0.0, 1.0, 0.0), 0.35)) for v in wverts]
        elif normal_mode == "up":
            cn = [(0.0, 1.0, 0.0)] * len(wverts)
        out.append(FaceSpec(
            part_id=part_id,
            face_name=f"{face_name}_{qi}" if len(quads) > 1 else face_name,
            vertices=wverts,
            local_uvs=quvs,
            island_w=iw,
            island_h=ih,
            normal=n,
            custom_normals=cn,
            tex_name=tex_name,
            paint=paint,
            alpha_mask=alpha_mask,
            double_sided=double_sided,
            no_outline=no_outline,
        ))
    return out


def _build_card_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    pos = tuple(float(c) for c in part.get("pos", [0.0, 0.0, 0.0]))
    size = (float(part["size"][0]), float(part["size"][1]))
    rot = tuple(float(c) for c in part.get("rotation", [0.0, 0.0, 0.0]))
    bend = float(part.get("bend", 0.0))
    tname = part.get("tex")
    tobj = textures.get(tname) if tname else None
    alpha_mask = bool(part.get("alpha_mask", True))
    double_sided = bool(part.get("double_sided", True))
    no_outline = bool(part.get("no_outline", True))
    return _make_card_quads(
        pos, size, rot, bend, part_id, "card",
        tname, part.get("paint"), tobj, alpha_mask, double_sided, no_outline,
    )


def _build_cross_card_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    pos = tuple(float(c) for c in part.get("pos", [0.0, 0.0, 0.0]))
    size = (float(part["size"][0]), float(part["size"][1]))
    rot = tuple(float(c) for c in part.get("rotation", [0.0, 0.0, 0.0]))
    planes = max(2, min(4, int(part.get("planes", 2))))
    bend = float(part.get("bend", 0.0))
    tname = part.get("tex")
    tobj = textures.get(tname) if tname else None
    alpha_mask = bool(part.get("alpha_mask", True))
    double_sided = bool(part.get("double_sided", True))
    no_outline = bool(part.get("no_outline", True))
    out: list[FaceSpec] = []
    for i in range(planes):
        ry = rot[1] + (180.0 / planes) * i
        out.extend(_make_card_quads(
            pos, size, (rot[0], ry, rot[2]), bend, part_id, f"plane_{i}",
            tname, part.get("paint"), tobj, alpha_mask, double_sided, no_outline,
            normal_mode="up",
        ))
    return out


def _build_foliage_cluster_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    center = tuple(float(c) for c in part["center"])
    rad_raw = part.get("radius", [6.0, 5.0, 6.0])
    if isinstance(rad_raw, (int, float)):
        rx = ry = rz = float(rad_raw)
    else:
        rx, ry, rz = float(rad_raw[0]), float(rad_raw[1]), float(rad_raw[2])
    count = max(1, int(part.get("count", 10)))
    card_size = (float(part.get("card_size", [7.0, 7.0])[0]), float(part.get("card_size", [7.0, 7.0])[1]))
    bend = float(part.get("bend", 1.2))
    seed = int(part.get("seed", 1))
    normal_mode = str(part.get("normal_mode", "spherize")).lower()
    tex_choices = part.get("tex_choices") or ([part["tex"]] if part.get("tex") else [])
    alpha_mask = bool(part.get("alpha_mask", True))
    double_sided = bool(part.get("double_sided", True))
    no_outline = bool(part.get("no_outline", True))

    rng = random.Random(seed)
    golden = math.pi * (3.0 - math.sqrt(5.0))
    out: list[FaceSpec] = []

    for i in range(count):
        # Fibonacci sphere + subtle radial/angle jitter for balanced fullness from every orbit angle
        t = (i + 0.5) / count
        y_unit = 1.0 - 2.0 * t
        r_xz = math.sqrt(max(0.0, 1.0 - y_unit * y_unit))
        theta = golden * i + rng.uniform(-0.35, 0.35)
        scale_r = rng.uniform(0.68, 1.02) if count > 4 else rng.uniform(0.35, 0.65)
        dx = math.cos(theta) * r_xz * rx * scale_r
        dy = y_unit * ry * scale_r
        dz = math.sin(theta) * r_xz * rz * scale_r
        pos = (center[0] + dx, center[1] + dy, center[2] + dz)

        # Orient card generally outward from center with artistic tilt/roll variety
        yaw = math.degrees(math.atan2(dx, dz)) + rng.uniform(-35.0, 35.0)
        pitch = -math.degrees(math.atan2(dy, math.hypot(dx, dz) + 1e-5)) * 0.45 + rng.uniform(-22.0, 22.0)
        roll = rng.uniform(-45.0, 45.0)
        s_jit = rng.uniform(0.86, 1.16)
        sz = (card_size[0] * s_jit, card_size[1] * s_jit)
        tname = tex_choices[i % len(tex_choices)] if tex_choices else None
        tobj = textures.get(tname) if tname else None
        out.extend(_make_card_quads(
            pos, sz, (pitch, yaw, roll), bend, part_id, f"leaf_{i}",
            tname, part.get("paint"), tobj, alpha_mask, double_sided, no_outline,
            spherize_center=center, normal_mode=normal_mode,
        ))
    return out


def _build_mesh_faces(
    part: dict[str, Any],
    part_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    raw_verts = [tuple(float(c) for c in v) for v in part["vertices"]]
    faces = part["faces"]
    raw_uvs = part.get("uvs")
    rot = tuple(float(c) for c in part.get("rotation", [0.0, 0.0, 0.0]))
    cx = sum(v[0] for v in raw_verts) / max(1, len(raw_verts))
    cy = sum(v[1] for v in raw_verts) / max(1, len(raw_verts))
    cz = sum(v[2] for v in raw_verts) / max(1, len(raw_verts))
    origin = tuple(float(c) for c in part.get("origin", (cx, cy, cz)))
    base_tex = part.get("tex")
    base_paint = part.get("paint")
    tobj = textures.get(base_tex) if base_tex else None
    out: list[FaceSpec] = []

    for fi, idxs in enumerate(faces):
        if len(idxs) < 3:
            raise ValueError(f"{part_id}: mesh face {fi} needs >= 3 indices")
        # Fan-split n-gons > 4 into tris
        poly_groups = [idxs] if len(idxs) in (3, 4) else [[idxs[0], idxs[k], idxs[k + 1]] for k in range(1, len(idxs) - 1)]
        for pi, pg in enumerate(poly_groups):
            verts = [_apply_part_rotation(raw_verts[idx], origin, rot) for idx in pg]
            n, area = tri_normal(verts[0], verts[1], verts[2])
            if area < 1e-6:
                continue
            if raw_uvs and fi < len(raw_uvs) and len(pg) == len(raw_uvs[fi]):
                uvs = [(float(u[0]), float(u[1])) for u in raw_uvs[fi]]
                iw = int(tobj["width"]) if tobj else 8
                ih = int(tobj["height"]) if tobj else 8
            else:
                # Project onto local 2D tangent frame
                u_ax, v_ax, _ = _orthonormal_frame(n)
                pts2 = [(v_dot(p, u_ax), v_dot(p, v_ax)) for p in verts]
                min_u = min(p[0] for p in pts2)
                max_u = max(p[0] for p in pts2)
                min_v = min(p[1] for p in pts2)
                max_v = max(p[1] for p in pts2)
                span_u = max(1e-4, max_u - min_u)
                span_v = max(1e-4, max_v - min_v)
                uvs = [((p[0] - min_u) / span_u, 1.0 - (p[1] - min_v) / span_v) for p in pts2]
                iw, ih = _quad_uv_px(span_u, span_v, tobj)
            out.append(FaceSpec(
                part_id=part_id,
                face_name=f"f{fi}" if len(poly_groups) == 1 else f"f{fi}_{pi}",
                vertices=verts,
                local_uvs=uvs,
                island_w=iw,
                island_h=ih,
                normal=n,
                tex_name=base_tex,
                paint=base_paint,
                alpha_mask=bool(part.get("alpha_mask", False)),
                double_sided=bool(part.get("double_sided", False)),
                no_outline=bool(part.get("no_outline", False)),
            ))
    return out


def _expand_part(
    part: dict[str, Any],
    fallback_id: str,
    textures: dict[str, dict[str, Any]],
) -> list[FaceSpec]:
    ptype = str(part.get("type", "box")).lower()
    part_id = str(part.get("id", fallback_id))
    if ptype == "box":
        faces = _build_box_faces(part, part_id, textures)
    elif ptype == "taper_box":
        faces = _build_taper_box_faces(part, part_id, textures)
    elif ptype == "wedge":
        faces = _build_wedge_faces(part, part_id, textures)
    elif ptype == "prism":
        faces = _build_prism_faces(part, part_id, textures)
    elif ptype == "tube":
        faces = _build_tube_faces(part, part_id, textures)
    elif ptype == "card":
        faces = _build_card_faces(part, part_id, textures)
    elif ptype == "cross_card":
        faces = _build_cross_card_faces(part, part_id, textures)
    elif ptype == "foliage_cluster":
        faces = _build_foliage_cluster_faces(part, part_id, textures)
    elif ptype == "mesh":
        faces = _build_mesh_faces(part, part_id, textures)
    else:
        raise ValueError(f"{part_id}: unsupported primitive type {ptype!r}")

    if part.get("mirror_x"):
        mirrored = [_mirror_face_x(f) for f in faces]
        faces.extend(mirrored)
    return faces


# ---------------------------------------------------------------------------
# UV Atlas Packer (Shelf Best-Fit into smallest power-of-2 canvas)
# ---------------------------------------------------------------------------

def _try_pack_shelf(islands: list[AtlasIsland], aw: int, ah: int, pad: int) -> bool:
    sorted_isl = sorted(islands, key=lambda isl: (-isl.h, -isl.w, isl.key))
    x = pad
    y = pad
    row_h = 0
    placements: dict[str, tuple[int, int]] = {}
    for isl in sorted_isl:
        if isl.w + pad * 2 > aw or isl.h + pad * 2 > ah:
            return False
        if x + isl.w + pad > aw:
            x = pad
            y += row_h + pad
            row_h = 0
        if y + isl.h + pad > ah:
            return False
        placements[isl.key] = (x, y)
        x += isl.w + pad
        row_h = max(row_h, isl.h)
    for isl in islands:
        isl.x, isl.y = placements[isl.key]
    return True


def _pack_islands(
    islands: list[AtlasIsland],
    atlas_cfg: dict[str, Any],
) -> tuple[int, int, int]:
    pad = max(0, int(atlas_cfg.get("padding", 2)))
    req_w = atlas_cfg.get("width", "auto")
    req_h = atlas_cfg.get("height", "auto")

    if not islands:
        w = 32 if req_w == "auto" else int(req_w)
        h = 32 if req_h == "auto" else int(req_h)
        return w, h, pad

    if req_w != "auto" and req_h != "auto":
        aw, ah = int(req_w), int(req_h)
        if not _try_pack_shelf(islands, aw, ah, pad):
            raise ValueError(f"UV islands do not fit into fixed atlas {aw}x{ah} (padding={pad})")
        return aw, ah, pad

    for aw, ah in ATLAS_CANDIDATES:
        if req_w != "auto" and aw != int(req_w):
            continue
        if req_h != "auto" and ah != int(req_h):
            continue
        if _try_pack_shelf(islands, aw, ah, pad):
            return aw, ah, pad

    raise ValueError("UV islands exceed maximum auto atlas size (512x512)")


# ---------------------------------------------------------------------------
# Palette-Exact Pixel Painter & Edge Bleed
# ---------------------------------------------------------------------------

def _clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else (hi if v > hi else v)


def _paint_island_grid(
    isl: AtlasIsland,
    textures: dict[str, dict[str, Any]],
    palette: dict[str, tuple[int, int, int, int]],
) -> list[str]:
    w, h = isl.w, isl.h
    if isl.tex_name is not None:
        tobj = textures[isl.tex_name]
        src = tobj["grid"]
        sw, sh = int(tobj["width"]), int(tobj["height"])
        rows: list[str] = []
        for y in range(h):
            r = []
            for x in range(w):
                sy = y % sh if tobj.get("tile") else min(sh - 1, int(y * sh / max(1, h)))
                sx = x % sw if tobj.get("tile") else min(sw - 1, int(x * sw / max(1, w)))
                r.append(src[sy][sx])
            rows.append("".join(r))
        return rows

    p = isl.paint or {}
    # Pick a reasonable default fill key (first opaque non-darkest key if omitted)
    default_fill = next((k for k, c in palette.items() if k not in (".", " ") and c[3] > 0), ".")
    fill = str(p.get("fill", default_fill))
    buf: list[list[str]] = [[fill for _ in range(w)] for _ in range(h)]
    pattern = str(p.get("pattern", "solid")).lower()

    if pattern == "panel":
        # Subtle recessed border + inner bevel
        seam = p.get("seam", p.get("edge_lo", fill))
        hi = p.get("edge_hi", fill)
        if w >= 3 and h >= 3:
            for x in range(w):
                buf[0][x] = hi
                buf[h - 1][x] = seam
            for y in range(h):
                buf[y][0] = hi
                buf[y][w - 1] = seam
    elif pattern == "ribs":
        alt = str(p.get("alt", p.get("edge_lo", fill)))
        step = max(2, int(p.get("step", 2)))
        axis = str(p.get("axis", "y")).lower()
        for y in range(h):
            for x in range(w):
                if (y if axis == "y" else x) % step == step - 1:
                    buf[y][x] = alt
    elif pattern == "bark":
        mark = str(p.get("mark", p.get("edge_lo", fill)))
        shade = str(p.get("shade", fill))
        rng = random.Random(hash(isl.key) & 0xFFFF)
        # Subtle vertical bark shadow strip on one side
        for y in range(h):
            buf[y][0] = shade
            if w >= 5 and rng.random() < 0.3:
                buf[y][w - 1] = shade
        # Horizontal birch lenticels / dark knots
        for y in range(1, h - 1):
            if rng.random() < 0.24:
                x0 = rng.randint(0, max(0, w - 3))
                ln = rng.randint(2, min(4, w - x0))
                for dx in range(ln):
                    buf[y][x0 + dx] = mark
    elif pattern == "planks":
        seam = str(p.get("seam", p.get("edge_lo", fill)))
        hi = str(p.get("edge_hi", fill))
        step = max(3, int(p.get("step", 4)))
        for y in range(h):
            if y % step == 0:
                for x in range(w):
                    buf[y][x] = seam
            elif y % step == 1:
                for x in range(w):
                    buf[y][x] = hi
    elif pattern == "bricks":
        seam = str(p.get("seam", p.get("edge_lo", fill)))
        hi = str(p.get("edge_hi", fill))
        bh = max(3, int(p.get("step_y", 4)))
        bw = max(4, int(p.get("step_x", 6)))
        for y in range(h):
            row_idx = y // bh
            off = (bw // 2) if (row_idx % 2 == 1) else 0
            for x in range(w):
                if y % bh == bh - 1 or (x + off) % bw == bw - 1:
                    buf[y][x] = seam
                elif y % bh == 0:
                    buf[y][x] = hi
    elif pattern == "checker_dither":
        alt = str(p.get("alt", p.get("edge_lo", fill)))
        for y in range(h):
            for x in range(w):
                if (x + y) % 2 == 1:
                    buf[y][x] = alt

    # Explicit edge bevels & AO bands
    if "edge_hi" in p:
        hi = str(p["edge_hi"])
        for x in range(w):
            buf[0][x] = hi
        for y in range(h):
            buf[y][0] = hi
    if "edge_lo" in p:
        lo = str(p["edge_lo"])
        for x in range(w):
            buf[h - 1][x] = lo
        for y in range(h):
            buf[y][w - 1] = lo
    if "ao_top" in p:
        aot = str(p["ao_top"])
        rows_n = int(p.get("ao_top_rows", 1))
        for y in range(min(h, rows_n)):
            for x in range(w):
                buf[y][x] = aot
    if "ao_bottom" in p:
        aob = str(p["ao_bottom"])
        rows_n = int(p.get("ao_bottom_rows", 1))
        for y in range(max(0, h - rows_n), h):
            for x in range(w):
                buf[y][x] = aob

    # Explicit pixel ops: ["rect", x0, y0, x1, y1, key], ["hline", x0, x1, y, key], etc.
    for op in p.get("ops") or []:
        kind = str(op[0]).lower()
        if kind == "px":
            x, y, k = int(op[1]), int(op[2]), str(op[3])
            if 0 <= x < w and 0 <= y < h:
                buf[y][x] = k
        elif kind == "hline":
            x0, x1, y, k = int(op[1]), int(op[2]), int(op[3]), str(op[4])
            if 0 <= y < h:
                for x in range(_clamp(min(x0, x1), 0, w - 1), _clamp(max(x0, x1), 0, w - 1) + 1):
                    buf[y][x] = k
        elif kind == "vline":
            x, y0, y1, k = int(op[1]), int(op[2]), int(op[3]), str(op[4])
            if 0 <= x < w:
                for y in range(_clamp(min(y0, y1), 0, h - 1), _clamp(max(y0, y1), 0, h - 1) + 1):
                    buf[y][x] = k
        elif kind == "rect":
            x0, y0, x1, y1, k = int(op[1]), int(op[2]), int(op[3]), int(op[4]), str(op[5])
            for y in range(max(0, min(y0, y1)), min(h, max(y0, y1) + 1)):
                for x in range(max(0, min(x0, x1)), min(w, max(x0, x1) + 1)):
                    buf[y][x] = k
        elif kind == "box_outline":
            x0, y0, x1, y1, k = int(op[1]), int(op[2]), int(op[3]), int(op[4]), str(op[5])
            lx, rx = min(x0, x1), max(x0, x1)
            ty, by = min(y0, y1), max(y0, y1)
            for x in range(max(0, lx), min(w, rx + 1)):
                if 0 <= ty < h:
                    buf[ty][x] = k
                if 0 <= by < h:
                    buf[by][x] = k
            for y in range(max(0, ty), min(h, by + 1)):
                if 0 <= lx < w:
                    buf[y][lx] = k
                if 0 <= rx < w:
                    buf[y][rx] = k
        elif kind == "grid":
            # Inline stamp rows starting at (ox, oy)
            ox, oy, rows_in = int(op[1]), int(op[2]), op[3]
            for dy, rr in enumerate(rows_in):
                for dx, ch in enumerate(rr):
                    if ch not in (".", " ") and 0 <= ox + dx < w and 0 <= oy + dy < h:
                        buf[oy + dy][ox + dx] = ch
        else:
            raise ValueError(f"{isl.key}: unknown paint op {kind!r}")

    return ["".join(row) for row in buf]


def _dilate_opaque_palette_exact(
    im: Image.Image,
    bleed: int,
    protected_mask: list[bool] | None = None,
) -> Image.Image:
    """Extend opaque island colors outward into empty gutters without inventing new colors."""
    w, h = im.size
    cur = list(im.convert("RGBA").getdata()) if not hasattr(im, "get_flattened_data") else list(im.convert("RGBA").get_flattened_data())
    cards = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    diags = [(-1, -1), (1, -1), (-1, 1), (1, 1)]

    def pick_dom(hits: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
        counts: dict[tuple[int, int, int, int], int] = {}
        for c in hits:
            counts[c] = counts.get(c, 0) + 1
        best = max(counts.values())
        return sorted([c for c, cnt in counts.items() if cnt == best])[0]

    for _ in range(max(0, bleed)):
        nxt = cur[:]
        changed = False
        for y in range(h):
            for x in range(w):
                idx = y * w + x
                if cur[idx][3] > 0:
                    continue
                if protected_mask is not None and protected_mask[idx]:
                    continue
                chits = []
                for dx, dy in cards:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        nidx = ny * w + nx
                        if (protected_mask is None or not protected_mask[nidx]) and cur[nidx][3] > 0:
                            chits.append(cur[nidx])
                if chits:
                    nxt[idx] = pick_dom(chits)
                    changed = True
                    continue
                dhits = []
                for dx, dy in diags:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        nidx = ny * w + nx
                        if (protected_mask is None or not protected_mask[nidx]) and cur[nidx][3] > 0:
                            dhits.append(cur[nidx])
                if dhits:
                    nxt[idx] = pick_dom(dhits)
                    changed = True
        cur = nxt
        if not changed:
            break

    out = Image.new("RGBA", (w, h))
    out.putdata(cur)
    return out


def _fill_alpha_rgb_bleed(im: Image.Image, alpha_mask_pixels: list[bool], passes: int = 2) -> Image.Image:
    """Keep alpha=0 strictly inside alpha-cutout islands, but bleed RGB from opaque pixels to stop dark mipmap fringes."""
    w, h = im.size
    data = list(im.convert("RGBA").getdata()) if not hasattr(im, "get_flattened_data") else list(im.convert("RGBA").get_flattened_data())
    filled = [px[3] > 0 for px in data]
    nb = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)]
    for _ in range(passes):
        nxt_data = data[:]
        nxt_filled = filled[:]
        for y in range(h):
            for x in range(w):
                idx = y * w + x
                if filled[idx] or not alpha_mask_pixels[idx]:
                    continue
                rs = gs = bs = cnt = 0
                for dx, dy in nb:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and filled[ny * w + nx]:
                        c = data[ny * w + nx]
                        rs += c[0]; gs += c[1]; bs += c[2]; cnt += 1
                if cnt > 0:
                    nxt_data[idx] = (rs // cnt, gs // cnt, bs // cnt, 0)
                    nxt_filled[idx] = True
        data, filled = nxt_data, nxt_filled
    out = Image.new("RGBA", (w, h))
    out.putdata(data)
    return out


# ---------------------------------------------------------------------------
# Animation Compilation & Forward Kinematics
# ---------------------------------------------------------------------------

def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _compile_animations(
    raw_anims: list[dict[str, Any]],
    node_map: dict[str, CompiledNode],
) -> list[CompiledAnimation]:
    compiled: list[CompiledAnimation] = []
    for anim in raw_anims:
        name = str(anim["name"])
        duration = max(0.01, float(anim.get("duration", 1.0)))
        loop = bool(anim.get("loop", True))
        interp_mode = str(anim.get("interpolation", "linear")).lower()
        raw_tracks = anim.get("tracks") or {}
        tracks: list[CompiledTrack] = []

        for nid, channels in raw_tracks.items():
            if nid not in node_map:
                raise ValueError(f"Animation {name!r}: unknown node {nid!r}")
            node = node_map[nid]
            base_t = node.local_translation

            for ch_name, kfs in channels.items():
                if not kfs:
                    continue
                kfs_sorted = sorted([(float(k[0]), k[1]) for k in kfs], key=lambda item: item[0])
                if ch_name == "rotation":
                    times: list[float] = []
                    quats: list[Quat] = []
                    if interp_mode == "smooth" and len(kfs_sorted) >= 2:
                        # Subdivide each segment cleanly for universal LINEAR glTF/WebGL playback
                        for i in range(len(kfs_sorted) - 1):
                            t0, e0 = kfs_sorted[i]
                            t1, e1 = kfs_sorted[i + 1]
                            steps = 4
                            for st in range(steps):
                                u = st / steps
                                su = _smoothstep(u)
                                t_cur = t0 + (t1 - t0) * u
                                rx = float(e0[0]) + (float(e1[0]) - float(e0[0])) * su
                                ry = float(e0[1]) + (float(e1[1]) - float(e0[1])) * su
                                rz = float(e0[2]) + (float(e1[2]) - float(e0[2])) * su
                                times.append(t_cur)
                                quats.append(euler_xyz_to_quat(rx, ry, rz))
                        t_last, e_last = kfs_sorted[-1]
                        times.append(t_last)
                        quats.append(euler_xyz_to_quat(float(e_last[0]), float(e_last[1]), float(e_last[2])))
                        g_interp = "LINEAR"
                    else:
                        for t_cur, e_cur in kfs_sorted:
                            times.append(t_cur)
                            quats.append(euler_xyz_to_quat(float(e_cur[0]), float(e_cur[1]), float(e_cur[2])))
                        g_interp = "STEP" if interp_mode == "step" else "LINEAR"

                    # Ensure shortest-arc quaternion continuity
                    for i in range(1, len(quats)):
                        pq, cq = quats[i - 1], quats[i]
                        if pq[0] * cq[0] + pq[1] * cq[1] + pq[2] * cq[2] + pq[3] * cq[3] < 0.0:
                            quats[i] = (-cq[0], -cq[1], -cq[2], -cq[3])
                    tracks.append(CompiledTrack(nid, "rotation", times, quats, g_interp))

                elif ch_name == "position":
                    times = []
                    vals: list[tuple[float, ...]] = []
                    if interp_mode == "smooth" and len(kfs_sorted) >= 2:
                        for i in range(len(kfs_sorted) - 1):
                            t0, p0 = kfs_sorted[i]
                            t1, p1 = kfs_sorted[i + 1]
                            steps = 4
                            for st in range(steps):
                                u = st / steps
                                su = _smoothstep(u)
                                times.append(t0 + (t1 - t0) * u)
                                vals.append((
                                    base_t[0] + float(p0[0]) + (float(p1[0]) - float(p0[0])) * su,
                                    base_t[1] + float(p0[1]) + (float(p1[1]) - float(p0[1])) * su,
                                    base_t[2] + float(p0[2]) + (float(p1[2]) - float(p0[2])) * su,
                                ))
                        tl, pl = kfs_sorted[-1]
                        times.append(tl)
                        vals.append((base_t[0] + float(pl[0]), base_t[1] + float(pl[1]), base_t[2] + float(pl[2])))
                        g_interp = "LINEAR"
                    else:
                        for t_cur, p_cur in kfs_sorted:
                            times.append(t_cur)
                            vals.append((base_t[0] + float(p_cur[0]), base_t[1] + float(p_cur[1]), base_t[2] + float(p_cur[2])))
                        g_interp = "STEP" if interp_mode == "step" else "LINEAR"
                    tracks.append(CompiledTrack(nid, "position", times, vals, g_interp))

                elif ch_name == "scale":
                    times = []
                    vals = []
                    for t_cur, s_cur in kfs_sorted:
                        times.append(t_cur)
                        vals.append((float(s_cur[0]), float(s_cur[1]), float(s_cur[2])))
                    tracks.append(CompiledTrack(nid, "scale", times, vals, "STEP" if interp_mode == "step" else "LINEAR"))
                else:
                    raise ValueError(f"Animation {name!r}: unsupported channel {ch_name!r}")

        compiled.append(CompiledAnimation(name, duration, loop, tracks, raw_tracks))
    return compiled


def _sample_track(track: CompiledTrack, t: float) -> tuple[float, ...]:
    times = track.times
    vals = track.values
    if len(times) == 1 or t <= times[0]:
        return vals[0]
    if t >= times[-1]:
        return vals[-1]
    for i in range(len(times) - 1):
        t0, t1 = times[i], times[i + 1]
        if t0 <= t <= t1:
            if track.interpolation == "STEP" or abs(t1 - t0) < 1e-8:
                return vals[i]
            u = (t - t0) / (t1 - t0)
            if track.path == "rotation":
                return q_slerp(vals[i], vals[i + 1], u)  # type: ignore[arg-type]
            return tuple(vals[i][k] + (vals[i + 1][k] - vals[i][k]) * u for k in range(3))
    return vals[-1]


def evaluate_pose(
    model: CompiledModel,
    clip_name: str | None = None,
    t: float = 0.0,
) -> dict[str, Mat4]:
    """Compute world 4x4 transform matrix for each node (in model units)."""
    local_t: dict[str, Vec3] = {n.id: n.local_translation for n in model.nodes}
    local_q: dict[str, Quat] = {n.id: euler_xyz_to_quat(*n.rest_rotation) for n in model.nodes}
    local_s: dict[str, Vec3] = {n.id: (1.0, 1.0, 1.0) for n in model.nodes}

    if clip_name:
        anim = next((a for a in model.animations if a.name == clip_name), None)
        if anim is not None:
            t_eval = (t % anim.duration) if anim.loop and anim.duration > 0 else max(0.0, min(t, anim.duration))
            for tr in anim.tracks:
                val = _sample_track(tr, t_eval)
                if tr.path == "position":
                    local_t[tr.node_id] = (val[0], val[1], val[2])
                elif tr.path == "rotation":
                    local_q[tr.node_id] = (val[0], val[1], val[2], val[3])
                elif tr.path == "scale":
                    local_s[tr.node_id] = (val[0], val[1], val[2])

    world: dict[str, Mat4] = {}

    def visit(nid: str, parent_mat: Mat4) -> None:
        lm = mat4_from_trs(local_t[nid], local_q[nid], local_s[nid])
        wm = mat4_mul(parent_mat, lm)
        world[nid] = wm
        for cid in model.node_map[nid].children:
            visit(cid, wm)

    ident = mat4_identity()
    for rid in model.root_nodes:
        visit(rid, ident)
    return world


def compute_model_bounds(model: CompiledModel, pose_mats: dict[str, Mat4] | None = None) -> tuple[Vec3, Vec3]:
    min_x = min_y = min_z = 1e9
    max_x = max_y = max_z = -1e9
    found = False
    for node in model.nodes:
        wm = pose_mats.get(node.id, mat4_from_trs(node.pivot, (0.0, 0.0, 0.0, 1.0))) if pose_mats else mat4_from_trs(node.pivot, (0.0, 0.0, 0.0, 1.0))
        for prim in node.primitives:
            for p in prim.positions:
                wp = mat4_transform_point(wm, p)
                found = True
                if wp[0] < min_x: min_x = wp[0]
                if wp[1] < min_y: min_y = wp[1]
                if wp[2] < min_z: min_z = wp[2]
                if wp[0] > max_x: max_x = wp[0]
                if wp[1] > max_y: max_y = wp[1]
                if wp[2] > max_z: max_z = wp[2]
    if not found:
        return (-1.0, 0.0, -1.0), (1.0, 2.0, 1.0)
    return (min_x, min_y, min_z), (max_x, max_y, max_z)


# ---------------------------------------------------------------------------
# Main Compiler & Auditor
# ---------------------------------------------------------------------------

def _aabb_gap(a: tuple[Vec3, Vec3], b: tuple[Vec3, Vec3]) -> float:
    dx = max(0.0, a[0][0] - b[1][0], b[0][0] - a[1][0])
    dy = max(0.0, a[0][1] - b[1][1], b[0][1] - a[1][1])
    dz = max(0.0, a[0][2] - b[1][2], b[0][2] - a[1][2])
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def compile_model(p3d_path: Path, verify_palette: str | None = None) -> CompiledModel:
    raw = json.loads(p3d_path.read_text(encoding="utf-8"))
    meta = raw.get("meta") or {}
    name = str(meta.get("name") or p3d_path.stem.replace(".p3d", ""))
    texel_density = float(meta.get("texel_density", 16.0))
    unit_scale = 1.0 / texel_density
    style = str(meta.get("style", "shaded")).lower()
    outline_cfg = meta.get("outline") or {}
    outline_enabled = bool(outline_cfg.get("enabled", False))
    outline_color = parse_color(str(outline_cfg.get("color", "#140c1c")))
    outline_width = float(outline_cfg.get("width", 0.45))
    palette, pal_name = _resolve_palette(meta)
    emissive_keys = set(str(k) for k in (meta.get("emissive_keys") or []))
    atlas_cfg = meta.get("atlas") or {}
    bleed = max(0, int(atlas_cfg.get("bleed", 1)))

    # Validate verify_palette against declared colors
    check_pal = verify_palette or pal_name
    if verify_palette:
        vk = verify_palette.lower()
        if vk not in NAMED_PALETTES:
            raise ValueError(f"Unknown --verify-palette {verify_palette!r}")
        allowed = {h.lower() for h in NAMED_PALETTES[vk]}
        for k, rgba in palette.items():
            if rgba[3] == 0:
                continue
            hx = rgba_to_hex(rgba).lower()[:7]
            if hx not in allowed:
                raise ValueError(f"Palette key {k!r} ({hx}) is not in {verify_palette!r}")

    # Load named textures (inline ASCII grids or external .pxt files)
    textures: dict[str, dict[str, Any]] = {}
    for tname, tspec in (raw.get("textures") or {}).items():
        if "pxt" in tspec:
            pxt_p = Path(tspec["pxt"])
            if not pxt_p.is_absolute():
                pxt_p = p3d_path.parent / pxt_p
            p_pal, tw, th, tgrid, p_meta = parse_pxt_file(pxt_p)
            # Merge any new palette entries from .pxt into model palette under safe keys if needed
            remap: dict[str, str] = {}
            for pk, rgba in p_pal.items():
                if rgba[3] == 0:
                    remap[pk] = "."
                elif pk in palette and palette[pk] == rgba:
                    remap[pk] = pk
                else:
                    # Find existing matching RGBA
                    found = next((ek for ek, er in palette.items() if er == rgba), None)
                    if found:
                        remap[pk] = found
                    else:
                        if pk not in palette:
                            palette[pk] = rgba
                            remap[pk] = pk
                        else:
                            for ck in DEFAULT_PALETTE_KEYS + "GHIJLNQSUZ0123456789":
                                if ck not in palette:
                                    palette[ck] = rgba
                                    remap[pk] = ck
                                    break
            mapped_grid = ["".join(remap.get(ch, ".") for ch in row) for row in tgrid]
            textures[tname] = {
                "width": tw,
                "height": th,
                "grid": mapped_grid,
                "alpha_mask": bool(tspec.get("alpha_mask", any(ch == "." for r in mapped_grid for ch in r))),
                "tile": bool(tspec.get("tile", p_meta.get("mode") in ("seamless", "seamless_x", "seamless_y"))),
            }
        else:
            tgrid = list(tspec["grid"])
            tw = int(tspec.get("width", len(tgrid[0]) if tgrid else 0))
            th = int(tspec.get("height", len(tgrid)))
            if len(tgrid) != th:
                raise ValueError(f"Texture {tname!r}: expected {th} rows, got {len(tgrid)}")
            for ri, row in enumerate(tgrid):
                if len(row) != tw:
                    raise ValueError(f"Texture {tname!r}: row {ri} len {len(row)} != {tw}")
            textures[tname] = {
                "width": tw,
                "height": th,
                "grid": tgrid,
                "alpha_mask": bool(tspec.get("alpha_mask", False)),
                "tile": bool(tspec.get("tile", False)),
            }

    # Expand nodes & primitives in unified rest space
    raw_nodes = raw.get("nodes") or []
    if not raw_nodes:
        raise ValueError("Model must define at least one node in 'nodes'")

    raw_node_map: dict[str, dict[str, Any]] = {}
    children_map: dict[str, list[str]] = {}
    roots: list[str] = []
    for rn in raw_nodes:
        nid = str(rn["id"])
        if nid in raw_node_map:
            raise ValueError(f"Duplicate node id {nid!r}")
        raw_node_map[nid] = rn
        children_map[nid] = []

    for rn in raw_nodes:
        nid = str(rn["id"])
        pid = rn.get("parent")
        if pid is None:
            roots.append(nid)
        else:
            pid = str(pid)
            if pid not in raw_node_map:
                raise ValueError(f"Node {nid!r} references unknown parent {pid!r}")
            children_map[pid].append(nid)

    all_node_faces: dict[str, list[FaceSpec]] = {}
    face_lookup: dict[str, FaceSpec] = {}
    bb_elements: list[dict[str, Any]] = []

    for rn in raw_nodes:
        nid = str(rn["id"])
        nfaces: list[FaceSpec] = []
        for idx, part in enumerate(rn.get("parts") or []):
            pid_str = str(part.get("id", f"{nid}_p{idx}"))
            expanded = _expand_part(part, pid_str, textures)
            for f in expanded:
                nfaces.append(f)
                face_lookup[f"{f.part_id}:{f.face_name}"] = f
            # Store compact part record for Blockbench export
            bb_elements.append({"node_id": nid, "part_id": pid_str, "part": part, "faces": expanded})
        all_node_faces[nid] = nfaces

    # Deduplicate UV islands
    islands_by_key: dict[str, AtlasIsland] = {}
    for nid, nfaces in all_node_faces.items():
        for f in nfaces:
            if f.tex_name is not None:
                key = f"tex:{f.tex_name}"
                if key not in islands_by_key:
                    tobj = textures[f.tex_name]
                    islands_by_key[key] = AtlasIsland(
                        key=key, w=tobj["width"], h=tobj["height"],
                        tex_name=f.tex_name, alpha_mask=bool(tobj["alpha_mask"]) or f.alpha_mask,
                        is_tile=bool(tobj.get("tile", False)),
                    )
                f.island_key = key
            elif f.uv_ref is not None and f.uv_ref in face_lookup and face_lookup[f.uv_ref].island_key:
                f.island_key = face_lookup[f.uv_ref].island_key
            elif f.uv_ref is not None and f.uv_ref in face_lookup:
                ref_f = face_lookup[f.uv_ref]
                rkey = f"face:{ref_f.part_id}:{ref_f.face_name}"
                if rkey not in islands_by_key:
                    islands_by_key[rkey] = AtlasIsland(
                        key=rkey, w=ref_f.island_w, h=ref_f.island_h,
                        paint=ref_f.paint, alpha_mask=ref_f.alpha_mask,
                    )
                ref_f.island_key = rkey
                f.island_key = rkey
            else:
                key = f"face:{f.part_id}:{f.face_name}"
                if key not in islands_by_key:
                    islands_by_key[key] = AtlasIsland(
                        key=key, w=f.island_w, h=f.island_h,
                        paint=f.paint, alpha_mask=f.alpha_mask,
                    )
                f.island_key = key

    islands = list(islands_by_key.values())
    aw, ah, pad = _pack_islands(islands, atlas_cfg)

    # Render atlas character grid (or load external atlas_pxt override)
    atlas_buf = [["." for _ in range(aw)] for _ in range(ah)]
    alpha_mask_px = [False] * (aw * ah)

    for isl in islands:
        isl.grid = _paint_island_grid(isl, textures, palette)
        for dy in range(isl.h):
            ay = isl.y + dy
            for dx in range(isl.w):
                ax = isl.x + dx
                ch = isl.grid[dy][dx]
                if ch not in palette:
                    raise ValueError(f"Island {isl.key!r} uses undeclared palette key {ch!r}")
                atlas_buf[ay][ax] = ch
                if isl.alpha_mask:
                    alpha_mask_px[ay * aw + ax] = True

    atlas_pxt_override = meta.get("atlas_pxt")
    if atlas_pxt_override:
        ov_p = Path(atlas_pxt_override)
        if not ov_p.is_absolute():
            ov_p = p3d_path.parent / ov_p
        ov_pal, ov_w, ov_h, ov_grid, _ = parse_pxt_file(ov_p)
        if (ov_w, ov_h) != (aw, ah):
            raise ValueError(f"atlas_pxt dimensions {ov_w}x{ov_h} do not match packed atlas {aw}x{ah}")
        palette.update(ov_pal)
        atlas_buf = [list(r) for r in ov_grid]

    atlas_grid = ["".join(r) for r in atlas_buf]
    raw_im = Image.new("RGBA", (aw, ah), (0, 0, 0, 0))
    raw_pixels: list[tuple[int, int, int, int]] = []
    used_chars: set[str] = set()
    emissive_texels = 0
    has_emissive = bool(emissive_keys)

    em_pixels: list[tuple[int, int, int, int]] = []
    for y in range(ah):
        for x in range(aw):
            ch = atlas_grid[y][x]
            rgba = palette[ch]
            raw_pixels.append(rgba)
            if rgba[3] > 0:
                used_chars.add(ch)
            if has_emissive and ch in emissive_keys and rgba[3] > 0:
                em_pixels.append((rgba[0], rgba[1], rgba[2], 255))
                emissive_texels += 1
            else:
                em_pixels.append((0, 0, 0, 255))
    raw_im.putdata(raw_pixels)

    # Apply palette-exact edge bleed on opaque islands and RGB-under-alpha-0 bleed on cutout islands
    final_im = _dilate_opaque_palette_exact(raw_im, bleed, protected_mask=alpha_mask_px) if bleed > 0 else raw_im.copy()
    if any(alpha_mask_px):
        final_im = _fill_alpha_rgb_bleed(final_im, alpha_mask_px, passes=2)

    emissive_im: Image.Image | None = None
    if has_emissive and emissive_texels > 0:
        emissive_im = Image.new("RGBA", (aw, ah), (0, 0, 0, 255))
        emissive_im.putdata(em_pixels)

    # Map face local UVs to atlas [0..1] (with tiny inward epsilon so GL_NEAREST stays cleanly inside island)
    eps_u = 0.01 / aw
    eps_v = 0.01 / ah
    for nfaces in all_node_faces.values():
        for f in nfaces:
            isl = islands_by_key[f.island_key]
            auvs: list[Vec2] = []
            for lu, lv in f.local_uvs:
                if f.is_tile:
                    # Clamp tiled UVs cleanly inside island bounds if not wrapping full texture
                    lu_c = max(0.0, min(1.0, lu % 1.0 if lu > 1.0 else lu))
                    lv_c = max(0.0, min(1.0, lv % 1.0 if lv > 1.0 else lv))
                else:
                    lu_c = max(0.0, min(1.0, lu))
                    lv_c = max(0.0, min(1.0, lv))
                u = (isl.x + lu_c * isl.w) / aw
                v = (isl.y + lv_c * isl.h) / ah
                # Pull slightly toward island center
                u_mid = (isl.x + 0.5 * isl.w) / aw
                v_mid = (isl.y + 0.5 * isl.h) / ah
                u += eps_u if u < u_mid else -eps_u
                v += eps_v if v < v_mid else -eps_v
                auvs.append((u, v))
            f.atlas_uvs = auvs

    # Compile nodes, local vertices, and welded smooth outline normals
    compiled_nodes: list[CompiledNode] = []
    node_map: dict[str, CompiledNode] = {}
    all_densities: list[float] = []
    degenerate_tris = 0
    total_tris = 0
    total_verts = 0
    alpha_tris = 0

    for rn in raw_nodes:
        nid = str(rn["id"])
        pid = str(rn["parent"]) if rn.get("parent") is not None else None
        pivot = tuple(float(c) for c in rn.get("pivot", [0.0, 0.0, 0.0]))
        parent_pivot = tuple(float(c) for c in raw_node_map[pid].get("pivot", [0.0, 0.0, 0.0])) if pid else (0.0, 0.0, 0.0)
        local_t = v_sub(pivot, parent_pivot)
        rest_rot = tuple(float(c) for c in rn.get("rotation", [0.0, 0.0, 0.0]))
        nfaces = all_node_faces[nid]

        # Precompute welded smooth outline normals per rest position across opaque non-no_outline faces
        weld_accum: dict[tuple[int, int, int], Vec3] = {}
        for f in nfaces:
            if f.alpha_mask or f.no_outline:
                continue
            pts = f.vertices
            tris = [(0, 1, 2)] if len(pts) == 3 else [(0, 1, 2), (0, 2, 3)]
            for i0, i1, i2 in tris:
                fn, area = tri_normal(pts[i0], pts[i1], pts[i2])
                if area < 1e-8:
                    continue
                weighted = v_scale(fn, area)
                for vi in (i0, i1, i2):
                    key_p = (round(pts[vi][0] * 1000), round(pts[vi][1] * 1000), round(pts[vi][2] * 1000))
                    prev = weld_accum.get(key_p, (0.0, 0.0, 0.0))
                    weld_accum[key_p] = v_add(prev, weighted)

        # Bucket faces by (alpha_mask, double_sided, no_outline)
        buckets: dict[tuple[bool, bool, bool], CompiledPrimitive] = {}
        r_min_x = r_min_y = r_min_z = 1e9
        r_max_x = r_max_y = r_max_z = -1e9
        has_pts = False

        for f in nfaces:
            bkey = (bool(f.alpha_mask), bool(f.double_sided), bool(f.no_outline))
            prim = buckets.get(bkey)
            if prim is None:
                prim = CompiledPrimitive(bkey[0], bkey[1], bkey[2], [], [], [], [], [])
                buckets[bkey] = prim

            base_idx = len(prim.positions)
            for vi, wp in enumerate(f.vertices):
                has_pts = True
                if wp[0] < r_min_x: r_min_x = wp[0]
                if wp[1] < r_min_y: r_min_y = wp[1]
                if wp[2] < r_min_z: r_min_z = wp[2]
                if wp[0] > r_max_x: r_max_x = wp[0]
                if wp[1] > r_max_y: r_max_y = wp[1]
                if wp[2] > r_max_z: r_max_z = wp[2]
                prim.positions.append(v_sub(wp, pivot))
                sn = f.custom_normals[vi] if f.custom_normals else f.normal
                prim.normals.append(v_norm(sn, f.normal))
                key_p = (round(wp[0] * 1000), round(wp[1] * 1000), round(wp[2] * 1000))
                on = v_norm(weld_accum.get(key_p, f.normal), f.normal) if not (f.alpha_mask or f.no_outline) else f.normal
                prim.outline_normals.append(on)
                prim.uvs.append(f.atlas_uvs[vi])
                total_verts += 1

            tris = [(0, 1, 2)] if len(f.vertices) == 3 else [(0, 1, 2), (0, 2, 3)]
            for i0, i1, i2 in tris:
                prim.indices.extend([base_idx + i0, base_idx + i1, base_idx + i2])
                prim.face_sources.append(f"{f.part_id}:{f.face_name}")
                total_tris += 1
                if f.alpha_mask:
                    alpha_tris += 1
                _, area3 = tri_normal(f.vertices[i0], f.vertices[i1], f.vertices[i2])
                if area3 < 1e-6:
                    degenerate_tris += 1
                elif not f.is_tile:
                    u0, v0 = f.atlas_uvs[i0]
                    u1, v1 = f.atlas_uvs[i1]
                    u2, v2 = f.atlas_uvs[i2]
                    tex_area = 0.5 * abs((u1 - u0) * (v2 - v0) - (u2 - u0) * (v1 - v0)) * aw * ah
                    if tex_area > 0.05 and area3 > 0.25:
                        all_densities.append(math.sqrt(tex_area / area3))

        cnode = CompiledNode(
            id=nid,
            parent=pid,
            children=children_map[nid],
            pivot=pivot,
            local_translation=local_t,
            rest_rotation=rest_rot,
            primitives=list(buckets.values()),
            raw_parts=rn.get("parts") or [],
            rest_aabb=((r_min_x, r_min_y, r_min_z), (r_max_x, r_max_y, r_max_z)) if has_pts else None,
        )
        compiled_nodes.append(cnode)
        node_map[nid] = cnode

    # Compile animations
    animations = _compile_animations(raw.get("animations") or [], node_map)

    # Compute audit stats
    packed_px = sum(isl.w * isl.h for isl in islands)
    atlas_util = (packed_px / (aw * ah)) * 100.0 if aw * ah > 0 else 0.0
    dens_med = statistics.median(all_densities) if all_densities else 1.0
    dens_min = min(all_densities) if all_densities else 1.0
    dens_max = max(all_densities) if all_densities else 1.0
    dens_outliers = sum(1 for d in all_densities if d < dens_med * 0.55 or d > dens_med * 1.75)

    gap_warnings: list[str] = []
    for n in compiled_nodes:
        if n.parent and n.rest_aabb and node_map[n.parent].rest_aabb:
            gap = _aabb_gap(n.rest_aabb, node_map[n.parent].rest_aabb)  # type: ignore[arg-type]
            if gap > 2.0:
                gap_warnings.append(f"{n.id} -> {n.parent}: gap {gap:.2f}u")

    # Ground check using temp dummy bounds
    tmp_min_y = min((n.rest_aabb[0][1] for n in compiled_nodes if n.rest_aabb), default=0.0)
    tmp_max_y = max((n.rest_aabb[1][1] for n in compiled_nodes if n.rest_aabb), default=0.0)

    audit: dict[str, Any] = {
        "name": name,
        "tris": total_tris,
        "verts": total_verts,
        "nodes": len(compiled_nodes),
        "animations": len(animations),
        "alphaMaskTris": alpha_tris,
        "emissiveTexels": emissive_texels,
        "islands": len(islands),
        "atlasSize": [aw, ah],
        "atlasUtilPct": round(atlas_util, 1),
        "texelDensity": {
            "targetPxPerM": texel_density,
            "minRatio": round(dens_min, 2),
            "medianRatio": round(dens_med, 2),
            "maxRatio": round(dens_max, 2),
            "outliers": dens_outliers,
        },
        "degenerateTris": degenerate_tris,
        "minY": round(tmp_min_y, 3),
        "height": round(tmp_max_y - tmp_min_y, 3),
        "grounded": abs(tmp_min_y) <= 0.15,
        "gapWarnings": gap_warnings,
        "colorsUsed": len(used_chars),
        "paletteName": check_pal,
    }

    return CompiledModel(
        name=name,
        source_path=p3d_path,
        texel_density=texel_density,
        unit_scale=unit_scale,
        style=style,
        outline_enabled=outline_enabled,
        outline_color=outline_color,
        outline_width=outline_width,
        palette=palette,
        palette_name=pal_name,
        emissive_keys=emissive_keys,
        atlas_width=aw,
        atlas_height=ah,
        bleed=bleed,
        padding=pad,
        atlas_grid=atlas_grid,
        atlas_raw_im=raw_im,
        atlas_im=final_im,
        emissive_im=emissive_im,
        islands=islands,
        nodes=compiled_nodes,
        node_map=node_map,
        root_nodes=roots,
        animations=animations,
        audit=audit,
        raw_json=raw,
        bb_elements=bb_elements,
    )
