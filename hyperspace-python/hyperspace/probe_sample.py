"""``hyperspace probe sample``: where the engine's main thread, or a panel process's,
spends its time, from macOS's ``sample`` run on the process and summarised as self time.

`summarise(report)` reads a ``sample`` report's call graph: for the thread asked
for (the main thread, where the control loop runs, by default) every stack's
self time is the samples at a frame less those of its callees. Each is put in a
bucket by what it was doing (`bucket`):

- ``waiting in glXxx``: blocked in a wait, with an OpenGL entry point (a
  ``glTexSubImage2D``, a ``glFinish``) in the stack;
- ``run loop``: blocked in a Cocoa run loop, waiting for a source or its timeout;
- ``cond_wait``, ``mach_msg`` and ``wait (other)``: blocked in a wait with none;
- ``os.stat``: in a ``stat`` call;
- ``imgui``: in Dear ImGui's code;
- ``GL: glXxx``: running in the GL driver under an entry point;
- ``Python``: in the interpreter;
- ``other: <library>``: anything else, by its library.

``categories`` rolls the buckets up into ``python``, ``imgui``, ``gl_driver``,
``wait``, ``stat`` and ``other``. `engine_pid` finds the engine's process (`daemon`).
``sample`` suspends the process briefly at each sampling, so a run costs the
frame a little for its duration: keep it short (`SECONDS`) and the interval at
its default.

Standard library only; `run_sample` shells out to ``/usr/bin/sample``, which
exists on macOS alone."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from . import daemon

SAMPLE = "/usr/bin/sample"
SECONDS = 3.0
INTERVAL_MS = 10
TOP = 15
MAIN = "com.apple.main-thread"
LINE = re.compile(r"^(?P<prefix>[ +!:|]*)(?P<count>\d+) (?P<rest>.+)$")
FRAME = re.compile(r"^(?P<name>.*?)\s+\(in (?P<lib>[^)]*)\)")
GL_CALL = re.compile(r"^(?:gl|CGL)[A-Z]")
WAITS = frozenset({
    "__psynch_cvwait", "__psynch_mutexwait", "_pthread_cond_wait", "pthread_cond_wait",
    "_pthread_cond_timedwait", "pthread_cond_timedwait", "semaphore_wait_trap",
    "semaphore_timedwait_trap", "__semwait_signal", "mach_msg", "mach_msg2_trap", "mach_msg_trap",
    "mach_msg_overwrite", "__ulock_wait", "__ulock_wait2", "kevent", "kevent64", "kevent_id",
    "select", "__select", "poll", "__poll", "nanosleep", "__nanosleep", "usleep", "__sigwait",
    "read", "__read_nocancel", "_dispatch_semaphore_wait_slow", "__workq_kernreturn"})
CONDS = ("psynch", "cond", "ulock", "semaphore", "semwait", "sigwait")
STATS = frozenset({"stat", "stat64", "__stat64", "lstat", "lstat64", "fstat", "fstat64",
                   "fstatat", "__fstatat", "getattrlist", "__getattrlist", "getattrlistbulk"})
Path_ = list[tuple[str, str]]


def engine_pid(base: Path | None = None) -> int | None:
    """The pid of this user's engine: the one holding its lock, else the owner file's
    while that process lives; None with neither."""
    pid = daemon.holder(base)
    if pid is not None and pid > 0:
        return pid
    found = daemon.owner(base) or {}
    got = found.get("pid")
    return got if isinstance(got, int) and daemon.alive(got) else None


def _frame(rest: str) -> tuple[str, str]:
    m = FRAME.match(rest)
    return (m["name"].strip(), m["lib"]) if m else (rest.split("  ")[0].strip(), "")


def threads(report: str) -> list[dict[str, Any]]:
    """Each thread of a ``sample`` report's call graph: its ``name`` (the header
    line), its ``total`` samples and its ``leaves``, each a (self samples, path)
    where the path is the (symbol, library) frames from the thread's root down."""
    out: list[dict[str, Any]] = []
    in_graph = False
    stack: list[dict[str, Any]] = []         # nodes open: depth, count, children total, path
    leaves: list[tuple[int, Path_]] = []

    def close(depth: int) -> None:
        while stack and stack[-1]["depth"] >= depth:
            n = stack.pop()
            if n["count"] - n["kids"] > 0:
                leaves.append((n["count"] - n["kids"], n["path"]))

    def end_thread() -> None:
        close(-1)
        if out:
            out[-1]["leaves"] = list(leaves)
        leaves.clear()

    for line in report.splitlines():
        if line.startswith("Call graph:"):
            in_graph = True
            continue
        if not in_graph:
            continue
        if line.startswith(("Total number in stack", "Sort by top of stack")):
            break
        m = LINE.match(line)
        if m is None:
            continue
        depth, count, rest = len(m["prefix"]), int(m["count"]), m["rest"]
        if rest.startswith("Thread_"):
            end_thread()
            out.append({"name": rest.strip(), "total": count, "leaves": []})
            continue
        close(depth)
        if stack:
            stack[-1]["kids"] += count
        name, lib = _frame(rest)
        path = (stack[-1]["path"] if stack else []) + [(name, lib)]
        stack.append({"depth": depth, "count": count, "kids": 0, "path": path})
    end_thread()
    return out


