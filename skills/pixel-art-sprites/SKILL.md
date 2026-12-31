---
name: pixel-art-sprites
description: Use this skill whenever the user asks to generate, draw, adjust, palette-swap, or animate pixel-perfect sprites—including characters and humans, animals and creatures, props/items/materials, environments/tilesets, sprite sheets, transparent GIFs/APNGs, and bulk ZIP exports—to convert user-provided image references (photos, concept art, AI/JPEG renders, existing sprites) with automatic palette extraction into plain-text .spr grids, terminal ANSI previews, and an optional HTML player, or to build modular characters in 8 directions with layered animation, a sprite atlas with JSON, an isometric tileset, or Godot scripts.
license: MIT
compatibility: Requires Python 3.10+ and Pillow (PIL) for .spr rendering scripts. Modular SDF characters and isometric tilesets also require NumPy.
---
# Pixel Art Sprites

Generate crisp, lossless, palette-verified **static and animated pixel art sprites** from editable plain-text `.spr` grids (default), or build **modular 8-direction SDF characters** and **isometric 2:1 tilesets** exported as `pixel-atlas` PNG + JSON for game engines including Godot.

## Choose a Method

| Request | Method |
| --- | --- |
| One sprite, icon, prop, or one animation from one side | `.spr` grid (default) |
| Several directions, many animations, modular parts, or animations that are mixed in the game | Modular SDF character |
| Isometric tiles, walls, furniture | Isometric shapes |

Read `"$SKILL_DIR/references/modular-sdf-sprites.md"` **only** when using the second or third method (and `"$SKILL_DIR/references/pixel-atlas-format.md"` for the JSON standard). Keep using the `.spr` workflow below for single sprites.

## Output Delivery (Environment-Aware)

Choose the delivery mode matching your active host environment:

- **Mode A — Terminal / CLI Agents (Claude Code, Gemini CLI, Codex CLI, OpenCode, `agy` TUI):**
  Terminals cannot render HTML UIs inline.
  - Do **NOT** emit `<agent-embed>` and **skip `build_player.py` by default**.
  - Always pass `--export-all sprites/<name>_export` and `--term-preview` to `render_sprite.py` so game-ready files are written straight to disk and a crisp 24-bit ANSI half-block (`▀`) preview prints in terminal output.
  - Perform Mandatory Visual QA by inspecting `<name>_qa.png` (and `<name>_contact.png` for animations) with your client's file/image reader.
  - Reply concisely with the saved file paths, dimensions, palette/color count, frame/timing info, and QA status—and note that the user can ask to generate a standalone offline HTML player (`build_player.py`) anytime.
- **Mode B — Antigravity (when an Artifact Directory and `<agent-embed>` are available):**
  After generating, adjusting, palette-swapping, or adding animations to sprites:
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
   Set `SKILL_DIR` to the directory containing this `SKILL.md` (provided by your host runtime on activation; e.g., `~/.claude/skills/pixel-art-sprites`, `~/.gemini/skills/pixel-art-sprites`, `.agents/skills/pixel-art-sprites`, or your plugin directory). Invoke `python3 -B "$SKILL_DIR/scripts/<script>.py"` directly (`-B` skips `__pycache__`). Do **NOT** pre-read or copy bundled `scripts/*.py` or `assets/player_template.html`.
2. **Dependencies (Python 3.10+ + Pillow; NumPy for SDF/iso):**
   `.spr` scripts require only the Python standard library and `Pillow` (`PIL`). Modular SDF characters and isometric tilesets (`sdf_core.py`, `iso_core.py`, `atlas_core.py`) also require `numpy`. If `import PIL` fails locally, run via `uv run --with pillow python3 -B ...` or install `pillow`.
3. **Start drawing immediately — do NOT pre-read `references/*.md`:** The Quick Cheat Sheet below covers core craft, shading, color, AA/banding, all 4 verified palettes, animation essentials, and all 4 domains. Go straight to authoring `sprites/<name>.spr`.
4. **Optional deep-dive (max 1 file, edge cases only):** Open a single file from `"$SKILL_DIR/references/"` ONLY when explicitly tackling a specialized task (e.g., 47-tile blob autotile, 8-dir attack sheet, multi-gait quadruped/bird rigging, exotic materials).
5. **Follow-up turns (edits, palette swaps, new animations):** **NEVER** re-read `SKILL.md` or `references/*.md`. Jump straight to editing/adding `sprites/<name>.spr`, running render (plus `--data-line` in Mode B/C), QA, and delivering.
6. **Scratch directory:** Use `<scratch_dir>` = `<Artifact Directory Path>/scratch` in Antigravity, or `.pixel_art_tmp` elsewhere.

