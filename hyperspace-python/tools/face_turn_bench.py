"""The bench for the face turns (`shape.<n>.face_turn`): what each of
fixed, upright and hand-off costs a frame, see-through and opaque, on the
shapes with the most faces.

Per case, over `--frames` frames of a 4D spin:

- `pose`: wall ms of `Renderer.pose_shape`, the CPU half: the faces'
  turns (`face_turns`, `turn_uv`), the hand-off's step and, opaque, its
  read of the id pass's counts (`FaceIds.counts`);
- `draw`: wall ms of `Renderer.draw_posed` with the GPU waited on
  (`ctx.finish`), the id pass included;
- `gpu`: GPU ms of the same draw, from a timer query; blank where the
  context has none. The id pass's GPU cost is the hand-off, opaque row's
  less the fixed, opaque row's;
- `frame` and `pose max`: the pipelined pass, the same frames again with
  nothing waited on, as the app draws: wall ms of a whole frame (median,
  95th percentile), and the slowest pose. A pose that waits on the id
  pass's read stands out here, against the fixed, opaque row.

Mesa's software rasteriser (a cloud session) says nothing about the GPU:
run it on the Mac.

    uv run python tools/face_turn_bench.py                       # 1920×1080, the default shapes
    uv run python tools/face_turn_bench.py --lag 1               # the id pass read one frame late
    uv run python tools/face_turn_bench.py --only Tesseract --frames 300 --json bench.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import time

import moderngl
import numpy as np

from hyperspace import render
from hyperspace.geometry import face_triangles, faces, shape_index
from hyperspace.paramspec import FACE_TURNS, FIXED_TURN, HANDOFF_TURN, UPRIGHT_TURN
from hyperspace.render import Renderer
from hyperspace.view import SHAPE, ShapeState, ViewState

SHAPES = ("Tesseract", "120-cell", "Rectified 600-cell", "Borromean rings")
# (label, face turn, faces' opacity)
MODES = (("fixed", FIXED_TURN, 0.0), ("fixed, opaque", FIXED_TURN, 1.0),
         ("upright", UPRIGHT_TURN, 0.0), ("hand-off", HANDOFF_TURN, 0.0),
         ("hand-off, opaque", HANDOFF_TURN, 1.0))
WARM = 5                     # frames to warm up: compile, upload, fill the id ring
ANG = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
SPIN = 0.006                 # radians a frame on plane k, × (k + 1)


def view(form: int, turn: int, opacity: float) -> tuple[ViewState, ShapeState]:
    """A view of shape `form`'s faces alone, big in the frame."""
    sh = ShapeState.at(form=form, ang=list(ANG), yaw=0.4, pitch=0.25, faces=True,
                       lines=False, points=False, bright=2.0, zoom=1.6)
    sh.face_turn, sh.faces_opacity = turn, opacity
    return ViewState(nodes={SHAPE: sh}), sh


def spin(sh: ShapeState, k: int) -> None:
    sh.ang = [a + SPIN * k * (j + 1) for j, a in enumerate(ANG)]


def timed(ctx, fbo, form: int, turn: int, opacity: float, w: int, h: int,
          frames: int) -> dict:
    """Pose, draw and GPU ms a frame, each frame waited on."""
    s, sh = view(form, turn, opacity)
    r = Renderer(ctx)
    try:
        query = ctx.query(time=True)
    except Exception:  # noqa: BLE001 — no timer queries: wall time only
        query = None
    pose_ms, draw_ms, gpu_ms = [], [], []
    for k in range(frames + WARM):
        spin(sh, k)
        fbo.use()
        ctx.viewport = (0, 0, w, h)
        ctx.finish()
        t0 = time.perf_counter()
        ps = r.pose_shape(s, w, h, 1.0, k / 60)
        t1 = time.perf_counter()
        if query is not None:
            with query:
                r.draw_posed(ps, s)
        else:
            r.draw_posed(ps, s)
        ctx.finish()
        t2 = time.perf_counter()
        if k < WARM:
            continue
        pose_ms.append((t1 - t0) * 1e3)
        draw_ms.append((t2 - t1) * 1e3)
        if query is not None:
            gpu_ms.append(query.elapsed / 1e6)
    med = statistics.median
    return {"pose": med(pose_ms), "draw": med(draw_ms),
            "gpu": med(gpu_ms) if gpu_ms else None}


