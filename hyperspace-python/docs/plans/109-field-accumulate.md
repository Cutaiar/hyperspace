# 109 — a field that builds up: Accumulate, or a Delay that carries fields

**Status: option A built** (`accumhook.py`, `shaders/fx/accumulate.glsl`,
`spawnable/forces/force-gravity.json`), with Reset as a Mode choice (build,
freeze, empty: an effect file has no trigger param) and the step's gain the
exact integral of the decay. Option B not built. What follows is the sketch
as written. The force patches (`spawnable/forces/`) add
a push to a vector field once a frame. That is wind or a current. Gravity is
an acceleration: the push has to build up in the field, frame after frame,
so a field needs to remember its last value. This note sketches the two ways
to give it that memory and compares them.

## What the graph can do today (measured)

A Delay is a picture node: a half-float RGBA pair (`render.DelayPair`), its
output `IMAGE`. A field wired into it reads as the grey promotion
(`graph.FieldPicture`: 0.5 + 0.5·x, clamped to 0 … 1), and comes back as a
field through a To field (red/green, signed). So this loop wires and runs:

```
Delay ─► To field (rg, signed) ─► Combine (add) ─► Delay
                    Line (down) ─► Scale (× g) ─┘
```

Run headless at 160×120, 60 frames a second, from a zero field:

| g per frame | after | read back | ideal |
| --- | --- | --- | --- |
| 0.005 | 120 frames | −0.639 | −0.600 |
| 0.005 | 267 frames on | −1.000, stuck | −1.33, −1.67, −2.0 |
| 0.0005 | 240 frames | −0.231 | −0.120 |
| 0.0002 | 240 frames | −0.114 | −0.048 |
| 0 | 240 frames | 0 (holds) | 0 |

Three faults, all from carrying a field as a picture:

1. **Clamped at ±1.** The grey promotion clips, so a speed past one frame
   height per 1/60 s stops.
2. **Biased.** Half float has about 11 bits of mantissa: near 0.5 one step
   is ~0.0005 of grey, ~0.001 of field. Each round trip rounds the moving
   value by about half a step the way it is moving, so a weak push builds
   up 2–2.4× too fast. That is the range gravity lives in.
3. **Frame-rate bound.** The loop adds g once a frame, not once per 1/60 s,
   so it falls twice as fast at 120 Hz.

The loop also passes through a cover refit and LINEAR sampling
(`Delay.paint`), which is harmless at one size and blurs at another.

## Option A — an Accumulate field node

A new effect file, `shaders/fx/accumulate.glsl`, `// @makes field`,
`// @takes image field`, with a Python half (`// @hook accumulate`), as Flow
has `flowhook.py`. The hook keeps a float32 ping-pong pair per instance at
the field's size. Each chain frame:

```
s = dt / (1/60)                                  # FxChain.dt, in sixtieths
v = held(uv − Carry · held(uv) · s)              # last frame's, optionally carried along itself
v = v · Keep^s + in(uv) · s                      # damp, then add this frame's push
v = v · min(1, Limit / |v|)                      # a speed limit (none at Limit 0)
```

```glsl
// @label Accumulate
// @family field
// @makes field
// @takes image field
// @hook accumulate
uniform float u_keep;   // @param 0 1 1 "Keep" How much of what it holds it keeps each 1/60 s: 1 builds up forever, below 1 settles at a top speed.
uniform float u_limit;  // @param 0 4 0 "Limit" The most it may hold, frame heights per 1/60 s; 0 no limit.
uniform float u_carry;  // @param 0 1 0 "Carry" Moves what it holds along itself, as a fluid's speed moves with it.
uniform int   u_reset;  // @param trigger "Reset" Empties it.
uniform sampler2D u_held;   // last frame's, set by the hook (unit 2)
uniform float u_steps;      // dt in sixtieths, set by the hook
```

What it gives:

- **Gravity:** Flow → Combine (+ force-fall's push) → Accumulate → Mosh.
  Keep 1 and the speed grows steadily. Keep 0.95 gives a terminal velocity,
  g·s / (1 − Keep): rain instead of a stone.
- **Wind that gusts and dies:** an LFO on Keep.
- **A held swirl:** Swirl in, Keep 0.98, Carry 1, and the whirl drifts along
  itself and fades.

Cost: one hook module, of the order of 150 lines on the model of
`flowhook.py`. It keeps the textures on the chain, never at module level,
holds a pair per instance, and is dropped on hot reload. Add a GLSL file, the
`fx.HOOKS` entry, and tests: build-up at 60 and 120 Hz agree, Keep's terminal
speed, Limit, Reset, a first frame from zero.

## Option B — a Delay that carries fields

The Delay's type is taken from what is wired into it. A field in makes the
pair float32 RG at the field's size, NEAREST, never refit by cover, and the
Delay's output a `FIELD`. Then the same loop as above works without the
round trip:

```
Delay (field) ─► Combine (add) ─► Delay
  Line ─► Scale ┘
```

What it costs, by the code:

- `Delay.OUTPUT` is a class constant (`IMAGE`), and the build type-checks
  wires by it (`Node.__init__`, `wire_error`). An output type that depends
  on the input wired in is new to the graph: `build_graph`, `read_graph`'s
  notes, the editor's cable colours and the splice-by-type rule all read it.
- `DelayPair` is half-float RGBA, cleared to transparent black, with a refit
  target `<name>#fit`. A field pair needs a second format and no refit.
- The stack (`stack.DelayStack`) is a half-float texture array within a
  1 GiB budget, read by Read and Trail as pictures. A field delay's stack
  is float32 (twice the bytes) and needs field-reading readers, or else it
  is refused for field delays.
- It still adds once a frame (or at the delay's own rate, `delay.<n>.every`),
  so fault 3 stays: build-up depends on the frame rate unless a Scale on
  the loop is driven by dt, which no control offers.
- Damping, a limit and carrying along itself are each another node on the
  loop (Scale ×, a clamp that does not exist yet, a field warp that does not
  exist yet).

What it gives that A does not: **any** field recurrence. A field that
remembers its last value can be patched into a decay, a smear or a
reaction–diffusion, not just a sum.

## Side by side

| | A: Accumulate | B: field Delay |
| --- | --- | --- |
| Fixes the clamp and the bias | yes (float32) | yes (float32) |
| Same at 60 and 120 Hz | yes (dt in the hook) | no |
| Damping, limit, carry | knobs | more nodes, two not yet written |
| Precedent in the code | Flow's hook and its Hold | none: a node's type from its wiring |
| Touches | one new effect file and hook | graph typing, `DelayPair`, the stack, the editor |
| General | one recurrence (a sum with decay) | any recurrence |
| Patch for gravity | 4 nodes | 4 nodes plus a dt workaround |

## Recommendation

Build **A** first. It answers the force patches directly, its knobs are the
ones a performer reaches for (Keep, Limit, Reset), it is correct at any frame
rate, and it follows a pattern the code already has. Keep **B** for when a
second recurrence is wanted that A cannot express. At that point the work on
how a node's type follows its wiring should be done on its own, with the
editor and the splice rules, not to get gravity working.
