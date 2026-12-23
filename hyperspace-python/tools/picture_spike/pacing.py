"""How the panel process keeps pace with output 1's frames: the app's
pacings (`media.remote.Pacing`, the panel's ``--pace``) run against each
other in real processes, the engine publishing at 60 Hz and a panel reading
it with each pacing, and summarised as one table.

    uv run python -m tools.picture_spike.pacing                       # every pacing, here
    uv run python -m tools.picture_spike.pacing --paces paced,vsync --work 6 --seconds 20
    uv run python -m tools.picture_spike.pacing --display window      # the Mac: a real window's vsync
    uv run python -m tools.picture_spike.pacing --report pacing.json  # the table again

Run from `hyperspace-python/`. The transport is Syphon (``s1``) on macOS and
shared memory (``s3``) elsewhere; both say when each frame landed, which
`media.remote.Pace` hears.

**Pacings** (`PACES`): ``timer``, a fixed 60 Hz clock of the panel's own,
the swap not waiting (the two loops meeting, the failure `Pace` answers);
and the app's own: ``paced``, ``vsync``, ``late``, ``shown``.

**Displays** (``--display``): the swap of a panel frame is handed to

- ``sim``, a display clock of the panel's own (`SimDisplay`): a refresh
  every 1/``--hz`` s, its clock off the engine's by ``--ppm`` so that over a
  run the refresh passes through every phase of the engine's frames. With
  the swap interval at 1 a swap waits for the next refresh, so a frame that
  misses one waits a whole period more; at 0 it returns at once and the
  display shows, at each refresh, the newest frame swapped before it.
- ``vrr``, the same with a refresh at each swap, no sooner than 1/``--hz``
  after the last: a display that follows its content (adaptive sync).
- ``window``, a visible GLFW window's own swap and swap interval, on
  ``--screen``: the display's real vsync on a Mac. Under xvfb and Mesa's llvmpipe a swap never
  waits, whatever the interval, so a ``window`` run there measures nothing
  about vsync.

**The panel's frame**: `--work` ms of CPU stands in for drawing the pages
(and every `--spike` frames, a frame of `--spike-ms`); the pictures read at
the frame's start, or after the work with ``late``; the inset read only
while shown (``--inset off``: a page without it, for its CPU).

**What each row says**, over the measured frames:

- **seen**: the share of the engine's frames the panel read (by the stamp
  in every frame), and its worst second;
- **on screen** (``sim``, ``vrr``): the share of the engine's frames the
  display showed, and the ms from publish to that refresh (p50 / p99);
- **read**: ms from publish to the panel's read (p50 / p99); over shared
  memory, from when the frame landed, so the readback's own frames of lag
  are left out and what is left is the pacing's;
- **swap**: ms from publish to the end of the swap of the frame that read it;
- **Hz**: the panel's frames a second; **missed**: frames that took more
  than 1.5 refresh periods (a vsync frame that missed its refresh);
- **CPU**: the panel's frame thread's CPU ms a frame (p50) and a second."""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import tempfile
import time
from itertools import pairwise
from pathlib import Path

from . import common as C
from . import run as R

ASSETS = R.ASSETS
DEFAULT_JSON = ASSETS / "panel-pacing.json"
DISPLAYS = ("sim", "vrr", "window")
TIMER = "timer"


def paces() -> tuple[str, ...]:
    from hyperspace.media.remote import PACINGS

    return (TIMER, *PACINGS)


PACES = paces()


# ---------------------------------------------------------------- displays