def pipelined(ctx, fbo, form: int, turn: int, opacity: float, w: int, h: int,
              frames: int) -> dict:
    """Whole frames back to back with nothing waited on, as the app draws
    them: the frame's wall ms (median, 95th percentile) and the slowest
    pose (where a read of the id pass would wait)."""
    s, sh = view(form, turn, opacity)
    r = Renderer(ctx)
    frame_ms, pose_ms = [], []
    last = time.perf_counter()
    for k in range(frames + WARM):
        spin(sh, k)
        fbo.use()
        ctx.viewport = (0, 0, w, h)
        t0 = time.perf_counter()
        ps = r.pose_shape(s, w, h, 1.0, k / 60)
        t1 = time.perf_counter()
        r.draw_posed(ps, s)
        now = time.perf_counter()
        if k >= WARM:
            frame_ms.append((now - last) * 1e3)
            pose_ms.append((t1 - t0) * 1e3)
        last = now
    ctx.finish()
    return {"frame": statistics.median(frame_ms),
            "frame_p95": float(np.percentile(frame_ms, 95)), "pose_max": max(pose_ms)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--size", type=int, nargs=2, default=(1920, 1080), metavar=("W", "H"))
    ap.add_argument("--samples", type=int, default=0, help="MSAA samples of the target")
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--only", nargs="+", default=None, help="shape names")
    ap.add_argument("--lag", type=int, default=render.FACE_ID_LAG,
                    help="draws between the id pass and its read (render.FACE_ID_LAG)")
    ap.add_argument("--json", default=None, help="write the rows here too")
    a = ap.parse_args()
    render.FACE_ID_LAG = a.lag
    render.FACE_ID_RING = a.lag + 1
    w, h = a.size
    ctx = moderngl.create_context(standalone=True)
    tex = ctx.renderbuffer((w, h), 4, samples=a.samples)
    dep = ctx.depth_renderbuffer((w, h), samples=a.samples)
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=dep)
    print(f"{ctx.info['GL_RENDERER']} · {w}×{h} · {a.frames} frames a case · id read "
          f"{a.lag} frame(s) late · medians in ms")
    head = (f"{'shape':20} {'faces':>5} {'tris':>5} {'mode':>17} {'pose':>6} {'draw':>6}"
            f" {'gpu':>6} {'frame':>6} {'p95':>6} {'pose max':>8}")
    print(head)
    print("-" * len(head))
    rows = []
    for name in a.only or SHAPES:
        form = shape_index(name)
        nf, nt = len(faces(form)), len(face_triangles(form))
        for label, turn, opacity in MODES:
            row = {"shape": name, "faces": nf, "triangles": nt, "mode": label,
                   "turn": FACE_TURNS[turn], "opacity": opacity,
                   **timed(ctx, fbo, form, turn, opacity, w, h, a.frames),
                   **pipelined(ctx, fbo, form, turn, opacity, w, h, a.frames)}
            rows.append(row)
            gpu = f"{row['gpu']:6.2f}" if row["gpu"] is not None else f"{'-':>6}"
            print(f"{name:20} {nf:5d} {nt:5d} {label:>17} {row['pose']:6.2f}"
                  f" {row['draw']:6.2f} {gpu} {row['frame']:6.2f} {row['frame_p95']:6.2f}"
                  f" {row['pose_max']:8.2f}", flush=True)
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"renderer": ctx.info["GL_RENDERER"], "size": [w, h],
                       "frames": a.frames, "lag": a.lag, "rows": rows}, f, indent=1)


if __name__ == "__main__":
    main()
