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
(`media.remote.Seen`) beside the stamps' share.

With ``--display`` its swap is handed to that display
(`tools.picture_spike.pacing`), and with ``--pace`` other than ``timer``
its loop is a panel process's under that pacing (`media.remote.Pacing`):
``--work`` ms of CPU for the pages, the pictures
read at the frame's start or, ``late``, after the work, and only while the
inset is shown (``--inset``). It then also reports, per frame, when it read
and when its swap returned, which of output 1's frames it read, and what the
display showed."""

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
    ap.add_argument("--pace", default="timer", help="timer, or one of media.remote.PACINGS")
    ap.add_argument("--inset", choices=("on", "off"), default="on")
    ap.add_argument("--display", default="none", help="none, or sim, vrr or window (tools.picture_spike.pacing)")
    ap.add_argument("--hz", type=float, default=60.0)
    ap.add_argument("--screen", type=int, default=0)
    ap.add_argument("--ppm", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--work", type=float, default=0.0, help="the pages' CPU ms a frame")
    ap.add_argument("--spike", type=int, default=0)
    ap.add_argument("--spike-ms", type=float, default=25.0)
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
    from hyperspace.media.remote import Pace, Pacing, Seen
    from hyperspace.media_tex import MediaTextures

    from . import pacing as P

    out: dict = {"index": a.index}
    timed = a.pace == P.TIMER
    gl = C.Context(True, visible=True, screen=a.screen) if a.display == "window" else C.Context(window_of(a.window))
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
        paced = a.read == "paced" and timed
        paces = {name: Pace() for name in descs}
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
        display = None if a.display == "none" else P.display_of(a, gl)
        inset = P.Inset(paces.get("onair"), a.inset == "on")
        pacing = None if display is None or timed else Pacing(a.pace, display.swap_interval)
        read_ns: dict[int, int] = {}
        swapped_ns: dict[int, int] = {}
        frame_seq: dict[int, int] = {}
        media = MediaTextures(ctx)
        stamps = {name: C.StampReader(ctx) for name in ins}
        counted = {name: Seen() for name in ins}
        seen: dict[str, dict[int, int]] = {name: {} for name in ins}
        sent: dict[int, int] = {}
        timer = C.timer(ctx, a.timing)
        timer.WINDOW = 1 << 20
        cpu: list[float] = []
        period, nxt, n, t = 1.0 / C.RATE, time.perf_counter(), 0, 0.0
        def read_all(k: int) -> None:
            for name, src in ins.items():
                with timer.time(f"read.{name}"):
                    if name == "onair" and not inset.shown:
                        continue
                    f = src.frame()
                    counted[name].read(int(getattr(getattr(src, "src", None), "signalled", 0)))
                    tex = media.texture(name, f) if f is not None else None
                    for seq, k0 in stamps[name].issue(tex, k):
                        seen[name].setdefault(seq, read_ns.get(k0, 0))
                        if name == "onair":
                            frame_seq[k0] = seq
            read_ns[k] = C.now_ns()

        while True:
            if pacing is not None:
                pacing.before(inset)
            c0 = time.thread_time()
            gl.poll()
            n += 1
            t += period
            ran = [f"read.{name}" for name in ins]
            if not inset.late:
                read_all(n)
            P.busy(a.spike_ms if a.spike and n % a.spike == 0 else a.work)
            if sends:
                ran.append("pub.graph")
                with timer.time("pub.graph"):
                    painter.draw(canvas_fbo, (0, 0, *size), t)
                    C.stamp(canvas_fbo, size, n)
                    graph.publish(canvas, canvas_fbo)
                sent[n] = C.now_ns()
            if inset.late:
                read_all(n)
            timer.end_frame(ran)
            cpu.append((time.thread_time() - c0) * 1e3)
            if display is not None:
                display.swap(n)
                swapped_ns[n] = C.now_ns()
            if conn.poll(0):
                msg = conn.recv()
                if msg.get("stop"):
                    break
            if pacing is not None:
                pacing.after()
                continue
            pace = paces.get("onair")
            if paced and pace is not None and len(pace.times) >= 2:
                time.sleep(pace.wait(time.monotonic()))
                nxt = time.perf_counter()
                continue
            nxt += period
            left = nxt - time.perf_counter()
            if left > 0:
                time.sleep(left)
            else:
                nxt = time.perf_counter()
        if display is not None:
            out.update({"times": {"read": {str(k): v for k, v in read_ns.items()},
                                  "swapped": {str(k): v for k, v in swapped_ns.items()}},
                        "frame_seq": {str(k): q for k, q in frame_seq.items()},
                        "landed": {str(q): t for q, t in getattr(ins.get("onair"), "landed", {}).items()},
                        "shown": display.shown(C.now_ns()), "screens": P.screens()})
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
