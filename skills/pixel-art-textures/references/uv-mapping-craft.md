# UV Layout Mapping & 3D Texturing Craft

Workflow for painting crisp pixel-art textures onto user-supplied UV wireframe exports (Blender, Blockbench, Maya, Substance, low-poly FBX/GLTF templates).

## 1. Running `analyze_uv.py`

`analyze_uv.py` accepts all common UV layout formats automatically:
- **Blender RGBA PNG:** Transparent background, semi-transparent polygon fill (`alpha ≈ 64`), opaque wireframe lines (`alpha = 255`).
- **Hollow wireframe PNG:** Transparent background with `1px` polygon outlines only (sealed via virtual-ring 4-connected exterior BFS).
- **Blockbench / low-poly opaque UV PNG:** Flat colored faces over transparent background.
- **Solid-background UV PNG/JPG:** Uniform white, gray, or dark background with contrasting wireframe lines.

```bash
# Set SKILL_DIR to the directory containing this skill's SKILL.md
python3 -B "$SKILL_DIR/scripts/analyze_uv.py" <uv_image> \
  --size auto \
  --guide-preview <scratch_dir>/<name>_uv_guide.png \
  --pxt-out <scratch_dir>/<name>_uv_template.pxt \
  --json-out <scratch_dir>/<name>_uv.json
```
Always visually inspect `<name>_uv_guide.png` before painting. It displays:
- **Left panel:** Source UV wireframe with distinct translucent island tints and numbered badges (`#1`, `#2`, ...).
- **Right panel:** Exact target texel footprint grid (`tw×th`) with 8-texel coordinate rulers.
- **Legend table:** `key | #id | bbox (x0,y0..x1,y1) | W×H | shape` (`rect`, `tri`, `strip`, `poly`).

*(If your UV map is larger than `64×64`—e.g. a `128×128` weapon or building atlas—pass `--size 128x128` explicitly.)*

## 2. Painting Inside Islands Accurately

1. Start from `<name>_uv_template.pxt` so every island pixel starts occupied in the exact right position and every gutter texel starts as `.`.
2. **Respect island silhouettes:** Never delete an edge texel inside an island; `render_texture.py --qa-sheet` flags any unpainted island pixel in vivid magenta (`#ff00ff`) in Panel 3 (`UV Coverage Audit`). Aim for `100.0%` coverage (`0 missing`).
3. **Dense atlases (`>=64×64`):** Rather than hand-typing 16,384 characters prone to width typos, write a compact, deterministic Python builder in `<scratch_dir>/` that reads the island JSON/footprints, draws crisp pixel-art brick courses, wood planks, rivets, trims, and AO bands at exact coordinates, and writes `textures/<name>.pxt`. Then verify and refine via `render_texture.py --qa-sheet`.

## 3. Texel Density, Orientation & Seams

- **Uniform texel density:** If Island #1 (front wall) and Island #2 (side wall) represent the same real-world scale, draw identical brick height, plank width, and rivet size in texels.
- **Follow each island's 3D axis:** Long thin `strip` islands often wrap trims, edges, or handles—run wood grain or bevel lines cleanly *along* the strip axis.
- **Match shared UV seam edges:** For rectangular boxes/crates/buildings where front/left/right/back walls meet, align horizontal courses (`y` row heights of bricks, trims, dirt splashes, or roof lips) so patterns continue seamlessly across 3D corners.
- **Triangular islands (`tri`):** Often roof gables or low-poly cones; align horizontal courses parallel to the triangle base and place subtle dark AO shadow along sloped edges if recessed under eaves.

## 4. 3D Lighting Discipline (Diffuse / Albedo vs Baked)

- **Default for 3D engines (real-time lighting):** Paint mostly **albedo + subtle ambient occlusion (AO)**—darken crevices, undersides of trims, recessed panel seams, and lower wall grounding gradients slightly, and crisp up top/outer bevel edges by 1 shade. Avoid harsh directional cast shadows pointing sideways unless the user explicitly asks for unlit/hand-painted baked lighting.
- **Hand-painted / unlit mobile style:** Gently bias upper faces lighter and lower faces cooler/darker using top-down hemisphere shading so silhouettes pop even with flat/unlit shaders.

## 5. Palette-Exact Edge Bleed (`bleed = 2`)

Under linear filtering or mipmapping, transparent gutter texels `(0,0,0,0)` bleed ugly black/gray halos onto polygon edges.
- Keep gutters as `.` in `.pxt` so QA coverage auditing stays exact.
- Leave `bleed = 2` (default for `mode = uv`) enabled in `[meta]`. `render_texture.py` runs synchronous multi-pass cardinal-priority dilation, extending neighboring opaque pixels outward **without inventing or blending a single off-palette color**.
- Both `render_texture.py -o textures/<name>.png` and the HTML player's default `PNG 1×` export include bleed; pass `--raw-output` or toggle `Bleed` OFF in the player whenever you need transparent gutters preserved.

## 6. Combining UV Layout + Material Reference

When the user supplies **both** a UV layout image and a style/material photo or concept image:
1. Run `analyze_uv.py` on the UV wireframe **and** `extract_palette.py` (`--ignore-bg none`) on the material reference in parallel.
2. Inspect both PNG outputs (`_uv_guide.png` and `_swatch.png`).
3. Map extracted material ramps onto the corresponding UV islands cleanly without copying blurry photo noise.
