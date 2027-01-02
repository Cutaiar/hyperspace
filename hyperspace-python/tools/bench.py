"""The standard performance benchmark: a real engine and a real panel process
taken through a fixed set of strains, in about a minute.

    uv run python tools/bench.py                          # the table
    uv run python tools/bench.py --ref main               # this tree against a git ref, same machine, same run
    uv run python tools/bench.py --save before.json       # keep a run…
    uv run python tools/bench.py --against before.json    # …and compare a later one with it
    uv run python tools/bench.py --only bloom graph       # some cases; --list names them

`--ref` is the comparison to trust: both trees run on one machine in one
sitting. A saved run is refused for another renderer, size or set of case
settings.

Each case is a patch this file generates and a view of the panel, chosen to
load one part (`CASES`). It is loaded on air, left to settle, then every
frame of `--seconds` is read:

- **engine**: its frame-thread work a frame, ms (every stage of `gpu.Stages`
  but the wait for the swap), its 95th percentile, the stage that took most,
  and the patch's GPU ms a frame (`render.PassTimer`);
- **panel**: its loop's work a frame, ms (every part of
  `frametimes.PanelFrames` but the pacing's sleep and the swap), its 95th
  percentile, the part that took most, and its frames a second. The panel
  slows itself while the engine is pressed (`gpu.slowdown`), so a low rate
  there is not a slow panel: the work is.

Work, not frame time: a loop held to 60 Hz reads 16.7 ms until it is late, so
its frame time hides a change that its work shows.

On a Mac a frame waits for the GPU inside its own GL calls when the GPU is
behind, so a patch the GPU cannot keep up with reads high in the engine's work
too (its ``render`` stage); thumbnails made for the panel are in no GPU time.

A change is marked only when it passes the larger of `MIN_SHARE` of the
number (`TAIL_SHARE` of a percentile), `MIN_MS`, and `NOISE` times the spread inside either run's window. A case whose own node did not run on the GPU is reported as
broken, never as fast.

The two processes are the app's own, with a home, a library and an engine
folder made for the run and removed after, no output window, no device looked
for and the dream off, so nothing of this user's is read or written and an
engine already running is left alone. It would share the GPU, though, so a
run beside one is refused without `--anyway`. Close other work first, on power.

Off the Mac (``xvfb-run -a``) a software rasteriser draws: only `--ref` there
means anything, and only for the CPU's side."""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "hyperspace.bench/1"
SIZE = (1920, 1080)
SECONDS = 2.0           # each case's window
SETTLE_S = 1.5          # after a load: the timer's median (60 frames) is this case's by the window's end
WARM_S = 4.0            # once, after every case has been loaded: the shaders built, the launch's work done
SLICES = 4              # of a window: how far their medians differ is its noise
ENOUGH = 24             # frames of each loop a window needs; short of them it is held again…
HOLDS = 5               # …this many times at most
UP_S = 120.0
MIN_SHARE, MIN_MS, NOISE = 0.10, 0.15, 3.0
TAIL_SHARE = 0.25       # `MIN_SHARE` of a 95th percentile: a few frames decide it
EDIT_S = 0.1            # a case that edits the graph lands an edit this often
IDLE_PARTS = ("pace", "swap")
METRICS = (("engine", "ms"), ("engine", "p95"), ("engine", "gpu"), ("panel", "ms"), ("panel", "p95"))


# ---- the cases ----

