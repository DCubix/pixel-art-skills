#!/usr/bin/env python3
"""Build a self-contained inline interactive WebGL 3D HTML player from .p3d.json files."""

from __future__ import annotations

import argparse
import base64
import io
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from exporters import build_atlas_pxt_text, build_bbmodel_dict  # noqa: E402
from p3d_core import (  # noqa: E402
    CompiledModel,
    compile_model,
    compute_model_bounds,
    evaluate_pose,
    rgba_to_hex,
    v_len,
    v_sub,
)

DEFAULT_TEMPLATE = SCRIPT_DIR.parent / "assets" / "player_template.html"
PLACEHOLDER = "__MODELS_DATA_JSON__"


def _png_data_url(im) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _r4(x: float) -> float:
    return round(float(x), 4)


def model_to_payload(p3d_path: Path, verify_palette: str | None = None) -> dict[str, Any]:
    model: CompiledModel = compile_model(p3d_path, verify_palette=verify_palette)
    mn, mx = compute_model_bounds(model, evaluate_pose(model, None, 0.0))
    center = [
        _r4((mn[0] + mx[0]) * 0.5),
        _r4((mn[1] + mx[1]) * 0.5),
        _r4((mn[2] + mx[2]) * 0.5),
    ]
    radius = _r4(max(1.0, v_len(v_sub(mx, mn)) * 0.5))

    nodes_out: list[dict[str, Any]] = []
    for n in model.nodes:
        prims_out: list[dict[str, Any]] = []
        for p in n.primitives:
            if not p.indices:
                continue
            prims_out.append({
                "alphaMask": p.alpha_mask,
                "doubleSided": p.double_sided,
                "noOutline": p.no_outline,
                "pos": [_r4(c) for v in p.positions for c in v],
                "norm": [_r4(c) for v in p.normals for c in v],
                "onorm": [_r4(c) for v in p.outline_normals for c in v],
                "uv": [_r4(c) for v in p.uvs for c in v],
                "idx": list(p.indices),
            })
        nodes_out.append({
            "id": n.id,
            "parent": n.parent,
            "children": n.children,
            "pivot": [_r4(c) for c in n.pivot],
            "localT": [_r4(c) for c in n.local_translation],
            "restRot": [_r4(c) for c in n.rest_rotation],
            "prims": prims_out,
        })

    anims_out: list[dict[str, Any]] = []
    for a in model.animations:
        tracks_out = []
        for tr in a.tracks:
            tracks_out.append({
                "node": tr.node_id,
                "path": tr.path,
                "interp": tr.interpolation,
                "times": [_r4(t) for t in tr.times],
                "values": [_r4(c) for tup in tr.values for c in tup],
            })
        anims_out.append({
            "name": a.name,
            "duration": _r4(a.duration),
            "loop": a.loop,
            "tracks": tracks_out,
        })

    # Compact bbmodel (strip embedded base64 texture source; client injects atlasDataUrl)
    bb = build_bbmodel_dict(model)
    for t in bb.get("textures") or []:
        t["source"] = "__ATLAS_DATA_URL__"

    # Used opaque palette swatches
    used_keys = sorted({ch for row in model.atlas_grid for ch in row if ch in model.palette and model.palette[ch][3] > 0})
    swatches = [rgba_to_hex(model.palette[k]) for k in used_keys]

    return {
        "name": model.name,
        "texelDensity": model.texel_density,
        "unitScale": model.unit_scale,
        "style": model.style,
        "outline": {
            "enabled": model.outline_enabled,
            "color": rgba_to_hex(model.outline_color),
            "width": _r4(model.outline_width),
        },
        "bounds": {"min": [_r4(c) for c in mn], "max": [_r4(c) for c in mx], "center": center, "radius": radius},
        "atlas": {
            "width": model.atlas_width,
            "height": model.atlas_height,
            "dataUrl": _png_data_url(model.atlas_im),
            "emissiveUrl": _png_data_url(model.emissive_im) if model.emissive_im is not None else None,
            "islands": [
                {"key": isl.key, "x": isl.x, "y": isl.y, "w": isl.w, "h": isl.h, "alphaMask": isl.alpha_mask}
                for isl in model.islands
            ],
        },
        "swatches": swatches,
        "nodes": nodes_out,
        "roots": model.root_nodes,
        "animations": anims_out,
        "audit": model.audit,
        "bbmodelTemplate": bb,
        "pxtSource": build_atlas_pxt_text(model),
        "p3dSource": p3d_path.read_text(encoding="utf-8"),
    }


