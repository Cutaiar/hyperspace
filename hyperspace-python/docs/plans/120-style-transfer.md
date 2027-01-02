# Plan 120: style transfer beside the dream

**The diffusion node is built**: the Transfer effect (ARCHITECTURE, ENGINEERING "The Transfer"). The rest is a design (2026-12-27). The owner wants a base video restyled by a
control video in three modes: **recorded base, live control**; **live, live** at lower
quality, perhaps only where a mask reveals it; and **baked, baked**, for a slow
introduction of high-fidelity work. The starting point was an ADR on real-time SD-Turbo
and SDXS; §2 checks its claims.

Marks: **[T]** tested for this plan with the real weights; **[V]** read in this repo's code
or docs; **[O]** read in the paper, model card or source itself; **[S]** only seen in search
extracts; **[I]** inferred; **[?]** unknown.

## 1. The recommendation

0. **The look has changed (§3, "The control's patterns, found by the base").** Point 1's model stands; its ControlNet on the
   control does not, and `live_style.py` still makes the rejected look.
1. **Start with one-step SD 1.5 and the brightness ControlNet** (`monster-labs` QR). The effect wanted is
   the base's own scene composing the control's picture, not an object laid in it, so edges are out
   (§8). Two rules make it work: **make the control's features small**, and **hold the base's large octaves** (§3).
   No training is needed [T].
2. **The ADR's Path A stands with that swap.** Scaled from benchmarks, the RX 6900 XT gives
   about 9–12 fps at 512² and 17 at 448² (§2); S0 confirms it (§7).
3. **Path B is a training job we can afford.** SDXS is the fastest on a Mac but turns a base to
   fog as shipped. A pilot on 240 examples made here, on a CPU, brought back the scene and most
   of the control, still too soft (§4). Next is about 10,000 examples and a sharper loss.
4. **Bake as well.** Baking has no frame budget and shows which looks are worth having.
   Playing a bake, crossfading to it and revealing it by a mask already work [V].
5. **Prove the live loop over NDI before writing engine code** (§7, S0). Outputs publish NDI
   and channels receive it today [V].
6. **In the engine it is one effect, `style`,** on the dream's pattern: `src` is the picture
   restyled, `aux` the picture that steers it, and the worker sits behind a protocol so it
   can be local or on another machine.

## 2. The models, tested

![Adapters on three one-step models](assets/120/adapters.jpg)

One UNet pass each at 512², on a CPU, with TAESD as the VAE. *Edge lock* is the share of the
control's edges that the output also has, less the share expected by chance: 0 is no control.
Three seeds and two prompts a row [T].

| One-step model | Adapter | Edge lock, mean (range) |
|---|---|---|
| SD-Turbo (SD 2.1) | none | 0.04 (−0.08 to 0.13) |
| | SD 2.1 ControlNet, canny (`thibaud`) | **0.71** (0.63 to 0.78) |
| | SD 1.5 ControlNet, given SD 1.5's own text embedding | 0.16 (0.02 to 0.23) |
| | SD 1.5 T2I-Adapter | 0.10 (−0.04 to 0.26) |
| SD 1.5 + Hyper-SD one-step | none | −0.01 (−0.13 to 0.06) |
| | SD 1.5 ControlNet | **0.76** (0.74 to 0.78) |
| | SD 1.5 T2I-Adapter | **0.50** (0.41 to 0.56) |
| SDXS-512-DreamShaper (SD 1.5) | none | 0.12 (0.05 to 0.16) |
| | its own sketch ControlNet | 0.46 (0.43 to 0.49) |
| | SD 1.5 T2I-Adapter | 0.31 (0.27 to 0.36), and the picture breaks up |

- **IP-Adapter** (judged by eye, one seed): strong on one-step SD 1.5; on SD-Turbo it changes
  the scene but carries none of the reference; on SDXS a tint at full strength.
- **A base frame as the start** (one frame, one seed, noised to t = 500): SD-Turbo and
  one-step SD 1.5 follow it and stay sharp. SDXS-0.9 follows it but comes out soft.
  SDXS-DreamShaper turns to fog.
- **Not tested:** any speed, and adapter strengths beyond 0.5 to 1.5.

The first row's no-adapter picture is also the base frame. The seed for the base-frame test
differs from the one that made the base.

### Distilled models, by family

| Family | One step | Two to eight steps |
|---|---|---|
| **SD 2.1** (text width 1024) | SD-Turbo; SiD-LSG (four checkpoints); SwiftBrush; SDXS-0.9 | TCD LoRA |
| **SD 1.5** (text width 768) | Hyper-SD LoRA; DMD2; SiD-LSG and SiDA; SDXS-DreamShaper | LCM-LoRA; Hyper-SD; TCD |

All of these have weights on Hugging Face [O].

Published scores, COCO-2014, 30k prompts, one table [S14] [O]; lower FID and higher CLIP are
better:

