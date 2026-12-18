# Force patches

Five spawnable patches (`hyperspace.patch/18`) that add a push to a vector
field: gravity, wind, a current, or a pull toward a point. They are built
from the field nodes (Line, Rings, Point, Scale, Combine, Accumulate), so each
is a patch you can open and change. They are not part of the app. Copy them into
the library from `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py forces
```

## The field patches

`force-fall`, `force-well` and `force-gravity` take a **field** in and give a field out, so
they splice onto any field cable. A good place is the wire from a Flow into a
Mosh or a Displace: drop one on it, and the motion that drags or pushes the
picture gets the force added.

```
force-fall:   in ────────────────────────────► Combine (add) ─► out
              Line (direction) ─► Scale (×) ─┘

force-gravity: in ──────────────────────────────────────────────► Combine (add) ─► out
               Line (direction) ─► Scale (×) ─► Accumulate ─┘

force-well:   Point ─► Rings (direction) ─────────────────────────► Combine (×) ─► Scale (× −) ─┐
              Point ─► Rings (value) ─► Scale (× −k, + 1) ─► Combine (max 0) ─┘                 │
              in ─────────────────────────────────────────────────────────────────► Combine (add) ─► out
```

| Patch | What it adds | Turn |
| --- | --- | --- |
| `force-fall` | The same push at every pixel. Gravity with the Line's Angle at 4.712 (down), wind at 0 or 3.142, a current at any other angle. | Line **Angle** for the direction; Scale **×** for the strength, in frame heights per 1/60 s (the units of a Flow's motion). |
| `force-gravity` | The same push, built up: it goes through an Accumulate, so the speed it adds grows every 1/60 s, up to a top speed about 50 times the push (Keep 0.98). | As `force-fall`, and the Accumulate's **Keep** (1: faster for ever), **Limit** (a top speed) and **Mode** (empty starts the fall again: wire a pad to it). |
| `force-well` | A pull toward the Point: strongest at the Point, fading in a straight line to nothing 0.4 frame heights out. | Point **X/Y** for where; the second Scale's **×** for the strength (below 0 pulls in, above 0 pushes out); the first Scale's **×** for the reach (−1/reach). |

`force-mosh-fall` and `force-mosh-gravity` are `mosh-melt` with `force-fall`
or `force-gravity` on its field wire, a picture in and a picture out, as
demos: whatever is on screen moves with its motion and slides down at a
steady speed (fall) or falls faster and faster (gravity).

## Steady or building up

`force-fall` and `force-well` add their push **each frame, as it is**: a
Mosh dragged by them moves things at a steady speed, a current or the wind.
`force-gravity` puts its push through an **Accumulate**, which keeps what it
held and adds to it, so the speed grows. Put an Accumulate after
`force-well` the same way for a pull that gathers speed. Don't build a push
up through a Delay: a Delay carries a field as a grey picture, which clamps it
at ±1 and makes weak pushes build up about twice as fast as they should.

`tests/library/test_spawnable_sets.py` spawns and draws each one;
`tests/library/test_force_patches.py` checks the pushes they add, as numbers.
