"""The view — the deck's live look, which its params write and the renderer reads.

`ViewState` holds every node's state in its one store (`ViewState.nodes`,
the id rule below) — the shape node's a `ShapeState` (`shape_of`), an
id-rule node's, the faces pattern node's a `PatternState` (`pattern_of`),
an effect node's, each camera's a `CameraState`, each instancing node's an
`InstancesState` — and nothing else; it is the thing `Renderer.draw`
reads. `integrate` is the one direct writer of the shape's spin
(ARCHITECTURE §3.2, "object writer"). It lives here, apart
from render.py, so that the registry, the library and every test that
wants the plain dataclass can have it without importing moderngl.
render.py re-exports it.
"""

from __future__ import annotations

import functools
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from . import flight as flights
from . import fractal, morphpath, writes
from .field import LEVELS_MOST, RATIO_LEAST, RATIO_MOST  # noqa: F401 — a nest's ends
from .fractal import Dive
from .geometry import (
    EYE_DISTANCE,
    EYE_FOV,
    RATE,
    SHAPES,
    geom,
    is_3d,
    pose_angles,
    shape_model,
    spin_keys,
)
from .lfo import cycles_gone
from .modspec import CLOCK_FREE, DIVISION_DEFAULT
from .morph import Swarm, least_travel
from .nodespec import (  # noqa: F401 — the node kinds' words, read as view.SHAPE_KIND
    CAMERA_KIND,
    INSTANCES_KIND,
    PATTERN_KIND,
    RED,
    SHAPE_KIND,
)
from .paramspec import OPTIMAL_MORPH, PATH_MORPHS, VERTICES_MORPH
from .world import (
    W_PLANES,
    Pose,
    pair_matrix,
    pair_power,
    pair_turn,
    plane_turn,
    qexp,
    qlog,
    qmul,
    rot3,
    three_part,
)

N_MOD = 8   # pattern.1.mod.* inputs the face shader reads as u_mod[N_MOD]

# The periods the integrated phases wrap at — a whole period
# of every use. The media path reads sin/cos of ph and 2·ph (2π); the
# copies' motion reads ph, 0.7·ph and 0.9·ph (field._motion), whose common
# period is 20π (0.7·20π = 14π, 0.9·20π = 18π)
MEDIA_PERIOD = 2.0 * np.pi
INST_PERIOD = 20.0 * np.pi

# A resize node's choices — the long side it makes its
# picture at (`resize.<n>.size`, an index: 4 is 256), the shape (the input's
# aspect, or square), how the crop is laid into that size (`media_tex.FITS`'
# order: a test holds them equal; written out, as this module imports no
# media module) and the filter it samples with
RESIZE_SIDES = (16, 32, 64, 128, 256, 512, 1024, 2048)
RESIZE_ASPECTS = ("input", "square")
RESIZE_FITS = ("cover", "contain", "stretch")
RESIZE_FILTERS = ("linear", "nearest")


@dataclass
class ResizeState:
    """One resize node's values (`resize.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`, `graph.Frame.state`):
    indexes into `RESIZE_SIDES`, `RESIZE_ASPECTS`, `RESIZE_FITS` and
    `RESIZE_FILTERS`, and the crop — a normalised rect of the input, its centre
    (`crop_x`, `crop_y`, from the top left) and its size. A value, never a rebuild."""

    size: int = 4
    aspect: int = 0
    fit: int = 0
    filter: int = 0
    crop_x: float = 0.5
    crop_y: float = 0.5
    crop_w: float = 1.0
    crop_h: float = 1.0


# How often a delay takes its picture — in frames, in Hz, or in
# tempo units (the LFOs' divisions: a sixteenth … four bars), each a count of
# beats of the tempo clock (4/4: a bar is 4 beats)
DELAY_EVERY = ("frames", "Hz", "1/16", "1/8", "1/4", "1/2", "1 bar", "2 bars", "4 bars")
DELAY_BEATS = {"1/16": 0.25, "1/8": 0.5, "1/4": 1.0, "1/2": 2.0,
               "1 bar": 4.0, "2 bars": 8.0, "4 bars": 16.0}
DELAY_FRAMES_MAX = 120
DELAY_HZ = (0.1, 120.0)
# How many of the pictures it takes a delay keeps — the stack its
# readers take (`@takes stack`: Read, Trail); 1 is the z⁻¹ alone
DELAY_DEPTH = (1, 64)


@dataclass
class DelayState:
    """One delay node's values (`delay.<n>.*`: `params.declare_nodes`), read
    once a frame by the renderer (`ViewState.nodes`, `graph.Frame.state`):
    `every` an index into `DELAY_EVERY`; `frames` (1…`DELAY_FRAMES_MAX`) the
    frames between two pictures taken when it is "frames" — 1 is every frame,
    the last frame's; `hz` the pictures a second when
    it is "Hz". Between two pictures the delay holds the last one.
    `depth` is how many of the pictures it takes it keeps for a reader of
    its stack, the newest first (1: the one it shows). A value, never a
    rebuild."""

    every: int = 0
    frames: int = 1
    hz: float = 10.0
    depth: int = 1


# A matte's sources — what makes a pixel pass: its
# brightness, its own coverage (how a cut picture becomes a mask again), or
# its closeness to a keyed hue (a chroma key)
# (Key's peak measure is last, so a saved index keeps its source)
MATTE_FROM = ("luma", "alpha", "chroma", "peak")
MATTE_FEATHER = 32.0      # the most px a matte's feather blurs its mask by


@dataclass
class MatteState:
    """One matte node's values (`matte.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`, `graph.Frame.state`):
    `source` an index into `MATTE_FROM` (`matte.<n>.from`), `key` where a pixel starts
    to pass, `soft` the edge's width about it (0 hard), `invert`, `feather` a
    blur of the mask in px, and the keyed colour a chroma matte measures from
    (`hue` 0–1 round the wheel, `sat`). The defaults make a wired matte on a
    plain picture pass its bright half, hard-edged. A value, never a rebuild."""

    source: int = 0
    key: float = 0.5
    soft: float = 0.0
    invert: bool = False
    feather: float = 0.0
    hue: float = 1.0 / 3.0
    sat: float = 1.0
    ramp: int = 0                # an index into `KEY_RAMPS`, the key's


@dataclass
class SwitchState:
    """One switch node's pick (`switch.<n>.select`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.selects`,
    `graph.Frame.selects`): 0 off, k its input `in<k>`. A value, never a
    rebuild."""

    select: int = 0


# The id rule: a node of these kinds is `<kind>.<n>`, numbered from 1
# (`node_name`), each of its params `<node id>.<key>` over its state in
# `ViewState.nodes`, so which node a param is of is read off its id
# (`node_owner`). A keyed node's black is clear is stored under
# `<node id>.key` (`key_state_id`), its knobs `<node id>.key.<knob>`.
ID_RULE_KINDS = ("composite", "switch", "delay", "resize", "matte", "cut", "segment",
                 "handmask", "bodymask", "cloud", "shape", "pattern", "camera", "instances")
# the shape node, `shape.1`: a frame holds one (`patches.ONE_PER_FRAME`), and its
# params are `shape.1.<key>` (its form, look, spin, pose, fractal controls)
SHAPE = "shape.1"
# the faces pattern node, `pattern.1`: a frame holds one (`patches.ONE_PER_FRAME`),
# its params `pattern.1.<key>` over its `PatternState` in `ViewState.nodes`
PATTERN = "pattern.1"
# a keyed node's black is clear knobs, in the panel's order
KEY_KNOBS = ("level", "soft", "measure", "feather", "keep", "invert", "ramp")
_ID_RULE_PARAM = re.compile(rf"(?:{'|'.join(ID_RULE_KINDS)})\.[1-9][0-9]*(?=\.)")
# the wire ends that are no effect — `frame`, the pipeline end `fx`, the
# faces' `shape`, `pattern`, `switch` — so no effect file may
# take them. Also feedback's `delay`, `resize`, `echo` and `lookback` (an
# old frame's, which only the migration reads; `dream` is an effect file,
# its own name), `copy` (an old frame's, now an effect's slot), the source
# word `ground`, the composite, the mask nodes `matte` (`matte.<n>`), `cut` (`cut.<n>`)
# and `segment` (`segment.<n>`), the hand mask (`handmask.<n>`), the body
# mask (`bodymask.<n>`) and the instancing node (`instances.<n>`); and the
# kinds whose numbered names are their own (`hands.2`, `scene.2`, `output.1`,
# `channel.a`, the canvas, the old table's `ghost`, `history` and `media`),
# so `hands.1` is no effect node;
# and the canvas's other numbered nodes, no render node's (`lfo.1`, `env.2`,
# `mod.3`, `macro.1`, `group.1`)
GRAPH_WORDS = ("frame", "fx", "pattern", "shape", "switch", "delay", "resize", "echo",
               "lookback", "copy", "ground", "matte", "cut", "segment", "cloud", "handmask",
               "bodymask", "composite", "hands", "scene", "output", "channel", "camera",
               "canvas", "ghost", "history", "media", "lfo", "env", "mod", "macro", "group",
               "seq", "band", "key", "slot", "instances")
