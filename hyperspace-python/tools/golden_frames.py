#!/usr/bin/env python3
"""Golden frames: the fixture loadable patches drawn offscreen in every
output state, hashed byte for byte; and `picture`, the same rig over any
loadable patch file, which tools/migrate_library.py draws an old file and its
newest with.

Each fixture under `tests/fixtures/presets/` (`FIXTURE_LOADABLES`) is copied
into a throwaway library home and loaded through the real `LoadedPatch` over
a `Router`, with two synthetic hands (`tests/fake_hands.py`: the left open,
the right a fist) present through the real `HandsIO`, its `graph` section
landing onto the rig's renderer, and drawn through `Renderer.draw_outputs`
on eight outputs at once, the eight `Switches` states (scene × hands ×
through), for `FRAMES` frames at `DT` on a pinned clock (`t_now = T0 +
k·DT`). Output 1 is multisampled like the window; the others are plain
targets. The LFOs, the analyzer, the envelopes and the sequencer are at
rest, the dream is off, the ghost hands are on and the render cap is the
app's default (1080p). The media fixtures (`MEDIA_FIXTURES`) name `local:`
ids the rig's media channels find under `tests/golden/media/`
(`GoldenMedia`), every still decoded before the first frame is drawn.

A golden is the SHA-256 of the full-resolution RGBA frame as GL returns
it, plus a quarter-size PNG for a person (one file per distinct
picture). The pipeline each state reached (the retired `outputs.route`'s
table, kept here as data, `ROUTES`: SCENE, SCENE+HANDS, HANDS or none,
and the hands laid over after) is recorded beside it, so the manifest
lists what each loadable patch actually reaches.
`tests/test_golden_frames.py` compares every hash exactly, on the
renderer the goldens were recorded on (`GL_RENDERER`), and skips with a
note elsewhere.

    uv run python tools/golden_frames.py              # diff against the goldens
    uv run python tools/golden_frames.py --record     # (re)record them
    uv run python tools/golden_frames.py --only hands-lines,cut-out [--record]
    uv run python tools/golden_frames.py --names      # the fixtures' node names only

A diff writes a contact sheet of every frame that moved (golden | now |
difference ×4) under docs/plans/assets/26-render-graph/. `--record` with
`--only` re-records only those loadable patches and keeps the rest. Nothing reads
or writes ~/Hyperspace: the library home is a temporary folder and
HYPERSPACE_HOME is pointed at another before anything is imported.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import inspect
import json
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

GOLDEN = ROOT / "tests" / "golden" / "frames"
MANIFEST = GOLDEN / "frames.json"
SHEETS = ROOT / "docs" / "plans" / "assets" / "26-render-graph"

W, H = 960, 600          # the outputs' size, dpr 1
DPR = 1.0
FRAMES = 8               # frames drawn before the hash, so the echoes exist
DT = 1 / 60
T0 = 2.0                 # the pinned clock's first frame is T0 + DT
SAMPLES = 4              # output 1, like the window (app.py: glfw SAMPLES 4)
RENDER_CAP = (1920, 1080)    # overlay.RENDER_DEFAULT, "1080p"
THUMB = 4                # the PNG is 1/THUMB of the frame on each side

# the eight output states, in tests/test_outputs.py's EIGHT order
STATES: tuple[tuple[str, dict], ...] = tuple(
    ("+".join([w for w, on in (("scene", a), ("hands", b), ("through", c)) if on]) or "none",
     {"scene": a, "hands": b, "through": c})
    for a in (True, False) for b in (True, False) for c in (False, True))
HANDS = ("absent", "present")
# plan 36 T3: eight windows on the rig as it ships — each shows its own
# wires, else All outputs' by its bus cables (no switch state emulated):
# what tools/migrate_library.py draws an old file and its `/7` under
SHIPPED: tuple[tuple[str, dict], ...] = tuple(
    ("scene+hands", {"scene": True, "hands": True, "through": False}) for _ in range(8))
# the proof loadable patches, fixtures, each loaded through the scratch
# library like a user's loadable patch, its `graph` section landing through
# the real `LoadedPatch` onto the rig's renderer, hands present, every output
# state as one rig's outputs
FIXTURES = ROOT / "tests" / "fixtures" / "presets"
# the ones whose bins name stills under tests/golden/media/
MEDIA_FIXTURES: tuple[str, ...] = ("channel-out-only", "resize-crop", "mask-as-picture",
                                   "cut-out", "segment-motion")
# wired frames of their own: each state is drawn under its window's mutes
WIRED_FIXTURES: tuple[str, ...] = ("channel-out-only", "through-one-output", "resize-faces",
                                   "resize-crop", "mask-as-picture", "cut-out", "segment-motion")
FIXTURE_LOADABLES: tuple[str, ...] = ("hands-glass-only", *MEDIA_FIXTURES, "through-one-output",
                                      "resize-faces")
MEDIA = ROOT / "tests" / "golden" / "media"
MEDIA_WAIT_S = 10.0      # the most a rig waits for its stills to decode (the pool)


def _scratch_home() -> None:
    """Point HYPERSPACE_HOME at a temporary folder unless a caller (the
    tests' conftest) already chose one that is not the owner's real home."""
    real = Path.home() / "Hyperspace"
    cur = os.environ.get("HYPERSPACE_HOME")
    if cur and Path(cur).resolve() != real.resolve():
        return
    os.environ["HYPERSPACE_HOME"] = tempfile.mkdtemp(prefix="hyperspace-golden-")


_scratch_home()

import fake_hands
import moderngl
import numpy as np

from hyperspace import envelope, graphmigrate, lfo, sequencer, tempo
from hyperspace import graph as G
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.ghost import GhostState
from hyperspace.graph import read_graph
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands.core import features, skeleton
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.media import ids as media_ids
from hyperspace.media.channels import MediaState
from hyperspace.media.source import FETCHING
from hyperspace.outputs import Switches, View
from hyperspace.params import build_registry
from hyperspace.render import Renderer
from hyperspace.routing import Bindings, Router
from hyperspace.view import ViewState


def renderer_name(ctx: moderngl.Context) -> str:
    return str(ctx.info.get("GL_RENDERER", "?"))


def gl_version(ctx: moderngl.Context) -> str:
    """The driver's GL_VERSION, kept beside the renderer so a driver
    update on the same GPU is plain when a golden moves."""
    return str(ctx.info.get("GL_VERSION", "?"))


class FakeHands:
    """`LeapSource.snapshot()` over two fixed synthetic hands — or none.
    A fresh frame every poll, so the chain runs as on a live tracker."""

    status, on = "tracking", True

    def __init__(self, clock, present: bool):
        self.clock, self.seq = clock, 0
        hs = ([fake_hands.hand("left", "open", (-90.0, 210.0, 0.0)),
               fake_hands.hand("right", "fist", (90.0, 200.0, 10.0))] if present else [])
        self.hands = {h.type.name.lower(): (features(h), float(h.confidence)) for h in hs}
        self.skel = {h.type.name.lower(): skeleton(h) for h in hs}

    def snapshot(self):
        self.seq += 1
        return self.seq, self.clock(), self.hands, self.skel

    def latest(self):
        seq, t, hands, _ = self.snapshot()
        return seq, t, hands

    def close(self) -> None:
        pass


class GoldenMedia:
    """The rig's media resolver (plan 32 T6): a `local:` id is a file under
    `tests/golden/media/`; nothing else is on this Mac."""

    proxy_cache = None

    def path(self, sid: str):
        got = media_ids.parse(sid)
        if got.kind != "local":
            return None
        p = MEDIA / got.ref
        return p if p.is_file() else None

    def live(self, sid: str):
        return None


class NullOut:
    name = "none"

    def send(self, m) -> None:
        pass


@dataclass
class Shot:
    """One golden: what was drawn and the frame's hash."""

    loadable: str
    hands: str
    state: str
    route: str           # the pipeline the state reached: SCENE, SCENE_HANDS, HANDS, none
    over: bool           # the hands laid over after the pipeline
    sha256: str
    size: tuple[int, int]
    # (h, w, 4) uint8, top row first: for the PNG and a diff — None when the
    # caller's `keep` said the frame is not needed past its hash
    pixels: np.ndarray | None
    wired: str | None = None   # plan 28 N4: what feeds a wired output's picture

    @property
    def key(self) -> str:
        return f"{self.loadable}|{self.hands}|{self.state}"

    def entry(self) -> dict:
        out = {"preset": self.loadable, "hands": self.hands, "state": self.state,
               "route": self.route, "hands_over": self.over, "size": list(self.size),
               "sha256": self.sha256, "png": f"png/{self.sha256[:16]}.png"}
        if self.wired is not None:          # (only a wired output's entry has it)
            out["wired"] = self.wired
        return out


class Rig:
    """One loadable patch, hands present or absent, on the tool's one context
    (`context()`), with a renderer of its own: the registry, the router,
    the hands chain, the renderer."""

    def __init__(self, slug: str, hands: str, ctx: moderngl.Context, *,
                 source: Path | None = None, library: Path | None = None,
                 show: dict | None = None):
        """A fixture by its slug (`FIXTURE_LOADABLES`):
        copied into the scratch library first and loaded from there. Row
        394: or any loadable patch file `source`, copied in as `slug` — with
        `library`'s desk templates and module presets beside it
        (`headless.SHARED_FOLDERS`) — for `picture`; plan 43 C2: and `show`
        (`headless.show_seed`, an old show's eye) open, as the migration's
        resave opens it."""
        self.t = T0
        self.view, self.fx, self.ghost = ViewState(), FxState(), GhostState()
        chain = Analyzer(Analyser(48_000), default_params(), layout=legacy_layout())
        # plan 32: the channels the `media.*` params write and the loadable patch's
        # bins fill, as app.main makes them (here over the golden stills)
        self.media = MediaState(GoldenMedia())
        self.reg = reg = build_registry(self.view, Control(chain), SimpleNamespace(chain=chain),
                                        None, self.fx, ghost=self.ghost,
                                        media=self.media)
        self.clock = tempo.Clock(now=lambda: self.t)
        tempo.register(reg, self.clock)
        lfo.register(reg, lfo.LFOs(), self.clock)      # declared, never stepped: at rest
        # the envelopes and the sequencer, stepped as the app steps them, at
        # rest and stopped
        self.envs, self.seq = envelope.Envelopes(), sequencer.Sequencer()
        envelope.register(reg, self.envs, self.clock)
        sequencer.register(reg, self.seq, self.clock)
        self._home = tempfile.TemporaryDirectory(prefix="hyperspace-golden-lib-")
        if source is None and slug in FIXTURE_LOADABLES:
            source = FIXTURES / f"{slug}.json"
        if source is not None:               # a loadable patch copied into the scratch library
            own = Path(self._home.name) / "loadable"
            own.mkdir(parents=True, exist_ok=True)
            (own / f"{slug}.json").write_bytes(Path(source).read_bytes())
        # (plan 85: only a golden fixture's extra hands node is held at the neutral
        # look — a library patch drawn here, `migrate_library`'s check with a show,
        # keeps what its load gives it)
        self.set_by_file = (_value_ids(source) if slug in FIXTURE_LOADABLES and library is None
                            and not show else None)
        if library is not None:
            import shutil

            from hyperspace.headless import SHARED_FOLDERS
            for folder in SHARED_FOLDERS:
                if (Path(library) / folder).is_dir():
                    shutil.copytree(Path(library) / folder, Path(self._home.name) / folder,
                                    dirs_exist_ok=True,
                                    ignore=shutil.ignore_patterns(".*", "Icon*"))
        if show:
            from hyperspace.headless import seed
            seed(Path(self._home.name), Path(self._home.name), show)
        lib = Library(Path(self._home.name))
        lib.attach(reg)
        self.router = Router(reg, Bindings())
        self.router.use_bank(self.envs, self.clock)
        self.router.use_sequencer(self.seq, self.envs, self.clock)
        loaded_patch = self.loaded_patch = LoadedPatch(lib, reg, self.router)
        self.missing = loaded_patch.load(slug)
        self.notes = list(loaded_patch.notes)
        self.seeded = False          # K3: the phases, set on the first frame (`frame`)
        reg["ghost.on"].set(True)
        # plan 28 N4: a second hands node the graph declares shows too (its
        # own `ghost.<n>.on`, the meta controller's like `ghost.on`); only a fixture
        # declares one, so no other golden sees this
        for pid in [p.id for p in reg if re.fullmatch(r"ghost\.[0-9]+\.on", p.id)]:
            reg[pid].set(True)
            # plan 85: an extra hands node starts at the show look (`ghost.SHOW_LOOK`)
            # where the file sets none; the goldens draw the neutral `GhostState()`
            pre, bare = pid.removesuffix(".on"), GhostState()
            for k in ("alpha", "style", "material"):
                if (self.set_by_file is not None and f"{pre}.{k}" in reg
                        and f"{pre}.{k}" not in self.set_by_file):
                    reg[f"{pre}.{k}"].set(getattr(bare, k))
        self.io = HandsIO(HandSettings.from_config({}), {"enabled": True},
                          source=FakeHands(lambda: self.t, hands == "present"),
                          out=NullOut(), clock=lambda: self.t)
        self.clock.trigger(self.t)
        self.ctx = ctx
        r = self.renderer = Renderer(ctx, fx=self.fx, ghost=self.ghost)
        # the loadable patch's graph onto this renderer, as app.py attaches it
        loaded_patch.graph.attach(r)
        r.max_frame = RENDER_CAP
        errs = r.fx.compile_all()
        if errs:
            raise RuntimeError(f"fx shaders failed to build: {errs}")
        r.ghost.source, r.ghost.router = self.io, self.router
        self.devices = None          # plan 26 A4b: a device registry, polled each frame
        # plan 32: the channels on the renderer, as app.main hands them; the
        # stills the loadable patch's slots name opened and decoded before the first
        # frame (the pool's job: a golden must not catch one half-way)
        r.media = self.media
        self.media.poll(0.0, self.t)
        until = time.monotonic() + MEDIA_WAIT_S
        while any(ch.source is not None and ch.source.status == FETCHING
                  for ch in self.media.channels.values()):
            if time.monotonic() > until:
                raise RuntimeError(f"{slug}: a media still did not decode in {MEDIA_WAIT_S} s")
            time.sleep(0.01)

    def close(self) -> None:
        self.media.close()
        self._home.cleanup()

    def frame(self, views: list[View], logical: tuple[int, int], dpr: float) -> None:
        """One frame in the app's order, LFOs and analyzer left out:
        hands → modulate → apply → integrate → draw."""
        self.t += DT
        if self.devices is not None:
            self.devices.poll(DT, self.t)
        self.media.poll(DT, self.t)
        self.io.poll(DT, None, self.router)
        self.clock.tick(self.t)
        self.router.modulate()
        self.reg.apply()
        if not self.seeded:
            # K3 (row 578): the field's motion and the media path are phases
            # the host integrates (ViewState.integrate), no longer t × rate.
            # On the first frame, after the first apply (the rates as this
            # frame's modulation leaves them, not the stored bases), each is
            # set as if its rate had always been this one
            # (Renderer._pattern_clock's first call), so frame k reads
            # (T0 + k·DT) · rate at a constant rate, as before K3
            self.seeded = True
            self.view.seed_phases(self.t - DT)
        self.view.integrate(DT)
        self.renderer.draw_outputs(self.view, *logical, dpr, views, t_now=self.t)


def _target(ctx, size, samples=0):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer(size, 4, samples=samples)])


