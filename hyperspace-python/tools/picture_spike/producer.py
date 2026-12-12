"""The render side of one cell of the picture spike: draws output 1's picture
every frame and 40 thumbnails at 15 Hz, sends both to every panel through one
transport, receives the panel's GRAPH canvas back, and times all of it.

    python -m tools.picture_spike.producer --option s1 --readers 2 --sock S --log L

`run.py` starts it and the readers; it is not meant to be run by hand. It
listens on the Unix socket `--sock`, waits for `--readers` panels, hands each
the descriptions of the engine's pictures and takes the description of
reader 0's canvas, runs `--warm` frames and then `--frames` measured ones at
60 Hz, stops the readers, collects what they measured, and writes it all to
`--log` as JSON.

A frame, in order, each step a pass of `render.PassTimer` (GPU ms):

- ``scene``: output 1's picture (`common.Scene`), stamped; with the real
  `Renderer` only the stamp, since the renderer times its own nodes
  (``renderer_gpu_ms``, the sum of their medians);
- ``thumbs.draw``: on a thumbnail frame, the 40 cells drawn into the atlas
  (into the surface itself where the transport takes drawing, `Out.fbo`),
  stamped;
- ``pub.onair``: output 1's picture sent;
- ``pub.thumbs``: on a thumbnail frame, the atlas sent;
- ``in.graph``: the canvas received and made a texture by the app's
  `MediaTextures`, its stamp read.

Around the frame: the frame thread's CPU time (`time.thread_time`) and its
wall time up to the wait for the next frame. The process's CPU time over the measured frames counts every
thread (shared memory's sender threads among them)."""

from __future__ import annotations

import argparse
import sys
import time
import traceback
from multiprocessing.connection import Listener