# A hands node is `hands.<n>` by the same rule, its params `<node id>.<key>`
# (`hands.1.style`) over its `ghost.GhostState` in the same store; its guide
# is `<node id>.guide`, the guide's params
# `hands.1.guide.<key>` over its `ghost.GuideState`. The tracker's own
# settings are `hands.<setting>` (`hands.smooth`, `hands.mirror`), never a
# number after the head, so none is read as a node's
HANDS_KIND = "hands"
_HANDS_PARAM = re.compile(r"hands\.[1-9][0-9]*(?=\.)")
_GUIDE_PARAM = re.compile(r"hands\.[1-9][0-9]*\.guide(?=\.)")
# A media channel is `channel.<c>`, a letter (`channel.a`), its params
# `<node id>.<key>` (`channel.a.rate`) over its `media.channels.Channel`. The
# letters are `media.channels.CHANNELS`, written out, as this module imports
# no media module (a test holds the two equal)
CHANNEL_KIND = "channel"
CHANNEL_LETTERS = "abcdefghijklmnopqrstuvwxyz"
_CHANNEL_PARAM = re.compile(rf"channel\.[{CHANNEL_LETTERS}](?=\.)")
# a channel's param before the rule, `media.<c>.<key>`
_OLD_CHANNEL_PARAM = re.compile(rf"media\.[{CHANNEL_LETTERS}]\.[a-z_]+")
# An effect node is `<file>.<n>` by the same rule, its kind its effect
# file's name (`acid.1`, `acid.2`), its params `<node id>.<key>` over its
# `EffectState` in the same store; an effect's slot past the first is
# `<node id>.slot.<k>` (`acid.1.slot.2`)
EFFECT_DIR = Path(__file__).parent / "shaders" / "fx"
_EFFECT_PARAM = re.compile(r"([a-z][a-z0-9_]*)\.([1-9][0-9]*)\.([a-z0-9_]*[a-z_][a-z0-9_]*)")
_OLD_EFFECT_KEY = re.compile(rf"[a-z][a-z0-9_]*(?:\.slot\.[1-9][0-9]*)?\.key\."
                             rf"(?:{'|'.join(KEY_KNOBS)})")
# the shape's params before the rule (`before_id_rule`)
_OLD_SHAPE_IDS = frozenset({
    "view.shape", "fx.face_map", "rot.reset_w", "camera.zoom", "camera.pan.x", "camera.pan.y",
    "camera.yaw", "camera.pitch", "camera.reset",
    *(f"view.{k}" for k in ("bright", "speed", "depth4", "points", "lines", "points_alpha",
                            "lines_alpha", "screen_strokes", "frac_detail", "frac_far",
                            "frac_near", "frac_dive", "frac_top", "frac_additive", "faces",
                            "faces_opacity", "three_d", "rotate")),
    *(f"{head}.{p}" for head in ("view.plane", "rot.rate", "rot.phase")
      for p in ("XY", "XZ", "YZ", "XW", "YW", "ZW"))})
# the faces pattern's params before the rule (`before_id_rule`; its inputs'
# `pattern.mod.<k>` is a bare id-rule kind's, as `delay.hz` is)
_OLD_PATTERN_IDS = frozenset({"view.pattern", "view.pattern_mix",
                              *(f"view.media_{k}" for k in ("alpha", "scale", "mode", "amp",
                                                            "rate"))})
# the copies' params before the instancing node (`before_id_rule`): a point
# cloud's own, `cloud.<n>.instances` and `cloud.<n>.inst_<key>`; the shape's
# were `view.instances` and `view.inst_<key>`, and no param is under the
# retired head `view.`
_OLD_CLOUD_COPIES = re.compile(r"cloud\.[1-9][0-9]*\.(?:instances|inst_[a-z]+)")
RETIRED_HEAD = "view"
# the scenes' eyes before the camera node (`before_id_rule`): the first
# scene's `eye.fov`, `eye.distance`, a later one's `eye.<n>.<key>`
_OLD_EYE_ID = re.compile(r"eye\.(?:fov|distance|[1-9][0-9]*\.(?:fov|distance|yaw|pitch))")
# a hand mask's camera choice by its old name (`tools/migration/handmaskids.py`)
_OLD_HANDMASK_EYE = re.compile(r"handmask\.[1-9][0-9]*\.eye")
# an output's picture mute before it was `output.<n>.picture`
_OLD_OUTPUT_SCENE = re.compile(r"output\.[1-9][0-9]*\.scene")
# a placed node's turn and a point cloud's place before its pose params
# (`world.POSE_KEYS`: `tools/migration/poseids.py`)
_OLD_POSE_ID = re.compile(r"(?:shape|cloud)\.[1-9][0-9]*\.(?:yaw|pitch)"
                          r"|cloud\.[1-9][0-9]*\.pan\.[xy]")
# effect files met beyond the shipped folder (`note_effect_files`: a test
# rig's own folder, a file added while the app runs)
_NOTED: set[str] = set()


@functools.cache
def _shipped_effects() -> frozenset[str]:
    try:
        return frozenset(p.stem for p in EFFECT_DIR.glob("*.glsl")
                         if not p.stem.startswith("_"))
    except OSError:
        return frozenset()


def note_effect_files(names) -> None:
    """Effect files `names` are effect kinds (`is_effect_kind`): what
    `fx.FxState.load` finds in its folder."""
    _NOTED.update(n for n in names if isinstance(n, str))


def is_effect_kind(head: object) -> bool:
    """Whether `head` names an effect file: one shipped in the effects
    folder or met by an `FxState` (`note_effect_files`)."""
    return isinstance(head, str) and head not in GRAPH_WORDS \
        and (head in _shipped_effects() or head in _NOTED)


def node_name(kind: str, n: int) -> str:
    """Node `n` of `kind`'s id by the id rule: `switch.1`, `cloud.3`, an
    effect's `acid.2`."""
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ValueError(f"{kind} instance {n!r}: a whole number from 1")
    return f"{kind}.{n}"


def key_state_id(node: str) -> str:
    """Where node `node`'s black is clear is stored and its knobs hang:
    `<node>.key` (`delay.1.key`, so its knobs are `delay.1.key.level` …)."""
    return f"{node}.key"


def before_id_rule(pid: object) -> bool:
    """Whether `pid` names a node's param by its id before the rule: a bare
    id-rule kind's (`delay.hz`, the first delay's then), an effect's under
    `fx.` (`fx.acid.mix`, `fx.acid.2.mix`), a keyed node's black is clear
    as `key.<node>.<knob>` or under a bare effect (`acid.key.level`). No
    param of this build has such an id; a stored one is the migration's to
    lift (`tools/migration/idrule.py`). So is a hands node's under `ghost`
    (`ghost.alpha`, `ghost.2.alpha`, the room's `ghost.mirror`), a
    channel's under `media` (`media.a.rate`), the shape's under `view`,
    `rot` and `camera` (`view.bright`, `rot.rate.XY`, `camera.zoom`,
    `fx.face_map`: `tools/migration/shapeids.py`) and the faces pattern's
    under `view` and a bare `pattern` (`view.pattern`, `view.media_alpha`,
    `pattern.mod.0`: `tools/migration/patternids.py`), a scene's eye's
    (`eye.fov`, `eye.2.yaw`: `tools/migration/cameraids.py`) and the
    copies' under `view` and on a point cloud (`view.instances`,
    `view.inst_amp`, `cloud.2.inst_rate`: `tools/migration/instanceids.py`)
    and a hand mask's camera choice as its `eye` (`handmask.1.eye`:
    `tools/migration/handmaskids.py`), and an output's picture mute as
    its `scene` (`output.1.scene`: `tools/migration/pictureids.py`), and
    a placed node's turn as its `yaw` and `pitch` and a point cloud's
    place as its `pan` (`shape.1.yaw`, `cloud.1.pan.x`:
    `tools/migration/poseids.py`). The head `view.` is retired: any id
    under it is an old one."""
    if not isinstance(pid, str):
        return False
    if pid in _OLD_SHAPE_IDS or pid in _OLD_PATTERN_IDS or _OLD_EYE_ID.fullmatch(pid):
        return True
    if pid.startswith(f"{RETIRED_HEAD}.") or _OLD_CLOUD_COPIES.fullmatch(pid):
        return True
    if _OLD_HANDMASK_EYE.fullmatch(pid) or _OLD_OUTPUT_SCENE.fullmatch(pid):
        return True
    if _OLD_POSE_ID.fullmatch(pid):
        return True
    head, dot, rest = pid.partition(".")
    if head == "ghost" and dot and rest:
        return True
    if _OLD_CHANNEL_PARAM.fullmatch(pid):
        return True
    if head in ID_RULE_KINDS and dot and rest and not rest.split(".", 1)[0].isdecimal():
        return True
    if head == "fx" and rest.count(".") >= 1:
        return True
    knob = pid.rpartition(".")[2]
    if head == "key" and pid.count(".") >= 2 and knob in KEY_KNOBS:
        return True
    return bool(_OLD_EFFECT_KEY.fullmatch(pid)) and is_effect_kind(head)


