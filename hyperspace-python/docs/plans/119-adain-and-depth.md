# Plan 119: AdaIN, estimated depth, and a depth map from the engine

**Research, nothing built** (2026-12-27). Three questions that follow
[plan 120](120-style-transfer.md): is AdaIN-style transfer useful here, is monocular depth,
and what would it take to have the engine's own depth with every frame.

Marks: **[T]** tested for this plan; **[V]** read in this repo's code; **[O]** read in the paper,
model card or README itself; **[I]** inferred or estimated; **[?]** unknown. Pictures were made on
a CPU with software GL, so no speed here was measured on a target machine.

## 1. The answers

| | Good for here | Not good for |
|---|---|---|
| **AdaIN, and feed-forward transfer** | **Live/live on the Mac**, at about 512×288. Colour and texture from the control, no prompt; its shape too, once it is applied only where the control is lit. **Magenta's network, a relative, does it better than AdaIN** (§2) | A new object or scene. As published, a control on black turns the base nearly black. 960×540 |
| **Estimated depth** | **The base:** a control shape can pass behind and in front of parts of the scene, **in today's engine**, from a baked depth clip (§3) | The control: wrong on wireframes, points and glowing fractals |
| **Engine depth** | Solid, well-formed objects from a depth ControlNet; relighting, fog, displacement | Colour or face patterns: it holds neither |

**Changes to plan 120's order:**

1. **Add D0, first, beside B0:** bake a depth clip of one base and play it. No engine code (§3).
2. **S0 keeps the edge T2I-Adapter first and adds a depth ControlNet as its second look,** in
   place of the brightness one unless the owner prefers that. For one mesh shape `scene.relief`
   can feed it now (§4).
3. **S1 is the road for live/live, with other numbers:** the network Magenta's authors released, at 512×288
   to 768×432, with its change held back by octave (§2). The script for it is ready.
4. **Build the depth port (§4) before P1,** if the owner likes the depth look in S0.

## 2. AdaIN

AdaIN is adaptive instance normalisation (Huang and Belongie, 2017) [S1]; the owner has confirmed
it is what "aidin" meant. It is judged here first for live/live on the Mac.

### Live/live on the Mac

