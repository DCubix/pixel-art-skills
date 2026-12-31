# Material Texture Recipes

Concrete pixel-cluster recipes for common `16×16`, `32×32`, and `64×64` repeating textures (keeping contrast disciplined for background readability and zero single-pixel noise).

## 1. Stone, Brick & Cobblestone

- **Running-bond brick (`32×32`):**
  - 4 rows of `8px`-tall courses (`7px` brick face + `1px` dark mortar), offset half a brick (`4px`/`8px`) on alternating rows.
  - Wrap horizontal mortar grooves and staggered vertical joints across `x = 0 ↔ W-1`.
  - Shade each brick with: flat midtone body, `1px` lighter top bevel (skip corners to soften edges), optional `1px` lower shadow lip, and rare subtle `1–2px` color variation (warm ochre/rust brick tint) distributed evenly.
  - **Never** draw pitch-black outlines around every brick; tint mortar slightly darker & cooler than the bricks.
- **Cobblestone / flagstone:**
  - Pack rounded irregular polygonal stones tightly with broken `1px` cool dark crevices.
  - Pull lit highlight clusters slightly upper-left inside each stone dome, leaving calm midtone centers.

## 2. Wood, Planks & Tree Bark

- **Wooden planks (`32×32`):**
  - 4 horizontal planks (`8px` each), staggered vertical butt-joints wrapped cleanly across borders, tiny `1px` dark nail dots tucked near plank ends.
  - Add broken `1px` wavy grain streaks aligned with the plank axis (1 step darker + rare 1 step lighter). Avoid uniform zebra stripes or sharp right-angle grain loops.
  - Crisp `1px` bright catch bevel just below each recessed plank seam gives instant 3D thickness.
- **Tree bark (`seamless_y` or `seamless`):**
  - Vertical interlocking ridge plates separated by deep meandering crevices; break lines softly with `2–3px` lit ridge crests rather than straight stripes.

## 3. Terrain: Grass, Dirt, Sand, Snow & Rock

- **Grass turf:** 65%+ calm midtone green fill, plus sparse curved `2–4px` tuft clusters (dark root shadow dot beneath light curved blade tips). Keep tufts separated so they don't merge into noisy hedges.
- **Packed dirt / soil:** Broad earthy patches (`4–8px` rounded blobs) in 2 close values + rare scattered pebble clusters (light top, dark underside dot).
- **Sand dunes / desert:** Gentle sweeping shallow ripples (`2:1` / `3:1` slope curves) with soft `1px` bright crests and cool/warm shadowed troughs; wrap wave phase across `x` and `y`.
- **Snow:** Broad pale blue-white lit flats with soft cool cyan/lavender shallow drift shadows; keep contrast airy and avoid stark black specks.
- **Cliff rock (`seamless` / `seamless_x`):** Angular flat-faced ledges with crisp diagonal facets, dark vertical fissure cracks, and subtle `1px` catch highlights on fissure lower-right lips.

## 4. Metal, Grates & Sci-Fi Panels

- **Riveted metal plate:** Flat cool slate interior, recessed `1px` dark panel seams with `1px` opposite bright bevel lip, tiny corner rivet clusters (`1px` bright dot top-left + `1px` shadow dot bottom-right), and subtle diagonal sheen band (`2–3px` wide) or light scratches.
- **Industrial grate / chainlink (transparent `.` cutouts):** Use crisp diagonal `1:1` bars or rounded square holes punched out with `.` so alpha preview (`Checker` / `Dark` / `Light`) verifies transparency cleanly. Shade top bar faces brighter than recessed under-bars.
- **Sci-fi trim / circuitry:** Dark slate chassis framing recessed glowing cyan/amber channels (`1px` dark groove flanking `1–2px` bright conduit). Keep emissive lines sparse so gameplay actors stand out.

## 5. Fabric, Carpet & Roof Shingles

- **Woven cloth / burlap:** Interlocking staggered `2×2` or `3×1` alternating warp/weft clusters across 2 close tones (+ rare `1px` brighter thread highlight).
- **Roof shingles / clay tiles:** Overlapping horizontal rows with scalloped or rectangular lower teeth; drop a crisp `1px` dark cast-shadow lip right under every overlapping shingle edge and stagger seams by half a shingle.

## 6. Liquids, Ice & Crystal

- **Calm water:** Midtone blue-teal field with slow horizontal curved caustic ribbons (1 step lighter) and occasional compact diamond highlight glints; avoid harsh white noise.
- **Magma / lava:** Inverted lighting! Cool dark charcoal-plum crust islands (`50–70%` area) separated by winding narrow glowing channels (red edge → orange mid → yellow-white core).
- **Ice / crystal:** Crisp flat angular facets jumping cleanly between saturated cyan, icy white-blue, and deep navy-teal fissures. Add `1–2px` crisp diagonal glare bands clipped strictly inside facets.
