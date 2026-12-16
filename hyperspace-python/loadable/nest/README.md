# The nest patches

Five whole-frame patches for trying the concentric nests: the Nest effect,
the shape node's Nest section, and the instances node's Levels. They are
not part of the app; copy them into the library's `loadable/nest/`. From
`hyperspace-python/`:

```bash
uv run python tools/copy_patches.py nest
```

They need no device and no media. Load them in order; each selects nothing,
so click the node named below to see its knobs.

| Patch | Node to click | What it shows |
| --- | --- | --- |
| `nest/nest-1-effect` | `nest.1` | The Nest effect, a 2D generator: a square in a square turned 45°, falling in for ever. Shape and Other pick the two alternating shapes, Twist turns each level against the one outside it, Fit packs them (touching corners, or the incircle), Spins and Spin turn the levels together, against each other, or each a step more than the last. |
| `nest/nest-2-shape` | `shape.1`, its Nest section | A cube holding an octahedron holding a cube. Each level is fitted inside the faces of the one outside it, so Nest with, Twist and Axis change the sizes. The section shows for a 3D shape that is neither a fractal nor a compound. |
| `nest/nest-3-instances` | `instances.1` | The same cube nested by the instances node: Count 1, Levels 12. Every level is the same geometry at the same turn, a Ratio smaller; nothing is fitted, so Ratio is free and any geometry nests, a 4D shape or a point cloud too. |
| `nest/nest-4-grid` | `instances.1` | A fitted 3 × 3 grid at Ratio ⅓: each level is the whole grid inside its own middle cell. |
| `nest/nest-5-lattice` | `instances.1` | A face-centred cubic lattice nested in itself: the lattice fills the frame and Dive falls through it. |

Dive is in levels a second on all three; negative climbs out. The two 3D
ways compared:

| | Shape ▸ Nest | Instances ▸ Levels |
| --- | --- | --- |
| What nests | one or two 3D solids, alternating | whatever is wired in, and the whole layout of copies |
| Sizes | fitted to the faces of the level outside | Ratio, by hand |
| Turn between levels | Twist about an axis, counter or incremented spin | none: every copy is the geometry's one pose |
| Cost | every level's edges are in one geometry | one geometry drawn once per copy |
