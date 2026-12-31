# Props, Items & Material Rendering

Icon clarity, concrete material shading recipes, and item/VFX animation timings (synthesized from SLYNYRD Pixelblogs 2/21/24, *Pixel Art for Game Developers*, and community material craft).

## 1. Icon & Prop Fundamentals (`16×16`–`32×32`)

- **Instant `1×` readability:** Silhouettes must identify the item at native resolution in a fraction of a second (potion flask neck + cork, sword crossguard + fuller, key bow + teeth, chest arch + clasp).
- **Tight palette budget:** `4–7` colors per small `16×16` item; keep hue ramps unified across an inventory set.
- **Consistent projection per set:**
  - *Side-view:* Pickups, hearts, shields, food, potions, torches.
  - *`45°` diagonal:* Swords, staves, spears, keys, wands — maximizes pixel length inside square canvases and produces crisp `1:1` diagonal edges.
  - *3/4 Top-down:* Ground props, crates, barrels, tables, chests (show bright top plane + shaded front vertical face).
- **Reusable shadow ramp:** Shift a material's colors **one step darker within the palette** for shadowed faces (light midtone becomes shadow highlight, light shadow becomes shadow midtone) instead of inventing muddy extra grays.

## 2. Material Rendering Recipes

| Material | Contrast & Value Jump | Color / Hue Shift | Key Cluster & Specular Signature |
| --- | --- | --- | --- |
| **Polished steel / iron** | **Very high** — deep dark jumps sharply to bright specular | Cool blue-violet shadows → slate-blue mid → icy white glint | Dual reflection: cool sky band on upper planes + subtle warm ground bounce below; crisp `1px` bright bevel along lit sharp edges |
| **Gold / brass** | **High** | Deep plum/rust-brown → burnt ochre/orange → rich gold → pale cream/lemon | Never use muddy olive-yellow shadows; cluster warm orange right beside bright lemon specular dots |
| **Wood / crates / handles** | **Low–medium** (matte) | Dark umber → warm brown → tan/ochre | Broken `1px` recessed grain seams following plank axis (not rigid zebra stripes); `1px` bright catch bevel along top plank edges and nail dots |
| **Glass / potions / vials** | **Sharp edge contrast** over muted fill | Dark silhouette rim + desaturated tinted interior + crisp bright specular | Bright curved highlight arc inside the lit glass wall, horizontal bright **liquid meniscus line**, tiny opposite-side bounce dot, clear cork contrast |
| **Gems / crystals** | **Crisp flat facets** (zero smooth blends) | Deep saturated hue → bright vivid core → white/cyan ridge | Adjacent triangular/trapezoidal facets jump distinct value steps; `1px` pure-white crest dot + bright internal caustic glow on the shadowed bottom facet |
| **Stone / ceramic / bone** | **Medium** (matte) | Warm or cool tinted grays (never dead neutral gray) | Chunky faceted blocks; cracks = `1px` dark fissure + `1px` bright catch highlight on the fissure's lower-right lip |
| **Leather / cloth** | **Low–medium** | Rich warm/cool muted ramp | Broad soft midtones folded with `U`/`Y` shadow creases; leather earns one small muted specular cluster, cloth stays matte |
| **Emissive fire / magic** | **Inverted lighting!** | White/pale-yellow **core** → orange → crimson/magenta/violet outer tips | Core is brightest; drop harsh black outlines around pure flame/glow (use saturated mid-dark outer fringe or sel-out) |

- **Chromatic separation tip:** When placing metal trim on wood or leather (e.g., treasure chest bands, sword hilt), add a `1px` dark crevice/AO shadow directly under overhanging straps so planes snap apart cleanly.

## 3. Prop, Pickup & VFX Animation Recipes

### Floating Pickup Bob (`4–6f`)
- **Timing:** `180, 110, 110, 180` ms (`4f`) — slow holds at top apex and bottom trough, brisk travel between.
- Shift sprite vertically `±1–2px`. Shrink and lighten the flat ground shadow at apex; widen/darken at lowest point.

### Metallic / Gem Glint Sweep (`6–8f` incl. rest)
- **Timing:** `700ms` calm rest → `60, 60, 60, 60` ms fast diagonal sweep.
- Sweep a `1–2px` bright diagonal specular band (white/pale cyan) strictly clipped **inside** the blade, coin face, or gem facets. Never let glint frames ruin the item's core silhouette.
- Use glint sweeps for **metal/gems/magic** — skip harsh shine sweeps on food, wood, or cloth.

### Spinning Coin (`4–6f`)
- Foreshorten horizontal width symmetrically around center axis:
  `Full face → 3/4 tilted (bright right rim) → Thin 2px vertical edge → Flipped 3/4 (lit edge flips)`.
- **Timing:** `110, 80, 70, 80, 110, 80` ms — slight longer hold on flat faces so the coin stays readable.

### Potion Slosh & Bubbles (`4–6f`, `140–180ms`)
- Keep the glass flask silhouette and white wall highlight arc **locked still**.
- Rise `1–2` tiny `1px` lighter bubbles from base to meniscus; ripple the horizontal meniscus `1px` on one frame as each bubble pops.

### Torch / Campfire (`4–6f`, `80–110ms`)
- Keep wooden handle/stones locked. Animate the **top two-thirds** of the flame as an **S-shaped vertical wave** swaying left-to-right.
- Pinch off `1–2` rising `1px` ember sparks (`orange → dark red → vanish`) traveling upward on an S-arc.
- Flicker the nearby torch collar/wood highlight `±1` palette step on alternate frames to cast living warm light.

### Treasure Chest Opening (`5f`)
1. **Closed anticipation (`1f`, `90ms`):** Squash `1px` wider/shorter (or `1px` lid rattle).
2. **Fast lid arc (`2f`, `60ms` each):** Lid swings upward along a curved hinge arc; dark interior cavity appears.
3. **Overshoot + gleam (`1f`, `140ms`):** Lid tilts `1px` past open stop; bright golden/white sparkle erupts from inside.
4. **Open settle (`1f`, `220ms`):** Lid snaps cleanly onto resting hinge position.

### Pickup Collection Burst (`4–5f`, `50–70ms`, `loop = 1` or demo loop)
- Radial feedback reads fast: `1f` bright white cross/flash → `2f` expanding broken sparkle ring (`1px` corner dots separating outward) → `1–2f` shrinking diagonal diamond flecks fading away.
- Reuse one shared burst silhouette across item types by swapping palette colors (red = HP, gold = coin, cyan = mana/power-up).
