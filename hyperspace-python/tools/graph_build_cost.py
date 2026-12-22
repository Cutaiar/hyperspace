"""What GRAPH's build costs the frame thread after each kind of edit (`graphread.read`).

    .venv/bin/python tools/graph_build_cost.py [--edits 20] [PATCH ...]

For each loadable patch named (by default the five `PATCHES`), a headless
engine with it loaded (`graph_json_cost.engine`) is edited, an edit and
then its opposite, each landed as a client's batch in the clients' slot,
and the panel's read of GRAPH after each (`graphread.read`, which builds
the edit layer's view and the client's copy again) is timed in the
thread's own CPU time. It prints a table, a row a patch and a column an
edit kind (`KINDS`), each the median of ``--edits`` reads, in ms:

- **route**: a route from LFO 1 onto a param no row targets, added and taken away;
- **cable**: the loadable patch's first wire, unwired and wired again;
- **node**: a smooth modifier added and dropped;
- **param**: an effect's on switch turned off and on (`graphview.key` reads it);
- **load**: another loadable patch loaded on air, then this one again;
- **held**: a read whose shape held, for scale;

a kind the patch cannot make (no wire, no effect switched on) is "–".

`edit_cost` is the measurement."""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hyperspace import library, surface
from hyperspace.surface import Command, graphread
from tools.graph_json_cost import engine

PATCHES = ("kinect/kinect-mirror", "flow/flow-obstacle-skeleton", "kinetic/kinetic-tunnel",
           "distort/distort-all-three", "nest/nest-1-effect")
KINDS = ("route", "cable", "node", "param", "load", "held")
OTHER = {"kinect/kinect-mirror": "kinetic/kinetic-tunnel"}    # what a load of each loads; else kinect-mirror


def other(name: str) -> str:
    return OTHER.get(name, "kinect/kinect-mirror")


def _land(r: SimpleNamespace, *cmds: Command) -> None:
    replies: list = []
    r.slot.send(r.me, surface.Batch(r.me.id, cmds), replies.append)
    r.step()
    assert replies and replies[0].ok, (cmds, replies)


def edits(r: SimpleNamespace, name: str) -> dict[str, Callable[[bool], None]]:
    """Each edit kind of `KINDS` on engine `r` (loaded with `name`) that
    the patch can make: called with True, the edit away from the patch as
    loaded; with False, back. A patch with no wire has no ``cable``, one
    with no effect switched on no ``param``."""
    spec = getattr(r.loaded_patch.graph, "spec", None)
    wire = next(iter(getattr(spec, "wires", None) or ()), None)
    fx = next((p.id for p in r.reg.group("fx") if p.id.endswith(".on") and p.value), None)

    def route(on: bool) -> None:
        (r.table.add if on else r.table.remove)(r.route)
        r.step()

    def cable(on: bool) -> None:
        _land(r, Command("unwire", wire.dst) if on else Command("wire", wire.dst, {"from": wire.src}))

    def node(on: bool) -> None:
        if on:
            _land(r, Command("add_node", "modifier", {"of": "smooth"}))
        else:
            mods = r.table.modifiers
            _land(r, Command("drop", list(mods.values() if isinstance(mods, dict) else mods)[-1].id))

    def param(on: bool) -> None:
        _land(r, Command("set", fx, {"on": not on}))

    def load(on: bool) -> None:
        _land(r, Command("load", library.LOADABLE, {"name": other(name) if on else name, "air": True}))

    def held(on: bool) -> None:
        r.step()
    got = {"route": route, "cable": cable, "node": node, "param": param, "load": load, "held": held}
    if wire is None:
        del got["cable"]
    if fx is None:
        del got["param"]
    return got


def edit_cost(r: SimpleNamespace, edit: Callable[[bool], None], n: int,
              clock: Callable[[], float] = time.thread_time,
              moved: list[bool] | None = None) -> list[float]:
    """`n` reads of GRAPH after `edit`, then its opposite, by turns, each
    timed by `clock`, in ms; whether each read built the view again is
    added to `moved`."""
    moved = [] if moved is None else moved
    was = graphread.read(r.api, r.me, r.deck, [])
    out = []
    for k in range(n):
        edit(k % 2 == 0)
        t0 = clock()
        now = graphread.read(r.api, r.me, r.deck, [])
        out.append((clock() - t0) * 1000.0)
        moved.append(now is not was)
        was = now
    return out


def measure(name: str, n: int) -> dict[str, float | None]:
    """Each edit kind's median read on loadable patch `name`; None for a
    kind the patch cannot make."""
    got: dict[str, float | None] = {}
    for kind in KINDS:
        with engine(name, also=(other(name),)) as r:
            edit = edits(r, name).get(kind)
            if edit is None:
                got[kind] = None
                continue
            moved: list[bool] = []
            got[kind] = statistics.median(edit_cost(r, edit, n, moved=moved))
            assert all(moved) if kind != "held" else not any(moved), (name, kind, moved)
    return got


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("patches", nargs="*")
    ap.add_argument("--edits", type=int, default=20)
    args = ap.parse_args()
    print("| patch | " + " | ".join(KINDS) + " |")
    print("|---|" + "---:|" * len(KINDS))
    for name in args.patches or PATCHES:
        m = measure(name, args.edits)
        print(f"| {name} | " + " | ".join("–" if m[k] is None else f"{m[k]:.2f}" for k in KINDS) + " |")


if __name__ == "__main__":
    main()
