# pixel-atlas JSON, version 1

All atlas files use this standard, so one loader script works for every asset of the same type.

## Header (all types)
| Key | Value |
|---|---|
| `format` | Always `"pixel-atlas"` |
| `version` | `1`. Increase it only for a change that breaks existing loaders |
| `type` | `"character"`, `"tileset"` or `"frames"` |
| `image` | PNG file name. The PNG is in the same folder as the JSON |

All positions are whole pixels. x goes right and y goes down. A loader must ignore keys that it does not know.
Write the file with indentation, but keep the innermost lists and objects on one line.

## type "character": body parts that are combined while the game runs
| Key | Value |
|---|---|
| `size` | `[width, height]` of the PNG |
| `canvas` | Size of the square canvas for one frame, for example 64 |
| `origin` | `[x, y]` of the ground point on the canvas |
| `directions` | List of direction names: `S SE E NE N NW W SW` |
| `z_order[direction]` | Part names from back to front |
| `channels[channel]` | Tracks in each channel, for example `"legs": ["fl", "fr", "bl", "br"]` |
| `face_parts[part]` | Track that selects the sprite of a face part, for example `"ear_l": "ears"` |
| `sprites[name]` | `x y w h` in the PNG, `ox oy` from the pivot to the top-left pixel. Body sprites also have `anchors: {part: [x, y]}` |
| `clips[name]` | See below |
| `combos[name]` | List of layers: a clip name, or `{"clip": name, "only": [channels]}` |
| `faces[direction][pose]` | `head`: sprite name. For each face part: `{state: sprite name or null}` |

Each clip has `kind` (`"base"` or `"overlay"`), `loop`, `ms` (duration of each frame), `preview_base` (base used for previews, or null), `z` and `tracks`.
`z[direction][part]` replaces the place of one part in `z_order`. It can be a fraction, such as 8.5.

`tracks[direction][track]` has one entry per frame:

| Track | Entry | Position |
|---|---|---|
| `body` | `[sprite, x, y]` | Pivot on the canvas |
| `neck` and any part in `anchors` | `[sprite, x, y]` | Relative to the body anchor with the same name |
| `head` | `[pose, x, y]` | Relative to the `neck` anchor |
| Tracks in `face_parts` | state name | Drawn at the head pivot |
| `fx` | sprite name or null | Drawn at the head pivot |

**Mixing rule:** start with one base clip and add overlays. For each part, the last layer that has the part wins. Each layer has its own clock. Sort the parts by z, then draw them with normal alpha.

## type "tileset": isometric 2:1 tiles
| Key | Value |
|---|---|
| `size`, `cell`, `columns` | PNG size, size of the square cell, cells per row |
| `grid` | `tile_width`, `tile_height`, `wall_level` and `foundation_height` in pixels |
| `draw_order` | Groups from back to front |
| `terrain_sides` | Bit value of each neighbor: `row_minus_1` 1, `col_plus_1` 2, `row_plus_1` 4, `col_minus_1` 8 |
| `tiles[name]` | `x y w h`, `group`, and the optional keys below |

Position: `x = (col - row) * tile_width / 2`, `y = (col + row) * tile_height / 2`. The floor diamond fills the bottom of the cell.

| Optional tile key | Meaning | Default |
|---|---|---|
| `raise` | Draw the picture this many pixels higher | 0 |
| `y_sort` | Depth line in pixels below the tile center | 0 |
| `solid` | List of collision polygons `[x0, y0, x1, y1, ...]`, measured from the tile center | none |
| `terrain` | `{"name", "sides"}`. `sides` is the sum of the neighbors with the same terrain | none |

## type "frames": finished frames
`frame_size`, `columns`, `origin`, and `animations[name]` with `loop` and `directions[direction]` = list of `[index, ms]`.
Frame position: `x = index % columns * frame_size`, `y = index // columns * frame_size`.
