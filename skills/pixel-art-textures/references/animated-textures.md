# Animated Seamless Textures

Timing, exact-divisor scroll math, and looping recipes for multi-frame `.pxt` textures (`[frame duration=<ms> name=<label>]` with `loop = 0`).

## 1. Exact-Divisor Scrolling Rule

For a seamless scrolling loop of frame count `N` on a `W×H` canvas, the shift per frame must divide the wrapped dimension evenly (or advance a periodic sub-pattern period `P` that divides `W` or `H`):
- `16×16`, `4f` → shift **`4px/frame`** (`4 × 4 = 16`).
- `16×16`, `8f` → shift **`2px/frame`** (`8 × 2 = 16`).
- `32×32`, `8f` → shift **`4px/frame`**, or use a `16px`-period wave shifted **`2px/frame`**.
- `32×32`, `4f` → use an `8px` or `16px` repeating motif shifted **`2px`** or **`4px/frame`**.

Always confirm Frame `N` transitions into Frame `1` with the **exact same step** as Frame `1 → 2` (zero double-frame freeze or jump hitch!).

## 2. Anti-Shimmer Rules

- **Never dither animated frames**—moving checkerboards flicker noisily in motion.
- Keep the **same `[palette]`** and overall luminance weight steady across every frame so tiling tiles don't pulse like strobe lights.
- Move secondary foam/bubbles/sparkles in clean `1px`–`2px` clustered arcs rather than random teleporting dots.

## 3. Core Animated Texture Recipes

| Texture | Frames & Timing | Motion Recipe |
| --- | --- | --- |
| **Calm water (`16×16` / `32×32`)** | `4–6f` @ `160–200ms` | Calm low-contrast base; drift wavy caustic ribbons horizontally `1–2px/f` with gentle opposite phase on alternate rows; flash tiny 4-point diamond sparkles (`1px` → cross → `1px`). |
| **River / stream (`seamless_x` or `seamless`)** | `4–6f` @ `100–130ms` | Scroll directional dash clusters downstream using an exact divisor of `W` or `H`; keep bank edges (`seamless_y` or `seamless_x`) steady or rippling subtly. |
| **Waterfall (`16×32` / `32×32`, `seamless_y`)** | `4–6f` @ `90–120ms` | Scroll vertical foam streaks downward across 2 layers (bright fast foreground streaks + darker slower background streaks) for convincing depth. |
| **Lava / acid / ooze (`16×16` / `32×32`)** | `6f` @ `160–220ms` | Drift dark cooled-crust islands slowly (`1px/f` or subtle bob) while pulsing glowing yellow→orange fissure veins out of phase; swell and pop 1 small bubble ring. |
| **Wind-swaying grass / canopy** | `4f` (`220,140,220,140ms`) | Keep roots/base dirt pixels locked; sway only upper tuft/leaf clusters `1px` left→neutral→right→neutral. |
| **Conveyor belt / gears (`seamless_x`)** | `4f` @ `80–110ms` | Scroll bright slat bevels evenly by `slat_spacing / 4` px per frame while keeping metal side rails completely fixed. |
| **Sci-fi energy / CRT / runes** | `4–8f` @ `90–180ms` | Hold dark chassis static; sweep a `1–2px` bright scanline or pulse emissive glyph/channel cleanly up 2 ramp steps and smoothly back down. |
| **Animated UV texture (`mode = uv`)** | `4–8f` @ `100–160ms` | Keep island masks locked identically across every frame so `bleed = 2` covers the exact same footprint with zero popping fringes. |

## 4. Export & QA

Run:
```bash
# Set SKILL_DIR to the directory containing this skill's SKILL.md
python3 -B "$SKILL_DIR/scripts/render_texture.py" textures/<name>.pxt \
  --export-all textures/<name>_export --contact textures/<name>_contact.png \
  --qa-sheet textures/<name>_qa.png --scale 6
```
Inspect `<name>_contact.png` (displays `2×2` tiled cells for small seamless textures so you can watch both frame-to-frame flow and wrap seams simultaneously!).
