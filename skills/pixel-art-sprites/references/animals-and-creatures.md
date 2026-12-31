# Animals & Creatures

Anatomy silhouettes, organic cluster texturing, and locomotion animation recipes for quadrupeds, birds, aquatic/serpentine creatures, and slimes (synthesized from SLYNYRD Pixelblog 25 and classic sprite animation craft).

## 1. Species Archetype Silhouettes

| Archetype | Defining Silhouette Cues | Proportions & Posture Notes |
| --- | --- | --- |
| **Felines** (cat, fox, panther) | Compact triangular ears, supple arched/dipped spine, tucked waist, padded digitigrade paws, long S-curve tail | Sleek low horizontal mass; shoulders slightly lower than flexible hindquarters; tail counter-balances turns |
| **Canines** (dog, wolf) | Deeper barrel chest, longer boxy muzzle, stiffer back, pricked or floppy ears, bushy tapered tail | Front chest drops lower than tucked belly; clear jaw/nose step in profile |
| **Hoofed** (horse, deer, boar) | Slender lower legs with crisp angular ankle/hock breaks, compact dark hooves, long neck-head lever | Keep lower legs thin (`1–2px` on `32px` sprites) so joints read sharply against a bulky torso |
| **Birds & winged** | Teardrop torso, sharp beak, fanned tail feathers, **explicitly hinged wings** | Never draw boneless rubbery crescent wings—always place a shoulder → wrist/elbow hinge → primary feathers |
| **Aquatic / serpentine** (fish, snake, eel, dragon) | Streamlined leading head, tapering body ribbon, trailing caudal/pectoral fins | Keep head relatively stable while a traveling sine wave flows backward to the tail tip |
| **Slimes & amorphous** | Soft rounded dome, sticky flat ground contact base, glossy highlight arc, optional floating inner core/eyes | Inner bubbles/core lag `1f` behind outer shell squash/stretch |

- **Far-limb darkening:** Always darken the far-side front leg and far-side hind leg by **1–2 value steps (and slightly cooler)** so crossing pairs stay crisp instead of forming a muddy X-blob.
- **Silhouette headroom:** Leave extra horizontal/vertical padding for long tails, leaping paws, and full wingbeats.

## 2. Organic Texture Clusters (Zero Single-Pixel Noise)

- **Fur:** Build directional **serrated tuft clusters** along cheek ruffs, chest mane, shoulders, and tail underside aligned with airflow/gravity. Leave calm midtone planes across flanks instead of speckling single pixels.
- **Feathers:** Layer overlapping rounded **scallop/arch clusters** that lengthen and narrow outward toward wingtips and tail feathers. Break edges cleanly along the trailing wing contour.
- **Scales / carapace:** Suggest scales sparingly with **staggered diagonal crescent/diamond clusters** only along midtone-to-shadow transitions—never cover the entire silhouette in a noisy checkerboard grid.
- **Soft underbellies / markings:** Use clean, curved counter-shaded belly planes (1 step lighter/warmer) to reinforce cylindrical ribcage volume.

## 3. Locomotion & Idle Recipes

### Quadruped 4-Beat Lateral Walk (`6–8f`, `90–120ms`)
Treat a quadruped as **two separate biped leg pairs** connected by a torso:
- **Footfall order:** `RR → RF → LR → LF` (Right-Rear → Right-Front → Left-Rear → Left-Front; each hind foot steps ~1 phase behind the opposite front foot).
- **Match stride travel distances:** Front and rear planted feet must slide backward at the **exact same pixel speed** per frame. Mismatched stride lengths make the torso stretch and compress like an accordion.
- **Joint shapes sell weight:**
  - *Front leg bearing weight:* nearly straight vertical column.
  - *Front leg lifting forward:* wrist bends cleanly forward before extending toe-out.
  - *Hind leg:* Z-shaped digitigrade angle; extends long backward on push-off, tucks compactly under belly on pass.
- **Counter-undulating body bob:** Front shoulders and rear pelvis bob `1px` **out of phase** (front dips as front leg absorbs weight; rear dips as rear leg absorbs weight).
- **Head & tail:** Head nods subtly opposite the front shoulders; tail trails smoothly with a `1f` tip lag.

### Quadruped Trot (`4–6f`, `75–100ms`)
- Economical diagonal gait ideal at `16–32px`: pair **`LF + RR`** together, alternating with **`RF + LR`**.
- Keep spine relatively level with a crisp `1px` upward bounce during the brief mid-trot transition frames.

### Quadruped Bounding Gallop / Run (`4–6f`, `60–90ms`)
Front pair and hind pair work nearly in parallel (optional `1f` stagger for organic looseness):
1. **Tucked gather (`1f`, `60–70ms`):** Spine arches upward; front paws and hind paws pull close underneath the belly.
2. **Drive / launch (`1f`, `60ms`):** Hind legs kick powerfully backward; front legs shoot forward.
3. **Full suspension (`1f`, `70–90ms`):** Body stretches longest horizontally off the ground; spine flattens/dips slightly; ears pin back; ground shadow shrinks and lightens.
4. **Front strike / recoil (`1f`, `60ms`):** Front paws catch weight and pull under as hind legs swing forward to restart the gather.

### Bird Flight / Wingbeat (`4–6f`, `70–110ms`)
1. **Block a hinged wireframe first:** Shoulder joint → elbow/wrist → wingtip. Plot **Up-stroke extreme**, **Down-stroke extreme**, and **1 fast down-stroke smear** before filling feathers.
2. **Opposite body bob (critical!):** Wings push air down → torso **rises `1–2px`** on down-stroke; wings recover upward → torso **drops `1–2px`** on up-stroke.
3. **Polish pass:** Thicken wing leading edge, add splayed primary feathers at down-stroke peak, lag tail feathers `1f` behind torso bob.
- **Small bird hover (`4f`):** `70, 50, 70, 50` ms rapid cycle. **Large raptor glide/flap:** Hold outstretched glide frames (`140–220ms`) with brisk snap flaps (`60–80ms`).

### Fish Swim & Snake Slither (`4–6f`, `90–120ms`)
- Keep the head pointed straight forward (tiny `±0–1px` yaw only).
- Push a **sinusoidal bend backward `1–2px` per frame** down the spine segments (`mid → rear → tail tip`), preserving total body length so the creature never shrinks or stretches.
- Trail dorsal/pectoral fins `1f` behind body sway; add `1–2` rising pixel bubbles only sparingly on aquatic idles.

### Slime Bounce (`6–8f`)
- **Timing:** `240, 120, 80, 70, 130, 70, 100, 120` ms.
- Wide flat puddle anticipation (base pinned to ground row, width `+2–4px`, height `-2–3px`) → tall narrow teardrop launch → rounder suspended apex (`hold 130ms`) → stretched fall → sticky wide impact squash → settle. Lag inner specular/eyes `1f` behind shell height changes.

### Animal Idles
- **Breathing:** Sub-pixel flank/ribcage highlight expansion (`260, 160, 260, 160` ms).
- **Tail wag / swish:** `4–6f` pendulum sweep (`80–120ms`), tip lags `1f` behind tail base and curls slightly at reversal extremes.
- **Blink / ear flick:** Long calm rest hold (`450–900ms`) followed by `2` crisp `70ms` flick/blink frames so the idle feels alive instead of manic.
