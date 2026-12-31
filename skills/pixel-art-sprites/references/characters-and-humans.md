# Characters & Humans

Actionable drawing, proportion, silhouette, perspective, and animation rules for humanoid pixel art sprites (synthesized from `the-pixel.art`, SLYNYRD Pixelblogs 8/9/17/22/25/50/55/56, and classic low-res game craft).

## 1. Canvas-to-Proportion Table

| Canvas | Style / Head Ratio | Typical Height Used | Head Size | Face / Eye Budget | Best For |
| --- | --- | --- | --- | --- | --- |
| `16×16` | Chibi / super-deformed (`1.5–2` heads) | `13–15px` | `7–9px` | `1×1` or `1×2` dark dots; no nose/mouth | Classic JRPGs, compact top-down heroes |
| `24×24` | Expressive chibi (`2–2.5` heads) | `18–22px` | `8–10px` | `1×2` eyes + optional 1px sclera or brow | Indie RPGs, tight platformers |
| `32×32` | Stylized hero (`3–4` heads) | `24–28px` | `7–9px` | `1×2` / `2×2` eyes, brows, hair silhouette | Action platformers, tactics, top-down |
| `48×48` | Athletic / anime (`4.5–6` heads) | `38–44px` | `7–9px` | Eyelids, mouth/chin shadow, ear, nose dot | Metroidvanias, brawler/fighter sprites |
| `64×64` | Heroic / realistic (`6–7.5` heads) | `52–60px` | `8–10px` | Full expression, jawline, lip/nose planes | Fighting games, detailed bosses, portraits |

- Reserve **transparent padding** (`5–7px` top/sides on `32×32`, proportionally more for weapon swings) so jumps, leans, capes, and smears never clip the canvas edge.
- Anchor standing feet to one consistent ground row across every frame and direction.

## 2. Silhouette, Color Separation & Depth

- **One iconic focal detail:** Build the design around a single unmistakable silhouette hook (wide hat, flowing scarf, visor, horn, ponytail, cape cowl, signature weapon). Avoid cluttering `16–32px` sprites with 4 competing accessories.
- **Readability checks:** Fill the sprite solid black to verify pose clarity; flip horizontally to expose lopsided heads, leaning spines, or stiff arms.
- **Flat color separation first:** Block head, hair, torso, belt/hips, near arm, far arm, near leg, far leg, and weapon in distinct flat colors before adding any shading. Keep **2–3 shades per material**.
- **Far-limb darkening:** Shift the back arm and back leg **1–2 value steps darker (and slightly cooler)** than the near limbs so crossing limbs stay readable instead of merging into a blob.
- **Contrast hierarchy:** Do not cram all light/dark contrast noisily into the torso while limbs blend into flat midtones. Keep hair and outfit brightness from fighting with weapon slash smears (e.g., avoid blinding white-blonde hair overlapping a white steel arc).
- **Sel-out on lit side:** Lighten outline segments facing the key light by one dark hue-shifted shade to soften hair/skin/cloth edges without losing contrast.

## 3. Perspectives & Multi-Direction Sheets

| View | Layout & Notes |
| --- | --- |
| **Side-view** | Pure profile or slight 3/4 chest twist toward viewer so both shoulders/arms and facial direction read cleanly. Keep near eye visible; tuck far eye only when needed. |
| **3/4 Top-down (4-dir / 8-dir)** | Show top of head + shoulders + partial front torso/face simultaneously. Block **all directions in flat dummy colors first**, arrange them synced side-by-side to lock height/width/step phase, then add asymmetric hair, shield, and weapon last. |
| **Mirroring rule** | Left/Right may be mirrored during blocking, **never** keep lighting inverted on final shaded art—and author unique frames when asymmetric gear (sword right, shield left) matters. |

## 4. Action Animation Recipes

### Idle / Breathing (`4f`)
- **Timing:** `250, 150, 250, 150` ms (uneven hold on rest beats).
- **Motion:** Shift upper torso/arms down `1px` on frames 2–3 (or use **sub-pixel value tweening** on chest highlights/shadows at `16–24px`). Keep feet planted.
- **Secondary:** Drop hair/scarf/cape tip `1px` **one frame after** the torso moves (1-frame lag).

