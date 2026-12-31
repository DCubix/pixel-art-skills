---
name: pixel-art-textures
description: Use this skill whenever the user asks to generate, draw, adjust, palette-swap, or animate pixel-perfect seamless textures—including 2D tileable surfaces, 1D horizontal/vertical trim sheets, stone/brick/wood/terrain/metal/fabric/liquid textures, animated water/lava/sci-fi textures, sprite/texture sheets, transparent GIFs/APNGs, and bulk ZIP exports—or to paint pixel-art textures onto a user-provided UV layout wireframe image (Blender/Blockbench/Maya UV map) or extract palettes from material reference photos into plain-text .pxt grids, terminal ANSI previews, and an optional self-contained HTML player.
license: MIT
compatibility: Requires Python 3.10+ and Pillow (PIL) for rendering and UV analysis scripts.
---
# Pixel Art Textures

Generate crisp, lossless, palette-verified **seamless pixel-art textures** (2D tileable, 1D trim sheets, static & animated) and **UV-mapped 3D textures from UV layout wireframe images** using editable plain-text `.pxt` grids, verify visually via 4-panel QA sheets, export game-ready assets, and adapt delivery to terminal CLI agents, Antigravity, or web/IDE hosts.

## Output Delivery (Environment-Aware)

Choose the delivery mode matching your active host environment:

- **Mode A — Terminal / CLI Agents (Claude Code, Gemini CLI, Codex CLI, OpenCode, `agy` TUI):**
  Terminals cannot render HTML UIs inline.
  - Do **NOT** emit `<agent-embed>` and **skip `build_player.py` by default**.
  - Always pass `--export-all textures/<name>_export` and `--term-preview` to `render_texture.py` so game-ready textures (plus bleed-dilated UV PNGs and ZIP bundle) are written straight to disk and a crisp 24-bit ANSI half-block (`▀`) preview (tiled `2×2` for small seamless textures!) prints in terminal output.
  - Perform Mandatory Visual QA by inspecting `<name>_qa.png` (and `<name>_contact.png` for animations) with your client's file/image reader.
  - Reply concisely with the saved file paths, dimensions, mode, seam/UV coverage metrics, palette/color count, and note that the user can ask to generate a standalone offline HTML player (`build_player.py`) anytime.
- **Mode B — Antigravity (when an Artifact Directory and `<agent-embed>` are available):**
  After generating, adjusting, palette-swapping, or adding animations to textures:
  - Do **NOT** write any text summary, changelog, file list, technique recap, verification log, or follow-up prompt.
  - Output **ONLY** the inline embed tag (with **no** `height` attribute):
    ```html
    <agent-embed src="file:///<Artifact Directory Path>/<name>_player.html"></agent-embed>
    ```
  - Only output prose if an error blocks completion or the user explicitly asks a question or explanation.
- **Mode C — Web / Sandboxed Chat (Claude.ai, ChatGPT) & IDE Agents with HTML Preview:**
  Run both `--export-all` and `build_player.py` so both the binary game assets and the 100% offline, self-contained `<name>_player.html` are saved in the deliverable output folder for preview/download.

---

## Fast Execution Rules

1. **Resolve `SKILL_DIR` and run scripts directly:**
   Set `SKILL_DIR` to the directory containing this `SKILL.md` (provided by your host runtime on activation; e.g., `~/.claude/skills/pixel-art-textures`, `~/.gemini/skills/pixel-art-textures`, `.agents/skills/pixel-art-textures`, or your plugin directory). Invoke `python3 -B "$SKILL_DIR/scripts/<script>.py"` directly (`-B` skips `__pycache__`). Do **NOT** pre-read or copy bundled `scripts/*.py` or `assets/player_template.html`.
2. **Dependencies (Python 3.10+ + Pillow):**
   Scripts require only the Python standard library and `Pillow` (`PIL`). If `import PIL` fails locally, run via `uv run --with pillow python3 -B ...` or install `pillow`.
3. **Start drawing immediately — do NOT pre-read `references/*.md`:** The Quick Cheat Sheet below covers seamless craft, UV mapping, shading/color/AA/banding, all 4 verified palettes, material recipes, and animated textures. Go straight to authoring `textures/<name>.pxt`.
4. **Optional deep-dive (max 1 file, edge cases only):** Open a single file from `"$SKILL_DIR/references/"` ONLY when tackling a specialized edge case (e.g., complex multi-island Blender atlas, irregular woven pattern, exact divisor animated caustics).
5. **Follow-up turns (edits, palette swaps, new frames/textures):** **NEVER** re-read `SKILL.md` or `references/*.md`. Jump straight to editing/adding `textures/<name>.pxt`, running render (plus `--data-line` in Mode B/C), QA, and delivering.
6. **Scratch directory:** Use `<scratch_dir>` = `<Artifact Directory Path>/scratch` in Antigravity, or `.pixel_art_tmp` elsewhere.

