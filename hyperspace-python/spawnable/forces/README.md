# Force patches

Three spawnable patches (`hyperspace.patch/18`) that add a push to a vector
field: gravity, wind, a current, or a pull toward a point. They are built
only from the field nodes (Line, Rings, Point, Scale, Combine), so each is a
patch you can open and change. They are not part of the app. Copy them into
the library from `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py forces
```

## The two field patches

`force-fall` and `force-well` take a **field** in and give a field out, so
they splice onto any field cable. A good place is the wire from a Flow into a
Mosh or a Displace: drop one on it, and the motion that drags or pushes the
picture gets the force added.

```
force-fall:   in ────────────────────────────► Combine (add) ─► out
              Line (direction) ─► Scale (×) ─┘

force-well:   Point ─► Rings (direction) ─────────────────────────► Combine (×) ─► Scale (× −) ─┐
              Point ─► Rings (value) ─► Scale (× −k, + 1) ─► Combine (max 0) ─┘                 │
              in ─────────────────────────────────────────────────────────────────► Combine (add) ─► out
```

| Patch | What it adds | Turn |
| --- | --- | --- |
| `force-fall` | The same push at every pixel. Gravity with the Line's Angle at 4.712 (down), wind at 0 or 3.142, a current at any other angle. | Line **Angle** for the direction; Scale **×** for the strength, in frame heights per 1/60 s (the units of a Flow's motion). |
| `force-well` | A pull toward the Point: strongest at the Point, fading in a straight line to nothing 0.4 frame heights out. | Point **X/Y** for where; the second Scale's **×** for the strength (below 0 pulls in, above 0 pushes out); the first Scale's **×** for the reach (−1/reach). |

`force-mosh-fall` is `mosh-melt` with `force-fall` on its field wire, a
picture in and a picture out, as a demo: whatever is on screen moves with its
motion and slides down as well.

## What they are not

The push is **added each frame, not built up**. A Mosh dragged by
`force-fall` slides things down at a steady speed, like a current or the
wind, and never speeds them up as gravity does. Building it up means the
field has to remember last frame's value. A Delay can carry a field round a
loop today (it reads as a grey picture and comes back through a To field),
but it clamps the field at ±1 and its half-float rounding makes weak pushes
build up about twice as fast as they should.

`tests/library/test_spawnable_sets.py` spawns and draws each one;
`tests/library/test_force_patches.py` checks the pushes they add, as numbers.