---

## Built-In Quick Cheat Sheet

### Craft, Shading & Color Rules
- **Cluster-first blocking:** Sculpt big 2–3 value light/shadow masses (notan) before outlines or details. Keep **flat faces uniform** (1 value/plane); reserve gradients for curved volumes. Chunky Pixels Rule: avoid fragile `1px` twigs & **never outline thin `1–2px` straps** (use value contrast).
- **6-zone lighting (top-left ~10:30):** (1) tight specular peak (skip on matte), (2) broad lit plane, (3) narrow **warm, higher-chroma SSS band** along the terminator on skin/fruit/leaves, (4) sharp terminator + core shadow pulled *inward* from far edge, (5) dark crevice AO + cast shadow, (6) `1px` bounce/rim light on curved shadow rim. **Never pillow shade** (follow 3D planes, not flat edges).
- **Color & value discipline:** Shift hue `~15–25°`/step (cool shadows, warm highlights); **peak saturation in midtones** (drop at extremes); converge hues into **1 shared dark shadow & highlight**; ensure adjacent materials separate cleanly in **grayscale luminance**. Boost contrast/saturation vs photo refs.
- **Linework & outlines:** Clean diagonals (`1,1,1` / `1,2,1,2`), monotonic curves (`4→2→1→2→4`), zero L-doubles or orphan noise. Prefer colored/sel-out outlines (thicker/darker underside, lighter lit top); **break/fade internal lines** instead of heavy black comic seams.
- **Manual AA, banding & dithering:** AA *only* shallow slopes (`2:1+`), match step length (`2px→1px`, `4px→2px`), carve `1px` if bloated, **never AA onto transparency**. Eliminate all 4 bandings: *hug*, *fat/staircase*, *skip* (1px-gap aligned rows), and *AA banding*. Dither only wide (`>=8px`) static areas/4-color palettes—**never animated sprites**.

### Built-In Verified Palettes (`palette = <name>` + `--verify-palette <name>`)
- **`db16`:** `#140c1c` ebony | `#442434` plum | `#30346d` indigo | `#4e4a4e` slate | `#854c30` brown | `#346524` dk-grn | `#d04648` red | `#757161` gray | `#597dce` blue | `#d27d2c` orange | `#8595a1` lt-slate | `#6daa2c` green | `#d2aa99` peach | `#6dc2ca` cyan | `#dad45e` yellow | `#deeed6` white
- **`pico8`:** `#000000` blk | `#1d2b53` navy | `#7e2553` plum | `#008751` dk-grn | `#ab5236` brown | `#5f574f` dk-gry | `#c2c3c7` lt-gry | `#fff1e8` white | `#ff004d` red | `#ffa300` orange | `#ffec27` yellow | `#00e436` green | `#29adff` blue | `#83769c` lav | `#ff77a8` pink | `#ffccaa` peach
- **`sweetie16`:** `#1a1c2c` void | `#5d275d` purple | `#b13e53` crimson | `#ef7d57` coral | `#ffcd75` yellow | `#a7f070` lime | `#38b764` emerald | `#257179` teal | `#29366f` navy | `#3b5dc9` royal | `#41a6f6` sky | `#73eff7` cyan | `#f4f4f4` white | `#94b0c2` lt-gry | `#566c86` mid-gry | `#333c57` dk-gry
- **`gameboy`:** `#0f380f` darkest | `#306230` dark | `#8bac0f` light | `#9bbc0f` lightest

### Animation Essentials
- **Big 4:** Volume-preserving squash & stretch | 3-beat anticipation→action→recovery | uneven ms (`150–260ms` rest/apex, `50–90ms` fast motion) | push exaggeration at low res.
- **Secondary & polish:** `1f` lag on **one** trailing part (leaf, scarf, tail, hair); sub-pixel value tweening for small idles; `5–7px` transparent headroom on `32×32`; ground shadow on one consistent row (wide/dark down, narrow/light airborne).

