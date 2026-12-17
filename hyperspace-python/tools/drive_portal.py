"""tools/app_driver.py's script for the endless flight's performance tiers: one
composition flown along one path, once per tier, the portal settings the only
thing that changes between them.

    uv run python tools/app_driver.py tools/drive_portal.py --out <scratch>/run --every 1
    uv run python tools/flight_video.py <scratch>/run --telemetry <scratch>/run/telemetry.json \\
        --out portal.mp4 --window hyperspace

A tier is a number of portals (neighbour passes at most), the portal picture's
long side and how near a face starts showing its neighbour. Per tier the script
records, for every frame, the app's frame time, what the renderer says the
portals cost (`renderer.stats["portal"]`: count, size, weights, line segments
submitted) and, where the driver can time the GPU, each node's GPU median
(`renderer.stats["gpu_ms"]`). It writes ``<out>/telemetry.json`` (rows for
tools/flight_video.py) and ``<out>/tiers.json`` (one summary per tier), and
prints the table.

Under Xvfb the times are Mesa's software rasteriser's: the counts (portals
drawn, line segments submitted, pixels) are what carries to another machine.
On the Mac the same script reads the real GPU times.

Environment: ``PORTAL_OUT`` the folder for the two files (default: beside
app_driver's output, from ``FLIGHT_TELEMETRY``'s folder), ``PORTAL_FRAMES`` the
frames flown per tier (default 240).
"""

import importlib.util
import json
import math
import os
import statistics
import time
from pathlib import Path

from support.ui_shell import deck_of

from hyperspace import graph as scene_graph

FRAMES = int(os.environ.get("PORTAL_FRAMES", "240"))
START = 20            # the app frame this script's first step runs on (app_driver's settle)
TIERS = (             # (name, portals at most, portal picture long side px, reach)
    ("off", 0, 384, 0.5),
    ("light", 1, 192, 0.35),
    ("medium", 2, 320, 0.5),
    ("rich", 3, 512, 0.7),
    ("max", 3, 1024, 1.0),
)


