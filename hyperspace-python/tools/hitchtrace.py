#!/usr/bin/env python3
"""Where the frame thread is when a frame runs long: the engine run under a
stack dump that needs no GIL, beside every frame's time, then summarised.

    .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60
    .venv/bin/python tools/hitchtrace.py --from-start --seconds 40      # the warm-up
    .venv/bin/python tools/hitchtrace.py --guard --set render.PassTimer.LAG=8
    .venv/bin/python tools/hitchtrace.py summary RUN_DIR                # summarise again

`run` starts the app in this process (by default ``--engine``, its panel a
process of its own; anything after ``--`` replaces it), so stop a running engine first
(``hyperspace engine stop``): a second engine replaces the first. Each
``glfw.poll_events`` (once a frame, at its head) notes the frame that just
ended and re-arms ``faulthandler.dump_traceback_later(ms)``. The dump runs on
faulthandler's own C thread, which takes no GIL, so it is written only when a
frame has run `ms` past its head, and shows every thread where it was then.
Dumps and long frames pair in order: the k-th dump belongs to the k-th frame
that ran past `ms`.

A control thread loads ``--load`` through ``hyperspace load --air`` once this
engine serves control, waits ``--warmup`` seconds (none with
``--from-start``), records for ``--seconds``, writes the run and quits the app
as Ctrl-C does. The load goes on air because a deck off air draws nothing at
the crossfader's end: loaded there, the patch would not be in the times. A
load that is refused, finds no engine or lands on a deck off air is said in
the summary, and the run exits 1: its times are of whatever else was on air.

The media channels' statuses are read just before the recording (not with
``--from-start``) and just after it, never in it: a read costs a frame. A
channel that is not ``ready``, a camera ``lost`` say, feeds the patch no
picture, so the times are not the patch's either; the summary shows it, and
the exit code does not.

``--guard``
installs `hyperspace.glguard` on the frame thread, timed, so each frame's
calls that wait for the GPU are kept with their ms. ``--set MOD.NAME=VALUE``
sets a constant of ``hyperspace.MOD`` before the app starts (an A/B with no
edit), and ``--no-pass-timer`` runs with the render graph's GPU timer off.

The run's folder (``--out``, by default under `RUNS`) holds ``frames.json``
(every frame's ms, the GC pauses, the guard's calls by frame), ``stacks.txt``
(the raw dumps) and ``summary.json`` / ``summary.txt``: how the load went
(``said``, ``loaded``), the ``channels`` at the ``start`` and ``end``, frame-time
percentiles and counts over the thresholds, the dumps' main-thread stacks
grouped by their innermost frames of the package with the ms of the frames
they held, and the guard's sites with their waits. Standard library only, but
for the app it runs."""

from __future__ import annotations

import argparse
import ast
import faulthandler
import gc
import importlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "docs" / "plans" / "assets" / "113-frame-time" / "runs"
APP_ARGS = ("--engine",)
OVER_MS = (16.7, 25.0, 33.4, 50.0, 100.0)
PACKAGE = "hyperspace"
DEPTH = 4            # frames of the package that name a stack's group
TOP = 15
LOAD_WAIT_S = 60.0   # the most `--load` waits for the engine to serve control
OFF_AIR = "off air"  # how `hyperspace load` ends its line for a deck off air
LOAD_CODE = "import sys; from hyperspace.cli import main; sys.exit(main(sys.argv[1:]))"

HEAD = re.compile(r"^Timeout \(")
THREAD = re.compile(r"^(?:Current thread|Thread) (0x[0-9a-fA-F]+)")
FRAME = re.compile(r'^\s+File "(?P<file>[^"]+)", line (?P<line>\d+) in (?P<func>.+)$')


# ---- reading a run

def percentile(sorted_ms: list[float], q: float) -> float:
    """The nearest-rank `q` (0 to 1) of a sorted list; 0.0 for an empty one."""
    if not sorted_ms:
        return 0.0
    return sorted_ms[min(len(sorted_ms) - 1, max(0, math.ceil(q * len(sorted_ms)) - 1))]