| Model | Steps | FID | CLIP |
|---|---|---|---|
| SD 1.5, undistilled | 50 | 8.78 (CFG 3), 13.45 (CFG 8) | 0.322 (CFG 8) |
| SiDA, SD 1.5 | 1 | 7.89 to 10.10 | 0.304 to 0.321 |
| DMD2, SD 1.5 | 1 | 8.35 | 0.30 |
| SD-Turbo | 1 | 16.25 | 0.335 |
| Hyper-SD, SD 1.5 | 1 | 20.54 | 0.316 |
| LCM-LoRA, SD 1.5 | 4 | 23.62 | 0.30 |

FID mostly rewards variety, so it does not rank looks. DMD2 and SiDA are worth trying under
the same adapters: same UNet, better scores, not yet tested here.

### Adapters made for SD 2.1

| Adapter | SD 2.1 version |
|---|---|
| ControlNet | **Yes.** The authors shipped training code, not weights. `thibaud/controlnet-sd21` has canny, depth, HED, scribble, line art, pose, colour, segmentation and normals; `DionTimmer` has a QR-pattern one; ControlNet-XS has canny and depth [O] |
| T2I-Adapter | **None found** on Hugging Face or in the authors' repository [O] |
| IP-Adapter | **None found**; the authors list SD 1.5 and SDXL only [O] |
| X-Adapter (runs SD 1.5 plugins on newer models) | The paper shows SD 2.1; the released weights are one file, whose scripts run SDXL. It keeps the SD 1.5 UNet running beside the new one [O] |

### How hard training one is

| Adapter | Published recipe [O] |
|---|---|
| ControlNet, SD 2 depth | 200k images, **one RTX 3090 Ti, 5 days** |
| T2I-Adapter | 164k images, 4 × V100, up to 3 days |
| IP-Adapter | 10M image and text pairs, 8 × V100, 1M steps |
| SDXS's one-step ControlNet | training code not released; batches of 1024 to 2048 by accumulation |

So a spatial adapter from scratch is a one-card job, and an IP-Adapter is not. §4 has the
cheaper routes. The ADR's 40–75 hours for a
ControlNet and 25–40 for an IP-Adapter on an RX 6900 XT are below every recipe found.

### Speed on both machines

All frame rates here are estimates [I]: a base frame encoded and decoded with TAESD (132 GMAC),
10 ms of other work, an otherwise idle GPU. GMACs are counted [T].

| Approach | GMAC | M3 Max | RX 6900 XT | Twice the compute / twice the bandwidth: M3 Max | the same: 6900 XT |
|---|---|---|---|---|---|
| SDXS alone | 185 | 15 | 17–22 | +69 % / +10 % | +46 % / +23 % |
| SDXS + T2I-Adapter | 213 | 14 | 16–21 | +69 % / +10 % | +47 % / +22 % |
| SDXS + sketch ControlNet | 258 | 13 | 15–19 | +68 % / +10 % | +46 % / +23 % |
| SD 1.5 alone, or IP-Adapter with a fixed reference | 402 | 9 | 11–15 | +54 % / +17 % | +32 % / +35 % |
| SD 1.5 + T2I-Adapter | 430 | 9 | 11–14 | +55 % / +17 % | +32 % / +34 % |
| SD 1.5 + ControlNet | 544 | 7 | 9–12 | +53 % / +18 % | +31 % / +36 % |
| SD 1.5 + IP-Adapter, moving reference | 569 | 7 | 9–12 | +56 % / +16 % | +33 % / +33 % |
| SD 1.5 + T2I-Adapter + moving IP-Adapter | 597 | 7 | 8–11 | +57 % / +16 % | +34 % / +33 % |

- **RX 6900 XT anchor:** 38 Linux runs in a public benchmark [S15], median 8.8 it/s, best 10.9.
  An iteration is two UNet passes, and the time includes a full VAE decode, so a pass is about
  46–57 ms. That gives 0.11–0.15 ms a GMAC. The runs date from 2023 and 2024. Windows runs
  have a median of 3.6.
- **M3 Max anchor:** the M3 Ultra paper [S5], scaled by GPU cores.
- **The gain columns are a model, not a measurement.** They split GPU time between arithmetic and
  memory traffic by each chip's rated speeds (14.1 TFLOPS and 400 GB/s; 46.1 FP16 and 512 GB/s)
  and count all traffic as reaching memory. The 6900 XT's 128 MB cache absorbs some, so its
  bandwidth gains are upper bounds.
- **At 448² on the 6900 XT**, with stored base latents and the other work on its own thread:
  SD 1.5 + T2I-Adapter about 20 fps, + ControlNet about 17.

### The ADR's other claims