def effect_owner(pid: object) -> str | None:
    """The effect node whose own param `pid` is, read off its id:
    `acid.2.mix` → `acid.2`; None for any other id (an effect's black is
    clear knobs, `acid.2.key.level`, are `node_owner`'s)."""
    if not isinstance(pid, str):
        return None
    m = _EFFECT_PARAM.fullmatch(pid)
    if m is None or not is_effect_kind(m.group(1)):
        return None
    return f"{m.group(1)}.{m.group(2)}"


def node_owner(pid: object) -> str | None:
    """The node param `pid` is of, read off its id: an id-rule node's
    `<kind>.<n>.<key>` → `<kind>.<n>` (`delay.2.every` → `delay.2`, its
    black is clear `delay.2.key.level` too); any keyed node's
    `<node>.key.<knob>` → `<node>` (`acid.1.key.level` → `acid.1`); an
    effect's `<file>.<n>.<key>` → `<file>.<n>` (`acid.1.mix` → `acid.1`);
    a hands node's `hands.<n>.<key>` → `hands.<n>`, its guide's
    `hands.<n>.guide.<key>` → `hands.<n>.guide`; a channel's
    `channel.<c>.<key>` → `channel.<c>`; None for any other id (a tracker
    setting's `hands.smooth` among them)."""
    if not isinstance(pid, str):
        return None
    m = _ID_RULE_PARAM.match(pid)
    if m is not None:
        return m.group(0)
    head, _, knob = pid.rpartition(".")
    if knob in KEY_KNOBS and head.endswith(".key") and len(head) > 4:
        return head[:-4]                 # (a hands guide's keyed: `hands.2.guide`)
    m = _GUIDE_PARAM.match(pid) or _HANDS_PARAM.match(pid) or _CHANNEL_PARAM.match(pid)
    if m is not None:
        return m.group(0)
    return effect_owner(pid)


@dataclass
class CompositeState:
    """A composite node's values (`composite.<n>.under_alpha`,
    `.over_alpha`: `params.declare_nodes`), read once a frame by the renderer
    (`ViewState.nodes`, `graph.Frame.nodes`): how opaque its `under` picture
    lies over the ground, and how opaque its `over` is laid on. Values,
    never a rebuild."""

    under_alpha: float = 1.0
    over_alpha: float = 1.0


class EffectState(writes.ObservedDict):
    """An effect node's values by key (`<node id>.<key>`: `fx.declare`): its
    four own (`on`, `mix`, `speed`, `blend`) and one per annotated uniform
    of its file, stored in `ViewState.nodes` under the node's id and read
    once a frame by the renderer (`fx.FxState.values`). A value, never a
    rebuild.

    `base` reads the base of the param on a key (`fx.declare` sets it), for a
    Python half that must tell a setting from a performer's offset; `held` is that
    half's own, never saved (`mandel.Hold`), and so is `reach`, what it works out for
    the strip (`mandel.Reach`)."""

    base: Callable[[str], Any] | None = None
    held: Any = None
    reach: Any = None


def orbit_pose(distance: float = EYE_DISTANCE, yaw: float = 0.0, pitch: float = 0.0,
               target=(0.0, 0.0, 0.0)) -> Pose:
    """The pose an orbit gives a camera: `distance` from `target` (world
    units), `yaw` radians round the world's y (the camera to the right as it
    grows), then `pitch` radians up, looking at `target`, y up. Its
    orientation turns the camera's own frame (looking down its −z) into the
    world's; at 0, 0 it is the identity and the camera stands on +z of the
    target."""
    a, b = float(yaw), float(pitch)
    qy = np.array([0.0, math.sin(a / 2.0), 0.0, math.cos(a / 2.0)])
    qx = np.array([-math.sin(b / 2.0), 0.0, 0.0, math.cos(b / 2.0)])
    q = qmul(qy, qx)
    at = np.asarray(target, dtype=np.float64)[:3] + rot3(q) @ np.array([0.0, 0.0, float(distance)])
    return Pose(at, q, q)


@dataclass
class Orbit:
    """A camera's orbit: the strategy that places it `distance` world units
    from `target` (x, y, z, y up), `yaw` radians round the world's y and
    `pitch` radians up, looking at the target (`geometry.orbit_pose`). It
    holds no pose of its own: it writes its camera's (`CameraState.aim`)."""

    target: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    distance: float = EYE_DISTANCE
    yaw: float = 0.0
    pitch: float = 0.0

    def pose(self) -> Pose:
        """The camera pose this orbit gives."""
        return orbit_pose(self.distance, self.yaw, self.pitch, self.target)


# where a flying camera's sandbox is until its scene says (`CameraState.sandbox`):
# a sphere about the world's centre, world units
SANDBOX = flights.Sphere((0.0, 0.0, 0.0), 4.0)
# how fast a sandbox eases toward its goal, a second (`CameraState.fly_step`)
SANDBOX_RATE = 3.0
# the smallest sandbox a goal may set, world units
SANDBOX_LEAST = 1e-3
# how far out in a sandbox a seeded aircraft may start, of its radius: a camera
# farther from the goal's centre widens the sandbox it starts in to this
SEED_REACH = 0.95


def _finite_pose(position, q) -> bool:
    return bool(np.all(np.isfinite(position)) and np.all(np.isfinite(q))
                and float(np.linalg.norm(q)) > 1e-9)


def _eased(at: flights.Sphere, goal: flights.Sphere, a: float) -> flights.Sphere:
    """`a` (0…1) of the way from sphere `at` to `goal`: the centre in a
    line, the radius by its ratio."""
    c = np.asarray(at.centre, dtype=np.float64)
    c = c + (np.asarray(goal.centre, dtype=np.float64) - c) * a
    r = at.radius * (goal.radius / at.radius) ** a
    return flights.Sphere((float(c[0]), float(c[1]), float(c[2])), float(r))


@dataclass
class CameraState:
    """A camera node's state (`camera.<n>.*`: `params.NODE_PARAMS["camera"]`),
    stored in `ViewState.nodes` under its id and read once a frame by the
    scene it is wired into (`graph.Frame.camera_of`): a world object whose
    `pose` (a 3D `world.Pose`: where it stands and its orientation, looking
    down its own −z) is stored like any other's, and its projection, `fov`
    degrees across the shorter side of the picture. A fresh one is the
    default camera, on +z looking at the world origin (`orbit_pose`'s default).
    A value, never a rebuild.

    Two strategies write the pose. With `fly` off, its `orbit` does, on
    every write of an orbit param (`aim`). With `fly` on, an aircraft does
    (`flight`, a `flight.Flight`), stepped once a frame by `fly_step` under
    `controls` (a `flight.Controls`, the `camera.<n>.fly.*` params) inside
    `sandbox`, the sphere in the world it cannot leave; `aim` then writes
    nothing. The sandbox eases toward `sandbox_goal` (`aim_sandbox`: the
    host's fit of what the camera's scenes draw), and the aircraft, held in
    sandbox units, rides with it."""

    fov: float = EYE_FOV
    orbit: Orbit = field(default_factory=Orbit)
    pose: Pose = field(default_factory=orbit_pose)
    fly: bool = False
    controls: flights.Controls = field(default_factory=flights.Controls)
    flight: flights.Flight | None = None
    sandbox: flights.Sphere = SANDBOX
    sandbox_goal: flights.Sphere = SANDBOX
    # seeded and not yet stepped: a goal set now seeds it again, in the goal
    fresh: bool = False

    def aim(self) -> None:
        """Write the pose the orbit gives; nothing while the camera flies."""
        if self.flight is None:
            self.pose = self.orbit.pose()

    def fly_mode(self, on) -> None:
        """Flight on or off. On: an aircraft seeded where the camera stands
        and as it is turned (`seed`), so the picture does not jump. Off: the
        orbit's pose written back."""
        on = bool(on)
        self.fly = on
        if on and self.flight is None:
            self.seed()
        elif not on and self.flight is not None:
            self.flight = None
            self.fresh = False
            self.aim()

    def seed(self) -> None:
        """An aircraft at the camera's pose, in a sandbox about the goal's
        centre: the goal's, widened so the camera starts inside it
        (`SEED_REACH`); it eases to the goal as it flies."""
        at = np.asarray(self.pose.position, dtype=np.float64)[:3]
        q = np.asarray(self.pose.ql, dtype=np.float64)
        goal = self.sandbox_goal
        if not _finite_pose(at, q):
            at, q = np.asarray(goal.centre, dtype=np.float64), np.array([0.0, 0.0, 0.0, 1.0])
        reach = float(np.linalg.norm(at - np.asarray(goal.centre, dtype=np.float64)))
        self.sandbox = flights.Sphere(goal.centre, max(goal.radius, reach / SEED_REACH))
        flight = self.flight = flights.Flight.from_pose(self.sandbox, at, q)
        self.fresh = True
        self._land(flight)

    def aim_sandbox(self, sphere) -> bool:
        """Set where the sandbox goes (a `flight.Sphere`, world units). One
        whose centre or radius is no finite number, or smaller than
        `SANDBOX_LEAST`, is refused: False, and the goal stays. A goal set
        between a seed and the first step seeds the aircraft again in it."""
        try:
            c = tuple(float(v) for v in sphere.centre)
            r = float(sphere.radius)
        except (AttributeError, TypeError, ValueError):
            return False
        if len(c) != 3 or not all(math.isfinite(v) for v in (*c, r)) or r < SANDBOX_LEAST:
            return False
        self.sandbox_goal = flights.Sphere(c, r)
        if self.flight is not None and self.fresh:
            self.seed()
        return True

    def fly_step(self, dt: float) -> None:
        """One frame of flight: the sandbox eased toward its goal
        (`SANDBOX_RATE`), the aircraft stepped under `controls`, and the pose
        written from where it is. Nothing while the camera is not flying. A
        step that yields no finite pose keeps the last one and seeds the
        aircraft there again."""
        flight = self.flight
        if flight is None:
            return
        try:
            dt = float(dt)
        except (TypeError, ValueError):
            return
        if not math.isfinite(dt) or dt <= 0.0:
            return
        dt = min(dt, 0.1)
        self.fresh = False
        self.sandbox = _eased(self.sandbox, self.sandbox_goal, 1.0 - math.exp(-SANDBOX_RATE * dt))
        flight.step(self.controls, dt)
        if not self._land(flight):
            at = np.asarray(self.pose.position, dtype=np.float64)[:3]
            self.flight = flights.Flight.from_pose(self.sandbox, at, self.pose.ql)

    def _land(self, flight: flights.Flight) -> bool:
        """The pose from `flight`, if it is a finite one."""
        at, q = flight.pose(self.sandbox)
        if not _finite_pose(at, q):
            return False
        self.pose = Pose(at, q, q)
        return True