def _read(ctx, fbo, size) -> np.ndarray:
    """(h, w, 4) uint8 as GL returns it (bottom row first), a multisampled
    target resolved first."""
    if fbo.color_attachments[0].samples:
        flat = _target(ctx, size)
        ctx.copy_framebuffer(flat, fbo)
        data = flat.read(components=4)
    else:
        data = fbo.read(components=4)
    return np.frombuffer(data, dtype=np.uint8).reshape(size[1], size[0], 4)


_CTX: moderngl.Context | None = None
_PARK = None       # a 1×1 framebuffer bound between rigs, so none of theirs is


def context() -> moderngl.Context:
    """The one standalone context every rig draws on, made once and kept
    (releasing a context leaves none current, which strands the caller's;
    tests/test_golden_frames.py uses this one too), and made current again
    on every call: a context made and released since (each test's own,
    tests/conftest.py) left none current, and GL calls go to the current
    one. Its objects are freed when they are collected (`gc_mode` auto),
    so each rig's renderer goes with the rig (`render_all` collects after
    each)."""
    global _CTX, _PARK
    if _CTX is None:
        _CTX = moderngl.create_context(standalone=True)
        _CTX.gc_mode = "auto"
        _PARK = _target(_CTX, (1, 1))
    _CTX.__enter__()
    return _CTX