class SimDisplay:
    """A display clock of the panel's own (see the module): a refresh every
    `1 / hz` s scaled by `ppm`, from a random phase; `vrr`, a refresh at each
    swap no sooner than a period after the last. `swap(k)` hands frame `k`
    to it, waiting for the next refresh while the interval is 1; `log`
    holds (k, when it was handed over, ns) for `shown`."""

    def __init__(self, hz: float = 60.0, ppm: float = 0.0, vrr: bool = False,
                 seed: int | None = None):
        self.period = 1.0 / (hz * (1.0 + ppm * 1e-6))
        self.t0 = time.monotonic() + random.Random(seed).uniform(0.0, self.period)
        self.vrr = vrr
        self.interval = 0
        self.log: list[tuple[int, int]] = []
        self._last = -math.inf               # vrr: the last refresh

    def swap_interval(self, n: int) -> None:
        self.interval = n

    def next_refresh(self, t: float) -> float:
        return self.t0 + (math.floor((t - self.t0) / self.period) + 1) * self.period

    def swap(self, k: int) -> None:
        now = time.monotonic()
        self.log.append((k, C.now_ns()))
        if self.vrr:
            at = max(now, self._last + self.period)
            self._last = at
            if self.interval:
                _sleep_until(at)
        elif self.interval:
            _sleep_until(self.next_refresh(now))

    def shown(self, until_ns: int) -> list[tuple[int, int]]:
        """(frame k, the refresh that showed it, ns) for each frame the
        display showed before `until_ns`: at each refresh the newest frame
        handed over before it, or with `vrr` every frame at its own."""
        out: list[tuple[int, int]] = []
        if self.vrr:
            last = -math.inf
            for k, at in self.log:
                t = max(at / 1e9, last + self.period)
                last = t
                out.append((k, int(t * 1e9)))
            return out
        i, newest = 0, None
        if not self.log:
            return out
        t = self.next_refresh(self.log[0][1] / 1e9)
        while t * 1e9 < until_ns:
            while i < len(self.log) and self.log[i][1] <= t * 1e9:
                newest = self.log[i][0]
                i += 1
            if newest is not None:
                out.append((newest, int(t * 1e9)))
            t += self.period
        return out


class WindowDisplay:
    """A visible GLFW window's swap (`common.Context`'s): the display's own vsync."""

    def __init__(self, gl: C.Context):
        self.gl = gl
        self.log: list[tuple[int, int]] = []

    def swap_interval(self, n: int) -> None:
        self.gl.swap_interval(n)

    def swap(self, k: int) -> None:
        self.log.append((k, C.now_ns()))
        self.gl.swap()

    def shown(self, until_ns: int) -> list[tuple[int, int]]:
        return []


def _sleep_until(t: float) -> None:
    left = t - time.monotonic()
    if left > 0:
        time.sleep(left)


def display_of(a, gl: C.Context):
    if a.display == "window":
        return WindowDisplay(gl)
    return SimDisplay(a.hz, a.ppm, vrr=a.display == "vrr", seed=a.seed)


# ---------------------------------------------------------------- the panel's side


class Inset:
    """What `media.remote.Pacing` reads of a panel's pictures: whether the
    inset is shown, how long to sleep (`pace`'s), and `late`."""

    def __init__(self, pace, shown: bool):
        self.pace, self.shown, self.late = pace, shown, False

    def wait(self) -> float:
        if not self.shown or self.pace is None or len(self.pace.times) < 2:
            return 0.0
        return self.pace.wait(time.monotonic())


def busy(ms: float) -> None:
    """`ms` of CPU on this thread: the panel's pages drawn."""
    if ms <= 0:
        return
    end = time.thread_time() + ms / 1e3
    while time.thread_time() < end:
        pass


def screens() -> list[dict]:
    """Each screen's refresh as macOS says it (`NSScreen`: the fastest and
    slowest refresh, and whether any rate between is allowed); [] elsewhere."""
    if not C.MACOS:
        return []
    try:
        from AppKit import NSScreen
    except ImportError:
        return []
    out = []
    for s in NSScreen.screens():
        row = {"name": str(s.localizedName()) if hasattr(s, "localizedName") else "?"}
        for key in ("maximumFramesPerSecond", "minimumRefreshInterval", "maximumRefreshInterval",
                    "displayUpdateGranularity"):
            if hasattr(s, key):
                row[key] = float(getattr(s, key)())
        out.append(row)
    return out


# ---------------------------------------------------------------- the numbers


def _q(xs: list[float], p: float) -> float | None:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))] if xs else None