| Claim | Finding |
|---|---|
| Stock SD 1.5 adapters work on SD-Turbo | **No** [T]. The stock loader refuses the ControlNet and the IP-Adapter on shape; the T2I-Adapter loads and does close to nothing |
| Adapter sizes 361M, 77M, 22M; ControlNet about 1.35×, T2I about 1.05× | **Right.** 361M, 77M, 22M; +35 % and +7 % of the UNet's arithmetic [T]. An IP-Adapter's own layers add almost nothing, but a moving reference re-runs its image encoder, 167 GMAC a frame |
| "Latent warp" works on SDXS out of the box | **Doubtful** [T]: see the base-frame result above |
| SDXS at 18–22 fps on an M3 Max | **Optimistic.** 22.7 fps was a 60-core M3 Ultra [S5] [O]. Scaled to 40 cores: 15–16, or about 18 without the encode, with an idle GPU and no adapter [I] |
| SD-Turbo at 10–13 fps on an M3 Max | **Optimistic.** 13.8 on the same Ultra [O]; about 9 scaled [I] |
| 256² saves only 17 % on a Mac | **Right for PyTorch** (95.8 to 79.5 ms) [O]. **Not for CoreML:** in the same paper Tiny-SD fell from 31.3 to 16.4 ms going from 512² to 320². Small live patches may be worth it, at a cost in quality |
| Quantising buys nothing on a Mac; the Neural Engine is slower | **Right** on the Ultra [O] |
| ROCm on the RX 6900 XT | **Likely fine.** AMD's ROCm 10.2 matrix lists the chip, gfx1030, for the PRO W6800 and V620 but does not list the 6900 XT [S9] [O]; TheRock names the card. Several AMD speed libraries leave gfx1030 out [O], so attention may be slow |
| 20–40 fps on the RX 6900 XT | **Too high for the full UNet at 512²:** about 9–14 fps [I]; see "Speed on both machines" |
| Reuse control features at 10 Hz | **Sound for the T2I-Adapter and the IP-Adapter's image encoder**, which see only the control. A ControlNet also sees the noised frame and the timestep [O], so its output goes stale as the base moves [I] |
| Precompute the base's latents | **Small gain:** a tiny VAE's encode is 5 to 6.5 ms on the Ultra [O]. The base could then take no effect, crop or warp first |
| Fixed seed, latent feedback of 0.3, and an EMA; no flow warping | **Matches the Mac paper** [O]; plain EMA there left ghosts on fast movement |

**Left out of the ADR:** the engine shares the Mac's GPU, and macOS gives an app no public
way to rank one process's GPU work under another's (DECISIONS, "The frame thread") [V].
So a frame rate measured on an idle Mac is not the show's.

## 3. The control is Hyperspace's own picture

The owner's scope: the control is the abstract picture this software makes, not camera or
other outside footage.

![Seven approaches on six Hyperspace looks](assets/120/looks.jpg)

One frame each, one base, one seed, one step from t = 600 [T]. The looks are drawn by the real
renderer: bare lines; prism and bloom; marble faces; a kaleidoscope; a glowing Menger sponge; a
soft patterned ball.

| Approach | What it looks like | The base |
|---|---|---|
| ControlNet, soft edges | A solid, finely made object placed in the scene: wire, glass, a window onto another view | Recoloured, sometimes a new ground |
| T2I-Adapter, hard edges | The same shape made of the scene's own light and leaves | Sky kept nearly as it was |
| ControlNet, brightness | No object: clouds and mist gather where the control is bright. Thin lines vanish | Kept, softly rearranged |
| Both ControlNets | Close to soft edges alone. Not worth a second ControlNet | As soft edges |
| IP-Adapter | A hint of the palette, and objects of its own invention in the wrong place | Kept, relit |
| Warp only | Small bends; now and then a new tree | Kept |
| SD-Turbo with SD 2.1 soft edges | A faint, translucent form, duller | Kept, hazier |

Measured, the mean of the six looks. *Light* is how far the change in the picture's brightness
follows the control's.

| | Edge lock | Light |
|---|---|---|
| ControlNet, soft edges | 0.46 | −0.09 |
| ControlNet, brightness | 0.08 | 0.43 |
| Both | 0.41 | 0.32 |

**Every one of them loses the control's colours in place.** Blending the control over the base
(screen, 0.8) before it is encoded brings some back, with no training:

![Control; T2I-Adapter; T2I-Adapter with the control blended in first](assets/120/colour.jpg)

| T2I-Adapter | Colour agreement | Edge lock |
|---|---|---|
| the base alone as the start | 0.06 | 0.48 |
| the control blended over the base first | 0.29 | 0.57 |

Greens and purples still come out as gold. The blend costs one composite node, but the base can
then no longer be encoded ahead of time.

**Flicker.** Five frames, 1/12 s apart, seed and base held still; mean change a frame, 0–255 [T].

| Look, approach | On the shape | Elsewhere |
|---|---|---|
| marble: edges / brightness / both | 13.4 / 4.7 / 11.6 | 4.5 / 1.1 / 3.7 |
| sponge: edges / brightness / both | 11.9 / 4.0 / 10.2 | 4.4 / 1.0 / 3.4 |

With edges the material inside the shape is made afresh each frame, and the scene shimmers though
nothing there moved. Mixing 0.3 of the last latent into the base did not lower this within five
frames. To judge by eye in S0.

**On moving footage.** A handheld 16:9 clip of foliage, sea and sun as the base, 24 frames at 12 fps,
768×448, T2I-Adapter with the colour blend unless said [T]:

- **Outside the shape the picture changes little more than the footage does:** 5.3 to 6.8 a frame against
  4.3 to 4.4, across four approaches. With a moving base the shimmer is mostly hidden.