![A moving base and control; AdaIN two ways; Magenta's network on the shape and everywhere](assets/119/live.jpg)

Both pictures move: a generated picture of ferns before the sea with a handheld-like drift, and a turning
marble shape; 12 frames at 15 a second, 1280×720, the networks at 512×288 [T].

**Magenta's network** (Ghiasi and others, 2017 [S7]) turns the style picture into a short vector and
redraws the base by it: AdaIN's idea with the scale and shift learnt at every layer. On our
controls it is the better of the two: a clean, strong pattern that follows the leaves.

| Kept from the last result | none | 0.7, moved with the base |
|---|---|---|
| The base itself | 0.5 | |
| AdaIN, lit part, on the shape | 15.9 | 6.1 |
| AdaIN, in place, with detail | 19.0 | 7.5 |
| **Magenta, on the shape** | **9.7** | **3.9** |
| Off the shape, all of them | 0.4 | 0.4 |

Mean change a frame on the shape, 0–255, with the base's own motion taken out [T].

Five things make it work, all in the script and none needing training:

1. **Read the style from inside the lit part.** From the whole control, Magenta's result also goes black.
2. **Lay the result on the control's shape only.** The rest is the base, untouched and still.
3. **Hold the style:** keep 0.8 of the last frame's statistics or vector.
4. **Settle:** keep 0.7 of the last result, moved along the base's motion. Without it the strokes boil as the
   base drifts. A fast shape may trail a little.
5. **Give back half of the base's fine detail,** lost at the small size.

**What it does not do:** the style is one for the whole shape, so a face's colours do not stay on that face. Only
AdaIN *in place* does that, with more boil and a faint grid.

| Network at | GMAC, both moving | M3 Max, GPU all its own | With the engine using half |
|---|---|---|---|
| **Magenta, 512×288** | 67 | 17–27 ms | 34–54 ms, 19–30 fps |
| Magenta, 384×216 | 39 | 10–16 | 20–31, 32–51 |
| AdaIN, 512×288, control at half size | 80 | 20–32 | 40–64, 16–25 |
| AdaIN, 384×216, the same | 45 | 11–18 | 23–36, 28–44 |
| AdaIN, 960×540, both full (plan 120's S1) | 376 | 94–150 | 190–300, 3–5 |

GMACs are counted [T]; times are estimates [I] from the rates under "Speed" below. "Half" is an assumption, not a reading of a show patch.

- **The risk is the engine's frame, not the network's speed.** macOS gives no public way to put the engine's GPU work
  first (DECISIONS, "The frame thread") [V], so a 20 ms job can delay a 16.7 ms frame. Plan 120's S1 test of the engine's
  p99 decides it.
- **Try the Neural Engine.** Both networks are nearly all convolutions, which suit it, and Depth Anything's 58 GMAC take 25 ms there
  (§3). At that rate Magenta at 512×288 is about 28 ms with the GPU left alone [I]. Whether Core ML puts these layers there is
  unknown [?].
- **Against one-step diffusion for live/live:** about 9 fps on the M3 Max with an idle GPU (plan 120). It invents a new object; this
  repaints the scene. They are two looks, and only this one can share the Mac.

**Run it on real footage** with [`live_style.py`](assets/119/live_style.py): folders of base and control frames in,
a folder of frames for each mode, a comparison sheet and a report out. Its head names the three weight files.

```sh
python live_style.py --base BASE --control CONTROL --out OUT --weights WEIGHTS \
    --modes magenta,magenta-all,shape,detail --settle 0.7
python live_style.py ... --modes magenta,shape --device mps --half --bench 100    # speed, on the Mac
```

`--device mps` runs AdaIN on the GPU and Magenta through onnxruntime's Core ML provider, where it is installed. `ms` in the report
includes scaling and laying a full-size picture, so it is above the network's own time. Tested on a CPU only.

### The look the owner chose, and the network the authors released

**Decided by the owner:** the control is woven through the whole scene, not laid on it as a shape; the larger a feature
of the base, the less it changes; fractals are zoomed out in the engine so their features are small.

- **By octave.** `--octaves` parts the change from the base into five sizes, finest first, each with its own gain. `1,.85,.4,.1,0`
  keeps the sun, the sky's gradient and the dark foreground, and gives the fine and middle sizes to the control. Each gain could be a
  param. It works after any network. **The largest gain must be 0:** the network changes that size several times more than any
  other, so at 0.05 it still came through more than the two sizes below it [T].
- **Detail kept.** `--keep 1` leaves the base's own detail where the network draws none; without it dark foliage goes flat [T].
- **The copy of Magenta's network used above is not the authors' release** [T]: it has 20 residual blocks, theirs has 5, and no weight
  matches. The authors' checkpoint is linked from their README [S7] and runs here in plain PyTorch (`small`, `small-all`).
- **It does under half the work** [T]: 23 GMAC to draw at 512×288 and 3.3 for the style, 26 against 67.

| Authors' network, both moving | GMAC | M3 Max, GPU all its own | With the engine using half |
|---|---|---|---|
| 384×216 | 16 | 4–6 ms | 8–13 ms |
| **512×288** | **26** | **7–10 ms** | **13–21 ms, 48–77 fps** |
| 768×432 | 54 | 14–22 ms | 27–43 ms, 23–37 fps |

Times are estimates [I] on the same rates. This makes 768×432 worth trying on the Mac.

- **Licence:** the Magenta repository is Apache-2.0; its README does not say whether that covers the checkpoint [O].

### Which settings go into the app

Built since as the Style effect (ENGINEERING, "The Style"), which holds the truth from here on.

The look now draws in **two passes** with the authors' network: a medium one at 512×288 with the control read at 256 px, then a
fine one at 768×432 over its result with the control read at 96 px. It replaces the single pass above. Nothing in the control's
layout may show: `--where`, `--press` and `--local` put it across the frame, and the owner refused that.

Each setting was moved alone, on one frame of three clips with one patch. "Moves" is how far the picture goes from the one used
now, as a share of how far that one is from the footage [T]; the range is over the three clips.

**Live: eight knobs, agreed by the owner.** Each is one idea, does something at every value and is safe to drive.

| Knob | What it does | Moves | Now |
|---|---|---|---|
| **Medium**, 0 to 1.5 | How much medium features change; past 1.5 it turns to noise | 71–109% at 0 | 1 |
| **Fine**, 0 to 1.5 | How much small features change | 71–79% at 0 | 1 |
| **Mark size** | Scales both sizes the control is read at together: small gives thin dense lines, large bold shapes. No added cost | 32–68%, each read alone | 256 and 96 px |
| **Colour** | The footage's own colour to the control's | 82–89% at 0 | 1 |
| **Light** | The footage's own light and shade, only its colours changed, to the control's light too | seen on one frame | 1 |
| **Reach** | Only where the footage has detail, to everywhere | 0–115% with the gate off: nothing on a busy clip, the whole sky on an open one | detail over 0.02 |
| **Steady** | How much of the last result is kept, moved by the footage's motion. Shimmer 4.6 at 0, 2.7 at 0.5, 2.1 at 0.75; the footage's own is 2.3 | in time | 0.5 |
| **Freeze** | Keeps the style last read while the footage plays on; the style half of the network then need not run | in time | off |

**Tried and left out:** *Morph*, from one control's style to a second's, works and is a true in-between, but needs a second control
input and `aux` is one; it can come later. *Lean*, the marks taking the control's direction at an angle, does not follow the angle.

**Set up once: Quality**, a choice of drawing sizes. It sets the cost, and it also changes the size of the marks (54–79%), so it is
chosen before a show and not driven.

**The panel**, approved by the owner, drawn by the real side pane from a stand-in effect: knobs two to a row, in three sections.

| Section | Holds | Its word |
|---|---|---|
| Look | Mark size, Reach; Medium, Fine; Colour, Light | safe |
| Time | Steady, a knob; Freeze, a switch | safe |
| Setup, folded | Quality, a picker | always cuts: it changes the marks |

**Already in the app, so not added:** On and Mix (every effect has them); the control's own colour, contrast, zoom and speed (its
patch); a mask by place (Matte and Cut); colour after (Palette, Curve). The control goes into the `aux` port effects have.

**Frozen:**

| Setting | At | Why |
|---|---|---|
| The two largest sizes of feature | 0 | The owner's rule |
| The next size down, in the medium pass | 0.45 of Medium | Moves 13–25%; follows Medium |
| The fine pass's share of medium features | 0.25 of Fine | 7–27%; follows Fine |
| `keep` | 0.7 | 5–41%; at 0 dark areas go flat |
| Finest detail mixed back | 0.5 | 9–12% |
| `sharp` | 0.5 | 4–12% |
| Control read turned four ways, averaged | on | Without it the marks lean the control's way (39–65%) |
| Style strength | 1 | Lower adds texture of its own; Mix, Medium and Fine do the job |
| Style `hold` | 0.5 | Hardly changes the shimmer: 2.72 at 0, 2.68 at 0.5 |

**Dropped:** AdaIN and its modes, the community copy of Magenta's network, the shape mask and its `--lit` and `--close`,
`--where`, `--press`, `--local`, and a copy of the control in each feature (it added shimmer and little shape).

**Not settled:** Mark size was tried on stills with both sizes moved together, not swept live, and no knob was driven by music.
The two passes and the turned reading are about 90 GMAC a frame, 24–35 ms on the M3 Max alone [I]; reading one turn a frame would
save about 10 of them. [`two_pass.py`](assets/119/two_pass.py)
draws the look with these knobs and the quality choice, over folders of frames; it has run on a CPU only.

### AdaIN itself, on still bases

A fixed VGG encoder turns both pictures into 512 feature channels. Each channel of the *content*
is shifted and scaled to the mean and spread of the same channel in the *style*, and a decoder
draws the result [O]. A mean and a spread over the whole picture hold no positions, so the style
picture's shape cannot come through.

![Control; AdaIN as published; then four ways of measuring and applying it](assets/119/adain.jpg)

The base is a photograph, the content; the control is the style [T].

- **As published, a Hyperspace control turns the base nearly black.** Most of the control is black
  ground, and the ground dominates the statistics.
- **Measured on the lit part only,** the base takes the shape's palette and stroke. Still no shape.
- **Applied on the shape only,** the shape appears as a region of the base restyled.
- **Measured in place** (a window about each point, not the whole picture), colours land where the
  control has them. **Adding the control's own feature detail** brings its lines and faces back.
  It is then close to a painted overlay.
- **The other way round** (control as content, base as style) keeps the shape and paints the
  ground a flat grey or tan. The base's scene is lost.

The last four columns are changes made here, not published methods. They need no training and add
almost no arithmetic.

### Against plan 120's approaches

One base, one marble shape turning quickly, five frames 1/12 s apart, seed held. The control itself
changes by 34 a frame on the shape. *Edge lock* is measured with this plan's own script, so
compare it within this table only, not with plan 120's [T].

| | Edge lock | Colour agreement | Change a frame on the shape | Elsewhere |
|---|---|---|---|---|
| AdaIN as published | 0.08 | −0.01 | 1.1 | 0.8 |
| AdaIN, lit part, on the shape | 0.22 | 0.00 | 4.2 | 0.4 |
| AdaIN, in place | 0.23 | 0.02 | 11.3 | 0.5 |
| AdaIN, in place, with detail | 0.27 | 0.23 | 29.6 | 0.7 |
| One-step SD 1.5, edge T2I-Adapter | **0.33** | 0.08 | 25.0 | 6.2 |
| One-step SD 1.5, depth T2I-Adapter | −0.02 | −0.03 | 14.9 | 8.7 |
| One-step SD 1.5, depth ControlNet | 0.02 | −0.03 | 17.6 | 6.1 |

- AdaIN's colour rows are one still; on a vividly coloured shape the last form reached 0.62.
- **AdaIN's scene stays still** where nothing moves; diffusion's shimmers about ten times as much.
- Depth's edge lock is near zero because it ignores the pattern painted on the faces.
- **Look:** AdaIN recolours and strokes what is there. Diffusion makes new material: glass, metal,
  a window onto the sky.

### Relatives

| Method | Finding |
|---|---|
| **WCT** (matches how channels vary together) | Tested at one layer with AdaIN's weights [T]. Stronger strokes, more damage to the base, the same near-black result. Not worth its matrix step |
| **SANet, AdaAttN, StyTr2** (attention) | Not run. 512² took 55 ms (SANet), 112 ms on a P40 (AdaAttN) and 661 ms on a P100 (StyTr2) [O]. No official weights on Hugging Face |
| **Magenta's network** | Run, above. 28 GMAC to draw at 256² and 3.3 for the style [T] |
| **MicroAST** | 0.47M parameters, 0.52 s at 4K on an RTX 2080 [O]. The one to try if Magenta is too slow. Not run: its weights are in its GitHub repository, not reachable from this session |
| **CAP-VSTNet** | Made for steady video, 0.12 s at 1024×512 on an RTX 3090 [O]. Photorealistic: colour only |

### Speed: plan 120's guess

Arithmetic counted [T]; milliseconds estimated [I] from plan 120's anchors of 0.11–0.15 ms a GMAC on
the RX 6900 XT, and 0.25–0.40 on the M3 Max. The upper figure there is the efficiency implied by the AdaIN paper's
15 fps at 512² on a Titan X Pascal.

| Size | GMAC, both pictures | M3 Max | 6900 XT | GMAC, base already encoded | M3 Max | 6900 XT |
|---|---|---|---|---|---|---|
| 512² | 190 | 48–76 ms | 21–29 | 127 | 32–51 | 14–19 |
| 640×360 | 167 | 42–67 | 18–25 | 111 | 28–44 | 12–17 |
| **960×540** | **376** | **94–150** | 41–56 | 251 | 63–100 | 28–38 |

**The guess of 20–30 ms at 960×540 is three to five times too low.** At the chip's rated 14.1 TFLOPS,
376 GMAC is 53 ms with nothing wasted (fast convolution methods can cut that, though rarely to
half in practice). It is about the arithmetic of one-step SD 1.5 at 512².

## 3. Estimated depth

### What exists

| Model | Size | Weights licence | Published speed | Video |
|---|---|---|---|---|
| Depth Anything V2 Small [S2, S3] | 24.8M | Apache-2.0 | **24.6 ms on an M3 Max**, Core ML, mostly the Neural Engine | frame by frame |
| V2 Base / Large | 97.5M / 335M | CC-BY-NC | Large 60 ms on an A100 | frame by frame |
| Video Depth Anything Small [S4] | 28.4M | Apache-2.0 | 9.1 ms a frame on an A100, in batches of 32 | yes; its streaming mode is experimental and less accurate |
| Video Depth Anything Large | 382M | CC-BY-NC | 67 ms, the same way | yes |
| Depth Anything 3 [S5] | 0.08B to 1.4B | Small, Base, Mono and Metric Apache-2.0; Giant CC-BY-NC; Large 1.1 stated two ways | Small 160 fps on an A100, over 32-image scenes | several views at once; streaming in chunks |
| Apple Depth Pro 2, November 2026 [S6] | 24M to 872M | **research only** | Small 13 ms at 640×360, 26 at 854×480, on an M4 Max GPU | yes, one frame at a time |

All [O]. No Depth Anything 4 was found. Depth Pro 2's licence allows "non-commercial scientific
research and academic development" only, which is narrower than non-commercial: a performance is
not plainly covered.

**On our machines [I]:** V2 Small is 58 GMAC at 518² [T], about 10–20 ms on the RX 6900 XT with
overheads. On the M3 Max 25 ms, largely off the GPU the engine uses. That is the useful part.

### On Hyperspace pictures

Rank agreement with the engine's own depth, on pixels that have one; 1 is the same order [T].

| Solid faces: 120-cell / sponge / trefoil | Copies | Faces at 0.35 | Point cloud | Lines | Prism, bloom | Glowing fractal |
|---|---|---|---|---|---|---|
| 0.97 / 0.92 / 0.88 | 0.86 | 0.79 | 0.48 | −0.13 | −0.07 | 0.15 |

It also bends the black ground into a bowl nearer than the shape on wireframes and points (last
row of the picture in §4). **Never estimate the control's depth: the engine knows it.**

### On the base

![Base; its depth; the trefoil at three settings of one matte knob](assets/119/base-depth.jpg)

**The three pictures on the right were drawn by the unmodified engine** [T]: the base on channel A, its
depth picture on channel B, a matte of B, inverted, cutting the scene, and a composite over A. The matte's
**Key** is how deep the shape sits. It is a param, so a fader or an LFO can move the shape through the trees.

- The shape sits at one depth, like a card. Letting a shape pass partly through a tree needs §4.
- **Recorded base:** bake the depth once, with Video Depth Anything on the desktop. Speed does not matter.
- **Live base:** V2 Small on the Neural Engine, 25 ms, through a worker like the dream's. Frame by
  frame it wavered by 1.6 % of its range in a slow pan over a still photograph [T]; real footage is untested.
- **Sync:** two channels do not follow each other (plan 120 §5). Pack picture and depth side by side in one
  file and crop, or wait for channel follow.

### As a control for diffusion

![Control, two depths, and five one-step results](assets/119/depth-control.jpg)

One-step SD 1.5 with Hyper-SD from the same base, t = 600, one seed [T].

- **Depth ControlNet on engine depth makes the best solids.** The trefoil becomes a turned metal
  knot, where edges make a net of its face pattern. Copies become blocks.
- **It finds a faint shape** that the edge detector misses altogether (the marble row).
- **Edges win on lines and on detail inside a shape.** Depth sees a sponge as a cube.
- **Estimated depth is nearly as good on solid faces and useless on lines.**
- **The depth T2I-Adapter is weak:** a pane of glass at best. Depth wants the ControlNet: 7 fps on the
  M3 Max and 9–12 on the 6900 XT by plan 120's table, against 9 and 11–14 for a T2I-Adapter.
- Neither carries colour. Plan 120's colour blend is still needed.

## 4. The engine's own depth

### Today

`scene.depth` is a pin that only a composite's `depth` port takes; any other wire is refused in words
(`graph.wire_error`) [T]. The scene always keeps a depth buffer (`render.SceneTarget`). A readable copy is made on
first ask in a frame (`Scene.depth` → `SceneTarget.depth_texture`), and only a composite asks [V].

![The picture, today's depth, a prototype with faces drawn solid, and an estimate](assets/119/engine-depth.jpg)

| Draw | Writes depth? |
|---|---|
| Lines, points | Only fragments with alpha over 0.25 (`DEPTH_ALPHA`). Half of the lit pixels of a bare wireframe [T] |
| Faces, faint (the default) | **No** [T] |
| Faces, part see-through | Yes where alpha passes 0.25 [T] |
| Faces at opacity 1 | Yes, but only fragments that cover over 0.99 (`SOLID_ALPHA`) |
| **Copies with opaque faces** | **Mostly no.** A copy faded by its layout falls under 0.99 and is left out of the later depth pass too: 15 % of lit pixels had depth [T] |
| Fractals, CPU sorted and GPU additive | The same rules and the same result: their lines, 14 % of lit pixels; all of them at opacity 1 [T] |
| Instances | As the shape or cloud they copy [V] |
| Point clouds | Yes, every dot [T] |
| Hands in the scene | Yes, solid [T] or as lines [V] |
| Effects, guides, media, face patterns | No: they have no geometry [V] |

The opaque-copies gap also affects a depth-aware composite today: what it lays shows through faces
that look solid [I].

**Encoding.** Ordinary perspective depth, near plane 0.05 and far 1000, 1 where nothing was drawn. Every
shape at the default camera falls between 0.982 and 0.990 [T], so raw depth is an almost flat white picture. For
distance: `z = 2nf / (f + n − (2d − 1)(f − n))`, as in `render.LAYER_FS`. For a control map use
1/z between fixed distances either side of the world's origin, near white, ground black. Do not
stretch each frame to its own range: it would pulse, and needs a readback.

**Several scenes** each have their own pass, camera and depth: `scene.2.depth` [V]. **A composite has
none** (`Composite` does not define `depth`) [V]. **Two decks** have a renderer each and mix finished
pictures [V], so their depths never meet; a depth picture on an output crossfades as any picture does.

**Effects move the picture and not the depth.** `Effect.depth` hands on its source's depth unmoved [V], so a
depth-aware composite over a kaleidoscope is misaligned. The cure exists: an effect's slots share one set of
knobs, so depth sent through a second slot moves the same way.

![A kaleidoscope, and the depth through its second slot](assets/119/aligned.jpg)

The overlap of the two outlines was 0.996 [T].

| Effect | Depth through a second slot |
|---|---|
| Kaleidoscope | Aligned [T] |
| Trip warp, swirl, zoom; Displace with the same aux on both slots | Should align: they move by position, or by the aux, not by the picture's content [I] |
| Trail | Needs its own delay on the depth; the result is a smear of depths [I] |
| Bloom, prism, grain | Leave depth out of them: light spreads, the surface stays [I] |
| Flow, mosh, accumulate, dream | No: they work from the picture's content or its past [I] |

### What works with no change

**`scene.relief` is already a picture of the faces' height** and goes into any picture port, so into an effect, an
output, and from there Syphon or NDI. Through a second slot it matched the kaleidoscope at 0.975 [T]. It is
not depth: each copy has its own range, and lines, clouds, hands and fractals are missing (DEBT `relief-mesh-shapes-only`).

### The smallest change

**Let `scene.depth` go into any picture port.** The composite's `depth` port keeps reading the raw buffer. A prototype outside
the repo took **127 added lines in two files**. Its graph, scene, camera, relief, thumbnail and
hidden-edge tests passed unchanged: 578 [T].

| File | Change |
|---|---|
| `render.py` | A `DepthMap` target beside `ReliefTarget`; `_draw_depth_map`: copy the scene's depth, draw the faces solid over it from the scene's `_covers` (depth only), then one pass to grey |
| `graph.py` | A `DepthPicture` node like `Relief`, made only where wired; `wire_error` lets depth into picture ports; a composite asks for the scene itself |
| `graphview.py` | Words, and a check of the thumbnail and hidden-edge rules. The pin is drawn already |
| Docs | ARCHITECTURE's pins; DECISIONS, that depth is a picture |

Drawing the faces solid matters. Without it faint faces, fractals and faded copies have no depth. With it, 96 % or more of
the lit pixels had depth in every look with its faces on [T].

- **Tests:** the wire's rules; one node a scene; nearer is brighter; faint, copied and fractal faces are there; ground is
  black; the composite's depth blend and every golden frame unchanged; aligned through a second slot; GL state left as found.
- **Risks:** a wireframe with its faces off gives only its wires: turn the faces on, however faint. The Menger sponge gives its
  outer cube, because the engine draws the parent cell's faces too [T]. A flying camera needs the window as params. An
  output is 8-bit: 256 steps, enough for a control and coarse for displacement. Multisampled edges carry one sample's depth. Copying
  multisampled depth on the Mac's OpenGL is already in use, but this pass has not run there.

**Cost at 1080p, only while wired [I]:** about 0.3–0.6 ms of GPU on the M3 Max, from about 115 MB of traffic at 400 GB/s
plus the faces drawn again, and about 33 MB of memory a scene. Heavy fractals cost more: their faces are a real part of the frame.

**Reading it back [I]:** a style worker at 512² needs 0.26 MB a frame, one or two frames late through `gpu.LateRead`, about
0.2 ms of CPU. At 1080p, 2 MB as grey or 8.3 MB as RGBA: about 1–5 ms to copy, so not every frame on the frame
thread. Syphon reads nothing back; NDI already reads back late in `NdiOut`.

**As a port, an output and a control:** all three follow from the one change. Wired to an output, it goes out by
that output's `syphon` or `ndi` name; wired to a future `style` effect's aux, it is the control.

## 5. The next steps

| Step | Do | Go on if |
|---|---|---|
| **S1** | On the show Mac: `live_style.py --bench`, then the same beside a running show patch; `small-all` at 512×288 and 768×432 with the octave gains, `magenta-all` beside it | ≥ 15 fps with the engine's p99 unharmed, and the owner likes it on the real footage |
| **D0** | Bake depth for one base clip on the desktop; pack it beside the picture; matte, cut and composite as in §3, Key on a fader | the owner wants shapes inside the scene |
| **S0**, added | Depth ControlNet beside the edge T2I-Adapter, fed by `scene.relief` with one mesh shape | the solid look is worth 2 fps or so |
| **The depth port** | §4 | either of the two above is kept |
| Later | A depth-against-depth cut: the base's depth and the shape's, so a shape passes partly through a tree. The two scales need two knobs, since an estimate has no units | |

## 6. Limits of the tests

- One frame and one seed a cell, two bases (one photograph, one generated), judged partly by eye.
- The live test's base is one generated still, moved: no leaf moves by itself and nothing is uncovered. Real footage will boil more.
- Magenta's ONNX file is a community copy with no licence stated. Before it ships, take the authors' release and read its licence.
- AdaIN's encoder and decoder are community copies on Hugging Face. They gave the expected result on an ordinary
  photograph and flower; they were not checked against the authors' files.
- Not run: any model on a target machine, StyTr2 and the other relatives, Video Depth Anything, Depth Pro 2, or real video as a base.

## 7. Sources

- S1 AdaIN: <https://arxiv.org/abs/1703.06868>. Relatives: SANet <https://arxiv.org/abs/1812.02342>, AdaAttN <https://arxiv.org/abs/2108.03647>, StyTr2 <https://arxiv.org/abs/2105.14576>, MicroAST <https://arxiv.org/abs/2211.15313>, CAP-VSTNet <https://arxiv.org/abs/2303.17867>
- S2 Depth Anything V2: <https://arxiv.org/abs/2406.09414>, <https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf>
- S3 <https://huggingface.co/apple/coreml-depth-anything-v2-small>
- S4 Video Depth Anything: <https://arxiv.org/abs/2501.12375>, <https://github.com/DepthAnything/Video-Depth-Anything>
- S5 Depth Anything 3: <https://arxiv.org/abs/2511.10647>, <https://github.com/ByteDance-Seed/Depth-Anything-3>
- S6 Depth Pro 2: <https://arxiv.org/abs/2611.26603>, <https://huggingface.co/apple/DepthPro2-coreml>
- S7 Magenta's network: <https://arxiv.org/abs/1705.06830>, <https://github.com/magenta/magenta/tree/main/magenta/models/arbitrary_image_stylization>
