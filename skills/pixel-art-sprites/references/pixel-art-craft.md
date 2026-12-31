# Master Pixel Art Drawing & Shading Guide

Synthesized from Cure (*PixelJoint*), Pedro Medeiros (*Pixel Grimoire* #2/#4/#5/#6), Derek Yu (*Basics* & *Common Mistakes*), SLYNYRD (*Pixelblogs 1/5/6/7/47*), 2D Will Never Die (*Line Weight*, *Anti-Aliasing*, *16-Color Economy*, *Fix My Sprite*), `the-pixel.art`, and Daniel Silber (*Pixel Art for Game Developers*).

## 1. Cluster-First Sculpting & Shape Discipline

- **Big clusters first (Notan block-in):** Establish the silhouette, gesture, and 2–3 value masses (lit side vs shadow side) as clean solid color blobs *before* adding outlines, texture, engravings, or AA.
- **Flat faces vs curved volumes:**
  - *Flat planes* (walls, crates, roofs, armor plates, sword flats): keep **one uniform value per face** with crisp hard plane breaks.
  - *Curved volumes* (spheres, cylinders, limbs, fruit, folds): transition across a compact ramp following 3D surface normals.
- **Chunky Pixels Rule & orphan control:** Pixels travel in intentional packs (clusters). Remove lone single-pixel noise/orphans unless they act as purposeful AA or specular glints. Avoid fragile `1px` stick limbs/branches when `2–3px+` fits the canvas.
- **Ultra-thin details:** **Never** outline `1–2px` straps, belts, or trim—separate them directly through value contrast so they don't collapse into messy black blobs.
- **Low-res translation from references:** Do **not** draw a resized photo. Exaggerate focal traits (eyes, mouth, silhouette hooks pushing into negative space) and **boost contrast/saturation**—colors lifted straight from high-res art look washed out and flat at `16–32px`.

## 2. 6-Zone Form Shading & Sculptural Lighting

Default key light: top-left (`~10:30`, slightly frontal). Commit to one primary light source before placing shade pixels.

| Zone | Placement & Purpose | Pixel Execution Rule |
| --- | --- | --- |
| **1. Specular / Reflection** | Glossy/wet/metal peaks facing light ray | Tight `1–2px` dot or sharp arc (+ optional tiny secondary glint); omit on matte cloth/wood |
| **2. Direct Light** | Broad planes facing key light | Cleanest, largest lit cluster; avoid carving noisy speckles inside it |
| **3. Midtone & SSS** | Terminator border on **skin, fruit, leaves, wax** | Insert a narrow **warmer, higher-saturation** subsurface scattering (SSS) band right between light and shadow so organic forms glow instead of turning chalky |
| **4. Core Shadow & Terminator** | Curved boundary turning away from light | Favor **sharp, clean cluster terminators** (skip muddy multi-step ramps); pull darkest core shadow slightly *inward* from the outer edge |
| **5. AO & Projected Shadow** | Crevices, overlaps, ground contact | Deepest darks in tucked pockets (chin, hat brim, armpits, under belt, overlapping limbs) + crisp projected cast shadows |
| **6. Bounce & Rim Light** | Curved underside / dark-BG silhouette edge | Leave a `1px` lighter ground-tinted **bounce sliver** inside the far shadow rim; optional `1px` back **rim light** to separate silhouette from dark backgrounds |

- **Why pillow shading fails:** Not because light comes from the front, but because concentric bands hug flat 2D outer edges instead of modeling 3D plane angles.

## 3. Master Color Theory, Ramps & Value Separation

- **Non-linear hue-shifting:** Shift hue **`~15–25°` per step** along each ramp—typically toward warm yellow/amber in highlights and cool blue/indigo/purple in shadows (reverse under cool moonlight or warm firelight). Avoid dead straight lightness-only ramps.
- **Bell-curve saturation:** Step brightness steadily from dark to light, while **peaking saturation in the midtones** and tapering faster at the shadow and highlight extremes (prevents garish eyeburn and blown-out neon highlights).
- **Branched / shared-ramp economy (`8–16` colors):**
  - Converge multiple hues into **1 shared deep shadow** (e.g., deep indigo or plum) and **1 shared highlight** (warm cream or pale blue-white).
  - Bridge ramps with versatile shared midtones (e.g., warm peach serving both skin and blonde hair; cool slate bridging steel and stone).
- **Grayscale luminance discipline:** Adjacent materials (e.g., brown belt on purple cloak, dark hair over jacket) **must** differ clearly in luminance value so forms read effortlessly in grayscale at `1×` zoom.
- **Zero filler swatches:** Cut any near-duplicate color covering only a few invisible pixels—every color in the palette must earn its slot.

## 4. Linework, Outlines, Line Weight & Broken Internal Lines

- **Smooth lines & jaggies:**
  - *Straight diagonals:* Equal segment lengths (`1,1,1`, `2,2,2`) or evenly alternating (`1,2,1,2`).
  - *Curves:* Monotonic segment progression (`4→2→1→2→4`); abrupt jumps expose stair-step jaggies.
  - *Doubles:* Remove `L`-shaped double pixels unless intentionally thickening shaded underside contours.

| Outline Style | When to Use | Key Trade-Off & Tip |
| --- | --- | --- |
| **Full dark outline** | Crisp arcade readability on any unknown BG | Costs `2px` of interior shading room; keep dark color slightly tinted, not harsh `#000000` |
| **Colored / shaded outline** | Soft natural look without jagged black jumps | Outline uses each material's darkest hue-shifted shade |
| **Sel-out + varied line weight** | Hero sprites, muscles, cloth, comic/CPS2 punch | Thicken (`1–2px`) on shadowed undersides and cast crevices; lighten lit tops; **break/fade internal lines** before closing so volumes flow instead of boxing into harsh cells |
| **Lineless / cluster-only** | Tiny `8×8–16×16` sprites, painterly/soft scenes | Frees 100% of pixels for shape/value contrast; requires strong silhouette contrast vs BG |

## 5. Precision Anti-Aliasing, Banding Taxonomy & Dithering

### Manual Anti-Aliasing (AA)
- **Where to apply:** Only on **shallow diagonals & curves** (`2:1`, `3:1`, `4:1`) where stair-stepping bites. Skip `1:1` (`45°`) diagonals and crisp architectural corners.
- **Proportional length:** Match AA run length to the step length (`2px` step → `1px` AA, `4px` step → `2px` AA). Over-AA blurs sprites; `1px` AA on a `6px` flat barely blunts it.
- **Preserve silhouette weight:** When AA makes a line/limb look bloated, **eat/carve `1px` out of the original shape** to place the half-tone inside it.
- **Value beats hue:** Any palette neighbor with the right intermediate luminance works for AA.
- **Unknown-BG rule:** **Never** AA outer edges directly onto transparency for sprites placed over variable backgrounds.

### The 4 Banding Types (Eliminate All Four)
| Type | Visual Symptom | Fix |
| --- | --- | --- |
| **1. Hug banding** | Shading band traces parallel right alongside the outline | Vary band width and let the lit/shadow planes cut across contours naturally |
| **2. Fat pixel / Staircase** | `2×2` or `2×N` chunky blocks stepping in lockstep | Thin transitions to crisp `1px` shifts or broad organic clusters |
| **3. Skip banding** | Parallel aligned rows separated by a `1px` gap (eye bridges the gap) | Offset transition lengths across adjacent rows/columns |
| **4. AA banding** | AA pixels stop on the exact same row/col as the buffered line step | Stagger AA endpoint positions so grid lines never align |

### Dithering Discipline
- Use **ordered patterns** (`25%`, `50%` checkerboard, `75%`, or Bayer steps) only to **taper edges** across wide (`>= 8–10px`) smooth areas (skies, fog, large metal plates) or ultra-restricted palettes (`gameboy`).
- Avoid random speckle noise, never dither across half of a small sprite, and **never dither animated sprites** (causes distracting shimmering/pixel flashing).

## 6. 4-Check Self-Critique QA (`--qa-sheet`)

Inspect every finished static sprite (and Frame 1 of complex animated sprites) with `render_sprite.py --qa-sheet <name>_qa.png`:
1. **Color (`1×` + `N×`):** Clean clusters, zero orphan noise, zero banding, cohesive hue-shifted ramps, clear `1×` readability.
2. **Grayscale Values:** Adjacent materials stay distinct in Rec. 709 luminance with clear focal contrast.
3. **Silhouette:** Pose, props, and focal hook read unmistakably as solid black on light ground.
4. **H-Flip:** Mirroring exposes leaning spines, lopsided heads, uneven curves, and stiff limb balance.
