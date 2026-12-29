# Picture-transport spike (plan 104, P0.3)

**Status: measured on the owner's Mac (Apple M3 Max, macOS 26.6), every cell
of both runs complete.** S1 is the choice for all three pictures. A second
panel adds no render-side picture work under S1, S2 or S3. P3.2 is sized
**M**. The Linux run below proved the harness and says nothing about the
Mac's GPU.

Tags: [M, Mac] measured on the owner's Mac, [M, Linux] measured in the cloud
container, [I] inferred.

## The question

Once the control window runs as its own process on the same Mac, how do its
pictures cross, and what does that cost the render side?

| Picture | Size | Rate | Direction |
|---|---|---|---|
| `onair`: the ON AIR inset and the GRAPH backdrop (one picture, output 1's) | output, 1920×1080 | 60 Hz | engine → panel |
| `thumbs`: 40 node thumbnails, one atlas of 8×5 cells of 192×108 | 1536×540 | 15 Hz | engine → panel |
| `graph`: `panel:graph`, the GRAPH canvas | canvas, 2560×1440 | 60 Hz | panel → engine |

The options (plan 104 §3.7):

- **S1, Syphon.** The engine sends with the app's own
  `media.publish.SyphonOut` and receives with the app's own
  `media.syphon.SyphonSource`; thumbnails go as one atlas.
- **S2, raw IOSurface.** The sender makes a global IOSurface and sends its id.
  Output 1's picture and the canvas are blitted into it each frame;
  thumbnails are drawn straight into an atlas that *is* the surface, so they
  cost no copy at all. The receiver looks the id up and binds the surface to
  a rectangle texture.
- **S3, shared memory with readback**, the baseline. The sender is the app's
  own `media.publish.NdiOut` (two pixel-pack buffers taken in turn, the send
  on its own thread) writing into shared memory instead of NDI. The receiver
  copies the newest slot out and uploads it.
- **none**: nothing crosses. Every option is measured against it.

On every receiving end, the picture becomes a texture through the app's own
`media_tex.MediaTextures`: a blit of the rectangle texture (S1, S2) or an
upload (S3), mipmaps included.

## How it is measured

The harness is `tools/picture_spike/` (its module docstrings say how each
part works). Each cell of the matrix {none, S1, S2, S3} × {1, 2 panels} runs
as fresh processes: an engine and one or two panels, each with its own GL
context (a hidden GLFW window, as the app's root window), talking over a Unix
socket only to set up and to hand back what they measured.

- **The engine** draws output 1 with the real `Renderer` (a 24-cell with its
  faces patterned, wired shape → scene → every output), draws 40 thumbnails
  into the atlas every fourth frame, sends both, and receives reader 0's
  canvas. It runs at 60 Hz, paced as the app is.
- **Render-side GPU time**: a `render.PassTimer` pass each for `pub.onair`,
  `pub.thumbs` and `in.graph` (the canvas received and made a texture). The
  whole-frame figure is every pass plus the renderer's own nodes' medians.
- **The render thread's CPU time**: `time.thread_time()` around the frame,
  and the process's CPU time a frame over all threads (S3's sender threads
  count there).
- **Latency**: every picture carries its frame number as a colour in each
  corner. A receiver reads the stamp of the texture it made, a few frames
  late through pixel-pack buffers so it never waits on the GPU, and the
  latency is the time from the send to the receiving frame that first held
  that frame. Both sides use the system-wide monotonic clock.
- **A second panel**: the same cell with two readers. Only reader 0 sends a
  canvas.

Measured over 600 frames a cell after 120 frames of warm-up, the matrix twice,
the medians over the two.

**On the Mac the matrix runs twice, timed two ways**, because Apple's OpenGL
time queries count draws only: a clear, a blit, a pixel-pack readback, a
texture upload and mipmaps all read 0.0000 ms there (checked one by one at
2560×1440 against wall time around `glFinish`). Every transport pass is
made of exactly those, so a time query reads 0 for all of them.

- **The query run** (`--timing query`, the default): the frame runs
  pipelined, as the app's does. Frame CPU, process CPU and latency come
  from this run. Its GPU columns are 0 for every transport pass, so they
  are not used.
- **The finish run** (`--timing finish`): each pass is timed as the wall ms
  from a `ctx.finish()` before it to one after it (`common.FinishTimer`),
  so it counts the GPU's work plus the CPU's to issue it, with a floor of
  about 0.002 ms (the `none` rows). The pass costs come from this run. Waiting on the GPU twice a pass
  serialises the frame, so this run's latency and frame CPU are not the
  app's.

## Running it on the Mac

On the M3 Max, with Hyperspace quit (its GPU work would sit on top of the
engine's), on mains power:

```sh
cd hyperspace-python
git checkout main && git pull
uv sync
uv run python -m tools.picture_spike.run
uv run python -m tools.picture_spike.run --timing finish \
    --json docs/plans/assets/104-engine-boundary/picture-spike-finish.json
```

Each run is 16 cells and takes about six minutes. Each prints the tables below
and writes its JSON beside this file: `picture-spike.json` (query run) and
`picture-spike-finish.json` (finish run). `--report <json>` prints a file's
tables again.

Python's icon comes and goes in the Dock while it runs (each process has a
hidden GLFW window); nothing asks for a permission. A cell that fails is
recorded in the JSON with its error, and the run goes on.

## Results [M, Mac]

Apple M3 Max, macOS 26.6, Python 3.14.4, moderngl 5.12.0; output 1920×1080,
canvas 2560×1440, 600 frames a cell, 2 repeats, medians over the two. All 32
cells ran; none was late for its 60 Hz slot more than once in 720 frames.
The pass columns come from the finish run, and frame CPU and latency from the
query run (see "How it is measured"). ms; `pub.thumbs` per thumbnail frame;
latency p50 / p99 with the share of sent frames the panel ever saw.

| option | panels | transport GPU /frame | pub.onair | pub.thumbs | in.graph | frame CPU p50 | latency onair p50 / p99 | latency graph p50 / p99 |
|---|---|---|---|---|---|---|---|---|
| none | 1 | 0.003 | 0.001 | 0.000 | 0.002 | 1.37 | – | – |
| none | 2 | 0.003 | 0.001 | 0.000 | 0.002 | 1.29 | – | – |
| S1 | 1 | 0.955 | 0.108 | 0.053 | 0.787 | 1.62 | 23.8 / 25.0 (75 %) | 25.0 / 26.3 (99 %) |
| S1 | 2 | 1.055 | 0.118 | 0.059 | 0.838 | 1.72 | 17.8 / 27.0 (70 %) | 31.1 / 33.1 (90 %) |
| S2 | 1 | 1.331 | 0.511 | 0.005 | 0.706 | 1.63 | 6.0 / 7.1 (100 %) | 9.3 / 10.8 (99 %) |
| S2 | 2 | 1.194 | 0.479 | 0.005 | 0.618 | 1.58 | 5.3 / 6.6 (100 %) | 10.0 / 11.2 (99 %) |
| S3 | 1 | 4.643 | 1.418 | 0.614 | 2.965 | 5.44 | 36.2 / 37.3 (99 %) | 29.1 / 31.5 (99 %) |
| S3 | 2 | 4.648 | 1.482 | 0.643 | 2.848 | 5.62 | 22.1 / 39.2 (80 %) | 27.2 / 30.1 (99 %) |

What the Mac shows:

1. **S2 runs on macOS 26.6** [M, Mac]. `IOSurfaceLookup` of a surface made
   with `IOSurfaceIsGlobal` in another process is deprecated but not
   refused. S2's earlier failures were the harness's: moderngl's
   `detect_framebuffer` leaves `GL_INVALID_OPERATION` pending for a
   rectangle-texture attachment, and PyOpenGL raised it at the next
   surface's `glGenTextures`. The harness now clears it, and a macOS-only
   test covers it.
2. **S1's copy out is the cheapest** [M, Mac]: `pub.onair` 0.11 ms on S1
   against 0.48–0.51 ms for S2's blit into the surface. S2 wins only where it
   copies nothing, the thumbnail atlas drawn straight into the surface
   (0.005 ms against S1's 0.05–0.06 ms per thumbnail frame).
3. **Receiving costs the same on both** [M, Mac]: `in.graph` (the canvas made
   a texture through `MediaTextures`, a 2560×1440 blit and its mipmaps) is
   0.79–0.84 ms on S1 and 0.62–0.71 ms on S2. Most of it is the blit and
   mipmaps, which are the same on both.
4. **Frame CPU: S1 and S2 cost the render thread about a quarter of a
   millisecond** [M, Mac]: +0.25 / +0.26 ms p50 against `none` with one
   panel. S3 costs +4.1 ms, its readback and upload on the frame thread.
5. **S1 drops a quarter of output 1's frames on the way to the panel**
   [M, Mac]. In the query run the panel saw 70–75 % of `onair`'s frames, at
   18–24 ms p50. Under S2 it saw 100 %, at 5–6 ms. The thumbnails at 15 Hz
   are seen 99 % on S1, and in the finish run (the engine waiting on the GPU
   every pass) S1's `onair` is seen 100 % at 8–11 ms. So the drop comes from
   two 60 Hz loops meeting through Syphon's new-frame signal, not from
   Syphon's copy [I]. A reader that polls once a frame misses a frame that
   is replaced before its next poll. S2 reads the surface every frame with
   no signal. The p99 medians stay under the 33 ms line (25.0 and 27.0), but
   one of the four S1 cells crossed it (34.0 ms, two panels, first repeat).
6. **S3 is ruled out on one Mac** [M, Mac]: 4.6 ms a frame of transport, +4 ms
   of frame CPU, 70 ms for the thumbnails (a send period of latency by
   design, as on Linux), and the panel's frame CPU 4.2–4.5 ms against S1's
   0.7.

### A second panel

Plan 104 §3.7 expects a second panel to cost no extra render-side picture
work under S1 or S2, because both panels read the same surfaces.
**Confirmed** [M, Mac]: two panels against one, the transport passes move
+0.10 ms (S1), −0.14 ms (S2) and +0.01 ms (S3), and frame CPU +0.10, −0.04
and +0.19 ms (query run). `none` alone moves −0.12 ms of GPU and −0.20 ms of CPU
between its one- and two-panel cells (finish run), so all of these are noise. The second panel's own
latency is in line with the first's on every option.

### The query run, as printed

`picture-spike.json`. Its GPU columns read 0 for every transport pass (see
"How it is measured").

GPU: Apple M3 Max; output 1920x1080, canvas 2560x1440, 600 frames a cell, 2 repeat(s); medians over repeats; timing query

Render side, ms (GPU from `render.PassTimer`; thumbs per thumbnail frame):

| option | panels | transport GPU /frame | pub.onair | pub.thumbs | in.graph | frame GPU p50 | p99 | frame CPU p50 | p99 | process CPU /frame | late |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.38 | 0.38 | 1.37 | 1.96 | 1.50 | 0 |
| none | 2 | 0.000 | 0.000 | 0.000 | 0.000 | 0.37 | 0.39 | 1.29 | 1.88 | 1.42 | 0 |
| s1 | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.18 | 0.24 | 1.62 | 2.28 | 2.10 | 0 |
| s1 | 2 | 0.000 | 0.000 | 0.000 | 0.000 | 0.34 | 0.52 | 1.72 | 2.86 | 2.30 | 0 |
| s2 | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.28 | 0.28 | 1.63 | 2.89 | 1.98 | 0 |
| s2 | 2 | 0.000 | 0.000 | 0.000 | 0.000 | 0.27 | 0.27 | 1.58 | 2.26 | 1.91 | 0 |
| s3 | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.29 | 0.29 | 5.44 | 7.88 | 6.54 | 0 |
| s3 | 2 | 0.000 | 0.000 | 0.000 | 0.000 | 0.28 | 0.28 | 5.62 | 7.45 | 6.59 | 0 |

Against `none` at the same number of panels, and two panels against one, ms:

| option | panels | Δ frame GPU p50 | Δ frame CPU p50 | Δ process CPU | 2nd panel: Δ transport GPU | Δ frame GPU p50 | Δ frame CPU p50 |
|---|---|---|---|---|---|---|---|
| none | 1 | +0.00 | +0.00 | +0.00 | – | – | – |
| none | 2 | +0.00 | +0.00 | +0.00 | +0.00 | -0.01 | -0.07 |
| s1 | 1 | -0.20 | +0.25 | +0.60 | – | – | – |
| s1 | 2 | -0.02 | +0.43 | +0.89 | +0.00 | +0.16 | +0.10 |
| s2 | 1 | -0.10 | +0.26 | +0.48 | – | – | – |
| s2 | 2 | -0.09 | +0.29 | +0.49 | +0.00 | -0.01 | -0.04 |
| s3 | 1 | -0.09 | +4.07 | +5.04 | – | – | – |
| s3 | 2 | -0.08 | +4.33 | +5.18 | +0.00 | -0.01 | +0.19 |

Latency, ms from sent to first seen (p50 / p99), and the share of frames seen:

| option | panels | onair | thumbs | 2nd panel's onair | graph (panel → engine) |
|---|---|---|---|---|---|
| s1 | 1 | 23.8 / 25.0 (75 %) | 7.9 / 8.9 (99 %) | – | 25.0 / 26.3 (99 %) |
| s1 | 2 | 17.8 / 27.0 (70 %) | 9.8 / 11.2 (99 %) | 29.6 / 30.9 (75 %) | 31.1 / 33.1 (90 %) |
| s2 | 1 | 6.0 / 7.1 (100 %) | 6.8 / 7.9 (99 %) | – | 9.3 / 10.8 (99 %) |
| s2 | 2 | 5.3 / 6.6 (100 %) | 6.0 / 7.3 (99 %) | 2.9 / 3.9 (100 %) | 10.0 / 11.2 (99 %) |
| s3 | 1 | 36.2 / 37.3 (99 %) | 70.2 / 87.6 (99 %) | – | 29.1 / 31.5 (99 %) |
| s3 | 2 | 22.1 / 39.2 (80 %) | 71.8 / 89.4 (99 %) | 34.1 / 35.5 (99 %) | 27.2 / 30.1 (99 %) |

Panel side (reader 0), ms:

| option | panels | frame CPU p50 | read.onair GPU | read.thumbs GPU | pub.graph GPU |
|---|---|---|---|---|---|
| none | 1 | 0.29 | 0.000 | 0.000 | 0.554 |
| none | 2 | 0.25 | 0.000 | 0.000 | 0.565 |
| s1 | 1 | 0.74 | 0.000 | 0.000 | 0.237 |
| s1 | 2 | 0.71 | 0.000 | 0.000 | 0.275 |
| s2 | 1 | 0.81 | 0.000 | 0.000 | 0.518 |
| s2 | 2 | 0.77 | 0.000 | 0.000 | 0.509 |
| s3 | 1 | 4.47 | 0.000 | 0.000 | 2.878 |
| s3 | 2 | 4.18 | 0.000 | 0.000 | 2.834 |

### The finish run, as printed

`picture-spike-finish.json`. Its latency and frame CPU are not the app's (see
"How it is measured").

GPU: Apple M3 Max; output 1920x1080, canvas 2560x1440, 600 frames a cell, 2 repeat(s); medians over repeats; timing finish

Render side, ms (wall time between GPU finishes, `common.FinishTimer`; thumbs per thumbnail frame):

| option | panels | transport GPU /frame | pub.onair | pub.thumbs | in.graph | frame GPU p50 | p99 | frame CPU p50 | p99 | process CPU /frame | late |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | 1 | 0.003 | 0.001 | 0.000 | 0.002 | 0.80 | 2.06 | 1.50 | 3.17 | 1.77 | 0 |
| none | 2 | 0.003 | 0.001 | 0.000 | 0.002 | 0.68 | 1.79 | 1.30 | 2.72 | 1.50 | 0 |
| s1 | 1 | 0.955 | 0.108 | 0.053 | 0.787 | 1.71 | 2.85 | 1.75 | 2.94 | 2.31 | 0 |
| s1 | 2 | 1.055 | 0.118 | 0.059 | 0.838 | 1.92 | 3.43 | 1.86 | 3.13 | 2.54 | 0 |
| s2 | 1 | 1.331 | 0.511 | 0.005 | 0.706 | 2.16 | 3.88 | 1.90 | 3.43 | 2.37 | 0 |
| s2 | 2 | 1.194 | 0.479 | 0.005 | 0.618 | 1.94 | 3.55 | 1.82 | 3.19 | 2.28 | 0 |
| s3 | 1 | 4.643 | 1.418 | 0.614 | 2.965 | 5.19 | 7.68 | 5.35 | 7.22 | 6.41 | 0 |
| s3 | 2 | 4.648 | 1.482 | 0.643 | 2.848 | 5.16 | 7.38 | 5.62 | 7.31 | 6.67 | 0 |

Against `none` at the same number of panels, and two panels against one, ms:

| option | panels | Δ frame GPU p50 | Δ frame CPU p50 | Δ process CPU | 2nd panel: Δ transport GPU | Δ frame GPU p50 | Δ frame CPU p50 |
|---|---|---|---|---|---|---|---|
| none | 1 | +0.00 | +0.00 | +0.00 | – | – | – |
| none | 2 | +0.00 | +0.00 | +0.00 | -0.00 | -0.12 | -0.20 |
| s1 | 1 | +0.91 | +0.24 | +0.54 | – | – | – |
| s1 | 2 | +1.24 | +0.56 | +1.03 | +0.10 | +0.20 | +0.11 |
| s2 | 1 | +1.36 | +0.39 | +0.60 | – | – | – |
| s2 | 2 | +1.27 | +0.52 | +0.78 | -0.14 | -0.22 | -0.08 |
| s3 | 1 | +4.39 | +3.84 | +4.65 | – | – | – |
| s3 | 2 | +4.48 | +4.31 | +5.17 | +0.01 | -0.03 | +0.27 |

Latency, ms from sent to first seen (p50 / p99), and the share of frames seen:

| option | panels | onair | thumbs | 2nd panel's onair | graph (panel → engine) |
|---|---|---|---|---|---|
| s1 | 1 | 8.3 / 9.5 (100 %) | 8.7 / 10.0 (99 %) | – | 23.4 / 25.1 (99 %) |
| s1 | 2 | 11.2 / 12.6 (100 %) | 11.6 / 13.0 (99 %) | 2.8 / 4.2 (99 %) | 20.4 / 22.8 (99 %) |
| s2 | 1 | 14.2 / 15.5 (97 %) | 14.6 / 15.7 (99 %) | – | 0.6 / 9.9 (86 %) |
| s2 | 2 | 3.3 / 4.7 (100 %) | 3.5 / 4.9 (99 %) | 7.8 / 9.1 (97 %) | 11.7 / 13.7 (99 %) |
| s3 | 1 | 36.2 / 38.2 (96 %) | 69.8 / 87.8 (99 %) | – | 29.1 / 32.6 (99 %) |
| s3 | 2 | 29.9 / 31.0 (99 %) | 71.6 / 81.1 (99 %) | 32.4 / 33.6 (99 %) | 27.1 / 29.6 (99 %) |

Panel side (reader 0), ms:

| option | panels | frame CPU p50 | read.onair GPU | read.thumbs GPU | pub.graph GPU |
|---|---|---|---|---|---|
| none | 1 | 0.26 | 0.004 | 0.001 | 0.952 |
| none | 2 | 0.24 | 0.003 | 0.001 | 0.905 |
| s1 | 1 | 0.76 | 0.983 | 0.254 | 0.731 |
| s1 | 2 | 0.78 | 0.999 | 0.258 | 0.768 |
| s2 | 1 | 0.88 | 1.037 | 0.677 | 0.734 |
| s2 | 2 | 0.75 | 0.765 | 0.579 | 0.625 |
| s3 | 1 | 4.30 | 1.832 | 0.232 | 2.853 |
| s3 | 2 | 4.52 | 2.005 | 0.240 | 2.939 |

## Results [M, Linux]

`picture-spike-linux.json`, beside this file: llvmpipe (LLVM 20.1.2), output
1920×1080, canvas 2560×1440, 300 frames a cell, one repeat. **The GPU is
software**: llvmpipe cannot hold 60 Hz with the renderer's scene at 1080p
(every frame was late, even with nothing crossing), so these numbers prove
the harness runs at full size, and nothing about the Mac's cost. S1 and S2
are skipped here.

| option | panels | transport GPU /frame | pub.onair | pub.thumbs (per thumbnail frame) | in.graph | frame CPU p50 | process CPU /frame |
|---|---|---|---|---|---|---|---|
| none | 1 | 0.91 | 0.03 | 0.02 | 0.03 | 2.92 | 71.1 |
| none | 2 | 0.89 | 0.03 | 0.02 | 0.03 | 2.68 | 66.6 |
| S3 | 1 | 24.57 | 9.25 | 7.97 | 12.65 | 11.59 | 95.6 |
| S3 | 2 | 24.69 | 9.43 | 6.99 | 13.34 | 11.50 | 94.8 |

Latency, ms, p50 / p99 (share of sent frames ever seen):

| option | panels | onair | thumbs | 2nd panel's onair | graph |
|---|---|---|---|---|---|
| S3 | 1 | 100.9 / 141.8 (93 %) | 254.0 / 321.9 (97 %) | – | 108.8 / 163.9 (52 %) |
| S3 | 2 | 105.0 / 150.4 (93 %) | 267.1 / 326.4 (97 %) | 101.5 / 144.4 (95 %) | 112.3 / 164.6 (50 %) |

What these show that does not depend on the GPU:

1. **A second panel adds no render-side transport work under S3** [M, Linux]:
   transport GPU +0.12 ms, frame CPU −0.09 ms, both within the run's noise.
   One readback feeds every reader of the shared memory. Under S1 and S2 one
   server or surface per picture serves every client, and the Mac run shows
   the same holds there (Results [M, Mac], "A second panel").
2. **S3 puts its cost on the render thread** [M, Linux]: the readback's
   `read_into` and the canvas's upload and mipmaps run on the frame thread
   (frame CPU +8.7 ms here, +4.1 ms on the Mac).
3. **S3 as `NdiOut` builds it adds one send period of latency** [M, Linux,
   and by design]: the pixel-pack buffer filled at one send is read out at the
   next. That is one frame (16.7 ms) for output 1's picture and four
   (67 ms) for the thumbnails, before any transport. The thumbnails' latency
   above is about 2.5× output 1's for that reason.

## Recommendation

**S1 (Syphon) for every picture**, by the rules set before the run:

| Picture | Choice | The rule | The Mac's figures |
|---|---|---|---|
| `onair` (inset and backdrop) | **S1** | S2 if its `pub.onair` is below S1's by more than 0.3 ms a frame, or S1's latency p99 is over two frames (33 ms) where S2's is not | S2's `pub.onair` is 0.37–0.40 ms **above** S1's. S1's p99 is 25.0 / 27.0 ms (one or two panels), under 33 |
| `thumbs` (40, as an atlas) | **S1, one atlas** | S2 if S1's `pub.thumbs` is over 0.5 ms per thumbnail frame | 0.053 / 0.059 ms |
| `panel:graph` (panel → engine) | **S1** | S2 if `in.graph` is over 1 ms a frame on S1 but not on S2 | 0.787 / 0.838 ms on S1 |
| any picture | **not S3** on one Mac | — | 4.6 ms a frame of transport and +4 ms of frame CPU. It stays the route for a client that cannot share a GPU surface (plan 95's plugin) |

`onair` is where the rules come closest. S1 is still cheaper to send, but
the panel sees only about three in four of its frames, and one S1 cell's p99
crossed 33 ms (finding 5). The rules do not cover a dropped frame, so the
choice stands as S1. P3.2 should check it in the app's own loop: the inset's
share of frames seen (from `SyphonSource`'s frame count against the
engine's) should be at least 95 %. If it is not, the fix is to read
Syphon's frame every panel frame rather than on its new-frame signal. That
fix stays inside S1. Moving `onair` alone to S2 would bring in S2's whole
cost below.

The cost of S2, which nothing here asks for: the new ObjC surface code (a
global IOSurface lookup that Apple deprecated, though macOS 26.6 still
allows it, or the Mach-port or XPC route), the surface's lifetime across
processes, and a frame-ready event over the transport for every frame,
since IOSurface has no new-frame signal of its own.

**The second panel**: no extra render-side picture work under any option
[M, Mac for S1, S2 and S3].

## Sizing for P3.2

P3.2 (the pictures over the spike's transport) was sized **L** before the
spike. **With S1 for every picture it is M**, confirmed by the Mac run:

- The engine publishes output 1 and a thumbnail atlas under names the
  `picture(kind, id)` API hands out, one Syphon server each per engine.
- `PreviewTextures` draws into atlas cells instead of a texture each, and the
  API returns a cell's rectangle.
- The panel process reads them through `SyphonSource` and `MediaTextures`,
  and publishes its canvas with `SyphonOut`.
- The engine's `panel:graph` resolves to a `SyphonSource` on the panel's
  server instead of `media.panel.PanelSource`'s tap.
- The inset's frames-seen check above.
- Tests: live tests on the Mac, as the Syphon tests are today.

S2 would have made it L. No S3 code is needed for one Mac.