class _Lent(moderngl.Program):
    """A pooled program as one rig holds it: the pool's linked program
    under a wrapper of its own. Releasing it (or the rig's end) hands the
    program back to the pool, never to GL; collecting it does nothing."""

    def __del__(self):
        pass

    def release(self):
        pool = self.__dict__.get("_pool")
        if pool is not None:
            pool.give_back(self)


class ProgramPool:
    """The golden rigs' shader programs, linked once per process and lent
    out again (the tool's harness only: the app compiles every program it
    asks for, as before). Each rig builds a new `Renderer`, which asks for
    some 26 programs whose sources are the same rig after rig; linking them
    was most of a rig's cost. A program lent is exactly one freshly linked:
    within a rig every request gets a program of its own (two `acid`
    instances never share one), and a program lent again has every uniform
    and uniform-block binding put back as the link left it (snapshotted
    then), so nothing a rig set reaches the next and the order the rigs
    run in moves no pixel. Used only inside `shared_programs`."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self._link = type(ctx).program.__get__(ctx)     # the real compile
        self._free: dict[str, list[tuple[moderngl.Program, list]]] = {}
        self._out: list[_Lent] = []
        self.linked = self.lent = 0

    @staticmethod
    def _state(prog: moderngl.Program) -> list | None:
        """Every uniform's value and block's binding as they stand, or None
        when one cannot be read back (such a program is never pooled)."""
        got = []
        try:
            for name, m in prog._members.items():
                if isinstance(m, moderngl.Uniform):
                    got.append((name, "value", m.value))
                elif isinstance(m, moderngl.UniformBlock):
                    got.append((name, "binding", m.binding))
        except Exception:  # noqa: BLE001 — unreadable: link it fresh each time
            return None
        return got

    @staticmethod
    def _restore(prog: moderngl.Program, state: list) -> None:
        for name, what, v in state:
            setattr(prog._members[name], what, v)

    _SIGNATURE = inspect.signature(moderngl.Context.program)

    def program(self, *a, **kw) -> moderngl.Program:
        """`ctx.program(...)`, as moderngl takes it: keyed on every argument
        (defaults filled in), so only the very same request is lent again."""
        bound = self._SIGNATURE.bind(self.ctx, *a, **kw)
        bound.apply_defaults()
        args = {k: v for k, v in bound.arguments.items() if k != "self"}
        key = repr(sorted(args.items()))
        free = self._free.setdefault(key, [])
        if free:
            prog, state = free.pop()
            self._restore(prog, state)
            self.lent += 1
        else:
            prog = self._link(**args)      # a compile error raises here, as before
            self.linked += 1
            state = self._state(prog)
            if state is None:
                return prog
        lent = _Lent.__new__(_Lent)
        lent.__dict__.update(prog.__dict__)
        lent.extra = None
        lent._pool, lent._entry, lent._key = self, (prog, state), key
        self._out.append(lent)
        return lent

    def give_back(self, lent: _Lent) -> None:
        entry = lent.__dict__.pop("_entry", None)
        if entry is None:
            return                          # (released twice: as GL, a no-op)
        lent.mglo = moderngl.InvalidObject()
        self._free[lent._key].append(entry)

    def end(self) -> None:
        """The rig is done: every program it still holds goes back."""
        out, self._out = self._out, []
        for lent in out:
            self.give_back(lent)


_POOL: ProgramPool | None = None
_LENDING = False


@contextmanager
def shared_programs(ctx: moderngl.Context):
    """Within this block, `ctx.program` lends from the process's
    `ProgramPool` (one rig's lifetime: `_shoot`, `picture`); after it,
    every program the rig held is back in the pool and `ctx.program` is
    moderngl's own again. Nothing under hyperspace/ knows of it."""
    global _POOL, _LENDING
    if _LENDING:
        yield _POOL
        return
    if _POOL is None or _POOL.ctx is not ctx:
        _POOL = ProgramPool(ctx)
    _LENDING = True
    ctx.program = _POOL.program
    try:
        yield _POOL
    finally:
        del ctx.program
        _LENDING = False
        _POOL.end()


# the retired `outputs.route`'s table, as data (plan 35 T3: the goldens'
# states are wiring now, and an output's end is named for its picture, not
# a pipeline; T4 deleted the table): (scene, hands shown, through with an
# effect on) → (the pipeline it reached, the hands laid over after)
ROUTES = {(True, False, False): ("SCENE", False), (True, True, False): ("SCENE", True),
          (True, True, True): ("SCENE+HANDS", False), (False, False, False): ("none", False),
          (False, True, False): ("none", True), (False, True, True): ("HANDS", False)}


def expected_route(state: dict, fx_on: bool, visible: bool,
                   through: bool = False) -> tuple[str, bool]:
    """What an output in `state` shows, by today's table (`ROUTES`). Plan 36
    T1: an output wired through (`graph.through_of`) shows its chain as
    wired, every frame — no hand drawn or no effect on, it no longer stands
    down to the scene with the hands laid over."""
    if through:
        return ("SCENE+HANDS" if state["scene"] else "HANDS"), False
    shown = bool(state["hands"]) and bool(visible)
    return ROUTES[(bool(state["scene"]), shown, shown and bool(state["through"]) and fx_on)]


def source_doc(loaded_patch, slug: str) -> dict:
    """Preset `slug`'s file as the library has it (a fixture: an old file,
    a migration input)."""
    return loaded_patch.lib.read("loadable", slug)


def _placements_wait(loaded_patch, slug: str) -> dict | None:
    """Plan 36 T3: an old file whose wired frame holds D1 placements — the
    section `migrate` wires for it, before `placed_wires` writes them, for
    the switch states to be laid over first (the retired builder placed
    them on the built graph, after every output's state); None for any
    other (a `/7`, or none placed: the landed section is the one)."""
    doc = source_doc(loaded_patch, slug)
    if (graphmigrate.schema_version(doc) or 0) >= graphmigrate.SEVEN:
        return None
    gs = loaded_patch.graph
    out, _ = graphmigrate.migrate(doc, gs.specs(), desk=None)
    out, _ = graphmigrate.hue_turns(out)        # (plan 67: as the load's ladder ends)
    section = out.get("graph")
    if not isinstance(section, dict) or not any(
            isinstance(e, dict) and any(k in e for k in G.PLACE_KEYS)
            for e in section.get("nodes") or []):
        return None
    return section


def rig_section(rig: Rig, slug: str, states) -> dict:
    """The rig's wired frame (plan 35 T3, row 392): the loadable patch's section as
    the load wired it, and each view's state as
    that output's own wires (`output_wires`); the mutes are all on.

    A wired fixture (`WIRED_FIXTURES`, `/6`) is a frame of its own, not
    today's frame under switches: its section is left as it is, but for
    a through state where All outputs lays the hands (`_lays_hands`), which
    takes what OUTPUT's "hands through the effects" writes
    (`Shows(through=True)`); its scene and hands are the window's
    mutes (`state_views`). An output draws only what is wired."""
    loaded_patch = rig.loaded_patch
    late = None
    late = _placements_wait(loaded_patch, slug)
    wired = late if late is not None else loaded_patch.graph.free_doc()
    for k, (_, sw) in enumerate(states):
        if slug not in WIRED_FIXTURES:
            if graphmigrate.Shows(**sw) == graphmigrate.Shows() and late is None:
                # (plan 36 T3: the window as the rig ships it is its own
                # wires, else All outputs' by its bus — no override to
                # write; a `/7`'s hands port wired to an effect, D1's old
                # `after: hands` as wires, would otherwise be undone)
                continue
            wired = graphmigrate.with_output_wires(wired, k + 1, graphmigrate.Shows(**sw))
        elif sw["through"] and _lays_hands(wired):
            wired = graphmigrate.with_output_wires(wired, k + 1,
                                                   graphmigrate.Shows(through=True))
    if late is not None:
        wired = graphmigrate.placed_wires(wired, {n.partition(".")[0]
                                                  for n in loaded_patch.graph.specs()})
    if late is not None:
        # (plan 36 T4: an old file's frame, written here as the migration
        # writes it, ends with its look-back split as its values had it)
        values = source_doc(loaded_patch, slug).get("values") or {}
        # (plan 90 H2: and, as the ladder's last step, the look-back made its
        # public parts — the same names the load gave them, its values landed)
        wired = graphmigrate.split_retired(wired, graphmigrate.look_of(values),
                                           _rest_of(source_doc(loaded_patch, slug)))
    return wired


def _rest_of(doc: dict) -> dict:
    """A loadable patch's keys but its graph, name and schema: what the
    ladder's last step reads beside the section (plan 90 H2)."""
    return {k: v for k, v in doc.items() if k not in ("graph", "schema", "name")}


def _lays_hands(section: dict) -> bool:
    """Whether All outputs lays a hands layer over its picture: only then
    has "hands through the effects" any hands to put through (a frame that
    wires no hands shows none, through or not)."""
    return any(w.get("to") == f"{G.ALL_OUTPUTS}.hands" and w.get("from") != G.GROUND
               for w in section.get("wires", []))


def state_views(slug: str, states, size, targets) -> list[View]:
    """The rig's windows: every mute on (the states are wiring), but for a
    wired fixture's, whose picture and hands mutes are its state's."""
    if slug not in WIRED_FIXTURES:
        return [View(Switches(), size, target=f) for f in targets]
    return [View(Switches(scene=sw["scene"], hands=sw["hands"]), size, target=f)
            for f, (_, sw) in zip(targets, states)]


# which frames keep their pixels past the hash: (the shot's key, its
# sha256) → keep. None keeps every one (a PNG or a contact sheet needs them)
Keep = Callable[[str, str], bool] | None


def _shoot(slug: str, hands: str, states, size, logical, dpr, *,
           label: str = "{}", keep: Keep = None) -> tuple[list[Shot], dict]:
    """Render one rig's states, under the loadable patch's own wiring; its
    shots and what the load said. The framebuffers and the renderer are new per rig, so nothing a
    rig drew reaches the next (its programs are lent from the pool,
    `shared_programs`, each as freshly linked). Plan 35 T3 (row 392): each
    state is its output's wiring (`rig_section`), every window's mutes on.
    Each shot's state is `label` with the state's name in it; its pixels
    are kept only where `keep` says (each frame is hashed as it is read)."""
    with shared_programs(context()):
        return _shoot_rig(slug, hands, states, size, logical, dpr, label=label, keep=keep)


def _shoot_rig(slug, hands, states, size, logical, dpr, *,
               label: str, keep: Keep) -> tuple[list[Shot], dict]:
    ctx = context()
    rig = Rig(slug, hands, ctx)
    base = rig.loaded_patch.graph.free_doc() or {}
    section = rig_section(rig, slug, states)
    spec = read_graph(section, effects={n.partition(".")[0] for n in rig.fx.specs})
    assert not spec.notes, (slug, spec.notes)
    rig.renderer.wiring = spec.wiring()
    try:
        targets = [_target(ctx, size, SAMPLES if k == 0 else 0) for k in range(len(states))]
        views = state_views(slug, states, size, targets)
        for _ in range(FRAMES):
            rig.frame(views, logical, dpr)
        assert ctx.error == "GL_NO_ERROR", ctx.error
        for v in views:
            if v.error:
                raise RuntimeError(f"{slug} {hands}: an output failed: {v.error}")
        # the recorded `effects_on`: an effect is live, wherever it is wired
        # (plan 33 T7: what the stack's `chain()` said, with no target left)
        fx_on = any(rig.fx.live(n) for n in rig.fx.specs)
        visible = bool(rig.renderer.stats.get("layer") or rig.renderer.stats.get("in_scene"))
        shots = []
        for k, ((name, sw), f) in enumerate(zip(states, targets)):
            # what the output settled on (its end, the hands laid over):
            # for a library patch drawn by `picture`, `outputs.route`'s table
            # (`expected_route`) — a picture where it names one, the hands
            # over where it lays them
            key, over = rig.renderer.stats["routes"][k]
            route_name, hands_over = expected_route(
                sw, fx_on, visible, G.through_of(spec.wiring(), k + 1) is not None)
            if slug not in FIXTURE_LOADABLES:
                assert (key is not None, bool(over)) == (route_name != "none", hands_over), (
                    slug, name, key, over)
            raw = _read(ctx, f, size)
            # plan 28 N4: an output whose picture is the loadable patch's own wire
            # shows no pipeline of the table: its route reads "none" and its
            # entry says what feeds the wire (`wired`, in the old ids, as
            # the manifest has them)
            port = f"output.{k + 1}.image"
            wired = next((G.old_id(w["from"]) for w in base.get("wires", [])
                          if w.get("to") == port), None)
            if wired is not None or key is None:
                route_name = "none"
            state = label.format(name)
            sha = hashlib.sha256(raw.tobytes()).hexdigest()
            kept = keep is None or keep(f"{slug}|{hands}|{state}", sha)
            shots.append(Shot(slug, hands, state, route_name, bool(over), sha, tuple(size),
                              raw[::-1].copy() if kept else None, wired))
            del raw
        said = {"missing": sorted(rig.missing), "notes": rig.notes,
                "effects_on": bool(fx_on), "hands_shown": visible}
        if slug in FIXTURE_LOADABLES:     # what the graph landed, and the nodes timed
            said["graph"] = rig.loaded_patch.graph.doc     # the section as it landed, not a repr
            said["nodes"] = list(rig.renderer._graph.timed)
        return shots, said
    finally:
        rig.close()
        _PARK.use()        # never free a bound framebuffer (see test_outputs.today)


def _value_ids(source) -> set[str]:
    """The ids loadable patch file `source` sets in its ``values`` (none for none)."""
    try:
        vals = json.loads(Path(source).read_text()).get("values") if source else None
    except (OSError, ValueError, AttributeError):
        return set()
    return set(vals) if isinstance(vals, dict) else set()


def picture(source: Path, *, slug: str = "picture", library: Path | None = None,
            states=STATES, hands: str = "present", show: dict | None = None
            ) -> tuple[list[str], list[str]]:
    """Row 394 (tools/migrate_library.py): loadable patch file `source` drawn on the
    golden rig — copied into a scratch library as `slug`, loaded like a
    user's loadable patch, hands `hands`, `states` as its outputs' wiring
    (`rig_section`, as the fixtures' goldens) for `FRAMES` frames on
    the pinned clock — and (each output's SHA-256, the load's notes). Two
    files that draw the same have the same hashes; the frame is never
    asserted on, so a loadable patch this build reads with a note still draws.
    Plan 43 C2: `show` (`headless.show_seed`) is open while it loads — the
    old show's eye an old loadable patch takes.

    Collected here, not in `_picture`: while its frame runs it still holds
    the rig, whose GL objects (`gc_mode` auto, a rig is full of cycles) would
    wait for some later collection. On another context, a test's own, that
    collection deletes that context's objects of the same names."""
    try:
        with shared_programs(context()):
            return _picture(source, slug, library, states, hands, show)
    finally:
        gc.collect()


def _picture(source, slug, library, states, hands, show=None) -> tuple[list[str], list[str]]:
    ctx = context()
    rig = Rig(slug, hands, ctx, source=source, library=library, show=show)
    try:
        section = rig_section(rig, slug, states)
        rig.renderer.wiring = read_graph(
            section, effects={n.partition(".")[0] for n in rig.fx.specs}).wiring()
        targets = [_target(ctx, (W, H), SAMPLES if k == 0 else 0) for k in range(len(states))]
        views = state_views(slug, states, (W, H), targets)
        for _ in range(FRAMES):
            rig.frame(views, (W, H), DPR)
        errors = [v.error for v in views if v.error]
        if errors:
            raise RuntimeError(f"{source.name}: an output failed: {errors[0]}")
        hashes = [hashlib.sha256(_read(ctx, f, (W, H)).tobytes()).hexdigest() for f in targets]
        return hashes, list(rig.notes)
    finally:
        rig.close()
        _PARK.use()


@dataclass(frozen=True)
class Job:
    """One rig's worth of goldens: a fixture's eight states, hands present."""

    kind: str            # "fixture"
    slug: str
    hands: str

    @property
    def id(self) -> str:
        return f"{self.slug}|{self.hands}"


def jobs(only: set[str] | None = None) -> list[Job]:
    """Every job (or only the loadable patches in `only`), in the goldens' order."""
    return [Job("fixture", slug, "present") for slug in FIXTURE_LOADABLES
            if not only or slug in only]


def run_job(job: Job, keep: Keep = None) -> tuple[list[Shot], dict | None]:
    """One job's shots, and what the load said."""
    got, info = _shoot(job.slug, "present", STATES, (W, H), (W, H), DPR, keep=keep)
    gc.collect()        # the rig's GL objects, freed now (gc_mode auto)
    return got, info


def render_all(only: set[str] | None = None, *, keep: Keep = None) -> tuple[list[Shot], dict]:
    """Every golden (or only the loadable patches in `only`), and per loadable patch what
    its load said; pixels kept where `keep` says (every frame's, if None)."""
    shots: list[Shot] = []
    said: dict[str, dict] = {}
    for job in jobs(only):
        got, info = run_job(job, keep)
        shots += got
        if info is not None:
            said.setdefault(job.slug, {})[job.hands] = info
    return shots, said


def moved_only(doc: dict) -> Keep:
    """`keep` for a diff: only a frame that is not its golden's."""
    want = {f"{e['preset']}|{e['hands']}|{e['state']}": e["sha256"] for e in doc["goldens"]}
    return lambda key, sha: want.get(key) != sha


def unrecorded() -> Keep:
    """`keep` for a record: only a frame whose picture has no PNG yet."""
    return lambda key, sha: not (GOLDEN / "png" / f"{sha[:16]}.png").exists()


def _thumb(pixels: np.ndarray):
    """The PNG's picture: 1/THUMB a side, box-filtered, 256 colours."""
    from PIL import Image

    h, w = pixels.shape[:2]
    im = Image.fromarray(pixels[..., :3]).resize((w // THUMB, h // THUMB), Image.BOX)
    return im.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)


def _png(shot: Shot, path: Path) -> None:
    _thumb(shot.pixels).save(path, optimize=True)


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def record(shots: list[Shot], said: dict, renderer: str, only: set[str] | None,
           version: str = "?") -> dict:
    """Write the manifest (merged with the loadable patches not re-recorded under
    `only`) and a PNG per distinct picture; drop PNGs nothing names."""
    GOLDEN.mkdir(parents=True, exist_ok=True)
    (GOLDEN / "png").mkdir(exist_ok=True)
    old = load_manifest() if (only and MANIFEST.exists()) else {"goldens": [], "presets": {}}
    if only and old.get("renderer") != renderer:
        raise SystemExit(f"--only re-records into goldens made on {old.get('renderer')!r}; "
                         f"this is {renderer!r}: record them all")
    redone = {s.loadable for s in shots}
    entries = [e for e in old["goldens"] if e["preset"] not in redone] + [s.entry() for s in shots]
    order = {slug: k for k, slug in enumerate(FIXTURE_LOADABLES)}
    st = {name: k for k, (name, _) in enumerate(STATES)}
    entries.sort(key=lambda e: (order[e["preset"]], HANDS.index(e["hands"]),
                                st.get(e["state"], len(st)), e["state"]))
    loadable_hashes = {k: v for k, v in old.get("presets", {}).items() if k not in redone}
    loadable_hashes.update({k: v for k, v in said.items() if k not in FIXTURE_LOADABLES})
    fixtures = {k: v for k, v in old.get("fixtures", {}).items() if k not in redone}
    fixtures.update({k: v for k, v in said.items() if k in FIXTURE_LOADABLES})
    doc = {
        "about": "plan 26 A0 golden frames: tools/golden_frames.py --record writes this; "
                 "tests/test_golden_frames.py compares every sha256 exactly. Far fewer "
                 "pictures than goldens are distinct, by design: with hands absent the "
                 "hands switch and through change nothing, with no effect on through is "
                 "hands over, and every state with no scene and no hand shown is the "
                 "same black ground",
        "renderer": renderer,
        "gl_version": version,
        "size": [W, H], "dpr": DPR, "frames": FRAMES, "dt": DT, "t0": T0,
        "samples_output_1": SAMPLES, "render_cap": list(RENDER_CAP),
        "hands_present": "tests/fake_hands.py: left open at (-90, 210, 0), right fist at "
                         "(90, 200, 10) mm; ghost.on true",
        "states": {name: sw for name, sw in STATES},
        "fixture_states": {slug: {"file": f"tests/fixtures/presets/{slug}.json",
                                  "hands": "present", "states": [n for n, _ in STATES]}
                           for slug in FIXTURE_LOADABLES},
        "presets": {k: loadable_hashes[k] for k in sorted(loadable_hashes, key=order.__getitem__)},
        "fixtures": {k: fixtures[k] for k in sorted(fixtures, key=order.__getitem__)},
        "goldens": entries,
    }
    MANIFEST.write_text(json.dumps(doc, indent=1) + "\n")
    for s in shots:
        p = GOLDEN / s.entry()["png"]
        if not p.exists():
            _png(s, p)
    named = {e["png"].split("/", 1)[1] for e in entries}
    for p in (GOLDEN / "png").glob("*.png"):
        if p.name not in named:
            p.unlink()
    return doc


def diff(shots: list[Shot], doc: dict) -> list[tuple[Shot, dict | None]]:
    """The shots whose hash is not the golden's (or that have no golden)."""
    want = {f"{e['preset']}|{e['hands']}|{e['state']}": e for e in doc["goldens"]}
    return [(s, want.get(s.key)) for s in shots
            if want.get(s.key) is None or want[s.key]["sha256"] != s.sha256]


def contact_sheet(moved: list[tuple[Shot, dict | None]], path: Path) -> Path:
    """golden | now | |difference| × 4, one row per moved frame, labelled.
    Both sides are the PNG's thumbnail (`_thumb`), so the difference is
    the frames' and not the thumbnail's; the exact test is the hash."""
    from PIL import Image, ImageDraw

    tw, th = W // 2, H // 2
    rows = max(len(moved), 1)
    sheet = Image.new("RGB", (3 * tw, rows * (th + 18)), "black")
    d = ImageDraw.Draw(sheet)
    for k, (s, e) in enumerate(moved):
        y = k * (th + 18)
        now = _thumb(s.pixels).convert("RGB").resize((tw, th), Image.NEAREST)
        gp = GOLDEN / e["png"] if e is not None else None
        if gp is not None and gp.exists():
            old = Image.open(gp).convert("RGB").resize((tw, th), Image.NEAREST)
        else:
            old = Image.new("RGB", (tw, th), "black")
        delta = np.clip(np.abs(np.asarray(now, int) - np.asarray(old, int)) * 4, 0, 255)
        for c, im in enumerate((old, now, Image.fromarray(delta.astype(np.uint8)))):
            sheet.paste(im, (c * tw, y + 18))
        d.text((4, y + 3), f"{s.loadable} · hands {s.hands} · {s.state} ({s.route})"
               + ("" if e else " — no golden"), fill="white")
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)
    return path


def summary(doc: dict) -> str:
    """Per preset: each state's pipeline, hands absent / present."""
    by: dict[tuple[str, str], dict[str, str]] = {}
    for e in doc["goldens"]:
        by.setdefault((e["preset"], e["hands"]), {})[e["state"]] = (
            e["route"] + ("+over" if e["hands_over"] else ""))
    lines = [(f"renderer: {doc['renderer']} ({doc.get('gl_version', '?')}); "
              f"{len(doc['goldens'])} goldens, "
              f"{len({e['sha256'] for e in doc['goldens']})} distinct pictures "
              "(hands absent, no effect on and no scene collapse states onto one picture)")]
    for (slug, hands), states in by.items():
        lines.append(f"  {slug:<14} hands {hands:<7} " + "  ".join(
            f"{k}={v}" for k, v in states.items()))
    return "\n".join(lines)


def record_names() -> int:
    """Plan 35 T3, T4: every fixture's recorded render nodes (`fixtures.
    <slug>.<hands>.nodes`, `Graph.timed`) rewritten as this build names
    them — the ends for their pictures, not the pipelines (T3), every node
    in the new ids (T4: `lookback`, `lookback(capture)`, `hands.layer`,
    `channel.a` …) — and nothing else: no `goldens` entry, hash or PNG is
    touched (asserted). Returns how many lists changed."""
    doc = load_manifest()
    before = json.dumps(doc["goldens"])
    changed = 0
    for slug in FIXTURE_LOADABLES:
        said = doc.get("fixtures", {}).get(slug)
        if said is None:
            continue
        _, info = _shoot(slug, "present", STATES, (W, H), (W, H), DPR)
        gc.collect()
        if said["present"].get("nodes") != info["nodes"]:
            said["present"]["nodes"] = info["nodes"]
            changed += 1
    assert json.dumps(doc["goldens"]) == before
    MANIFEST.write_text(json.dumps(doc, indent=1) + "\n")
    return changed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", action="store_true", help="write the goldens")
    ap.add_argument("--only", default="", help="comma-separated preset slugs")
    ap.add_argument("--names", action="store_true",
                    help="rewrite the fixtures' recorded render node names only (plan 35)")
    a = ap.parse_args()
    if a.names:
        print(f"rewrote {record_names()} fixtures' node names; no golden touched")
        return
    only = {x.strip() for x in a.only.split(",") if x.strip()} or None
    if only and (unknown := only - set(FIXTURE_LOADABLES)):
        ap.error(f"no such preset: {', '.join(sorted(unknown))}")
    renderer, version = renderer_name(context()), gl_version(context())
    # (pixels kept only where a PNG or the contact sheet needs them)
    shots, said = render_all(only, keep=unrecorded() if a.record
                             else moved_only(load_manifest()))
    if a.record:
        doc = record(shots, said, renderer, only, version)
        print(f"recorded {len(shots)} goldens under {GOLDEN.relative_to(ROOT)}")
        print(summary(doc))
        return
    doc = load_manifest()
    if doc["renderer"] != renderer:
        raise SystemExit(f"the goldens were recorded on {doc['renderer']!r} "
                         f"({doc.get('gl_version', '?')}); this context is {renderer!r} "
                         f"({version}): a diff here means nothing")
    moved = diff(shots, doc)
    if not moved:
        print(f"all {len(shots)} frames match their goldens ({renderer}, {version})")
        return
    if doc.get("gl_version") != version:
        print(f"note: recorded on GL_VERSION {doc.get('gl_version')!r}, this is {version!r}")
    tag = "-".join(sorted(only)) if only else "all"
    path = contact_sheet(moved, SHEETS / f"golden-diff-{tag}.png")
    for s, e in moved:
        print(f"MOVED {s.key} ({s.route})" + ("" if e else " — no golden"))
    print(f"{len(moved)} of {len(shots)} frames moved; sheet: {path.relative_to(ROOT)}")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
