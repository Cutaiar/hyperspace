"""What GRAPH's read costs the engine's frame thread for a client in another process (`Surface.graph_json`).

    .venv/bin/python tools/graph_json_cost.py [--changes 20] [--frames 60] [--opened] [PATCH ...]

For each loadable patch named (``kinetic/kinetic-tunnel`` and the like; by
default every one under `loadable/`, the largest view first), a headless
engine with it loaded runs frames (the clients' slot, the router, the LFOs,
the apply) and a client holds GRAPH's view as one in another process does
(`graphmodel.Held`). It prints a row a patch, with nothing expanded (with
``--opened``, every node expanded):

- **KB**: the whole view as JSON;
- a **shape change** on the frame thread, the median of ``--changes`` of
  them (a route from LFO 1 onto a param no row targets added, then taken
  away again), stage by stage, in ms:
  **build** (`graphread.read` building the view and the client's copy,
  which the in-process panel pays too), **tables** (`graphmodel.Tables` and
  `view_readings`), **json** (`graphmodel.view_json`), **encode**
  (`wire.server.encode`, orjson), **send** (a ROUTER as the server's hands the bytes
  to libzmq, NOBLOCK, over ipc), and **wire**: tables + json + encode +
  send, what a client in another process costs the frame beyond the build;
- **stdlib**: the same answer encoded by the standard library's `json`
  (`wire.server.encode_json`), for scale: not on the frame;
- **decode** and **take**: the client reading the whole view back
  (`wire.server.decode`, then `Held.take`), in the panel's process, not the
  engine's;
- **steady**: a frame whose shape held, its answer p50 in KB and its
  `graph_json` and encoding p50 in ms, beside **in-process**: the panel's
  own read (`Surface.graph`) p50 in ms.

`shape_change` is the measurement, read by the test that holds the frame
to its budget (`tests/surface/test_graph_json.py`)."""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import statistics
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

from support.undo import DT, boot

from hyperspace import graphmodel, library, routing, surface, undo
from hyperspace.surface import graphread
from hyperspace.surface.wire import server as wire_server

STAGES = ("build", "tables", "json", "encode", "send")
# the route a shape change adds and takes away: LFO 1 onto a param no row targets
SOURCE, OP, VALUE = "lfo:0", "push", 0.25


def patches() -> list[str]:
    """Every loadable patch, by its name (``kinetic/kinetic-tunnel``)."""
    return [f"{p.parent.name}/{p.stem}" for p in sorted((ROOT / "loadable").rglob("*.json"))]


@contextlib.contextmanager
def engine(name: str, also: tuple[str, ...] = ()) -> Iterator[SimpleNamespace]:
    """A headless engine with loadable patch `name` loaded and a panel's
    session on it (`api`, `me`, and its clients' slot `slot`, where a batch
    lands); `step()` runs one frame. The loadable patches `also` are in its
    library too, to load."""
    home = Path(tempfile.mkdtemp(prefix="hs-graph-"))
    try:
        r = boot(home)
        for each in (name, *also):
            src = ROOT / "loadable" / f"{each}.json"
            folder = home / library.LOADABLE / src.parent.name
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, folder / src.name)
        assert r.loaded_patch.load(name) == [], name
        r.api = surface.Surface(deck=r.deck)
        r.me = r.api.hello("panel", role=surface.PANEL)
        slot = r.slot = surface.ClientsDevice(r.api)

        def step() -> None:
            r.t += DT
            r.clock.tick(r.t)
            slot.poll(DT, r.t)
            r.router.modulate()
            r.reg.apply()
        r.step = step
        step()
        taken = {b.target for b in r.table.bindings}
        r.route = next(routing.Binding(SOURCE, p.id, OP, VALUE) for p in sorted(r.reg, key=lambda p: p.id)
                       if p.modulatable and p.id not in taken)
        yield r
    finally:
        undo.install(None)
        shutil.rmtree(home, ignore_errors=True)


@contextlib.contextmanager
def wire() -> Iterator[Any]:
    """`send(data)`: `data` handed to a ROUTER as the server's (NOBLOCK, to a
    DEALER over ipc), the DEALER's copy read and let go."""
    import zmq
    folder = Path(tempfile.mkdtemp(prefix="hs-wire-"))
    ctx = zmq.Context(io_threads=1)
    router = ctx.socket(zmq.ROUTER)
    router.setsockopt(zmq.ROUTER_MANDATORY, 1)
    dealer = ctx.socket(zmq.DEALER)
    dealer.setsockopt(zmq.IDENTITY, b"panel")
    try:
        addr = f"ipc://{folder}/cmd.sock"
        router.bind(addr)
        dealer.connect(addr)
        dealer.send(b"hello")
        router.recv_multipart()               # the peer known: an answer may go to it

        def send(data: bytes) -> None:
            router.send_multipart([b"panel", data], zmq.NOBLOCK)
            dealer.recv()
        yield send
    finally:
        router.close(0)
        dealer.close(0)
        ctx.term()
        shutil.rmtree(folder, ignore_errors=True)


