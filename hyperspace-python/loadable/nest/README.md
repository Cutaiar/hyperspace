# The nest patches

Four whole-frame patches for trying the concentric nests: the Nest effect
in 2D, and the instances node's Levels in 3D. They are not part of the
app; copy them into the library's `loadable/nest/`. From
`hyperspace-python/`:

```bash
uv run python tools/copy_patches.py nest
```

They need no device and no media. Load them in order and click the node
named below to see its knobs.

| Patch | Node to click | What it shows |
| --- | --- | --- |
| `nest/nest-1-effect` | `nest.1` | The Nest effect, a 2D generator: a square in a square turned 45°, falling in for ever. Shape and Other pick the two alternating shapes, Twist turns each level against the one outside it, Fit packs them (touching corners, or the incircle), Spins and Spin turn the levels together, against each other, or each a step more than the last. |
| `nest/nest-2-instances` | `instances.1` | A cube nested by the instances node: Count 1, Levels 12. Every level is the same geometry at the same turn, a Ratio smaller, so any geometry nests, a 4D shape or a point cloud too. |
| `nest/nest-3-grid` | `instances.1` | A fitted 3 × 3 grid at Ratio ⅓: each level is the whole grid inside its own middle cell. |
| `nest/nest-4-lattice` | `instances.1` | A face-centred cubic lattice nested in itself: the lattice fills the frame and Dive falls through it. |

Dive is in levels a second on both nodes; negative climbs out.
