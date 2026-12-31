# Characters, Armored Brutes & Hard-Surface Mechs

Practical construction blueprints for bipeds, chunky soldiers (*Pineapple Smash Crew* archetype), and articulated sci-fi mechs (Blockbench cuboid/prism archetype).

## 1. Proportion Recipes
- **Chunky Brute / Trooper (~`28–34u` tall, 4–5 heads stylized):**
  - Oversized tapered chest (`taper_box`, narrow at collar, wide at belt/pelvis, deep front-to-back with backpack).
  - Wide contrasting utility belt + pouches framing the waist silhouette.
  - Tiny expressive blocky head (`4×6×4u` to `5×7×5u`) recessed into a thick high collar — pushes massive shoulder readability!
  - Heavy outward-angled arms with blocky oversized gauntlets (`taper_box` flaring toward fists).
  - Short tapered legs ending in compact boots planted cleanly at `y = 0`.
  - Bold dark welded-normal inverted-hull outline (`width: 0.45–0.65`, dark plum/ebony `#140c1c` or `#181d18`).
- **Standard DS / PS1 Hero (~`28–32u` tall, 3–4 heads):**
  - Head `6–8u`, torso `9–10u`, pelvis `3u`, legs `10–12u`, arms `10–12u`.
  - Slightly flare boots, hair spikes (`wedge`), and shoulder pads so the silhouette reads cleanly from a top-down or 3/4 gameplay camera.
- **Hard-Surface Sci-Fi Mech (~`34–42u` tall):**
  - Stacked crisp `box` + `taper_box` chassis plates with exposed dark mechanical inner frame (`#2a3540`) inside gaps (`1–2u` inset).
  - Sloped ribbed hood cowl (`wedge` with `pattern: "ribs"` and dark recessed slats).
  - Boxy monitor/CRT head recessed `0.5–1u` with a high-contrast pixel face texture using **`emissive_keys`** so the screen glows fullbright even in shadow!
  - Asymmetric shoulder silhouette: articulated `prism` barrel cannon + glowing red sensor lens on one side, tall swept antenna fin (`wedge`/`box`) on the other.

## 2. Overlapping Joint Cuffs (Zero Hollow Gaps!)
When animating segmented rigid limbs without linear skinning:
- Place the bone `pivot` directly inside the joint center (shoulder ball, hip center, neck base, elbow).
- **Extend the upper/child limb `1–2u` inside the parent socket** (e.g., shoulder armor/pauldron overhangs the upper arm pivot; pelvis/belt hides hip sockets; high collar overlaps neck base).
- Verify in `_anim_qa.png` at peak swing angles (`±30°`) that no daylight gap opens between torso and limbs.

## 3. Crisp Surface Painting for Characters & Mechs
- **Armor / metal panels:** `fill` midtone + `1px` bright `edge_hi` along top/left bevel + `1px` dark `edge_lo` along bottom/right + recessed `ao_bottom` where plates stack.
- **Straps / buckles / pouches:** Never outline a `1–2px` strap in pure black — separate with value contrast (`dark green strap` over `mid green armor`, `warm cream pouch flap` with `1px` clasp dot).
- **Pixel faces & CRT screens:** Dedicate a clean inline `textures.<name>` grid (`6×8`, `8×8`, or `12×10`). Keep brow/eyes/mouth bold (`1–2px` thick) with strong value separation so expressions read immediately from 3/4 camera distance!
- **Back detail matters:** Give characters a backpack, cape, fuel cell, spine vents, or utility pouch so the `Back 3/4` QA panel looks just as intentional as `Front`.
