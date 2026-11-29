#!/usr/bin/env python3
"""Plan 26 A0 — golden frames: every corpus loadable patch in every output state
it reaches, rendered offscreen, hashed byte for byte.

Each corpus loadable patch (`CORPUS_LOADABLES`: the twenty-five files under
`tests/corpus/loadable/`, the loadable patches the build shipped until 2026-10-28 —
test data now, read by nothing in the app) is copied into a throwaway
library home and loaded through the real `LoadedPatch` over a `Router`, with two synthetic hands
(`tests/fake_hands.py`: the left open, the right a fist, test_ghost's
pose) present or absent through the real `HandsIO`, and drawn through
`Renderer.draw_outputs` on eight outputs at once — the eight `Switches`
states `tests/test_outputs.py` enumerates (scene × hands × through) —
for `FRAMES` frames at `DT`, the clock pinned (`t_now = T0 + k·DT`).
Output 1 is multisampled like the window; the others are plain targets.
The LFOs and the analyzer are at rest (never stepped, never fed), the
dream is off (no worker attached), the loadable patch's own look-back is kept,
the ghost hands are on (`ghost.on`, a shared meta param no loadable patch sets) and
the render cap is the app's default (1080p). Then the window's own frame,
output 1 alone (`SOLO`: the default state, and with an effect on also
through), so the pipeline is drawn direct into the multisampled target.
Once more, for one loadable patch, a 2× HiDPI 1080p screen (3840×2160) under
that cap. And (plan 26 A3) the render graph's other wirings, hands
present (`WIRED`): the hands inside the scene (the scene's output with
the hands in it, beside a glass output that shows the hands' layer
alone, over and through) and the hands' layer laid on depth-aware, for
every loadable patch; the history holding the hands' layer, for the loadable patches
with the look-back on — each a rig of its own (`Renderer.wiring`), its
outputs named `<wiring>/<state>`. And (plan 26 A4b) a recorded point
cloud (`CLOUDED`): a scratch `config.toml` in the rig's home listing one
`cloud` device over the fixture recording (`tests/fixtures/clouds/`,
copied in), opened by the real device registry, polled on the pinned
clock and handed to the renderer, so the default scene gains its
point-cloud node — named `cloud/<state>`. And (plan 26 A4) the proof loadable patches,
fixtures under `tests/fixtures/presets/` (`FIXTURE_LOADABLES`, never a
corpus loadable patch): each copied into the scratch library and loaded like a
user's loadable patch, its `graph` section landing through the real `LoadedPatch`
onto the rig's renderer, hands present, in the eight states — the
manifest's `fixture_states` and `fixtures`. And (plan 31 P) the
envelopes and the step sequencer are stepped through the router as the
app steps them — at rest and stopped, so they move nothing — but for the
loadable patches in `RUNNING` (``seq-demo``), drawn with play pressed as the rig
starts, so their frame is the pattern mid-envelope at the pinned clock.
Plan 32's five fixtures are media
loadable patches (`MEDIA_FIXTURES`): their bins name `local:` ids the rig's media
channels find under `tests/golden/media/` (`GoldenMedia`), every still
decoded before the first frame is drawn.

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
    uv run python tools/golden_frames.py --only party-trip,legacy6 [--record]
    uv run python tools/golden_frames.py --signatures # plan 35: a new case's signature only
    uv run python tools/golden_frames.py --names      # plan 35: the fixtures' node names only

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
from dataclasses import dataclass, replace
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
# single-output goldens (output 1 alone, 4× MSAA, like the window): every
# loadable patch × hands in the default state (`Switches()` = scene + hands, no
# through), and for a loadable patch with an effect on also through. Alone, a
# pipeline has one consumer and is drawn direct into output 1 — the path
# the eight-output frame never takes — and the hands' readout split
# (`_frame_passes`: `through` over all views) is this output's alone
SOLO = (("solo", {"scene": True, "hands": True, "through": False}),)
SOLO_FX = (("solo-scene+hands+through", {"scene": True, "hands": True, "through": True}),)

# plan 26 A3: the graph's other wirings (`graph.Wiring`), hands present —
# (name, the wiring's fields, the output states drawn as one rig's
# outputs, output 1 first, the loadable patches it is drawn for: None, every
# one). In the scene: the scene's output with the hands in it, and a glass
# (scene off) with the hands' layer over and through; depth-aware: the
# layer over at the output and through the effects; the history of the
# scene with the hands' layer — only where the look-back is on
# (`dream.on` in the file: elsewhere the history holds nothing to see)
LOOKBACK_ON = ("party-wake", "party-tracer")
WIRED: tuple[tuple[str, dict, tuple[str, ...], tuple[str, ...] | None], ...] = (
    ("in-scene", {"hands": "scene"}, ("scene+hands", "hands", "hands+through"), None),
    ("depth", {"blend": "depth"}, ("scene+hands", "scene+hands+through"), None),
    ("history+hands", {"history": "scene+hands"}, ("scene+hands",), LOOKBACK_ON),
)

# plan 26 A4b: a recorded point cloud in the scene — (name, the scratch
# config's device list, the output states, the loadable patches), hands present.
# The device plays the fixture at its 12 fps against the pinned clock, so
# the frame drawn is the same on every run (frame 1 after FRAMES frames)
CLOUD_FIXTURE = ROOT / "tests" / "fixtures" / "clouds" / "knot.npz"
CLOUD_CONFIG = """[[devices]]
role = "scan"
kind = "cloud"
file = "clouds/knot.npz"
"""
CLOUDED: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("cloud", CLOUD_CONFIG, ("scene", "scene+hands"), ("legacy6", "party-faces")),
)
# the corpus (2026-10-28): the twenty-five `/7` loadable patches the build shipped
# until the library went one-tier, kept as test data — the goldens' main
# subjects, in the order the manifest has always listed them (the house
# moods, plan 12's party loadable patches, plan 14's, then the routing-era ones)
CORPUS = ROOT / "tests" / "corpus" / "loadable"
CORPUS_LOADABLES: tuple[str, ...] = (
    "big-blue-wave", "ember-orbit", "hex-engine", "inverse-halo", "plasma-heart",
    "spiral-silk", "strobe-cage", "woven-lattice",
    "party-tumble", "party-faces", "party-field", "party-wake", "party-trip",
    "party-acid", "party-mandala", "party-noita", "party-tracer",
    "legacy6", "lfo-breathe", "seq-demo", "hands-fx", "hands-pinch", "hands-play",
    "hands-orbit",
)
# plan 26 A4: the proof loadable patches — fixtures, never corpus loadable patches — each
# loaded through the scratch library like a user's loadable patch, its `graph`
# section landing through the real `LoadedPatch` (`GraphSection`) onto the
# rig's renderer, hands present, every output state as one rig's outputs
FIXTURES = ROOT / "tests" / "fixtures" / "presets"
# plan 36 T3 (D5): the corpus loadable patches are `/7` files; what they were made
# from — the `/2` (seq-demo `/3`) sources the retired generator wrote,
# which tools/migrate_library.py migrated — is read where the proof needs
# the section before the wired frame (`plan33_section`)
FACTORY_SOURCES = ROOT / "tests" / "fixtures" / "factory-sources" / "presets"
# plan 30 D1: the three placements' proof loadable patches — the palette after the
# hands' layer, the palette into output 2's picture, a second acid after
# the scene (`graph.EffectAt.after` / `into`)
# plan 28 N4: the wire list's proof loadable patches — hands 2 wired to output 2's
# hands alone, the palette wired into output 1's picture and a second acid
# from the history into output 2's (`graph.Wire`)
# plan 32 T6: the media channels' proof loadable patches — a still on channel a as
# the backdrop under the scene, and channel c wired into output 2's picture
# (`graph.MediaNode`); their stills are under tests/golden/media/. Plan 32
# T7's three: the still on the faces (`view.media`), and the still wired into
# an effect's aux — blend's luma key, displace by its brightness. Plan 33
# T4's three (`hyperspace.preset/5`): the still through its own shaders onto
# the faces (`media.a → acid.2 → huecycle.2 → shape.faces`; Hue turn since plan 67), under the scene
# (`media.a → kaleido.2 → backdrop.image`), and one branch read at two sizes
# (acid.2 on the faces at 1024² and as output 2's picture). Plan 33 T5's
# one: a switch onto the faces at select 2, the still (in1 an empty channel,
# in3 the still through acid.2: never made)
# Plan 35 T3's `channel-out-only` (`hyperspace.preset/6`): channel a's still
# wired straight into All outputs, nothing else — no scene pass. Plan 34
# T4's `resize-crop` (a wired frame, below). Plan 39 T2's `mask-as-picture`
# (`/7`, a wired frame): channel a's still through a matte (luma, key 0.95,
# feather 4) wired straight into All outputs — the mask as a picture. Plan
# 39 T3's `cut-out` (`/7`, a wired frame): that matte on a `cut`'s mask, the
# scene through kaleido on its picture, the cut over the scene — the
# kaleidoscope in the still's disc, the scene elsewhere. Plan 39 T4's
# `segment-motion` (`/7`, a wired frame): the scene over the still into a
# motion segment, its foreground into All outputs — the model learns the
# rig's first frame, its later frames (the pinned clock: the polytope turns,
# the still does not) are the second picture, so the turning polytope is
# the foreground and the still is cut away
MEDIA_FIXTURES: tuple[str, ...] = ("backdrop-still", "media-to-output-2", "faces-media",
                                   "blend-luma-key", "displace-luma", "media-chain-faces",
                                   "media-chain-backdrop", "branch-two-sizes", "switch-faces",
                                   "channel-out-only", "resize-crop", "mask-as-picture",
                                   "cut-out", "segment-motion")
# plan 34 T2's two: the scene through a delay onto the faces (the infinite
# mirror), and a loop of effects through a delay (trails: `delay →
# zoomblur.2 → composite.under`, `composite → delay.image`) — each drawn
# from a cleared state over the rig's FRAMES frames, seven feedback steps.
# Plan 34 T3's one: the look-back's third-newest echo on the faces, the
# look-back off and a capture every frame (`echo.3 → shape.faces`): the
# pattern for the first three frames, then the scene of three frames back
FEEDBACK_FIXTURES: tuple[str, ...] = ("delay-faces", "delay-trails", "echo-faces")
# plan 35 T3's three wired frames (`hyperspace.preset/6`): the marker alone
# (black: nothing wired), channel a alone into All outputs (a media
# fixture, above), and acid on All outputs with a copy of it over a
# composite of the look-back and the hands layer on output 2 alone, whose
# hands port is `ground`. Plan 34 T4's two (`/6` wired frames, each state
# under its window's mutes): `resize-faces`, the owner's headline — the
# scene made at 64² square, nearest, into a delay onto the faces (`scene →
# resize → delay → shape.faces`) — and `resize-crop`, channel a's still
# cropped at 128 through acid.2 onto output 2 alone (a media fixture, above)
# Plan 39 T0's one (a `/7` wired frame): the scene through `edges` at its
# defaults into All outputs — the polytope's lines as line art
WIRED_FIXTURES: tuple[str, ...] = ("blank-frame", "channel-out-only", "through-one-output",
                                   "resize-faces", "resize-crop", "edges-scene",
                                   "mask-as-picture", "cut-out", "segment-motion")
FIXTURE_LOADABLES: tuple[str, ...] = ("hands-lines", "palette-hands", "palette-glass",
                                    "acid-scene", "hands-glass-only", "wired-outputs",
                                    *MEDIA_FIXTURES, *FEEDBACK_FIXTURES, "blank-frame",
                                    "through-one-output", "resize-faces", "edges-scene")
MEDIA = ROOT / "tests" / "golden" / "media"
MEDIA_WAIT_S = 10.0      # the most a rig waits for its stills to decode (the pool)

# the one frame at the 1080p cap: a 2× HiDPI 1080p screen (3840×2160
# pixels, 1920×1080 logical) whose frame the cap keeps at 1920×1080
# plan 31 P: the loadable patches drawn with the sequencer running (`seq.run` is
# never in a loadable patch): play pressed as the rig starts, so step 1 fires on
# the first frame at T0 + DT and the hashed frame, FRAMES − 1 frames
# later (about 117 ms at 120 BPM), is mid-envelope on its kick (the hat
# that fired with it is over, the snare still to come: tests/
# test_plan31_wiring.py's seq-demo test steps the same frames)
RUNNING: tuple[str, ...] = ("seq-demo",)

CAP = {"preset": "party-trip", "hands": "present", "state": "scene+hands",
       "size": (3840, 2160), "logical": (1920, 1080), "dpr": 2.0}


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

from hyperspace import config as config_mod
from hyperspace import devices as devices_mod
from hyperspace import envelope, graphmigrate, lfo, sequencer, tempo
from hyperspace import graph as G
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.ghost import GhostState
from hyperspace.graph import Wiring, build_graph, read_graph, signature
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
        """A corpus loadable patch by its slug, or a fixture (`FIXTURE_LOADABLES`):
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
        # plan 31 P: the envelopes and the sequencer, stepped as the app
        # steps them — at rest and stopped unless the loadable patch is in
        # `RUNNING`, so no other golden sees them
        self.envs, self.seq = envelope.Envelopes(), sequencer.Sequencer()
        envelope.register(reg, self.envs, self.clock)
        sequencer.register(reg, self.seq, self.clock)
        self._home = tempfile.TemporaryDirectory(prefix="hyperspace-golden-lib-")
        if source is None and slug in FIXTURE_LOADABLES:
            source = FIXTURES / f"{slug}.json"
        elif source is None and slug in CORPUS_LOADABLES:
            source = CORPUS / f"{slug}.json"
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
        if slug in RUNNING:
            # the transport is the meta controller's (decision 8): pressed play,
            # the pattern restarting at step 1 on the first frame (T0 + DT)
            self.seq.run = True
            self.seq.restart()
        self.ctx = ctx
        r = self.renderer = Renderer(ctx, fx=self.fx, ghost=self.ghost)
        # plan 26 A4: the loadable patch's graph (none for a corpus preset: the
        # default wiring) onto this renderer, as app.py attaches it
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

    def list_devices(self, toml: str) -> None:
        """A scratch `config.toml` in the rig's home listing `toml`'s
        devices (the cloud fixture copied in beside it), opened by the real
        registry on the pinned clock and handed to the renderer."""
        import shutil

        home = Path(self._home.name)
        (home / "clouds").mkdir(exist_ok=True)
        shutil.copy(CLOUD_FIXTURE, home / "clouds" / CLOUD_FIXTURE.name)
        (home / "config.toml").write_text(toml)
        cfg = config_mod.load(home / "config.toml")
        self.devices = devices_mod.DeviceRegistry(
            config_mod.devices(cfg), devices_mod.Context(home=home), clock=lambda: self.t)
        self.devices.open_all()
        self.renderer.cloud_source = self.devices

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
    """Preset `slug`'s file before `/7` (plan 36 T3): a corpus loadable patch's
    source (`FACTORY_SOURCES`, what its `/7` was migrated from), else the
    file as the library has it (a fixture: an old file, a migration input)."""
    src = FACTORY_SOURCES / f"{slug}.json"
    if slug in CORPUS_LOADABLES and src.is_file():
        return json.loads(src.read_text())
    return loaded_patch.lib.read("loadable", slug)


