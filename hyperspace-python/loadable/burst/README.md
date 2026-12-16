# The burst patch

One whole-frame patch: a feedback starburst, rays of flat colour streaming
out of a point. It is not part of the app; copy it into the library's
`loadable/burst/`. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py burst
```

It needs no device and no media. With sound, the sub band pushes the speed.

| Patch | What it shows |
| --- | --- |
| `burst/burst-star` | A Starburst with a pattern on its faces, drawn over last frame pushed outward, then crushed to four levels and painted black, gold, magenta and cyan. |

## How it is wired

Three parts, each a few nodes.

**The loop.** `scene → composite.1.over`, and `composite.1 → delay.1 →
displace.1 → fade.1 → composite.1.under`: every frame is the shape over the
frame before, moved. Whatever colour is on the shape's rim is carried
outward a little further each frame, so a rim pixel becomes a ray.

**The push.** `point.1 → scale.1 → swirl.1 → displace.1`'s field port. A
Point is, at every pixel, the way and distance from the point, so displacing
by it (× −1: outward) is a zoom about the point. Swirl adds a slow turn and a
little noise, which is what makes the rays' edges ragged.

**The colours.** `composite.1 → palette.2 → curve.1 → grain.1 → palette.1`.
Palette 2 greys the picture (Sat to 0), Curve moves the mid-tones, Grain
crushes it to four hard levels (Steps 3, Dither 0) and Palette 1's gradient
has four colours, so each level lands on exactly one.

## Knobs to try

| Knob | What it does |
| --- | --- |
| `displace.1` Amount | How fast the rays leave. |
| `point.1` X, Y | Where they leave from. Move the shape with it. |
| `swirl.1` Swirl, Noise | The turn, and how ragged the edges are. |
| `fade.1` Level | Below 1 the rays darken as they go, so the colours band outward from the point. |
| `curve.1` Shape | Up for more black, down for more cyan. |
| `grain.1` Steps | 3 is four flat colours; more mixes the palette's colours between. |
| `palette.1` A1 … A4 | The four colours, dark to light. |
| `shape.1` Form, Scale and `pattern.1` Mode | The seed. Big flat patches of light and dark on the rim give wide rays in every colour; a small or dim seed gives two colours. |