def dumps(text: str, main: int | None = None) -> list[list[tuple[str, int, str]]]:
    """Each dump of `text` (faulthandler's ``Timeout`` blocks) as the main
    thread's frames, innermost first, (file, line, function) each. The main
    thread is the one with ident `main`; with no ident, the last thread listed
    (faulthandler lists the main thread last)."""
    out: list[list[tuple[str, int, str]]] = []
    threads: dict[int, list[tuple[str, int, str]]] = {}
    order: list[int] = []
    at: int | None = None

    def close() -> None:
        if not order:
            return
        pick = main if main is not None and main in threads else order[-1]
        out.append(threads[pick])

    for line in text.splitlines():
        if HEAD.match(line):
            close()
            threads, order, at = {}, [], None
            continue
        m = THREAD.match(line)
        if m:
            at = int(m.group(1), 16)
            threads[at] = []
            order.append(at)
            continue
        m = FRAME.match(line)
        if m and at is not None:
            threads[at].append((m.group("file"), int(m.group("line")), m.group("func")))
    close()
    return out


def module_of(path: str) -> str | None:
    """The dotted module of `path` inside the package, or None outside it: the
    last folder named for the package below which every part is a name."""
    parts = Path(path).with_suffix("").parts
    for i in range(len(parts) - 2, -1, -1):
        if parts[i] == PACKAGE and all(p.isidentifier() for p in parts[i + 1:]):
            return ".".join(parts[i:])
    return None


def group(stack: list[tuple[str, int, str]], depth: int = DEPTH) -> str:
    """A stack's group: its innermost frame (whatever its module), then the
    innermost `depth` frames of the package, as ``module:function``."""
    if not stack:
        return "(no stack)"
    f, _, fn = stack[0]
    first = f"{module_of(f) or Path(f).parent.name + '/' + Path(f).name}:{fn}"
    ours = [f"{m}:{fn}" for f, _, fn in stack if (m := module_of(f)) is not None][:depth]
    return " < ".join([first, *[o for o in ours if o != first]])


def frame_stats(ms: list[float]) -> dict[str, Any]:
    s = sorted(ms)
    if not s:
        return {"count": 0}
    return {"count": len(s), "mean_ms": round(sum(s) / len(s), 3),
            "p50_ms": round(percentile(s, 0.5), 3), "p99_ms": round(percentile(s, 0.99), 3),
            "max_ms": round(s[-1], 3),
            "over": {f"{lim:g}": sum(1 for x in s if x > lim) for lim in OVER_MS}}


def summarise(frames: dict[str, Any], stacks: str, top: int = TOP) -> dict[str, Any]:
    """The run's summary (see the module) from ``frames.json``'s document and
    ``stacks.txt``'s text."""
    ms = [float(x) for x in frames.get("frames_ms", [])]
    trace_ms = float(frames.get("ms", 0.0))
    long_ = [x for x in ms if x > trace_ms] if trace_ms > 0 else []
    got = dumps(stacks, frames.get("main"))
    groups: dict[str, list[float]] = defaultdict(list)
    for k, stack in enumerate(got):
        groups[group(stack)].append(long_[k] if k < len(long_) else float("nan"))
    rows = []
    for name, held in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:top]:
        real = sorted(x for x in held if not math.isnan(x))
        rows.append({"stack": name, "dumps": len(held),
                     "share": round(len(held) / max(len(got), 1), 3),
                     "frame_p50_ms": round(percentile(real, 0.5), 2),
                     "frame_max_ms": round(real[-1], 2) if real else None})
    sites: dict[str, dict[str, Any]] = {}
    per: dict[str, list[float]] = defaultdict(list)
    in_long: Counter[str] = Counter()
    for k, calls in enumerate(frames.get("guard", []) or []):
        slow = trace_ms > 0 and k < len(ms) and ms[k] > trace_ms
        for kind, where, wait in calls:
            key = f"{kind} {where}"
            per[key].append(float(wait))
            if slow:
                in_long[key] += 1
    for key, waits in sorted(per.items(), key=lambda kv: -sum(kv[1])):
        w = sorted(waits)
        sites[key] = {"calls": len(w), "total_ms": round(sum(w), 2),
                      "p50_ms": round(percentile(w, 0.5), 3), "p99_ms": round(percentile(w, 0.99), 3),
                      "max_ms": round(w[-1], 3), "in_long_frames": in_long[key]}
    gcs = [float(p) for _, p in frames.get("gc", [])]
    return {"frames": frame_stats(ms), "trace_ms": trace_ms, "long_frames": len(long_),
            "dumps": len(got), "stacks": rows, "guard": sites,
            "gc": {"count": len(gcs), "max_ms": round(max(gcs), 2) if gcs else 0.0,
                   "total_ms": round(sum(gcs), 2)},
            "said": list(frames.get("said") or []), "loaded": frames.get("loaded"),
            "channels": frames.get("channels") or {},
            "settings": frames.get("settings", {})}