- **The strength (the starting step) is the main knob.** At 250 to 400 the footage's own plants survive and
  the control's greens and purples come through; from 500 the prompt's plants replace them and the colours
  wash out. The shape holds at every setting from 250 to 750. Start at 250 to 400, not the 600 used above.
- **The prompt sets the material and the world.** The same frame became stained glass, or a coral reef,
  with the shape in the same place.
- **The §4 pilot student is not ready for it:** recognisable, but blurred, and thin lines vanish.
- 768×448 is 1.3 times the pixels of 512², so take a quarter off the frame rates in §2 [I].

### The control's patterns, found by the base

The owner rejected the look in the next section: a ControlNet, brightness or edges, draws the control where it lies in the
frame, so its layout lands on the base at any scale. Shrinking, tiling and scattering it only copy smaller layouts [T].
What is wanted is the control's patterns, large and small, at scales that leave the base's composition alone.

**The way that does it is a look-up in SD 1.5's self-attention** (the decoder's layers), with no ControlNet on the control.
The control is a separate small picture in the base's own colours. Each place of the base takes its keys and
values from that picture, so it finds the pattern that suits it, wherever that lies in the control. The base holds the layout three ways:
the start picture, its octaves (below), and its own brightness through the ControlNet at 0.8.

On one frame of the owner's footage, with a spiral and a Julia set, four steps [T]: foliage becomes fractal curls and
edges, sky and sun stay clear, and the control's layout does not appear.

**Two gates, on the owner's direction,** keep the control's smooth areas out [T, two fractals, one frame]:

- *What is read.* Only control tokens that score as novel are kept as keys and values. Per 8 px cell of log brightness: the
  geometric mean of the energy in four octaves (detail at every scale), times how far the cell's energies and edge
  directions lie from even its nearest quarter of the other cells (unlike the rest). It kept 34 % of the spiral and 69 % of the
  Julia set. Plain local variance kept 42 % and 78 % and looks nearly the same, so it is the cheap fallback.
- *Where it is applied.* The look-up is weighted by the base's own local variance; elsewhere the base attends to itself.
  Without this the first gate fills the sky with debris, since a smooth place finds nothing smooth to match.

Textured area left without fine detail, at 1536×896: 11.4 % and 12.6 % ungated, 3.5 % and 5.3 % gated, the footage 4.9 %.

Alone this gives one small size of pattern: each place looks up by itself, so nothing holds a large curl together, and holding the
base's octaves at full strength on every step cuts mid-sized forms several times over.

**Large curls with their small patterns about them** come from growing the control where the base already bends like it [T]:

- Pieces of the control are cut that hold a whole curl and its surroundings (novel in the middle, room about that, novel round it).
- Each is matched against the base's own form (log brightness, band-passed to the piece's size) at 12 turns, both ways round, and
  placed where it correlates best: about 460 px pieces first, then 260, then 150, at 1536×896, only on textured parts. Matches score 0.5 to 0.75.
- The placed lace, bright on shade over the base's own brightness, is the ControlNet's picture at 1.8. The gated look-up at 0.3 to 0.45
  fills it with small patterns; above about 0.8 it washes the curls out. The octave gains are spread over the steps (each to the power 1/steps).

Two looks, both wanted: *replaced*, over the whole textured area; and *kept*, where the result is held to the base outside the
curls' arms at every step and in the final picture, so the footage's own leaves stay. Faults: in *kept*, the arms often come out as gaps
showing sky; recolouring the control from the foliage alone cured that but lost the curls. It takes about 50 s a frame at 1536×896 on four CPU cores.

