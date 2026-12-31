#!/usr/bin/env python3
"""Build a self-contained interactive inline HTML sprite/animation player from .spr files."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from render_sprite import parse_sprite_file, rgba_to_hex  # noqa: E402

DEFAULT_TEMPLATE = SCRIPT_DIR.parent / "assets" / "player_template.html"
PLACEHOLDER = "__SPRITES_DATA_JSON__"


def sprite_to_payload(spr_path: Path) -> dict:
    """Convert a parsed .spr file into the JSON structure consumed by player_template.html."""
    sprite = parse_sprite_file(spr_path)
    palette_map: dict[str, str | None] = {}
    for key, rgba in sprite.palette.items():
        if key == " ":
            continue
        palette_map[key] = None if rgba[3] == 0 else rgba_to_hex(rgba)

    return {
        "name": sprite.name,
        "width": sprite.width,
        "height": sprite.height,
        "paletteName": sprite.meta.get("palette"),
        "palette": palette_map,
        "loop": sprite.loop,
        "frames": [
            {
                "name": frame.name,
                "duration_ms": frame.duration_ms,
                "grid": frame.grid,
            }
            for frame in sprite.frames
        ],
        "sprSource": spr_path.read_text(encoding="utf-8"),
    }


def build_data_line(spr_paths: list[Path], active_name: str | None = None) -> str:
    """Return the standalone JS `const APP_DATA = {...};` line for fast 1-line updates."""
    sprites = [sprite_to_payload(p) for p in spr_paths]
    active_index = 0
    if active_name is not None:
        for i, item in enumerate(sprites):
            if item["name"] == active_name:
                active_index = i
                break
        else:
            available = ", ".join(s["name"] for s in sprites)
            raise ValueError(f"Active sprite {active_name!r} not found; available: {available}")

    payload = {"sprites": sprites, "activeIndex": active_index}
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
    spr_paths: list[Path],
    template_path: Path,
    active_name: str | None = None,
    compact: bool = True,
) -> str:
    template = template_path.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise ValueError(f"Template {template_path} is missing placeholder {PLACEHOLDER}")

    if compact:
        template = _compact_template(template)

    data_line = build_data_line(spr_paths, active_name=active_name)
    target = f"const APP_DATA = {PLACEHOLDER};"
    if target in template:
        return template.replace(target, data_line, 1)
    data_json = data_line[len("const APP_DATA = ") : -1]
    return template.replace(PLACEHOLDER, data_json, 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a self-contained HTML preview player from one or more .spr files."
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="Input .spr file(s)")
    parser.add_argument(
        "--out",
        default=None,
        help="Output file path, or '-' for stdout (required unless --data-line is set)",
    )
    parser.add_argument(
        "--active",
        type=str,
        default=None,
        help="Sprite name to select initially when multiple .spr files are provided",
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
            output = build_data_line(args.inputs, active_name=args.active) + "\n"
        else:
            output = build_player_html(
                args.inputs,
                args.template,
                active_name=args.active,
                compact=not args.no_compact,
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
            print(f"Wrote APP_DATA line: {out_path} ({len(args.inputs)} sprite(s), {size_b} B)")
        else:
            app_line = _find_app_data_line(output)
            line_info = f", APP_DATA at line {app_line}" if app_line is not None else ""
            print(f"Built player: {out_path} ({len(args.inputs)} sprite(s), {size_b} B{line_info})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
