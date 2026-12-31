# `.p3d.json` Format Specification & Game Engine Import Guide

## 1. Top-Level Schema
```json
{
  "meta": {
    "name": "my_model",
    "texel_density": 16,
    "style": "shaded",
    "outline": { "enabled": true, "color": "#140c1c", "width": 0.45 },
    "palette": "db16",
    "palette_overrides": { "G": "#4dff88" },
    "emissive_keys": ["G"],
    "atlas": { "width": "auto", "height": "auto", "padding": 2, "bleed": 1 }
  },
  "textures": {
    "face": { "width": 6, "height": 6, "grid": ["...", "..."], "alpha_mask": false, "tile": false },
    "brick": { "pxt": "textures/stone.pxt", "tile": true }
  },
  "nodes": [
    { "id": "root", "parent": null, "pivot": [0, 0, 0], "rotation": [0, 0, 0], "parts": [] }
  ],
  "animations": [
    {
      "name": "idle", "duration": 2.0, "loop": true, "interpolation": "smooth",
      "tracks": { "torso": { "position": [[0, [0,0,0]], [1, [0,0.5,0]], [2, [0,0,0]]] } }
    }
  ]
}
```
- **Coordinate system:** Right-handed Y-up (`+X` viewer-right, `+Y` up, ground `y = 0`, front `+Z`).
- **`meta.style`:** `"shaded"` (hemisphere ambient + key directional + rim), `"unlit"` (`KHR_materials_unlit` in `.glb`), or `"toon"` (2-band stepped cel lighting).

## 2. The 7 Primitives (in `nodes[].parts`)
Common optional flags: `id`, `tex`, `face_tex` (map face name→tex), `paint`, `face_paint`, `uv_ref` (string part id or dict), `uv_flip_x`, `mirror_x`, `cull_faces` (`["bottom"]`), `alpha_mask`, `double_sided`, `no_outline`, `rotation` (`[rx,ry,rz]`), `origin` (`[ox,oy,oz]`).

1. **`box`**: `from`, `to`, optional `inflate`. Faces: `front`, `back`, `right`, `left`, `top`, `bottom`.
2. **`taper_box`**: `from`, `to`, `top_scale: [sx,sz]`, `bottom_scale: [sx,sz]`, `top_offset: [dx,dz]`, `bottom_offset: [dx,dz]`.
3. **`wedge`**: `from`, `to`, `slope: "+z"|"-z"|"+x"|"-x"`. Faces: `slope`, vertical cap, `bottom`, `left`/`right` or `front`/`back`.
4. **`prism`**: `base`, `top`, `r_bottom`, `r_top`, `sides` (default 6), `cap_bottom`, `cap_top`, `twist_deg`.
5. **`tube`**: `rings: [{"pos":[x,y,z],"radius":r,"rx":opt,"rz":opt}]`, `sides` (default 5), `cap_start`, `cap_end`. Uses parallel-transport frames.
6. **`card` / `cross_card` / `foliage_cluster`**:
   - `card`: `pos`, `size: [w,h]`, `rotation`, `bend`.
   - `cross_card`: `pos`, `size: [w,h]`, `planes` (2–4), `rotation`, `bend`.
   - `foliage_cluster`: `center`, `radius: [rx,ry,rz]`, `count`, `card_size: [w,h]`, `seed`, `bend`, `tex_choices`, `normal_mode` (`"spherize"|"up"|"flat"`).
7. **`mesh`**: `vertices: [[x,y,z],...]`, `faces: [[i0,i1,i2,...],...]`, optional `uvs`.

## 3. Procedural Pixel Painter (`paint`)
Fields: `fill`, `pattern` (`solid|panel|ribs|bark|planks|bricks|checker_dither`), `edge_hi`, `edge_lo`, `ao_top`/`ao_top_rows`, `ao_bottom`/`ao_bottom_rows`, `seam`, `alt`, `mark`, `shade`, `step`, `axis`, `ops`:
- `["px", x, y, key]`
- `["hline", x0, x1, y, key]`
- `["vline", x, y0, y1, key]`
- `["rect", x0, y0, x1, y1, key]`
- `["box_outline", x0, y0, x1, y1, key]`
- `["grid", ox, oy, ["row0", "row1", ...]]`

## 4. Game Engine Import Checklist

| Engine | Texture Import | Foliage Cutout | Outlines & Emissives |
| --- | --- | --- | --- |
| **Godot 4** | `.glb` preserves `NEAREST` sampler (`9728`). In Material3D set Filter → `Nearest` (or `Nearest Mipmap` for distant trees). | `alphaMode: MASK` imports automatically as `Alpha Scissor` (`0.5`), Cull Mode → `Disabled` (`doubleSided`). | Baked outline primitive imports as separate unlit surface. Emissive texture works automatically when `Emission` is enabled. |
| **Unity (URP/Built-in)** | Select atlas PNG: **Filter Mode = Point (no filter)**, **Compression = None**, **Generate Mip Maps = Off** (or enable Alpha Is Transparency). | Switch material Surface Type → `Opaque` + **Alpha Clipping = On** (`0.5`), Render Face → `Both`. | Use **glTFast** package so `KHR_materials_unlit`, `emissiveTexture`, and `9728` samplers import faithfully. |
| **Unreal Engine 5** | Open Texture: **Filter = Nearest**, **Mip Gen Settings = NoMipmaps** (for crisp close-up pixel art), **Compression = UserInterface2D/VectorDisplacement** or Default. | Masked Blend Mode (`0.5`), `Two Sided = True`. | `glTF` Interchange imports hierarchy, node animations, unlit outline, and emissive texture directly. |
| **Blender / Blockbench** | Open `.bbmodel` directly in Blockbench (Desktop or `web.blockbench.net`), or import `.glb` / `.obj` into Blender (set Image Texture node to **Closest**). | In Blender Eevee/Cycles set Material Alpha Clip / `Math < 0.5` or `Alpha Mode: Clip`. | `.bbmodel` keeps editable cubes/meshes, bones, UV pixels, and keyframe animations intact! |
