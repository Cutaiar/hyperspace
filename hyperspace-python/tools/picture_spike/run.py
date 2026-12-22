"""The picture spike's driver: every transport with one and with two panels,
each cell a fresh engine process and fresh reader processes, summarised into
one JSON file and printed as tables.

    uv run python -m tools.picture_spike.run                      # the matrix, here
    uv run python -m tools.picture_spike.run --options none,s3 --readers 1 --frames 120
    uv run python -m tools.picture_spike.run --timing finish --json picture-spike-finish.json
    uv run python -m tools.picture_spike.run --report picture-spike.json   # the tables again
    uv run python -m tools.picture_spike.run --options s1 --read signal   # Syphon read on its signal
    uv run python -m tools.picture_spike.run --options s1 --read paced    # the panel process's reader

Run from `hyperspace-python/`. Syphon (``s1``) and raw IOSurface (``s2``)
need macOS; elsewhere they are listed as skipped. The numbers mean something
only on the show's Mac: anywhere else the GPU is another one (Mesa's software
rasteriser in a cloud container).

What each cell reports (`summarise`):

- **render side**: each pass's GPU ms (`producer`'s list), from time
  queries, or with ``--timing finish`` the wall ms between GPU finishes
  around each pass (`common.FinishTimer`: on the Mac a time query sees
  draws only, so a transport pass's cost needs this run); ``transport``, the
  GPU ms a frame of the three transport passes together, averaged over every
  frame (the thumbnails' every fourth frame spread over four); the frame's
  GPU ms, every pass of the frame together with the renderer's own nodes'
  medians; the frame thread's CPU ms and wall ms; the process's CPU ms a
  frame over all its threads; frames that missed their 60 Hz slot;
- **latency**: from the moment a frame was sent to the first frame of the
  receiving process whose copy held it, by the frame's stamp, per picture and
  per reader, and the share of sent frames that were ever seen. A Syphon
  reader reads the server's frame at every one of its frames (``--read
  every``, the default) or only once Syphon signalled a new one (``--read
  signal``; `media.syphon.SyphonSource`'s `every_frame`), or as a panel
  process reads it (``--read paced``: every frame, the reader's loop paced
  half a frame behind Syphon's signals, `media.remote.Pace`);
- **panel side**: each reader's frame-thread CPU ms and its passes' GPU ms.

The deltas compare a cell with ``none`` at the same number of readers (what
the transport costs), and two readers with one (what the second panel costs)."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import common as C
from . import transports as T

ASSETS = C.ROOT / "docs" / "plans" / "assets" / "104-engine-boundary"
DEFAULT_JSON = ASSETS / "picture-spike.json"
TRANSPORT_PASSES = ("pub.onair", "pub.thumbs", "in.graph")


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--options", default=",".join(T.OPTIONS),
                    help="transports, comma separated: none, s1, s2, s3")
    ap.add_argument("--readers", default="1,2", help="panel counts, comma separated")
    ap.add_argument("--repeat", type=int, default=2, help="the whole matrix this many times")
    ap.add_argument("--frames", type=int, default=600, help="measured frames a cell")
    ap.add_argument("--warm", type=int, default=120, help="frames before measuring")
    ap.add_argument("--out", default="1920x1080", help="output 1's size")
    ap.add_argument("--canvas", default="2560x1440", help="the GRAPH canvas's size")
    ap.add_argument("--scene", default="renderer", choices=("renderer", "shader", "none"))
    ap.add_argument("--window", choices=("auto", "on", "off"), default="auto")
    ap.add_argument("--timing", choices=C.TIMINGS, default="query",
                    help="query: GPU time queries; finish: wall time between GPU finishes")
    ap.add_argument("--read", choices=T.READS, default="every",
                    help="a Syphon reader reads at every frame, on Syphon's new-frame signal, "
                         "or paced to the signals as a panel process does")
    ap.add_argument("--json", type=Path, default=DEFAULT_JSON, help="where the summary goes")
    ap.add_argument("--report", type=Path, help="print the tables of this JSON and stop")
    return ap.parse_args(argv)


# ---------------------------------------------------------------- one cell


def launch(cell: dict, a, work: Path) -> dict:
    """One cell run as processes: the engine, then its readers once its
    socket is there; the engine's log, or {"error": …}."""
    sock, log = work / "s", work / "log.json"
    tag = f"ps{os.getpid() % 10000}-{cell['option']}-{cell['readers']}-{cell['repeat']}"
    common = ["--option", cell["option"], "--sock", str(sock), "--tag", tag,
              "--window", a.window, "--timing", a.timing]
    py = [sys.executable, "-m"]
    eng = subprocess.Popen([*py, "tools.picture_spike.producer", *common,
                            "--readers", str(cell["readers"]), "--frames", str(a.frames),
                            "--warm", str(a.warm), "--out", a.out, "--scene", a.scene,
                            "--log", str(log)], cwd=C.ROOT)
    readers = []
    try:
        until = time.monotonic() + 60.0
        while not sock.exists():
            if eng.poll() is not None or time.monotonic() > until:
                break
            time.sleep(0.05)
        if sock.exists():
            for k in range(cell["readers"]):
                readers.append(subprocess.Popen([*py, "tools.picture_spike.reader", *common,
                                                 "--index", str(k), "--canvas", a.canvas,
                                                 "--read", getattr(a, "read", "every"),
                                                 *getattr(a, "reader_args", [])],
                                                cwd=C.ROOT))
        budget = (a.warm + a.frames) / C.RATE + 120.0
        try:
            eng.wait(budget)
        except subprocess.TimeoutExpired:
            eng.kill()
            return {"error": f"the engine ran past {budget:.0f} s"}
        for r in readers:
            try:
                r.wait(30.0)
            except subprocess.TimeoutExpired:
                r.kill()
    finally:
        for p in (eng, *readers):
            if p.poll() is None:
                p.kill()
    if not log.exists():
        return {"error": f"the engine wrote no log (exit {eng.returncode})"}
    return json.loads(log.read_text())