@dataclass
class Patch:
    """A loadable patch being written: effects in a chain, spare nodes, routes."""

    nodes: list = field(default_factory=list)
    wires: list = field(default_factory=list)
    values: dict = field(default_factory=dict)
    routes: list = field(default_factory=list)
    state: dict = field(default_factory=dict)
    bins: dict = field(default_factory=dict)        # a media channel's letter → its sources
    end: str = ""

    def node(self, file: str, **values: Any) -> str:
        """An effect with no cable, its values set; its id."""
        n = 1 + sum(x.get("file") == file for x in self.nodes)
        self.nodes.append({"kind": "effect", "file": file, **({"instance": n} if n > 1 else {})})
        self.values |= {f"{file}.{n}.on": True, **{f"{file}.{n}.{k}": v for k, v in values.items()}}
        return f"{file}.{n}"

    def then(self, file: str, **values: Any) -> Patch:
        """The same, fed by the chain's end, and its end from now on."""
        nid = self.node(file, **values)
        if self.end:
            self.wire(self.end, f"{nid}.slot.1.image")
        self.end = f"{nid}.slot.1"
        return self

    def wire(self, src: str, dst: str) -> None:
        self.wires.append({"from": src, "to": dst})

    def shape(self, **values: Any) -> Patch:
        """The scene, its shape 1 seen through a camera, as the chain's start;
        ``detail``, how far down a fractal is walked."""
        if "detail" in values:
            self.state = {"shape.1": {"fractal": {"detail": values.pop("detail")}}}
        self.nodes.append({"kind": "camera"})
        self.wire("camera.1", "scene.camera")
        self.wire("shape.1", "scene.geometry")
        self.values |= {f"shape.1.{k}": v for k, v in values.items()}
        self.end = "scene"
        return self

    def doc(self, name: str, schema: str) -> dict[str, Any]:
        wires = [*self.wires, {"from": self.end, "to": "output.all.image"}]
        media = {"media": {"channels": self.bins}} if self.bins else {}
        return {**media, "schema": schema, "name": name, "note": "", "values": self.values, "routes": self.routes,
                "macros": {}, "state": self.state, "lfos": [1], "graph": {"frame": "wired", "nodes": self.nodes, "wires": wires}}


@dataclass
class Case:
    """One strain: the `patch` it loads, the panel section it shows (`view`,
    a name of `ui.PAGE_KEYS`), the GPU node that must have run (`needs`), and
    the cable (from, to) it unplugs and plugs all through its window (`edit`),
    and the switches set once it has loaded that no patch carries (`sets`)."""

    name: str
    loads: str
    patch: Patch
    needs: str
    view: str = "graph"
    edit: tuple[str, str] | None = None
    sets: dict[str, bool] = field(default_factory=dict)


BLOOM = {"amount": 0.3, "radius": 40.0}
ROUTED = ("turn", "paint", "sat")       # a Hue turn's knobs, each a route's


def _graph(n: int, p: Patch | None = None) -> Patch:
    """`n` cheap effects in a chain: a graph the panel has to draw."""
    p = p or Patch().then("nest")
    for _ in range(n):
        p.then("hueturn")
    return p


def _routed(nodes: int, p: Patch | None = None) -> Patch:
    """`nodes` Hue turns on no cable, so none is in the picture, an LFO on every knob."""
    p = p or Patch().then("nest")
    for _ in range(nodes):
        nid = p.node("hueturn")
        p.routes += [{"source": "lfo:0", "target": f"{nid}.{k}", "op": "push", "value": 0.1} for k in ROUTED]
    return p


def _spares(n: int) -> Patch:
    """`n` costly effects on no cable: none is in the picture, and the engine
    draws each as a thumbnail while the panel shows its node."""
    p = Patch().then("nest")
    for _ in range(n):
        p.node("bloom", taps=96, **BLOOM)
    return p


def _feedback() -> Patch:
    """A picture dragged by its own motion through a delay, read back each frame."""
    p = Patch().then("nest", dive=0.5)
    src = p.end
    flow, mosh = p.node("flow", size=384, steps=6), p.node("mosh")
    p.nodes.append({"kind": "delay"})
    p.wire(src, f"{flow}.slot.1.image")
    p.wire(src, f"{mosh}.slot.1.image")
    p.wire(f"{flow}.slot.1", f"{mosh}.slot.1.field")
    p.wire(f"{mosh}.slot.1", "delay.1.image")
    p.wire("delay.1", f"{mosh}.slot.1.stack")
    p.end = f"{mosh}.slot.1"
    return p


