# Foliage, Trees & Low-Poly Environment Craft

Workflow for building organic low-poly trees (such as birch, oak, and pine), shrubs, grass tufts, rocks, and props using pixel-art alpha-cutout cards.

## 1. Multi-Segment Tapered Trunks & Branches (`tube`)
- Avoid rigid straight cylinders for trees: use **`tube`** with `4–6` sides (`5` is a crisp sweet spot for low-poly trunks!) and `4–6` gently curving rings narrowing toward the crown.
- Anchor the bottom ring slightly flared (`radius` +20–35%) directly at **`y = 0`** for a rooted silhouette.
- Add `2–4` forked secondary branches starting *inside* the upper trunk radius (`parent: "trunk"` or dedicated swaying branch nodes) so zero seams or floating sticks show.
- **Birch bark recipe:** Bright off-white/cool-gray base (`#e2e4df`), cool shadow side (`#bcc1be`), sparse broken horizontal lenticel dashes (`pattern: "bark"`, dark slate `#3b4046`, 2–4px wide). Avoid zebra-striping every row!

## 2. Alpha-Cutout Leaf Cards (`card`, `cross_card`, `foliage_cluster`)
- Classic low-poly trees look fluffy and crisp when built from **layered pixel-art leaf cluster cards** instead of solid blocky blobs:
  - Author `2` varied `12×12` or `16×16` pixel-art foliage cluster grids in `textures` (`alpha_mask: true`), with rounded scalloped sub-clusters, irregular leafy edges (`.` transparency carving crisp notches), `3` hue-shifted greens (cool dark interior shadow, vibrant midtone leaf, bright warm/mint tip highlight), and subtle negative-space gaps so light reads through the canopy!
  - Use **`foliage_cluster`** with `bend: 1.0–1.8` (creates a slight V-fold quad so cards never vanish edge-on!), `double_sided: true`, and `no_outline: true`.
  - Keep `alphaMode: "MASK"` + `alphaCutoff: 0.5` (handled automatically for glTF `.glb` and OpenGL/WebGL shaders — never use soft alpha blending for dense canopies, which breaks depth sorting!).

## 3. Spherized Canopy Normals
- Default flat card normals make adjacent tree leaves flicker harshly between black and bright white as you orbit.
- `foliage_cluster` sets `normal_mode: "spherize"` by default: each leaf vertex normal blends outward from the canopy center toward `+Y` (`lerp(normalize(v - center), (0, 1, 0), 0.35)`). Every card now lights smoothly as part of one cohesive sunlit tree crown!
- For ground grass tufts (`cross_card`, `planes: 2` or `3`), `normal_mode: "up"` blends cleanly with terrain shading.

## 4. RGB-Under-Alpha-0 Bleed (Anti-Dark-Halo)
- When game engines generate mipmaps for alpha-cutout textures, transparent pixels `(0, 0, 0, 0)` bleed black fringes onto leaf silhouettes.
- `p3d_core.py` automatically preserves `alpha = 0` strictly inside cutout islands while filling their RGB channels with averaged neighboring leaf colors — keeping silhouettes 100% crisp and bright at every distance.

## 5. Rocks, Props & Modular Trim Pieces
- **Low-poly rocks:** `taper_box` or small faceted `mesh` (`16–40` tris) with cool shadowed underside and `1px` bright top catch edges.
- **Grass & ferns:** `cross_card` (`planes: 2` for tall blades, `3` for lush bushes) anchored cleanly at `y = 0`.
- **Modular walls/floors:** Import seamless `.pxt` textures directly via `"textures": {"wall": {"pxt": "textures/stone.pxt", "tile": true}}` to reuse assets from `/pixel-art-textures` seamlessly!