# ---------------------------------------------------------------- the numbers


def _latencies(sent: dict, seen: dict) -> dict:
    """ms from each sent frame to its first sighting, and the share seen."""
    ms = [(seen[k] - t) / 1e6 for k, t in sent.items() if k in seen]
    return {"ms": C.summary(ms), "seen": round(len(ms) / len(sent), 4) if sent else None}


def summarise(log: dict) -> dict:
    """A cell's log (`producer`'s) as its summary (see the module)."""
    out = {k: log.get(k) for k in ("option", "readers", "repeat", "out", "scene", "gl")}
    if log.get("error"):
        out["error"] = log["error"]
        return out
    first = int(log["first"])
    passes = log["passes"]
    n = min((len(v) for v in passes.values()), default=0)
    thumb = [i for i in range(n) if (first + i) % C.THUMB_EVERY == 0]
    render = {}
    for name, v in passes.items():
        v = v[:n]
        render[name] = {"per_frame": C.summary(v)}
        if name in ("thumbs.draw", "pub.thumbs"):
            render[name]["per_thumb_frame"] = C.summary([v[i] for i in thumb])
    per_frame = [sum(passes[p][i] for p in TRANSPORT_PASSES if p in passes) for i in range(n)]
    scene = log.get("renderer_gpu_ms") or 0.0
    whole = [scene + sum(v[i] for v in passes.values()) for i in range(n)]
    out["render"] = {
        "passes": render,
        "transport_gpu_ms": C.summary(per_frame),
        "frame_gpu_ms": C.summary(whole),
        "cpu_ms": C.summary(log["cpu_ms"]),
        "wall_ms": C.summary(log["wall_ms"]),
        "process_cpu_ms_per_frame": round(log["process_cpu_ms_per_frame"], 4),
        "late": log["late"],
        "renderer_gpu_ms": log.get("renderer_gpu_ms"),
        "readback_ms": log.get("readback_ms"),
    }
    last = int(log["last"])
    pub = {s: {int(k): v for k, v in d.items() if first <= int(k) <= last}
           for s, d in log["published"].items()}
    lat: dict = {}
    panels = []
    for r in log.get("readers_log", []):
        k = r.get("index", len(panels))
        if r.get("error"):
            panels.append({"index": k, "error": r["error"]})
            continue
        seen = {s: {int(q): v for q, v in d.items()} for s, d in r.get("seen", {}).items()}
        for s in ("onair", "thumbs"):
            if pub.get(s) and s in seen:
                lat[f"{s}@{k}"] = _latencies(pub[s], seen[s])
        if r.get("graph_sent"):
            sent = {int(q): v for q, v in r["graph_sent"].items()}
            got: dict[int, int] = {}
            for q, v in log.get("graph_seen", []):
                got.setdefault(int(q), v)
            lo = min(got, default=0)
            lat["graph"] = _latencies({q: v for q, v in sent.items() if q >= lo}, got)
        panels.append({"index": k, "frames": r.get("frames"), "cpu_ms": C.summary(r["cpu_ms"]),
                       "passes": {p: C.summary(v) for p, v in r.get("passes", {}).items()},
                       "blits": r.get("blits"), "uploads": r.get("uploads"),
                       "media_error": r.get("media_error") or None})
    out["latency"] = lat
    out["panels"] = sorted(panels, key=lambda p: p["index"])
    return out


