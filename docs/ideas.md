# Ideas

These functions do not exist. They are possible work for the future.

---

## Box that turns (animated WebP)

**Status:** Postponed in 2026-12, after a test animation that looked good.

**Function:** A new command, `box3d spin`, makes an animation for some games. The `render` command does not change.

### Two types

| | Swing (recommended) | Full turn |
|---|---|---|
| Movement | 30° ± 22°, front and spine | 360° in 3.4 s |
| Frames (70 ms each) | 40 | 48 |
| File size (616 × 671 px) | 1.1 MB | 787 KB |
| Back of the box | Never visible | Needs a picture that box3d does not have |

### How the test animation was made

- The box has 6 faces with the proportions 0.705 × 1.0 × 0.135. The camera is 9° above the box,
  at a distance of 3.4 box heights.
- For a point `(x, y, z)`, an angle `a`, a camera angle `t` and a distance `d`:

  ```
  X  = x·cos a + z·sin a          Z  = −x·sin a + z·cos a
  Y  = y·cos t − Z·sin t          Z' = Z·cos t + y·sin t
  screen = (X, −Y) · d / (d − Z')
  ```

- `warp()` draws each visible face. `build_spine()`, `render_title()` and `add_ground()` make the other parts.
- A dark shape behind the faces hides the line between them.
- Wand writes the animation with `image.sequence`, `delay`, `dispose = "background"` and `loop = 0`.
  This was tested only with ImageMagick 6.9.

### Limits

- **The case is not visible.** A template shows only one angle, so it cannot turn. The result is a plain block.
- **It is slow.** One game needs approximately 15 s with 4 threads.

### Open questions

1. Is the swing sufficient, or is the full turn also necessary?
2. Is the plain block sufficient, or must it look like a plastic case?

---

## Other ideas

| Idea | Advantage | Work |
|---|---|---|
| More layouts for a mix | A blurred cover behind the pieces, or a wide banner | Medium |
| Remove borders (`--trim`) | Better result with scanned covers | Small |
| Spine with the main color of the cover | A different background for the spine | Small |
| More than one size in one render | A small and a large picture at the same time | Small |
| AVIF files and color profiles (ICC) | Smaller files, and correct colors for CMYK covers | Medium |