# the default camera: what a scene with no camera wired into it sees through,
# and what a consumer outside any scene sees through when the main output
# shows no scene (`render.Renderer.shown_camera`)
DEFAULT_CAMERA = CameraState()


def turn_of(yaw: float, pitch: float) -> np.ndarray:
    """The unit quaternion (x, y, z, w) of a turn `yaw` radians about y,
    then `pitch` about x, in the world's axes (`geometry._turn3`'s)."""
    qy = np.array([0.0, math.sin(yaw / 2.0), 0.0, math.cos(yaw / 2.0)])
    qx = np.array([math.sin(pitch / 2.0), 0.0, 0.0, math.cos(pitch / 2.0)])
    return qmul(qx, qy)


def orientation_of(yaw: float, pitch: float) -> list[float]:
    """The rotation vector (x, y, z) of the turn `yaw` about y, then `pitch`
    about x (`turn_of`), the short way round: a `Placed.orientation`. One
    angle alone is its axis's part exactly."""
    yaw, pitch = float(yaw), float(pitch)
    if abs(yaw) <= math.pi and abs(pitch) <= math.pi and not (yaw and pitch):
        return [pitch + 0.0, yaw + 0.0, 0.0]
    q = turn_of(yaw, pitch)
    r = qlog(q if q[3] >= 0.0 else -q)
    return [float(v) + 0.0 for v in r]


class Placed:
    """A geometry node's placement in the world, by its params' names, over
    its `pose` (a `world.Pose`: what the world places it by, `World.sync`;
    a 3D turn, qL = qR). The params read it as `zoom` (its scale), `pan`
    (its position's x and y, world units, y positive down: the pose's y
    negated), `depth` (its z, toward the default camera) and `orientation`
    (the rotation vector of its turn, radians, in the world's axes, y up:
    `world.POSE_KEYS`). The rotation vector last written is kept beside the
    quaternion it made (`turned`), so a value set reads back the same bits
    while the orientation is the one it wrote."""

    pose: Pose
    turned: tuple | None

    @property
    def zoom(self) -> float:
        """Its scale: the pose's."""
        return self.pose.scale

    @zoom.setter
    def zoom(self, v: float) -> None:
        pose = self.pose
        self.pose = Pose(pose.position, pose.ql, pose.qr, float(v))

    @property
    def pan(self) -> list[float]:
        """Its position on the plane through the origin, world units, y
        positive down: the pose's x and its y negated. A new list: write it
        whole (`pan = …`), never an item of it."""
        x, y = self.pose.position[:2]
        return [float(x), 0.0 - float(y)]

    @pan.setter
    def pan(self, v) -> None:
        pose = self.pose
        at = pose.position.copy()
        at[0], at[1] = float(v[0]), 0.0 - float(v[1])
        self.pose = Pose(at, pose.ql, pose.qr, pose.scale)

    @property
    def depth(self) -> float:
        """Its position's z, world units, toward the default camera."""
        return float(self.pose.position[2])

    @depth.setter
    def depth(self, v: float) -> None:
        pose = self.pose
        at = pose.position.copy()
        at[2] = float(v)
        self.pose = Pose(at, pose.ql, pose.qr, pose.scale)

    @property
    def orientation(self) -> list[float]:
        """Its turn as a rotation vector (x, y, z), radians, the short way
        round. A new list: write it whole."""
        t = getattr(self, "turned", None)
        if t is not None and len(t) == 2 and np.array_equal(t[1], self.pose.ql):
            return list(t[0])
        q = self.pose.ql
        r = qlog(q if q[3] >= 0.0 else -q)
        return [float(r[0]), float(r[1]), float(r[2])]

    @orientation.setter
    def orientation(self, v) -> None:
        r = tuple(float(x) for x in v)
        q = qexp(r)
        pose = self.pose
        self.pose = Pose(pose.position, q, q, pose.scale)
        self.turned = (r, self.pose.ql.copy())

    def turn(self) -> np.ndarray:
        """Its orientation as a 3×3 (column vectors), as the CPU turns its
        points after the 4D divide (`geometry.model_points`)."""
        return rot3(self.pose.ql)


@dataclass
class CloudState(Placed):
    """One point-cloud node's values (`cloud.<n>.*`:
    `params.declare_nodes`), read once a frame by the renderer
    (`ViewState.nodes`, `graph.Frame.state`). A shape with only vertices,
    placed as the shape is (`Placed`): its `pose`, read by the shape's
    names, `zoom` (its scale, `scale` too: `cloud.<n>.scale`, the cloud's
    units in the world's), `orientation`, `pan` and `depth`
    (`cloud.<n>.position.*`, world units, y down). Its look: `size` a point's radius in logical px,
    `bright`, `colors`. Its copies are an instancing node's
    (`InstancesState`). The defaults draw a cloud at the origin, 0.3 of
    its units a world unit, unturned."""

    size: float = 2.0            # a point's radius, logical px
    bright: float = 1.0          # × the point's colour
    colors: bool = True          # the cloud's own colours; off (or none): white
    # its placement: 0.3 of the cloud's units a world unit (a shape radius)
    pose: Pose = field(default_factory=lambda: Pose(scale=0.3))
    turned: tuple | None = field(default=None, repr=False)

    @property
    def scale(self) -> float:
        """The cloud's units → world units: its pose's scale (`zoom`)."""
        return self.zoom

    @scale.setter
    def scale(self, v: float) -> None:
        self.zoom = v

    @property
    def screen_strokes(self) -> bool:
        """A point's size is in px whatever its copy's scale (`_copies_of`'s pad)."""
        return True



