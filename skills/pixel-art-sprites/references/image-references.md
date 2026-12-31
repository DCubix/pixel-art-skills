# Image References & Auto-Palette Workflow

How to convert user-supplied photos, concept art, AI/JPEG renders, or existing pixel sprites into **crisp, hand-crafted pixel art** using automatic Oklab palette extraction.

## 1. Zero-Slop Rule (Read First)

A reference image provides **silhouette, proportions, material cues, and color palette** — **never** ship a raw downscaled or auto-quantized image as the final sprite. Always author clean, deliberate `.spr` character grids with crisp `1px` lines, controlled clusters, zero banding, zero mixels, and proper visual QA.

## 2. Step-by-Step Reference Pipeline

### Step A — Locate & Inspect the Reference
- Check the exact image path supplied by the user.
- Visually inspect the original image **first** to study:
  - Subject silhouette and its **one iconic focal detail**
  - Key light direction and material finishes (metal, cloth, glass, fur, etc.)
  - Small critical accents (eyes, gems, buttons, trim, glints) that must not be lost
  - Whether it has an alpha background, uniform studio backdrop, or noisy photo scene

### Step B — Run `scripts/extract_palette.py`
Use the bundled extractor script (resolve `SKILL_DIR` to the directory containing `SKILL.md`) to analyze colors in perceptual **Oklab** space (zero external dependencies beyond Pillow):

| Reference Type | Recommended Command |
| --- | --- |
| **Clean existing pixel sprite** (preserves exact hex colors verbatim!) | `python3 -B "$SKILL_DIR/scripts/extract_palette.py" <img_path> --colors auto --swatch-out <scratch_dir>/swatch.png` |
| **Hi-res / JPEG / AI art / photo** (strips uniform backdrop, collapses JPEG mud, rescues small focal accents) | `python3 -B "$SKILL_DIR/scripts/extract_palette.py" <img_path> --colors auto --preserve-accents --swatch-out <scratch_dir>/swatch.png --guide 32x32 --guide-preview <scratch_dir>/guide.png --spr-out <scratch_dir>/draft.spr` |
| **Custom color cap** (e.g., strict 10- or 12-color sprite) | Add `--colors 12` |
| **Style transfer to named retro palette** | Add `--snap-to db16` (or `pico8`, `sweetie16`, `gameboy`) |
| **Noisy photo / busy backdrop** | Pass `--ignore-bg none` (or `--ignore-bg "#RRGGBB"` for chroma-key / solid backdrops) |
| **Soft pastel / watercolor ref lacking dark outline** | Add `--ensure-outline` to synthesize a deep hue-shifted outline tone |

### Step C — Inspect the Swatch Card & Optional Proportion Draft
- Visually inspect `<scratch_dir>/swatch.png` (and `<scratch_dir>/guide.png` if generated).
- Audit the extracted `[palette]` before drawing:
  - Merge or drop redundant near-duplicate midtones (aim lean: `6–16` colors for most `16–48px` sprites).
  - Verify hue shifts flow cleanly **cool-shadow → mid → warm-highlight**; nudge `1–2` hex codes gently if a shade looks muddy gray.
  - Confirm tiny focal accents (eyes, gems, metallic glints) survived with crisp contrast.
  - Treat `--guide WxH` output strictly as a **spatial placement reference** for proportions, posture, and color zones.

### Step D — Hand-Craft the Final `.spr` Sprite
1. Copy the clean `[palette]` block into `sprites/<name>.spr`.
2. Load the matching domain guide (`characters-and-humans.md`, `animals-and-creatures.md`, `props-and-materials.md`, or `environments-and-tilesets.md`).
3. Block the silhouette cleanly at target resolution with **extra headroom** (`5–7px` margins on `32×32`) if the sprite will be animated.
4. Draw crisp `1px` outlines, clean diagonals/curves, sel-out on the lit side, deliberate clusters, and zero banding or orphan pixels.
5. For **animated sprites from a static reference**, keep the extracted `[palette]` keys, proportions, and Frame 1 base silhouette **identical** across every frame and clip.

### Step E — QA & Deliver
Run `render_sprite.py`, visually inspect the QA/contact sheet, polish defects, re-render, and follow the skill's environment-aware **Output Delivery** mode (Mode A terminal CLI `--export-all` + `--term-preview`, Mode B Antigravity `<agent-embed>`, or Mode C web/IDE HTML player).

## 3. Common Reference Pitfalls & Fixes

| Pitfall | Fix |
| --- | --- |
| **JPEG ringing / halo fringes** around edges | Default `--bg-tol 0.07` + border BFS flood-fill strips background bleed; redraw a crisp `1px` outer silhouette in `.spr` instead of keeping fringe pixels. |
| **Lost tiny eyes / gems / highlights** | Keep `--preserve-accents` enabled (default) — rescues high-chroma/extreme-lightness outlier clusters down to ~0.08% pixel share. |
| **Blurry photo noise & micro-textures** | Never copy pixel speckles. Abstract foliage, stone, fur, or fabric into 2–3-tone clean clusters using the domain guides. |
| **Tightly cropped reference** | `--padding` (default `1` for draft guides) helps inspect proportions, then manually expand padding (`5–7px` on `32×32`) in the final `.spr` before animating jumps/swings. |
| **Too many lighting directions (multi-light studio photo)** | Simplify to **one dominant light source** (typically top-left `~10:30`) so the pixel sprite reads cohesively. |
| **Unwanted background strip on solid art tile** | `--ignore-bg auto` skips masking when `>= 2%` pixels are transparent or when flood-fill would erase `> 96%`; pass `--ignore-bg none` for full-frame tile/scene refs. |