def cases(shape_index: Callable[[str], int]) -> list[Case]:
    """Every case, in the order run."""
    fractal = {"form": shape_index("Menger sponge"), "faces": True, "lines": True, "points": False,
               "detail": 3.0, "scale": 1.6, "speed": 0.3}

    cpu = {"shape.1.frac_additive": False}      # sorted and packed on the CPU, not instanced on the GPU

    def made(name: str, loads: str, p: Patch, needs: str, **kw: Any) -> Case:
        return Case(name, loads, p, needs, **kw)

    spare = _graph(40)
    spare_id = spare.node("hueturn")
    spare.wire("nest.1.slot.1", f"{spare_id}.slot.1.image")
    return [
        made("idle", "nothing: the floor the others stand on", Patch().shape(form=3), "scene"),
        made("bloom", "GPU, one costly pass", Patch().then("nest").then("bloom", taps=96, **BLOOM), "bloom.1"),
        made("mandel", "GPU, iterations a pixel",
             Patch().then("mandel", iters=4096.0, size=2, interior=1), "mandel.1"),
        made("feedback", "GPU, passes that wait on the last frame", _feedback(), "mosh.1"),
        made("fractal", "engine CPU, a sorted shape walked each frame", Patch().shape(**fractal), "scene",
             sets=cpu),
        made("routes", "engine CPU, 180 routes; panel, their nodes", _routed(60), "nest.1"),
        made("thumbs", "engine, pictures only the panel wants (no GPU time is kept for them)", _spares(40), "nest.1"),
        made("graph", "both: 60 passes, and their nodes and thumbnails", _graph(60), "hueturn.60"),
        made("seq", "panel, a page full of controls", Patch().shape(form=3), "scene", view="seq"),
        made("edits", "both: a cable moved 10 times a second", spare, "hueturn.40",
             edit=("nest.1.slot.1", f"{spare_id}.slot.1.image")),
        made("gpu+graph", "the two processes sharing the GPU",
             _graph(40, Patch().then("nest").then("bloom", taps=96, **BLOOM)), "bloom.1"),
        made("cpu+graph", "a pressed engine, a busy panel", _routed(20, _graph(30, Patch().shape(**fractal))),
             "scene", sets=cpu),
        made("all", "everything at once, moderately",
             _routed(10, _graph(20, Patch().shape(**{**fractal, "detail": 1.5}).then("bloom", taps=48, **BLOOM))),
             "bloom.1", sets=cpu),
    ]


# ---- the numbers ----

def quantile(xs: list[float], q: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, math.ceil(q * len(s)) - 1))]


def summed(rows: list[tuple[float, float, dict[str, float]]], idle: tuple[str, ...]) -> dict[str, Any]:
    """A loop's frames (when each ended, its ms, its ms by part) as ``ms`` (the
    median work a frame), ``p95``, ``noise`` (how far the medians of `SLICES`
    slices of the window spread), ``tail_noise`` (the same of their 95th
    percentiles), ``top`` (the part with the largest median),
    ``parts``, ``fps`` and ``frames``."""
    if len(rows) < ENOUGH:
        return {"frames": len(rows)}
    work = [sum(v for k, v in parts.items() if k not in idle) for _at, _ms, parts in rows]
    n = len(work) // SLICES
    slices = [statistics.median(work[k * n:(k + 1) * n]) for k in range(SLICES)]
    tails = [quantile(work[k * n:(k + 1) * n], 0.95) for k in range(SLICES)]
    names = {k for _at, _ms, parts in rows for k in parts if k not in idle}
    parts = {k: statistics.median(r[2].get(k, 0.0) for r in rows) for k in names}
    return {"ms": statistics.median(work), "p95": quantile(work, 0.95), "noise": statistics.pstdev(slices),
            "tail_noise": statistics.pstdev(tails),
            "top": max(parts, key=lambda k: parts[k]), "parts": {k: round(v, 3) for k, v in sorted(parts.items())},
            "fps": 1000.0 * len(rows) / sum(r[1] for r in rows), "frames": len(rows)}