---

## Built-In Quick Cheat Sheet

### Seamless Texture Craft
- **Toroidal wrapping:** Every feature crossing `x = W-1` MUST resume cleanly at `x = 0`, and `y = H-1` at `y = 0` (plus 4-way corner wraps). Think modulo `(W, H)` before placing stones, planks, tufts, or cracks.
- **Homogeneous weight (anti-wallpaper-blotch):** Keep repeating base textures free of loud focal anomalies (no lone bright pebble, giant crack, or stark dark pit). Spread tonal weight evenly so `2×2` and `3×3` repeats read as one continuous surface.
- **Anti-striping & negative space:** Break strong horizontal/vertical/diagonal alignments by staggering courses and balancing textured clusters with calm flat midtone breathing room. Never draw uniform dark border lines along tile edges—that produces double-thick grid seams when tiled.
- **1D trim sheets (`mode = seamless_x` / `seamless_y`):** Wrap only along the repeat axis; reserve crisp bevels, top caps, or trim moldings for the clamped axis.
- **Value compression & pixel discipline:** Textures sit behind actors—keep contrast lower than hero sprites (2–4 close hue-shifted shades per material, cool shadows → warm highlights, peak saturation in midtones). Eliminate hug/staircase/skip/AA banding, orphan noise, and random speckles. Dither only wide (`>=8px`) static areas or `gameboy`; **never dither animated textures**.

### UV Layout & 3D Texturing Essentials
- **Analyze first, paint second:** Always run `analyze_uv.py` on the user's UV wireframe image (alongside visual inspection) to get exact island bounding boxes, shapes (`rect`/`tri`/`strip`/`poly`), coverage %, a visual coordinate guide card, and a starter `.pxt` footprint template.
- **Texel density & grain alignment:** Keep brick sizes, wood-plank widths, rivet spacing, and pixel detail consistent across islands representing similar world scale. Orient plank grain, masonry courses, and fabric weaves to follow each island's 3D axis (watch rotated strips!).
- **3D lighting discipline:** Unless the user asks for baked key lighting, favor **neutral top-down shading + crevice AO** (soft dark pockets near bottom seams/overlaps + crisp `1px` bright edge catch bevels) so textures survive real-time 3D rotation without painted shadows fighting engine lights.
- **100% island coverage + palette-exact bleed:** Fill every detected island texel with zero accidental `.` holes, leaving gutters `.` in `.pxt` and letting `bleed = 2` (default for `mode = uv`) dilate exact neighbor palette colors outward to prevent dark/transparent mipmap & bilinear filtering fringes.
- **Dense UV atlases (`>=64×64` or `128×128`):** Prefer a clean one-off Python generator in `<scratch_dir>/` to populate procedural bricks, bevels, wood grain, and exact island coordinates into `textures/<name>.pxt` cleanly before inspecting and polishing the `.pxt` and QA sheet.

### Built-In Verified Palettes (`palette = <name>` + `--verify-palette <name>`)
- **`db16`:** `#140c1c` ebony | `#442434` plum | `#30346d` indigo | `#4e4a4e` slate | `#854c30` brown | `#346524` dk-grn | `#d04648` red | `#757161` gray | `#597dce` blue | `#d27d2c` orange | `#8595a1` lt-slate | `#6daa2c` green | `#d2aa99` peach | `#6dc2ca` cyan | `#dad45e` yellow | `#deeed6` white
- **`pico8`:** `#000000` blk | `#1d2b53` navy | `#7e2553` plum | `#008751` dk-grn | `#ab5236` brown | `#5f574f` dk-gry | `#c2c3c7` lt-gry | `#fff1e8` white | `#ff004d` red | `#ffa300` orange | `#ffec27` yellow | `#00e436` green | `#29adff` blue | `#83769c` lav | `#ff77a8` pink | `#ffccaa` peach
- **`sweetie16`:** `#1a1c2c` void | `#5d275d` purple | `#b13e53` crimson | `#ef7d57` coral | `#ffcd75` yellow | `#a7f070` lime | `#38b764` emerald | `#257179` teal | `#29366f` navy | `#3b5dc9` royal | `#41a6f6` sky | `#73eff7` cyan | `#f4f4f4` white | `#94b0c2` lt-gry | `#566c86` mid-gry | `#333c57` dk-gry
- **`gameboy`:** `#0f380f` darkest | `#306230` dark | `#8bac0f` light | `#9bbc0f` lightest