def _flight_demo():
    here = Path(os.environ.get("FLIGHT_DEMO", "")) if os.environ.get("FLIGHT_DEMO") else None
    path = here or Path(__file__).with_name("drive_flight.py")
    spec = importlib.util.spec_from_file_location("drive_flight", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _spy():
    """What each frame's scenes report of their portals, read where it is made
    (`graph._portal_stats`): the render window's renderer is not the panel's."""
    seen: dict = {}
    made = scene_graph._portal_stats

    def spy(frame, behind, size, edges, main_edges):
        seen.update(count=len(behind), size=list(size), weights=[float(w) for _, w in behind],
                    edges=int(edges), main_edges=int(main_edges))
        return made(frame, behind, size, edges, main_edges)
    scene_graph._portal_stats = spy
    return seen, lambda: setattr(scene_graph, "_portal_stats", made)


def script(d, panel):
    seen, unspy = _spy()
    demo = _flight_demo()
    deck = deck_of(panel)
    reg, view = deck.reg, deck.view
    tele: list[dict] = []
    tiers: list[dict] = []
    step = {"k": 0, "caption": "", "cut": True, "perf": None, "last": None}

    def stats():
        r = getattr(panel, "renderer", None)
        return getattr(r, "stats", {}) or {}

    def log(cam, ctl_extra=None):
        now = time.perf_counter()
        ms = None if step["last"] is None else 1000.0 * (now - step["last"])
        step["last"] = now
        f = cam.flight
        st = stats()
        pt = dict(seen)
        seen.clear()
        row = {"frame": START + step["k"], "p": [float(x) for x in f.p],
               "dist": float(max(abs(x) for x in f.p)), "speed": float(f.speed), "band": 0.0,
               "cube": True, "cut": step["cut"], "caption": step["caption"],
               "ctl": {"roll": cam.controls.roll, "pitch": cam.controls.pitch, "yaw": cam.controls.yaw,
                       "throttle": cam.controls.throttle, "brake": 0.0, "recall": False},
               "perf": {"tier": step["perf"], "ms": ms, "portals": pt.get("count", 0),
                        "size": pt.get("size"), "weights": pt.get("weights", []),
                        "edges": pt.get("edges"), "main_edges": pt.get("main_edges"),
                        "gpu": st.get("gpu_ms")}}
        tele.append(row)
        step["k"] += 1
        return row

    def wait(n):
        """Frames spent before there is a camera to read: a row each, marked to be cut, so a
        row's frame number is the app frame it describes."""
        for _ in range(n):
            tele.append({"frame": START + step["k"], "cut": True})
            step["k"] += 1
            yield

    def set_param(pid, v):
        p = reg[pid]
        if p.kind.value == "continuous":
            p.set_value(float(v))
        else:
            p.set(v)

    yield from wait(10)
    names, field, camid = demo._build(panel, reg)
    yield from wait(10)
    demo._place(reg, names, field)
    yield from wait(20)
    cam = view.nodes[camid]
    set_param(f"{camid}.fly", True)
    set_param(f"{camid}.fly.endless", True)
    set_param(f"{camid}.fly.throttle", 0.7)
    set_param(f"{camid}.fly.level", True)
    yield from wait(20)

    for name, portals, size, reach in TIERS:
        set_param(f"{camid}.fly.portals", portals)
        set_param(f"{camid}.fly.portal_size", size)
        set_param(f"{camid}.fly.portal_reach", reach)
        # the same start and the same path every tier: along +x through the cell, weaving a little
        cam.flight.p[:] = (-0.92, 0.05, 0.1)
        cam.flight.q = demo.flight.look_at(cam.flight.p, (1.0, 0.0, 0.0))
        cam.flight.speed = 0.45
        step["perf"], step["cut"] = name, True
        step["caption"] = f"tier {name}: up to {portals} portals at {size} px, reach {reach}"
        for _ in range(15):
            log(cam)
            yield
        step["cut"] = False
        rows = []
        for i in range(FRAMES):
            t = i / 20.0
            # steer for +x, held on the cell's centre line, with a slow weave on top: the same
            # rule every tier, so each crossing of a face shows the neighbour ahead
            _, up, right = cam.flight.axes()
            y, z = float(cam.flight.p[1]), float(cam.flight.p[2])
            want = (1.0, -0.8 * y + 0.12 * math.sin(0.7 * t), -0.8 * z + 0.12 * math.cos(0.5 * t))
            n = math.sqrt(sum(c * c for c in want))
            want = [c / n for c in want]
            set_param(f"{camid}.fly.roll", 0.0)
            set_param(f"{camid}.fly.pitch", max(-1.0, min(1.0, 3.0 * sum(a * b for a, b in zip(want, up)))))
            set_param(f"{camid}.fly.yaw", max(-1.0, min(1.0, 3.0 * sum(a * b for a, b in zip(want, right)))))
            rows.append(log(cam))
            yield
        ms = [r["perf"]["ms"] for r in rows if r["perf"]["ms"] is not None]
        active = [r for r in rows if r["perf"]["portals"]]
        extra = [r["perf"]["edges"] for r in active if r["perf"]["edges"] is not None]
        main = [r["perf"]["main_edges"] for r in rows if r["perf"]["main_edges"]]
        tiers.append({
            "tier": name, "portals": portals, "size": size, "reach": reach, "frames": len(rows),
            "ms_median": statistics.median(ms) if ms else None,
            "ms_p95": sorted(ms)[int(0.95 * (len(ms) - 1))] if ms else None,
            "portal_active_frames": len(active) / max(len(rows), 1),
            "portal_edges_when_active": statistics.mean(extra) if extra else 0.0,
            "main_edges": statistics.mean(main) if main else None,
            "gpu_ms_last": rows[-1]["perf"]["gpu"],
        })

    unspy()
    out = Path(os.environ.get("PORTAL_OUT") or Path(os.environ.get("FLIGHT_TELEMETRY", "")).parent or ".")
    out.mkdir(parents=True, exist_ok=True)
    (out / "telemetry.json").write_text(json.dumps(tele))
    (out / "tiers.json").write_text(json.dumps(tiers, indent=1))
    base = next((t["ms_median"] for t in tiers if t["tier"] == "off" and t["ms_median"]), None)
    print(f"{'tier':8s} {'portals':>7s} {'px':>5s} {'reach':>5s} {'active':>7s} {'ms med':>7s} {'vs off':>7s} {'p95':>7s} {'extra edges':>12s}")
    for t in tiers:
        rel = f"{t['ms_median'] / base:6.2f}x" if base and t["ms_median"] else "      -"
        print(f"{t['tier']:8s} {t['portals']:7d} {t['size']:5d} {t['reach']:5.2f} {100 * t['portal_active_frames']:6.0f}% "
              f"{t['ms_median'] or 0:7.1f} {rel} {t['ms_p95'] or 0:7.1f} {t['portal_edges_when_active']:12.0f}")
