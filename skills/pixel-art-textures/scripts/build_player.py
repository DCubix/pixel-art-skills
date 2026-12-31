#!/usr/bin/env python3
"""Build a self-contained interactive inline HTML texture player from .pxt files."""

from __future__ import annotations

import argparse
import base64
import io
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from analyze_uv import analyze_uv_layout, render_wireframe_overlay  # noqa: E402
from render_texture import (  # noqa: E402
    analyze_seams,
    audit_uv_coverage,
    dilate_rgba_palette_exact,
    parse_texture_file,
    render_frame,
    resolve_uv_layout_path,
    rgba_to_hex,
)

DEFAULT_TEMPLATE = SCRIPT_DIR.parent / "assets" / "player_template.html"
PLACEHOLDER = "__TEXTURES_DATA_JSON__"


def _image_to_data_url(im) -> str:
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def texture_to_payload(pxt_path: Path, uv_layout_override: Path | None = None) -> dict:
    """Convert a parsed .pxt file into the JSON structure consumed by player_template.html."""
    tex = parse_texture_file(pxt_path)
    palette_map: dict[str, str | None] = {}
    for key, rgba in tex.palette.items():
        if key == " ":
            continue
        palette_map[key] = None if rgba[3] == 0 else rgba_to_hex(rgba)

    raw_im0, _, _ = render_frame(tex.palette, tex.frames[0].grid)
    final_im0 = dilate_rgba_palette_exact(raw_im0, tex.bleed) if (tex.mode == "uv" and tex.bleed > 0) else raw_im0
    seam_info = analyze_seams(final_im0, tex.mode)

    uv_overlay_data_url: str | None = None
    uv_cov_pct: float | None = None
    uv_missing_px: int | None = None
    uv_island_count: int | None = None
    if tex.mode == "uv":
        uv_path = uv_layout_override if uv_layout_override is not None else resolve_uv_layout_path(tex.uv_layout, pxt_path)
        if uv_path is not None:
            analysis = analyze_uv_layout(uv_path, target_size=(tex.width, tex.height))
            cov = audit_uv_coverage(raw_im0, analysis)
            uv_cov_pct = cov["coveragePct"]
            uv_missing_px = cov["missingPixels"]
            uv_island_count = len(analysis.islands)
            max_side = 256
            if max(tex.width, tex.height) >= max_side:
                ov_size = (tex.width, tex.height)
            else:
                scale = max(1, min(8, round(max_side / max(tex.width, tex.height))))
                ov_size = (tex.width * scale, tex.height * scale)
            ov_im = render_wireframe_overlay(analysis, ov_size, color=(0, 245, 255, 235), halo=(16, 20, 28, 175))
            uv_overlay_data_url = _image_to_data_url(ov_im)

    return {
        "name": tex.name,
        "width": tex.width,
        "height": tex.height,
        "mode": tex.mode,
        "tile": list(tex.tile),
        "bleed": tex.bleed,
        "paletteName": tex.meta.get("palette"),
        "palette": palette_map,
        "loop": tex.loop,
        "frames": [
            {
                "name": frame.name,
                "duration_ms": frame.duration_ms,
                "grid": frame.grid,
            }
            for frame in tex.frames
        ],
        "seamInfo": seam_info,
        "uvOverlayDataUrl": uv_overlay_data_url,
        "uvCoveragePct": uv_cov_pct,
        "uvMissingPx": uv_missing_px,
        "uvIslandCount": uv_island_count,
        "pxtSource": pxt_path.read_text(encoding="utf-8"),
    }


def build_data_line(
    pxt_paths: list[Path],
    active_name: str | None = None,
    uv_layout_override: Path | None = None,
) -> str:
    """Return the standalone JS `const APP_DATA = {...};` line for fast 1-line updates."""
    textures = [texture_to_payload(p, uv_layout_override=uv_layout_override) for p in pxt_paths]
    active_index = 0
    if active_name is not None:
        for i, item in enumerate(textures):
            if item["name"] == active_name:
                active_index = i
                break
        else:
            available = ", ".join(t["name"] for t in textures)
            raise ValueError(f"Active texture {active_name!r} not found; available: {available}")

    payload = {"textures": textures, "activeIndex": active_index}
    data_json = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return f"const APP_DATA = {data_json};"


def _compact_template(template: str) -> str:
    """Safely shrink template lines while keeping APP_DATA on its own standalone line."""
    out_lines: list[str] = []
    for raw_line in template.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("<!--") and line.endswith("-->"):
            continue
        if line.startswith("//"):
            continue
        out_lines.append(line)
    return "\n".join(out_lines) + "\n"


def _find_app_data_line(html: str) -> int | None:
    for idx, line in enumerate(html.splitlines(), start=1):
        if line.lstrip().startswith("const APP_DATA = "):
            return idx
    return None


def build_player_html(
    pxt_paths: list[Path],
    template_path: Path,
    active_name: str | None = None,
    compact: bool = True,
    uv_layout_override: Path | None = None,
) -> str:
    template = template_path.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise ValueError(f"Template {template_path} is missing placeholder {PLACEHOLDER}")

    if compact:
        template = _compact_template(template)

    data_line = build_data_line(pxt_paths, active_name=active_name, uv_layout_override=uv_layout_override)
    target = f"const APP_DATA = {PLACEHOLDER};"
    if target in template:
        return template.replace(target, data_line, 1)
    data_json = data_line[len("const APP_DATA = ") : -1]
    return template.replace(PLACEHOLDER, data_json, 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a self-contained HTML preview player from one or more .pxt texture files."
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="Input .pxt file(s)")
    parser.add_argument(
        "--out",
        default=None,
        help="Output file path, or '-' for stdout (required unless --data-line is set)",
    )
    parser.add_argument(
        "--active",
        type=str,
        default=None,
        help="Texture name to select initially when multiple .pxt files are provided",
    )
    parser.add_argument(
        "--uv-layout",
        type=Path,
        default=None,
        help="Optional override path for UV layout wireframe image",
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=DEFAULT_TEMPLATE,
        help="Path to player_template.html",
    )
    parser.add_argument(
        "--data-line",
        action="store_true",
        help="Emit only the standalone `const APP_DATA = {...};` line for 1-line player updates",
    )
    parser.add_argument(
        "--no-compact",
        action="store_true",
        help="Disable safe line-level template compacting",
    )
    args = parser.parse_args(argv)

    if not args.data_line and args.out is None:
        parser.error("--out is required unless --data-line is specified")

    try:
        if args.data_line:
            output = build_data_line(args.inputs, active_name=args.active, uv_layout_override=args.uv_layout) + "\n"
        else:
            output = build_player_html(
                args.inputs,
                args.template,
                active_name=args.active,
                compact=not args.no_compact,
                uv_layout_override=args.uv_layout,
            )
    except (OSError, ValueError) as exc:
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
            print(f"Wrote APP_DATA line: {out_path} ({len(args.inputs)} texture(s), {size_b} B)")
        else:
            app_line = _find_app_data_line(output)
            line_info = f", APP_DATA at line {app_line}" if app_line is not None else ""
            print(f"Built player: {out_path} ({len(args.inputs)} texture(s), {size_b} B{line_info})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