def bucket(path: Path_) -> tuple[str, str]:
    """The (bucket, category) of a stack whose self time is at its last frame (see the module)."""
    leaf, lib = path[-1]
    names = [n for n, _ in path]
    gl = next((n for n in reversed(names) if GL_CALL.match(n)), "")
    if leaf in STATS:
        return "os.stat", "stat"
    if leaf in WAITS:
        if gl:
            return f"waiting in {gl}", "wait"
        if any("CFRunLoopRun" in n for n in names):
            return "run loop", "wait"
        if leaf.startswith("mach_msg"):
            return "mach_msg", "wait"
        if any(c in leaf for c in CONDS):
            return "cond_wait", "wait"
        return "wait (other)", "wait"
    if any("imgui" in n.lower() or "imgui" in b.lower() for n, b in path):
        return "imgui", "imgui"
    if gl or any(k in lib for k in ("OpenGL", "GLEngine", "AppleMetal", "libGL")):
        return (f"GL: {gl}" if gl else f"GL driver ({lib})"), "gl_driver"
    if "python" in lib.lower():
        return "Python", "python"
    return f"other: {lib or leaf}", "other"


def summarise(report: str, thread: str = "main", top: int = TOP) -> dict[str, Any]:
    """The self time of one thread of `report` in buckets (see the module). `thread`
    is ``main``, or a substring of a thread's header line. ``main`` is the thread
    on `MAIN`'s queue, else the report's first thread: ``sample`` lists the main
    thread first, and a process that names its main thread (the engine's is
    ``Hyperspace``) heads it with that name in place of the queue. Raises
    ValueError with no such thread."""
    ts = threads(report)
    want = MAIN if thread == "main" else thread
    pick = [t for t in ts if want in t["name"]]
    if not pick and thread == "main" and ts:
        pick = ts[:1]
    if not pick:
        raise ValueError(f"no thread of the report has {want!r} in its name; it has "
                         f"{', '.join(t['name'][:40] for t in ts[:5]) or 'none'}")
    t = pick[0]
    fine: Counter[str] = Counter()
    coarse: Counter[str] = Counter()
    for n, path in t["leaves"]:
        b, c = bucket(path)
        fine[b] += n
        coarse[c] += n
    total = sum(fine.values()) or 1

    def rows(c: Counter[str], limit: int | None) -> list[dict[str, Any]]:
        return [{"bucket": k, "samples": v, "pct": round(100.0 * v / total, 1)}
                for k, v in c.most_common(limit)]

    leaves = Counter()
    for n, path in t["leaves"]:
        leaves[f"{path[-1][0]} ({path[-1][1]})" if path[-1][1] else path[-1][0]] += n
    return {"thread": t["name"], "samples": sum(fine.values()), "buckets": rows(fine, top),
            "categories": rows(coarse, None),
            "top_leaves": [{"frame": k, "samples": v, "pct": round(100.0 * v / total, 1)}
                           for k, v in leaves.most_common(top)]}


def run_sample(pid: int, seconds: float = SECONDS, interval_ms: int = INTERVAL_MS) -> str:
    """``sample`` on `pid` for `seconds` at `interval_ms`, its report. Raises OSError in
    words off a Mac, or when ``sample`` fails."""
    if sys.platform != "darwin" or not os.path.exists(SAMPLE):
        raise OSError("`sample` is macOS's: probe sample runs on the Mac the engine runs on, "
                      "or reads a report with --from-file")
    with tempfile.TemporaryDirectory(prefix="hs-sample-") as d:
        out = Path(d) / "report.txt"
        r = subprocess.run([SAMPLE, str(pid), str(max(1, round(seconds))), str(interval_ms), "-file",
                            str(out)], capture_output=True, text=True, check=False,
                           timeout=seconds + 60)
        if r.returncode != 0 or not out.exists():
            raise OSError(f"sample {pid} failed ({r.returncode}): {(r.stderr or r.stdout).strip()[:300]}")
        return out.read_text(errors="replace")


def probe(pid: int | None, seconds: float, interval_ms: int, thread: str, top: int,
          from_file: str | None, base: Path | None = None) -> dict[str, Any]:
    """The summary of a fresh ``sample`` of `pid` (the engine's, found, when None), or of
    the report in `from_file`; its ``pid`` and ``seconds`` say what was sampled.
    Raises OSError or ValueError in words."""
    if from_file is not None:
        report, used = Path(from_file).read_text(errors="replace"), None
    else:
        used = pid if pid is not None else engine_pid(base)
        if used is None:
            raise OSError("no engine runs here to sample: pass --pid")
        report = run_sample(used, seconds, interval_ms)
    return {"pid": used, "seconds": None if from_file else seconds,
            "interval_ms": None if from_file else interval_ms, **summarise(report, thread, top)}
