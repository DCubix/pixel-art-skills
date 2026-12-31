# Built-In Verified Palettes for 3D Pixel Art

All 4 palettes match `pixel-art-sprites` and `pixel-art-textures` byte-for-byte. Pass `"palette": "<name>"` in `meta` (and verify strictly with `--verify-palette <name>`). For specialized looks (e.g., olive tactical armor, birch white bark, glowing neon CRT screens), pass a custom dict in `meta.palette` or add `"palette_overrides"`.

## 3D Lighting & Emissive Value Tips
- In `"shaded"` mode, OpenGL hemisphere lighting darkens underside/back faces by ~35–55%. Keep midtones rich and avoid painting pure `#000000` shadows across broad surfaces.
- Save extreme darks (`#140c1c`, `#1a1c2c`) for inverted-hull **outlines**, recessed slots, and `1px` seams.
- Mark glowing CRT faces, visor eyes, runes, and laser tips in `"emissive_keys": ["..."]` — they bypass directional darkening in OpenGL, WebGL, and `.glb` (`emissiveTexture`).

## `db16` — DawnBringer 16 (Default Keys)
```text
K = #140c1c  # ebony / outline & deep crevice
D = #442434  # dark plum / warm shadow
B = #30346d  # dark indigo / cool shadow
R = #4e4a4e  # dark slate / armor & metal shadow
G = #854c30  # brown / wood & leather mid-dark
P = #346524  # dark green / foliage shadow
O = #d04648  # red / sensor & accent
T = #757161  # warm gray / stone & khaki dark
M = #597dce  # blue / water & steel bounce
L = #d27d2c  # orange / terracotta & brass
A = #8595a1  # light slate / steel bevel
C = #6daa2c  # green / leaf & turf midtone
Y = #d2aa99  # peach / skin & tan highlight
W = #6dc2ca  # cyan / glass & emissive core
V = #dad45e  # yellow / belt & gold trim
X = #deeed6  # off-white / glint & birch bark
```

## `pico8` — PICO-8 Fantasy Console (16 colors)
`#000000` `#1d2b53` `#7e2553` `#008751` `#ab5236` `#5f574f` `#c2c3c7` `#fff1e8` `#ff004d` `#ffa300` `#ffec27` `#00e436` `#29adff` `#83769c` `#ff77a8` `#ffccaa`

## `sweetie16` — Sweetie 16 / TIC-80 (16 colors)
`#1a1c2c` `#5d275d` `#b13e53` `#ef7d57` `#ffcd75` `#a7f070` `#38b764` `#257179` `#29366f` `#3b5dc9` `#41a6f6` `#73eff7` `#f4f4f4` `#94b0c2` `#566c86` `#333c57`

## `gameboy` — Original Game Boy DMG (4 colors)
`#0f380f` `#306230` `#8bac0f` `#9bbc0f`