def build_data_line(
    p3d_paths: list[Path],
    active_name: str | None = None,
    verify_palette: str | None = None,
) -> str:
    models = [model_to_payload(p, verify_palette=verify_palette) for p in p3d_paths]
    active_index = 0
    if active_name is not None:
        for i, m in enumerate(models):
            if m["name"] == active_name:
                active_index = i
                break
        else:
            avail = ", ".join(m["name"] for m in models)
            raise ValueError(f"Active model {active_name!r} not found; available: {avail}")
    payload = {"models": models, "activeIndex": active_index}
    data_json = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return f"const APP_DATA = {data_json};"


def _compact_template(template: str) -> str:
    """Safely trim blank lines and standalone HTML/JS comment lines while preserving APP_DATA on its own line."""
    out_lines: list[str] = []
    for raw_line in template.splitlines():
        s = raw_line.strip()
        if not s:
            continue
        if s.startswith("<!--") and s.endswith("-->"):
            continue
        if s.startswith("//"):
            continue
        out_lines.append(s)
    return "\n".join(out_lines) + "\n"


def _find_app_data_line(html: str) -> int | None:
    for idx, line in enumerate(html.splitlines(), start=1):
        if line.lstrip().startswith("const APP_DATA = "):
            return idx
    return None


def build_player_html(
    p3d_paths: list[Path],
    template_path: Path,
    active_name: str | None = None,
    compact: bool = True,
    verify_palette: str | None = None,
) -> str:
    template = template_path.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise ValueError(f"Template {template_path} is missing placeholder {PLACEHOLDER}")
    if compact:
        template = _compact_template(template)
    data_line = build_data_line(p3d_paths, active_name=active_name, verify_palette=verify_palette)
    target = f"const APP_DATA = {PLACEHOLDER};"
    if target in template:
        return template.replace(target, data_line, 1)
    return template.replace(PLACEHOLDER, data_line[len("const APP_DATA = ") : -1], 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build an inline interactive WebGL 3D HTML player from .p3d.json files.")
    parser.add_argument("inputs", nargs="+", type=Path, help="Input .p3d.json file(s)")
    parser.add_argument("--out", default=None, help="Output HTML path or '-' for stdout")
    parser.add_argument("--active", type=str, default=None, help="Initial model name when multiple inputs are passed")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE, help="Path to player_template.html")
    parser.add_argument("--data-line", action="store_true", help="Emit only standalone `const APP_DATA = {...};` line")
    parser.add_argument("--verify-palette", type=str, default=None, help="Verify colors against built-in palette")
    parser.add_argument("--no-compact", action="store_true", help="Disable line-level template compaction")
    args = parser.parse_args(argv)

    if not args.data_line and args.out is None:
        parser.error("--out is required unless --data-line is specified")

    try:
        if args.data_line:
            output = build_data_line(args.inputs, active_name=args.active, verify_palette=args.verify_palette) + "\n"
        else:
            output = build_player_html(
                args.inputs,
                args.template,
                active_name=args.active,
                compact=not args.no_compact,
                verify_palette=args.verify_palette,
            )
    except (OSError, ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.out is None or args.out == "-":
        sys.stdout.write(output)
    else:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8")
        size_b = len(output.encode("utf-8"))
        if args.data_line:
            print(f"Wrote APP_DATA line: {out_path} ({len(args.inputs)} model(s), {size_b} B)")
        else:
            app_line = _find_app_data_line(output)
            line_info = f", APP_DATA at line {app_line}" if app_line is not None else ""
            print(f"Built player: {out_path} ({len(args.inputs)} model(s), {size_b} B{line_info})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