### Domain Quick-Sheet
| Domain | Core Drawing & Animation Recipes |
| --- | --- |
| **Characters & Humans** | `16px` 1.5–2h (`1×1`/`1×2` eyes), `24px` 2–2.5h, `32px` 3–4h, `48px` 4.5–6h. One iconic silhouette hook; far limbs 1–2 steps darker. Idle 4f (`250,150,250,150`ms). Walk 4/6/8f (Contact→Down→Pass→Up; pin planted foot, `1–2px` bob). Run 6f @ `90–110ms`. Melee 6f (**NO smears** on wind-up/recovery): sword `100,50,50,50,100,50`ms, heavy `250,50,50,50,300,100`ms. |
| **Animals & Creatures** | Directional fur tufts / layered scallop feathers / sparse scales (no single-px noise); far legs darker. Quadruped 4-beat walk (`RR→RF→LR→LF`, matched front/rear stride speed) or 4f bounding gallop. Hinged bird wings (shoulder→wrist→feathers + **opposite** vertical body bob). Fish/snake traveling sine wave. Slime sticky base + `1f` lagging core. |
| **Props & Materials** | `45°` diagonal for swords/staves/keys. Steel = extreme contrast + sky/ground bounce; gold = brown→ochre→gold→cream; wood = broken `1px` grain + light bevel; glass = dark rim + lit highlight arc + bright meniscus; gems = crisp flat facets + white crest + bottom caustic; fire/magic = inverted lighting (white core→crimson/violet tips, no black outline). |
| **Environments & Tilesets** | 4 tiers: actors > playable ledges (bright top bevel) > pass-through supports > low-contrast atmospheric BG. Wrap clusters across tile edges + keep negative space; never outline every brick. `9-slice` / `Wang-16` / `Blob-47` (4 quarter-tile pieces). `2:1` iso step lines. Calm water (`140–200ms`); 3-zone waterfall (`90–120ms`). |

*Optional deep references in `$SKILL_DIR/references/` (never pre-read by default):* `pixel-art-craft.md`, `palettes.md`, `animation-principles.md`, `characters-and-humans.md`, `animals-and-creatures.md`, `props-and-materials.md`, `environments-and-tilesets.md`, `image-references.md`, `modular-sdf-sprites.md`, `pixel-atlas-format.md`.

---

## Workflow (Minimal Round-Trips)

### Image Reference (Only If User Provides an Image)
Locate the user-provided image path. On turn 1 **in parallel**: visually inspect the image AND run:
```bash
# Set SKILL_DIR to the directory containing this SKILL.md
python3 -B "$SKILL_DIR/scripts/extract_palette.py" <ref_path> \
  --colors auto --preserve-accents \
  --swatch-out <scratch_dir>/<name>_swatch.png \
  --guide 32x32 --guide-preview <scratch_dir>/<name>_guide.png
```
*(Useful flags: `--colors N`, `--snap-to db16|pico8|sweetie16|gameboy`, `--ignore-bg auto|none|#RRGGBB`, `--ensure-outline`.)*
Visually inspect swatch/guide. **Zero-slop rule:** Never ship a raw `--guide` draft—copy the clean `[palette]` into `sprites/<name>.spr` and hand-author crisp `1px` clusters.

### 1. Author or Edit `sprites/<name>.spr`
Static uses `[grid]`; animated replaces `[grid]` with `[frame duration=<ms> name=<label>]` blocks (`loop = 0` in `[meta]`).
```text
[meta]
name = hero_idle
width = 32
height = 32
palette = db16
loop = 0

[palette]
. = transparent
K = #140c1c

[frame duration=250 name=rest]
<exact height rows of exact width single characters>
```
For follow-ups: edit `sprites/<name>.spr` in place, swap `[palette]` hexes cleanly, or create `sprites/<subject>_<action>.spr` reusing identical `[palette]` keys, canvas size, light direction, and Frame 1 base silhouette.

### 2. Render, Export & 4-Check QA
- **Mode A (Terminal / CLI — default for Claude Code, Gemini CLI, Codex CLI):**
  ```bash
  # Static & animated both use --export-all + --term-preview (add --contact sprites/<name>_contact.png --scale 6 for animated)
  python3 -B "$SKILL_DIR/scripts/render_sprite.py" sprites/<name>.spr \
    --export-all sprites/<name>_export --qa-sheet sprites/<name>_qa.png --scale 8 \
    --term-preview [--verify-palette <palette>]
  ```