def plan33_section(loaded_patch, slug: str) -> tuple[dict, set[str]]:
    """Preset `slug`'s section as plan 33 wrote it (`migrate` with `wire`
    off, after the load declared its instances), and the effect files —
    what a WIRED variant takes its run from (plan 36 T3: of the file
    before `/7`, `source_doc`)."""
    doc = source_doc(loaded_patch, slug)
    gs = loaded_patch.graph
    old, _ = graphmigrate.migrate(doc, gs.specs(), desk=None, wire=False)
    old, _ = graphmigrate.hue_turns(old)        # (plan 67: as the load's ladder ends)
    files = {n.partition(".")[0] for n in gs.specs()}
    return (old.get("graph") if isinstance(old.get("graph"), dict) else {}), files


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


def rig_section(rig: Rig, slug: str, states, wiring: dict | None) -> dict:
    """The rig's wired frame (plan 35 T3, row 392): the loadable patch's section as
    the load wired it — or a WIRED variant's (`variant_section` over the
    loadable patch's run, wired as a load wires it) — and each view's state as
    that output's own wires (`output_wires`); the mutes are all on.

    A wired fixture (`WIRED_FIXTURES`, `/6`) is a frame of its own, not
    today's frame under switches: its section is left as it is, but for
    a through state where All outputs lays the hands (`_lays_hands`), which
    takes what OUTPUT's "hands through the effects" writes
    (`Shows(through=True)`); its scene and hands are the window's
    mutes (`state_views`). An output draws only what is wired."""
    loaded_patch = rig.loaded_patch
    late = None
    if wiring is None:
        late = _placements_wait(loaded_patch, slug)
        wired = late if late is not None else loaded_patch.graph.free_doc()
    else:
        old, files = plan33_section(loaded_patch, slug)
        run = tuple(read_graph(old, effects=files).wiring().run or ())
        vsection = variant_section(wiring, run, old)
        wired = graphmigrate.wired_section(graphmigrate.renamed(vsection),
                                           read_graph(vsection, effects=files))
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
    if late is not None or wiring is not None:
        # (plan 36 T4: an old file's frame, written here as the migration
        # writes it, ends with its look-back split as its values had it)
        values = source_doc(loaded_patch, slug).get("values") or {}
        # (plan 90 H2: and, as the ladder's last step, the look-back made its
        # public parts — the same names the load gave them, its values landed)
        wired = graphmigrate.split_retired(wired, graphmigrate.look_of(values),
                                           _rest_of(source_doc(loaded_patch, slug)))
    return wired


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