def as_text(summary: dict[str, Any]) -> str:
    """`summarise`'s document for a person."""
    f = summary["frames"]
    out = [(f"frames {f.get('count', 0)}: mean {f.get('mean_ms')} p50 {f.get('p50_ms')} "
            f"p99 {f.get('p99_ms')} max {f.get('max_ms')} ms; over {f.get('over')}"),
           (f"dumps {summary['dumps']} for {summary['long_frames']} frames over "
            f"{summary['trace_ms']:g} ms; gc {summary['gc']}"),
           f"settings {summary['settings']}"]
    if summary["loaded"] is False:
        out.append("LOAD FAILED: these times are not the patch's")
    out += summary["said"]
    for when, rows in summary["channels"].items():
        out += [f"channel {c} at the {when}: {r['source']} {r['status']}" for c, r in rows.items()]
    out += ["", "stacks (dumps, share, frame p50 / max ms):"]
    for r in summary["stacks"]:
        out.append(f"  {r['dumps']:5d} {r['share']:6.1%} {r['frame_p50_ms']:8} "
                   f"{r['frame_max_ms']!s:>8}  {r['stack']}")
    if summary["guard"]:
        out += ["", "GL calls that wait (calls, total / p50 / p99 / max ms, in long frames):"]
        for key, s in summary["guard"].items():
            out.append(f"  {s['calls']:6d} {s['total_ms']:9.2f} {s['p50_ms']:7.3f} {s['p99_ms']:7.3f} "
                       f"{s['max_ms']:7.3f} {s['in_long_frames']:5d}  {key}")
    return "\n".join(out) + "\n"


def write_summary(folder: Path) -> dict[str, Any]:
    """Summarise the run in `folder` and write ``summary.json`` and ``summary.txt``."""
    frames = json.loads((folder / "frames.json").read_text())
    stacks = (folder / "stacks.txt").read_text(errors="replace") if (folder / "stacks.txt").exists() else ""
    s = summarise(frames, stacks)
    (folder / "summary.json").write_text(json.dumps(s, indent=1) + "\n")
    (folder / "summary.txt").write_text(as_text(s))
    return s


# ---- running one

def setting(text: str) -> tuple[str, str, Any]:
    """``MOD.NAME=VALUE`` (a dotted name inside ``hyperspace.MOD``; VALUE a
    Python literal) as (module, attribute path, value)."""
    name, eq, raw = text.partition("=")
    if not eq or "." not in name:
        raise argparse.ArgumentTypeError(f"--set wants MOD.NAME=VALUE, not {text!r}")
    try:
        value = ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        raise argparse.ArgumentTypeError(f"--set {text!r}: {raw!r} is no Python literal") from None
    mod, _, path = name.partition(".")
    return mod, path, value


def apply_setting(mod: str, path: str, value: Any) -> Any:
    """Set ``hyperspace.<mod>.<path>`` to `value`; the value it had."""
    obj: Any = importlib.import_module(f"{PACKAGE}.{mod}")
    *heads, last = path.split(".")
    for h in heads:
        obj = getattr(obj, h)
    if not hasattr(obj, last):
        raise SystemExit(f"--set: {PACKAGE}.{mod}.{path} does not exist")
    old = getattr(obj, last)
    setattr(obj, last, value)
    return old


