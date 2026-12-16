# Mosh patches

Fifteen spawnable patches (`hyperspace.patch/18`) for trying datamosh without a
codec: **Flow** (the motion in a picture, as a field) and **Mosh** (last
frame's picture dragged along that motion, partly made new from the source
each frame). They are not part of the app (nothing ships with it). Copy them
into the library's `patches/` folder, where the GRAPH page's **spawn ▸**
menu lists them, then spawn one, or drop it on a picture cable to splice it
in.

The library is the folder `[library] path` names in
`~/Hyperspace/config.toml` (the shared Drive folder), not `~/Hyperspace`.
From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py mosh
```

It copies nothing when no library is set, when the folder it names is not
there, or when it is `~/Hyperspace` itself, and it never overwrites: a patch
the library already has is left alone, and one that differs from this repo's
is listed as `KEPT THEIRS`.

## How one is wired

Every mosh patch but the two-picture ones (`mosh-transfer`, `mosh-crossflow`,
`mosh-lit-transfer`, `mosh-colour-wind`) has one picture in and one out, so it
splices onto any picture cable:

```
in → Composite (a splitter) ─┬─→ Flow ──field──┐
                             └─→ Mosh ←────────┘ → out
                                 ↑ stack   │
                                 └─ Delay ←┘
```

The Composite with nothing over it passes its picture on to both the Flow
and the Mosh. The Mosh's output goes through a Delay into its own stack
port: that is last frame's picture, which it drags along this frame's
motion. On its first frame the stack holds nothing and the Mosh shows the
source, so every mosh starts clean. The moshing needs motion: the scene
turning, a camera, a video channel. `mosh-swirl` puts a Swirl on the field wire between
the Flow and the Mosh.

| Patch | What you see |
| --- | --- |
| `mosh-melt` | The classic. Everything is dragged by what moves now, and a trickle of the source (Refresh 0.01) heals it. A cut melts into the next shot. |
| `mosh-movers` | Only moving things smear (Gate moving). The still parts stay the source. |
| `mosh-freeze` | Only still things mosh (Gate still). Whatever stops leaves its old picture frozen behind it. |
| `mosh-bloom` | Flow Hold 0.92 keeps the motion going after a move stops, so the picture streams on (the duplicated P-frame bloom). Hold 1 freezes the motion. |
| `mosh-blocks` | The codec look: 16 px blocks moved by whole pixels, with the colours parting along the drag. |
| `mosh-sideways` | Turn a quarter turn, so motion shears the picture across the way it moves. |
| `mosh-shadows` | Bright parts stay clean and dark parts mosh: To field puts the source's brightness on Refresh. Wire a Matte or a segment's mask there instead to choose by mask. |
| `mosh-hold-pad` | Hold a button to freeze the motion, let go to follow again: MIDI note 36 on channel 16 (`note:15:36`) presses the patch's envelope's gate and the envelope pushes Flow Hold to 1. Learn your own pad or key onto the envelope's gate to use it. |
| `mosh-swirl` | The melt with its motion bent: a Swirl between the Flow and the Mosh whirls the smear round the middle and lets it wander with drifting noise. |
| `mosh-kick` | Moshes between the beats and comes clean on each kick: the sub band pushes Refresh. |
| `mosh-transfer` | One picture's motion moves another. Two inlets: **motion** into the Flow, **paint** into the Mosh. |
| `mosh-crossflow` | Two pictures' motion added. Two inlets: **paint** is dragged by its own motion plus the **motion** inlet's (a Flow of each, Combine add). |
| `mosh-lit-transfer` | The **motion** inlet's movement drags the **paint** inlet only where the paint is bright (its Flow × the paint's brightness, Combine multiply): highlights smear, shadows hold. |
| `mosh-colour-wind` | The **wind** inlet's red and green push the **paint** inlet sideways and up (To field red/green, scaled small), added to the paint's own motion and slowly swirled. |
| `flow-stretch` | No feedback: the picture displaced by its own motion (Flow into Displace), smeared back along its path. |

`tests/library/test_spawnable_sets.py` reads each one, spawns it through
GRAPH's spawn, and draws it.