def _timed(fn: Any, *args: Any, clock: Any = time.perf_counter) -> tuple[float, Any]:
    t0 = clock()
    got = fn(*args)
    return (clock() - t0) * 1000.0, got


def _encode_in_python(doc: Any) -> int:
    """`doc` encoded by the standard library's encoder written in Python,
    which `iterencode` walks a value at a time; how many pieces it made."""
    return sum(1 for _ in json.JSONEncoder().iterencode(doc))


def shape_change(r: SimpleNamespace, opened: list[str], send: Any = None,
                 clock: Any = time.perf_counter) -> dict[str, float]:
    """One shape change on engine `r` (`engine`): a route added if it is not
    there, else taken away, a frame run, and GRAPH's read for a client in
    another process made of the new view, stage by stage (`STAGES`), in ms,
    as `Surface.graph_json` and the server pay them; ``send`` 0 without a
    `wire`. Also ``kb``, the whole view's size, and ``take``, the client's
    reading of it (``decode``, then ``take``), and ``stdlib``, the same answer encoded by the standard
    library's `json` (`wire.server.encode_json`), and ``python``, the same
    answer encoded by that library's encoder in Python: the yardsticks the
    budget test measures the stages by, the C stages and the Python ones. `clock` times each stage: the wall's by default;
    `time.thread_time`, the thread's own CPU time, leaves out the time
    another process held the CPU."""
    if r.route in r.table.bindings:
        r.table.remove(r.route)
    else:
        r.table.add(r.route)
    r.step()
    held = r.api.__dict__.get("graph_reads", {}).get((r.me.id, id(r.deck)))
    out: dict[str, float] = {}
    out["build"], view = _timed(graphread.read, r.api, r.me, r.deck, opened, clock=clock)
    assert held is None or held[2] is not view, "the route moved no shape"
    t0 = clock()
    tables = graphmodel.Tables(view)
    graphmodel.view_readings(view, tables)
    out["tables"] = (clock() - t0) * 1000.0
    out["json"], doc = _timed(graphmodel.view_json, view, tables, clock=clock)
    answer = {"op": "read", "ask": 1, "read": [{"v": {"shape": 1, "serial": 0, "view": doc}}]}
    out["encode"], data = _timed(wire_server.encode, answer, clock=clock)
    out["stdlib"] = _timed(wire_server.encode_json, answer, clock=clock)[0]
    out["send"] = _timed(send, data)[0] if send is not None else 0.0
    out["kb"] = len(data) / 1024.0
    out["decode"], got = _timed(wire_server.decode, data)
    out["python"] = _timed(_encode_in_python, got, clock=clock)[0]
    out["take"] = _timed(graphmodel.Held().take, got["read"][0]["v"])[0]
    return out


def wire_ms(stages: dict[str, float]) -> float:
    """What a shape change costs the frame for a client in another process
    beyond the build: tables, json, encode and send."""
    return stages["tables"] + stages["json"] + stages["encode"] + stages["send"]


def measure(name: str, changes: int, frames: int, opened_all: bool) -> dict[str, Any]:
    with engine(name) as r, wire() as send:
        opened = sorted(n.id for n in r.api.graph(r.me).nodes) if opened_all else []
        runs = [shape_change(r, opened, send) for _ in range(changes)]
        held = graphmodel.Held()
        held.take(wire_server.decode(wire_server.encode(r.api.graph_json(r.me, opened, None))))
        sizes, costs, direct = [], [], []
        for _ in range(frames):
            r.step()
            ms, got = _timed(lambda: wire_server.encode(r.api.graph_json(r.me, opened, held.since())))
            held.take(wire_server.decode(got))
            sizes.append(len(got) / 1024.0)
            costs.append(ms)
            r.step()
            direct.append(_timed(r.api.graph, r.me, opened)[0])
    med = {k: statistics.median(x[k] for x in runs) for k in (*STAGES, "kb", "stdlib", "decode", "take")}
    med["wire"] = statistics.median(wire_ms(x) for x in runs)
    med["steady_kb"], med["steady_ms"] = statistics.median(sizes), statistics.median(costs)
    med["in_process"] = statistics.median(direct)
    return med


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("patches", nargs="*")
    ap.add_argument("--changes", type=int, default=20)
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--opened", action="store_true", help="every node expanded")
    args = ap.parse_args()
    rows = [(name, measure(name, args.changes, args.frames, args.opened))
            for name in (args.patches or patches())]
    rows.sort(key=lambda x: -x[1]["kb"])
    cols = ("KB", *STAGES, "wire", "stdlib", "decode", "take", "steady KB", "steady ms", "in-process")
    print("| patch | " + " | ".join(cols) + " |")
    print("|---|" + "---:|" * len(cols))
    for name, m in rows:
        vals = (m["kb"], *(m[k] for k in STAGES), m["wire"], m["stdlib"], m["decode"], m["take"], m["steady_kb"], m["steady_ms"], m["in_process"])
        print(f"| {name} | " + " | ".join(f"{v:.1f}" if i == 0 else f"{v:.2f}" for i, v in enumerate(vals))
              + " |")


if __name__ == "__main__":
    main()
