"""A render thread Python does not own, against today's frame, under the same load.

    tools/render_spike/build.sh
    .venv/bin/python -m tools.render_spike.run                        # about a minute
    .venv/bin/python -m tools.render_spike.run --cells carry:crowd rt:crowd
    .venv/bin/python -m tools.render_spike.run --cells engine:idle engine:worker --client --size 320 180
    .venv/bin/python -m tools.render_spike.run --vsync --hz 120       # on a Mac: paced by the display

A cell is ``arm:load`` (`arms.py`, `load.py`), each run in a process of its own, one at a
time, by the interpreter this runs under (a free-threaded one: ``PYTHON_GIL=0 PYTHON -m …``).
The table: the time between two presented frames, how many ran longer than
one and a half periods, how old the motion and the params on screen were when they were shown,
the frame's own CPU, and with ``--client`` the round trip of a client's read. Nothing here is
part of the app."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from .load import LOADS

ROOT = Path(__file__).resolve().parents[2]
CELLS = [f"{arm}:{load}" for load in ("idle", "worker", "hog", "hold", "stall")
         for arm in ("loop", "carry")]
UP_AND_DOWN_S = 100.0     # a run's launch, warm-up and end, past the seconds it measures
HEAD = ("cell", "frames", "interval ms p50 / p99 / worst", "late", "motion age", "params age",
        "CPU p50", "read ms p50 / p99 / worst")


def finished(cmd: list[str], within: float, env: dict[str, str]) -> str:
    """`cmd` run to its end, or stopped after `within` seconds; what it said on stderr. It has
    a process group of its own, ended with it: a load's busy processes never outlive it."""
    with tempfile.TemporaryFile("w+") as err:
        p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=err, start_new_session=True)
        try:
            p.wait(within)
        except subprocess.TimeoutExpired:
            print(f"stopped after {within:.0f} s", file=err, flush=True)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
        err.seek(0)
        return err.read()


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def three(xs: list[float]) -> str:
    return " / ".join(f"{pct(xs, q):.1f}" for q in (0.5, 0.99, 1.0)) if xs else "–"


def summary(name: str, runs: list[dict], hz: float) -> dict:
    """The runs of one cell together."""
    gaps = [(b - a) * 1000.0 for r in runs for a, b in zip(r["at"], r["at"][1:], strict=False)]
    late = sum(g > 1500.0 / hz for g in gaps)

    def all_of(k: str) -> list[float]:
        return [x for r in runs for x in r.get(k, ())]

    reads = [x for r in runs for x in r.get("read", {}).get("ms", ())]
    return {"cell": name, "frames": len(gaps), "interval": three(gaps),
            "late": f"{100.0 * late / max(len(gaps), 1):.1f} %", "motion": three(all_of("motion_ms")),
            "params": three(all_of("params_ms")),
            "cpu": f"{pct(all_of('cpu_ms'), 0.5):.1f}" if all_of("cpu_ms") else "–",
            "read": three(reads), "schedule": runs[0].get("schedule", "")}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cells", nargs="+", default=CELLS, metavar="ARM:LOAD", help=f"loads: {', '.join(LOADS)}")
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--size", type=int, nargs=2, default=(640, 360))
    p.add_argument("--form", type=int, default=15)
    p.add_argument("--patch", default="")
    p.add_argument("--client", action="store_true")
    p.add_argument("--vsync", action="store_true")
    p.add_argument("--hz", type=float, default=60.0, help="the rate a late frame is judged against, and the Rust thread's timer")
    p.add_argument("--json", type=Path)
    a = p.parse_args()
    got: dict[str, list[dict]] = {c: [] for c in a.cells}
    # software GL: its workers are held to half of a small machine, the same for every arm
    env = {"LP_NUM_THREADS": "2", **os.environ}
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(a.repeat):
            for cell in a.cells:
                arm, load = cell.split(":")
                out = Path(tmp) / "one.json"
                out.unlink(missing_ok=True)
                said = finished(
                    [sys.executable, "-m", "tools.render_spike.arms", arm, load, "--seconds", str(a.seconds),
                     "--size", *map(str, a.size), "--form", str(a.form), "--out", str(out),
                     *(["--patch", a.patch] if a.patch else []), *(["--client"] if a.client else []),
                     "--rate", str(a.hz), *(["--vsync"] if a.vsync else [])], a.seconds + UP_AND_DOWN_S, env)
                one = json.loads(out.read_text()) if out.exists() else {}
                if one.get("at"):
                    got[cell].append(one)
                else:
                    print(f"{cell}: no frames\n{said[-2000:]}", file=sys.stderr)
                print(f"-- {cell}, run {k + 1}", file=sys.stderr)
    rows = [summary(c, r, a.hz) for c, r in got.items() if r]
    print("| " + " | ".join(HEAD) + " |\n|" + "---|" * len(HEAD))
    for r in rows:
        print("| " + " | ".join(str(r[k]) for k in ("cell", "frames", "interval", "late", "motion",
                                                    "params", "cpu", "read")) + " |")
    for r in rows:
        if r["schedule"]:
            print(f"\n{r['cell']}: schedule {r['schedule']}")
    if a.json:
        a.json.write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