def _p50(s: dict | None, key: str = "p50") -> float | None:
    return None if not s else s.get(key)


def collapse(cells: list[dict]) -> dict[tuple[str, int], dict]:
    """(option, readers) → the median over repeats of the figures the tables
    show, from cells without an error."""
    groups: dict[tuple[str, int], list[dict]] = {}
    for c in cells:
        if not c.get("error") and not c.get("skipped"):
            groups.setdefault((c["option"], c["readers"]), []).append(c)

    def med(vals):
        vals = [v for v in vals if v is not None]
        return round(statistics.median(vals), 4) if vals else None

    out = {}
    for key, cs in groups.items():
        r = [c["render"] for c in cs]
        row = {
            "transport": med(_p50(x["transport_gpu_ms"], "mean") for x in r),
            "onair": med(_p50(x["passes"].get("pub.onair", {}).get("per_frame")) for x in r),
            "thumbs": med(_p50(x["passes"].get("pub.thumbs", {}).get("per_thumb_frame"))
                          for x in r),
            "graph": med(_p50(x["passes"].get("in.graph", {}).get("per_frame")) for x in r),
            "gpu50": med(_p50(x["frame_gpu_ms"]) for x in r),
            "gpu99": med(_p50(x["frame_gpu_ms"], "p99") for x in r),
            "cpu50": med(_p50(x["cpu_ms"]) for x in r),
            "cpu99": med(_p50(x["cpu_ms"], "p99") for x in r),
            "proc": med(x["process_cpu_ms_per_frame"] for x in r),
            "late": med(x["late"] for x in r),
            "repeats": len(cs),
        }
        for s in ("onair@0", "thumbs@0", "onair@1", "graph"):
            row[f"lat {s} p50"] = med(_p50((c["latency"].get(s) or {}).get("ms")) for c in cs)
            row[f"lat {s} p99"] = med(_p50((c["latency"].get(s) or {}).get("ms"), "p99")
                                      for c in cs)
            row[f"seen {s}"] = med((c["latency"].get(s) or {}).get("seen") for c in cs)
        row["panel cpu50"] = med(_p50(p.get("cpu_ms")) for c in cs for p in c["panels"][:1])
        for p in ("read.onair", "read.thumbs", "pub.graph"):
            row[f"panel {p}"] = med(_p50(q.get("passes", {}).get(p))
                                    for c in cs for q in c["panels"][:1])
        out[key] = row
    return out


def _f(v, d: int = 2) -> str:
    return "–" if v is None else f"{v:.{d}f}"


def _delta(a, b) -> str:
    return "–" if a is None or b is None else f"{a - b:+.2f}"


def _row(*cells) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _head(*cells) -> list[str]:
    return [_row(*cells), "|" + "---|" * len(cells)]


def _latency(r: dict, s: str) -> str:
    seen = r[f"seen {s}"]
    return (f"{_f(r[f'lat {s} p50'], 1)} / {_f(r[f'lat {s} p99'], 1)} "
            f"({_f(seen and seen * 100, 0)} %)")