### Walk Cycle (`4f` / `6f` / `8f`)
Core 4 poses (*repeat mirrored L/R for 8f*):
1. **Contact:** Front heel lands forward, back toe pushes off; legs widest apart, opposite arms extended.
2. **Down / Recoil:** Body drops `1–2px` lower, weight absorbs onto bent front knee, trailing leg lifts.
3. **Passing:** Moving leg passes straight underneath torso, knees close together, arms neutral at sides; torso returns to neutral height.
4. **Up / High Point:** Body rises `1px` above neutral as planted leg pushes off toe; opposite leg swings forward.

- **Build order:** Legs → opposite-phase arms → head → `1–2px` vertical body bob → hair/scarf lag.
- **Pin the planted foot:** Move the grounded foot backward by the **same pixel increment** each frame (matching locomotion speed) so the character never looks like they are skating.
- **Frame economy:**
  - `8f` @ `90–110ms`: smooth full cycle (Contact, Down, Passing, Up ×2).
  - `6f` @ `100–120ms`: drop *Recoil* for crisp snappy energy.
  - `4f` @ `140–160ms`: drop *Recoil* & *High Point* (Contact, Passing ×2) — ideal for `16×16`.

### Run Cycle (`3f` / `4f` / `6f` / `8f`)
- Lean torso forward, swing fists higher (almost punching up at apex), and include an airborne stride pose.
- **3-frame Mega Man economy** (`4`-slot loop: `Stride A → Pass → Stride B → Pass` reusing the neutral tucked pass frame) packs huge kinetic energy at low cost.
- **Reference speeds (keep energy constant as frames drop):** `8f` @ `80ms` | `6f` @ `90–110ms` *(gallop sweet spot)* | `4f` @ `140–160ms`.

### Jump / Fall / Land (`5–6f`)
1. **Crouch anticipation (`1f`, `60–80ms`):** Squash torso `1–2px` wide/short, arms pull back, shadow widens/darkens.
2. **Launch (`1f`, `70ms`):** Stretch vertically, arms/legs extend down/away, ground shadow shrinks.
3. **Apex (`1f`, `120–140ms`):** Tucked, calm near-zero velocity; hold longest to sell hang time.
4. **Fall (`1f`, `80–100ms`):** Limbs stretch slightly downward; hair/cape/scarf trail **upward**.
5. **Land squash (`1–2f`, `80–120ms`):** Deep crouch absorbing impact, shadow snaps wide/dark, then recover upright.

### Melee Attacks (`6f` Weapon-Weight Timing)
Structure every melee strike into 4–5 clear phases:
1. **Wind-up / Anticipation (`1f`):** Draw weapon back clearly away from target. **NO smear effects!**
2. **Strike + Smear (`2–3f`, `50ms` each):** Fastest leap across the arc; wrap blade/fist path in a crisp `1–2` shade crescent smear trail covering the gameplay hitbox (e.g., `90°` overhead-to-front sweep).
3. **Follow-through / Hit-hold (`1f`):** Full extension (`+1px` deeper than smear end), **NO smear**. Hold longer to convey weight/commitment.
4. **Rebound *(heavy weapons only, `1f`, `50ms`)*:** Subtle `1px` bounce after ground slam.
5. **Recovery (`1f`):** Return toward stance with slight pendulum overshoot. **NO smear effects!**

| Weapon Weight | Frame Timing (ms) — 6f | Feel & Notes |
| --- | --- | --- |
| **Short sword / dagger** | `100, 50, 50, 50, 100, 50` | Crisp, balanced arc across body |
| **Spear / thrust** | `200, 50, 50, 50, 150, 50` | Longer commitment & linear reach smear |
| **Heavy hammer / greatsword** | `250, 50, 50, 50, 300, 100` | Heavy hold, overshoot & optional 1f rebound/shake |

- **Gameplay rule:** Player attacks trim anticipation (`50–80ms`) for snappy input responsiveness; enemy attacks hold anticipation (`200–350ms`) as a fair player telegraph.

### Hurt & Death
- **Hurt (`2–3f`):** `1f` bright white/cream hit-flash silhouette (`50–70ms`) → `1–2f` leaned recoil with arms flung up (`90–120ms`).
- **Death (`4–6f`):** Recoil (`80ms`) → collapse fall (`70–90ms`) → flat ground bounce (`1px` rebound) or fading sparkle/smoke dissolve.
