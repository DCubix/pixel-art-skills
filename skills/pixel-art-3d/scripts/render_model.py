#!/usr/bin/env python3
"""CLI tool to compile, audit, export, and render OpenGL ES 2.0 QA sheets for .p3d.json models."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from exporters import (  # noqa: E402
    export_atlas_pxt,
    export_bbmodel,
    export_glb,
    export_obj_mtl,
    export_uv_guide,
    render_uv_guide_image,
)
from gl_render import GLOffscreenContext, UploadedModel, render_view  # noqa: E402
from p3d_core import CompiledModel, compile_model, evaluate_pose  # noqa: E402

PANEL_SIZE = 280


def _fit_center(im: Image.Image, box_w: int, box_h: int, bg: tuple[int, int, int, int] = (24, 28, 36, 255)) -> Image.Image:
    out = Image.new("RGBA", (box_w, box_h), bg)
    iw, ih = im.size
    if iw <= box_w and ih <= box_h:
        out.paste(im, ((box_w - iw) // 2, (box_h - ih) // 2), im)
        return out
    scale = min(box_w / iw, box_h / ih)
    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
    r = im.resize((nw, nh), Image.Resampling.NEAREST)
    out.paste(r, ((box_w - nw) // 2, (box_h - nh) // 2), r)
    return out


def build_qa_sheet(
    model: CompiledModel,
    ctx: GLOffscreenContext,
    uploaded: UploadedModel,
    out_path: Path,
    outline_override: bool | None = None,
) -> Path:
    bg_hero = (42, 47, 58, 255)
    bg_gray = (28, 32, 40, 255)
    pose0 = evaluate_pose(model, None, 0.0)

    panels: list[tuple[str, Image.Image]] = [
        ("3/4 Hero (35° / 20°)", render_view(ctx, uploaded, 35.0, 20.0, PANEL_SIZE, PANEL_SIZE, pose0, outline_override=outline_override, bg_rgba=bg_hero)),
        ("Front (0° / 6°)", render_view(ctx, uploaded, 0.0, 6.0, PANEL_SIZE, PANEL_SIZE, pose0, outline_override=outline_override, bg_rgba=bg_hero)),
        ("Side (90° / 6°)", render_view(ctx, uploaded, 90.0, 6.0, PANEL_SIZE, PANEL_SIZE, pose0, outline_override=outline_override, bg_rgba=bg_hero)),
        ("Back 3/4 (215° / 22°)", render_view(ctx, uploaded, 215.0, 22.0, PANEL_SIZE, PANEL_SIZE, pose0, outline_override=outline_override, bg_rgba=bg_hero)),
        ("Grayscale + Wireframe", render_view(ctx, uploaded, 35.0, 20.0, PANEL_SIZE, PANEL_SIZE, pose0, outline_override=outline_override, wireframe=True, grayscale=True, bg_rgba=bg_gray)),
        (f"UV Atlas ({model.atlas_width}x{model.atlas_height}, {model.audit['atlasUtilPct']}%)", _fit_center(render_uv_guide_image(model, PANEL_SIZE - 8), PANEL_SIZE, PANEL_SIZE, bg_gray)),
    ]

    pad = 8
    header_h = 26
    footer_h = 28
    label_h = 18
    cols, rows = 3, 2
    cw = cols * PANEL_SIZE + (cols + 1) * pad
    ch = header_h + rows * (PANEL_SIZE + label_h) + (rows + 1) * pad + footer_h
    sheet = Image.new("RGBA", (cw, ch), (17, 20, 26, 255))
    draw = ImageDraw.Draw(sheet)

    a = model.audit
    td = a["texelDensity"]
    title = f"PIXEL-ART 3D QA  |  {model.name}  |  style={model.style}  |  outline={'on' if (model.outline_enabled if outline_override is None else outline_override) else 'off'}  |  GL: {ctx.renderer_name.split('(')[0].strip()}"
    draw.rectangle([0, 0, cw, header_h], fill=(24, 28, 36, 255))
    draw.text((pad, 7), title, fill=(224, 232, 245, 255))

    for i, (lbl, pim) in enumerate(panels):
        c = i % cols
        r = i // cols
        x0 = pad + c * (PANEL_SIZE + pad)
        y0 = header_h + pad + r * (PANEL_SIZE + label_h + pad)
        draw.rectangle([x0 - 1, y0 - 1, x0 + PANEL_SIZE, y0 + PANEL_SIZE + label_h], outline=(52, 60, 74, 255))
        sheet.paste(pim, (x0, y0))
        draw.rectangle([x0, y0 + PANEL_SIZE, x0 + PANEL_SIZE, y0 + PANEL_SIZE + label_h], fill=(24, 28, 36, 255))
        draw.text((x0 + 6, y0 + PANEL_SIZE + 3), lbl, fill=(180, 194, 214, 255))

    gaps = f" | GAPS: {len(a['gapWarnings'])}" if a["gapWarnings"] else ""
    degen = f" | DEGEN: {a['degenerateTris']}" if a["degenerateTris"] else ""
    grounded_str = "OK" if a["grounded"] else f"NO (minY={a['minY']})"
    footer = (
        f"Tris: {a['tris']}  Verts: {a['verts']}  Nodes: {a['nodes']}  Anims: {a['animations']}  "
        f"TD: {td['medianRatio']:.2f} ({td['minRatio']:.2f}-{td['maxRatio']:.2f}, out={td['outliers']})  "
        f"Grounded: {grounded_str}  Colors: {a['colorsUsed']}{gaps}{degen}"
    )
    draw.rectangle([0, ch - footer_h, cw, ch], fill=(24, 28, 36, 255))
    draw.text((pad, ch - footer_h + 8), footer, fill=(158, 218, 178, 255) if (a["grounded"] and not a["gapWarnings"] and not a["degenerateTris"]) else (246, 186, 102, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path


def build_anim_qa_strip(
    model: CompiledModel,
    ctx: GLOffscreenContext,
    uploaded: UploadedModel,
    out_path: Path,
    clip_name: str | None = None,
    outline_override: bool | None = None,
) -> Path | None:
    if not model.animations:
        return None
    anim = next((a for a in model.animations if a.name == clip_name), model.animations[0]) if clip_name else model.animations[0]
    p_sz = 200
    n_poses = 5
    pad = 6
    hdr_h = 24
    lbl_h = 18
    cw = n_poses * p_sz + (n_poses + 1) * pad
    ch = hdr_h + p_sz + lbl_h + pad * 2
    sheet = Image.new("RGBA", (cw, ch), (17, 20, 26, 255))
    draw = ImageDraw.Draw(sheet)
    draw.rectangle([0, 0, cw, hdr_h], fill=(24, 28, 36, 255))
    draw.text((pad, 6), f"ANIM QA  |  {model.name}  |  clip={anim.name} ({anim.duration:.2f}s, loop={anim.loop})", fill=(224, 232, 245, 255))

    for i in range(n_poses):
        frac = i / n_poses
        t = anim.duration * frac
        pose = evaluate_pose(model, anim.name, t)
        im = render_view(ctx, uploaded, 35.0, 18.0, p_sz, p_sz, pose, outline_override=outline_override, bg_rgba=(42, 47, 58, 255))
        x0 = pad + i * (p_sz + pad)
        y0 = hdr_h + pad
        draw.rectangle([x0 - 1, y0 - 1, x0 + p_sz, y0 + p_sz + lbl_h], outline=(52, 60, 74, 255))
        sheet.paste(im, (x0, y0))
        draw.rectangle([x0, y0 + p_sz, x0 + p_sz, y0 + p_sz + lbl_h], fill=(24, 28, 36, 255))
        draw.text((x0 + 6, y0 + p_sz + 3), f"{int(frac * 100)}%  (t={t:.2f}s)", fill=(180, 194, 214, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path


def build_turntable_gif(
    model: CompiledModel,
    ctx: GLOffscreenContext,
    uploaded: UploadedModel,
    out_path: Path,
    frames: int = 20,
    size: int = 220,
    clip_name: str | None = None,
    outline_override: bool | None = None,
) -> Path:
    anim = None
    if clip_name:
        anim = next((a for a in model.animations if a.name == clip_name), None)
    elif model.animations:
        anim = model.animations[0]

    raw_frames: list[Image.Image] = []
    for i in range(frames):
        yaw = (360.0 * i) / frames
        t = (anim.duration * i / frames) if anim else 0.0
        pose = evaluate_pose(model, anim.name if anim else None, t)
        im = render_view(ctx, uploaded, yaw, 18.0, size, size, pose, outline_override=outline_override, bg_rgba=(36, 40, 50, 255))
        raw_frames.append(im.convert("RGB"))

    strip = Image.new("RGB", (size * len(raw_frames), size))
    for i, f in enumerate(raw_frames):
        strip.paste(f, (i * size, 0))
    pal_im = strip.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    imgs = [f.quantize(palette=pal_im, dither=Image.Dither.NONE) for f in raw_frames]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    imgs[0].save(
        out_path,
        format="GIF",
        save_all=True,
        append_images=imgs[1:],
        duration=80,
        loop=0,
        disposal=2,
        optimize=False,
    )
    return out_path


def render_ansi_halfblock(im: Image.Image, max_cols: int = 40) -> str:
    """Render an RGBA image using UTF-8 half-blocks and 24-bit ANSI truecolor escapes."""
    rgba = im.convert("RGBA")
    if rgba.width > max_cols:
        new_w = max_cols
        new_h = max(2, round(rgba.height * max_cols / rgba.width))
        rgba = rgba.resize((new_w, new_h), resample=Image.Resampling.NEAREST)
    w, h = rgba.size
    px = rgba.load()
    lines: list[str] = []
    for y in range(0, h, 2):
        parts: list[str] = []
        for x in range(w):
            tr, tg, tb, ta = px[x, y]
            if y + 1 < h:
                br, bg, bb, ba = px[x, y + 1]
            else:
                br, bg, bb, ba = 0, 0, 0, 0
            top_on = ta >= 128
            bot_on = ba >= 128
            if not top_on and not bot_on:
                parts.append("\x1b[0m ")
            elif top_on and not bot_on:
                parts.append(f"\x1b[38;2;{tr};{tg};{tb}m\x1b[49m▀")
            elif not top_on and bot_on:
                parts.append(f"\x1b[38;2;{br};{bg};{bb}m\x1b[49m▄")
            else:
                parts.append(f"\x1b[38;2;{tr};{tg};{tb};48;2;{br};{bg};{bb}m▀")
        parts.append("\x1b[0m")
        lines.append("".join(parts))
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Compile, audit, export, and render .p3d.json low-poly 3D models.")
    p.add_argument("input", type=Path, help="Input .p3d.json model file")
    p.add_argument("--export-all", type=Path, default=None, help="Directory to write full export bundle")
    p.add_argument("--glb", type=Path, default=None, help="Export glTF 2.0 binary .glb")
    p.add_argument("--obj", type=Path, default=None, help="Export Wavefront .obj (+ .mtl)")
    p.add_argument("--bbmodel", type=Path, default=None, help="Export Blockbench .bbmodel")
    p.add_argument("--atlas-out", type=Path, default=None, help="Export atlas PNG")
    p.add_argument("--pxt-out", type=Path, default=None, help="Export atlas .pxt (pixel-art-textures compatible)")
    p.add_argument("--qa-sheet", type=Path, default=None, help="Render 6-panel QA PNG (GLES2 or software fallback)")
    p.add_argument("--anim-qa", type=Path, default=None, help="Render 5-pose animation strip PNG")
    p.add_argument("--clip", type=str, default=None, help="Animation clip name for --anim-qa / --turntable-gif")
    p.add_argument("--turntable-gif", type=Path, default=None, help="Render spinning 20-frame turntable GIF")
    p.add_argument("--verify-palette", type=str, default=None, help="Verify all colors belong to named palette")
    p.add_argument("--no-outline", action="store_true", help="Disable inverted-hull outline for render/export")
    p.add_argument("--software", action="store_true", help="Force pure-Python software renderer instead of OpenGL ES 2.0")
    p.add_argument("--term-preview", action="store_true", help="Print a 24-bit ANSI half-block 3/4 hero preview to stdout")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    t0 = time.perf_counter()
    try:
        model = compile_model(args.input, verify_palette=args.verify_palette)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    outline_ov: bool | None = False if args.no_outline else None

    # Exports
    if args.export_all is not None:
        d = args.export_all
        d.mkdir(parents=True, exist_ok=True)
        atlas_name = f"{model.name}_atlas.png"
        em_name = f"{model.name}_emissive.png" if model.emissive_im is not None else None
        model.atlas_im.save(d / atlas_name, format="PNG")
        if em_name and model.emissive_im is not None:
            model.emissive_im.save(d / em_name, format="PNG")
        export_glb(model, d / f"{model.name}.glb", include_outline=outline_ov)
        export_obj_mtl(model, d / f"{model.name}.obj", d / f"{model.name}.mtl", atlas_name, em_name)
        export_bbmodel(model, d / f"{model.name}.bbmodel")
        export_atlas_pxt(model, d / f"{model.name}_atlas.pxt")
        export_uv_guide(model, d / f"{model.name}_uv_guide.png")
        (d / f"{model.name}_audit.json").write_text(json.dumps(model.audit, indent=2) + "\n", encoding="utf-8")

    if args.glb:
        export_glb(model, args.glb, include_outline=outline_ov)
    if args.obj:
        export_obj_mtl(model, args.obj)
    if args.bbmodel:
        export_bbmodel(model, args.bbmodel)
    if args.atlas_out:
        args.atlas_out.parent.mkdir(parents=True, exist_ok=True)
        model.atlas_im.save(args.atlas_out, format="PNG")
    if args.pxt_out:
        export_atlas_pxt(model, args.pxt_out)

    # OpenGL ES 2.0 (or automatic pure-Python software fallback) renders
    need_gl = any([args.qa_sheet, args.anim_qa, args.turntable_gif, args.term_preview])
    term_im: Image.Image | None = None
    if need_gl:
        with GLOffscreenContext(PANEL_SIZE, PANEL_SIZE, force_software=args.software) as ctx:
            uploaded = UploadedModel(ctx, model)
            try:
                if args.qa_sheet:
                    build_qa_sheet(model, ctx, uploaded, args.qa_sheet, outline_override=outline_ov)
                if args.anim_qa:
                    build_anim_qa_strip(model, ctx, uploaded, args.anim_qa, clip_name=args.clip, outline_override=outline_ov)
                if args.turntable_gif:
                    build_turntable_gif(model, ctx, uploaded, args.turntable_gif, clip_name=args.clip, outline_override=outline_ov)
                if args.term_preview:
                    pose0 = evaluate_pose(model, None, 0.0)
                    term_im = render_view(
                        ctx,
                        uploaded,
                        35.0,
                        20.0,
                        160,
                        160,
                        pose0,
                        outline_override=outline_ov,
                        transparent_bg=True,
                        draw_shadow=False,
                    )
            finally:
                uploaded.close()

    if term_im is not None:
        bbox = term_im.getbbox()
        if bbox:
            x0 = max(0, bbox[0] - 2)
            y0 = max(0, bbox[1] - 2)
            x1 = min(term_im.width, bbox[2] + 2)
            y1 = min(term_im.height, bbox[3] + 2)
            term_im = term_im.crop((x0, y0, x1, y1))
        print(render_ansi_halfblock(term_im, max_cols=40))

    a = model.audit
    td = a["texelDensity"]
    elapsed = (time.perf_counter() - t0) * 1000.0
    warn = ""
    if a["gapWarnings"]:
        warn += f" | GAPS={a['gapWarnings']}"
    if a["degenerateTris"]:
        warn += f" | DEGEN={a['degenerateTris']}"
    print(
        f"OK {model.name}: {a['tris']} tris, {a['verts']} verts, {a['nodes']} nodes, "
        f"{a['animations']} anims, atlas {a['atlasSize'][0]}x{a['atlasSize'][1]} ({a['atlasUtilPct']}%), "
        f"TD={td['medianRatio']:.2f}x (out={td['outliers']}), "
        f"ground={'OK' if a['grounded'] else a['minY']}, colors={a['colorsUsed']}, {elapsed:.0f}ms{warn}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
