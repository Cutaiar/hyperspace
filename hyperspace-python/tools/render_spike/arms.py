"""One arm, one load, one run, in a process of its own (`run.py` starts it):

- ``engine``: today's app, `app.main`, its panel elsewhere (``--panel none``), a library
  patch on air; its frame is what it swaps.
- ``loop``: the least today's path can be: the app's own `Renderer` and `Pacer` round one
  shape and one effect, on Python's main thread.
- ``hold`` and ``carry``: the same picture from the Rust thread, Python publishing at 60 Hz.
  ``hold`` draws the state as published; ``carry`` moves the spin and the effect's clock on
  from it at their published rates. ``rt``: ``carry`` on a real-time schedule.

Each leaves a JSON object: every presented frame's time, and how old the motion and the
params it shows were."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .load import Load
from .scene import ROOT, Scene, window

HZ = 60.0
WARM_S = 1.5
ENGINE_WARM_S = 10.0
PATCH = "kinetic/kinetic-tunnel"


def _ms(xs: Any) -> list[float]:
    return [round(float(x) * 1000.0, 4) for x in xs]


def _client(a: argparse.Namespace, *where: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "tools.render_spike.client", *where, "--seconds",
                             str(max(a.seconds - 1.0, 1.0)), "--out", str(a.out) + ".client"], cwd=ROOT)


def _read_client(client: subprocess.Popen | None, a: argparse.Namespace, got: dict) -> None:
    if client is not None and client.wait(20) == 0:
        got["read"] = json.loads(Path(str(a.out) + ".client").read_text())


def loop(a: argparse.Namespace) -> dict:
    import glfw

    from hyperspace.pacing import Pacer

    win = window(a.size, "today's loop")
    glfw.swap_interval(0)
    sc, pacer = Scene(a.form), Pacer(glfw)
    r = sc.renderer()
    if a.vsync:
        pacer.choose([win], win)
    shown, ages, cpus = [], [], []
    load, last, t0 = None, time.monotonic(), time.monotonic()
    while (now := time.monotonic()) - t0 < WARM_S + a.seconds:
        if load is None and now - t0 >= WARM_S:
            load = Load(a.load)
        c0 = time.thread_time()
        glfw.poll_events()
        if load:
            load.frame()
        sc.step(now - last)
        last = now
        sc.draw(r, a.size, now - t0)
        glfw.swap_buffers(win)
        pacer.swapped()
        if load:
            t = time.monotonic()
            shown.append(t)
            ages.append(t - now)
            cpus.append(time.thread_time() - c0)
        pacer.end_frame()
    if load:
        load.stop()
    return {"at": shown, "motion_ms": _ms(ages), "params_ms": _ms(ages), "cpu_ms": _ms(cpus)}


def native(a: argparse.Namespace) -> dict:
    import glfw
    import orjson

    from .native import Native, State, state

    win = window(a.size, "the Rust thread")
    sc = Scene(a.form)
    n = Native(sc, win, a.size, hz=0.0 if a.vsync else a.rate, rate=a.rate, carry=a.arm != "hold",
               realtime=a.arm == "rt")
    s, t0 = State(), time.monotonic()
    n.start(state(sc, a.size, 0.0, s, t0), a.addr)
    load, client, last, k, due = None, None, t0, 0, t0
    while (now := time.monotonic()) - t0 < WARM_S + a.seconds:
        if load is None and now - t0 >= WARM_S:
            load, began = Load(a.load), now
            client = _client(a, "--addr", a.addr) if a.client else None
        glfw.poll_events()
        if load:
            load.frame()
        sc.step(now - last)
        sc.fx.advance(now - last)     # the drawing advances it in the Python arms
        last = now
        n.publish(state(sc, a.size, now - t0, s, now))
        if a.addr:
            k += 1
            n.publish_reads(orjson.dumps([k, {"tempo": {"bpm": 120.0, "frame": k, "at": now},
                                              "shape": {"phases": sc.shape.phases}}]))
        due = max(due + 1.0 / HZ, now)
        time.sleep(max(0.0, due - time.monotonic()))
    while client is not None and client.poll() is None:     # still published to
        n.publish(state(sc, a.size, now - t0, s, time.monotonic()))
        time.sleep(1.0 / HZ)
    log, said, served = n.stop()
    if load:
        load.stop()
    if said.startswith("error"):
        raise SystemExit(said)
    log = log[log["presented"] >= began]
    got: dict = {}
    _read_client(client, a, got)
    return {**got, "at": log["presented"].tolist(), "motion_ms": _ms(log["presented"] - log["motion_at"]),
            "params_ms": _ms(log["presented"] - log["state_at"]), "cpu_ms": _ms(log["cpu"]),
            "schedule": said, "served": served}


def engine(a: argparse.Namespace) -> dict:
    """`app.main` with its swaps timed; the load starts once the patch is on air."""
    import glfw

    shown: list[float] = []
    cpus: list[float] = []
    load: list[Load] = []
    swap, poll, head = glfw.swap_buffers, glfw.poll_events, [0.0]

    def polled() -> None:
        head[0] = time.thread_time()
        poll()
        if load:
            load[0].frame()

    def swapped(win: Any) -> None:
        swap(win)
        if load:
            shown.append(time.monotonic())
            cpus.append(time.thread_time() - head[0])

    def control() -> None:
        code = "import sys; from hyperspace.cli import main; sys.exit(main(sys.argv[1:]))"
        end = time.monotonic() + 20
        while time.monotonic() < end:
            got = subprocess.run([sys.executable, "-c", code, "load", a.patch, "--air"], cwd=ROOT,
                                 capture_output=True, text=True, check=False)
            if got.returncode == 0:
                break
            time.sleep(0.5)
        else:
            print(got.stdout, got.stderr, file=sys.stderr)
            os.kill(os.getpid(), signal.SIGINT)
            return
        time.sleep(ENGINE_WARM_S)
        load.append(Load(a.load))
        client = _client(a, "--folder", str(folder())) if a.client else None
        time.sleep(a.seconds)
        load[0].stop()
        _read_client(client, a, done)
        done.update(at=list(shown), cpu_ms=_ms(cpus), motion_ms=[], params_ms=[])
        a.out.write_text(json.dumps(done))
        os.kill(os.getpid(), signal.SIGINT)

    # a home and a library of its own: nothing of the user's is read or written
    # (under /tmp: a socket's path has to be short)
    home = Path(tempfile.mkdtemp(prefix="render-spike-", dir="/tmp"))
    os.environ["HYPERSPACE_HOME"] = str(home)
    os.environ["HYPERSPACE_ENGINE"] = str(home / "control")
    from hyperspace import app, machinestore
    from hyperspace.daemon import folder

    for part in ("loadable", "patches"):
        shutil.copytree(ROOT / part, home / "library" / part)
    machinestore.write(home, machinestore.LIBRARY, {"path": str(home / "library")})
    machinestore.write(home, "dream", {"enabled": False})
    done: dict = {}
    glfw.swap_buffers, glfw.poll_events = swapped, polled
    threading.Thread(target=control, daemon=True).start()
    app.RENDER_SIZE = a.size
    sys.argv = ["hyperspace", "--engine", "--panel", "none"]
    try:
        app.main()
    finally:
        shutil.rmtree(home, ignore_errors=True)
    return done


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("arm", choices=("engine", "loop", "hold", "carry", "rt"))
    p.add_argument("load")
    p.add_argument("--seconds", type=float, default=10.0)
    p.add_argument("--size", type=int, nargs=2, default=(960, 540))
    p.add_argument("--form", type=int, default=15)
    p.add_argument("--patch", default=PATCH)
    p.add_argument("--client", action="store_true", help="a client reading 60 times a second beside it")
    p.add_argument("--vsync", action="store_true")
    p.add_argument("--rate", type=float, default=HZ, help="frames a second it is meant to show; without --vsync, the Rust thread's own timer")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.size = tuple(a.size)
    a.addr = f"ipc://{tempfile.gettempdir()}/render-spike-{os.getpid()}.sock" if a.client else ""
    got = {"engine": engine, "loop": loop}.get(a.arm, native)(a)
    a.out.write_text(json.dumps(got))


if __name__ == "__main__":
    main()
