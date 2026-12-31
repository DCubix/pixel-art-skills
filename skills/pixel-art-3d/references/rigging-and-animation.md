# Rigging & Segmented-Joint Animation

Guidelines for clean hierarchical bone rigs and crisp low-poly pixel-art motion.

## 1. Why Segmented Rigid Joints Beat Linear Skinning for Pixel Art
- Linear blend skinning stretches quad texels diagonally at elbows and knees, turning sharp pixel grids blurry and warped.
- **Segmented rigid hierarchy** (used across *Mega Man Legends*, *Pineapple Smash Crew*, *Crow Country*, and Blockbench) keeps every limb crisp at 100% texel fidelity, exports cleanly to every engine via node transforms (no skin weights required!), and allows exaggerated snappy poses.
- Overlap joint caps `1–2u` inside the parent socket (`shoulder`, `hip`, `neck`, `elbow`, `ankle`) so extreme bends never expose gaps.

## 2. Bone Hierarchy Blueprint
Always author a `root` node at `[0, 0, 0]`:
- **Biped / Trooper:** `root` → `pelvis` (`[0, 10, 0]`) → `{torso, leg_l, leg_r}`; `torso` → `{head, arm_l, arm_r, backpack}`; `arm_l` → `forearm_l` (optional).
- **Hard-Surface Mech:** `root` → `pelvis` → `{torso, leg_l, leg_r}`; `torso` → `{head, arm_l, arm_r, cannon_mount}`; `cannon_mount` → `cannon_barrel`.
- **Tree:** `root` → `trunk` → `{canopy_top, branch_l, branch_r}` (stagger canopy/branch rotation phases so the whole tree doesn't sway like a rigid lollipop!).

## 3. Unified Rest-Space Authoring & Pivots
- All primitive coordinates (`from`/`to`, `base`/`top`, `rings`, `center`) in `.p3d.json` live in **unified model rest space** — no manual pivot subtraction required.
- `pivot` defines the exact rotation center in rest space. During compilation, `local_translation(N) = pivot(N) - pivot(parent)` and vertex coordinates shift to `v_rest - pivot(N)`.

## 4. Classic Loop Timing Recipes
Use `"interpolation": "smooth"` for organic cycles (subdivided automatically with smoothstep into universal glTF `LINEAR` tracks) and `"step"` for snappy retro stop-motion pops. Always repeat the `t = 0` keyframe at `t = duration` for seamless loops!

| Clip | Duration | Key Moves |
| --- | --- | --- |
| **`idle`** | `1.6–2.4s` | Torso bob `dy = 0 → +0.5 → 0`; subtle head nod `rx: 0 → 3° → 0`; arms counter-flare `rz: ±2–4°`. |
| **`walk`** | `0.8–1.0s` | Opposite legs `rx: +26° ↔ -26°`; arms counter-swing `±20°`; torso `dy` double-beat (`+0.7u` on pass, `0` on contact) + yaw `±6°`. |
| **`attack`** | `0.6–0.9s` | 3-beat anticipation (`-35°`), snap strike (`+60°`, fast segment!), hold & ease recovery (`0°`). |
| **`scan` (mech)** | `2.8–3.2s` | Head monitor yaw `-22° → +22°`; shoulder cannon pitches slightly & lags `0.2s` behind head! |
| **`wind_sway`** | `2.8–3.6s` | Trunk `rz: ±1.5°`; canopy/branches phase-shifted `rz/rx: ±4–6°` for breezy layered motion. |

## 5. Quaternion Continuity
- Euler degrees convert using extrinsic XYZ (`q = qz * qy * qx`) and align consecutive quaternion signs (`dot(q_prev, q_curr) >= 0`) so glTF/Godot/Unity/Three.js **always** interpolate along the shortest arc without 360° flips.