def no_pass_timer() -> None:
    """The render graph's GPU timer made as a context with no timer queries
    would make it: off, so no query is begun, ended or read."""
    from hyperspace import render

    def off(self, ctx) -> None:
        self.ctx, self.on, self.note = ctx, False, "GPU timing off (hitchtrace --no-pass-timer)"
        self._free, self._frame, self._pending, self._ms = [], [], [], {}
        self.watch = None

    render.PassTimer.__init__ = off      # type: ignore[method-assign]


def load_command(name: str) -> list[str]:
    """The command that puts patch `name` on air."""
    return [sys.executable, "-c", LOAD_CODE, "load", "--air", name]


def serving() -> bool:
    """Does the engine in this process serve control yet? It holds the engine's
    lock well before it does, and `hyperspace load` is refused in between."""
    from hyperspace import daemon

    return (daemon.owner() or {}).get("pid") == os.getpid()


def load_when_up(name: str, said: list[str]) -> bool:
    """`load_command` run once this engine serves control, within `LOAD_WAIT_S`:
    whether `name` is on air. `said` gets the outcome in words either way."""
    end = time.monotonic() + LOAD_WAIT_S
    while not serving():
        if time.monotonic() >= end:
            said.append(f"load {name}: no engine answered in {LOAD_WAIT_S:g} s")
            return False
        time.sleep(0.5)
    p = subprocess.run(load_command(name), capture_output=True, text=True, check=False)
    words = (p.stdout + p.stderr).strip()
    said.append(f"load {name}: exit {p.returncode}: {words[:200]}")
    return p.returncode == 0 and not p.stdout.strip().endswith(OFF_AIR)


def channel_statuses(said: list[str]) -> dict[str, dict[str, str]]:
    """The media channels that hold a source, on the deck `load_command` loads:
    each one's ``source`` and ``status``. Empty when the engine cannot be
    asked, and `said` gets why."""
    from hyperspace import cli, probe

    try:
        eng = cli.connect()
        try:
            got = probe.asked(eng, [["media_channels", [], {}]])[0]["channels"]
        finally:
            eng.close()
    except Exception as e:  # noqa: BLE001 — a status that cannot be read must not lose the run
        said.append(f"channels not read: {e}")
        return {}
    out = {}
    for c, ch in got.items():
        source = dict(enumerate(ch["bin"])).get(ch["slot"])
        if source is not None:
            out[c] = {"source": source, "status": ch["status"]}
    return out