### Material & Animated Quick-Sheet
| Material / Domain | Core Seamless & Pixel Recipe |
| --- | --- |
| **Stone / Brick / Cobble** | Staggered running bond or irregular rounded cobbles wrapped across `X`/`Y`. Never outline every brick in pure black—pair flat midtone faces + `1px` bright top catch bevel + cool dark mortar (`1px`) with occasional recessed notch. |
| **Wood / Planks / Bark** | Horizontal/vertical staggered planks separated by broken `1px` seams + end nails; organic elongated wood-grain clusters wrapping seamlessly (no zebra stripes). |
| **Grass / Dirt / Sand / Snow** | Calm midtone base (60%+) + sparse curved blade/pebble/ripple clusters wrapped across borders; group tiny tufts without touching edge-to-edge; keep snow shadows cool blue-gray. |
| **Metal / Sci-Fi / Grates** | High local bevel contrast: recessed panel grooves + `1px` bright top/left catch + corner rivets + diagonal brushed/scratched highlight band. Use alpha `.` cutouts cleanly on grates (`bg` switcher helps preview). |
| **Fabric / Carpet / Roof** | Basketweave, herringbone, or overlapping scalloped shingles with soft `2–3` value shifts; staggered tile shadows along shingle undersides. |
| **Liquids / Lava / Ice** | Water: calm midtone + drifting highlight bands & sparse sparkles. Lava: dark cooled crust islands over glowing yellow→orange→red fissures (inverted lighting!). Ice: cyan flat facets + crisp white diagonal streaks. |
| **UV 3D Props / Architecture** | Match each island's bounding box & shape from `analyze_uv.py`; add darker bottom AO bands, bright outer edge bevels, consistent texel density, and `bleed = 2`. |

| Animated Seamless Loop | Timing & Exact Divisor Rule |
| --- | --- |
| **Scrolling Water / Belt / Waterfall** | Shift pattern by exact integer step dividing `W` or `H` (e.g. `16×16` over `4f` → `4px/f`, or `8f` → `2px/f`). Water `140–200ms`; Waterfall `90–120ms`. |
| **Lava / Acid / Ooze** | `6f` @ `160–220ms`: slow crust drift + swelling/popping bubble rings. |
| **Wind Grass / Foliage** | `4f` (`220,140,220,140ms`): lock roots, sway only top blade/leaf clusters `1px` side-to-side. |
| **Runes / CRT / Tech Panels** | `4–8f` @ `90–180ms`: pulse emissive trim `1–2` ramp steps while keeping metal chassis static. |

*Optional deep references in `$SKILL_DIR/references/` (never pre-read by default):* `seamless-craft.md`, `material-textures.md`, `uv-mapping-craft.md`, `animated-textures.md`, `palettes.md`, `image-references.md`.

---

## Workflow (Minimal Round-Trips)

### Branch A — User Supplies a UV Layout Image (Wireframe PNG/JPG)
Locate the user-provided UV layout image path. On turn 1 **in parallel**: visually inspect the UV image AND run `analyze_uv.py` (default `--size auto`, or pass `--size WxH` if requested):
```bash
# Set SKILL_DIR to the directory containing this SKILL.md
python3 -B "$SKILL_DIR/scripts/analyze_uv.py" <uv_path> \
  --size auto \
  --guide-preview <scratch_dir>/<name>_uv_guide.png \
  --pxt-out <scratch_dir>/<name>_uv_template.pxt \
  --json-out <scratch_dir>/<name>_uv.json
```
*(If the user ALSO supplied a color/material reference image, run `extract_palette.py` in parallel too.)*
Visually inspect `<name>_uv_guide.png`. Copy the exact `[meta]` (`mode = uv`, `uv_layout = ...`, `bleed = 2`) and island silhouette footprint from `_uv_template.pxt` into `textures/<name>.pxt`, replace placeholder colors with your crafted material palette, and paint crisp pixel textures inside every island (`0` missing pixels).

### Branch B — User Supplies a Material Reference Image (No UV)
On turn 1 **in parallel**: visually inspect the image AND run:
```bash
# Set SKILL_DIR to the directory containing this SKILL.md
python3 -B "$SKILL_DIR/scripts/extract_palette.py" <ref_path> \
  --colors auto --preserve-accents \
  --swatch-out <scratch_dir>/<name>_swatch.png \
  --guide 32x32 --guide-preview <scratch_dir>/<name>_guide.png
```
*(Note: `--ignore-bg none` is the default for full-frame textures. Pass `--ignore-bg auto` or `--snap-to db16|pico8|sweetie16|gameboy` only when needed.)*
Visually inspect swatch/guide. **Zero-slop rule:** Never ship a raw `--guide` draft—copy the clean `[palette]` into `textures/<name>.pxt` and hand-author crisp, truly seamless wrapped clusters.

