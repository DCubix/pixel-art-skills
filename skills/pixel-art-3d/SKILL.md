---
name: pixel-art-3d
description: Use this skill whenever the user asks to generate, model, rig, texture, adjust, palette-swap, or animate low-poly 3D models with pixel-art textures for games—including chunky faceted characters (Pineapple Smash Crew / PS1 / DS style) with bold inverted-hull outlines, articulated cuboid/prism mechs, props, weapons, vehicles, and architecture (Blockbench / Signalis / picoCAD style), organic low-poly trees and foliage with alpha-cutout leaf cards and spherized canopy normals, segmented-joint rigged animations (idle, walk, scan, attack, wind_sway), game-ready exports (.glb, .obj/.mtl, Blockbench .bbmodel, .pxt atlas), 6-panel QA sheets, terminal ANSI previews, and an interactive WebGL 3D player.
license: MIT
compatibility: Requires Python 3.10+ and Pillow (PIL). Uses headless OpenGL ES 2.0 (Mesa libEGL/libGLESv2) when available, with an automatic pure-Python software renderer fallback.
---
# Pixel Art 3D

Generate crisp, game-ready, palette-verified **static and animated low-poly 3D models with pixel-art textures** from editable `.p3d.json` files, inspect through 6-panel QA sheets (headless OpenGL ES 2.0 with automatic pure-Python software fallback), export `.glb` / `.obj`+`.mtl` / `.bbmodel` / `.pxt`, and adapt delivery to terminal CLI agents, Antigravity, or web/IDE hosts.

## Output Delivery (Environment-Aware)

Choose the delivery mode matching your active host environment:

- **Mode A — Terminal / CLI Agents (Claude Code, Gemini CLI, Codex CLI, OpenCode, `agy` TUI):**
  Terminals cannot render HTML UIs inline.
  - Do **NOT** emit `<agent-embed>` and **skip `build_player.py` by default**.
  - Always pass `--export-all models/<name>_export` and `--term-preview` to `render_model.py` (optionally adding `--turntable-gif models/<name>_export/<name>_turntable.gif` for hero/animated models) so `.glb`, `.obj`/`.mtl`, `.bbmodel`, `.pxt`, and atlas PNGs are written straight to disk and a crisp 24-bit ANSI half-block (`▀`) 3/4 preview prints in terminal output.
  - Perform Mandatory Visual QA by inspecting `<name>_qa.png` (and `<name>_anim_qa.png` if animated) with your client's file/image reader.
  - Reply concisely with the saved file paths, tri/vert/node/anim counts, atlas utilization, `TD` ratio, `ground` status, and note that the user can ask to generate a standalone offline WebGL HTML player (`build_player.py`) anytime.
- **Mode B — Antigravity (when an Artifact Directory and `<agent-embed>` are available):**
  After generating, editing, palette-swapping, or adding animations to 3D models:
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
   Set `SKILL_DIR` to the directory containing this `SKILL.md` (provided by your host runtime on activation; e.g., `~/.claude/skills/pixel-art-3d`, `~/.gemini/skills/pixel-art-3d`, `.agents/skills/pixel-art-3d`, or your plugin directory). Invoke `python3 -B "$SKILL_DIR/scripts/<script>.py"` directly (`-B` skips `__pycache__`). Do **NOT** pre-read or copy bundled `scripts/*.py` or `assets/player_template.html`.
2. **Dependencies (Python 3.10+ + Pillow; optional Mesa EGL):**
   Scripts require only the Python standard library and `Pillow` (`PIL`). If `import PIL` fails locally, run via `uv run --with pillow python3 -B ...` or install `pillow`. Headless QA uses Mesa `libEGL.so.1`/`libGLESv2.so.2` when present and falls back automatically to the built-in pure-Python software rasterizer (or force it with `--software`).
