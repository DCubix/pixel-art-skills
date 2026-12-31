# Modular SDF Characters and Isometric Tiles

Read this file when building:
- a character with 8 directions, many animations, modular parts, or layered animations mixed at runtime, or
- an isometric 2:1 tileset made from simple 3D shapes.

For a single sprite, icon, prop, or one-sided animation, stay with `.spr` grids.

## Bundled Files and Requirements

These tools require **Python 3.10+**, **Pillow**, and **NumPy**. The `.spr` scripts still work without NumPy.

| Path (under `$SKILL_DIR`) | Role |
|---|---|
| `scripts/sdf_core.py` | Generic 3D SDF renderer, camera, shading, outlines, stamps, two-bone IK, gait, mirroring |
| `scripts/iso_core.py` | Generic analytic isometric 2:1 renderer (`box`, `ball`, `cone`), `swap()`, carpet helper, tiling tests |
| `scripts/atlas_core.py` | Shelf packing, `pixel-atlas` v1 writer and validator, character runtime/mixer, previews, contact sheets, CLI |
| `assets/examples/dog/` | Complete dog character (`rig.py`, `clips.py`, `build.py`): 25 clips, 11 combos, 8 directions |
| `assets/examples/house/` | Complete house tileset (`build_house.py`): 111 tiles, floors, carpets, walls, furniture |
| `assets/godot/modular_sprite.gd` | Godot 4 `ModularSprite` node for any `character` JSON |
| `assets/godot/tileset_from_json.gd` | Godot 4 script that builds a `.tres` `TileSet` from any `tileset` JSON |
| `references/pixel-atlas-format.md` | Full `pixel-atlas` v1 JSON standard |

Do not add dependencies beyond Pillow and NumPy. Do not change the JSON standard without updating `references/pixel-atlas-format.md` and the Godot scripts (ask first before adding keys).

---

## Method 1: Modular SDF Character

The Python files are the source of truth. Do not generate `.spr` text grids for each frame.

### 1. Space and Camera

Use character space `(f, r, z)`: forward, the character's right, up. The ground is `z = 0`. One unit equals one pixel before the camera tilt. The camera is orthographic, 36 degrees above the horizon.

```python
# world position after turning the character: x to the right, y towards the viewer
screen_x = x
screen_y = y * sin(ELEV) - z * cos(ELEV)
depth    = y * cos(ELEV) + z * sin(ELEV)      # larger = closer to the camera
```

Direction angles: `E 0`, `SE 45`, `S 90`, `SW 135`, `W 180`, `NW -135`, `N -90`, `NE -45`. Render all 8 directions. Never mirror a finished sprite, because the light must stay at the top left.

### 2. Shapes

Each part is a list of ellipsoids (`ell`) and tapered round cones (`cap`), joined with smooth union (`k > 0`). `sdf_core.trace()` traces one orthographic ray per pixel through the pixel center on a `2W x 2W` window centered on the part pivot.

```python
# ellipsoid, with p in local coordinates
k0 = length(p / r); k1 = length(p / r**2); d = k0 * (k0 - 1) / k1
# smooth union
h = clip(.5 + .5 * (a - b) / k, 0, 1); d = a * (1 - h) + b * h - k * h * (1 - h)
```

### 3. Pixel Shading and Stamps

1. Take the normal from the distance function and compute `n dot light` with the light at the top left (`DEFAULT_LIGHT`).
2. Convert it to exactly 3 tones with fixed limits (`mid = 0.30`, `lo = 0.02`). Each material has a `(light, middle, dark)` ramp in `Palette`.
3. Choose materials in the local space of the part (`matfn(q, mats)`), so fur patches turn with the body.
4. Call `despeckle` to replace single pixels that match none of their 4 neighbors (`shade()` does this automatically).
5. Add a 1 px outline in the 4-neighborhood outside the shape (`outline()`). This gives clean diagonals.
6. Alpha is strictly `0` or `255`.

Draw eyes, nose, and closed mouth as small hand-made pixel stamps (`stamp()`), placed at the projected 3D point. Use different stamps for front and side angles. Do not ray-trace 2–3 px features, because they look unclear.

### 4. Parts That Fit Together

- Render each part around its pivot, and place pivots only on whole pixels (`iround()`). Fractional pivots cause still parts to flicker.
- Body sprites store anchors (`anchors: {part: [x, y]}`) for neck, tail, and legs.
- **Leg joints:** call `clear_joint_outline()` to remove the leg outline where the upper leg overlaps the body (within about 8 px of the hip). The leg and body then read as one shape.
- **Face parts** (ears, eyes, mouth): render them with `render_on_head()` against the head depth buffer and keep only pixels not hidden by the head. They can then always draw on top of the head.
- **Planted paws:** give the paw an absolute position and solve the knee with `ik_two_bone()`. Shift the ray-trace window by the hip rounding error (`shift`) so the paw stays on the same pixel.
- Render every face state for every head pose in `HEAD`, so any expression works with any head movement.
- Use a darker material ramp for legs on the far side of the body.

### 5. Animation Data

- A **base clip** (`kind="base"`) drives all parts.
- An **overlay clip** (`kind="overlay"`) drives only the parts it needs (for example, `wag` drives only `tail`). Keep overlays minimal so they do not block other overlays.
- For a one-sided action such as scratching, mirror the pose data with `mirror_frame()` for `SW`, `W`, and `NW` so the action stays on the camera-facing side. Do not mirror the rendered image.
- Override draw order (`z`) only for clips where a part must move in front, such as a leg scratching an ear.
- Define ready-made mixtures in `COMBOS`. Use `{"clip": name, "only": [channels]}` to limit an overlay to specific channels.

### 6. Build and Check Workflow