def changed(was: float, now: float, noise: float, share: float = MIN_SHARE) -> bool:
    """Is `now` another number than `was`, past what a run's own noise makes?"""
    return abs(now - was) > max(share * was, MIN_MS, NOISE * noise)


def same_kind(a: dict[str, Any], b: dict[str, Any]) -> str:
    """Why runs `a` and `b` cannot be compared; "" when they can."""
    return next((f"{k}: {a.get(k)!r} against {b.get(k)!r}" for k in ("schema", "renderer", "size", "cases_key")
                 if a.get(k) != b.get(k)), "")


# ---- the two processes ----

def child(kind: str, folder: str, size: tuple[int, int], out_fd: int,
          words: dict[str, Callable[[str], Any]] | None = None) -> None:
    """The engine or the panel, run in this process as the app runs it, its
    frames noted as they end. A line on stdin: ``take`` answers the rows since
    the last on `out_fd`; ``view NAME`` turns the panel to that section; a word
    of `words` answers what its call returns for the rest of the line."""
    rows: list[tuple[float, float, dict[str, float]]] = []
    asked: list[str] = []

    def listen() -> None:
        with os.fdopen(out_fd, "w") as out:
            for line in sys.stdin:
                word, _, rest = line.strip().partition(" ")
                if word == "view":
                    asked.append(rest)
                elif word == "take":
                    n = len(rows)
                    out.write(json.dumps(rows[:n]) + "\n")
                    out.flush()
                    del rows[:n]
                elif words and word in words:
                    out.write(json.dumps(words[word](rest)) + "\n")
                    out.flush()
        os._exit(0)         # stdin ended: the benchmark is gone, however it went
    threading.Thread(target=listen, name="bench", daemon=True).start()
    if kind == "engine":
        from hyperspace import app, detected
        from hyperspace.gpu import budget

        end = budget.Stages.end

        def ended(self: Any) -> Any:
            row = end(self)
            if row is not None:
                rows.append((time.perf_counter(), row.ms, row.stages))
            return row
        budget.Stages.end = ended
        app.RENDER_SIZE = size
        detector = detected.Detector.__init__

        def alone(self: Any, home: Any = None, **kw: Any) -> None:
            # (a build whose engine looks at the USB bus itself is told not to)
            usb = {"usb": None} if "usb" in detector.__code__.co_varnames else {}
            detector(self, home, **{**kw, "scans": {}, **usb})
        detected.Detector.__init__ = alone
        app.main(["--engine", "--no-window", "--panel", "none"])
        return
    from hyperspace import frametimes, panelmain, ui, ui_nav

    frame = frametimes.PanelFrames.frame

    def framed(self: Any) -> None:
        n = self.count
        frame(self)
        if self.count > n:
            parts = {k: v * 1000.0 for k, v in self.split[-1].items()}
            rows.append((time.perf_counter(), sum(parts.values()), parts))
    frametimes.PanelFrames.frame = framed

    def turned(_win: Any, panel: Any) -> None:
        while asked:
            ui_nav.go(panel, ui.PAGE_KEYS.index(asked.pop(0)))
    sys.exit(panelmain.main(["--dir", folder], host=panelmain.PanelHost(Path(folder), keys=turned)))