- **Mode B (Antigravity) / Mode C (Web & IDE HTML Preview) — first sprite in session:**
  ```bash
  # Static: -o sprites/<name>.png --qa-sheet sprites/<name>_qa.png --scale 8
  # Animated: --export-all sprites/<name>_export --contact sprites/<name>_contact.png --scale 6 [--qa-sheet sprites/<name>_qa.png]
  python3 -B "$SKILL_DIR/scripts/render_sprite.py" sprites/<name>.spr \
    -o sprites/<name>.png --qa-sheet sprites/<name>_qa.png --scale 8 \
    [--verify-palette <palette>] \
    && python3 -B "$SKILL_DIR/scripts/build_player.py" sprites/*.spr \
       --active <name> --out <scratch_dir>/<name>_player.html
  ```
- **Mode B / C follow-up turns** (player HTML already exists):
  ```bash
  python3 -B "$SKILL_DIR/scripts/render_sprite.py" sprites/<latest>.spr \
    --export-all sprites/<latest>_export --contact sprites/<latest>_contact.png --scale 6 \
    [--qa-sheet sprites/<latest>_qa.png] [--verify-palette <palette>] \
    && python3 -B "$SKILL_DIR/scripts/build_player.py" sprites/*.spr \
       --active <latest> --data-line
  ```
- **Mandatory Visual QA:** Inspect `<name>_qa.png` (Color `1×+N×` | Grayscale Values | Silhouette | H-Flip) for static sprites, and `<name>_contact.png` (plus optional `--qa-sheet` on Frame 1 for complex subjects) for animations using your image/file reader. Fix any outline leaks, doubles, orphans, hug/staircase/skip/AA banding, pillow shading, weak grayscale separation, lopsided silhouette, far-limb merging, clipped bounds, or frame flashing, then re-run and re-inspect.

### 3. Deliver Output
- **Mode A (Terminal / CLI):** Print the saved asset paths (from `sprites/<name>_export/` and QA PNG), concise QA metrics, and note that an offline interactive HTML player can be generated on request via `python3 -B "$SKILL_DIR/scripts/build_player.py" sprites/*.spr --active <name> --out sprites/<name>_player.html`.
- **Mode B (Antigravity):** On the first sprite, copy `<scratch_dir>/<name>_player.html` to `<Artifact Directory Path>/<name>_player.html` as a user-facing artifact (`UserFacing: true`, `RequestFeedback: false`) and note `APP_DATA at line <N>`. On follow-up turns, patch **ONLY** the single `const APP_DATA = ...;` line in place. Final message: output **ONLY** `<agent-embed src="file:///<Artifact Directory Path>/<player>.html"></agent-embed>`.
- **Mode C (Web / IDE HTML Preview):** Save the self-contained `<name>_player.html` and exported asset bundle in the deliverable output directory (e.g., `sprites/<name>_player.html` and `sprites/<name>_export/`) for preview/download.

---

## Modular SDF Characters & Isometric Tiles (Alternate Methods)

Use these only when requested (see **Choose a Method** above). Read `"$SKILL_DIR/references/modular-sdf-sprites.md"` first; the JSON spec is in `"$SKILL_DIR/references/pixel-atlas-format.md"`.

- **Modular SDF character (`sdf_core.py` + `atlas_core.py`):** copy the layout of `"$SKILL_DIR/assets/examples/dog/"` (`rig.py`, `clips.py`, `build.py`), run `build.py --out <out_dir>`, then verify with `python3 -B "$SKILL_DIR/scripts/atlas_core.py" validate <out_dir>/<name>_atlas.json`, `test <out_dir>/<name>_atlas.json`, and `contact <out_dir>/<name>_atlas.json <clips> S,E,N,SE <out_dir>/check.png`. Inspect the contact sheet visually before delivering.
- **Isometric 2:1 tileset (`iso_core.py` + `atlas_core.py`):** copy the layout of `"$SKILL_DIR/assets/examples/house/build_house.py"`, run `build_house.py --out <out_dir>`, and validate `<out_dir>/<name>.json` with `atlas_core.py validate`.
- **Godot 4 loaders:** copy `"$SKILL_DIR/assets/godot/modular_sprite.gd"` and `"$SKILL_DIR/assets/godot/tileset_from_json.gd"` into your Godot project.