# Built-In Verified Palettes

All built-in palettes below are verified directly in `scripts/render_sprite.py` via `--verify-palette <name>` (or `palette = <name>` in `[meta]`). Custom `#RRGGBB` / `#RRGGBBAA` palettes are always supported in `[palette]` without setting a built-in name.

Always reserve `.` (and `' '`) for `transparent`. Pick memorable, semantic single-character keys (`K` = outline, `W` = specular highlight, `R` = red, `r` = dark red, `G`/`g` = light/dark green, etc.).

## `db16` — DawnBringer 16 (Lospec)
Versatile, cohesive indie palette with warm/cool hue shifting.
```text
#140c1c  # ebony / near-black outline
#442434  # dark plum / deep shadow & warm sel-out
#30346d  # dark indigo / cool shadow
#4e4a4e  # dark slate gray / ground shadow
#854c30  # brown / wood, stem, warm bounce rim
#346524  # dark green / foliage shadow
#d04648  # red / primary warm focal
#757161  # mid warm gray / soft shadow, stone
#597dce  # cornflower blue
#d27d2c  # orange / warm midtone highlight
#8595a1  # light blue-gray / metal highlight
#6daa2c  # green / foliage midtone
#d2aa99  # peach / skin, soft AA highlight
#6dc2ca  # cyan / water, glass, ice
#dad45e  # yellow / warm highlight, gold
#deeed6  # off-white / crisp specular glint
```

## `pico8` — PICO-8 Fantasy Console (16 colors)
High-energy, punchy retro arcade palette.
```text
#000000  # black
#1d2b53  # dark blue
#7e2553  # dark purple
#008751  # dark green
#ab5236  # brown
#5f574f  # dark gray
#c2c3c7  # light gray
#fff1e8  # white
#ff004d  # red
#ffa300  # orange
#ffec27  # yellow
#00e436  # green
#29adff  # blue
#83769c  # lavender / indigo
#ff77a8  # pink
#ffccaa  # peach
```

## `sweetie16` — Sweetie 16 / TIC-80 (16 colors)
Vibrant, modern indie palette with smooth built-in ramps (by GrafxKid).
```text
#1a1c2c  # void black / outline
#5d275d  # deep purple / shadow
#b13e53  # crimson red
#ef7d57  # coral orange
#ffcd75  # warm yellow
#a7f070  # lime light green
#38b764  # emerald green
#257179  # teal dark green
#29366f  # deep navy blue
#3b5dc9  # royal blue
#41a6f6  # sky blue
#73eff7  # bright cyan
#f4f4f4  # white
#94b0c2  # light cool gray
#566c86  # mid slate blue-gray
#333c57  # dark slate blue-gray
```

## `gameboy` — Original Game Boy DMG (4 colors)
Strict 4-shade green handheld aesthetic.
```text
#0f380f  # darkest green (outline / deep shadow)
#306230  # dark green (shadow / mid-dark)
#8bac0f  # light green (midtone / lit)
#9bbc0f  # lightest green (highlight / glare)
```
Note: `#306230` and `#8bac0f` sit fairly close in value—separate them cleanly with `#0f380f` lines or purposeful shapes.