```bash
# Build the dog example into an output directory (does not modify the repo)
python3 -B "$SKILL_DIR/assets/examples/dog/build.py" --out <out_dir>

# Validate any pixel-atlas v1 JSON (character, tileset, or frames)
python3 -B "$SKILL_DIR/scripts/atlas_core.py" validate <out_dir>/dog_atlas.json

# Test every overlay on every base clip in all 8 directions
python3 -B "$SKILL_DIR/scripts/atlas_core.py" test <out_dir>/dog_atlas.json

# Make a contact sheet for visual inspection
python3 -B "$SKILL_DIR/scripts/atlas_core.py" contact <out_dir>/dog_atlas.json \
  walk,run,sit_bark,scratch S,E,N,SE <out_dir>/check.png --scale 4

# Render one layered clip combination to a GIF
python3 -B "$SKILL_DIR/scripts/atlas_core.py" render <out_dir>/dog_atlas.json \
  walk,pant,wag SE <out_dir>/walk.gif --scale 4
```

Automatic checks stop the build if:
- any part touches the edge of its render window (`SpriteCollector.add`),
- any finished frame touches the edge of the canvas (`bake_character_frames`),
- a track has a different number of entries than `ms` (`validate_atlas`),
- any pixel has alpha other than `0` or `255` (`validate_atlas` and exporters).

`atlas_core.py test` also prints every `(base, overlay)` pair that reaches the canvas edge.

**Mandatory visual check:** open the contact sheet and inspect at least `S`, `E`, `N`, and one diagonal for every clip. The scripts accept bad poses that are only visible in the picture.

### 7. Known Mistakes and Fixes

| Problem | Fix |
|---|---|
| Neck covers the head in N views | Set draw order `neck`, `head`, `body` for `N`, `NE`, and `NW` |
| Dark pixels on the hip | Remove the leg outline inside the body within about 8 px of the hip |
| Scratching leg covers the face in S view | Draw it behind the head in `S`, and in front of the ear in side views |
| Character fits the canvas in E but not in W | Shift the character back (e.g. `SHIFT = [-1.5, 0, 0]`) and check all 8 directions |
| Very small effects become unclear blobs with an outline | Use at least `4x4` px for symbols such as `"z"` |
| Text grids for each frame | Do not use `.spr` grids for this method; Python rig and clip files are the source |
| Parts missing in a new character | Keep `sdf_core.py` and `atlas_core.py` generic; put all anchors, ramps, shapes, and poses in the character's `rig.py` and `clips.py` |

### 8. Creating a New Character

Copy the structure of `assets/examples/dog/`:
1. `rig.py`: define `W`, `HEX`, `RAMP`, `PALETTE = Palette(HEX, RAMP, outline_key)`, `STAMP_KEY`, `ANCHOR`, face state dictionaries, and cached part render functions calling `sdf_core`.
2. `clips.py`: define `HEAD` poses, standing/sitting/lying poses, `CLIPS` (base + overlay), and `COMBOS`.
3. `build.py`: define `CANVAS`, `ORIGIN`, `SHIFT`, `Z` (`expand_z_order`), `CHANNELS`, `FACE_PARTS`, and `render_dir()` using `SpriteCollector`. Then call `assemble_character_atlas`, `bake_character_frames`, `build_preview_gif`, and `test_character_atlas`.

---

## Method 2: Isometric 2:1 Tilesets

- Cell size is `64x64`, with the `64x32` floor diamond filling the lower half.
- Projection: `screen_x = 32 + x - y`, `screen_y = 32 + (x + y) / 2 - z`, with `x` and `y` from `0` to `32` and `z` up in pixels.
- With these units, the view ray is `(1, 1, 1)`. `iso_core.hit()` solves `box`, `ball`, and `cone` analytically with no ray marching.
- Box faces use flat tones: top light (`face 2`), left-facing `+y` side middle (`face 1`), right-facing `+x` side dark (`face 0`).
- Texture callbacks use tile coordinates `(p, f)` so patterns repeat without seams.
- Model each piece for the right-hand wall (`_r`). Call `iso_core.swap()` to create the left-hand version (`_l`) with correct lighting.
- Floors and carpets have no outer outline (`outline=None`). Wall modules omit the outline toward the previous module and toward the level below (`joins`).
- Build full walls from levels of `28 px`. Two levels fit a `40 px` tall character.
- Carpets use 16 tiles, one for each 4-neighbor sum (`row-1 = 1`, `col+1 = 2`, `row+1 = 4`, `col-1 = 8`).
- Always run `check_floor_tiling()`, `check_wall_join()`, and `check_carpet_tiling()` so floors cover each pixel once and wall modules have no dark seam.

```bash
python3 -B "$SKILL_DIR/assets/examples/house/build_house.py" --out <out_dir> --dog-frames <dog_out_dir>
python3 -B "$SKILL_DIR/scripts/atlas_core.py" validate <out_dir>/house_tiles.json
```

---

## Godot 4 Integration

Copy `$SKILL_DIR/assets/godot/modular_sprite.gd` and `$SKILL_DIR/assets/godot/tileset_from_json.gd` into your Godot 4 project, and set **Default Texture Filter** to `Nearest`.

- **Character:** add a `ModularSprite` node, assign `<name>_atlas.json` to `Atlas`, and call `play("walk", ["pant", "wag"])`, `play("sit_happy")`, or `face(velocity)`. Listen to the `finished(clip)` signal for one-shot clips.
- **Tileset:** run `godot --headless --path . --script res://tileset_from_json.gd -- res://<name>_tiles.json` to generate `<name>_tiles.tres` with collision polygons, `y_sort_origin`, `texture_origin`, custom tile `name`, and terrain peering bits.