3. **Start modeling immediately — do NOT pre-read `references/*.md`:** The Quick Cheat Sheet below covers proportions, budgets, texel density, 7 primitives, UV/bleed rules, outlines, foliage, animation, palettes, and `.p3d.json` structure. Go straight to authoring `models/<name>.p3d.json`.
4. **Optional deep-dive (max 1 file, edge cases only):** Open a single file from `"$SKILL_DIR/references/"` ONLY for specialized tasks (e.g., complex multi-limb rigging, Godot/Unity/Unreal shader setup, irregular foliage cluster tuning).
5. **Follow-up turns (edits, palette swaps, new clips/models):** **NEVER** re-read `SKILL.md` or `references/*.md`. Jump straight to editing/adding `models/<name>.p3d.json`, running `render_model.py` (plus `build_player.py --data-line` in Mode B/C), QA, and delivering.
6. **Scratch directory:** Use `<scratch_dir>` = `<Artifact Directory Path>/scratch` in Antigravity, or `.pixel_art_tmp` elsewhere.

---

## Built-In Quick Cheat Sheet

### 3 Core Archetypes & Budgets (Right-Handed Y-Up, Ground `y = 0`, Front `+Z`)
| Archetype | Style / Ref Feel | Typical Budget | Key Recipe |
| --- | --- | --- | --- |
| **Chunky Character** | *Pineapple Smash Crew* / *Crow Country* / DS | `120–600` tris, `64×64`–`128×128` atlas | `taper_box` torso/gauntlets/boots, bold dark welded-normal **outline** (`enabled: true, width: 0.45–0.75`), overlapping cuffs at shoulders/hips, blocky head with crisp pixel face. |
| **Mech / Prop / Weapon** | Blockbench / *Signalis* / *picoCAD* | `150–800` tris, `64×64`–`128×128` atlas | Layered `box` + `wedge` cowls + `prism` barrels (6–8 sides), `1px` top/left edge-catch bevels (`edge_hi`) + dark panel seams (`edge_lo`) + crevice `ao_bottom`, `emissive_keys` for glowing visors/CRTs/lasers. |
| **Tree / Foliage** | Low-poly card canopy / *Valheim* / *A Short Hike* | `180–550` tris, `64×64` atlas | 5-sided tapered `tube` trunk + forked branches (`bark` pattern), `foliage_cluster` of bent V-quad alpha-cutout pixel leaf cards (`alpha_mask: true, double_sided: true, no_outline: true, normal_mode: "spherize"`). |

### Texel Density, UV & Texture Rules
- **1:1 Blockbench scale:** Default `texel_density = 16` px/m (`unit_scale = 0.0625`). 1 model unit = 1 texel on face UVs. Stay consistent across body parts (`TD` median ~`1.0`, outliers near `0`).
- **Mirroring & UV sharing:** Put `"mirror_x": true` on symmetric limbs, pauldrons, pouches, and thrusters — automatically flips X, reverses winding (keeps outward CCW normals), and shares the UV island! Use `"uv_ref": "<part_id>"` to share islands across repeated parts.
- **Nearest-neighbor + bleed:** Always keep `atlas.bleed = 1` or `2` and `padding = 2`. Opaque islands dilate palette-exact colors into gutters; alpha-cutout islands keep `alpha = 0` strictly intact while bleeding neighbor leaf RGB under transparent pixels to prevent dark fringes.
- **Albedo discipline:** Avoid painting pure `#000000` flat panels or harsh sideways cast shadows when `style = "shaded"`; let vertex normals + hemisphere lighting handle shading, using subtle `1px` bevels and `ao_bottom` bands. Use `style = "unlit"` for authentic flat/retro *picoCAD* looks, `style = "toon"` for crisp 2-band cel shading.
- **Welded smooth outline normals:** Outlines extrude along area-weighted averaged vertex normals per node so hard-edged boxes and prisms stay **100% watertight** with zero cracked corners!