**In motion** [T, one clip: 60 frames, 1344×768, a zoom of 9 octaves into the Mandelbrot set's seahorse valley]. The places are found once, carried by
the footage's optical flow, and show the zoom inside themselves, the smaller running further ahead. Each frame starts from the last one, moved by the
footage's flow and by the zoom inside each place, and takes three steps from 500. The smooth sky is held to the footage.

- *Works:* spirals read clearly and stay put, and the picture changes with the fractal, for about 40 frames.
- *Fails:* the last 15 or so slide into rows of plain fern. Two likely causes, not separated: each frame inherits the last one's drift
  toward the prompt, and the stars and small Mandelbrots of the deep end make a weaker map than spirals do.
- *Shimmer:* 8 to 12 a frame, most of it beyond the tracked motion; the footage's own is 2 to 7.
- The map must show arms against the room between them. Lighting all fine detail alike made pale blobs, and the curls dissolved. The one-step model needs about four steps for it: one step breaks the picture, two are

**Toward any base** [T: the owner's footage in motion, a generated street as a still, the same settings and words]. Curls come out as leaves in one, as
brick, stone and car parts in the other. What it took:

- *The prompt describes the control, never the scene:* "intricate fractal spirals, everything curling into ornate spiral tendrils", mixed 0.7 (0.6 after the
  first frame) with "a detailed photograph". A prompt naming ferns had been giving both the leaves and the curl. With the neutral prompt alone
  the curls go; with the control's alone the room between them goes flat.
- *Material comes from the base's own frame,* read into the same self-attention at half size, textured parts only, at 0.5.
- *Light comes from the base:* arms and gaps are drawn within the brightness range near them. Fixed levels made white cut-outs.
- *Drift is stopped* by mixing 0.22 of the base's latent into each frame's start. 72 frames, 7½ octaves: spirals are as clear at the end as
  at the start, at 6 to 9 a frame.

Weak in the middle third, frames 25 to 48, where the zoom crosses dense wheels with no arms: it reads as plain foliage. ControlNet 2.4, look-up 0.4, about
40 s a frame at 1344×768 on four CPU cores. Not tested: bases with little texture, controls without spirals.

**A built scene breaks those settings** [T: a crane emptying its bucket, 72 frames, the same control]. Unchanged, they lose the bucket and the crane's
arm and leave white cut-outs. The fern footage hid it: its composition is little more than a skyline. What kept the scene:

- *Repaint only the arms and the shade beside them* (about 0.6 of the frame); the rest is the footage. Holding the larger octaves harder was not
  enough, nor was starting from 600.
- *Brightness and colour from the surface underneath:* the base with its texture filtered off and its edges kept.
- *Material from nearby only:* the look-up into the base's frame falls off with distance, 0.09 of the width.
- 64 places in four sizes, down to 80 pixels; the control's words alone as the prompt; ControlNet 3.0, look-up into the control 0.1.

The scene and the falling mud stay readable for all 72 frames, and the dense middle of the zoom shows as small wheels. Faults: curls look
laid on rather than grown, in one furry texture; places whose piece has no clear arm leave pale flat patches; shimmer, 10 to 13 a frame where
the footage has under 5. These settings are not yet run on the ferns, where an earlier form of them was much milder than the full repaint.

**The control suits the base** [T: the same 72 frames of the crane, controls out of the engine]. A spiral on a built scene looks stuck on. The Sierpinski
tetrahedron (`frac_dive` 0.7, `frac_detail` 0.45, almost no turn) becomes trusswork that ties into the crane and barge and stays legible to the last
frame. The Vicsek cross is boxier but its large pieces blur into slabs; the Menger sponge gives posts and beams, faintly; nested squares repeat
the stamped look. What a control drawn in lines needs:

- *Lines made into struts:* the nearer, brighter lines only, widened to 1/36 of the piece. Dense detail fills into plates.
- *The control's own flow carries the picture,* not an assumed zoom: a shape with depth moves by parallax. Agreement between maps a frame
  apart rose from 0.1 to 0.7 to 0.8, along with less detail and a slower dive. At 0.1 the struts were gone within four frames.
- *The prompt names the control's geometry:* "everything built from triangular trusses and struts, triangles inside ever smaller triangles".

Faults: shimmer is worse than the spirals', 19 to 23 a frame where the footage has under 5 (theirs 10 to 13); struts look like weathered timber
and are part transparent over the trees.

**The pattern's size follows the scene's distance** [T: the same 72 frames]. Large lattices look unnatural on a scene filmed from far off.
Pieces of about 75, 53 and 40 px at 1344 wide sit on the barge and pier like timber bracing. What it took:

- *Rendering at 1984×1152.* At 1344 pieces this small vanish: the strut is finer than the model can draw.
- *Up to 220 places,* each kept only where the pattern fits the base (score 0.12 or more), and a wider repainted band beside each strut.
- *Shimmer about halves.* Change a frame with the footage's motion taken out, all at 1344 wide: footage 4.2, this 10.3, the large
  lattice 19.6, the spirals 11.9. Part of that is that less is repainted: 9.7 from the footage on average against 22.0.
- *Cost:* about 2 min a frame on four CPU cores. Not timed on a GPU.

Faults: the nesting is hard to read at this size; some struts come out as loose shards, or change from one frame to the next; faint mesh
shows in the trees mid-clip; the bracing thins out over about the last ten frames. The cause of that is open: the part of the control
the places look through loses half its lines there (0.23 to 0.11 of the area), yet the first frames have as few and are full of bracing.
Not tried: each place following a busy part of the control.

**What the prompt must say** [T: one crane frame, 1344×768, four passes, three controls out of the engine]. Above, the prompt described the
control. Described as the footage alone ("a crane barge ... at an old timber pier, parked cars, red roofs"):

- A control of boxes comes out as boxes, in the pier's own timber, and sits in the scene better than anything before it.
- Triangles come out in part: long diagonals hold, small ones turn into the scene's upright posts. ControlNet 4.2 for 3.0 does not mend it.
- A spiral fractal does not come out: its curls turn into planks and blocks. With "spirals" in the prompt they are there.
- One prompt covers the whole frame: at 768×448 pieces on the trees and the bucket turned into houses, which the prompt named.

So words about the control are not needed where the scene has forms like it, and make the difference where it has none.

**Each setting moved alone** [T: one crane frame, the prompt still naming trusses]. Worth a control: how hard the ControlNet pulls, how wide
a band is repainted, how much of the control a piece shows, the look-up into the control against the base's own, the pieces' size, the spread of
sizes, and their number, which stops mattering once the textured area is full. Not worth one: the fit threshold (no change at 0.3), the colour kept,
the light range and the first pass's strength (both act as a weaker pull), the seed.

Footage with a fast camera needs places found again as they leave the frame; people need a mask that holds them to the footage. Neither is built.
Recorded or baked use comes first: no speed has been measured on a GPU. No training is needed.

### Rejected: composing the control out of the base

The wanted effect, on the same clip, with full-screen Mandelbrot and Julia pictures from the engine's own
effect [T]. The sky's part of the fractal becomes clouds, the foliage's part becomes leaves.

- **Strength 800, weight 1.5** make it read. At the 600 and 1.2 used in the tables above it is barely there.
- **Make the control's features small.** At full size a fractal's biggest shapes take over the frame. Two steps, both needed:
  - *Zoom out in the engine* (the `mandel` effect's `zoom`), which keeps the detail and makes no copies. Alone it is not
    enough: a fractal has shapes of every size, so zooming out only brings new large ones into the frame.
  - *Take the large shapes out of the control* (`--fine`): each point is set against its surroundings, so forms over about
    112 px go and the contrast evens out. Over six zooms of three fractals, how far the result's small features follow the
    control's rose from 0.22–0.61 to 0.46–0.69, up in each; most where the control has big flat areas.
  - For a picture that cannot be zoomed out, `--shrink` fills the frame with mirrored copies. At a quarter they show.
- **Hold the base by octave.** The change from the base is parted into octaves in the latent, and each is let through
  by 1, 0.85, 0.5, 0.2, 0.05, finest first. Features of 16–32 px keep over 0.9 of their change, 128 px 0.56, 384 px 0.19.
  The sun, the sky's gradient and the dark foreground come back, and the scene's largest forms match the
  footage at 0.97–0.99. It costs almost nothing: under 2 ms at 256² on a CPU.
- **Steadiness,** change a frame over 24 frames: mirrored copies 2.5 to 3.4; zoomed out with the large shapes removed
  3.4 to 6.6. The footage's own is 4.7, and the zooming fractals' 10 to 13.
  The fractal's speed is the lever: the spiral at 800 fell from 6.1 to 3.8 with its zoom at a third of the speed. Strength
  500 is not steadier: 4.8 on the slow spiral over 4 s against 3.6 at 800 and the footage's 4.3, by eye because more of the
  footage's own movement and detail comes through.
- **Strength trades the control against the scene.** One frame, two fractals, seed fixed:

  | Strength, weight | Follows the control's small features | Near-black area (footage 0.1 %) | By eye |
  |---|---|---|---|
  | 800, 1.5 | 0.61, 0.61 | 2.4 %, 2.0 % | strongest fractal; plants and some sea replaced |
  | 650, 1.5 | 0.48, 0.52 | 0.9 %, 1.0 % | between the two |
  | 500, 2.0 | 0.47, 0.51 | 0.3 %, 0.9 % | the shapes still read; horizon, sun and yellow fronds are the footage's; fainter in the sky |

  Halving the control's darks instead, at 800, cuts the gaps as well but costs more of the fractal (0.43, 0.48).
- **What it still does not do:** keep the footage's own plants. Fine detail is made new from the prompt.

**The engine knows its own lines, faces and depth.** It could send those as the control in place
of an edge detector's guess from the picture. Not built, not tested.

## 4. Training on what we can make

**The renderer is the dataset.** 121 shapes, 17 face patterns and 52 effect files, at 0.1–0.2 s a
frame on a cloud CPU [T]. No outside pictures are needed: a teacher that already works (SD 1.5 with
its adapters) makes the answer for each control. SDXS was itself trained this way, from prompts
and pictures made by other models [O].

### The pilot

The student is SDXS-DreamShaper with a rank-32 LoRA (11 M) and the T2I-Adapter (77 M), reading the
control's brightness. The teacher is one-step SD 1.5 with the brightness ControlNet. Examples took
2.4 s each and steps 4 s, on four CPU cores [T]. 600 steps of two, plain squared error on the latents.

![Base, control, teacher, SDXS untrained, after 24 examples, after 240](assets/120/pilot.jpg)

Nine unseen Hyperspace controls with unseen prompts. About a quarter of the training controls were
smooth noise.

| | Error | Sharpness, teacher = 1 | Follows the control (teacher 0.46) |
|---|---|---|---|
| untrained | 0.358 | 0.05 | −0.01 |
| 24 examples | 0.226, rising from 0.206 | 0.56 | 0.37 |
| **240 examples** | **0.170**, still falling | 0.52 | **0.41** |

- **It learns from very little.** 24 examples are memorised; 240 still help at the last step.
- **It is too soft.** Squared error rewards averages, the likely cause [I]. pix2pix-turbo, which also
  trains a one-step model on pairs, adds a perceptual and a GAN loss [O].
- One run each, one noise pattern, no motion.

### Published results at a small scale

| Work | Data | Result [O] |
|---|---|---|
| CtrLoRA [S16]: a LoRA on a pretrained SD 1.5 base ControlNet | 1,000 pairs, 0.17 to 0.83 h on an RTX 4090 | line art LPIPS 0.305, against 0.622 for a ControlNet trained from scratch on the same 1,000. Weights are out |
| pix2pix-turbo [S17]: SD-Turbo | cut from about 28,000–37,000 to 1,000, 100 and 10 images (unpaired) | "slight increase in FID", structure "largely unchanged" |
| ControlNet | 1,000 | "does not collapse" |

### The next runs, and their cost on the RX 6900 XT

Estimates [I]: counted GMACs at 0.11–0.15 ms each, a training step taken as three forward passes,
and the whole tripled for image losses. Not checked on the card, nor whether batch 8 fits in 16 GB.

| Run | Data | Make it | Train it |
|---|---|---|---|
| **T1** SDXS student, sharper loss, colour in | 10,000 Hyperspace controls, bases from the owner's own footage and from prompts | about 0.5 h, 2 GB | 10,000 steps of 8: 5–7 h |
| **T2** the same, for steadiness | 2,000 clips of 8 frames; the loss also compares neighbouring frames | about 1 h | one more night |
| **T3** only if SD 1.5 needs a control it lacks | 1,000 pairs, CtrLoRA | minutes | about an hour |

**Go on from T1 if** sharpness passes 0.8 of the teacher's, and the owner prefers it to the teacher at
the higher frame rate. The prize is SDXS with a T2I-Adapter at about 14 fps on the M3 Max and 16–21 on
the 6900 XT, against 9 and 11–14 for SD 1.5.

A student copies its teacher's look, faults included, so choose the teacher by eye in S0 first.
It should be the brightness ControlNet with the control's large shapes removed and the octaves held (§3): the pilot's teacher, set better.

## 5. What each mode needs

| Mode | Runs on | Method | Missing today |
|---|---|---|---|
| **Baked / baked** | the desktop, overnight, or a rented GPU | Wan 2.1 VACE: control video plus a reference picture. The 1.3B is 480p; the 14B does 720p but its weights are about 32 GB [S11], so not whole on a 16 GB card | the video proxy's size cap; locking a bake to its base |
| **Recorded / live** | the desktop over the LAN | one-step SD 1.5 with a T2I-Adapter or ControlNet, and an IP-Adapter for colour | the worker and the effect |
| **Live / live** | the Mac | the SDXS student (§4), small and only where a mask shows it; feed-forward transfer is [plan 119](119-adain-and-depth.md)'s | the same effect, a local backend |

**A mask does not make the network cheaper by itself.** It saves work only if the engine
stops submitting while the mask is empty, or crops to the mask's bounds. Both are worth
building. The cut and composite after it exist [V].

**The ADR's "latent warp" needs no latent code:** wire Displace before `style`.

### Baked playback: two gaps

- **Resolution.** Files are capped at 1920×1080, and a clip of 10 minutes or less is read,
  after its first open, from an MJPEG proxy of at most 1280×720 (`proxy.MAX_SIZE`,
  `VideoSource._run`) [V]. A high-fidelity bake needs a per-clip "no proxy", encoded
  all-intra so scrubbing stays quick.
- **Sync.** Each channel has its own transport and none follows another [V]. To bring a look
  in slowly, bake two to four strengths from one seed and crossfade. Without engine work,
  pack them in one file as a grid and crop: they cannot drift. The proper fix is a channel
  that **follows** another's playhead.

## 6. The live design

**The owner's design for the diffusion node,** separate from Style: a file in a media channel is prepared once, its frames' latents and
whatever else the control does not touch kept beside it, with a prompt that says what the footage shows; then a patch plays into it live. What
preparing saves [T, on a CPU]: the base's own passes and encoding, about a third of a frame at 768×448 with two passes, a fifth at 1344×768 with four.
The passes that carry the control stay. One pass gives blobs; two give timber, rougher than four. Two at 768×448 come to about 4 to 5 fps on
the RX 6900 XT, 6 to 8 without the look-up into the control, by §2's rate [I]. Not tried: carrying the picture between results by the footage's stored motion.


The Style effect is in the app with [plan 119](119-adain-and-depth.md)'s feed-forward network. What follows is the design
made before it, for diffusion; ARCHITECTURE says how the effect and its worker are built.

```text
base ──► src ┐                        ┌► composite ► output
             ├► style (effect) ───────┤
control ► aux┘    │   ▲               └► cut (mask) ► …
                  ▼   │ newest result, with its index
            StyleSource (protocol): local process | desktop over the LAN
```

- **The effect:** `shaders/fx/style.glsl` with `// @hook style` and a Python half,
  `stylehook.py`, on `dreamhook`'s shape: pull the newest result, submit when free, draw.
  A hook runs after `aux` is bound (`FxChain.run_one`) but is not handed that texture, so
  `hook.run`'s arguments must grow [V].
- **The worker is a process, not a thread.** It keeps model code off the engine's
  interpreter lock, a crash does not end the show, and a remote host is the same thing at
  another address. pyzmq is already a dependency.
- **The message:** both pictures in one job, with an index, the knobs and the deck's lend
  count. Newest wins; nothing queues. Prompts are encoded on change only.
- **No waiting GL calls:** `gpu.LateRead` and `gpu.upload` from the start. The dream's own
  round trip still waits twice a step (DEBT `dream-picture-round-trip`); fix it with the same
  code.
- **One holder, lent between decks,** as `deck.Fade.lend` does for the dream. The dream and
  a local `style` do not run at once until a benchmark says they can.
- **Lateness.** The result is some frames old, so laying it over the live control
  misregisters. Give the live path a Delay, or for a recorded base submit the frame that will
  be showing when the result lands: base late by zero, control late by the round trip.
- **Losing the host:** hold the last result, then pass the picture through, said on the node.

## 7. The order, with a stop at each step

| Step | Do | Go on if |
|---|---|---|
| **B0** bake by hand | Record a control pass; run VACE 1.3B on 5 s of base at two strengths; play it in a channel, faded and masked | the look is wanted on stage |
| **S0** live over NDI, no engine code | A patch puts base and control side by side on a second output (1024×512, so the pair cannot slip); a script on the desktop restyles and sends back `ndi:` into a channel. Log UNet ms, fps and knob-to-eye ms | ≥ 12 fps, ≤ 200 ms, and it is worth performing |
| **T1** the SDXS student (§4) | On the desktop overnight, copying the S0 look the owner picked | sharpness ≥ 0.8 of the teacher's, and preferred by eye |
| **P1** the effect | `style`, its protocol, a numpy fake for tests, one backend: S0's | `bench.py` and `bench_hw.py` clean on the show Mac |
| **P2** the second backend, mask gating and crop | | |
| **P3** channel follow, and the proxy opt-out | Can come first if B0 wins | |

**S0's script is `tools/diffusion_bench/live_style.py`:** `bench` times each part, `files` restyles a pair of videos,
`live` takes the pair in by NDI and sends the result back. It has run only on a CPU, with NDI between processes of one
machine [T]. On the desktop: a ROCm build of PyTorch, then `bench` first. Without the frame rate, try 448² first.

If S0 is worth performing but misses its frame rate, train the SDXS student (T1, §4). Past that, an
NVIDIA GPU, rented or on the LAN:
2026 streaming editors report 24 fps at 1280×704 on an RTX 5090 [S12], and 27–30 fps on an
RTX 3090 Ti but 0.5–1.0 s late [S13]. The protocol does not change.

## 8. The owner's decisions

1. **May a show depend on the desktop?** *Recommended:* yes for recorded/live, with a baked
   fallback in the next bin slot. If no, live diffusion is out.

Decided: brightness over edges, since composing the control out of the base is the effect and edges look like a
depth-driven displacement; the control's features are made small before they are applied, fractals by zooming out in the engine; the larger an octave of the
base, the less it changes. The control is Hyperspace's own abstract picture, not outside footage. This is an art project with no commercial shows, so non-commercial weights (DMD2,
SwiftBrush) are open to use.

## 9. Sources

- S1 <https://huggingface.co/stabilityai/sd-turbo>
- S2 ControlNet: <https://github.com/lllyasviel/ControlNet>, <https://arxiv.org/abs/2302.05543>
- S3 T2I-Adapter: <https://arxiv.org/abs/2302.08453>; IP-Adapter: <https://arxiv.org/abs/2308.06721>, <https://huggingface.co/h94/IP-Adapter>
- S4 SD 2.1 ControlNets: <https://huggingface.co/thibaud/controlnet-sd21>, <https://huggingface.co/DionTimmer/controlnet_qrcode-control_v11p_sd21>, <https://huggingface.co/CVL-Heidelberg/ControlNet-XS>
- S5 <https://arxiv.org/abs/2605.16259>
- S6 SDXS: <https://arxiv.org/abs/2403.16627>, <https://huggingface.co/IDKiro/sdxs-512-dreamshaper>
- S7 X-Adapter: <https://arxiv.org/abs/2312.02238>
- S8 Distilled weights: <https://huggingface.co/tianweiy/DMD2>, <https://huggingface.co/UT-Austin-PML/SiD-LSG>, <https://huggingface.co/UT-Austin-PML/SiDA-LSG>, <https://huggingface.co/thuanz123/swiftbrush>, <https://huggingface.co/h1t/TCD-SD21-base-LoRA>
- S9 <https://rocm.docs.amd.com/en/latest/compatibility/compatibility-matrix.html>, <https://github.com/ROCm/TheRock>
- S10 <https://huggingface.co/ByteDance/Hyper-SD>
- S11 <https://github.com/ali-vilab/VACE>, <https://docs.comfy.org/tutorials/video/wan/vace>
- S12 <https://arxiv.org/abs/2605.30409>
- S13 <https://arxiv.org/abs/2606.05981>
- S14 <https://arxiv.org/abs/2505.12674>, table 5
- S15 <https://github.com/vladmandic/sd-data>
- S16 CtrLoRA: <https://arxiv.org/abs/2410.09400>, <https://huggingface.co/xyfJASON/ctrlora>
- S17 pix2pix-turbo: <https://arxiv.org/abs/2403.12036>