def summarise(log: dict, cell: dict) -> dict:
    """A cell's engine log (the reader's within it) as the row's figures."""
    out = {**cell}
    if log.get("error"):
        out["error"] = log["error"]
        return out
    r = next((x for x in log.get("readers_log", []) if x.get("index", 0) == 0), None)
    if r is None or r.get("error"):
        out["error"] = (r or {}).get("error", "no reader log")
        return out
    first, last = int(log["first"]), int(log["last"])
    pub = {int(k): v for k, v in log["published"]["onair"].items() if first <= int(k) <= last}
    landed = {int(q): t for q, t in (r.get("landed") or {}).items()}
    if landed:                       # from when a frame landed, not when its readback began
        pub = {q: landed[q] for q in pub if q in landed}
    times = r["times"]
    read_ns = {int(k): v for k, v in times["read"].items()}
    swap_ns = {int(k): v for k, v in times["swapped"].items()}
    frame_seq = {int(k): q for k, q in r.get("frame_seq", {}).items()}
    first_k: dict[int, int] = {}
    for k in sorted(frame_seq):
        first_k.setdefault(frame_seq[k], k)
    seen = {q: k for q, k in first_k.items() if q in pub}
    out["published"], out["seen_n"] = len(pub), len(seen)
    out["seen"] = round(len(seen) / len(pub), 4) if pub and cell["inset"] == "on" else None
    if pub and seen:
        lo, hi = min(pub.values()), max(pub.values())
        worst = 1.0
        for s0 in range(lo, hi - 10**9, 10**9 // 4):
            win = [q for q, t in pub.items() if s0 <= t < s0 + 10**9]
            if win:
                worst = min(worst, sum(q in seen for q in win) / len(win))
        out["seen_worst_s"] = round(worst, 4)
        out["read_ms"] = [_q([(read_ns[k] - pub[q]) / 1e6 for q, k in seen.items()], p)
                          for p in (0.5, 0.99)]
        out["swap_ms"] = [_q([(swap_ns[k] - pub[q]) / 1e6 for q, k in seen.items() if k in swap_ns], p)
                          for p in (0.5, 0.99)]
    shown = r.get("shown") or []
    if shown and pub and cell["inset"] == "on":
        on: dict[int, int] = {}
        for k, at in shown:
            q = frame_seq.get(int(k))
            if q in pub:
                on.setdefault(q, at)
        out["on_screen_n"] = len(on)
        out["on_screen"] = round(len(on) / len(pub), 4)
        out["screen_ms"] = [_q([(at - pub[q]) / 1e6 for q, at in on.items()], p) for p in (0.5, 0.99)]
    starts = sorted(swap_ns.values())
    gaps = [(b - a) / 1e6 for a, b in pairwise(starts)]
    secs = (starts[-1] - starts[0]) / 1e9 if len(starts) > 1 else 0.0
    if pub:
        lo, hi = min(pub.values()), max(pub.values())
        out["frames_in"] = sum(lo <= t <= hi for t in starts)   # the panel's frames while the engine published
    out["hz"] = round((len(starts) - 1) / secs, 1) if secs else None
    refresh = 1e3 / cell["hz"]
    vsynced = cell["pace"] in ("vsync", "late") or (cell["pace"] == "shown" and cell["inset"] == "off")
    out["missed"] = sum(g > 1.5 * refresh for g in gaps) if vsynced else None
    out["gap_ms"] = [_q(gaps, p) for p in (0.5, 0.99)]
    cpu = r["cpu_ms"]
    out["cpu_ms"] = round(statistics.median(cpu), 3) if cpu else None
    out["cpu_ms_per_s"] = round(sum(cpu) / secs, 1) if secs else None
    out["screens"] = r.get("screens") or []
    return out


def _f(v, d: int = 1) -> str:
    return "–" if v is None else f"{v:.{d}f}"


def _pair(v) -> str:
    return "–" if not v or v[0] is None else f"{v[0]:.1f} / {v[1]:.1f}"


def _pct(v) -> str:
    return "–" if v is None else f"{100 * v:.1f} %"


def report(doc: dict) -> str:
    a = doc["args"]
    lines = [f"GPU: {doc.get('gl', '?')}; transport {a['option']}; display {a['display']} "
             f"at {a['hz']} Hz, {a['ppm']} ppm off the engine; panel work {a['work']} ms"
             + (f", {a['spike_ms']} ms every {a['spike']} frames" if a.get("spike") else "")
             + f"; {a['seconds']} s a cell, a row a cell", ""]
    lines += [("| pace | inset | seen | worst 1 s | on screen | read ms p50 / p99 | swap ms | "
               "screen ms | Hz | gap ms p50 / p99 | missed | CPU ms/frame | CPU ms/s |"),
              "|" + "---|" * 13]
    for c in doc["cells"]:
        if c.get("error"):
            lines.append(f"| {c['pace']} | {c['inset']} | error: {c['error']} |" + " |" * 10)
            continue
        lines.append("| " + " | ".join([
            c["pace"], c["inset"], _pct(c.get("seen")), _pct(c.get("seen_worst_s")),
            _pct(c.get("on_screen")), _pair(c.get("read_ms")), _pair(c.get("swap_ms")),
            _pair(c.get("screen_ms")), _f(c.get("hz")), _pair(c.get("gap_ms")),
            "–" if c.get("missed") is None else str(c["missed"]), _f(c.get("cpu_ms"), 2),
            _f(c.get("cpu_ms_per_s"))]) + " |")
    sc = next((c.get("screens") for c in doc["cells"] if c.get("screens")), None)
    if sc:
        lines += ["", "Screens (NSScreen): " + "; ".join(
            f"{s.get('name')}: {s.get('maximumFramesPerSecond', '?')} fps max, refresh "
            f"{s.get('minimumRefreshInterval', 0) * 1e3:.2f}–{s.get('maximumRefreshInterval', 0) * 1e3:.2f} ms, "
            f"granularity {s.get('displayUpdateGranularity', 0) * 1e3:.2f} ms" for s in sc)]
    return "\n".join(lines)


# ---------------------------------------------------------------- the driver


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--paces", default=",".join(PACES), help="comma separated: " + ", ".join(PACES))
    ap.add_argument("--insets", default="on", help="inset shown, comma separated: on, off")
    ap.add_argument("--display", choices=DISPLAYS, default="window" if C.MACOS else "sim")
    ap.add_argument("--hz", type=float, default=60.0,
                    help="the display's refresh (sim, vrr: its fastest; window: for counting missed frames)")
    ap.add_argument("--screen", type=int, default=0, help="window: the screen it opens on (GLFW's monitor)")
    ap.add_argument("--ppm", type=float, default=1700.0,
                    help="sim: the display's clock off the engine's (1700: every phase in ten seconds)")
    ap.add_argument("--work", type=float, default=6.0, help="the panel's CPU ms a frame")
    ap.add_argument("--spike", type=int, default=0, help="every this many frames a heavy one (0: none)")
    ap.add_argument("--spike-ms", type=float, default=25.0, help="the heavy frame's CPU ms")
    ap.add_argument("--seconds", type=float, default=12.0, help="measured seconds a cell")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--option", default="s1" if C.MACOS else "s3", choices=("s1", "s3"))
    ap.add_argument("--out", default="320x180", help="output 1's size")
    ap.add_argument("--scene", default="none", choices=("renderer", "shader", "none"),
                    help="what the engine draws (none: the stamp alone, so its frames keep time)")
    ap.add_argument("--seed", type=int, default=None, help="sim: the display's phase")
    ap.add_argument("--json", type=Path, default=DEFAULT_JSON)
    ap.add_argument("--report", type=Path, help="print the table of this JSON and stop")
    return ap.parse_args(argv)


def reader_args(a, pace: str, inset: str) -> list[str]:
    out = ["--pace", pace, "--inset", inset, "--display", a.display, "--hz", str(a.hz),
           "--ppm", str(a.ppm), "--screen", str(a.screen), "--work", str(a.work), "--spike", str(a.spike),
           "--spike-ms", str(a.spike_ms), "--graph", "off"]
    if a.seed is not None:
        out += ["--seed", str(a.seed)]
    return out


def main(argv=None) -> int:
    a = parse(argv)
    if a.report:
        print(report(json.loads(a.report.read_text())))
        return 0
    frames = int(a.seconds * C.RATE)
    cells, gl = [], None
    for k in range(a.repeat):
        for inset in [i for i in a.insets.split(",") if i]:
            for pace in [p for p in a.paces.split(",") if p]:
                if pace not in PACES:
                    raise SystemExit(f"no pace {pace!r}: {', '.join(PACES)}")
                cell = {"option": a.option, "readers": 1, "repeat": k, "pace": pace, "inset": inset,
                        "hz": a.hz}
                print(f"-- {pace}, inset {inset}, repeat {k}", flush=True)
                run_a = argparse.Namespace(window="auto", timing="query", frames=frames, warm=120,
                                           out=a.out, scene=a.scene, canvas="64x64", read="every",
                                           reader_args=reader_args(a, pace, inset))
                with tempfile.TemporaryDirectory(prefix="pp-") as work:
                    log = R.launch(cell, run_a, Path(work))
                gl = gl or log.get("gl")
                s = summarise(log, cell)
                if s.get("error"):
                    print(f"   error: {s['error']}", flush=True)
                cells.append(s)
    args = {k: getattr(a, k) for k in ("paces", "insets", "display", "hz", "ppm", "work", "spike",
                                       "spike_ms", "seconds", "repeat", "option", "out")}
    doc = {"tool": "tools/picture_spike/pacing", "machine": C.machine(), "gl": gl, "args": args,
           "cells": cells}
    a.json.parent.mkdir(parents=True, exist_ok=True)
    C.dump(doc, a.json)
    print()
    print(report(doc))
    print(f"\nwritten: {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