### 1. Author or Edit `textures/<name>.pxt`
Static uses `[grid]`; animated replaces `[grid]` with `[frame duration=<ms> name=<label>]` blocks (`loop = 0`).
```text
[meta]
name = stone_cobble
width = 32
height = 32
mode = seamless        # seamless | seamless_x | seamless_y | uv
palette = db16         # omit for custom hex palettes
# tile = 2x2           # optional default preview repeat
# uv_layout = /abs/or/rel/uv.png  # required for UV QA & wireframe overlay
# bleed = 2            # UV edge dilation passes (default 2 for uv, 0 otherwise)

[palette]
. = transparent
K = #140c1c

[grid]
<exact height rows of exact width single characters>
```
For follow-ups: edit `textures/<name>.pxt` in place, swap `[palette]` hexes cleanly, or create additional `textures/<variant>.pxt` files reusing the same `[palette]` keys and dimensions.

### 2. Render, Export & Mandatory 4-Panel QA
- **Mode A (Terminal / CLI — default for Claude Code, Gemini CLI, Codex CLI):**
  ```bash
  # Add --contact textures/<name>_contact.png for animated textures
  python3 -B "$SKILL_DIR/scripts/render_texture.py" textures/<name>.pxt \
    --export-all textures/<name>_export --qa-sheet textures/<name>_qa.png --scale 8 \
    --term-preview [--verify-palette <palette>]
  ```
- **Mode B (Antigravity) / Mode C (Web & IDE HTML Preview) — first texture in session:**
  ```bash
  python3 -B "$SKILL_DIR/scripts/render_texture.py" textures/<name>.pxt \
    -o textures/<name>.png --qa-sheet textures/<name>_qa.png --scale 8 \
    [--verify-palette <palette>] \
    && python3 -B "$SKILL_DIR/scripts/build_player.py" textures/*.pxt \
       --active <name> --out <scratch_dir>/<name>_player.html
  ```
  *(For animated textures, add `--export-all textures/<name>_export --contact textures/<name>_contact.png`. For UV textures, `-o` automatically outputs the bleed-dilated game-ready PNG; add `--raw-output textures/<name>_raw.png` if needed.)*
- **Mode B / C follow-up turns** (player HTML already exists):
  ```bash
  python3 -B "$SKILL_DIR/scripts/render_texture.py" textures/<latest>.pxt \
    -o textures/<latest>.png --qa-sheet textures/<latest>_qa.png --scale 8 \
    [--verify-palette <palette>] \
    && python3 -B "$SKILL_DIR/scripts/build_player.py" textures/*.pxt \
       --active <latest> --data-line
  ```
- **Mandatory QA (check stdout + inspect PNG with your image/file reader):**
  - **Seamless:** Confirm stdout `Seams: OK` (fix any `WARN` jump ratio or dark border line!). Inspect `<name>_qa.png` (`Tiled` | `Half-Offset` | `Grayscale Tiled` | `4-Way Corner + 1x Wall`) for visible grid seams, corner clumps, striping, loud focal blotches, banding, or weak grayscale separation.
  - **UV:** Confirm stdout `UV Cov: 100.0%` (`0 missing`). Inspect `<name>_qa.png` (`Texture + UV Wireframe` | `Clean Bleed + 1x` | `UV Coverage Audit` | `Grayscale Values`) for unpainted magenta holes, misaligned seams, inconsistent texel density, or muddy contrast.
  - **Animated:** Also inspect `<name>_contact.png` to confirm smooth wrapping and consistent motion rhythm across frames. Fix defects, re-run, and re-inspect before delivering.

### 3. Deliver Output
- **Mode A (Terminal / CLI):** Print the saved asset paths (from `textures/<name>_export/` and QA PNG), concise seam/UV/palette QA metrics, and note that an offline interactive HTML player can be generated on request via `python3 -B "$SKILL_DIR/scripts/build_player.py" textures/*.pxt --active <name> --out textures/<name>_player.html`.
- **Mode B (Antigravity):** On the first texture, copy `<scratch_dir>/<name>_player.html` to `<Artifact Directory Path>/<name>_player.html` as a user-facing artifact (`UserFacing: true`, `RequestFeedback: false`) and note `APP_DATA at line <N>`. On follow-up turns, patch **ONLY** the single `const APP_DATA = ...;` line in place. Final message: output **ONLY** `<agent-embed src="file:///<Artifact Directory Path>/<player>.html"></agent-embed>`.
- **Mode C (Web / IDE HTML Preview):** Save the self-contained `<name>_player.html` and exported asset bundle in the deliverable output directory (e.g., `textures/<name>_player.html` and `textures/<name>_export/`) for preview/download.