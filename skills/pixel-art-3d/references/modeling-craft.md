# Low-Poly Pixel-Art 3D Modeling Craft

Synthesized principles from Blockbench, *picoCAD*, *Crocotile 3D*, *Mega Man Legends*, *Pineapple Smash Crew*, *Signalis*, *Valheim*, *Crow Country*, and Abel Oroz's low-fi workflow.

## 1. Silhouette-First Economy
- At low polygon counts, **sharp angular planes read far better than soft approximations**. Avoid wasting triangles trying to round tiny curves—use bold `taper_box`, `wedge`, and `4–8`-sided `prism` hulls.
- Check the **Back 3/4** and **Side** views in `_qa.png`: strong characters, mechs, and props stay instantly recognizable in solid silhouette from every orbit angle (add iconic secondary mass: backpack, pauldron, antenna, brim, asymmetrical cannon).
- Never model micro-details (individual rivets, thin cloth folds, bark flakes) in geometry when `1–2` crisp texels communicate them cleanly.

## 2. Typical Triangle Budgets
| Asset Class | Classic DS / *picoCAD* | Stylized Indie (*Signalis* / *Valheim*) |
| --- | --- | --- |
| Small prop / weapon / pickup | `24–120` tris | `80–300` tris |
| Crate / barrel / furniture | `24–96` tris | `64–220` tris |
| Tree / shrub / foliage card prop | `80–260` tris | `180–600` tris |
| Articulated character / mech | `150–500` tris | `400–1,200` tris |
| Modular building / vehicle | `150–600` tris | `400–1,500` tris |

## 3. Texel Density & Pixel Snapping (`16 px/m`)
- Default `texel_density = 16` px/m matches Blockbench's 1:1 grid (`1` model unit = `1` texel on world-aligned faces). For grittier PS1/Valheim environments, `32–64` px/m is common.
- **Internal coherence beats raw resolution:** mismatching a high-res face next to blurry chunky boots breaks immersion immediately. Keep `TD` outliers near `0` in `_qa.png`.
- **Pixel-grid alignment:** Align UV islands horizontally and vertically (`box`, `taper_box`, `prism`, `tube`) so straight seams never staircase diagonally across texels.

## 4. UV Sharing, Mirroring & Edge Padding
- Mirror symmetric parts (`"mirror_x": true`) to cut atlas usage nearly in half while keeping crisp detail. `p3d_core.py` reverses vertex winding automatically on X-mirror so normals remain outward.
- Reuse repeated part islands with `"uv_ref"` (e.g., identical belt pouches, wheels, rivets, bolts, leaves).
- **Padding & bleed are mandatory:** Leave `padding = 2` gutters between islands and `bleed = 1`–`2`. Opaque islands dilate exact neighbor palette colors outward (no off-palette blending). Alpha-cutout foliage islands preserve `alpha = 0` strictly while filling hidden RGB underneath `alpha = 0` with neighbor leaf color to kill dark mipmap halos.

## 5. Faceted Shading vs Smooth Outline Normals
- **Lighting normals:** Keep hard edges flat on architectural/mech/chunky armor planes so real-time light snaps clearly across facets instead of looking blobby. For tree canopies, switch to **spherized normals** (`normal_mode: "spherize"`) so flat leaf cards shade together like a lush rounded volume.
- **Albedo value compression (Abel Oroz rule):** When `style = "shaded"`, avoid painting pure black `#000000` shadows or pure white flats across big faces—dim environments crush darks to black blobs, and bright lights clip whites. Leave extreme values for engine lights, `emissive_keys`, and `1px` specular bevel catches.
- **Crack-free inverted-hull outlines (*Pineapple Smash Crew*):** Naive inverted-hull outlines split apart at hard cube corners because each face has a different normal. `p3d_core.py` welds vertices by rest position and averages adjacent face normals (area-weighted) into `outline_normals` so the extruded back-face shell stays 100% sealed around chunky characters and props while crisp lighting normals stay intact.
