"""A panel in the picture spike: a process of its own with its own GL context,
which receives output 1's picture and the thumbnail atlas from the engine,
makes each a texture as the app's `MediaTextures` does, and (reader 0 only)
draws a GRAPH canvas and sends it back.

    python -m tools.picture_spike.reader --option s1 --index 0 --sock S

`run.py` starts it. It connects to the engine's socket, sends its hello (with
its canvas's description, reader 0), takes the engine's descriptions, sets up
its receiving ends, says it is ready and waits for go, then runs at 60 Hz
until the engine says stop, and sends back what it measured: when it first
saw each frame of each picture (by the frame's stamp), its frame thread's CPU
time, its passes' GPU time, and when it sent each canvas frame. With ``--read
paced`` its loop sleeps until `media.remote.Pace` says (half a frame behind
output 1's Syphon signals, as a panel process's loop does) instead of on a
fixed 60 Hz clock, and it reports the share seen as its signals count it
(`media.remote.Seen`) beside the stamps' share."""

from __future__ import annotations

import argparse
import time
import traceback
from multiprocessing.connection import Client

from . import common as C
from . import transports as T
from .producer import window_of


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--option", choices=T.OPTIONS, required=True)
    ap.add_argument("--index", type=int, default=0)
    ap.add_argument("--sock", required=True)
    ap.add_argument("--canvas", default="2560x1440")
    ap.add_argument("--graph", choices=("on", "off"), default="on")
    ap.add_argument("--tag", default="ps")
    ap.add_argument("--window", choices=("auto", "on", "off"), default="auto")
    ap.add_argument("--timing", choices=C.TIMINGS, default="query")
    ap.add_argument("--read", choices=T.READS, default="every")
    return ap.parse_args(argv)


def wait(conn, gl, timeout: float):
    """The engine's next message, the run loop spinning while it comes."""
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        gl.poll()
        if conn.poll(0.01):
            return conn.recv()
    raise RuntimeError(f"the engine said nothing for {timeout:.0f} s")


def run(a) -> dict:
    from hyperspace.media.remote import Pace, Seen
    from hyperspace.media_tex import MediaTextures

    out: dict = {"index": a.index}
    gl = C.Context(window_of(a.window))
    ctx = gl.ctx
    conn = Client(a.sock, family="AF_UNIX")
    ins: dict[str, T.In] = {}
    graph = None
    try:
        size = C.size_of(a.canvas)
        sends = a.index == 0 and a.graph == "on"
        if sends:
            graph = T.out(a.option, f"{a.tag}-graph", ctx, size)
            canvas = ctx.texture(size, 4)
            canvas_fbo = ctx.framebuffer(color_attachments=[canvas])
            painter = C.Painter(ctx)
        conn.send({"index": a.index, "graph": graph.desc if graph is not None else None})
        descs = wait(conn, gl, 30.0)["descs"]
        paced = a.read == "paced"
        paces = {name: Pace() for name in descs} if paced else {}
        try:
            for name, desc in descs.items():
                ins[name] = T.inp(a.option, desc, ctx, poll=gl.poll, every_frame=a.read != "signal",
                                  pace=paces.get(name))
        except Exception as e:
            conn.send({"error": f"{type(e).__name__}: {e}"})
            raise
        conn.send({"ready": True})
        msg = wait(conn, gl, 60.0)
        if msg.get("stop"):
            out["error"] = msg.get("error", "stopped before go")
            return out
        media = MediaTextures(ctx)
        stamps = {name: C.StampReader(ctx) for name in ins}
        counted = {name: Seen() for name in ins}
        seen: dict[str, dict[int, int]] = {name: {} for name in ins}
        sent: dict[int, int] = {}
        timer = C.timer(ctx, a.timing)
        timer.WINDOW = 1 << 20
        cpu: list[float] = []
        period, nxt, n, t = 1.0 / C.RATE, time.perf_counter(), 0, 0.0
        while True:
            c0 = time.thread_time()
            gl.poll()
            n += 1
            t += period
            ran = []
            for name, src in ins.items():
                ran.append(f"read.{name}")
                with timer.time(f"read.{name}"):
                    f = src.frame()
                    counted[name].read(int(getattr(getattr(src, "src", None), "signalled", 0)))
                    tex = media.texture(name, f) if f is not None else None
                    for seq, when in stamps[name].issue(tex, C.now_ns()):
                        seen[name].setdefault(seq, when)
            if sends:
                ran.append("pub.graph")
                with timer.time("pub.graph"):
                    painter.draw(canvas_fbo, (0, 0, *size), t)
                    C.stamp(canvas_fbo, size, n)
                    graph.publish(canvas, canvas_fbo)
                sent[n] = C.now_ns()
            timer.end_frame(ran)
            cpu.append((time.thread_time() - c0) * 1e3)
            if conn.poll(0):
                msg = conn.recv()
                if msg.get("stop"):
                    break
            pace = paces.get("onair")
            if pace is not None and len(pace.times) >= 2:
                time.sleep(pace.wait(time.monotonic()))
                nxt = time.perf_counter()
                continue
            nxt += period
            left = nxt - time.perf_counter()
            if left > 0:
                time.sleep(left)
            else:
                nxt = time.perf_counter()
        out.update({"frames": n, "cpu_ms": cpu, "timer": timer.note or "on",
                    "passes": {k: list(v) for k, v in timer._ms.items()},
                    "seen": {name: {str(k): v for k, v in d.items()} for name, d in seen.items()},
                    "graph_sent": {str(k): v for k, v in sent.items()},
                    "signal_share": {name: c.share for name, c in counted.items()},
                    "blits": media.blits, "uploads": media.uploads, "media_error": media.error})
    except Exception as e:  # noqa: BLE001 — sent to the engine, which logs it
        out["error"] = f"{type(e).__name__}: {e}"
        out["trace"] = traceback.format_exc()[-2000:]
    finally:
        try:
            conn.send(out)
        except Exception:  # noqa: BLE001, S110 — the engine already gone
            pass
        for o in (*ins.values(), graph):
            if o is not None:
                try:
                    o.close()
                except Exception:  # noqa: BLE001, S110 — closing is best-effort
                    pass
        conn.close()
        gl.close()
    return out


def main(argv=None) -> int:
    out = run(parse(argv))
    return 1 if out.get("error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
