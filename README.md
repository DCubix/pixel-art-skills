# Pixel Art Skills

Portable **Agent Skills** (`agentskills.io` open standard) for creating crisp, palette-verified pixel-art game assets with **Gemini, Claude, Codex, Cursor, Copilot, and 20+ compatible AI coding agents**.

## Showcase

Every preview below was rendered directly from the editable plain-text sources in [`examples/`](examples/) using the scripts bundled in this repository:

| `pixel-art-sprites` | `pixel-art-textures` | `pixel-art-3d` |
| :---: | :---: | :---: |
| <img src="docs/images/sprite_knight.gif" width="192" alt="Animated 24x24 pixel-art knight idle sprite" /> | <img src="docs/images/texture_cobble.png" width="144" alt="Seamless 32x32 mossy cobblestone texture tiled 2x2" /> <img src="docs/images/texture_water.gif" width="144" alt="Animated 16x16 seamless water texture tiled 2x2" /> | <img src="docs/images/model_mech_turntable.gif" width="192" alt="Low-poly pixel-art scout mech turntable GIF" /> |
| `24×24` · 4f idle · `sweetie16`<br>[`knight_idle.spr`](examples/knight_idle.spr) | `32×32` cobble (`db16`) & `16×16` 4f water (`sweetie16`)<br>[`mossy_cobble.pxt`](examples/mossy_cobble.pxt) · [`water_loop.pxt`](examples/water_loop.pxt) | 344 tris · 7 nodes · `TD=0.99×` · `db16`<br>[`scout_mech.p3d.json`](examples/scout_mech.p3d.json) |

## Included Skills

| Skill | Format | Highlights |
| --- | --- | --- |
| **`pixel-art-sprites`** | `.spr`, `.json` | Static & animated pixel sprites, Oklab reference palette extraction, 4-panel QA sheets, PNG/GIF/APNG/sheet/ZIP exports, plus **modular 8-direction SDF characters**, **isometric 2:1 tilesets**, `pixel-atlas` v1 JSON, and **Godot 4** scripts. |
| **`pixel-art-textures`** | `.pxt` | 2D seamless tileable surfaces, 1D trim sheets, animated water/lava/sci-fi loops, **UV wireframe layout analysis** (`analyze_uv.py`), palette-exact edge bleed, seam & coverage QA. |
| **`pixel-art-3d`** | `.p3d.json` | Low-poly faceted 3D models with pixel-art textures, welded-normal inverted-hull outlines, alpha-cutout foliage cards, rigged animations, `.glb`/`.obj`+`.mtl`/`.bbmodel`/`.pxt` exports, and 6-panel QA sheets (Mesa OpenGL ES 2.0 with automatic pure-Python software fallback). |

## Terminal Preview & Automated QA

In terminal CLI agents (Claude Code, Gemini CLI, Codex CLI, OpenCode, `agy` TUI), `--term-preview` prints crisp **24-bit ANSI truecolor half-block (`▀`/`▄`)** previews right alongside the exported asset summary:

<p align="center">
  <img src="docs/images/terminal_preview.png" width="880" alt="Side-by-side terminal --term-preview output for knight_idle.spr and scout_mech.p3d.json" />
</p>

Each skill also generates automated diagnostic QA sheets so the agent can visually inspect silhouettes, grayscale value separation, toroidal seams, UV coverage, wireframes, and texel density before delivering:

<details>
<summary><strong>Sprite 4-Panel QA Sheet</strong> — <code>knight_idle.spr</code> (Color 1×+8× | Grayscale Values | Silhouette | H-Flip)</summary>
<br>
<img src="docs/images/sprite_knight_qa.png" width="760" alt="4-panel QA diagnostic sheet for knight_idle.spr" />
</details>

<details>
<summary><strong>Seamless Texture 4-Panel QA Sheet</strong> — <code>mossy_cobble.pxt</code> (Tiled 2×2 | Half-Offset | Grayscale | 4-Way Corner + 1× Wall)</summary>
<br>
<img src="docs/images/texture_cobble_qa.png" width="540" alt="4-panel seamless QA diagnostic sheet for mossy_cobble.pxt" />
</details>

<details>
<summary><strong>3D Model 6-Panel QA Sheet</strong> — <code>scout_mech.p3d.json</code> (3/4 Hero | Front | Side | Back 3/4 | Grayscale + Wireframe | UV Atlas)</summary>
<br>
<img src="docs/images/model_mech_qa.png" width="760" alt="6-panel OpenGL ES 2.0 QA sheet for scout_mech.p3d.json" />
</details>

