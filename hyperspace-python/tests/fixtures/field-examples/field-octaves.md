# Field: Perlin noise in octaves

**What you see.** The shape swimming: big rounded lumps slowly sliding through it,
with finer ripples riding on the lumps. The sub band roughens the ripples; your
right hand's height pushes the swim further.

**How it is wired.**

```
scene ───────────────▶ displace.image ─▶ output.all
octaves (Out flow) ──▶ displace.field
```

- **Octaves** (`fx.octaves.*`): Perlin noise summed in layers, each twice as fine
  as the last. **Scale** is the biggest lumps to a frame height (1.5); **Octaves**
  how many layers (5); **Roughness** how strong each finer layer is against the one
  before (0.5: rounded terrain); **Drift** how fast it slides. **Out** flow gives a
  direction at every pixel, two of the noise as x and y; **Out** value gives one
  number, the lumps' height.
- **Displace** (`fx.displace.*`): a vector field on its field port moves each
  pixel by it, **Amount** frame heights a unit.

**Play it.** `lane:0` (sub) pushes `fx.octaves.roughness`; `hand:right.y` pushes
`fx.displace.amount`.

**Try.** Octaves 1 is Noise's one octave: smooth blobs. Roughness 0.8 or more is
gritty. Set Out to value and wire Octaves into **Scale** (× 0.5, + 0.5) and then
into a knob — Wave's Amount, Hue turn's Turn — to lay the lumps across another
effect. Wire a Point into Octaves' field port to move where the noise is laid
from; wire Octaves' flow, through a Scale and a Combine (add) with a Point, into
a second Octaves' field port, and the lumps fold through themselves (a domain warp).