from . import common as C
from . import transports as T


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--option", choices=T.OPTIONS, required=True)
    ap.add_argument("--readers", type=int, default=1)
    ap.add_argument("--frames", type=int, default=600)
    ap.add_argument("--warm", type=int, default=120)
    ap.add_argument("--out", default="1920x1080")
    ap.add_argument("--scene", default="renderer", choices=("renderer", "shader", "none"))
    ap.add_argument("--sock", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--tag", default="ps")
    ap.add_argument("--window", choices=("auto", "on", "off"), default="auto")
    ap.add_argument("--timing", choices=C.TIMINGS, default="query")
    return ap.parse_args(argv)


def window_of(flag: str) -> bool | None:
    return {"auto": None, "on": True, "off": False}[flag]


class Engine:
    """The render side's pictures and their transport (see the module)."""

    def __init__(self, a, gl: C.Context):
        self.a, self.gl, ctx = a, gl, gl.ctx
        self.ctx = ctx
        self.size = C.size_of(a.out)
        self.scene = C.Scene(ctx, self.size, a.scene)
        self.painter = C.Painter(ctx)
        opt = a.option
        self.onair = T.out(opt, f"{a.tag}-onair", ctx, self.size)
        self.thumbs = T.out(opt, f"{a.tag}-thumbs", ctx, C.ATLAS, direct=True)
        if self.thumbs.fbo is None:
            self.atlas = ctx.texture(C.ATLAS, 4)
            self.atlas_fbo = ctx.framebuffer(color_attachments=[self.atlas])
        else:
            self.atlas, self.atlas_fbo = None, self.thumbs.fbo
        self.graph_in: T.In | None = None
        from hyperspace.media_tex import MediaTextures

        self.media = MediaTextures(ctx)
        self.stamps = C.StampReader(ctx)
        self.n = 0

    def descs(self) -> dict:
        return {"onair": self.onair.desc, "thumbs": self.thumbs.desc}

    def take_graph(self, desc: dict | None) -> None:
        if desc is not None:
            self.graph_in = T.inp(self.a.option, desc, self.ctx, poll=self.gl.poll)

    def frame(self, timer, published: dict, seen: list, measuring: bool) -> None:
        self.n += 1
        n, dt = self.n, 1.0 / C.RATE
        thumb_frame = n % C.THUMB_EVERY == 0
        # every name every frame, 0 where it did not run, so the timer's
        # lists stay one entry a frame (a name missing from a frame is dropped)
        ran = ["scene", "thumbs.draw", "pub.onair", "pub.thumbs"]
        if self.graph_in is not None:
            ran.append("in.graph")
        if not self.scene.timed:
            self.scene.step(dt)
        with timer.time("scene"):
            if self.scene.timed:
                self.scene.step(dt)
            C.stamp(self.scene.fbo, self.size, n)
        if thumb_frame:
            with timer.time("thumbs.draw"):
                w, h = C.PREVIEW_W, C.PREVIEW_H
                for k in range(C.THUMBS):
                    x, y = (k % C.ATLAS_COLS) * w, (k // C.ATLAS_COLS) * h
                    self.painter.draw(self.atlas_fbo, (x, y, w, h), self.scene.t, k)
                C.stamp(self.atlas_fbo, C.ATLAS, n)
        with timer.time("pub.onair"):
            self.onair.publish(self.scene.tex, self.scene.fbo)
        if measuring:
            published["onair"][n] = C.now_ns()
        if thumb_frame:
            with timer.time("pub.thumbs"):
                self.thumbs.publish(self.atlas, self.atlas_fbo)
            if measuring:
                published["thumbs"][n] = C.now_ns()
        if self.graph_in is not None:
            with timer.time("in.graph"):
                f = self.graph_in.frame()
                tex = self.media.texture("panel:graph", f) if f is not None else None
                done = self.stamps.issue(tex, C.now_ns())
            if measuring:
                seen.extend(done)
        timer.end_frame(ran)

    def close(self) -> None:
        for o in (self.onair, self.thumbs, self.graph_in):
            if o is not None:
                try:
                    o.close()
                except Exception:  # noqa: BLE001, S110 — closing is best-effort
                    pass


def run(a) -> dict:
    log: dict = {"option": a.option, "readers": a.readers, "out": a.out, "scene": a.scene,
                 "frames": a.frames, "warm": a.warm, "timing": a.timing,
                 "machine": C.machine()}
    gl = C.Context(window_of(a.window))
    log["gl"] = gl.renderer
    eng = None
    conns = []
    listener = Listener(a.sock, family="AF_UNIX")
    try:
        eng = Engine(a, gl)
        for _ in range(a.readers):
            conns.append(listener.accept())
        hellos = [c.recv() for c in conns]
        graph = next((h.get("graph") for h in hellos if h.get("graph")), None)
        for c in conns:
            c.send({"descs": eng.descs()})
        # the readers set up their ends (a Syphon client finds its server
        # while this side's run loop spins)
        ready = [False] * len(conns)
        until = time.monotonic() + 30.0
        while not all(ready) and time.monotonic() < until:
            gl.poll()
            for k, c in enumerate(conns):
                if not ready[k] and c.poll(0.01):
                    msg = c.recv()
                    if msg.get("error"):
                        raise RuntimeError(f"reader {k}: {msg['error']}")
                    ready[k] = True
        if not all(ready):
            raise RuntimeError("a reader did not set up within 30 s")
        eng.take_graph(graph)
        for c in conns:
            c.send({"go": True})
        published = {"onair": {}, "thumbs": {}}
        seen: list = []
        warm = C.timer(gl.ctx, a.timing)
        period = 1.0 / C.RATE
        nxt = time.perf_counter()
        for _ in range(a.warm):
            eng.frame(warm, published, seen, False)
            gl.poll()
            nxt += period
            time.sleep(max(0.0, nxt - time.perf_counter()))
        timer = C.timer(gl.ctx, a.timing)
        timer.WINDOW = a.frames + 10
        cpu, wall, late = [], [], 0
        first = eng.n + 1
        p0 = time.process_time()
        nxt = time.perf_counter()
        for _ in range(a.frames + C.LAG + 1):
            w0, c0 = time.perf_counter(), time.thread_time()
            eng.frame(timer, published, seen, True)
            gl.poll()
            cpu.append((time.thread_time() - c0) * 1e3)
            wall.append((time.perf_counter() - w0) * 1e3)
            nxt += period
            left = nxt - time.perf_counter()
            if left > 0:
                time.sleep(left)
            else:
                late += 1
                nxt = time.perf_counter()
        proc_ms = (time.process_time() - p0) * 1e3 / max(1, len(cpu))
        for c in conns:
            c.send({"stop": True})
        readers = []
        for k, c in enumerate(conns):
            readers.append(c.recv() if c.poll(30.0) else {"error": f"reader {k} sent nothing"})
        log.update({
            "first": first, "last": eng.n,
            "passes": {k: list(v) for k, v in timer._ms.items()},
            "timer": timer.note or "on",
            "renderer_gpu_ms": eng.scene.gpu_ms(),
            "cpu_ms": cpu, "wall_ms": wall, "late": late,
            "process_cpu_ms_per_frame": proc_ms,
            "published": {s: {str(k): v for k, v in d.items()} for s, d in published.items()},
            "graph_seen": seen,
            "readback_ms": {s: getattr(o, "readback_ms", None)
                            for s, o in (("onair", eng.onair), ("thumbs", eng.thumbs))},
            "readers_log": readers,
        })
    except Exception as e:  # noqa: BLE001 — the cell's failure is its log, not a crash
        log["error"] = f"{type(e).__name__}: {e}"
        log["trace"] = traceback.format_exc()[-2000:]
        for c in conns:
            try:
                c.send({"stop": True, "error": log["error"]})
            except Exception:  # noqa: BLE001, S110 — a reader already gone
                pass
    finally:
        if eng is not None:
            eng.close()
        listener.close()
        gl.close()
    return log


def main(argv=None) -> int:
    a = parse(argv)
    log = run(a)
    C.dump(log, a.log)
    if log.get("error"):
        print(log["error"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