## Requirements

- **Python 3.10+** and **Pillow** (`pip install pillow` or `uv run --with pillow python3 ...`)
- **Optional (modular SDF sprites & isometric tilesets):** **NumPy** (`pip install numpy`) for `sdf_core.py`, `iso_core.py`, and `atlas_core.py` in `pixel-art-sprites`. All `.spr`, `.pxt`, and `.p3d.json` scripts continue to work without NumPy.
- **Optional (Linux):** Mesa `libEGL.so.1` + `libGLESv2.so.2` for GPU/Mesa-accelerated headless 3D QA renders (`pixel-art-3d` falls back automatically to its built-in pure-Python software rasterizer when Mesa EGL is unavailable, or force it with `--software`).

---

## Environment-Aware Output Modes

Each skill automatically adapts its output to your client:

- **Terminal CLI Agents (Claude Code, Gemini CLI, Codex CLI, OpenCode, `agy` TUI):**
  Terminals cannot render HTML UIs inline. The skills skip HTML generation by default, write all ready-to-use assets directly to disk via `--export-all`, print a **24-bit ANSI truecolor half-block (`▀`) preview** (`--term-preview`) directly in your terminal, and run full visual QA on the generated QA PNGs. You can still ask for a standalone offline HTML player (`build_player.py`) anytime.
- **Antigravity:**
  Renders the interactive player inline as an `<agent-embed>` artifact.
- **Web / Sandboxed Chat (Claude.ai, ChatGPT) & IDE HTML Previews:**
  Delivers both the binary game-ready export bundle and a **100% offline, zero-CDN, self-contained HTML player** (respecting host CSS variables or automatic light/dark `prefers-color-scheme`).

---

## Installation

### Universal (`npx skills`) — Claude Code, Gemini CLI, Codex, Cursor, Copilot, Antigravity, OpenCode

```bash
# Install all 3 skills into the current project
npx skills add DCubix/pixel-art-skills

# Or install globally / pick a single skill
npx skills add DCubix/pixel-art-skills --global
npx skills add DCubix/pixel-art-skills --skill pixel-art-sprites --global
```

### Antigravity (CLI / App / IDE)

```bash
agy plugin install https://github.com/DCubix/pixel-art-skills
```

### Gemini CLI

```bash
# Install skills directly
gemini skills install https://github.com/DCubix/pixel-art-skills

# Or install as a Gemini CLI extension
gemini extensions install https://github.com/DCubix/pixel-art-skills
```

### Claude Code

```text
/plugin marketplace add DCubix/pixel-art-skills
/plugin install pixel-art-skills@pixel-art-skills
```

### Claude.ai (Web / Desktop) & Claude Skills API

1. Download the per-skill `.zip` archive(s) from **[GitHub Releases](https://github.com/DCubix/pixel-art-skills/releases)**:
   - `pixel-art-sprites.zip`
   - `pixel-art-textures.zip`
   - `pixel-art-3d.zip`
2. Enable **Code Execution** in Claude.ai, then open **Customize → Skills** (or **Plugins → Upload**) and upload each `.zip` file. Each archive has the required single top-level `<skill-name>/SKILL.md` folder layout and strict spec-compliant frontmatter.

### Manual / Git-Pinned (Zero Extra Tools)

Copy the desired folder(s) from `skills/` into your repository or home directory:
- Cross-client standard: `.agents/skills/`
- Claude Code: `.claude/skills/` or `~/.claude/skills/`
- Gemini CLI / Antigravity: `.gemini/skills/` or `~/.gemini/skills/`

---

## Repository Layout

```text
pixel-art-skills/
├── skills/
│   ├── pixel-art-sprites/
│   ├── pixel-art-textures/
│   └── pixel-art-3d/
├── examples/                        # Editable showcase source files (.spr, .pxt, .p3d.json)
├── docs/images/                     # Rendered README showcase media & QA diagnostics
├── scripts/package_zips.py          # Manifest, frontmatter, CSS & portability checks + ZIP builder
├── .antigravity-plugin/plugin.json  # Antigravity plugin manifest
├── .claude-plugin/
│   ├── plugin.json                  # Claude Code plugin manifest
│   └── marketplace.json             # Claude Code marketplace catalog
├── gemini-extension.json            # Gemini CLI extension manifest
└── .github/workflows/release.yml    # Automated validation, smoke tests & ZIP releases
```

## License

[MIT](LICENSE) © 2026 DCubix