def report(doc: dict) -> str:
    """The summary as Markdown tables."""
    rows = collapse(doc["cells"])
    keys = sorted(rows, key=lambda k: (T.OPTIONS.index(k[0]), k[1]))
    a = doc["args"]
    timing = a.get("timing", "query")
    lines = [(f"GPU: {doc.get('gl', '?')}; output {a['out']}, canvas {a['canvas']}, "
              f"{a['frames']} frames a cell, {a['repeat']} repeat(s); medians over repeats; "
              f"timing {timing}; Syphon read {a.get('read', 'signal')}"), ""]
    how = ("GPU from `render.PassTimer`" if timing == "query"
           else "wall time between GPU finishes, `common.FinishTimer`")
    lines += [f"Render side, ms ({how}; thumbs per thumbnail frame):", ""]
    lines += _head("option", "panels", "transport GPU /frame", "pub.onair", "pub.thumbs",
                   "in.graph", "frame GPU p50", "p99", "frame CPU p50", "p99",
                   "process CPU /frame", "late")
    for k in keys:
        r = rows[k]
        lines.append(_row(k[0], k[1], _f(r["transport"], 3), _f(r["onair"], 3),
                          _f(r["thumbs"], 3), _f(r["graph"], 3), _f(r["gpu50"]), _f(r["gpu99"]),
                          _f(r["cpu50"]), _f(r["cpu99"]), _f(r["proc"]), _f(r["late"], 0)))
    lines += ["", "Against `none` at the same number of panels, and two panels against one, ms:",
              ""]
    lines += _head("option", "panels", "Δ frame GPU p50", "Δ frame CPU p50", "Δ process CPU",
                   "2nd panel: Δ transport GPU", "Δ frame GPU p50", "Δ frame CPU p50")
    for k in keys:
        r, base, one = rows[k], rows.get(("none", k[1])) or {}, rows.get((k[0], 1))
        second = k[1] == 2 and one is not None
        lines.append(_row(
            k[0], k[1], _delta(r["gpu50"], base.get("gpu50")), _delta(r["cpu50"], base.get("cpu50")),
            _delta(r["proc"], base.get("proc")),
            _delta(r["transport"], one["transport"]) if second else "–",
            _delta(r["gpu50"], one["gpu50"]) if second else "–",
            _delta(r["cpu50"], one["cpu50"]) if second else "–"))
    lines += ["", "Latency, ms from sent to first seen (p50 / p99), and the share of frames seen:",
              ""]
    lines += _head("option", "panels", "onair", "thumbs", "2nd panel's onair",
                   "graph (panel → engine)")
    for k in keys:
        if k[0] != "none":
            r = rows[k]
            lines.append(_row(k[0], k[1], _latency(r, "onair@0"), _latency(r, "thumbs@0"),
                              _latency(r, "onair@1") if k[1] > 1 else "–", _latency(r, "graph")))
    lines += ["", "Panel side (reader 0), ms:", ""]
    lines += _head("option", "panels", "frame CPU p50", "read.onair GPU", "read.thumbs GPU",
                   "pub.graph GPU")
    for k in keys:
        r = rows[k]
        lines.append(_row(k[0], k[1], _f(r["panel cpu50"]), _f(r["panel read.onair"], 3),
                          _f(r["panel read.thumbs"], 3), _f(r["panel pub.graph"], 3)))
    bad = [c for c in doc["cells"] if c.get("error") or c.get("skipped")]
    if bad:
        lines += ["", "Not measured:", ""]
        lines += [f"- {c['option']} × {c['readers']} (repeat {c.get('repeat')}): "
                  f"{c.get('skipped') or c.get('error')}" for c in bad]
    return "\n".join(lines)


# ---------------------------------------------------------------- the matrix


def matrix(a) -> list[dict]:
    options = [o for o in a.options.split(",") if o]
    for o in options:
        if o not in T.OPTIONS:
            raise SystemExit(f"no option {o!r}: {', '.join(T.OPTIONS)}")
    readers = [int(r) for r in a.readers.split(",") if r]
    return [{"option": o, "readers": r, "repeat": k}
            for k in range(a.repeat) for o in options for r in readers]


def run(a, launch=launch) -> dict:
    """Every cell of the matrix through `launch(cell, a, work)`, summarised."""
    cells = []
    gl = None
    for cell in matrix(a):
        if cell["option"] in T.NEEDS_MACOS and not C.MACOS:
            cells.append({**cell, "skipped": "needs macOS"})
            continue
        print(f"-- {cell['option']} × {cell['readers']} panel(s), repeat {cell['repeat']}",
              flush=True)
        with tempfile.TemporaryDirectory(prefix="ps-") as work:
            log = launch(cell, a, Path(work))
        s = summarise({**cell, **log})
        gl = gl or s.get("gl")
        if s.get("error"):
            print(f"   error: {s['error']}", flush=True)
        cells.append(s)
    args = {k: getattr(a, k) for k in ("options", "readers", "repeat", "frames", "warm", "out",
                                       "canvas", "scene")}
    args["timing"] = a.timing
    args["read"] = getattr(a, "read", "every")
    return {"tool": "tools/picture_spike", "machine": C.machine(), "gl": gl, "args": args,
            "cells": cells}


def main(argv=None) -> int:
    a = parse(argv)
    if a.report:
        print(report(json.loads(a.report.read_text())))
        return 0
    doc = run(a)
    a.json.parent.mkdir(parents=True, exist_ok=True)
    C.dump(doc, a.json)
    print()
    print(report(doc))
    print(f"\nwritten: {a.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
