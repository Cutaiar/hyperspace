"""The on-hardware benchmark: the show Mac's own parts (its Neural Engine,
Metal compute, a camera, Syphon, the video encoder) each worked by the app's
own code beside a real engine and panel, in about a minute.

    uv run python tools/bench_hw.py                       # the table
    uv run python tools/bench_hw.py --ref main            # this tree against a git ref, same machine, same run
    uv run python tools/bench_hw.py --save before.json    # keep a run…
    uv run python tools/bench_hw.py --against before.json # …and compare a later one with it
    uv run python tools/bench_hw.py --only dream matte    # some cases; --list names them

`tools/bench.py` is the benchmark for the engine and the panel alone; its
rules (the made-up home, what counts as a change, no run beside another
engine) are this one's.

It needs nothing set up: the pictures are generated, and a part this Mac
lacks is skipped with why. A camera is opened only for its own case, only
where this terminal is already allowed one, and nothing it sees is kept. Model
weights are read from where the app or torch keeps them, never downloaded.

Every case is the same small patch with one part added (`cases`), so the case
``alone`` is what the others' engine and panel numbers stand on. A case gives:

- each **part**'s own job: its ms, its 95th percentile and its jobs a second.
  What a job is, by part: `PARTS`;
- the engine's and the panel's work a frame, ms, as in `tools/bench.py`: what
  the part costs the show;
- the GPU's busy share and the watts of the GPU and the Neural Engine over the
  last second of the window (`hwload`): which of them did the work.

The people model is given pictures with nobody in them, so ``pose`` is the
model's cost and not the lift to 3D. Off a Mac only ``alone`` and ``record``
run. Not covered: NDI (it would announce itself on the network) and the
Kinects and the Leap themselves."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import bench

SCHEMA = "hyperspace.bench-hw/1"
READY_S = 30.0          # a part's first jobs: a model loaded, a camera started
READY = 5               # jobs that say it is running
DRIVEN_HZ = 30.0        # the pictures a second a driven part is given
ALLOWED = 3             # AVAuthorizationStatusAuthorized
RESIZED = 5             # view.RESIZE_SIDES: 512 pixels, the dream's long side
MLX_SIZE = (256, 456)

# part: what one of its jobs is
PARTS = {
    "dream": "a dream step, on Metal through torch",
    "matte": "a person matte by Apple Vision",
    "pose": "a body pose by Apple Vision, on a Kinect-sized picture",
    "camera": "a camera's frame, decoded",
    "syphon": "a frame handed to Syphon, on the frame thread",
    "record": "a frame drawn for the encoder and read back, on the frame thread",
    "mlx": "a gradient through five convolutions, on Metal through MLX",
}


@dataclass
class Case:
    """The `patch` with `parts` at work: `start` and `stop` are the commands
    (verb, ids, arguments) that turn on and off what no patch carries, `drive`
    the parts the benchmark feeds itself (`DRIVERS`), as no device is there to."""

    name: str
    loads: str
    patch: bench.Patch
    parts: tuple[str, ...] = ()
    start: list[tuple[str, tuple[str, ...], dict[str, Any]]] = field(default_factory=list)
    stop: list[tuple[str, tuple[str, ...], dict[str, Any]]] = field(default_factory=list)
    drive: tuple[str, ...] = ()


# ---- the cases ----

def _dream(p: bench.Patch, **values: Any) -> bench.Patch:
    """The chain's end made small and dreamed."""
    p.nodes.append({"kind": "resize"})
    p.wire(p.end, "resize.1.image")
    p.values["resize.1.size"] = RESIZED
    p.end = "resize.1"
    return p.then("dream", **values)


def _matte(p: bench.Patch) -> bench.Patch:
    """The chain's end cut by a person matte."""
    p.nodes.append({"kind": "segment"})
    p.wire(p.end, "segment.1.image")
    p.values |= {"segment.1.on": True, "segment.1.mode": 0}
    p.end = "segment.1.bg"
    return p


def _camera(name: str) -> bench.Patch:
    p = bench.Patch(bins={"a": [f"camera:{name}"]})
    p.end = "channel.a"
    return p.then("hueturn")


