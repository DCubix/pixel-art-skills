# Using Image References for Low-Poly 3D Models

Workflow when the user supplies concept art, turnaround sheets, game screenshots, or material reference photos.

## 1. Extract Clean Color Ramps First
On turn 1 **in parallel** with visually inspecting the reference image, run `extract_palette.py`:
```bash
# Set SKILL_DIR to the directory containing this skill's SKILL.md
python3 -B "$SKILL_DIR/scripts/extract_palette.py" <ref_path> \
  --colors auto --preserve-accents \
  --swatch-out <scratch_dir>/<name>_swatch.png
```
*(Useful flags: `--colors 8|12|16`, `--snap-to db16|pico8|sweetie16|gameboy`, `--ignore-bg auto|none|#RRGGBB`.)*

## 2. Translate Reference Anatomy into Primitives (Don't Copy Blur!)
1. **Break down major volumes:** Identify the dominant silhouette masses (torso frustum → `taper_box`, angled cowl/roof → `wedge`, barrel/limb → `prism`, curved organic branch → `tube`, leafy canopy → `foliage_cluster`).
2. **Decide outline & shading mode:**
   - Bold dark contour lines around faceted masses (*Pineapple Smash Crew*, cel-shaded indie) → `"outline": {"enabled": true, "color": "#140c1c", "width": 0.45–0.65}`.
   - Crisp Blockbench bevels with bright pixel seams & glowing displays → `"outline": {"enabled": false}`, `"style": "shaded"`, `"emissive_keys": [...]`.
   - Flat retro *picoCAD* look → `"style": "unlit"`.
3. **Curate material ramps:** Map extracted dominant colors into `2–3` close hue-shifted shades per material (dark seam/AO, flat midtone, `1px` bright edge catch) plus one vibrant accent key (visor, buckle, sensor, blossom).
4. **Ignore JPEG ringing & photo noise:** Author crisp intentional clusters, panel seams, rivets, and bark dashes rather than noisy downsampled pixels.
5. **Reconstruct unseen sides thoughtfully:** If the user only supplies a front/3/4 shot, design the back silhouette cleanly (backpack, vents, cape, forked branches) so the `Back 3/4` QA panel feels cohesive!
