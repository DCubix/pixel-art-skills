# Environments & Tilesets

Depth hierarchy, seamless tiling, autotile layouts, projections, biome/architecture recipes, and animated tile timing (synthesized from SLYNYRD Pixelblogs 2/10/20/21/28/43/44, *Pixel Art for Game Developers* Ch. 10, and autotiling standards).

## 1. Visual Depth & Readability Hierarchy (4 Tiers)

Never give background rocks the same contrast and black outlines as the playable hero. Separate scenes cleanly into 4 value/contrast tiers:

| Tier | Role | Contrast & Saturation | Outlines |
| --- | --- | --- | --- |
| **1. Foreground Actors** | Player, enemies, pickups, interactive props | Highest contrast, focal saturation | Crisp dark/sel-out outlines |
| **2. Playable Terrain** | Solid floors, ledges, walls you collide with | Medium–high contrast; crisp `1–2px` **bright top walkable bevel** + dark under-lip shadow | Selective dark top/side edges |
| **3. Midground / Supports** | Background beams, pillars, fences, back walls you walk *in front of* | Lower contrast, shifted `1` step darker or closer to ambient tone | Soft low-contrast or none |
| **4. Far Background / Parallax** | Distant hills, sky, far clouds, fog silhouettes | Lowest contrast, desaturated **atmospheric perspective** shifted toward sky/fog hue | None; passive color-bleed allowed |

## 2. Seamless Tile Craft (`16×16` & `32×32`)

- **Homogeneous weight:** Base repeating tiles must have **zero loud focal elements** (no standout flower, bright crack, or giant boulder inside the base tile) or the grid will visually scream when tiled.
- **Edge-wrapping clusters:** Wrap key tufts, pebbles, plank breaks, or crack clusters across `left ↔ right` and `top ↔ bottom` edges to hide tile seams. Always test visually in a `2×2` or `3×3` tiled repeat.
- **Cluster discipline:** Repeat 2–3 recognizable shape clusters for unity. **Do not touch key clusters edge-to-edge** (they clump into noisy blobs); touching corner-to-corner is acceptable.
- **Negative space & contrast pairing:** Never place a busy high-detail texture right next to another busy texture. Balance textured pockets with calm flat midtone breathing room.
- **Variation tiles:** Build 1 calm base tile + **1–2 subtle variants** (small grass blades, pebbles, tiny flowers, cracked stone) to break grid repetition cleanly.
- **Symmetric light shortcut:** With straight overhead/ambiguous light, mirror tiles horizontally/vertically to halve drawing work. Do **not** mirror tiles shaded with directional top-left light unless you re-light them.

## 3. Autotile Systems & When to Pick Each

| Layout | Neighbors Checked | Tile Count | Best Used For |
| --- | --- | --- | --- |
| **9-slice (`3×3`)** | Cardinal mask (simple rect) | `9` | Standalone platforms, rectangular rooms, stone blocks, UI frames |
| **Wang-16** | `4` **corners** (`NW, NE, SE, SW`) | `16` | Soft ground blends (grass ↔ dirt ↔ sand ↔ snow); cheap to draw, smooth rounded corners (no `1`-tile thin strips) |
| **Blob-47** | `8` neighbors (`N, E, S, W` + valid diagonals) | `47` | Cliffs, walls, rivers, caves, `1`-tile-wide paths where inner corners and thin caps matter |

- **Quarter-tile authoring trick (Blob-47 / RPG Maker A2):** Split every tile into `4` quadrants (`8×8` inside `16×16`). Almost all 47 tiles assemble cleanly from just **4–5 hand-drawn quarter templates**: *outer corner, inner corner, horizontal edge, vertical edge, center fill*.

## 4. Camera Projections

- **Side-view platformer:**
  - Block silhouette + walkable grass/stone **top cap** + recessed body face first, then refine rough clusters, then add highlights.
  - Add **foreground overlap blades/tufts** slightly overlapping the character's feet to seat actors inside the ground.
  - Support floating platforms with background pillars/chains/beams (Tier 3 lower contrast) for logical visual grounding.
- **3/4 Top-down RPG:**
  - Show both the **top cap plane** and a **front vertical wall face** (`1–2` tiles tall) so heights read instantly.
  - Ground trees, rocks, and buildings with soft bottom drop shadows cast consistently away from the light source.
- **2:1 Isometric:**
  - Build diamond footprints (`32×16` or `64×32`) using repeating **`2px horizontal, 1px vertical`** dimetric step lines for crisp jag-free edges.

## 5. Terrain, Foliage & Architecture Recipes

- **Grass:** Calm low-contrast midtone turf + sparse curved tuft clusters + hanging fringe along cliff edges over dirt.
- **Brick & stone walls:** Group small clusters of solid bricks surrounded by open mortar/plaster negative space. **Never outline every single brick**—that creates exhausting grid noise.
- **Rocks & cliffs:** Share dark shadow hues with neighboring dirt/ground tones so objects integrate naturally. Block chunky angular lit top planes separated by sharp vertical dark fissures.
- **Modular trees:**
  - Compose canopies from overlapping **leaf-bundle arches** (bright sunlit crown bundles, midtone center mass, deep shadowed under-bundles showing slight trunk peeks).
  - Draw trunks/branches **top-to-bottom**, thickening smoothly into flared ground roots.
  - Use **symmetrical** silhouettes for repeatable forest clusters; **asymmetrical** silhouettes for landmark hero trees.
- **Clouds:** Overlapping puffy top arches, flatter shadowed undersides, gentle internal spiral/C-curl clusters; low contrast against sky so foreground sprites pop cleanly.

## 6. Animated Environment Tiles

- **Water (`4–6f`, `140–200ms`):** Calm low-contrast base so sprites read over it. Use gently scrolling horizontal shimmer bands (`1–2` steps lighter) or subtle staggered 4-point sparkles (`1px` → cross → `1px`). For rivers, pulse short directional flow dashes downstream.
- **Waterfalls (`4–6f`, `90–120ms`):** Three distinct zones: (1) bright foaming **mouth/crest** curling over the lip, (2) vertically scrolling **sagging & darkening flow bands** streaking downward, and (3) synced bubbling **splash foam** bouncing along the pool base.
- **Lava / acid / ooze (`6f`, `160–220ms`):** Slow drifting cooled-crust islands over glowing inverted-lit magma veins + small swelling/popping bubble rings.
- **Wind-swaying grass / canopy (`4f`):** Uneven gentle rhythm (`220, 140, 220, 140` ms). Keep roots/trunk base **locked motionless**; sway only top tips/crown clusters `1px` side-to-side (with optional `1f` lag on highest tip).