def cases(camera: str) -> list[Case]:
    """Every case, in the order run; `camera` is the one to open."""
    def nest() -> bench.Patch:
        return bench.Patch().then("nest")

    syphon = [("send_syphon", ("1",), {"on": True})], [("send_syphon", ("1",), {"on": False})]
    record = [("set", ("record.on",), {"on": True})], [("set", ("record.on",), {"on": False})]
    return [
        Case("alone", "nothing: the floor the others stand on", nest()),
        Case("dream", "Metal: the dream as it opens", _dream(nest()), ("dream",)),
        Case("dream-deep", "Metal: a deep layer, three passes", _dream(nest(), layer=2, steps=3), ("dream",)),
        Case("matte", "Neural Engine: a person matte, and its readback", _matte(nest()), ("matte",)),
        Case("pose", "Neural Engine: body pose 30 times a second", nest(), ("pose",), drive=("pose",)),
        Case("camera", "a camera's capture, decode and upload", _camera(camera), ("camera",)),
        Case("syphon", "output 1 to other apps", nest(), ("syphon",), *syphon),
        Case("record", "output 1 to a file by the video encoder", nest(), ("record",), *record),
        Case("mlx", "Metal: a fixed MLX load 30 times a second, none of the app's", nest(), ("mlx",), drive=("mlx",)),
        Case("all", "a show: dream, matte, pose, Syphon and a recording", _dream(_matte(nest())),
             ("dream", "matte", "pose", "syphon", "record"), syphon[0] + record[0], syphon[1] + record[1], ("pose",)),
    ]


# ---- what this Mac has ----

