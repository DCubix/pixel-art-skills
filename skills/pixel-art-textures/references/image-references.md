# Material Image References & Palette Extraction

How to turn user-supplied material photos, concept art, painted textures, or existing tiles into crisp, **truly seamless** `.pxt` pixel-art textures using perceptual Oklab palette extraction.

## 1. Zero-Slop Rule

A reference image provides **color palette, value balance, cluster rhythm, and material cues**—**never** ship a raw downscaled or auto-quantized photo as the final texture. Always author clean, deliberate `.pxt` grids with crisp wrapped clusters, controlled bevels, zero seam lines, and visual QA.

## 2. Running `extract_palette.py`

Texture extraction defaults to **`--ignore-bg none`** and **`--padding 0`** because material photos fill the full frame—do **not** accidentally strip edge tiles with `--ignore-bg auto`.

| Reference Type | Recommended Command |
| --- | --- |
| **Full-frame material photo / painted texture** | `python3 -B "$SKILL_DIR/scripts/extract_palette.py" <img_path> --colors auto --preserve-accents --swatch-out <scratch_dir>/swatch.png --guide 32x32 --guide-preview <scratch_dir>/guide.png --pxt-out <scratch_dir>/draft.pxt` |
| **Existing clean pixel tile** (exact hex colors!) | `python3 -B "$SKILL_DIR/scripts/extract_palette.py" <img_path> --colors auto --swatch-out <scratch_dir>/swatch.png` |
| **Strict color cap** (e.g., lean 6-color wall) | Add `--colors 6` |
| **Style transfer to named retro palette** | Add `--snap-to db16` (or `pico8`, `sweetie16`, `gameboy`) |
| **Isolated cutout swatch on solid backdrop** | Pass `--ignore-bg auto` (or `--ignore-bg "#RRGGBB"`) |

## 3. Polishing the Extracted Palette & Re-Authoring

1. Visually inspect `<scratch_dir>/swatch.png` (and `<scratch_dir>/guide.png` if generated).
2. Drop redundant near-duplicate shades (aim lean: `4–8` colors for single materials, `8–16` colors for multi-material UV atlases).
3. Ensure hue shifts step cleanly **cool-shadow → midtone → warm-highlight**; nudge muddy neutral grays slightly warmer or cooler.
4. Keep bright accent hues (moss specks, gold rivets, glowing veins) rescued via `--preserve-accents` so material identity reads instantly at `1×`.
5. Rebuild the pattern by hand in `textures/<name>.pxt` using wrapped toroidal clusters (`mode = seamless`), removing JPEG micro-noise, directional photo vignetting, and edge lighting mismatch.

## 4. Common Texture Reference Pitfalls

| Pitfall | Fix |
| --- | --- |
| **Vignetting / uneven sunlight across photo** | Flatten the macro luminance gradient when authoring `.pxt`; check Panel 3 (`Grayscale Values`) in `--qa-sheet` to confirm uniform weight across `2×2` repeats. |
| **Border stripping ate dark mortar or grass** | Confirm `--ignore-bg none` (default in this skill). |
| **Raw guide looks noisy & un-seamless** | Treat `--guide` only as a proportion/density hint; re-draw clean clusters that wrap `x=0↔W-1` and `y=0↔H-1`. |
| **Photo contains perspective skew** | Straighten courses (bricks, planks, tiles) onto exact horizontal/vertical pixel rows so tiling aligns cleanly. |