@dataclass
class InstancesState:
    """An instancing node's values (`instances.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`, `graph.Frame.state`):
    the copies of the geometry wired into it (`graph.Instances`), placed
    about that geometry's pose (`field.field`, `Renderer._copies_of`).
    `count` copies (0 draws nothing), laid out by `layout` (an index into
    `field.NAMES`: 0 grid, 1 hex, a honeycomb spiral, 2 ring; 3–8 the 3D
    lattices, cubic, bcc, fcc, hcp, hex prism, diamond), `fit` fitted to the
    screen whole, `spacing` the neighbours' distance in cells, `perspective`
    a 3D lattice's own (0 flat … 1 deep), and moving by `motion` (0 still,
    1 circle, 2 wave, 3 ripple) `amplitude` of a cell at `rate` rad/s.
    `phase` is the motion's phase, `rate` integrated by the host
    (`ViewState.integrate`), so a step on the rate changes how fast the
    field moves and never where it is. `levels` above 1 nests the field in
    itself (`field.nested`): that many of it about its centre, each `ratio`
    the size of the one outside it, diving `dive` levels a second; `depth`
    is where the dive is, in levels, integrated like `phase` and wrapped at
    one level, where the picture repeats. `clock` is what moves both
    (`modspec.CLOCK_MODES`): free, at `rate` and `dive` a second; synced, the
    motion turns once a cycle of its source and the dive goes `dive` levels a
    cycle. A fresh one is one copy, still: the geometry as it is. A value,
    never a rebuild."""

    count: int = 1
    layout: int = 0
    fit: bool = False
    spacing: float = 1.0
    perspective: float = 0.5
    motion: int = 0
    amplitude: float = 0.25
    rate: float = 1.0
    phase: float = 0.0
    levels: int = 1
    ratio: float = 0.5
    dive: float = 0.0
    depth: float = 0.0
    clock: int = CLOCK_FREE
    division: int = DIVISION_DEFAULT
    lfo: int = 1
    # runtime: the synced source last read (its key, its cycles)
    lock: tuple | None = field(default=None, repr=False, compare=False)

    def integrate(self, dt: float, sources: tuple | None = None) -> None:
        """The frame's step of the motion's phase and the dive's depth.
        `sources`: the tempo clock and LFO bank a synced node reads
        (`ViewState.follow`). Synced, it takes the source's rate, not its
        place, so choosing a source never jumps the field; no source holds it
        still."""
        if self.clock == CLOCK_FREE or sources is None:
            self.lock = None
            turn, fall = dt * self.rate, dt * self.dive
        else:
            gone, self.lock = cycles_gone(self.lock, self.clock, self.division,
                                          self.lfo, sources)
            turn, fall = math.tau * gone, gone * self.dive
        self.phase = (self.phase + turn) % INST_PERIOD
        self.depth = (self.depth + fall) % 1.0


# one copy, still: what a geometry wired into no instancing node draws
ONE_COPY = InstancesState()


# Black is clear: what a keyed node measures a pixel's brightness
# by — the largest of r, g, b, or Rec. 709 luma — by index (`<node>.key.measure`)
KEY_MEASURES = ("peak", "luma")
# The key's ramp from clear to solid — smooth, or
# linear: at level 0, soft 1 on peak, a pixel's brightness *is* its coverage
# (the look-back's and the dream's rule)
KEY_RAMPS = ("smooth", "linear")


@dataclass
class KeyState:
    """One keyed node's black is clear (`<node>.key.*`:
    `params.declare_keys`), stored under `<node>.key` (`key_state_id`) and
    read once a frame by the renderer (`ViewState.nodes`, `graph.Frame.clear`): `measure` an index into `KEY_MEASURES`, `level` the
    brightness at or below which a pixel is clear, `soft` the ramp above it
    (to solid at level + soft; 0 a hard edge), `keep` keep colour
    (premultiplied colour untouched, alpha from the ramp), `feather` a blur
    of the ramp in px, `invert` white is clear instead. A value, never a
    rebuild: whether a node is keyed at all is its graph's (`"keys"`)."""

    measure: int = 0
    level: float = 0.02
    soft: float = 0.1
    keep: bool = True
    feather: float = 0.0
    invert: bool = False
    ramp: int = 0                # an index into `KEY_RAMPS`


@dataclass
class CutState:
    """One cut node's values (`cut.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`, `graph.Frame.state`):
    `invert` keeps the hole and cuts the rest; `amount` how far the cut goes,
    0–1 — the cut-away part is the picture × (1 − amount): 1 cuts it to
    nothing, 0.5 dims it by half, 0 leaves the picture whole. The defaults
    cut fully where the mask does not pass. A value, never a rebuild."""

    invert: bool = False
    amount: float = 1.0


HANDMASK_GROW = 64.0      # the most px a hand mask grows (or shrinks) its polygon by
HANDMASK_FEATHER = 32.0   # the most px a hand mask's soft edge spans


@dataclass
class HandMaskState:
    """One hand mask's values (`handmask.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`,
    `graph.Frame.state`): `grow` px the polygon is
    pushed out (negative: pulled in), `feather` the soft edge's width in px
    (0: a one-pixel anti-aliased edge), `invert`. The defaults pass the
    quadrilateral the thumbs and index fingers make, as the hands laid over
    a picture show them. The camera it sees them through is a wire into its `camera`
    (`graph.HandMaskNode`), no value. A value, never a rebuild."""

    grow: float = 0.0
    feather: float = 0.0
    invert: bool = False


# the body mask (`bodymask.<n>`): the four joints of a fitted body
# (`skeleton.JOINTS`' names) its quadrilateral is made of, by choice
BODYMASK_QUADS = (("hands and feet", ("l_wrist", "r_wrist", "r_ankle", "l_ankle")),
                  ("shoulders and hips", ("l_shoulder", "r_shoulder", "r_hip", "l_hip")),
                  ("hands and shoulders", ("l_wrist", "l_shoulder", "r_shoulder", "r_wrist")),
                  ("head, hands and feet", ("head", "l_wrist", "l_ankle", "r_ankle", "r_wrist")))
# (its words, the source `DeviceRegistry.body` is asked for): what a body mask follows. A
# device that finds no people (the 360) answers with its fitted skeleton for either.
BODYMASK_BODIES = (("the first person found", "people"), ("the fitted skeleton", "fit"))
BODYMASK_GROW = 64.0      # the most px a body mask grows (or shrinks) its polygon by
BODYMASK_FEATHER = 32.0   # the most px a body mask's soft edge spans


@dataclass
class BodyMaskState:
    """One body mask's values (`bodymask.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`,
    `graph.Frame.state`): `quad` an index into `BODYMASK_QUADS` (which
    joints the polygon is made of), `body` an index into `BODYMASK_BODIES`
    (whose body: the first person found, or the fitted skeleton), `grow` px the polygon is pushed out
    (negative: pulled in), `feather` the soft edge's width in px (0: a
    one-pixel anti-aliased edge), `invert`. A value, never a rebuild."""

    quad: int = 0
    body: int = 0
    grow: float = 0.0
    feather: float = 0.0
    invert: bool = False


# A segment's modes — a person model (the worker's), a
# background model (motion: GLSL on the frame thread), and any subject
# (declared, refused in words) — and the model's levels
SEGMENT_MODES = ("person", "motion", "subject")
SEGMENT_QUALITY = ("fast", "balanced", "accurate")
SEGMENT_FEATHER = 32.0    # the most px a segment's feather blurs its matte by
SEGMENT_LEARN = (0.1, 30.0)   # motion's learn: seconds for a still thing to fade in


@dataclass
class SegmentState:
    """One segment node's values (`segment.<n>.*`:
    `params.declare_nodes`), read once a frame by the renderer
    (`ViewState.nodes`, `graph.Frame.state`): `mode` an index into
    `SEGMENT_MODES`, `quality` into `SEGMENT_QUALITY` (the model's level),
    `feather` a blur of the matte in px, `smooth` 0–1 how much of the last
    matte each new one keeps (against flicker; 0 the model's matte as it
    is), `on` (off: the input whole on `fg`, nothing on `bg` and `mask`, the
    worker idle), and motion's `sense` (how far a pixel must differ from
    the background to be foreground, 0–1) and `learn` (seconds for a still
    thing to fade into the background). The defaults add nothing to the
    model's own matte. A value, never a rebuild."""

    mode: int = 0
    quality: int = 0
    feather: float = 0.0
    smooth: float = 0.0
    on: bool = True
    sense: float = 0.1
    learn: float = 3.0


