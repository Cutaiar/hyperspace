"""Peak allocation of a call, measured in a process where nothing else runs.

tracemalloc's peak counts every allocation the process makes, on any
thread. In a pytest worker other tests leave threads running (servers,
watchers, clients), and their allocations land in the same peak. A
snapshot filtered to the call's frames would see only what is still held
when it is taken, not a block that is built and freed inside the call. So
`peaks` runs the scenario in a fresh interpreter, checks that its main
thread is the only one, and reads the peak there: everything traced is the
scenario's own.

A scenario is a module-level function `scenario(probe, **kwargs)` in an
importable module. It builds what it needs, then calls
`probe(label, call, limit)` for each call to measure. A call whose peak
reaches its limit is run once more under a trace hook that snapshots the
traces at every bytecode; the biggest allocation seen is reported by file,
line and source, from the call inward, so a failure names what allocated.
What is made and freed inside one C call is never held at a bytecode, so
the report gives the size of the allocation it names beside the peak.
Only the first such call is named: the hook makes a call thousands of
times slower."""

from __future__ import annotations

import importlib
import json
import linecache
import os
import subprocess
import sys
import threading
import tracemalloc

_FRAMES = 8


def peaks(module: str, scenario: str, timeout: float = 60.0, **kwargs) -> list[dict]:
    """Run `module.scenario(probe, **kwargs)` in a child interpreter; one
    record per probe: label, peak and limit in bytes, and `where` (the
    allocation that reached the limit, as traceback lines; empty when the
    peak stayed under it, and on every record after the first named)."""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
    done = subprocess.run(
        [sys.executable, "-m", __name__, module, scenario, json.dumps(kwargs)],
        capture_output=True, text=True, timeout=timeout, env=env, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"scenario {module}.{scenario} failed:\n{done.stderr}")
    return json.loads(done.stdout.splitlines()[-1])


def _measure(call) -> int:
    tracemalloc.reset_peak()
    base = tracemalloc.get_traced_memory()[0]
    call()
    return tracemalloc.get_traced_memory()[1] - base


def _where(call, peak: int) -> list[str]:
    """The largest allocation held at any bytecode inside `call`, as
    traceback lines, most recent last. Traces are cleared first, so each
    snapshot holds only what `call` allocated."""
    ours = (tracemalloc.Filter(False, __file__), tracemalloc.Filter(False, tracemalloc.__file__))
    biggest: list = [0, None]

    def look(frame, _event, _arg):
        frame.f_trace_opcodes = True
        snap = tracemalloc.take_snapshot().filter_traces(ours)
        for stat in snap.statistics("traceback"):
            if stat.size > biggest[0]:
                biggest[:] = [stat.size, stat.traceback]
        return look

    tracemalloc.take_snapshot().filter_traces(ours)     # its patterns compiled, not counted
    tracemalloc.clear_traces()
    sys.settrace(look)
    try:
        call()
    finally:
        sys.settrace(None)
    if not biggest[0]:
        return [f"nothing held at a bytecode: the {peak} bytes were inside one C call"]
    frames = list(biggest[1])
    inside = [i for i, f in enumerate(frames) if f.filename == __file__]
    lines = [f"largest held: {biggest[0]} bytes, at"]
    for f in frames[inside[-1] + 1:] if inside else frames:
        lines += [f"  {f.filename}:{f.lineno}", "    " + linecache.getline(f.filename, f.lineno).strip()]
    return lines


def _run(module: str, scenario: str, kwargs: dict) -> list[dict]:
    fn = getattr(importlib.import_module(module), scenario)
    records: list[dict] = []

    def probe(label: str, call, limit: int) -> int:
        others = [t.name for t in threading.enumerate() if t is not threading.main_thread()]
        if others:
            raise RuntimeError(f"threads besides main would be measured too: {others}")
        peak = _measure(call)
        named = any(r["where"] for r in records)
        where = _where(call, peak) if peak >= limit and not named else []
        records.append({"label": label, "peak": peak, "limit": limit, "where": where})
        return peak

    tracemalloc.start(_FRAMES)
    try:
        fn(probe, **kwargs)
    finally:
        tracemalloc.stop()
    return records


if __name__ == "__main__":
    print(json.dumps(_run(sys.argv[1], sys.argv[2], json.loads(sys.argv[3]))))