def _shoot(slug: str, hands: str, states, size, logical, dpr,
           wiring: dict | None = None, config: str | None = None, *,
           label: str = "{}", keep: Keep = None) -> tuple[list[Shot], dict]:
    """Render one rig's states (under `wiring`, the loadable patch's own when
    None; with `config`'s devices listed, A4b); its shots and what the load
    said. The framebuffers and the renderer are new per rig, so nothing a
    rig drew reaches the next (its programs are lent from the pool,
    `shared_programs`, each as freshly linked). Plan 35 T3 (row 392): each
    state is its output's wiring (`rig_section`), every window's mutes on.
    Each shot's state is `label` with the state's name in it; its pixels
    are kept only where `keep` says (each frame is hashed as it is read)."""
    with shared_programs(context()):
        return _shoot_rig(slug, hands, states, size, logical, dpr, wiring, config,
                          label=label, keep=keep)


def _shoot_rig(slug, hands, states, size, logical, dpr, wiring, config, *,
               label: str, keep: Keep) -> tuple[list[Shot], dict]:
    ctx = context()
    rig = Rig(slug, hands, ctx)
    base = rig.loaded_patch.graph.free_doc() or {}
    section = rig_section(rig, slug, states, wiring)
    if config is not None:
        rig.list_devices(config)
        # plan 93: the listed clouds as the patch's own nodes and wires, as a
        # file from before `/13` is read on a Mac that lists them
        section = graphmigrate.thirteen({"graph": section},
                                        G.cloud_roles(rig.devices))[0]["graph"]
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
            # for a corpus loadable patch in its own wiring, `outputs.route`'s
            # table (`expected_route`) — a picture where it names one, the
            # hands over where it lays them
            key, over = rig.renderer.stats["routes"][k]
            route_name, hands_over = expected_route(
                sw, fx_on, visible, G.through_of(spec.wiring(), k + 1) is not None)
            if wiring is None and slug not in FIXTURE_LOADABLES:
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
    (`rig_section`, as a corpus loadable patch's goldens) for `FRAMES` frames on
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
        section = rig_section(rig, slug, states, None)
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
    """One test's worth of rigs (tests/test_golden_frames.py draws one job
    per test, so the workers share them out): a corpus loadable patch with the
    hands absent or present — its eight states, the window alone, and with
    the hands present the WIRED and CLOUDED rigs — a fixture's eight
    states, or the cap frame."""

    kind: str            # "preset", "fixture" or "cap"
    slug: str
    hands: str

    @property
    def id(self) -> str:
        return "cap" if self.kind == "cap" else f"{self.slug}|{self.hands}"


def job_of(entry: dict) -> str:
    """The id of the job that draws manifest entry `entry`."""
    if "@" in entry["state"]:
        return "cap"
    return f"{entry['preset']}|{entry['hands']}"


def jobs(only: set[str] | None = None, *, cap: bool = True) -> list[Job]:
    """Every job (or only the loadable patches in `only`), in the goldens' order."""
    out = [Job("preset", slug, hands) for slug in CORPUS_LOADABLES
           if not only or slug in only for hands in HANDS]
    out += [Job("fixture", slug, "present") for slug in FIXTURE_LOADABLES
            if not only or slug in only]
    if cap and (not only or CAP["preset"] in only):
        out.append(Job("cap", CAP["preset"], CAP["hands"]))
    return out


def run_job(job: Job, keep: Keep = None) -> tuple[list[Shot], dict | None]:
    """One job's shots, and what the load said (None for the cap)."""
    slug, hands = job.slug, job.hands
    if job.kind == "fixture":
        got, info = _shoot(slug, "present", STATES, (W, H), (W, H), DPR, keep=keep)
        gc.collect()        # the rig's GL objects, freed now (gc_mode auto)
        return got, info
    if job.kind == "cap":
        state = dict(STATES)[CAP["state"]]
        got, _ = _shoot(slug, hands, ((CAP["state"], state),), CAP["size"],
                        CAP["logical"], CAP["dpr"], keep=keep,
                        label=f"{{}}@{CAP['size'][0]}x{CAP['size'][1]}-cap1080p")
        gc.collect()
        return got, None
    shots, info = _shoot(slug, hands, STATES, (W, H), (W, H), DPR, keep=keep)
    gc.collect()
    # the window's own frame: output 1 alone, so its pipeline is drawn
    # direct into the multisampled target and the hands' readout is
    # decided by this one output (see SOLO)
    for one in SOLO + (SOLO_FX if info["effects_on"] else ()):
        got, _ = _shoot(slug, hands, (one,), (W, H), (W, H), DPR, keep=keep)
        gc.collect()
        shots += got
    if hands != "present":
        return shots, info
    for wired, wiring, names, which in WIRED:
        if which is not None and slug not in which:
            continue
        got, _ = _shoot(slug, hands, tuple((n, dict(STATES)[n]) for n in names),
                        (W, H), (W, H), DPR, wiring, keep=keep, label=f"{wired}/{{}}")
        gc.collect()
        shots += got
    for name, toml, names, which in CLOUDED:
        if slug not in which:
            continue
        got, _ = _shoot(slug, hands, tuple((n, dict(STATES)[n]) for n in names),
                        (W, H), (W, H), DPR, config=toml, keep=keep, label=f"{name}/{{}}")
        gc.collect()
        shots += got
    return shots, info


def render_all(only: set[str] | None = None, *, cap: bool = True,
               keep: Keep = None) -> tuple[list[Shot], dict]:
    """Every golden (or only the loadable patches in `only`), and per loadable patch what
    its load said; pixels kept where `keep` says (every frame's, if None)."""
    shots: list[Shot] = []
    said: dict[str, dict] = {}
    for job in jobs(only, cap=cap):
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
    order = {slug: k for k, slug in enumerate((*CORPUS_LOADABLES, *FIXTURE_LOADABLES))}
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
        "solo_states": {name: sw for name, sw in SOLO + SOLO_FX},
        "solo_fx_only": [name for name, _ in SOLO_FX],
        "wired_states": {name: {"wiring": wiring, "states": list(names),
                                "presets": None if which is None else list(which)}
                         for name, wiring, names, which in WIRED},
        "cloud_states": {name: {"config": toml, "fixture": "tests/fixtures/clouds/knot.npz",
                                "states": list(names), "presets": list(which)}
                         for name, toml, names, which in CLOUDED},
        "cap": {**CAP, "size": list(CAP["size"]), "logical": list(CAP["logical"])},
        "sequencer_running": list(RUNNING),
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


# ---------------------------------------------------------------- the frame's signatures (plan 35 T2)
#
# Plan 35 B (Review Focus 1): every case the goldens draw — each loadable patch and
# fixture in the eight states as one rig's eight outputs, and the WIRED
# variants over their loadable patches and states — built by `build_graph` from the
# loadable patch's section written as a wired frame (`graphmigrate.wired_section`)
# with each output's state as its own wires (`output_wires`) and every mute
# on. `graph.signature` must equal, node for node, the frame the retired
# `default_graph` built from the switches: T2 recorded it to SIGNATURES and
# T3 re-recorded it, both from `default_graph`; T4 deleted the oracle, so
# the file is the reference now (`tests/test_graph_frame.py`). A recorded
# case is never written again: `--signatures` adds a new case alone.

SIGNATURES = ROOT / "tests" / "fixtures" / "frame-signatures.json"


class Loader:
    """Each loadable patch loaded as the rig loads it (the real `LoadedPatch` over a
    scratch library, the corpus and the fixtures copied in), headless: no
    renderer, no media. `load(slug)` gives the landed spec, its section
    (`GraphSection.free_doc`: the migrated one) and the effect instances
    then held."""

    def __init__(self):
        self._home = tempfile.TemporaryDirectory(prefix="hyperspace-signatures-")
        home = Path(self._home.name)
        own = home / "loadable"
        own.mkdir(parents=True, exist_ok=True)
        for slug in CORPUS_LOADABLES:
            (own / f"{slug}.json").write_text((CORPUS / f"{slug}.json").read_text())
        for slug in FIXTURE_LOADABLES:
            (own / f"{slug}.json").write_text((FIXTURES / f"{slug}.json").read_text())
        self.view, self.fx = ViewState(), FxState()
        chain = Analyzer(Analyser(48_000), default_params(), layout=legacy_layout())
        reg = build_registry(self.view, Control(chain), SimpleNamespace(chain=chain), None,
                             self.fx, ghost=GhostState())
        clock = tempo.Clock(now=lambda: T0)
        tempo.register(reg, clock)
        lfo.register(reg, lfo.LFOs(), clock)
        envs, seq = envelope.Envelopes(), sequencer.Sequencer()
        envelope.register(reg, envs, clock)
        sequencer.register(reg, seq, clock)
        lib = Library(home)
        lib.attach(reg)
        router = Router(reg, Bindings())
        router.use_bank(envs, clock)
        router.use_sequencer(seq, envs, clock)
        self.loaded_patch = LoadedPatch(lib, reg, router)

    def load(self, slug: str):
        """(the spec and section as plan 33 read the file — the one the
        retired `default_graph` read; the effect instances held; the wired frame the
        load landed — `build_graph`'s). Plan 35 T3: every load lands a wired
        frame, so the plan 33 half is the same file through `migrate` with
        its `wire` off, after the load declared its instances."""
        self.loaded_patch.load(slug)
        gs = self.loaded_patch.graph
        doc = source_doc(self.loaded_patch, slug)
        old, _ = graphmigrate.migrate(doc, gs.specs(), desk=None,
                                      wire=False)
        old, _ = graphmigrate.hue_turns(old)    # (plan 67: as the load's ladder ends)
        effects = tuple(sorted(self.fx.specs))
        section = old.get("graph") if isinstance(old.get("graph"), dict) else {}
        spec = read_graph(section, effects={e.partition(".")[0] for e in effects})
        return spec, section, effects, gs.free_doc()

    def close(self) -> None:
        self._home.cleanup()


def _effects_on(slug: str) -> bool:
    """Whether a corpus loadable patch has an effect on, as its goldens recorded
    it (the manifest's `effects_on`: what draws `SOLO_FX`)."""
    said = load_manifest().get("presets", {}).get(slug, {})
    return bool(said.get("absent", {}).get("effects_on"))


def signature_keys() -> list[str]:
    """Every case's key, `<slug>/<variant>`: `states` (the eight), a WIRED
    variant's name, and (plan 35 T3) the window alone — `solo`, and
    `solo-scene+hands+through` for a loadable patch with an effect on (`SOLO`,
    `SOLO_FX`) — and a CLOUDED rig's name, as the goldens draw them."""
    # (a `/6` fixture — plan 35 T3's — is a wired frame of its own: no
    # section before it, so no `default_graph` recorded to prove it against)
    keys = [f"{slug}/states" for slug in (*CORPUS_LOADABLES, *FIXTURE_LOADABLES)
            if slug not in WIRED_FIXTURES]
    for slug in CORPUS_LOADABLES:
        keys += [f"{slug}/{name}" for name, _, _, which in WIRED
                 if which is None or slug in which]
        keys += [f"{slug}/{name}" for name, _ in SOLO]
        if _effects_on(slug):
            keys += [f"{slug}/{name}" for name, _ in SOLO_FX]
        keys += [f"{slug}/{name}" for name, _, _, which in CLOUDED if slug in which]
    return keys


# a WIRED variant's wiring field → the old section's entry that says it
_VARIANT_ENTRY = {"hands": lambda v: {"kind": "hands", "into": v},
                  "blend": lambda v: {"kind": "hands", "laid": v},
                  "history": lambda v: {"kind": "history", "holds": v}}


def variant_section(fields: dict, run: tuple[str, ...], source: dict | None = None) -> dict:
    """A WIRED variant as the section that reads as it (plan 35 T3): a
    wiring of that one field (`Wiring(**fields)`) over the loadable patch's run,
    in the old ids, as a pre-35 loadable patch would have said it.

    The loadable patch's own section (`source`) lends what hangs off the run
    beside the picture: its effect nodes outside the run (fields, and what
    makes them) and every wire out of one — a field into a knob of the run
    (`scale.3 → hueturn.turn`) comes along, so the variant draws the run as
    the patch does."""
    nodes = [_VARIANT_ENTRY[k](v) for k, v in fields.items()]
    for e in run:
        file, n = G.split_instance(e)
        if n > 1:
            nodes.append({"kind": "effect", "file": file, "instance": n})
    wires = (graphmigrate._chain("frame", list(run), "fx.image") if run
             else [{"from": "frame", "to": "fx.image"}])
    aside: set[str] = set()
    for e in (source or {}).get("nodes") or []:
        if not isinstance(e, dict) or e.get("kind") != "effect":
            continue
        n = e.get("instance", 1)
        name = e["file"] if n == 1 else f"{e['file']}.{n}"
        if name not in run:
            aside.add(name)
            nodes.append(dict(e))
    wires += [dict(w) for w in (source or {}).get("wires") or []
              if isinstance(w, dict) and w.get("from") in aside]
    return {"nodes": nodes, "wires": wires}


def _rest_of(doc: dict) -> dict:
    """A loadable patch's keys but its graph, name and schema: what the
    ladder's last step reads beside the section (plan 90 H2)."""
    return {k: v for k, v in doc.items() if k not in ("graph", "schema", "name")}


def signature_case(loader: Loader, key: str):
    """(the states, the old spec, the old section, the effect instances,
    the wired section, the cloud roles) of case `key`. A WIRED variant is
    the golden rig's: a wiring of that one field over the loadable patch's run
    (`_shoot`), said as the section that reads as it, and wired as a load
    wires it. `solo` and `solo-…` are one window; a CLOUDED rig lists
    its device's role. (The variant here is the run alone, as the reference
    was recorded from the switches; the drawn rig, `rig_section`, also
    carries the fields wired into the run's knobs.)"""
    slug, _, variant = key.partition("/")
    spec, section, effects, wired = loader.load(slug)
    # (plan 36 T4: the look-back as the old file's values had it)
    src = source_doc(loader.loaded_patch, slug)
    look = graphmigrate.look_of(src.get("values"))
    rest = _rest_of(src)
    files = {e.partition(".")[0] for e in effects}
    solo = dict(SOLO + SOLO_FX)
    if variant == "states":
        return STATES, spec, section, effects, wired, (), look, rest
    if variant in solo:
        return ((variant, solo[variant]),), spec, section, effects, wired, (), look, rest
    cloud = next((c for c in CLOUDED if c[0] == variant), None)
    if cloud is not None:
        return (tuple((n, dict(STATES)[n]) for n in cloud[2]), spec, section, effects, wired,
                ("scan",), look, rest)
    _, fields, names, _ = next(v for v in WIRED if v[0] == variant)
    run = tuple(spec.wiring().run or ())
    vsection = variant_section(fields, run)
    vspec = read_graph(vsection, effects=files)
    assert vspec.wiring() == replace(Wiring(**fields), run=run), (key, vspec.wiring())
    vwired = graphmigrate.split_retired(
        graphmigrate.wired_section(graphmigrate.renamed(vsection), vspec), look, rest)
    return (tuple((n, dict(STATES)[n]) for n in names), vspec, vsection, effects, vwired, (),
            look, rest)


def frame_graphs(states, spec, section, effects, wired=None, clouds=(), look="off", rest=None):
    """(the wired frame's graph, the wired section) for one case (see
    above). `wired`: the frame as the load wired it — checked here to be
    `wired_section` of the old section, so the proof is the load's — None,
    that alone."""
    files = {e.partition(".")[0] for e in effects}
    made = graphmigrate.wired_section(graphmigrate.renamed(section or {}), spec)
    placed = graphmigrate.placed_wires(made, files)
    # (plan 36 T4: the look-back split last, as the load's migration does)
    split = graphmigrate.split_retired(placed, look, rest)
    if wired is None:
        wired = split
    assert read_graph(split, effects=files).to_json() == read_graph(wired, effects=files).to_json()
    # (plan 36 T3: D1's placements sat on each output's state, so the
    # states go on first and the placements are written after, as `_shoot`)
    late = made if placed is not made else None
    if late is not None:
        wired = late
    for k, (_, sw) in enumerate(states):
        wired = graphmigrate.with_output_wires(wired, k + 1, graphmigrate.Shows(**sw))
    if late is not None:
        wired = graphmigrate.split_retired(graphmigrate.placed_wires(wired, files), look, rest)
    got = read_graph(wired, effects=files)
    assert not got.notes, got.notes
    if clouds:
        # plan 93: the clouds a CLOUDED rig lists, the section's own nodes and wires
        wired = graphmigrate.thirteen({"graph": wired}, tuple(clouds))[0]["graph"]
        got = read_graph(wired, effects=files)
    mutes_on = [View(Switches(), (W, H)) for _ in states]
    new = build_graph(mutes_on, got.wiring(), effects)
    return new, wired


def as_json(sig):
    """A signature as JSON lists (tuples → lists)."""
    if isinstance(sig, tuple):
        return [as_json(x) for x in sig]
    return sig


def record_signatures() -> dict:
    """A case SIGNATURES lacks (a fixture added since), its signature from
    `build_graph`, into SIGNATURES; every recorded case is kept as it is
    (plan 35 T4: the file is the reference the retired `default_graph`
    wrote — rewriting it from the builder would prove the builder by
    itself)."""
    out = json.loads(SIGNATURES.read_text()) if SIGNATURES.exists() else {}
    loader = Loader()
    try:
        for key in signature_keys():
            if key not in out:
                new, _ = frame_graphs(*signature_case(loader, key))
                out[key] = as_json(signature(new))
    finally:
        loader.close()
    SIGNATURES.parent.mkdir(parents=True, exist_ok=True)
    SIGNATURES.write_text(json.dumps(out, indent=1) + "\n")
    return out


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
    ap.add_argument("--signatures", action="store_true",
                    help="add a new case's frame signature (plan 35; recorded ones kept)")
    ap.add_argument("--names", action="store_true",
                    help="rewrite the fixtures' recorded render node names only (plan 35)")
    a = ap.parse_args()
    if a.signatures:
        got = record_signatures()
        print(f"{len(got)} frame signatures in {SIGNATURES.relative_to(ROOT)}")
        return
    if a.names:
        print(f"rewrote {record_names()} fixtures' node names; no golden touched")
        return
    only = {x.strip() for x in a.only.split(",") if x.strip()} or None
    if only and (unknown := only - set(CORPUS_LOADABLES) - set(FIXTURE_LOADABLES)):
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