### Built-In Verified Palettes (`"palette": "<name>"` + `--verify-palette <name>`)
- **`db16`:** `#140c1c` `K` | `#442434` `D` | `#30346d` `B` | `#4e4a4e` `R` | `#854c30` `G` | `#346524` `P` | `#d04648` `O` | `#757161` `T` | `#597dce` `M` | `#d27d2c` `L` | `#8595a1` `A` | `#6daa2c` `C` | `#d2aa99` `Y` | `#6dc2ca` `W` | `#dad45e` `V` | `#deeed6` `X`
- **`pico8`:** `#000000` `#1d2b53` `#7e2553` `#008751` `#ab5236` `#5f574f` `#c2c3c7` `#fff1e8` `#ff004d` `#ffa300` `#ffec27` `#00e436` `#29adff` `#83769c` `#ff77a8` `#ffccaa`
- **`sweetie16`:** `#1a1c2c` `#5d275d` `#b13e53` `#ef7d57` `#ffcd75` `#a7f070` `#38b764` `#257179` `#29366f` `#3b5dc9` `#41a6f6` `#73eff7` `#f4f4f4` `#94b0c2` `#566c86` `#333c57`
- **`gameboy`:** `#0f380f` `#306230` `#8bac0f` `#9bbc0f`
- Custom palettes: pass `"palette": {".": "transparent", "K": "#140c1c", ...}` directly in `meta`.

### `.p3d.json` Quick Structure
- **`meta`**: `name`, `texel_density` (16), `style` (`"shaded"|"unlit"|"toon"`), `outline` (`{"enabled": true, "color": "#140c1c", "width": 0.45}`), `palette`, `emissive_keys` (`["G"]`), `atlas` (`{"width": "auto", "height": "auto", "padding": 2, "bleed": 1}`), optional `atlas_pxt`.
- **`textures`**: named pixel grids `{"width": W, "height": H, "grid": ["..."], "alpha_mask": false, "tile": false}` or `{"pxt": "path/to/file.pxt"}` (full `/pixel-art-textures` interop!).
- **`nodes`**: rest-space bone tree (`id`, `parent`, `pivot: [x,y,z]`, `parts: [...]`). All primitive coordinates are authored in **unified model rest space** (compiler converts to `v_rest - pivot(N)` automatically).
- **7 Primitives**: `box` (`from`/`to`/`inflate`), `taper_box` (`top_scale`/`bottom_scale`/`top_offset`/`bottom_offset`), `wedge` (`slope: "+z"|"-z"|"+x"|"-x"`), `prism` (`base`/`top`/`r_bottom`/`r_top`/`sides`), `tube` (`rings: [{pos, radius}]`, `sides`), `card`/`cross_card`/`foliage_cluster` (`center`/`radius`/`count`/`card_size`/`bend`/`tex_choices`/`normal_mode`), `mesh` (`vertices`/`faces`).
- **`paint` shorthand**: `fill`, `edge_hi`, `edge_lo`, `ao_top`, `ao_bottom`, `pattern` (`solid|panel|ribs|bark|planks|bricks|checker_dither`), `ops` (`["rect",x0,y0,x1,y1,"K"]`, `["hline",x0,x1,y,"H"]`, `["vline",x,y0,y1,"D"]`, `["px",x,y,"W"]`, `["box_outline",x0,y0,x1,y1,"K"]`, `["grid",ox,oy,["..."]]`).
- **`animations`**: `[{"name":"idle","duration":1.6,"loop":true,"interpolation":"smooth","tracks":{"node_id":{"rotation":[[t,[rx,ry,rz]],...],"position":[[t,[dx,dy,dz]],...]}}}]`.
  - Classic loops: **Idle** `1.6–2.4s` (breathing bob `0.4–0.7u` + gentle arm/head tilt); **Walk** `0.8–1.0s` (opposite leg/arm `±25–35°`, torso bob `0.5–1.0u`, `±5°` twist); **Scan** `2.4–3.2s` (head/turret yaw `±20–30°`); **Wind Sway** `2.8–3.6s` (staggered branch roll/pitch `±3–6°`).

*Optional deep references in `$SKILL_DIR/references/` (never pre-read by default):* `modeling-craft.md`, `characters-and-mechs.md`, `foliage-and-environments.md`, `rigging-and-animation.md`, `p3d-format-and-engines.md`, `palettes.md`, `image-references.md`.

