"""What the control API's server costs the frame, with 0, 1 and 2 clients.

    .venv/bin/python tools/control_cost.py [--seconds 10] [--clients 0 1 2] [--out RESULT.json]

A headless engine with `kinetic-tunnel` loaded and a `control` entry runs
60 frames a second (`tests/support/wire.py`). Each client is a separate
process using `hyperspace/surface/wire/client.py`: it says hello, reads the
snapshot, watches 20 ids on the fast feed, follows the events, and sends a
batch of two `set`s 30 times a second on average (exponential intervals, so
they do not lock to the frame), with a ramp running throughout. Per frame it
measures, on the frame thread:

- **serve**: the control device's own poll (events and feeds published,
  requests read and answered: `Server.cost`);
- **slot**: the whole scene-setter slot, the control device and the
  `ClientsDevice` that lands the batches, steps the ramps and reads the
  events and feeds.

and prints p50 / p99 / max in ms for each row, and the batch round trip the
clients saw."""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

WATCH = ["shape.1.bright", "shape.1.speed", "shape.1.depth4", "hueturn.1.speed", "hueturn.1.paint",
         "hueturn.1.turn", "fade.1.level", "kaleido.1.segments", "kaleido.1.swirl", "kaleido.1.zoom",
         "shape.1.scale", "shape.1.form", "shape.1.lines", "shape.1.points", "lfo.1.depth",
         "lfo.2.depth", "lfo.3.depth", "lfo.4.depth", "shape.1.plane.XY", "shape.1.plane.XW"]


def _client(folder: str, name: str, seconds: float, out: mp.Queue) -> None:
    from hyperspace.surface.wire.client import Engine, command

    rtt: list[float] = []
    events = feeds = 0
    with Engine.connect(folder, name=name) as eng:
        eng.subscribe(WATCH)
        eng.ramp("shape.1.speed", value=0.1, over=seconds * 2)
        rng = random.Random(name)
        end = time.monotonic() + seconds
        nxt = time.monotonic()
        while time.monotonic() < end:
            if time.monotonic() >= nxt:
                u = rng.random()
                t0 = time.perf_counter()
                r = eng.batch([command("set", "shape.1.bright", norm=0.5 + 0.3 * u),
                               command("set", "hueturn.1.paint", norm=u)], label="cost")
                rtt.append((time.perf_counter() - t0) * 1000.0)
                assert r.ok, r.refusal
                nxt += rng.expovariate(30.0)
            before = dict(eng.feed)
            events += len(eng.poll(max(0.0, min(nxt - time.monotonic(), 0.01))))
            feeds += eng.feed != before
    out.put({"name": name, "rtt": rtt, "events": events, "feeds": feeds})


def _pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else 0.0


def run(n: int, seconds: float) -> dict:
    from support.wire import Engine as Rig

    home = Path(tempfile.mkdtemp(prefix="cost-")) / "home"
    rig = Rig(home)
    rig.start(hz=60.0)
    try:
        out: mp.Queue = mp.Queue()
        procs = [mp.Process(target=_client, args=(str(rig.dir), f"c{i}", seconds, out)) for i in range(n)]
        for p in procs:
            p.start()
        time.sleep(1.0)                  # the clients connect and read their snapshots
        with rig.lock:
            k = len(rig.costs)
        time.sleep(max(seconds - 1.5, 0.5) if n else seconds)
        with rig.lock:
            serve, slot = rig.costs[k:], rig.landing[k:]
        got = [out.get(timeout=seconds + 30) for _ in procs]
        for p in procs:
            p.join()
    finally:
        rig.close()
        shutil.rmtree(home.parent, ignore_errors=True)
    if not serve:
        raise SystemExit("no frames measured: run for longer (--seconds)")
    rtt = [x for g in got for x in g["rtt"]]
    return {"clients": n, "frames": len(serve),
            "serve_ms": [round(_pct(serve, q), 3) for q in (0.5, 0.99)] + [round(max(serve), 3)],
            "slot_ms": [round(_pct(slot, q), 3) for q in (0.5, 0.99)] + [round(max(slot), 3)],
            "batches": len(rtt),
            "rtt_ms": [round(_pct(rtt, q), 2) for q in (0.5, 0.99)] if rtt else [],
            "events": sum(g["events"] for g in got), "feeds": sum(g["feeds"] for g in got)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--clients", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    mp.set_start_method("spawn")
    rows = [run(n, a.seconds) for n in a.clients]
    print("| clients | serve ms p50 / p99 / max | slot ms p50 / p99 / max | batches | round trip ms p50 / p99 |")
    print("|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['clients']} | {' / '.join(map(str, r['serve_ms']))} | "
              f"{' / '.join(map(str, r['slot_ms']))} | {r['batches']} | "
              f"{' / '.join(map(str, r['rtt_ms'])) or '—'} |")
    if a.out:
        a.out.write_text(json.dumps({"python": sys.version.split()[0], "platform": sys.platform,
                                     "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
