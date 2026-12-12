# Picture-transport spike (plan 104, P0.3)

**Status: the harness is built and runs; the Mac numbers are not in yet.** No Mac
was attached to the session that built it, so the measurement that decides
the question (Syphon and IOSurface, on the M3 Max) has not run. What ran is
the harness itself on Linux (Mesa's llvmpipe), which tests the driver, the
shared-memory path end to end, and the numbers' plumbing. It says nothing
about the Mac's GPU. The [M, Mac] slot below is empty until the owner runs
the one command in "Running it on the Mac".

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

## Running it on the Mac

On the M3 Max, with Hyperspace quit (its GPU work would sit on top of the
engine's), on mains power:

```sh
cd hyperspace-python
git fetch origin claude/picture-spike && git checkout claude/picture-spike
uv sync
uv run python -m tools.picture_spike.run
```

The last command is the whole run: 16 cells, about six minutes. It prints the
tables below and writes `docs/plans/assets/104-engine-boundary/picture-spike.json`.
Commit and push that file on the branch (or hand it to the next agent), and
the tables and the recommendation below get filled from it.

Python's icon comes and goes in the Dock while it runs (each process has a
hidden GLFW window); nothing asks for a permission. A cell that fails (a Syphon server not
found, an IOSurface lookup refused) is recorded in the JSON with its error
and the run goes on, so send the file even if some cells failed.

S1 and S2 have **never run**: this container has no macOS. Their code follows
code that runs on the Mac today (`SyphonOut`, `SyphonSource` and
`MediaTextures`' rectangle blit for S1; `tools/dream_bench/b_iosurface.py`'s
IOSurface and `CGLTexImageIOSurface2D` for S2). The one new call is
`IOSurfaceLookup` of a surface made with `IOSurfaceIsGlobal` in another
process, which Apple deprecated. If that lookup is refused, S2's cells say so,
and the proper route for S2 is a Mach port or an XPC object carrying the
surface, which is more ObjC than ctypes reaches.

## Results [M, Mac]

*Empty: waiting for the owner's run.*

| option | panels | transport GPU /frame | pub.onair | pub.thumbs | in.graph | frame CPU p50 | latency onair p50 / p99 | latency graph p50 / p99 |
|---|---|---|---|---|---|---|---|---|
| none | 1 | | | | | | | |
| none | 2 | | | | | | | |
| S1 | 1 | | | | | | | |
| S1 | 2 | | | | | | | |
| S2 | 1 | | | | | | | |
| S2 | 2 | | | | | | | |
| S3 | 1 | | | | | | | |
| S3 | 2 | | | | | | | |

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
   server or surface per picture serves every client, so the same holds [I];
   the Mac run checks it.
2. **S3 puts its cost on the render thread** [M, Linux]: the readback's
   `read_into` and the canvas's upload and mipmaps run on the frame thread
   (frame CPU +8.7 ms here; on the Mac the GPU parts shrink but the copies of
   8 MB and 14 MB a frame stay).
3. **S3 as `NdiOut` builds it adds one send period of latency** [M, Linux,
   and by design]: the pixel-pack buffer filled at one send is read out at the
   next. That is one frame (16.7 ms) for output 1's picture and four
   (67 ms) for the thumbnails, before any transport. The thumbnails' latency
   above is about 2.5× output 1's for that reason.

## Recommendation

**Provisional until the Mac numbers are in.** The rules for turning them into
the final choice are given with each.

| Picture | Choice | Why | The Mac result that would change it |
|---|---|---|---|
| `onair` (inset and backdrop) | **S1** | Both ends already exist and run on the Mac (`SyphonOut`, `SyphonSource`, `MediaTextures`' blit); one GPU copy, as S2's blit is: output 1's picture is drawn into its own target, so S2 saves nothing here | S2's `pub.onair` below S1's by more than 0.3 ms a frame, or S1's latency p99 over two frames (33 ms) where S2's is not |
| `thumbs` (40, as an atlas) | **S1, one atlas** | One server, one GPU copy of 1536×540 (3.3 MB) at 15 Hz; no directory entry per thumbnail | S1's `pub.thumbs` over 0.5 ms per thumbnail frame: then S2, drawing the atlas into the surface, removes that copy entirely |
| `panel:graph` (panel → engine) | **S1** | The engine reads it as any Syphon feed (`SyphonSource`, the source that already exists); the cost on the render side is one blit and its mipmaps | `in.graph` over 1 ms a frame on S1 but not S2 |
| any picture | **not S3** on one Mac | Readback and upload on the render thread, and a send period of latency; it stays the route for a client that cannot share a GPU surface (plan 95's plugin) | — |

If the Mac shows S2 cheaper by the margins above, the cost of taking it is the
new ObjC surface (a global IOSurface lookup that Apple deprecated, or the
Mach-port or XPC route), and a frame-ready event over the transport for every
frame, since IOSurface has no new-frame signal of its own (in the harness the
receiver copies every frame, new or not).

**The second panel**: no extra render-side picture work under any of the
options [M, Linux for S3; I for S1 and S2 until the Mac run].

## Sizing for P3.2

P3.2 (the pictures over the spike's transport) was sized **L** before the spike.

- **With S1 for every picture: M.** The ends exist. The work is: the engine
  publishes output 1 and a thumbnail atlas under names the `picture(kind, id)`
  API hands out (one Syphon server each, per engine); `PreviewTextures`
  draws into atlas cells instead of a texture each, and the API returns a
  cell's rectangle; the panel process reads them through `SyphonSource` and
  `MediaTextures`, and publishes its canvas with `SyphonOut`; the engine's
  `panel:graph` resolves to a `SyphonSource` on the panel's server instead of
  `media.panel.PanelSource`'s tap. Tests: live tests on the Mac, as the
  Syphon tests are today.
- **With S2 for any picture: L.** The above, plus the surface's lifetime
  across processes (made, sent, looked up, released when a panel goes), the
  frame-ready event, and the ObjC route to hand a surface over without the
  deprecated global lookup.
- **Either way, S3 code is not needed** for one Mac.

The Mac run confirms or moves these sizes; until then Phase 3 should be
planned at M for P3.2.
