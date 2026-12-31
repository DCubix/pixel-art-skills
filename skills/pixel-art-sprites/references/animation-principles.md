# Pixel Art Animation Principles

Synthesized from the 12 Principles of Animation applied to low-resolution pixel art (`the-pixel.art`, 2D Will Never Die, SLYNYRD, Saint11, and *Pixel Art for Game Developers* Ch. 8).

## 1. The Big Four That Carry a Sprite
1. **Squash & Stretch (preserve volume):** Deform using whole rows/columns—when shortening vertically, widen horizontally (and vice versa) so the sprite retains perceived mass.
2. **Anticipation (3-beat rule):** Structure actions as **wind-up → action → recovery**. Even a 1-frame crouch or pullback makes fast moves readable instead of feeling like teleports.
3. **Uneven Timing (ms per frame):** Robotic equal durations kill life. Hold key poses/apexes longer (`150–260ms`) and snap quickly through fast in-betweens (`50–90ms`).
4. **Exaggeration:** Subtle movements vanish at `16×16`–`32×32`. Push squashes, stretches, leans, and limb breaks farther than feels natural in a single still frame—they read right in motion.

## 2. Pose-to-Pose Workflow & Solid Drawing
- **Pose-to-pose first:** Draw extreme key poses (rest, wind-up, stretch, apex, impact) before adding minimal in-betweens. Reserve straight-ahead drawing for organic effects (fire, water, smoke).
- **Duplicate and adjust coherent chunks:** Start each frame from the previous frame's grid and shift intact regions (body, head, limbs, shadow) to preserve proportions, pixel counts, and on-model silhouette consistency.
- **Avoid pixel flashing:** Keep clusters stable frame-to-frame so single stray pixels don't pop on and off unexpectedly.
- **Don't over-frame:** Too many in-betweens weaken energy. Crisp 4–8 frame cycles with strong keyframes beat sluggish 16-frame blends.

## 3. Follow-Through, Overlapping Action & Secondary Motion
- **1-frame lag trick:** Have trailing parts (leaf, hair, cape, scarf, tail, weapon) reach their extreme pose **one frame after** the main body stops or reverses direction.
- **Restraint:** Include **one** clear secondary motion on small sprites, not three or four competing motions that create visual noise.

## 4. Slow-In / Slow-Out & Arcs on a Hard Grid
- **Easing workarounds:** Sprites cannot move half a pixel. Fake acceleration/deceleration via:
  - longer ms holds at extremes/peaks,
  - uneven pixel jumps (e.g., `1 → 1 → 3 → 5` pixels),
  - **sub-pixel animation** (below).
- **Arcs:** Plot key points (hands, ball, head) along curved trajectories rather than dead-straight horizontal/vertical lines, accepting slight stair-stepping on the grid.

## 5. Sub-Pixel Animation (Idle Breathing & Micro-Motion)
- **Move colors, not the silhouette:** Shift internal highlights, shadows, and AA transition shades by 1 step across frames to imply breathing, weight shifts, or micro-tilts without moving whole pixels.
- **Three sub-pixel tools:** value tweening (workhorse for idle breathing), outline tweening (shifting edge luminance), and 1-frame smear pixels for high-speed arcs/swings.
- **Color budget:** Needs ramp depth (at least 3 shades per material). Skip dithering on animated frames.

## 6. Staging, Ground Shadows & Canvas Headroom
- **Silhouette readability:** Each key pose should read clearly even filled solid black.
- **Headroom & margins:** Leave generous transparent padding inside the frame (e.g., 5–7px top/sides on a `32×32` canvas) so jumps, stretches, wide impact squashes, and trails never clip the border.
- **Dynamic ground shadows:** Anchor the ground plane to a consistent row; widen/darken the shadow on crouch/impact, shrink and fade it to a lighter mid-gray at peak airborne height.
