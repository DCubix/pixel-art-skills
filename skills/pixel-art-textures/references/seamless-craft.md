# Seamless Pixel-Art Texture Craft

Rules for building tileable 2D surfaces (`mode = seamless`) and 1D trim sheets (`mode = seamless_x` / `seamless_y`) that hide grid repetition completely at `2×2`, `3×3`, and wide wall distances.

## 1. Toroidal Coordinate Thinking

Treat a `W×H` canvas as a torus where opposite edges touch directly:
- Column `W-1` sits immediately to the left of column `0`.
- Row `H-1` sits immediately above row `0`.
- All four corner pixels `(0,0)`, `(W-1,0)`, `(0,H-1)`, and `(W-1,H-1)` meet at a **4-way corner junction**.

Practical rule: **Never leave borders flat or framed.** Start by drawing 2–4 primary clusters (stones, bricks, planks, tufts) *directly across* the `x = 0 ↔ W-1` and `y = 0 ↔ H-1` edges so the seam disappears inside real geometry rather than sitting between features.

## 2. The Half-Offset Seam Check

After blocking clusters, roll the tile toroidally by `(+W/2, +H/2)` (handled automatically in Panel 2 of `render_texture.py --qa-sheet` and the `Offset ½` button in the player). Now the old tile borders cross dead center as a `+`. Fix:
1. Any cut-off brick, plank grain, crack, or grass blade that stops abruptly on the center `+`.
2. Any straight mortar/gap line running uninterrupted across the whole axis.
3. Any luminance step where one edge is systematically brighter or darker than its opposite edge.

`render_texture.py` computes mean Oklab neighbor jump ratios along the wrapped seam vs interior gradients (`X ratio` / `Y ratio`). Aim for `<= 1.35` (warnings fire above `1.85`).

## 3. Homogeneous Weight & Anti-Wallpaper-Blotch

Repeating base tiles fail fastest when one feature stands out:
- **No loud focal elements:** A single bright flower, skull crack, pure-black pit, or oversized stone stamps an obvious polka-dot grid across a room.
- **Even value distribution:** If the top-left quadrant is brighter than the bottom-right, `3×3` tiling creates visible diagonal bands or checkerboard blocks. Check Panel 3 (`Grayscale Values`) to spot macro blotches instantly.
- **Variation tiles:** For large floors or walls, keep 1 calm base tile plus 1–2 subtle variants (extra pebble, chipped corner, moss tuft) rather than cramming landmarks into the base tile.

## 4. Anti-Striping & Negative Space

- **Stagger courses & rhythms:** For masonry, shingles, or planks, use half-step or irregular running-bond offsets so vertical joints never line up into ladders.
- **Avoid accidental 45° diagonals:** Equal-spaced bright stones or dark pits often align along `x + y` when tiled—shift one cluster `2–3px` off axis to break diagonal marching.
- **Leave calm breathing room:** Alternate busy crevices/highlights with flat midtone cluster interiors so textures look crisp instead of noisy TV static.
- **Never draw edge borders:** A uniform dark line along `x = 0` or `x = W-1` doubles in thickness when tiled (or turns into a hard cage grid). `render_texture.py` flags uniform dark border lines automatically.

## 5. Value Compression & Background Discipline

Textures normally sit **behind** foreground sprites and props:
- Keep internal contrast narrower than actor sprites (typically `2–4` close ramp steps per surface, avoiding stark pure-black `#000000` interior seams unless going for bold arcade style).
- Check Rec. 709 grayscale luminance: mortar should step cleanly below brick faces (`1` ramp step), and top catch bevels `1` step above—never jumping straight from darkest void to pure white on matte ground.
- Light direction: prefer subtle **top-left (`~10:30`)** bevels on side-view/platformer walls, or gentle **overhead diffuse** lighting on top-down ground tiles so rotated meshes/camera pans stay natural.

## 6. 1D Trim Sheets (`seamless_x` & `seamless_y`)

Use 1D wrapping for ledges, baseboards, molding strips, pillars, cables, and ribbons:
- **`mode = seamless_x`:** Left/right edges wrap seamlessly; top and bottom edges hold crisp structural caps (bright top walkable bevel + dark overhanging lip shadow).
- **`mode = seamless_y`:** Top/bottom edges wrap seamlessly; left and right edges hold column bevels, vertical seams, or pipe shading.
- Pair `seamless_x` ledge strips with a matching `seamless` fill texture below by sharing the exact mortar/midtone/shadow ramp keys.
