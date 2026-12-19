"""What GRAPH's read costs a client in another process (`Surface.graph_json`).

    .venv/bin/python tools/graph_json_cost.py [--frames 120] [PATCH ...]

For each loadable patch named (``kinetic/kinetic-tunnel`` and the like;
by default three of `loadable/`), a headless engine with it loaded runs
frames (the clients' slot, the router, the LFOs, the apply) and a client holds GRAPH's view as
one in another process does (`graphmodel.Held`), reading once a frame. It prints, with nothing
expanded and with every node expanded:

- **whole**: the view as JSON, in KB, and what writing it (on the frame
  thread, on a shape change) and reading it back cost, in ms;
- **steady**: the answer a frame whose shape held, p50 and max in KB;
- **json read**: `graph_json` and its encoding on the frame thread, p50 in
  ms, beside **in-process**: the panel's own read (`Surface.graph`)."""

from __future__ import annotations

import argparse
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

from support.undo import DT, boot

from hyperspace import graphmodel, library, surface, undo
from hyperspace.surface.wire import server as wire_server

PATCHES = ("kinetic/kinetic-tunnel", "flow/flow-obstacle-skeleton", "kinect/kinect-mirror")


def _ms(fn, *args) -> tuple[float, object]:
    t0 = time.perf_counter()
    got = fn(*args)
    return (time.perf_counter() - t0) * 1000.0, got


def _written(view: graphmodel.View) -> bytes:
    return wire_server.encode(graphmodel.view_json(view))


def _read(data: bytes) -> graphmodel.View:
    return graphmodel.View.from_json(wire_server.decode(data))


def measure(name: str, frames: int) -> None:
    home = Path(tempfile.mkdtemp(prefix="hs-graph-"))
    try:
        r = boot(home)
        src = ROOT / "loadable" / f"{name}.json"
        folder = home / library.LOADABLE / src.parent.name
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, folder / src.name)
        assert r.loaded_patch.load(name) == [], name
        api = surface.Surface(deck=r.deck)
        me = api.hello("panel", role=surface.PANEL)
        slot = surface.ClientsDevice(api)

        def step() -> None:
            r.t += DT
            r.clock.tick(r.t)
            slot.poll(DT, r.t)
            r.router.modulate()
            r.reg.apply()
        step()
        every = sorted(n.id for n in api.graph(me).nodes)
        for opened in ([], every):
            held = graphmodel.Held()
            view = api.graph(me, opened)
            write, data = _ms(_written, view)
            read, _ = _ms(_read, data)
            held.take(wire_server.decode(wire_server.encode(api.graph_json(me, opened, None))))
            sizes, costs, direct = [], [], []
            for _ in range(frames):
                step()
                t0 = time.perf_counter()
                got = wire_server.encode(api.graph_json(me, opened, held.since()))
                cost = (time.perf_counter() - t0) * 1000.0
                held.take(wire_server.decode(got))
                sizes.append(len(got) / 1024.0)
                costs.append(cost)
                step()
                direct.append(_ms(api.graph, me, opened)[0])
            print(f"{name:30s} {'every node' if opened else 'collapsed':10s} "
                  f"whole {len(data) / 1024.0:6.1f} KB write {write:5.1f} ms read {read:5.1f} ms | "
                  f"steady p50 {statistics.median(sizes):5.2f} KB max {max(sizes):5.2f} KB | "
                  f"json read p50 {statistics.median(costs):5.2f} ms, in-process {statistics.median(direct):5.2f} ms")
    finally:
        undo.install(None)
        shutil.rmtree(home, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("patches", nargs="*", default=list(PATCHES))
    ap.add_argument("--frames", type=int, default=120)
    args = ap.parse_args()
    for name in args.patches:
        measure(name, args.frames)


if __name__ == "__main__":
    main()
