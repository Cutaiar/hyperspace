"""A client in another process reading the running app's shared pictures over
Syphon, as Telephone or the plugin would: macOS only, with the app running
and serving the control API (`surface.wire.server`).

    uv run python -m tools.picture_spike.watch [--seconds 20] [--read every|signal|paced] [--nodes shape.1 ...]

It connects over the control API (`surface.wire.client`), asks for output
1's picture (and, with ``--nodes``, the node atlas), asks again every second
so it stays published, finds each server the answer names in Syphon's
directory, and reads it at 60 Hz with the app's own `SyphonSource` (at every
frame, or on Syphon's new-frame signal) and `MediaTextures`. It prints, for
each picture over the run:

- **published**: the frames the engine published (the answers' ``frame``);
- **signalled**: the new frames Syphon signalled to this reader
  (`SyphonSource.signalled`), and their share of those published;
- **read**: this reader's frames that read a picture, and the size it read
  against the size the engine answered;
- **seen**: the share of the signalled frames this reader saw, counted from
  the signals between two of its reads (`media.remote.Seen`): what a panel
  process's inset sees. With ``--read paced`` the loop sleeps as a panel
  process's does (`media.remote.Pace`, half a frame behind output 1's
  signals); the panel process needs at least 95 % here;
- the reader's frame CPU ms (p50, p99) and its read's wall ms.

Every frame the reader reads is taken as it is, so a picture published
twice between two reader frames is never seen once; the share of the
engine's frames that reached the reader is measured, with a stamp in every
frame, by the spike (`run --options s1 --read every`)."""

from __future__ import annotations

import argparse
import statistics
import sys
import time

from . import common as C
from .transports import find_syphon


def _ms(xs):
    xs = sorted(xs)
    if not xs:
        return "–"
    return f"{statistics.median(xs):.2f} / {xs[min(len(xs) - 1, int(len(xs) * 0.99))]:.2f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--read", choices=("every", "signal", "paced"), default="every")
    ap.add_argument("--nodes", nargs="*", default=[], help="node names for the atlas")
    ap.add_argument("--control", default=None, help="the control folder (default the engine's)")
    a = ap.parse_args(argv)
    if not C.MACOS:
        print("Syphon needs macOS", file=sys.stderr)
        return 2
    from hyperspace.media.remote import Pace, Seen
    from hyperspace.media.syphon import SyphonSource
    from hyperspace.media_tex import MediaTextures
    from hyperspace.surface.wire.client import Engine

    gl = C.Context(True)
    media = MediaTextures(gl.ctx)
    with Engine.connect(a.control, name="picture-watch", read=False) as eng:

        def ask() -> dict:
            got = {"onair": eng.picture("output", "1")}
            if a.nodes:
                got["nodes"] = eng.picture("node", ids=a.nodes)
            return got

        first = ask()
        for name, ans in first.items():
            print(f"{name}: {ans['server']} ({ans['transport']}), size {ans['size']}, "
                  f"frame {ans['frame']}" + (f", {len(ans.get('cells', {}))} cells" if "cells" in ans else ""))
        time.sleep(0.2)
        srcs, paces = {}, {name: Pace() for name in first}
        counted = {name: Seen() for name in first}
        for name, ans in first.items():
            found = find_syphon(ans["server"], gl.poll)
            src = SyphonSource(f"syphon:watch/{ans['server']}", lambda f=found: f,
                               every_frame=a.read != "signal", heard=paces[name].signal)
            src._opened()
            srcs[name] = src
        start = ask()
        base = {name: srcs[name].signalled for name in srcs}
        reads = dict.fromkeys(srcs, 0)
        sizes: dict[str, set] = {name: set() for name in srcs}
        cpu, wall = [], []
        period, nxt, asked = 1 / 60, time.perf_counter(), time.monotonic()
        end = time.monotonic() + a.seconds
        while time.monotonic() < end:
            c0, w0 = time.thread_time(), time.perf_counter()
            gl.poll()
            for name, src in srcs.items():
                f = src.gl_poll()
                counted[name].read(src.signalled)
                tex = media.texture(name, f) if f is not None else None
                if tex is not None:
                    reads[name] += 1
                    sizes[name].add(tuple(tex.size))
            gl.ctx.finish()
            wall.append((time.perf_counter() - w0) * 1e3)
            cpu.append((time.thread_time() - c0) * 1e3)
            if time.monotonic() - asked >= 1.0:
                asked = time.monotonic()
                ask()
            if a.read == "paced" and len(paces["onair"].times) >= 2:
                time.sleep(paces["onair"].wait(time.monotonic()))
                continue
            nxt += period
            left = nxt - time.perf_counter()
            if left > 0:
                time.sleep(left)
            else:
                nxt = time.perf_counter()
        last = ask()
        for name, src in srcs.items():
            published = last[name]["frame"] - start[name]["frame"]
            signalled = src.signalled - base[name]
            share = f"{100 * signalled / published:.0f} %" if published else "–"
            seen = counted[name].share
            print(f"{name}: published {published}, signalled {signalled} ({share}), "
                  f"seen {'–' if seen is None else f'{100 * seen:.1f} %'}, read {reads[name]} "
                  f"reader frames; read size {sorted(sizes[name])} against {last[name]['size']}")
            src._drop()
        print(f"reader frame CPU p50 / p99 {_ms(cpu)} ms, read wall p50 / p99 {_ms(wall)} ms "
              f"({a.read})")
    gl.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