class Child:
    """`child` as a process, over `tree`'s code, by `script`'s ``--child``, `told` its last arguments."""

    def __init__(self, kind: str, tree: Path, folder: Path, size: tuple[int, int], env: dict[str, str],
                 script: str = __file__, told: tuple[str, ...] = ()):
        self.kind, self.log = kind, folder.parent / f"{kind}.log"
        r, w = os.pipe()
        with self.log.open("w") as log:
            self.proc = subprocess.Popen(
                [sys.executable, script, "--child", kind, str(folder), str(size[0]), str(size[1]), str(w), *told],
                stdin=subprocess.PIPE, stdout=log, stderr=log, text=True, pass_fds=(w,), cwd=tree,
                env={**env, "BENCH_TREE": str(tree), "PYTHONUNBUFFERED": "1"})
        os.close(w)
        self.out = os.fdopen(r)

    def say(self, line: str) -> None:
        self.check()
        assert self.proc.stdin is not None
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def ask(self, line: str) -> Any:
        self.say(line)
        got = self.out.readline()
        self.check()
        return json.loads(got)

    def take(self) -> list:
        return self.ask("take")

    def check(self) -> None:
        if self.proc.poll() is not None:
            raise SystemExit(f"the {self.kind} ended ({self.proc.returncode}); its log ends:\n"
                             + "\n".join(self.log.read_text(errors="replace").splitlines()[-15:]))

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.out.close()