@dataclass(eq=False)
class ShapeState(Placed, writes.Observed):
    """A shape node's state (`shape.<n>.*`: `params.NODE_PARAMS["shape"]`),
    stored in `ViewState.nodes` under its id and read once a frame by the
    renderer: which shape (`form`), its look, its spin, its placement (a
    `world.Pose`), its fractal controls and, inside a fractal, its dive.

    The placement is `pose`: its scale, its position (world units, y up)
    and its orientation (the pose's pair of quaternions, qL = qR: a 3D
    turn), what the world places its object by (`world.World.sync`). The
    params read it by their names (`Placed`): `zoom` (`<id>.scale`),
    `pan` and `depth` (`<id>.position.*`, y positive down) and
    `orientation` (`<id>.orientation.*`).

    The spin is its 4D orientation, a pair of unit quaternions (qL, qR)
    turned before the 4D divide, apart from the placement's 3D turn after
    it (a 3D turn keeps w, so the two make one 4D turn of the shape). While
    `playing`, `integrate` turns it each frame by the exponential of the
    plane rates' bivector (`speed` × `RATE` × `rate` on each plane in
    `planes`): one steady 4D rotation, in the shape's fixed axes. The 3D
    switch (`three_d`) leaves only XY, XZ and YZ to count, qL and qR then
    advancing alike, so w is held and the shape turns as a rigid 3D body.
    `spins` holds the integrated pair for each way the shape is drawn
    (`geometry.spin_keys`: a fraction of the turn and whether the part drawn
    is 3D): the whole turn `(1.0, False)`; a 3D shape's, which the W planes
    never turn; each layer of a compound shape's, turned at its fraction of
    the rates. `phases` are each plane's angle as the integrator moved it
    (unwrapped) and `offsets` what its phase param has written on top
    (`set_phase`): a phase reads their sum (`shape.<n>.phase.*`), and the
    drawn turn is the integrated pair after the offsets' turn, the planes
    turned one by one in a fixed order (`spin_of`), so offsets that go back
    leave the spin where it was."""

    form: int = 3
    speed: float = 0.30
    clock: int = CLOCK_FREE      # what turns the spin (`modspec.CLOCK_MODES`)
    division: int = DIVISION_DEFAULT
    lfo: int = 1
    # runtime: the synced source last read (its key, its cycles)
    lock: tuple | None = field(default=None, repr=False, compare=False)
    depth4: float = 2.6
    bright: float = 1.0
    points: bool = True
    lines: bool = True
    # the layers' opacities: 1 draws the layer as is, 0 draws the layer fully transparent; each multiplies the alpha
    # draw_shape already gives an edge or a point
    lines_alpha: float = 1.0
    points_alpha: float = 1.0
    # where the strokes' weight lives.
    # False (the default) — world space: the line width and the point
    # radius are × the shape's scale (`shape.1.scale`), so a stroke grows and shrinks with the shape
    # True — screen space: they keep their pixel weight
    # whatever the zoom
    screen_strokes: bool = False
    # a fractal's line order. True (the default; on a large scene it drew in
    # ~8 ms against ~21 ms sorted) — additive: its cells go to the GPU, one
    # instance each, and blend unsorted (fractal_gl.py). False — sorted: the
    # CPU makes the frame and the painter sorts it, as any shape. Not saved
    frac_additive: bool = True
    # how much detail a fractal shows (× its split
    # size's reciprocal: 2 splits a cell at half the size on screen), and how
    # far and how near its cells are drawn (octaves added to the fractal's own
    # reach, `Fractal.far` / `Fractal.near`). The look's own: saved, routable
    frac_detail: float = 1.0
    frac_far: float = 0.0
    frac_near: float = 0.0
    # a fractal's dive, in levels a second (× 1 / ratio each), signed:
    # a velocity on the zoom, integrated by `fractal.step`, so a route on it
    # dives without end and a negative one climbs back out to the whole shape.
    # The look's own: saved and routable (`shape.1.frac_dive`)
    frac_dive: float = 0.0
    faces: bool = False          # translucent face fills under the wireframe
    # the faces' opacity: 0 the faint see-through fill, 1 opaque — the
    # faces then write depth before the lines and points, which they hide
    faces_opacity: float = 0.0
    # how the faces show a picture wired into them: 0 per face (`fx.PER_FACE`),
    # 1 in screen space (`fx.SCREEN`)
    face_map: int = 0
    # how the pictures wired into the faces spread over them: 0 the first on
    # every face, 1 the first two on alternate faces, 2 every one in turn
    # (`nodespec.FACE_SPREADS`)
    face_inputs: int = 0
    # how each face's picture is turned (`paramspec.FACE_TURNS`): fixed to the face;
    # upright on screen every pose (`render.upright_uv`); or held while the
    # face is seen and turned toward the seen faces' while it is hidden
    # (`render.FaceTurns`), over `face_settle` seconds
    face_turn: int = 0
    face_settle: float = 0.15
    # the morph: on, a change of `form` carries the old shape's points to the
    # new one's over `morph_time` seconds (`shapeframe.Morph`); off, it snaps
    morph: bool = False
    morph_time: float = 0.4
    morph_mode: int = 1          # `paramspec.MORPH_MODES`: 1 vertices
    # runtime: the form the morph leaves (None: no morph under way), how long
    # it has run, seconds, and the form `integrate` last saw. Not saved
    morph_from: int | None = field(default=None, repr=False, compare=False)
    morph_age: float = field(default=0.0, repr=False, compare=False)
    morph_seen: int | None = field(default=None, repr=False, compare=False)
    # the vertices morph's particles while it runs (`morph.Swarm`), else None
    swarm: Swarm | None = field(default=None, repr=False, compare=False)
    # a path morph while it runs (`morphpath.Path`), else None, and how far
    # along it is, in seconds
    path: morphpath.Path | None = field(default=None, repr=False, compare=False)
    path_age: float = field(default=0.0, repr=False, compare=False)
    three_d: bool = False        # the 3D switch: only XY, XZ and YZ turn the spin
    playing: bool = True         # the spin's own play switch (`shape.1.rotate`)
    planes: list[bool] = field(default_factory=lambda: [False, False, True, True, False, False])
    # per-plane rate multipliers (`shape.1.rate.*`): 1.0 is the undriven
    # spin; an audio lane routed to them (routing.py) is what the reference
    # called PLANEDRIVE
    rate: list[float] = field(default_factory=lambda: [1.0] * 6)
    # each plane's angle as integrated, unwrapped, and as its phase param
    # has offset it (`phase`, `ang`)
    phases: list[float] = field(default_factory=lambda: [0.0] * 6)
    offsets: list[float] = field(default_factory=lambda: [0.0] * 6)
    # the spin's integrated orientation by the way it is drawn,
    # (fraction, 3D) → (qL, qR)
    spins: dict = field(default_factory=lambda: {WHOLE: _identity_pair()}, repr=False)
    # its placement in the world (`Placed`): scale about the world origin,
    # position in world units (the unit circumradius), orientation
    pose: Pose = field(default_factory=Pose)
    # (the rotation vector, the qL it made): the orientation last written
    turned: tuple | None = field(default=None, repr=False)
    # inside a self-similar shape, the space's own turn (3×3, the world's
    # axes), drawn after the orientation and before the 4D divide
    # (`fractal.turn`): what a crossing and the grip's flight turn, apart from
    # the orientation params a route may hold. The identity outside
    dive_turn: np.ndarray = field(default_factory=lambda: np.eye(3), repr=False,
                                  compare=False)
    # where the view is inside a self-similar shape (fractal.py): the host's
    # `fractal.step` re-roots zoom and pan through it each frame, so the zoom
    # never runs out. Empty for every other shape; not saved
    dive: Dive = field(default_factory=Dive)

    @classmethod
    def at(cls, zoom: float = 1.0, pan=(0.0, 0.0), yaw: float = 0.0, pitch: float = 0.0,
           ang=None, **fields) -> ShapeState:
        """A state with `fields`, placed by the params' names: scale `zoom`,
        position `pan` (y down), turned `yaw` about y, then `pitch` about x
        (`turn_of`), its spin at the plane angles `ang` (`ang`'s setter)."""
        out = cls(**fields)
        out.zoom, out.pan = zoom, pan
        if yaw or pitch:
            out.orientation = orientation_of(yaw, pitch)
        if ang is not None:
            out.ang = ang
        return out

    def placed(self, zoom: float, pan) -> ShapeState:
        """A copy of this state at scale `zoom` and position `pan` (the
        params' units), its turn, spin and look the same."""
        out = replace(self, pose=Pose(self.pose.position, self.pose.ql, self.pose.qr,
                                      self.pose.scale),
                      phases=list(self.phases), offsets=list(self.offsets),
                      spins=dict(self.spins))
        out.zoom, out.pan = zoom, pan
        return out

    # ---- the spin
    @property
    def ang(self) -> list[float]:
        """Each plane's phase (`phases`), as a list whose item written is a
        phase written (`set_phase`). Set whole: the spin set to those plane
        angles (`set_angles`)."""
        return _Phases(self, [self.phase(p) for p in range(6)])

    @ang.setter
    def ang(self, angles) -> None:
        self.set_angles(angles)

    def drawn_keys(self) -> tuple[tuple[float, bool], ...]:
        """The ways the shape's form is drawn (`geometry.spin_keys`), the whole
        turn first."""
        return (WHOLE, *(k for k in spin_keys(self.form) if k != WHOLE))

    def phase(self, p: int) -> float:
        """Plane `p`'s phase: its integrated angle and its written offset."""
        return self.phases[p] + self.offsets[p]

    def _turned(self, f: float, flat: bool) -> tuple[np.ndarray, np.ndarray]:
        """The integrated pair for (`f`, `flat`); one not kept yet is that
        fraction of the whole integrated turn (its 3D part, for a 3D part),
        kept from now on."""
        key = (float(f), bool(flat))
        spins = self.spins
        got = spins.get(key)
        if got is None:
            whole = spins.get(WHOLE) or _identity_pair()
            got = pair_power(three_part(whole) if flat else whole, f)
            spins[key] = got
        return got

    def spin_of(self, f: float = 1.0, flat: bool = False) -> tuple[np.ndarray, np.ndarray]:
        """The pair the part drawn at fraction `f` of the turn (3D: `flat`) is
        turned by: the integrated turn after the phase offsets' turn, the
        offsets turned plane by plane in `PLANES`' order at fraction `f` (a 3D
        part's W planes left out), so offsets set back read back the start
        whatever planes they were on."""
        off = _plane_pair([f * a for a in self.offsets], flat)
        return pair_turn(off, self._turned(f, flat))

    def spin_matrix(self, f: float = 1.0, flat: bool = False) -> np.ndarray:
        """`spin_of`'s pair as a 4×4 (column vectors)."""
        return pair_matrix(self.spin_of(f, flat))

    def _spin_rates(self, dt: float, sources: tuple | None) -> list[float]:
        """Each plane's turn this frame, radians. Free: dt × `speed` ×
        `RATE` × `rate`. Synced: the cycles the source went × a full turn ×
        `rate`, so every plane at rate 1 comes round once a cycle. It takes the
        source's rate, not its place: the spin stays where it is when a source
        is chosen, restarted or triggered. No source holds it still."""
        if self.clock == CLOCK_FREE or sources is None:
            self.lock = None
            turns = [dt * self.speed * RATE[p] for p in range(6)]
        else:
            gone, self.lock = cycles_gone(self.lock, self.clock, self.division,
                                          self.lfo, sources)
            turns = [math.tau * gone] * 6
        return [turns[p] * self.rate[p] if self.planes[p] else 0.0 for p in range(6)]

    def integrate(self, dt: float, sources: tuple | None = None) -> None:
        """The frame's spin, while `playing`: every integrated pair turned by
        the exponential of dt × the plane rates at its fraction (a 3D part's,
        and every part's under the 3D switch, by the 3D planes alone), each
        plane's phase moved by its own (`_spin_rates`). `sources`: the tempo
        clock and LFO bank a synced spin reads (`ViewState.follow`). The
        morph steps after it, whether or not the spin plays (`step_morph`),
        so a swarm chases the shape where this frame draws it."""
        self._spin(dt, sources)
        self.step_morph(dt)

    def _spin(self, dt: float, sources: tuple | None) -> None:
        if not self.playing:
            self.lock = None
            return
        rates = self._spin_rates(dt, sources)
        if self.three_d:
            rates[3:] = [0.0, 0.0, 0.0]
        if not any(rates):
            return
        for p in range(6):
            self.phases[p] += rates[p]
        for k in self.drawn_keys():
            self._turned(*k)
        a = np.asarray(rates, dtype=np.float64)
        for (f, flat), pair in list(self.spins.items()):
            b = a.copy()
            if flat:
                b[list(W_PLANES)] = 0.0
            if b.any():
                self.spins[(f, flat)] = pair_turn(pair, plane_turn(f * b))

    def step_morph(self, dt: float) -> None:
        """The morph's frame. A `form` other than the one last seen is a
        change of shape; it morphs while `morph` is on and neither shape is
        a fractal (a fractal is made for the frame and has no fixed points
        to carry). The first form seen is no change, so a node made or a
        patch loaded does not morph in.

        Vertices (`morph_mode` 1): the change retargets the node's swarm
        (`morph.Swarm`, made standing as the shape left if there is none),
        whose particles keep moving from wherever they are, so a change
        mid-morph bends the motion instead of restarting it; each frame
        they chase the shape as drawn, over a time constant of a fifth of
        `morph_time` (99 % of the way by then), and the swarm is let go once it stands as the shape.

        Optimal: the vertices morph, its particles paired with the new rows
        for the least travel in all (`morph.least_travel`).

        Wythoff, compatible, progressive (`paramspec.PATH_MORPHS`): the change
        builds the pair's path (`morphpath.build`), which runs `morph_time` ×
        its `span`; a change mid-path starts the next from the shape it was
        heading to; a pair the path cannot join morphs as vertices.

        Points (0): the change starts a morph from the shape left that ages
        by `dt` and ends at `morph_time`; a change mid-morph starts afresh
        from the shape it was heading to."""
        seen, self.morph_seen = self.morph_seen, self.form
        left = seen if seen is not None and seen != self.form else None
        if not self.morph or fractal.spec_of(self.form) is not None or (
                left is not None and fractal.spec_of(left) is not None):
            self.morph_from, self.swarm, self.path = None, None, None
            return
        if self.morph_mode in PATH_MORPHS:
            self.morph_from = None
            if left is not None:
                # a change mid-path starts the next from the shape it was heading to
                # DEBT: morph-paths-prototype
                start = self.path.end if self.path is not None else left
                self.path, self.path_age = morphpath.build(self.morph_mode, start, self.form), 0.0
                if self.path is not None:
                    self.swarm = None
            if self.path is not None:
                self.path_age += dt
                if self.path_age >= self.morph_time * self.path.span:
                    self.path = None
                return
            self._step_swarm(dt, left, least_travel if self.morph_mode == OPTIMAL_MORPH else None)
            return
        self.path = None
        if self.morph_mode in (VERTICES_MORPH, OPTIMAL_MORPH):
            self.morph_from = None
            self._step_swarm(dt, left, least_travel if self.morph_mode == OPTIMAL_MORPH else None)
            return
        self.swarm = None
        if left is not None:
            self.morph_from, self.morph_age = left, 0.0
            return
        if self.morph_from is None:
            return
        self.morph_age += dt
        if self.morph_age >= self.morph_time:
            self.morph_from = None

    def _step_swarm(self, dt: float, left: int | None, pair) -> None:
        """The swarm's frame: on a change from `left`, retarget it (made
        standing as `left` if there is none), its particles paired with the
        new rows by `pair` (`morph.Swarm.retarget`); then a chase step, and
        the swarm let go once it stands as the shape."""
        if left is not None:
            if self.swarm is None:
                self.swarm = Swarm.at_rest(left, *self._posed(left))
            self.swarm.retarget(self.form, *self._posed(self.form),
                                geom(self.swarm.form)["E"], pair)
        if self.swarm is not None:
            P, w4, pd = self._posed(self.form)
            self.swarm.step(dt, P, w4, pd, self.morph_time / 5.0)
            if self.swarm.settled(P):
                self.swarm = None

    def morph_path_u(self) -> float | None:
        """How far the path morph under way has run, 0 to 1, or None."""
        if self.path is None:
            return None
        return min(1.0, self.path_age / max(self.morph_time * self.path.span, 1e-9))

    def _posed(self, i: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Shape `i` as this node draws it now: (P, w4, pd) at its spin, turn
        and 4D depth (`geometry.shape_model`)."""
        return shape_model(i, self.spin_matrix, self.turn(), d4=self.depth4)

    def settle_morph(self) -> None:
        """No morph under way, and the form as it is now the one seen, so
        the next frame starts none, no swarm: what a patch load does to each
        shape."""
        self.morph_from, self.morph_seen, self.swarm, self.path = None, self.form, None, None

    def morph_progress(self) -> float | None:
        """How far the points morph under way has run, 0 to 1, or None
        while there is none."""
        if self.morph_from is None:
            return None
        return min(self.morph_age / max(self.morph_time, 1e-6), 1.0)

    def set_phase(self, p: int, v: float) -> None:
        """Plane `p`'s phase to `v`: its offset moved by the difference (the
        short way: a phase reads folded to one turn), which turns the spin
        on that plane (`spin_of`). A W plane under the 3D switch turns
        nothing: the switch holds w, so the difference goes to the plane's
        integrated angle alone.

        Only the short difference turns anything, so a write that wraps from
        +π to −π moves no part drawn at a fraction of the turn. Where the
        fold would read the other end of the circle (−π written, π seen), the
        whole turn between them goes to the integrated angle, which is read
        and never drawn: −π written reads −π."""
        d = math.remainder(float(v) - self.phase(p), 2.0 * math.pi)
        seen = math.remainder(self.phase(p) + d, 2.0 * math.pi)
        if self.three_d and p in W_PLANES:
            self.phases[p] += d
        else:
            self.offsets[p] += d
        if abs(seen - float(v)) > math.pi:
            self.phases[p] += float(v) - seen

    def set_angles(self, angles) -> None:
        """The spin set to six plane angles: the integrated turn the identity
        and the offsets the angles, so the whole turn is `geometry.rot_matrix`
        of them and each part its fraction of them."""
        self.phases = [0.0] * 6
        self.offsets = [float(x) for x in angles]
        self.spins = {WHOLE: _identity_pair()}

    def set_spin(self, ql, qr, layers=()) -> None:
        """The spin set as a loadable patch saved it (`saved_spin`): the pair
        (qL, qR) the shape is drawn at and, a compound shape, each layer's
        own (`layers`: (fraction, 3D, qL, qR)); a 3D pair every 3D part's
        too, any other part its fraction of the whole; no offsets, the
        phases read off the whole turn."""
        pair = (np.asarray(ql, dtype=np.float64).copy(), np.asarray(qr, dtype=np.float64).copy())
        self.spins = {(1.0, bool(is_3d(self.form))): pair}
        if is_3d(self.form):
            self.spins[WHOLE] = pair
        for f, flat, lq, rq in layers:
            self.spins[(float(f), bool(flat))] = (np.asarray(lq, dtype=np.float64).copy(),
                                                   np.asarray(rq, dtype=np.float64).copy())
        self.offsets = [0.0] * 6
        self.phases = pose_angles(pair_matrix(pair))

    def saved_spin(self) -> tuple[np.ndarray, np.ndarray]:
        """The pair a loadable patch saves: the turn the shape is drawn at
        (a 3D shape's, its W planes left out), which `set_spin` takes back."""
        return self.spin_of(1.0, is_3d(self.form))

    def saved_layers(self) -> list[tuple[float, bool, np.ndarray, np.ndarray]]:
        """A compound shape's layers' pairs as a loadable patch saves them
        beside `saved_spin`, (fraction, 3D, qL, qR) each: every way it is
        drawn but the whole turn's. Empty for any other shape."""
        main = (1.0, bool(is_3d(self.form)))
        return [(f, flat, *self.spin_of(f, flat)) for f, flat in spin_keys(self.form)
                if (f, flat) != main] if SHAPES[self.form].layers else []

    def reset_w(self) -> None:
        """The 4D spin back to its origin: every integrated pair its 3D part
        (`world.three_part`), the W planes' phases and offsets 0."""
        for k, pair in list(self.spins.items()):
            self.spins[k] = three_part(pair)
        for p in W_PLANES:
            self.phases[p] = 0.0
            self.offsets[p] = 0.0

    def take_spin(self, other: ShapeState) -> None:
        """This spin made `other`'s, a copy."""
        self.phases = list(other.phases)
        self.offsets = list(other.offsets)
        self.spins = {k: (v[0].copy(), v[1].copy()) for k, v in other.spins.items()}

    def reroot(self, reg=None, off=None, dt: float = 0.0, eye=None,
               sid: str | None = None) -> None:
        """A self-similar shape's view, re-rooted once the zoom has gone a
        level in or out (`fractal.step`): the same picture, at a zoom that
        never runs out, zoomed and turned about the middle of the screen.
        Once a frame, after `integrate`; `reg` takes the move
        onto the placement params' bases; `off`, the offset drawn after the
        shape (`shapeframe.drawn_offset`), read for the cell under the eye;
        `dt`, the frame's seconds, for the dive rate (`frac_dive`); `eye`,
        the `CameraState` it is seen through (the camera of the scene the
        main output shows, `render.Renderer.shown_camera`); `sid`, its node
        id, whose params `reg` moves. Nothing for any other shape."""
        fractal.step(self, reg, off, dt, eye, sid)


WHOLE = (1.0, False)          # the whole turn's key in `ShapeState.spins`


def _identity_pair() -> tuple[np.ndarray, np.ndarray]:
    return np.array([0.0, 0.0, 0.0, 1.0]), np.array([0.0, 0.0, 0.0, 1.0])


def _plane_pair(angles, flat: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """The turn of plane angles `angles`, the planes one by one in
    `PLANES`' order (`geometry.rot_matrix` of them); `flat`, the W planes
    left out."""
    pair = _identity_pair()
    for p, a in enumerate(angles):
        if a and not (flat and p in W_PLANES):
            one = [0.0] * 6
            one[p] = a
            pair = pair_turn(pair, plane_turn(one))
    return pair


class _Phases(list):
    """A shape's phases as a list (`ShapeState.ang`): an item written is a
    phase written (`ShapeState.set_phase`)."""

    def __init__(self, state: ShapeState, phases) -> None:
        super().__init__(phases)
        self._state = state

    def __setitem__(self, p, v) -> None:
        super().__setitem__(p, v)
        self._state.set_phase(p, v)


def shape_of(view, name: str = SHAPE) -> ShapeState:
    """Shape node `name`'s state in `view`'s store (`ViewState.nodes`)."""
    return view.nodes[name]


@dataclass
class PatternState:
    """A faces pattern node's values (`pattern.<n>.*`: `params.declare_nodes`),
    read once a frame by the renderer (`ViewState.nodes`, `pattern_of`):
    `mode` the pattern (an index into `patterns.MODES`, 0 the flat fill), `mix`
    the flat ↔ pattern blend, `mod` the eight pattern inputs
    (`pattern.<n>.mod.<k>`, 1.0 the un-driven look), and the media layer over
    the pattern — the picture wired into `pattern.<n>.media` — at `media_alpha`,
    `media_scale` wide (face-UV units: the face spans 1.0), moving on the
    path `media_path` (0 still, 1 circle, 2 figure-8, 3 sway:
    `params.MEDIA_PATHS`) `media_amp` from the face centre at `media_rate`
    rad/s. `media_phase` is the path's phase, `media_rate` integrated by the
    host (`ViewState.integrate`): no param, never saved. A value, never a
    rebuild."""

    mode: int = 0
    mix: float = 1.0
    clock: int = CLOCK_FREE      # what moves the pattern (`modspec.CLOCK_MODES`)
    division: int = DIVISION_DEFAULT
    lfo: int = 1
    media_alpha: float = 1.0
    media_scale: float = 0.9
    media_path: int = 0
    media_amp: float = 0.15
    media_rate: float = 1.0
    media_phase: float = 0.0
    mod: list[float] = field(default_factory=lambda: [1.0] * N_MOD)


def pattern_of(view, name: str | None = PATTERN) -> PatternState:
    """Pattern node `name`'s state in `view`'s store (`ViewState.nodes`); a
    fresh one — the un-driven pattern, its layer at its defaults — while
    the graph holds no such node (`name` None: no pattern at all)."""
    got = getattr(view, "nodes", {}).get(name) if name is not None else None
    return got if got is not None else PatternState()


@dataclass
class ViewState(writes.Observed):
    """The deck's live look: the node store (`nodes`: each shape node's
    `ShapeState` under its id, `shape.1` always there, each faces pattern's
    `PatternState`, each camera's `CameraState`, each instancing node's
    `InstancesState`, and every other node's) — what the renderer reads."""

    # each node's state by the id its params hang under (the shape's
    # `shape.1`, its `ShapeState`; `switch.1`, a keyed node's `<node>.key`,
    # an effect node's `acid.1`, a hands node's `hands.1`, its
    # `ghost.GhostState`), declared with the registry (the shape's:
    # `params.build_patch`) or from the loadable patch's graph
    # (`params.declare_nodes`, `params.declare_keys`, the effects'
    # `fx.FxState.hold`) and read once a frame by the renderer
    # (`graph.Frame.nodes`, an effect's through `fx.FxState.values`)
    nodes: dict[str, Any] = field(default_factory=lambda: {SHAPE: ShapeState()})

    # (the tempo clock, the LFO bank) a synced shape, pattern or instancing node reads: the
    # deck's, no part of the look
    sources: tuple | None = field(default=None, repr=False, compare=False)

    def follow(self, tempo, lfos) -> None:
        """Give the synced clocks their sources. Without them all run free."""
        self.sources = (tempo, lfos)

    def seed_phases(self, t: float) -> None:
        """Set each instancing node's and the media path's phases as if their
        rates had always been what they are now, `t` seconds in: what
        t × rate gives, the clock the host's integration replaces —
        `Renderer._pattern_clock`'s first call. For a pinned clock (the
        golden harness, the shot tools): seeded at t, then `integrate(dt)`
        each frame, the phase is (t + k·dt) · rate at a constant rate."""
        for c in self.nodes.values():
            if isinstance(c, InstancesState):    # each instancing node's motion
                c.phase = (t * c.rate) % INST_PERIOD
                c.depth = (t * c.dive) % 1.0
            elif isinstance(c, PatternState):  # the pattern's media path
                c.media_phase = (t * c.media_rate) % MEDIA_PERIOD

    def selects(self) -> dict[str, int]:
        """Each switch's pick, switch id → 0 off, 1–8 its input: what the
        renderer reads once a frame (`graph.Frame.selects`)."""
        return {sid: int(st.select) for sid, st in self.nodes.items()
                if isinstance(st, SwitchState)}

    def integrate(self, dt: float) -> None:
        """Each frame's phases: every node's that moves on its own — the
        shapes' spins (`ShapeState.integrate`), each instancing node's motion,
        each faces pattern's media path, each flying camera's aircraft
        (`CameraState.fly_step`).

        The copies' motion and the media path are integrated
        here and not as t × rate in the draw — a step on a rate changes the
        slope of the phase, never its value. Each is wrapped at a period of
        every use (`INST_PERIOD`, `MEDIA_PERIOD`) so it never grows. They run
        whether or not the shape's spin is playing, as the wall clock they
        replace did."""
        for c in getattr(self, "nodes", {}).values():
            if isinstance(c, InstancesState):        # each instancing node's motion
                c.integrate(dt, self.sources)
            elif isinstance(c, PatternState):        # the pattern's media path
                c.media_phase = (c.media_phase + dt * c.media_rate) % MEDIA_PERIOD
            elif isinstance(c, ShapeState):
                c.integrate(dt, self.sources)
            elif isinstance(c, CameraState):         # a flying camera's aircraft
                c.fly_step(dt)