---

## Workflow (Minimal Round-Trips)

### Optional: Image Reference Provided
On turn 1 **in parallel**: visually inspect the reference image AND run:
```bash
# Set SKILL_DIR to the directory containing this SKILL.md
python3 -B "$SKILL_DIR/scripts/extract_palette.py" <ref_path> \
  --colors auto --preserve-accents \
  --swatch-out <scratch_dir>/<name>_swatch.png
```
Inspect `_swatch.png` and build clean semantic palette keys in `models/<name>.p3d.json`.

### 1. Author or Edit `models/<name>.p3d.json`
Keep ground contact at `y = 0.0`, front facing `+Z`, overlapping limb joints around exact bone `pivot` coordinates, and consistent `1:1` texel density.

### 2. Export, 6-Panel QA & Preview
- **Mode A (Terminal / CLI — default for Claude Code, Gemini CLI, Codex CLI):**
  ```bash
  # Optional flags: --software (force pure-Python rasterizer), --turntable-gif models/<name>_export/<name>_turntable.gif
  python3 -B "$SKILL_DIR/scripts/render_model.py" models/<name>.p3d.json \
    --export-all models/<name>_export \
    --qa-sheet models/<name>_qa.png \
    --anim-qa models/<name>_anim_qa.png \
    --term-preview
  ```
- **Mode B (Antigravity) / Mode C (Web & IDE HTML Preview) — first model in session:**
  ```bash
  python3 -B "$SKILL_DIR/scripts/render_model.py" models/<name>.p3d.json \
    --export-all models/<name>_export \
    --qa-sheet models/<name>_qa.png \
    --anim-qa models/<name>_anim_qa.png \
    && python3 -B "$SKILL_DIR/scripts/build_player.py" models/*.p3d.json \
       --active <name> --out <scratch_dir>/<name>_player.html
  ```
- **Mode B / C follow-up turns** (player HTML already exists):
  ```bash
  python3 -B "$SKILL_DIR/scripts/render_model.py" models/<latest>.p3d.json \
    --export-all models/<latest>_export \
    --qa-sheet models/<latest>_qa.png \
    --anim-qa models/<latest>_anim_qa.png \
    && python3 -B "$SKILL_DIR/scripts/build_player.py" models/*.p3d.json \
       --active <latest> --data-line
  ```
- **Mandatory Visual QA:** Inspect `<name>_qa.png` (`3/4 Hero` | `Front` | `Side` | `Back 3/4` | `Grayscale + Wireframe` | `UV Atlas + Wireframe`) and `<name>_anim_qa.png` (5-pose animation strip if animated) using your image/file reader. Check stdout for `ground=OK`, zero `DEGEN`, zero `GAPS`, and tight `TD` ratio. Fix any silhouette flaws, detached limbs, split outlines, inverted faces, or muddy values, then re-run and re-inspect before delivering.

### 3. Deliver Output
- **Mode A (Terminal / CLI):** Print the saved asset paths (from `models/<name>_export/` and QA PNGs), concise audit metrics, and note that an offline interactive WebGL 3D player can be generated on request via `python3 -B "$SKILL_DIR/scripts/build_player.py" models/*.p3d.json --active <name> --out models/<name>_player.html`.
- **Mode B (Antigravity):** On the first model, copy `<scratch_dir>/<name>_player.html` to `<Artifact Directory Path>/<name>_player.html` as a user-facing artifact (`UserFacing: true`, `RequestFeedback: false`) and note `APP_DATA at line <N>`. On follow-up turns, patch **ONLY** the single `const APP_DATA = ...;` line in place. Final message: output **ONLY** `<agent-embed src="file:///<Artifact Directory Path>/<player>.html"></agent-embed>`.
- **Mode C (Web / IDE HTML Preview):** Save the self-contained `<name>_player.html` and exported asset bundle in the deliverable output directory (e.g., `models/<name>_player.html` and `models/<name>_export/`) for preview/download.