class Trace:
    """The wrapper round ``glfw.poll_events`` and the control thread."""

    def __init__(self, args: argparse.Namespace, out: Path):
        self.args, self.out = args, out
        self.ms = float(args.ms)
        self.frames: list[float] = []
        self.gcs: list[tuple[int, float]] = []
        self.calls: list[list[tuple[str, str, float]]] = []
        self.said: list[str] = []
        self.loaded: bool | None = None          # None: no load asked for, or not done yet
        self.channels: dict[str, dict[str, dict[str, str]]] = {}
        self.armed = threading.Event()
        self.dump: Any = None
        self.last: float | None = None
        self.guard: Any = None
        self._gc_t0 = 0.0

    def install(self) -> None:
        import glfw

        orig = glfw.poll_events
        clock = time.perf_counter

        def poll():
            now = clock()
            if self.armed.is_set():
                if self.last is not None:
                    self.frames.append(round((now - self.last) * 1000.0, 3))
                    if self.guard is not None:
                        self.calls.append([(c.kind, c.site, round(c.ms, 3)) for c in self.guard.frame()])
                faulthandler.cancel_dump_traceback_later()
                faulthandler.dump_traceback_later(self.ms / 1000.0, file=self.dump)
            self.last = now
            return orig()

        glfw.poll_events = poll
        gc.callbacks.append(self._gc)
        if self.args.guard:
            from hyperspace import glguard
            self.guard = glguard.install(threading.get_ident(), timed=True)
        threading.Thread(target=self._control, name="hitchtrace", daemon=True).start()

    def _gc(self, phase: str, info: dict) -> None:
        if phase == "start":
            self._gc_t0 = time.perf_counter()
        elif self.armed.is_set():
            self.gcs.append((int(info.get("generation", -1)), round((time.perf_counter() - self._gc_t0) * 1000.0, 3)))

    def _control(self) -> None:
        a = self.args
        if a.load:
            self.loaded = load_when_up(a.load, self.said)
        if not a.from_start:
            time.sleep(a.warmup)
            self.channels["start"] = channel_statuses(self.said)
        self.dump = open(self.out / "stacks.txt", "wb", buffering=0)  # noqa: SIM115 — faulthandler writes its fd
        if self.guard is not None:
            self.guard.frame()
        self.last = None
        self.armed.set()
        time.sleep(a.seconds)
        self.armed.clear()
        faulthandler.cancel_dump_traceback_later()
        self.dump.close()
        self.channels["end"] = channel_statuses(self.said)
        self.write()
        os.kill(os.getpid(), signal.SIGINT)      # quit as Ctrl-C does

    def write(self) -> None:
        a = self.args
        doc = {"ms": self.ms, "main": threading.main_thread().ident, "frames_ms": self.frames,
               "gc": self.gcs, "guard": self.calls if self.guard is not None else None,
               "said": self.said, "loaded": self.loaded, "channels": self.channels,
               "settings": {"load": a.load, "warmup_s": 0.0 if a.from_start else a.warmup,
                            "seconds": a.seconds, "guard": bool(a.guard), "set": a.set_raw,
                            "no_pass_timer": bool(a.no_pass_timer), "app": a.app}}
        (self.out / "frames.json").write_text(json.dumps(doc) + "\n")
        print(as_text(write_summary(self.out)), file=sys.stderr, flush=True)
        print(f"hitchtrace: wrote {self.out}", file=sys.stderr, flush=True)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hitchtrace", description=__doc__.split("\n\n")[0])
    p.add_argument("--ms", type=float, default=25.0, help="a frame this long dumps the stacks (default 25)")
    p.add_argument("--warmup", type=float, default=20.0, help="seconds before recording (default 20)")
    p.add_argument("--from-start", action="store_true", help="record from the first frame: the warm-up")
    p.add_argument("--seconds", type=float, default=60.0, help="seconds recorded (default 60)")
    p.add_argument("--load", metavar="PATCH", help="a loadable patch to load on air first, by its library name")
    p.add_argument("--guard", action="store_true", help="time the frame thread's GL calls that wait")
    p.add_argument("--set", dest="sets", action="append", type=setting, default=[], metavar="MOD.NAME=VALUE",
                   help="a constant of hyperspace.MOD set before the app starts (repeatable)")
    p.add_argument("--no-pass-timer", action="store_true", help="the render graph's GPU timer off")
    p.add_argument("--out", type=Path, help=f"the run's folder (default {RUNS.relative_to(ROOT)}/<time>)")
    return p


def main(argv: list[str]) -> int:
    if argv[:1] == ["summary"]:
        if len(argv) != 2:
            print("usage: hitchtrace.py summary RUN_DIR", file=sys.stderr)
            return 2
        print(as_text(write_summary(Path(argv[1]))), end="")
        return 0
    app = list(APP_ARGS)
    if "--" in argv:
        i = argv.index("--")
        argv, app = argv[:i], argv[i + 1:]
    args = _parser().parse_args(argv)
    args.app = app
    args.set_raw = [f"{m}.{p}={v!r}" for m, p, v in args.sets]
    out = args.out or RUNS / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    args.out = out
    for mod, path, value in args.sets:
        apply_setting(mod, path, value)
    if args.no_pass_timer:
        no_pass_timer()
    trace = Trace(args, out)
    trace.install()
    sys.argv = ["hyperspace", *app]
    from hyperspace.app import run
    run()
    return 1 if args.load and not trace.loaded else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