@contextlib.contextmanager
def tree_of(ref: str | None) -> Iterator[Path]:
    """The package to run: this one, or `ref`'s, unpacked for the run, with this
    tree's built libraries where its own source for them is the same, and built
    there by its own script where it is not."""
    if ref is None:
        yield ROOT
        return
    top = Path(tempfile.mkdtemp(prefix="hs-ref-"))
    try:
        repo = ROOT.parent
        with tempfile.TemporaryFile() as tar:
            subprocess.run(["git", "archive", ref, ROOT.name], cwd=repo, stdout=tar, check=True)
            tar.seek(0)
            subprocess.run(["tar", "-x", "-C", str(top)], stdin=tar, check=True)
        for built in ROOT.glob("native/*/out"):
            src = built.parent.relative_to(repo)
            if not (top / src).is_dir():
                continue                    # `ref` has no such library
            if not subprocess.run(["git", "diff", "--quiet", ref, "--", str(src)], cwd=repo, check=False).returncode:
                (top / src / "out").symlink_to(built)
                continue
            build = top / ROOT.name / "tools" / f"build_{src.name.removeprefix('hs_')}.sh"
            print(f"{src} differs at {ref}: building its own", file=sys.stderr)
            subprocess.run([str(build)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        yield top / ROOT.name
    finally:
        shutil.rmtree(top, ignore_errors=True)


@dataclass
class Pair:
    """A running engine and panel: a control client, the two processes, the GL renderer's name."""

    eng: Any
    engine: Child
    panel: Child
    renderer: str

    def land(self, what: str, verb: str, *ids: str, **args: Any) -> None:
        """One command, or the benchmark ends with why it was refused."""
        from hyperspace.surface.wire import client as wire

        _land(self.eng, what, wire.command(verb, *ids, **args))

    def load(self, c: Any) -> None:
        """Case `c`'s patch on air."""
        self.land(c.name, "load", "loadable", name=_slug(c), air=True)

    def window(self, hold: Callable[[], None]) -> tuple[dict[str, Any], dict[str, Any]]:
        """The engine's and the panel's frames while `hold` runs, `summed`:
        held again, `HOLDS` times at most, where a frame takes a tenth of a second."""
        self.engine.take()
        self.panel.take()
        rows: tuple[list, list] = ([], [])
        for _ in range(HOLDS):
            hold()
            rows[0].extend(self.engine.take())
            rows[1].extend(self.panel.take())
            if min(map(len, rows)) >= ENOUGH:
                break
        return summed(rows[0], ("swap",)), summed(rows[1], IDLE_PARTS)


@contextlib.contextmanager
def pair(tree: Path, chosen: list, size: tuple[int, int], stores: dict[str, dict] | None = None,
         script: str = __file__, told: tuple[str, ...] = ()) -> Iterator[Pair]:
    """An engine and a panel of `tree`, both drawing, over a home, a library of
    `chosen`'s patches and an engine folder made for them and removed after;
    `stores` are namespaces of that home's `machinestore`, `script` and `told`
    the engine's `Child`'s."""
    from hyperspace import cli, daemon, library, loadable, machinestore

    top = Path(tempfile.mkdtemp(prefix="hs-"))       # short: the sockets' paths have a limit
    home, base = top / "h", top / "e"
    lib = home / "library"
    folder = lib / library.LOADABLE
    folder.mkdir(parents=True)
    base.mkdir(mode=0o700)
    for c in chosen:
        (folder / f"{_slug(c)}.json").write_text(json.dumps(c.patch.doc(_slug(c), loadable.SAVE_SCHEMA)))
    for name, values in {machinestore.LIBRARY: {"path": str(lib)}, "dream": {"enabled": False}, **(stores or {})}.items():
        machinestore.write(home, name, values)
    env = {**os.environ, "HYPERSPACE_HOME": str(home), daemon.ENV: str(base)}
    env.pop("HYPERSPACE_FRAMES", None)
    procs: list[Child] = []
    eng: Any = None
    try:
        engine = Child("engine", tree, base, size, env, script, told)
        procs.append(engine)
        eng = _within(engine, lambda: _hello(cli, base))
        panel = Child("panel", tree, base, size, env, script)
        procs.append(panel)
        drawn: list = []
        _within(panel, lambda: drawn.extend(panel.take()) or len(drawn) > 5)
        yield Pair(eng, engine, panel, _renderer(engine))
    finally:
        if eng is not None:
            with contextlib.suppress(Exception):
                eng.close()
        for p in reversed(procs):
            p.close()
        shutil.rmtree(top, ignore_errors=True)


def run(tree: Path, chosen: list[Case], size: tuple[int, int], seconds: float) -> dict[str, Any]:
    """Every case of `chosen` through one engine and one panel of `tree`."""
    from hyperspace import probe

    with pair(tree, chosen, size) as p:
        for c in chosen:
            _load(p, c)
            time.sleep(0.3)
        time.sleep(WARM_S)
        got = {}
        for c in chosen:
            _load(p, c)
            p.panel.say(f"view {c.view}")
            time.sleep(SETTLE_S)
            first = _gpu(probe, p.eng)["total_ms"]
            e, q = p.window(lambda c=c: _hold(p, c, seconds))
            deck = _gpu(probe, p.eng)
            gpu = {n["name"]: n["ms"] for n in deck["nodes"]}
            top_node = max(gpu, key=lambda k: gpu[k], default="")
            broken = ("" if any(k.startswith(c.needs) and v > 0 for k, v in gpu.items()) else
                      f"{c.needs} did not run") or ("too few frames" if "ms" not in e or "ms" not in q else "")
            got[c.name] = {"engine": {**e, "gpu": deck["total_ms"],
                                       "gpu_noise": abs(deck["total_ms"] - first), "gpu_top": top_node}, "panel": q,
                           "broken": broken}
            print(".", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)
        return {"schema": SCHEMA, "renderer": p.renderer, "size": list(size), "seconds": seconds,
                "cases": got}


def _gpu(probe: Any, eng: Any) -> dict[str, Any]:
    """The deck on air's GPU row: each node's median over the last 60 frames."""
    return next(d for d in probe.passes(eng, top=1000)["decks"] if d["on_air"])


def _slug(c: Any) -> str:
    return "bench-" + c.name.replace("+", "-")


def _hello(cli: Any, base: Path) -> Any:
    try:
        return cli.connect(base)
    except cli.Unreachable:
        return None


def _renderer(engine: Child) -> str:
    """The GL renderer's name, as a context of the same kind in a process of its own says it."""
    code = ("import glfw,moderngl;glfw.init();glfw.window_hint(glfw.VISIBLE,0);"
            "[glfw.window_hint(k,v) for k,v in ((glfw.CONTEXT_VERSION_MAJOR,3),(glfw.CONTEXT_VERSION_MINOR,3),"
            "(glfw.OPENGL_PROFILE,glfw.OPENGL_CORE_PROFILE),(glfw.OPENGL_FORWARD_COMPAT,1))];"
            "glfw.make_context_current(glfw.create_window(8,8,'',None,None));"
            "print(moderngl.create_context().info['GL_RENDERER'])")
    engine.check()
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()


def _within(proc: Child, what: Callable[[], Any], within: float = UP_S) -> Any:
    end = time.monotonic() + within
    while time.monotonic() < end:
        proc.check()
        got = what()
        if got:
            return got
        time.sleep(0.1)
    raise SystemExit(f"the {proc.kind} was not up in {within:.0f} s")


def _land(eng: Any, what: str, command: dict[str, Any]) -> None:
    r = eng.batch([command], label="bench", epoch=None)
    if not r.ok:
        raise SystemExit(f"{what} refused: {r.refusal.words}")


def _load(p: Pair, c: Case) -> None:
    p.load(c)
    for pid, on in c.sets.items():
        p.land(pid, "set", pid, on=on)


def _hold(p: Pair, c: Case, seconds: float) -> None:
    """The case's window: `seconds`, its cable, if it has one, unplugged and
    plugged by turns and left plugged."""
    if c.edit is None:
        time.sleep(seconds)
        return
    src, dst = c.edit
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        p.land("an edit", "unwire", dst)
        time.sleep(EDIT_S)
        p.land("an edit", "wire", dst, **{"from": src})
        time.sleep(EDIT_S)


# ---- the report ----

def compared(name: str, what: str, v: float, was: float | None, noise: float, moved: list[str],
             share: float = MIN_SHARE) -> str:
    """`v` as a table's cell, beside `was` where it `changed`, which `moved` is then told."""
    if was is None or not changed(was, v, noise, share):
        return f"{v:.2f}"
    pct = f"{100 * (v - was) / was:+.0f}%" if was else "new"
    moved.append(f"{'SLOWER' if v > was else 'faster'}  {name}: {what} {was:.2f} → {v:.2f} ms ({pct})")
    return f"{was:.2f} → {v:.2f}"


def laid(out: list[list[str]], moved: list[str] | None, broke: list[str]) -> str:
    """The rows in columns, then what `moved` (None: nothing was compared) and what `broke`."""
    w = [max(len(r[k]) for r in out) for k in range(len(out[0]))]
    lines = ["  ".join(c.ljust(w[k]) for k, c in enumerate(r)).rstrip() for r in out]
    if moved is not None:
        lines += ["", *(moved or ["no change past the noise"])]
    return "\n".join([*lines, *(f"BROKEN  {b}" for b in broke)])


def table(now: dict[str, Any], was: dict[str, Any] | None) -> str:
    """The run as a table, each number beside `was`'s where it changed."""
    head = ["case", "engine ms", "p95", "GPU ms", "fps", "most in", "panel ms", "p95", "fps", "most in"]
    out, moved, broke = [head], [], []
    for name, r in now["cases"].items():
        if r["broken"]:
            broke.append(f"{name}: {r['broken']}")
            out.append([name, "broken", *[""] * (len(head) - 2)])
            continue
        old = (was or {}).get("cases", {}).get(name)
        old = None if old is None or old["broken"] else old
        cell = {}
        for side, key in METRICS:
            spread = {"p95": "tail_noise", "gpu": "gpu_noise"}.get(key, "noise")
            noise = max(r[side][spread], old[side][spread]) if old else 0.0
            cell[side, key] = compared(name, f"{side} {key if key != 'ms' else 'work'}", r[side][key],
                                       old[side][key] if old else None, noise, moved,
                                       TAIL_SHARE if key == "p95" else MIN_SHARE)
        e, p = r["engine"], r["panel"]
        busiest = f"{e['top']}, {e['gpu_top'].removesuffix('.slot.1')}"
        out.append([name, cell["engine", "ms"], cell["engine", "p95"], cell["engine", "gpu"], f"{e['fps']:.0f}", busiest,
                    cell["panel", "ms"], cell["panel", "p95"], f"{p['fps']:.0f}", p["top"]])
    return laid(out, moved if was is not None else None, broke)


def command(doc: str, every: list, key: dict[str, str], run: Callable[..., dict[str, Any]],
            table: Callable[..., str]) -> int:
    """A benchmark's command line over its cases `every` (each a ``name`` and
    what it ``loads``), `key` what tells one set of them from another: `run`
    them, twice with ``--ref``, and print the `table`."""
    from hyperspace import daemon

    ap = argparse.ArgumentParser(description=doc.split("\n\n")[0])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # so the two processes are closed
    ap.add_argument("--ref", help="compare this tree with a git ref, both run now")
    ap.add_argument("--against", type=Path, help="compare with a saved run")
    ap.add_argument("--save", type=Path, help="write this run here")
    ap.add_argument("--only", nargs="+", metavar="CASE")
    ap.add_argument("--list", action="store_true", help="name the cases and what each loads")
    ap.add_argument("--seconds", type=float, default=SECONDS, help=f"each case's window (default {SECONDS:g})")
    ap.add_argument("--size", type=int, nargs=2, default=SIZE, metavar=("W", "H"))
    ap.add_argument("--anyway", action="store_true", help="run beside an engine that is already running")
    a = ap.parse_args()
    if a.list:
        print("\n".join(f"{c.name:<10} {c.loads}" for c in every))
        return 0
    unknown = set(a.only or ()) - {c.name for c in every}
    if unknown:
        ap.error(f"no case {', '.join(sorted(unknown))}: {', '.join(c.name for c in every)}")
    if a.ref and a.against:
        ap.error("--ref or --against, not both")
    if daemon.holder() is not None and not a.anyway:
        ap.error("an engine is running and would share the GPU: `hyperspace engine stop`, or --anyway")
    chosen = [c for c in every if not a.only or c.name in a.only]
    began = time.monotonic()
    was = json.loads(a.against.read_text()) if a.against else None
    if a.ref:
        with tree_of(a.ref) as tree:
            was = run(tree, chosen, tuple(a.size), a.seconds)
    now = run(ROOT, chosen, tuple(a.size), a.seconds)
    now["cases_key"] = _digest(key)
    if a.ref and was is not None:
        was["cases_key"] = now["cases_key"]
    if a.save:
        a.save.write_text(json.dumps(now, indent=1) + "\n")
    print(f"{now['renderer']} · {a.size[0]}×{a.size[1]} · {time.monotonic() - began:.0f} s")
    if was is not None and (why := same_kind(was, now)):
        print(table(now, None))
        print(f"not compared, the runs differ in {why}", file=sys.stderr)
        return 2
    print(table(now, was))
    return 1 if any(r["broken"] for r in now["cases"].values()) else 0


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from hyperspace.geometry import shape_index

    every = cases(shape_index)
    key = {c.name: json.dumps([c.patch.doc(c.name, ""), c.sets, c.view, c.edit], sort_keys=True) for c in every}
    return command(__doc__ or "", every, key, run, table)


def _digest(key: dict[str, str]) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:12]


def child_args() -> tuple[str, str, tuple[int, int], int] | None:
    """`child`'s arguments when this process is one (`Child`), the tree it is to
    run put first on the path; None when it is the benchmark itself."""
    if sys.argv[1:2] != ["--child"]:
        return None
    sys.path[:] = [os.environ["BENCH_TREE"], *(p for p in sys.path if Path(p or ".").resolve() != ROOT / "tools")]
    return sys.argv[2], sys.argv[3], (int(sys.argv[4]), int(sys.argv[5])), int(sys.argv[6])


if __name__ == "__main__":
    if (told := child_args()) is not None:
        child(*told)
        sys.exit(0)
    sys.exit(main())