def _has(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _weights() -> tuple[str, str]:
    """(the folder the dream's weights are in, "") or ("", why they are not to be had)."""
    if not (_has("torch") and _has("torchvision")):
        return "", "torch is not installed"
    import torch

    from hyperspace import dream, library

    if not torch.backends.mps.is_available():
        return "", "torch has no Metal here"
    got = dream.find_weights("vgg16", library.home() / "weights")
    return (str(got.parent), "") if got else ("", "the dream's VGG16 weights are not on this Mac: run a dream once")


def _a_camera() -> tuple[str, str]:
    """(a camera's name, "") or ("", why there is none): the Mac's own first."""
    if sys.platform != "darwin" or not _has("AVFoundation"):
        return "", "cameras are read on macOS only"
    import AVFoundation as avf

    if int(avf.AVCaptureDevice.authorizationStatusForMediaType_(avf.AVMediaTypeVideo)) != ALLOWED:
        return "", ("this terminal is not allowed the camera "
                    "(System Settings ▸ Privacy & Security ▸ Camera)")
    found = list(avf.AVCaptureDevice.devicesWithMediaType_(avf.AVMediaTypeVideo) or ())
    found.sort(key=lambda d: "BuiltIn" not in str(d.deviceType()))
    return (str(found[0].localizedName()), "") if found else ("", "no camera is connected")


def missing(weights: str, camera: str) -> dict[str, str]:
    """Each part of `PARTS` this Mac cannot run, and why; `weights` and
    `camera` are why those are lacking, "" when they are there."""
    from hyperspace import peopletrack, segment
    from hyperspace.media import publish

    def said(backend: Any) -> str:
        return backend if isinstance(backend, str) else ""
    why = {"dream": weights, "matte": said(segment.pick_backend({"backend": "vision"})),
           "pose": said(peopletrack.pick_backend()), "camera": camera, "syphon": publish.syphon_missing(),
           "record": "" if _has("av") else "PyAV is not installed",
           "mlx": "" if sys.platform == "darwin" and _has("mlx") else "MLX is not installed"}
    return {k: v for k, v in why.items() if v}


# ---- in the engine's process ----

class Works:
    """Every part's jobs, timed where the app's own code does them, and the
    parts driven here. `words` are the lines the benchmark asks with."""

    def __init__(self) -> None:
        self.rows: dict[str, list[tuple[float, float]]] = {k: [] for k in PARTS}
        self.errors: dict[str, str] = {}
        self._stops: list[tuple[threading.Event, threading.Thread]] = []
        self.words: dict[str, Callable[[str], Any]] = {
            "jobs": lambda _rest: {k: len(v) for k, v in self.rows.items()},
            "works": self.take, "drive": self.drive, "load": self.load}

    def timed(self, part: str, cls: Any, name: str) -> None:
        """Note each call of `cls`'s method `name` as a job of `part`: one that
        returns False or raises is none, and what it raised is kept, as is an
        `error` the object holds after, or a `status` that says one."""
        was = getattr(cls, name)

        def job(this: Any, *a: Any, **kw: Any) -> Any:
            t0 = time.perf_counter()
            try:
                got = was(this, *a, **kw)
            except Exception as e:
                self.errors[part] = f"{type(e).__name__}: {e}"
                raise
            t1 = time.perf_counter()
            status = getattr(this, "status", "")
            failed = status if isinstance(status, str) and status.startswith("error") else ""
            if why := str(getattr(this, "error", "") or failed):
                self.errors[part] = why
            elif got is not False:
                self.rows[part].append((t1, (t1 - t0) * 1000.0))
            return got
        setattr(cls, name, job)

    def watch(self, parts: set[str]) -> None:
        """Time the app's own workers for `parts`."""
        if "dream" in parts:
            from hyperspace import dream
            self.timed("dream", dream.DreamWorker, "_process")
        if "matte" in parts:
            from hyperspace import segment
            self.timed("matte", segment.VisionBackend, "run")
        if "pose" in parts:
            from hyperspace import peopletrack
            self.timed("pose", peopletrack.VisionPose, "run")
        if "camera" in parts:
            self._watch_camera()
        if "syphon" in parts:
            from hyperspace.media import publish
            self.timed("syphon", publish.SyphonOut, "publish")
        if "record" in parts:
            from hyperspace.media import record
            read = record.Recorder.publish

            def publish_(this: Any, tex: Any, t: float) -> bool:
                """False for a frame the file does not take: too early, or the encoder not in yet."""
                before = this._pending
                read(this, tex, t)
                if this._writer is not None and this._writer.error:
                    self.errors["record"] = this._writer.error
                return this._pending is not before
            record.Recorder.publish = publish_
            self.timed("record", record.Recorder, "publish")

    def _watch_camera(self) -> None:
        """The camera's reads that gave a frame: one between frames gives none. In a build whose cameras
        are a program's, what a frame costs here once it has come."""
        from hyperspace.media import camera
        if not hasattr(camera, "CameraReader"):
            from hyperspace.media import feeds
            self.timed("camera", feeds.LinkReader, "keep")
            return
        read = camera.CameraReader.read

        def timed_read(this: Any) -> Any:
            t0 = time.perf_counter()
            got = read(this)
            if got is not None:
                t1 = time.perf_counter()
                self.rows["camera"].append((t1, (t1 - t0) * 1000.0))
            return got
        camera.CameraReader.read = timed_read
        opened = camera.CameraReader.open

        def open_(this: Any) -> None:
            try:
                opened(this)
            except Exception as e:
                self.errors["camera"] = str(e)
                raise
        camera.CameraReader.open = open_

    def take(self, _rest: str) -> dict[str, Any]:
        """The jobs and errors since the last take."""
        rows = {k: v[:] for k, v in self.rows.items()}
        for k, v in rows.items():
            del self.rows[k][:len(v)]
        errors, self.errors = self.errors, {}
        return {"rows": rows, "errors": errors}

    def load(self, _rest: str) -> dict[str, float | None]:
        """The hardware's last second."""
        from hyperspace import hwload
        got = hwload.SAMPLER.want()
        return {"gpu_busy": got.gpu_busy, "gpu_w": got.gpu_w, "ane_w": got.ane_w}

    def drive(self, rest: str) -> list[str]:
        """Drive the parts named, and no others, from now."""
        for stop, thread in self._stops:
            stop.set()
            thread.join(5.0)
        self._stops = []
        for part in rest.split():
            stop = threading.Event()
            thread = threading.Thread(target=self._drive, args=(part, stop), name=f"drive-{part}", daemon=True)
            self._stops.append((stop, thread))
            thread.start()
        return rest.split()

    def _drive(self, part: str, stop: threading.Event) -> None:
        try:
            with contextlib.closing(DRIVERS[part](self)) as jobs:
                due = time.perf_counter()
                while not stop.wait(max(0.0, due - time.perf_counter())):
                    next(jobs)
                    due = max(due + 1.0 / DRIVEN_HZ, time.perf_counter())
        except Exception as e:  # noqa: BLE001 — the part is reported as broken, with why
            self.errors[part] = f"{type(e).__name__}: {e}"


def _pose(works: Works) -> Any:
    """Pictures of a Kinect v2's infrared size, to the app's people tracker."""
    import numpy as np

    from hyperspace import peopletrack

    size = (424, 512)
    rng = np.random.default_rng(0)
    pictures = [rng.integers(0, 256, size, np.uint8) for _ in range(4)]
    depth = np.full(size, 2000, np.uint16)
    look = SimpleNamespace(focal=365.0, width=size[1], height=size[0], centre=2.0, mirror=False)
    tracker = peopletrack.PeopleTracker("bench")
    n = 0
    try:
        while True:
            tracker.want()
            tracker.offer(pictures[n % 4], depth, time.monotonic(), n, look=look, near=0.5, far=4.5)
            if tracker.error:
                works.errors["pose"] = tracker.error
            n += 1
            yield
    finally:
        tracker.close()


def _mlx(works: Works) -> Any:
    """A gradient to the picture through `f`, as a dream's step takes one."""
    import mlx.core as mx

    key = mx.random.key(0)
    wide = [3, 32, 32, 32, 32, 32]
    kernels = [mx.random.normal((b, 3, 3, a), key=k) * 0.1
               for a, b, k in zip(wide, wide[1:], mx.random.split(key, 5), strict=False)]
    x = mx.random.uniform(shape=(1, *MLX_SIZE, 3), key=key)

    def f(p: Any) -> Any:
        for w in kernels:
            p = mx.maximum(mx.conv2d(p, w, padding=1), 0.0)
        return p.mean()
    step = mx.compile(mx.grad(f))
    mx.eval(x, kernels, step(x))
    while True:
        t0 = time.perf_counter()
        mx.eval(step(x))
        t1 = time.perf_counter()
        works.rows["mlx"].append((t1, (t1 - t0) * 1000.0))
        yield


# DEBT: bench-hw-not-run-on-a-mac
DRIVERS: dict[str, Callable[[Works], Any]] = {"pose": _pose, "mlx": _mlx}


# ---- the run ----

def jobs_of(rows: list) -> dict[str, Any]:
    """A part's jobs in a window, `bench.summed`, and how many came a second."""
    got = bench.summed([(t, ms, {"job": ms}) for t, ms in rows], ())
    if "ms" in got:
        got["rate"] = (len(rows) - 1) / max(rows[-1][0] - rows[0][0], 1e-6)
    return got


def _ready(p: bench.Pair, parts: tuple[str, ...]) -> None:
    """Wait for each part's first jobs, `READY_S` at most: one that gives none
    is found out by the window."""
    end = time.monotonic() + READY_S
    while time.monotonic() < end:
        jobs = p.engine.ask("jobs")
        if all(jobs[k] >= READY for k in parts):
            return
        time.sleep(0.1)


def _ask(p: bench.Pair, c: Case, commands: list) -> str:
    """The commands sent; why the first refused was, "" when all landed."""
    for verb, ids, args in commands:
        try:
            p.land(c.name, verb, *ids, **args)
        except SystemExit as e:         # how `Pair.land` ends a benchmark: here it costs this case alone
            p.engine.check()
            return str(e)
    return ""


def runner(lacks: dict[str, str], weights: str) -> Callable[..., dict[str, Any]]:
    """`run` for a Mac that `lacks` some parts and keeps its dream's weights in `weights`."""
    def run(tree: Path, chosen: list[Case], size: tuple[int, int], seconds: float) -> dict[str, Any]:
        """Every case of `chosen` this Mac can run, through one engine and one panel of `tree`."""
        got: dict[str, Any] = {}
        able = []
        for c in chosen:
            why = "; ".join(lacks[k] for k in c.parts if k in lacks)
            if why:
                got[c.name] = {"skipped": why, "broken": ""}
            else:
                able.append(c)
        if not able:
            raise SystemExit("\n".join(f"{n} skipped: {r['skipped']}" for n, r in got.items()))
        parts = {k for c in able for k in c.parts}
        stores = {"dream": {"enabled": "dream" in parts, "weights_dir": weights}, "segment": {"backend": "vision"}}
        with bench.pair(tree, able, size, stores, __file__, tuple(sorted(parts))) as p:
            p.load(able[0])
            time.sleep(bench.WARM_S)
            for c in able:
                p.load(c)
                p.engine.ask("works")
                if refused := _ask(p, c, c.start):
                    _ask(p, c, c.stop)
                    got[c.name] = {"broken": refused}
                    continue
                p.engine.ask("drive " + " ".join(c.drive))
                _ready(p, c.parts)
                p.engine.ask("load")
                time.sleep(bench.SETTLE_S)
                p.engine.ask("works")
                e, q = p.window(lambda: time.sleep(seconds))
                works, load = p.engine.ask("works"), p.engine.ask("load")
                p.engine.ask("drive")
                _ask(p, c, c.stop)
                part = {k: jobs_of(works["rows"][k]) for k in c.parts}
                broken = [f"{k}: {works['errors'].get(k) or 'too few jobs'}" for k in c.parts if "ms" not in part[k]]
                if "ms" not in e or "ms" not in q:
                    broken.append("too few frames")
                got[c.name] = {"parts": part, "engine": e, "panel": q, "load": load, "broken": "; ".join(broken)}
                print(".", end="", file=sys.stderr, flush=True)
            print(file=sys.stderr)
            return {"schema": SCHEMA, "renderer": p.renderer, "size": list(size), "seconds": seconds,
                    "cases": {c.name: got[c.name] for c in chosen}}
    return run


def table(now: dict[str, Any], was: dict[str, Any] | None) -> str:
    """The run as a table, a line a part, each number beside `was`'s where it changed."""
    head = ["case", "part", "job ms", "p95", "a second", "engine ms", "p95", "fps", "panel ms",
            "GPU busy", "GPU W", "ANE W"]
    out, moved, broke, skipped = [head], [], [], []
    for name, r in now["cases"].items():
        if r.get("skipped"):
            skipped.append(f"skipped  {name}: {r['skipped']}")
            continue
        if r["broken"]:
            broke.append(f"{name}: {r['broken']}")
            out.append([name, "broken", *[""] * (len(head) - 2)])
            continue
        old = (was or {}).get("cases", {}).get(name) or {}
        old = {} if old.get("broken") or old.get("skipped") else old

        def cell(what: str, new: dict, before: dict | None, key: str = "ms", name: str = name) -> str:
            tail = key == "p95"
            spread = "tail_noise" if tail else "noise"
            before = before or {}
            return bench.compared(name, f"{what} {'p95' if tail else 'work'}", new[key], before.get(key),
                                  max(new[spread], before.get(spread, 0.0)), moved,
                                  bench.TAIL_SHARE if tail else bench.MIN_SHARE)
        lines = []
        for part, j in r["parts"].items():
            before = old.get("parts", {}).get(part)
            lines.append([part, cell(part, j, before), cell(part, j, before, "p95"), f"{j['rate']:.0f}"])
        e, p, load = r["engine"], r["panel"], r["load"]
        side = [cell("engine", e, old.get("engine")), cell("engine", e, old.get("engine"), "p95"),
                f"{e['fps']:.0f}", cell("panel", p, old.get("panel")),
                *("-" if v is None else f"{v * k:.{d}f}{unit}" for v, k, d, unit in (
                    (load["gpu_busy"], 100, 0, "%"), (load["gpu_w"], 1, 1, ""), (load["ane_w"], 1, 1, "")))]
        for k, line in enumerate(lines or [["-", "", "", ""]]):
            out.append([name if k == 0 else "", *line, *(side if k == 0 else [""] * len(side))])
    return "\n".join([bench.laid(out, moved if was is not None else None, broke), *skipped])


def main() -> int:
    weights, no_weights = _weights()
    camera, no_camera = _a_camera()
    every = cases(camera)
    key = {c.name: json.dumps([c.patch.doc(c.name, ""), c.parts, c.start, c.drive], sort_keys=True) for c in every}
    return bench.command(__doc__ or "", every, key, runner(missing(no_weights, no_camera), weights), table)


if __name__ == "__main__":
    if (told := bench.child_args()) is not None:
        works = Works()
        if told[0] == "engine":
            works.watch(set(sys.argv[7:]))
        bench.child(*told, words=works.words if told[0] == "engine" else None)
        sys.exit(0)
    sys.exit(main())
