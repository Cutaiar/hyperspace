"""The parameter registry — one address space for everything the surface can set.

Every control the panel draws, every hotkey, every gamepad button and every
MIDI binding resolves to a Param here, by a stable string id
(``shape.1.bright``, ``band.2.atk``, ``preset.load.0``). The registry is the
core's own contract: an adapter addresses a control by the same id the UI
does, so nothing here may import from an adapter — midi.py depends on this
module, never the other way round.

Five kinds, one normalized interface:

  CONTINUOUS  value in a range; exposes norm ∈ [0, 1] both ways. Tapered
              params (tapers.Taper) quantize to the taper's integer throw so
              a fader position and a MIDI value agree on what the value is;
              untapered ones get a plain (or log) range.
  ENUM        an index into a list of choice names.
  TOGGLE      a bool.
  TRIGGER     an action; fire() and nothing else.
  TEXT        a string (a file path). Loadable patches save it; every numeric
              surface ignores it — no norm, no step, no modulation.

``step(n)`` moves any non-trigger param by n detents — taper positions, a
hundredth of an untapered range, one choice, or a flip — which is what
keys, d-pads and relative encoders all want.

Values are read live through getters, never cached, so a param stays true
after a hot reload or after an analyzer's trackers are made afresh at its
source's rate (getters go through ``Listener.chain``, not a captured analyzer).

Two flags say what a param is *for*: ``persist`` (it belongs in a
snapshot — a loadable patch's values when its group is performance, the meta
controller's values when it is meta controller, `part_of`; off for transient UI state,
transport and triggers) and ``modulatable``
(a continuous source such as an audio lane may drive it — off for things
like which screen the output is on). An ``alias`` (band.sel.*, band.ctl.*) is neither.

Modulation — the one control concept every source shares — lives here.
Sources (an audio band, an LFO, a hand axis, a MIDI lane) never touch a
param directly: each adapter hands its lane values to ``router.feed`` and
``Router.modulate`` (routing.py) is the one caller of ``modulate(u)``, once
per frame per live row, with an offset in the param's normalized space.
Once per frame ``Registry.apply()`` then writes
``effective = base + Σ offsets`` into the live object. The *base* is what
the user set and what loadable patches save; the object holds the effective value
the renderer reads. Base is adopted from the object the first time a
param is modulated; the param-level setters (set / set_norm / step…)
write the base while it is modulated; a direct write to the object by
other code shifts the base by the same delta (so the rotation integrator
keeps turning a phase while a lane adds a phase offset on top); and when
the last source lets go the base is written back. Continuous params are
mapped as floats — no detents — so a lane never zippers; enum and toggle
targets move with hysteresis so a noisy lane cannot flap them; a trigger
fires on a rising edge.

The base chase is the one way a performer reaches a base: while
`Registry.base_chase` is on, each landing also writes into the param's base
what the **played** rows are adding to it: the rows a person plays (a pad, a
hand), which the Router marks as it calls (`modulate(played=True)`). A
modulator's offset (an LFO, an envelope, a band) is never committed: it goes
on riding the new base. `_trim` is the ledger that keeps a commit from
counting twice: how much of the played pushes' offset the base already holds.
That offset rides on top less the trim, and once the verb is let go the trim
only falls, with the played offset on its way home (`_came_home`), so the
look stays where the performer left it. A played source flickering out leaves
it, since the offset coming back is the one the base holds. A base replaced
replaces it too: a load's holds no commit, and an undo's holds what it held
then (`Registry.restore`). The table is not touched: a route's depth is the
depth it was.
"""

from __future__ import annotations

import json
import math
import re
import warnings
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from . import fractal, groupwords, patterns, tapers, undo, writes
from . import ghost as ghosts
from .bands import CEIL, NORMS, SHAPERS
from .bandshape import CURVES, F_HI, F_LO, Q_HI, Q_LO
from .fx import FACE_MAPS, FxState
from .fx import declare as declare_fx
from .geometry import EYE_DISTANCE, EYE_FOV, SHAPES
from .lfo import declare_clock
from .media import channels as media_channels
from .media.transport import LOOPS as MEDIA_LOOPS
from .modspec import CLOCK_FREE
from .nodespec import FACE_SPREADS, INSTANCES_KEYS
from .paramspec import (
    FACE_TURNS,
    GUIDE_KIND,
    KEY_GROUP,
    MORPH_MODES,
    PAN_FLIP,
    PLANE_NAMES,
    RAW_STEPS,
    Kind,
    Widget,
)
from .tapers import Taper
from .tapers import clamp as _clamp
from .view import (
    BODYMASK_BODIES,
    BODYMASK_FEATHER,
    BODYMASK_GROW,
    BODYMASK_QUADS,
    CAMERA_KIND,
    DELAY_DEPTH,
    DELAY_EVERY,
    DELAY_FRAMES_MAX,
    DELAY_HZ,
    HANDMASK_FEATHER,
    HANDMASK_GROW,
    HANDS_KIND,
    INST_PERIOD,
    INSTANCES_KIND,
    KEY_KNOBS,
    KEY_MEASURES,
    KEY_RAMPS,
    LEVELS_MOST,
    MATTE_FEATHER,
    MATTE_FROM,
    N_MOD,
    PATTERN_KIND,
    RATIO_LEAST,
    RATIO_MOST,
    RESIZE_ASPECTS,
    RESIZE_FILTERS,
    RESIZE_FITS,
    RESIZE_SIDES,
    SEGMENT_FEATHER,
    SEGMENT_LEARN,
    SEGMENT_MODES,
    SEGMENT_QUALITY,
    SHAPE,
    SHAPE_KIND,
    BodyMaskState,
    CameraState,
    CloudState,
    CompositeState,
    CutState,
    DelayState,
    HandMaskState,
    InstancesState,
    KeyState,
    MatteState,
    PatternState,
    ResizeState,
    SegmentState,
    ShapeState,
    SwitchState,
    effect_owner,
    key_state_id,
    node_owner,
)

PATTERNS = patterns.NAMES   # the face patterns, in patterns.glsl's mode order
# field.py's layouts, in its order: three flat, then the six 3D lattices
INST_LAYOUT = ["grid", "hex", "ring", "cubic", "bcc", "fcc", "hcp", "hex prism", "diamond"]
INST_MOTION = ["still", "circle", "wave", "ripple"]
MEDIA_PATHS = ["STILL", "CIRCLE", "FIG-8", "SWAY"]   # the faces' media path (pattern.1.media_path)
PLANES = PLANE_NAMES   # the rotation planes' names, in geometry.PLANES's order

N_MACROS = 8     # macro.1–8: knobs that act through their subscribers and may be owned
# the bank slots a function key reaches (F1–F8): each has a `preset.load.k`
# and a `preset.save.k` trigger. The bank itself is longer (library.SLOTS);
# `library.F_KEYS` and `routing.F_KEYS` are this number
F_KEYS = 8
# the patch / meta controller split, by group, declared
# once. Performance is what a loadable patch (loadable.py) holds and
# replaces: the look, its LFOs and its macros. The meta controller is everything and the
# room (the clock, the hands' feel, the analyzer and its source, the
# output, the UI, the desk's own feel: `desk.slew`, routing.register_desk),
# which a loadable patch never moves, so a tapped BPM or the band
# scene survives a loadable patch load. Every persisted param is in exactly one
# (tests/registry/test_flags_and_layers.py walks the full registry); a group in neither
# (`preset`, the bank) has no persisted params, and `shape.1.phase.*` is `persist=False`.
# `mod`: the modifier nodes' params, `mod.<n>.<p>` — the
# loadable patch's, declared while it holds the modifier (routing.declare_modifiers)
# `env` and `seq`: the envelopes' knobs and the sequencer's
# pattern are the look's, like the LFOs' (the pattern is the
# loadable patch's, `seq.run` and the playhead are not persisted at all)
# `switch`, `composite`, `delay`, `resize`, `matte`, `cut`, `handmask`,
# `bodymask`, `segment`, `cloud` and `key`: each node's own params
# (`<node id>.<key>`; a keyed node's black is clear `<node id>.key.<knob>`),
# the loadable patch's, declared while its graph holds the node
# (`declare_nodes`, `NODE_PARAMS`); `fx`: each effect node's, `<node id>.<key>`
# (`acid.1.mix`), likewise (`fx.declare`), and `shape.1.face_map`, the shape's;
# `hands.node`: each hands node's look, `<node id>.<key>` (`hands.1.style`),
# likewise (`declare_nodes`); `channel`: each media channel's,
# `channel.<c>.<key>` (`channel.a.rate`), while the patch has the channel
# (`declare_channels`)
# `camera`: each camera node's (`camera.<n>.*`: its field of view and the
# orbit that places it), the loadable patch's, declared while its graph
# holds the node (`declare_nodes`); `instances` likewise, each instancing
# node's (`instances.<n>.*`: the copies of the geometry wired into it).
# `view`, `rot` and `transform`: the shape node's (`shape.1.*`: its look, its
# spin, its pose and scale in the world), the sections that show them
# the hands nodes' look and the point clouds' are the look's — a loadable
# patch carries them, a load lands them; the mirror the hands follow is
# the tracker's room setting (`hands.mirror`, group `hands`: a real mirror
# in front of the performer's hands)
# `pad`: how each stick reads as a dial, petal or blend
# (`pad.dial.left` / `.right`, `declare_dial`): the loadable patch's, since a reading
# changes what its own `axis:L.*` / `axis:R.*` routes do. The pad's feel (`desk.pad.*`)
# is about the hardware, and stays the meta controller's
PATCH_GROUPS = ("view", "rot", "transform", "camera", "instances", "pattern", "fx", "channel",
                      "composite", "switch", "resize", "matte", "cut", "segment", "key", "delay",
                      "hands.node", "guide",
                      "cloud", "lfo", "env", "seq", "macro", "macro.range", "pad", "grip", "handmask", "bodymask", "mod",
                      "light")
# `grip` (the hand rig): a patch's own, each deck's. The on-air deck's acts on the one world
# `world`: `world.reset`, over the one `world.World` both decks draw from
SHARED_META_GROUPS = ("tempo", "hands", "band", "audio", "output",
                  "overlay", "ui", "desk", "playlist", "world", "analyzer", "rig")

# the shared meta params whose group is not their id's first segment
# (`edit.undo`, `app.restart`: group `ui`; `seq.page`: group `desk`;
# `record.on`: group `output`). The app's verbs and the desk's page latch: no
# part of a look. Asked first by `part_of_id`,
# so a table with no registry (`routing.meta_refusal`) and `part_of` cannot
# disagree (tests/registry/test_flags_and_layers.py walks the registry)
SHARED_META_IDS = ("app.restart", "edit.undo", "edit.redo", "seq.page", "seq.select", "seq.cols",
                   "record.on")
# the spin's phases — where each plane is in its turn. The spin's orientation
# they turn is saved by every loadable patch in the shape's state (its
# `spin`, loadable.SPIN_KEY, beside `values`) and set by its load. The params
# stay `persist=False`: the turn moves every frame, so it is no base, no undo
# step and no dirty dot
POSE_IDS = tuple(f"{SHAPE}.phase.{name}" for name in PLANE_NAMES)
# the meta controller's params that are one per `Deck`. They
# close over one deck (`preset.*` its `DeckMetaState`, `deck.chase` its registry's
# `chasing`, `totem.*` and `poi.*` their `on_reg`), so they cannot be a shared meta param,
# which `Registry.add` makes one object on every deck. They count as the meta controller's
# for `routing.meta_refusal` and the one-layer test, and stay each deck's own object.
# None persists, so no file holds one and none is in a snapshot
PER_DECK_META_GROUPS = ("preset", "deck", "totem", "poi")
PER_DECK_META = "per_deck_meta"
PARTS = {"patch": PATCH_GROUPS, "shared_meta": SHARED_META_GROUPS,
         PER_DECK_META: PER_DECK_META_GROUPS}
# the two layers, and no others: these parts are the meta controller's, and "patch" is the patch's. A param
# is in exactly one (tests/registry/test_flags_and_layers.py, over the app's whole registry)
META_PARTS = ("shared_meta", PER_DECK_META)

# the reference's fader → rotation-rate factor (its PLANEDRIVE was
# dir · out · DRIVE · gain). It lives here, not in the chain, because it is
# a routing constant: the rate range below and the legacy6 routes
# (routing.ROT_DEPTH) both derive from it, and routing.py imports params.
DRIVE = 3.2
# shape.1.rate.* spans the largest drive the reference ever put on a plane — a
# lane at the CEIL asymptote through DRIVE at the drive fader's 8× — so the
# legacy6 routes (routing.py) land today's rate without clamping. Wide for
# a slider (RAW_STEPS detents of 1.33×).
ROT_RATE_MAX = CEIL * DRIVE * tapers.T_DRIVE.map(tapers.T_DRIVE.steps)

# shape.1.position's reach, world units. Chosen so a routed pan
# travels as far as the old ±4000 px did on the 1080p screen
# (geometry.PAN_REF_PX, 324 px a unit there: ±12.3): a hand route's push
# of 0.1 moves the shape ±1.2 units (≈ ±390 px) for a hand across the box,
# where it moved ±400 px
PAN_RANGE = 12.0
# a camera's ranges: a field of view from a long lens to a wide one, and a
# distance from just outside a unit shape to far off. Both are modulatable;
# their tapers are `camera.<n>.fov` linear and `.distance` log, so a desk row or macro
# learned onto either lands the same value for the same knob position
EYE_FOV_RANGE = (10.0, 120.0)
EYE_DISTANCE_RANGE = (1.5, 40.0)

# modulation hysteresis: a toggle or trigger goes high above ON and low
# below OFF; an enum or integer only moves once the target is this far
# past the midpoint between two choices
MOD_ON, MOD_OFF = 0.6, 0.4
MOD_DEADBAND = 0.15

# the base chase: the deck's meta control, held to commit the
# performer into the base. Its group is meta, one per deck (`PER_DECK_META_GROUPS`):
# every deck has its own, and no file holds it
CHASE_PARAM = "deck.chase"
CHASE_LABEL = "base chase"     # the undo step's name
# a macro's base moves its base subscribers (`Router.follow_macros`), which an
# offset never did: committing one would jump them
CHASE_REFUSED_GROUPS = ("macro",)


@dataclass(eq=False)
class Param:
    id: str
    label: str
    kind: Kind
    get: Callable[[], Any] = field(repr=False, default=lambda: None)
    put: Callable[[Any], None] = field(repr=False, default=lambda v: None)  # raw object write
    fire: Callable[[], None] = field(repr=False, default=lambda: None)
    group: str = ""
    tip: str = ""
    # CONTINUOUS
    taper: Taper | None = None
    lo: float = 0.0
    hi: float = 1.0
    log: bool = False           # untapered range mapped in octaves
    integer: bool = False       # untapered range that only takes ints
    wrap: bool = False          # a circular range (yaw): stepping wraps
    fmt: Callable[[float], str] = field(repr=False, default=lambda v: f"{v:.2f}")
    widget: Widget = Widget.SLIDER  # how the panel draws it where it may choose
    # ENUM: a list, or a callable returning one (loadable patch names change on save)
    choices: list[str] | Callable[[], list[str]] = field(default_factory=list)
    # ENUM: which of the choices hold something (a bank slot that names a
    # loadable patch) — what a light needs to say "filled"; None: no such notion
    has: Callable[[int], bool] | None = field(repr=False, default=None)
    # ENUM: what a desk `set` button held midi.HOLD_S does with its choice
    # (a bank pad: save the live state into an empty slot) — True when it
    # did something, so the new light blinks; None: a hold is a press
    held: Callable[[int], bool] | None = field(repr=False, default=None)
    # ENUM: what a desk `set` button tapped while the desk's SAVE is held
    # does with its choice (a bank pad saves the live state into
    # its slot, filled or empty) — True when it saved, so the pad blinks;
    # None: under SAVE the press is an ordinary press
    save_into: Callable[[int], bool] | None = field(repr=False, default=None)
    # told a desk fader's position on every message, caught or not (soft pickup
    # drops an uncaught one before anything else hears it); True: the message goes
    # no further, nothing is written. None: nobody asks
    touched: Callable[[float], bool] | None = field(repr=False, default=None)
    # what the param is for
    persist: bool = True         # belongs in a snapshot: a loadable patch or the meta controller's values (part_of)
    modulatable: bool = True     # a lane may drive it; never on a meta param (`__post_init__`)
    alias: bool = False          # a view onto another param (band.sel.*)
    # modulation state — runtime only
    _base: float | None = field(default=None, repr=False)   # norm; None = not modulated
    _mod: float = field(default=0.0, repr=False)            # this frame's offsets
    _held: bool = field(default=False, repr=False)          # a source called this frame
    _last: float | None = field(default=None, repr=False)   # norm we last wrote
    _disc: float | None = field(default=None, repr=False)   # last discrete effective
    _armed: bool = field(default=True, repr=False)          # trigger edge detector
    _bad: bool = field(default=False, repr=False)           # a non-finite value was dropped
    # the frame mark this param last landed under: `apply`
    # with the same mark again is a no-op, so `Router.modulate` can land a
    # param something in the pass reads and `Registry.apply` skip it
    _mark: int | None = field(default=None, repr=False)
    # the base chase: position rows' share of `_mod` this frame
    # (None: no position row called); the played rows' share, their pushes
    # and their position rows apart (None: none called); the verb is held on
    # this param; how much of the played pushes' offset the base already holds
    _pos: float | None = field(default=None, repr=False)
    _played: float | None = field(default=None, repr=False)
    _played_pos: float | None = field(default=None, repr=False)
    _played_on: bool = field(default=False, repr=False)    # a played push landed last frame
    _chase: bool = field(default=False, repr=False)
    _trim: float = field(default=0.0, repr=False)
    # how far `follow` has moved the base, normalized, all told:
    # what undo takes off the base to read what the user set
    _drift: float = field(default=0.0, repr=False)

    def __post_init__(self):
        if self.alias:
            self.persist = self.modulatable = False
        if self.kind is Kind.TRIGGER:
            self.persist = False
        if self.kind is Kind.TEXT:
            self.modulatable = False
        # its part of the split, once — an id and
        # a group never change, and `snapshot(part=)` asks every frame the
        # dirty dot is drawn
        self._part = None if self.group is None else part_of_id(self.id, self.group)
        # no route lands on a meta param, so the flag says so,
        # whatever the declaration said or left out. By the part and by the id, which is
        # what the doors judge (`is_meta_id`), so the two can't disagree. Its desk rows,
        # keys and pad buttons set it (`routing.move`, `Router.dispatch`) and never ask this
        if self._part in META_PARTS or is_meta_id(self.id):
            self.modulatable = False

    # ---- generic value access ----

    @property
    def value(self):
        """The live (effective) value — what the renderer sees."""
        return self.get()

    @property
    def modulated(self) -> bool:
        return self._base is not None

    @property
    def base(self):
        """What the user set, in the param's own units — what a loadable patch saves.

        Equal to `value` unless a source is modulating the param; then the
        object holds base + offsets and this is the underlying setting.
        Every surface-facing reader below (norm, position, text, step…)
        works on the base, so a fader shows and moves the setting while
        the lane rides on top of it.
        """
        if self._base is None:
            return self.get()
        return self._value_of_norm(self._base)

    @property
    def eff_norm(self) -> float:
        """The effective (object) value as a float in [0, 1]."""
        return self._norm_of(self.get())

    def set(self, v) -> None:
        """Write a raw value — to the object, or to the base while modulated."""
        if writes.tap is not None:
            writes.tap.wrote(self)
        try:
            if self._base is None:
                self.put(v)
            else:
                self._base = self._norm_of(v)
        finally:                  # (a put that raised half way may have written)
            writes.mark()

    @property
    def names(self) -> list[str]:
        return self.choices() if callable(self.choices) else self.choices

    @property
    def steps(self) -> int:
        """Detents across the throw; the resolution step() moves in."""
        if self.kind is Kind.CONTINUOUS:
            if self.taper is not None:
                return self.taper.steps
            if self.integer:
                return round(self.hi - self.lo)
            return RAW_STEPS
        if self.kind is Kind.ENUM:
            return max(len(self.names) - 1, 0)
        return 1

    # ---- norm ↔ value, both ways, without detents ----

    def _norm_of(self, v) -> float:
        k = self.kind
        if k is Kind.CONTINUOUS:
            if self.taper is not None:
                return self._taper_pos(v) / self.taper.steps
            return self._raw_norm(v)
        if k is Kind.ENUM:
            n = self.steps
            return 0.0 if n == 0 else _clamp(int(v) / n, 0.0, 1.0)
        if k is Kind.TOGGLE:
            return 1.0 if v else 0.0
        return 0.0

    def _taper_pos(self, v: float) -> float:
        """A tapered value's position as a float: the detent when it sits on
        one (set_value puts it there, so the check is exact), otherwise
        found between the neighbouring detents by bisection on map(), a
        monotonic closed form in a float position. This is what keeps a
        sub-detent nudge in the base while a source rides the param."""
        t = self.taper
        p = t.unmap(v)
        if t.map(p) == v:
            return float(p)
        lo, hi = max(p - 1, 0), min(p + 1, t.steps)
        if v <= t.map(lo):
            return float(lo)
        if v >= t.map(hi):
            return float(hi)
        for _ in range(32):
            mid = (lo + hi) / 2
            if t.map(mid) < v:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    def _value_of_norm(self, u: float):
        """The value at a float position — the un-detented map a lane uses.

        Every taper's map() is a closed form in the position, so it takes a
        float as happily as an int; only unmap() rounds.
        """
        k = self.kind
        if k is Kind.CONTINUOUS:
            if self.taper is not None:
                return self.taper.map(u * self.taper.steps)
            return self._raw_value(u)
        if k is Kind.ENUM:
            return round(u * self.steps)
        if k is Kind.TOGGLE:
            return u >= 0.5
        return None

    # ---- CONTINUOUS ----

    def set_value(self, v: float) -> None:
        """Set a real value, clamped (or wrapped) into range."""
        self.set(self.value_in_range(v))

    def value_in_range(self, v: float):
        """What `set_value(v)` writes: `v` on a detent of a taper, else
        clamped (or wrapped) into range and rounded for an integer. Writes
        nothing."""
        if self.kind is not Kind.CONTINUOUS:
            raise TypeError(f"{self.id} is {self.kind.value}, not continuous")
        if self.taper is not None:
            return self.taper.map(self.taper.unmap(v))
        if self.wrap:
            span = self.hi - self.lo
            v = self.lo + (v - self.lo) % span
        else:
            v = _clamp(v, self.lo, self.hi)
        return round(v) if self.integer else v

    def position(self) -> int:
        """Detent index of the current setting, 0..steps."""
        if self._base is not None:
            return round(self._base * self.steps)
        v = self.get()
        if self.taper is not None:
            return self.taper.unmap(v)
        return round(self._raw_norm(v) * self.steps)

    def set_position(self, p: int) -> None:
        self.set(self._value_at_position(p))

    def _value_at_position(self, p: int):
        p = _clamp(int(p), 0, self.steps)
        if self.taper is not None:
            return self.taper.map(p)
        return self._raw_value(p / self.steps)

    def _raw_norm(self, v: float) -> float:
        if self.log:
            lo, hi = math.log2(self.lo), math.log2(self.hi)
            u = (math.log2(max(v, 1e-9)) - lo) / (hi - lo)
        else:
            u = (v - self.lo) / (self.hi - self.lo)
        return _clamp(u, 0.0, 1.0)

    def _raw_value(self, u: float) -> float:
        u = _clamp(u, 0.0, 1.0)
        if self.log:
            lo, hi = math.log2(self.lo), math.log2(self.hi)
            v = 2.0 ** (lo + u * (hi - lo))
        else:
            v = self.lo + u * (self.hi - self.lo)
        return round(v) if self.integer else v

    # ---- normalized interface, every non-trigger kind ----

    @property
    def norm(self) -> float:
        """The setting as a float in [0, 1] (the base while modulated).
        Continuous: a tapered value between detents reads between them;
        `position()` is the detent."""
        if self._base is not None:
            return self._base
        return self._norm_of(self.get())

    def set_norm(self, u: float) -> None:
        """Set from a float in [0, 1] — what a MIDI value or a fader is."""
        if self.kind is Kind.TRIGGER:
            if u >= 0.5:
                self.fire()
        elif self.kind is not Kind.TEXT:
            self.set(self.value_at_norm(u))

    def value_at_norm(self, u: float):
        """What `set_norm(u)` writes on a param that is not a trigger: a
        continuous one's nearest detent, a choice's index, a toggle's state.
        Writes nothing."""
        u = _clamp(float(u), 0.0, 1.0)
        k = self.kind
        if k is Kind.CONTINUOUS:
            return self._value_at_position(round(u * self.steps))
        if k is Kind.ENUM:
            return round(u * self.steps)
        if k is Kind.TOGGLE:
            return u >= 0.5
        raise TypeError(f"{self.id} is {k.value}: it has no value to set")

    # ---- discrete moves ----

    def step(self, n: int = 1) -> None:
        """Move n detents: taper positions, choices, or a flip."""
        k = self.kind
        if k is Kind.CONTINUOUS:
            if self.wrap and self.taper is None:
                self.set_value(self.base + n * (self.hi - self.lo) / self.steps)
            else:
                self.set_position(self.position() + n)
        elif k is Kind.ENUM:
            m = len(self.names)
            if m and self.has is not None:
                self.set(self._walk(n, wrap=False))
            elif m:
                self.set(_clamp(self.base + n, 0, m - 1))
        elif k is Kind.TOGGLE:
            if n:
                self.set(not self.base)
        elif k is Kind.TRIGGER:
            self.fire()

    # ---- relative moves in the param's own units: the mouse, the sticks, ↑/↓ ----
    #
    # Both work on the *base* and write it back, so while a performer owns
    # the param its offset rides on the move instead of folding into it
    # Neither snaps to a detent: a drag or a held key
    # moves a tapered param by a fraction of a step per frame, and
    # set_value's unmap round-trip would land it back on the same detent
    # every frame — so the value is written raw through set(), and a
    # modulated base keeps its continuous position (_taper_pos).

    def follow(self, v) -> None:
        """The object's owner moved it to `v` (a fractal's re-root,
        a crossing, a flight — the same picture written another way): the
        object and the base move together, once, held or not. While a source
        modulates the param its base takes the move (in normalized units, so
        a tapered zoom's ratio holds), and the last value the param wrote is
        set to it, so its next `apply` adopts nothing twice — and a source
        letting go restores a base that has the move in it.

        How far the base moved is added to `_drift` (normalized): undo reads a
        base less what `follow` moved it (`undo.own`), so a running dive makes
        no step and runs no step on."""
        if self.kind is not Kind.CONTINUOUS:
            self.put(v)
            writes.mark()
            return
        old = self._norm_of(self.get())
        was = self._norm_of(self.base)
        self.put(v)
        writes.mark()
        if self._base is not None:
            cur = self._norm_of(self.get())
            if math.isfinite(cur) and math.isfinite(old):
                self._base += cur - old
                self._base = self._base % 1.0 if self.wrap else _clamp(self._base, 0.0, 1.0)
                if self._last is not None:
                    self._last = cur
        now = self._norm_of(self.base)
        if math.isfinite(now) and math.isfinite(was):
            moved = now - was
            if self.wrap:                       # the short way round
                moved = (moved + 0.5) % 1.0 - 0.5
            self._drift += moved
        writes.mark()

    def nudge(self, delta: float) -> float:
        """Add `delta` to the base, wrapped or clamped into range; returns
        the delta actually applied (less than asked at a stop)."""
        if self.kind is not Kind.CONTINUOUS:
            raise TypeError(f"{self.id} is {self.kind.value}, not continuous")
        old = self.base
        lo, hi = self._bounds()
        if self.wrap:
            v = lo + (old + delta - lo) % (hi - lo)
        else:
            v = _clamp(old + delta, lo, hi)
        if self.integer:
            v = round(v)
        self.set(v)
        return delta if self.wrap else v - old

    def scale(self, factor: float) -> float:
        """Multiply the base by `factor`, clamped into range; returns the
        ratio actually applied. A ratio means nothing on a base of 0 or a
        range that reaches 0 or below: then 1.0, and nothing moves."""
        if self.kind is not Kind.CONTINUOUS:
            raise TypeError(f"{self.id} is {self.kind.value}, not continuous")
        old = self.base
        lo, hi = self._bounds()
        if lo <= 0.0 or old <= 0.0:
            return 1.0
        v = _clamp(old * factor, lo, hi)
        if self.integer:
            v = round(v)
        self.set(v)
        return v / old

    def _bounds(self) -> tuple[float, float]:
        """The range in the param's own units — the taper's ends, or lo..hi."""
        t = self.taper
        return (t.map(0), t.map(t.steps)) if t is not None else (self.lo, self.hi)

    def _walk(self, n: int, *, wrap: bool) -> int:
        """Where n steps land on an enum whose choices can be empty
        (`has`, e.g. the bank's slots): each step goes to the next choice
        that holds something, so a learned step or toggle never stops on
        an empty slot. Past the last filled choice a step
        stays put and a cycle wraps; with nothing filled, nothing moves."""
        m, k = len(self.names), int(self.base)
        d = 1 if n > 0 else -1
        for _ in range(abs(int(n))):
            j = m if (wrap and k < 0 and d < 0) else k    # (nothing loaded: -1)
            for _ in range(m):
                j += d
                if wrap:
                    j %= m
                elif not 0 <= j < m:
                    break
                if self.has(j):
                    k = j
                    break
        return k

    def moved_to(self, n: int, *, wrap: bool) -> int | None:
        """The choice of an enum that `step(n)`, or with `wrap` `cycle(n)`, lands on;
        None when there is none to land on."""
        m = len(self.names)
        if not m:
            return None
        to = int(self.base or 0) + n
        at = (self._walk(n, wrap=wrap) if self.has is not None else
              to % m if wrap else min(max(to, 0), m - 1))
        return at if 0 <= at < m else None

    def cycle(self, n: int = 1) -> None:
        """Like step, but an enum wraps around."""
        if self.kind is Kind.ENUM and self.names and self.has is not None:
            self.set(self._walk(n, wrap=True))
        elif self.kind is Kind.ENUM and self.names:
            self.set((self.base + n) % len(self.names))
        else:
            self.step(n)

    def toggle(self) -> None:
        if self.kind is Kind.TOGGLE:
            self.set(not self.base)
        elif self.kind is Kind.TRIGGER:
            self.fire()

    # ---- readout ----

    def text(self) -> str:
        k = self.kind
        v = self.base
        if k is Kind.CONTINUOUS:
            return self.fmt(v)
        if k is Kind.ENUM:
            names = self.names
            return names[v] if 0 <= v < len(names) else "—"
        if k is Kind.TOGGLE:
            return "on" if v else "off"
        if k is Kind.TEXT:
            return str(v or "")
        return ""

    # ---- modulation: any source, one rule ----

    def modulate(self, u: float, *, position: bool = False, played: bool = False) -> None:
        """Add a source's offset for this frame, in normalized units.

        A source calls this every frame it is routed here, even with 0 —
        holding the param is what keeps its base apart from the object;
        the frame nothing calls, `apply()` writes the base back. `position`:
        the offset is a position row's, which lands an absolute value
        whatever the base is, so the base chase's ledger leaves it out.
        `played`: the row is one a person plays, the only offsets the base
        chase commits.
        """
        if not self.modulatable:
            return
        if self._base is None:
            base = self._norm_of(self.get())         # adopt the user's setting
            self._base = base if math.isfinite(base) else 0.0
            self._last = self._base
            self._disc = None
            writes.mark()         # the round trip may have moved it (out of range, off a detent)
        u = float(u)
        if math.isfinite(u):
            self._mod += u
            if position:
                self._pos = (self._pos or 0.0) + u
            if played and position:
                self._played_pos = (self._played_pos or 0.0) + u
            elif played:
                self._played = (self._played or 0.0) + u
        else:                   # a NaN or an inf never reaches the base
            self._bad = True
        self._held = True

    def apply(self, mark: int | None = None) -> None:
        """End of frame: write base + offsets to the object, or let go.

        `mark` is the frame's (`Registry.frame`): a second call
        under the mark this param already landed under does nothing — no
        base restored twice, no offset doubled, no toggle flipped twice. So
        `Router.modulate` lands a param a later node of the pass reads, and
        `Registry.apply` lands every other one. None: no mark, today's call
        (`Registry.remove`, a test)."""
        if mark is not None:
            if getattr(self, "_mark", None) == mark:
                return
            self._mark = mark
        if self._base is None:
            return
        held, mod, pos = self._held, self._mod, self._pos
        played, played_pos = self._played, self._played_pos
        self._held, self._mod, self._pos = False, 0.0, None
        self._played = self._played_pos = None
        k = self.kind
        if not held:                          # last source left: restore base
            if k is not Kind.TRIGGER:
                self.put(self._value_of_norm(self._base))
            # (the trim stays: a source back next frame, after a gate's or a
            # lane's flicker, brings the offset the base already holds)
            self._base = self._last = self._disc = None
            self._played_on = False
            writes.mark()
            return
        if k is not Kind.TRIGGER:
            # something wrote the object since we did (the rotation
            # integrator, loaded_patch.load…): that delta belongs to the base
            cur = self._norm_of(self.get())
            if not math.isfinite(cur):          # the object went non-finite: the base holds
                self._bad = True
            elif self._last is not None and cur != self._last:
                self._base += cur - self._last
                self._base = self._base % 1.0 if self.wrap else _clamp(self._base, 0.0, 1.0)
                if self.persist:          # (a turning angle folds every frame, on no stack)
                    writes.mark()
        target = self._base + mod
        if k is Kind.CONTINUOUS:
            # the trim is the played pushes' alone: with none calling it waits,
            # and a position row lands absolutely, so none comes off under one.
            # Under the verb a commit rewrites it each frame; a played row back
            # after a gap (its gate shut meanwhile) first comes home as far as it
            # went unseen, so a press with the source at rest takes nothing back
            back = played is not None and not self._played_on
            self._played_on = played is not None
            if played is not None:
                if self._trim and (back or not self._chase):
                    self._trim = _came_home(self._trim, played)
                if pos is None:
                    target -= self._trim
            target = target % 1.0 if self.wrap else _clamp(target, 0.0, 1.0)
            if self.integer and self.taper is not None:
                self.put(self.taper.map(self._snap(target * self.steps)))
            elif self.integer:
                self.put(self._raw_value(self._snap(target * self.steps) / self.steps))
            else:
                self.put(self._value_of_norm(target))
            if self._chase and (played is not None or played_pos is not None):
                self._commit(played or 0.0, played_pos)
        elif k is Kind.ENUM:
            self.put(int(self._snap(target * self.steps)))
        elif k is Kind.TOGGLE:
            on = self._disc == 1.0
            on = target > MOD_OFF if on else target >= MOD_ON
            self._disc = 1.0 if on else 0.0
            self.put(on)
        else:  # TRIGGER: fire on the rising edge, re-arm below the low mark
            if self._armed and target >= MOD_ON:
                self._armed = False
                self.fire()
            elif not self._armed and target < MOD_OFF:
                self._armed = True
            return
        self._last = self._norm_of(self.get())

    def _commit(self, played: float, played_pos: float | None) -> None:
        """The base chase's landing: what the played rows add to the
        base this frame becomes part of it, and the trim says how much of
        their pushes' offset that holds. `played` is their pushes' offset,
        `played_pos` their position rows' (None: none called). A modulator's
        offset is no part of it, so the look is the same the frame after and the
        modulator rides the new base. The part a range's end cuts off is
        not in the base, so it stays on the offset's side of the ledger: the
        next frame lands where it would have with no verb held. A
        whole-number param's base is the detent it shows while the played
        rows alone account for it, else the one nearest."""
        at = self._base or 0.0               # (a param landing is modulated: it has a base)
        if played_pos is not None:           # the fader's own place, whatever the base held
            raw = at + played_pos + played
        else:
            raw = at + played - self._trim
        base = raw % 1.0 if self.wrap else _clamp(raw, 0.0, 1.0)
        if self.integer and self.steps:
            shown = self._norm_of(self.get())
            if abs(base - shown) * self.steps <= 0.5 + MOD_DEADBAND:
                base = shown
            else:
                base = round(base * self.steps) / self.steps
        self._trim = played - (0.0 if self.wrap else raw - base)
        self._base = base
        writes.mark()

    def _snap(self, x: float) -> float:
        """Nearest integer, moving only once past the midpoint + deadband."""
        cur = self._disc
        if cur is None or abs(x - cur) > 0.5 + MOD_DEADBAND:
            cur = float(round(_clamp(x, 0, self.steps)))
        self._disc = cur
        return cur


def _came_home(trim: float, push: float) -> float:
    """The trim after this frame's played push: it only falls, following
    an offset on its way to zero and never past it. So a source going home
    moves nothing (offset less trim stays 0), one pushing further than it
    was moves the look on from where it stands, and one past zero rides in
    full. A frame's motion is the only step it ever makes."""
    if trim > 0.0:
        return trim if push >= trim else max(push, 0.0)
    return trim if push <= trim else min(push, 0.0)


def chase_reaches(p: Param) -> bool:
    """Does the base chase commit this param: continuous,
    modulatable and the deck's own. A shared meta param is the room's and a
    deck's verb never writes it; a macro is left out (`CHASE_REFUSED_GROUPS`)."""
    return (p.kind is Kind.CONTINUOUS and p.modulatable and part_of(p) == "patch"
            and p.group not in CHASE_REFUSED_GROUPS)


# the alias family of the analyzer a desk controls, the lowest id's
# (`AudioEngine.controls`): ``band.ctl.<i>.<key>``, ``band.ctl.gain``
CTL = "ctl"
# the words under ``band.`` that are the desk's controls, never an analyzer's id
# (`audio.RESERVED_IDS`)
CTL_WORDS = ("select", "sel", "add", "remove", "reset", "preset", "reload", CTL)


def is_analyzer_id(pid: str) -> bool:
    """Is `pid` an analyzer device's own param, ``band.<id>.…`` (an id never
    decimal and never one of `CTL_WORDS`)?"""
    head, dot, rest = pid.partition(".")
    ident, dot2, _ = rest.partition(".")
    return (head == "band" and bool(dot) and bool(dot2) and bool(ident)
            and not ident.isdecimal() and ident not in CTL_WORDS)


def is_ctl_id(pid: str) -> bool:
    """Is `pid` one of the desk's controls of the analyzer it controls —
    ``band.select``, ``band.sel.fn``, ``band.ctl.2.post``, ``band.preset`` —
    rather than an analyzer device's own (``band.<id>.*``, an id never one of
    `CTL_WORDS`)?"""
    head, dot, rest = pid.partition(".")
    return head == "band" and bool(dot) and rest.partition(".")[0] in CTL_WORDS


def part_of(p: Param) -> str | None:
    """"patch", "shared_meta" or `PER_DECK_META`, by the param's group; None for a
    group in none of them, which the one-layer test fails. The one
    rule: a deck's registry hands the meta controller every param this calls
    "shared_meta". Cached on the param at its declaration (`Param._part`); one from
    before a hot reload is asked."""
    got = p.__dict__.get("_part", _UNSET)
    if got is not _UNSET:
        return got
    return None if p.group is None else part_of_id(p.id, p.group)


_UNSET = object()


def is_shared_meta_id(pid: str | None) -> bool:
    """Does `pid` name a shared meta param (`SHARED_META_GROUPS`), the one object every
    deck shares? By its group prefix, so a param this registry lacks (a band a layout has
    not built yet) is still classed."""
    return bool(pid) and part_of_id(pid) == "shared_meta"


def is_meta_id(pid: str | None) -> bool:
    """Does `pid` name a param of the meta controller, whichever kind? The test for "may
    a patch's row reach it"; `is_shared_meta_id` only for "is it one object on every deck"."""
    return bool(pid) and part_of_id(pid) in META_PARTS


def is_per_deck_meta_id(pid: str | None) -> bool:
    """Does `pid` name a meta param that is one per `Deck` (`PER_DECK_META`)?"""
    return bool(pid) and part_of_id(pid) == PER_DECK_META


def group_part(group: str | None) -> str | None:
    """The part a whole group is in (one of `PARTS`, or None)."""
    for name, groups in PARTS.items():
        if group in groups:
            return name
    return None


def in_group(p: Param, group: str) -> bool:
    """Whether `p` is one of `group`'s params on every per-group road — a
    module preset's values, its reset, its dirty dot, `snapshot(group)`,
    the library's fresh values: its group, and
    its group's part."""
    return p.group == group and part_of(p) == group_part(group)


def part_of_id(pid: str, group: str | None = None) -> str | None:
    """`part_of` by id alone: `group` is the param's, else the id's first
    segment (every group's ids start with it but the bank's, `preset`) — but
    a per-node param (`is_node_param`: a node's own, or a keyed node's black
    is clear) and a shape's (`shape.<n>.<key>`, filed under the sections that
    show it) are the patch's whatever their node."""
    if pid in SHARED_META_IDS:
        return "shared_meta"
    if group is None and (is_node_param(pid)
                          or (node_owner(pid) or "").partition(".")[0] == SHAPE_KIND):
        return "patch"
    group = pid.partition(".")[0] if group is None else group
    for name, groups in PARTS.items():
        if group in groups:
            return name
    return None



class Registry:
    """An ordered map of Param by id."""

    # this deck's dial readings, {"L": "petal", "R": "blend"} (`declare_dial`); None: a
    # registry with no dial
    dial_modes: dict[str, str] | None = None
    # each node's state by the id its params hang under, `ViewState.nodes`
    # (`node_store`)
    node_state: dict[str, Any]

    @staticmethod
    def group_word(group: str) -> str:
        """`groupwords.group_word`, for `undo.py`, a leaf that holds a registry."""
        return groupwords.group_word(group)

    # class-level so a registry from before a hot reload has them:
    # `serial` moves on every add and remove (the modulation patch's cache
    # key, `Router.modgraph`); `frame` is the frame mark `Router.modulate`
    # opens (`begin_frame`) and `landed` the mark `apply` lands under —
    # the params the pass already landed are skipped — and closes
    serial: int = 0
    frame: int = 0
    landed: int | None = None
    # the meta controller registry this deck's registry follows — None
    # for a registry of its own (a bare one, the tests'; and one from
    # before a hot reload, on the class)
    meta_reg: MetaRegistry | None = None
    # moves when a base, or anything a param here reads, was written: what
    # `undo.Undo` (a leaf) asks instead of reading every base (writes.py)
    writes = staticmethod(writes.serial)
    # the base chase: held now; this deck's `undo.Undo`
    # (`Deck.build`), None: a bare registry has no steps
    chasing: bool = False
    chase_undo: Any = None
    _chase_steps: Any = None             # the `undo.Undo` the press opened its step on

    def __init__(self, meta_reg: MetaRegistry | None = None):
        self._p: dict[str, Param] = {}
        self.nonfinite: list[str] = []   # params that dropped a NaN / inf last apply()
        # the one rule for what an alias stands for right now (band.sel.*
        # → the selected band), installed by build_registry; the panel's
        # widgets, the Learn object and the routing menu all ask here
        self.real_of: Callable[[Param], Param] | None = None
        # the other alias families, by id prefix → who they stand for right
        # now (hands.sel.* → the selected hand axis, hands/core.py), asked
        # after `real_of`; a module that declares an alias adds its rule
        self.aliases: dict[str, Callable[[Param], Param | None]] = {}
        if meta_reg is not None:
            self.follow(meta_reg)

    def follow(self, meta_reg: MetaRegistry) -> None:
        """Hold `meta_reg`'s params by reference from now on: the
        ones it has now, added here in its order, and every one it gains or
        loses later — one `Param` object in every deck's registry, so
        `reg["output.dim"]` reads and writes the room's from any deck. A
        shared meta param declared on this registry goes to `meta_reg` (`add`)."""
        if self.meta_reg is meta_reg:
            return
        if self.meta_reg is not None:
            raise ValueError("a deck's registry follows one meta registry")
        self.meta_reg = meta_reg
        meta_reg._follow(self)
        for p in list(meta_reg):
            self._put(p)

    def real(self, p: Param) -> Param:
        """The param behind an alias — where the base and the modulation
        state live — or `p` itself when it is not one. A meta controller alias
        (`band.sel.*`) is answered by the meta controller's rules."""
        if not p.alias:
            return p
        if self.real_of is not None:
            q = self.real_of(p)
            if q is not None and q is not p:
                return q
        for prefix, rule in self.aliases.items():
            if p.id.startswith(prefix):
                return rule(p) or p
        meta_reg = self.meta_reg
        if meta_reg is not None and meta_reg is not self:
            return meta_reg.real(p)
        return p

    def _put(self, p: Param) -> Param:
        """`p` into this registry's own map, whoever declared it."""
        if p.id in self._p:
            raise ValueError(f"duplicate param id {p.id}")
        self._p[p.id] = p
        self.serial += 1
        if self.chasing:                 # (a loadable patch landed under the verb declared it)
            p._chase = chase_reaches(p)
        return p

    def add(self, p: Param) -> Param:
        """Declare `p`. On a deck's registry (one that follows a meta controller) a
        shared meta param (`part_of`) is the meta controller's: added there, and so to
        every deck that follows it — declared once."""
        meta_reg = self.meta_reg
        if meta_reg is not None and meta_reg is not self and part_of(p) == "shared_meta":
            return meta_reg.add(p)            # (its one duplicate check, every deck)
        return self._put(p)

    def __getitem__(self, pid: str) -> Param:
        return self._p[pid]

    def __contains__(self, pid: str) -> bool:
        return pid in self._p

    def __iter__(self) -> Iterator[Param]:
        return iter(self._p.values())

    def __len__(self) -> int:
        return len(self._p)

    def get(self, pid: str) -> Param | None:
        return self._p.get(pid)

    def missing(self, ids: Iterable[str]) -> list[str]:
        """Those of `ids` no param here has, in their order."""
        own = self._p
        return [pid for pid in ids if pid not in own]

    def ids(self) -> list[str]:
        return list(self._p)

    def group(self, name: str) -> list[Param]:
        # (a param's group is settled at its declaration: one walk per add or remove)
        at = (self.serial, len(self._p))
        kept = self.__dict__.get("_groups_kept")
        if kept is None or kept[0] != at:
            by: dict[str | None, list[Param]] = {}
            for p in self:
                by.setdefault(p.group, []).append(p)
            kept = self.__dict__["_groups_kept"] = (at, by)
        return list(kept[1].get(name, ()))

    def remove(self, pid: str) -> Param | None:
        """Drop a param (a band that was deleted). Bindings to it go dormant —
        every adapter already treats an unknown id as a no-op. A shared meta param
        is the meta controller's to drop, on `MetaRegistry.remove`, and it leaves
        every deck there. A deck's registry keeps it, warns and returns None (LY1):
        whatever a deck's own section drops, no other deck loses anything."""
        meta_reg = self.meta_reg
        if meta_reg is not None and meta_reg is not self:
            q = meta_reg.get(pid)
            if q is not None and q is self._p.get(pid):
                warnings.warn(f"{pid} is shared: a deck's registry doesn't drop it, "
                              "MetaRegistry.remove does", stacklevel=2)
                return None
        p = self._p.pop(pid, None)
        if p is not None:
            self.serial += 1
        if p is not None and p.modulated:
            p._held = False
            p.apply()            # hand the object its base back
        return p

    def remove_prefix(self, prefix: str) -> list[Param]:
        gone = (self.remove(pid) for pid in list(self._p) if pid.startswith(prefix))
        return [p for p in gone if p is not None]

    # ---- frame ----

    def begin_frame(self) -> int:
        """A new frame mark: `Router.modulate` lands the params
        its pass reads under it, and the next `apply` skips those. Returns
        the mark.

        A deck's registry takes its mark from
        its session: the first deck to begin a frame moves the meta controller's
        frame on, every other deck adopts it, so every deck's pass in one
        frame lands the shared shared meta params under **one** mark — a
        shared meta param a pass landed is never landed again that frame by
        another deck, and two registries' counters can never meet by
        chance on a shared `Param`."""
        meta_reg = self.meta_reg
        if meta_reg is not None and meta_reg is not self:
            if self.frame == meta_reg.frame:      # this deck is the first this frame
                meta_reg.frame += 1
            self.frame = meta_reg.frame
            meta_reg.landed = meta_reg.frame       # (the meta controller's own apply dedups by it)
        else:
            self.frame += 1
        self.landed = self.frame
        return self.frame

    def _owned_by_meta(self, p: Param) -> bool:
        """Whether `p` is a shared meta param this deck holds by reference."""
        meta_reg = self.meta_reg
        return (meta_reg is not None and meta_reg is not self
                and meta_reg._p.get(p.id) is p)

    def lands(self, p: Param) -> bool:
        """Does this deck land `p`? All its own, and the meta controller's only when
        it is the meta controller's lead. What a macro's base subscriber asks
        (`Router.follow_macros`) and the line under a row (`ui_routing`)."""
        meta_reg = self.meta_reg
        return (meta_reg is None or meta_reg is self or meta_reg.on_air_reg is self
                or not self._owned_by_meta(p))

    def apply(self) -> None:
        """Once per frame, after every source has called modulate(): base +
        offsets onto every modulated param, in registry order — but for
        those `Router.modulate` already landed under this frame's mark
        (a param the pass reads lands before its reader), which
        `Param.apply` skips. Closes the mark: an `apply` with no pass
        before it lands everything, as before.

        A shared meta param is one `Param` in every deck, and no route moves
        one, so it has no offset for any deck to land, and
        `app.frame` running the lead first is what has another deck read this
        frame's meta controller values."""
        # over a copy: a modulated trigger may add or remove params
        # (a band layout change) while we are still walking the table.
        # `nonfinite`: the params that dropped a NaN / inf this frame (the
        # stall log names each once, app.py) — those the pass landed too
        mark, self.landed = self.landed, None
        bad: list[str] = []
        for p in list(self._p.values()):
            if p._base is not None:
                p.apply(mark)
            if p._bad:
                p._bad = False
                bad.append(p.id)
        self.nonfinite = bad

    # ---- the base chase: the verb, a deck operation ----

    def base_chase(self, on: bool, *, steps=None) -> bool:
        """Hold or let go of the verb on this deck: while on, every param it
        reaches (`chase_reaches`) writes what it shows into its base at each
        landing (`Param._commit`), with no per-frame scan and no change to
        what is shown. Let go, the look stays where the performer left it.

        One hold is one undo step on `steps` (a `undo.Undo`; None: this
        deck's, `chase_undo`), remembered at the press so any
        let-go closes that one; what closes the step otherwise (an undo, a
        load, a learn under the verb) ends the verb with it. Returns
        whether the verb is on now."""
        on = bool(on)
        if on == self.chasing:
            return on
        if on:
            self._chase_steps = steps if steps is not None else self.chase_undo
            if self._chase_steps is not None:                 # before any base moves
                undo.keep_open(CHASE_LABEL, self._chase_steps,
                               on_end=lambda: self.base_chase(False))
        self.chasing = on
        for p in self._p.values():
            p._chase = on and chase_reaches(p)
        if not on:
            opened, self._chase_steps = self._chase_steps, None
            if opened is not None:
                undo.let_close(opened)
        return on

    # ---- persistence: the one serialization every loadable patch is made of ----

    def snapshot(self, group: str | None = None, *, ids=None,
                 part: str | None = None) -> dict[str, Any]:
        """{id: base value} for every persistent param, the macros
        included, or only one group, one id set, or one part of the split
        (``part="patch"`` / ``"shared_meta"``, PARTS). The filters
        combine: each one given must hold. A part is `part_of`'s."""
        out: dict[str, Any] = {}
        if part is not None and part not in PARTS:
            raise KeyError(part)
        for p in (self._p.values() if part is None else self._part_params(part)):
            if not p.persist:
                continue
            if group is not None and not in_group(p, group):
                continue
            if ids is not None and p.id not in ids:
                continue
            v = p.base
            out[p.id] = list(v) if isinstance(v, list) else v
        return out

    def _part_params(self, part: str) -> list[Param]:
        """The params of one part, in order: a param's part is settled at its
        declaration, so worked out again only when one is added or removed
        (`serial`; the panel asks for the shared meta ones every frame)."""
        kept = self.__dict__.setdefault("_parts_kept", {})
        got = kept.get(part)
        if got is None or got[0] != (self.serial, len(self._p)):
            got = kept[part] = ((self.serial, len(self._p)),
                                [p for p in self._p.values() if part_of(p) == part])
        return got[1]

    def forget_commits(self, ids: Iterable[str]) -> None:
        """The base chase's ledger empties on these params: whatever
        their bases hold now, no commit of the verb's is in them."""
        for pid in ids:
            p = self._p.get(pid)
            if p is not None:
                p._trim = 0.0

    def take_running(self, src: Registry) -> None:
        """What `src`'s params are in the middle of, onto this deck's of the same
        id, for "copy on air to off air" (`MetaController.copy_on_air`): the base
        a route rides on to the last bit, what it last wrote, where a discrete
        target and a trigger's edge stand, and the chase ledger. So the next
        landing here is the next landing there. Patch params only: a
        shared meta param is one object, on both already. No undo step, no dirty dot:
        the bases are the ones the doc road landed."""
        for p in self._p.values():
            q = src._p.get(p.id)
            if q is None or q is p or part_of(p) != "patch":
                continue
            p._trim, p._played_on = q._trim, q._played_on
            if p.kind is not Kind.TRIGGER and p.get() != q.get():
                p.put(q.get())                 # what it shows, as `_last` says it does
            p._base, p._last, p._disc, p._armed = q._base, q._last, q._disc, q._armed
        writes.mark()

    def restore(self, values: dict[str, Any], *, trims: dict[str, float] | None = None
                ) -> list[str]:
        """Set every param named; returns the ids this registry doesn't have.
        The base chase's ledger goes with the base it describes: a
        continuous param's trim is what `trims` (an undo's state) says that
        base held, and none when there is no such state (a load: a look's
        values hold no commit, so a route on them rides in full)."""
        missing = []
        for pid, v in values.items():
            p = self._p.get(pid)
            if p is None:
                missing.append(pid)
                continue
            k = p.kind
            if k is Kind.CONTINUOUS:
                # raw, not set_value: a saved value lands exactly where it
                # was, detent or not (the base is detented only while modulated)
                p.set(float(v))
                p._trim = trims.get(pid, 0.0) if trims else 0.0
            elif k is Kind.ENUM:
                p.set(int(v))
            elif k is Kind.TOGGLE:
                p.set(bool(v))
            elif k is Kind.TEXT:
                p.set(str(v))
        return missing

    # ---- declaration helpers ----

    def continuous(self, pid, label, get, set, *, taper=None, lo=0.0, hi=1.0, log=False,
                   integer=False, wrap=False, fmt=None, group="", tip="",
                   persist=True, modulatable=True, alias=False,
                   widget: Widget | str = Widget.SLIDER) -> Param:
        """A CONTINUOUS param. `widget` is how the panel draws it where the
        place can take either (`Param.widget`): a slider unless it says knob.
        It takes the `Widget` or its value (``"knob"``), so a module the
        import walls keep from `params` (`lfo`) declares one all the same."""
        if fmt is None:
            fmt = (lambda v: f"{int(v)}") if integer else (lambda v: f"{v:.2f}")
        return self.add(Param(
            pid, label, Kind.CONTINUOUS, get, set, group=group, tip=tip, taper=taper,
            lo=lo, hi=hi, log=log, integer=integer, wrap=wrap, fmt=fmt,
            persist=persist, modulatable=modulatable, alias=alias, widget=Widget(widget),
        ))

    def enum(self, pid, label, get, set, choices, *, group="", tip="",
             persist=True, modulatable=True, alias=False,
             has: Callable[[int], bool] | None = None,
             held: Callable[[int], bool] | None = None,
             save_into: Callable[[int], bool] | None = None) -> Param:
        """`has`, if given, says which choices hold something — the enum's
        counterpart of `trigger(lit=)`: the param carries what its lights
        need (a filled bank slot), so an adapter learns nothing about what
        the choices are. Stored as `Param.has`. `held`, likewise, is what a
        `set` button held midi.HOLD_S does with its choice (`Param.held`),
        and `save_into` what its tap does while the desk's SAVE is held
        (`Param.save_into`)."""
        return self.add(Param(pid, label, Kind.ENUM, get, set, group=group, tip=tip,
                              choices=choices, persist=persist, modulatable=modulatable,
                              alias=alias, has=has, held=held, save_into=save_into))

    def toggle(self, pid, label, get, set, *, group="", tip="",
               persist=True, modulatable=True, alias=False) -> Param:
        return self.add(Param(pid, label, Kind.TOGGLE, get, set, group=group, tip=tip,
                              persist=persist, modulatable=modulatable, alias=alias))

    def trigger(self, pid, label, fire, *, group="", tip="", modulatable=True,
                lit: Callable[[], bool] | None = None) -> Param:
        """`lit`, if given, is the light the trigger's button shows on its
        own — the METRONOME LED blinking on the beat (midi.py reads it as
        the param's `get`); without it a button only echoes its press."""
        def pressed():
            if writes.tap is not None:
                writes.tap.pressed(p)
            return fire()

        p = Param(pid, label, Kind.TRIGGER, fire=pressed, group=group, tip=tip,
                  modulatable=modulatable)
        if lit is not None:
            p.get = lit
        return self.add(p)

    def text(self, pid, label, get, set, *, group="", tip="", persist=True) -> Param:
        return self.add(Param(pid, label, Kind.TEXT, get, set, group=group, tip=tip,
                              persist=persist))


# the sticks' dial readings. Restated from `gamepad`
# (`DIAL_MODES`, `DIAL_DEFAULT`): the import wall forces it, `params` being both layers'
# and `gamepad` the meta controller's, and it imports glfw
DIAL_READINGS = ("petal", "blend")
DIAL_SIDES = (("L", "left", "petal"), ("R", "right", "blend"))   # stick, its id's word, default


def dial_id(stick: str) -> str:
    """The param of stick "L" or "R"'s dial reading."""
    return f"pad.dial.{'left' if stick == 'L' else 'right'}"


def declare_dial(r: Registry) -> None:
    """The sticks' dial readings on one deck's registry: `pad.dial.left` and `.right`,
    saved and landed with its loadable patch like its routes, and `pad.dial.swap`, which
    trades them. Each registry holds its own (`Registry.dial_modes`, {"L": "petal", …}), so
    a load on one `Deck` changes nothing a pad on the other reads: a pad reads that dict
    of the `Deck` it drives (`devices.PadDevice.poll`). They start at the launch readings,
    the meta controller's (`MetaRegistry.dial_launch`). Not a performer's: no lane rides a
    reading, though a row can set one."""
    launch = r.meta_reg.dial_launch or {}
    modes = r.dial_modes = {stick: launch.get(stick, fresh) for stick, _, fresh in DIAL_SIDES}

    def set_mode(stick: str, i) -> None:
        modes[stick] = DIAL_READINGS[int(i) % len(DIAL_READINGS)]

    tip = ("How the {} stick reads as a dial (its axis:{}.* lanes): petal, the sector it "
           "points into gets the whole push; blend, neighbouring sectors crossfade as it "
           "sweeps round. The loadable patch's: saved with its routes.")
    for stick, side, _ in DIAL_SIDES:
        r.enum(dial_id(stick), f"{side.capitalize()} dial",
               lambda s=stick: DIAL_READINGS.index(modes[s]),
               lambda i, s=stick: set_mode(s, i),
               list(DIAL_READINGS), group="pad", modulatable=False,
               tip=tip.format(side, stick))

    def swap() -> None:
        left, right = r[dial_id("L")], r[dial_id("R")]
        a, b = left.value, right.value
        left.set(b)
        right.set(a)
    r.trigger("pad.dial.swap", "Swap dials", swap, group="pad", modulatable=False,
              tip="Swap the two sticks' dial readings, petal and blend.")


class MetaRegistry(Registry):
    """The meta controller's params, one set for every deck: the meta controller
    groups (`SHARED_META_GROUPS`) and the params of no part
    that only the meta controller declares (`app.restart`, the undo keys). Built by
    `build_meta`; each deck's `Registry` follows it (`Registry.follow`)
    and holds these `Param` objects by reference — a param added or removed
    here is added to or removed from every deck at once, in the order it
    came. A patch param is refused: it is a deck's."""

    # the launch readings of the sticks' dials ({"L": …, "R": …}; `gamepad.DIAL_DEFAULT`, app.py), set
    # before any deck's registry is built: where each deck's start, and so the fresh values
    # a loadable patch naming none gets. None: `DIAL_SIDES`'s defaults
    dial_launch: dict[str, str] | None = None

    def __init__(self):
        super().__init__()
        self._decks: list[Any] = []       # weak references to the following registries
        # values of analyzers the device registry does not list yet, by id
        # (`hold`): landed when the analyzer is listed (`build_meta`)
        self.held: dict[str, Any] = {}

    def hold(self, values: dict[str, Any]) -> list[str]:
        """Keep each value of `values` that is an analyzer device's
        (`is_analyzer_id`) until that analyzer is listed — the meta controller's
        tuning lands before the devices open; returns the ids it did not keep."""
        held = self.__dict__.setdefault("held", {})
        rest = []
        for pid, v in values.items():
            if is_analyzer_id(pid):
                held[pid] = v
            else:
                rest.append(pid)
        return rest

    def _follow(self, deck: Registry) -> None:
        import weakref
        self._decks.append(weakref.ref(deck))
        if self.on_air_reg is None:             # nobody named yet: the first deck, until one is
            self.on_air_reg = deck

    @property
    def decks(self) -> list[Registry]:
        """The live deck registries that follow this session, in the order
        they came."""
        live = [d for r in self._decks if (d := r()) is not None]
        if len(live) != len(self._decks):
            import weakref
            self._decks = [weakref.ref(d) for d in live]
        return live

    @property
    def on_air_reg(self) -> Registry | None:
        """The deck whose `apply` lands the meta controller's params, once a frame:
        **named** — the deck on air, which
        `Deck.build(on_air=True)` (the host's one deck today) sets — held
        weakly; until one is named, the first deck that follows. A registry
        that follows and is not the lead (a stale deck a closure still
        holds, a scratch registry in a tool) never lands them. None: no
        deck — `apply` on the meta controller itself is then the one road."""
        ref = self.__dict__.get("_lead")
        return ref() if ref is not None else None

    @on_air_reg.setter
    def on_air_reg(self, deck: Registry | None) -> None:
        import weakref
        if deck is not None and deck.meta_reg is not self:
            raise ValueError("the lead is a deck that follows this meta registry")
        self.__dict__["_lead"] = weakref.ref(deck) if deck is not None else None

    def apply(self) -> None:
        """The meta controller's params landed from the meta controller itself: under the frame's shared mark when a deck began one
        (`Registry.begin_frame` sets `landed`), so in the same frame as the
        lead's apply — before or after it — each param lands once; with no
        frame begun (no deck, a test) every one lands, as `Registry.apply`
        does. The lead's apply is the normal road; this one is for a host
        with no lead."""
        super().apply()

    def add(self, p: Param) -> Param:
        part = part_of(p)
        if part == "patch":
            raise ValueError(f"{p.id} is a performance param: a deck's, never the meta controller's")
        if part == PER_DECK_META:
            raise ValueError(f"{p.id} closes over one deck: each deck's own, never shared")
        decks = self.decks
        for d in decks:
            if p.id in d._p:
                raise ValueError(f"duplicate param id {p.id}")
        self._put(p)
        for d in decks:
            d._put(p)
        return p

    def remove(self, pid: str) -> Param | None:
        p = super().remove(pid)
        if p is not None:
            for d in self.decks:
                if d._p.get(pid) is p:
                    del d._p[pid]
                    d.serial += 1
        return p


# ---------------------------------------------------------------- builder

# what a document's numbers are measured in, beside them
UNITS_KEY = "units"
# A route's depth onto an effect's `speed` or an `amount` param
# is measured along the param's taper (`fx.retaper_of`), where a document
# from before measured it along the linear range (tools/migration/retaper.py
# converts one); this key says a document is measured along the tapers
DEPTH_UNIT, DEPTH_TAPER = "fx.depth", "taper"
UNITS = {DEPTH_UNIT: DEPTH_TAPER}
PAN_IDS = (f"{SHAPE}.position.x", f"{SHAPE}.position.y")


_attr = writes.cell


def _item(get_list, i):
    return (lambda: get_list()[i]), (lambda v: get_list().__setitem__(i, v))


# ---- the node-state store ----
# A node of an id-rule kind (`view.ID_RULE_KINDS`) keeps its state in the
# view state's one store, `ViewState.nodes`, under its id (`delay.1`), and
# its params are `<node id>.<key>` over that state (`declare_nodes`); a keyed
# node's black is clear is stored under `<node id>.key` (`view.key_state_id`),
# its knobs `<node id>.key.<knob>` (`declare_keys`). Whose a param is, is read
# off its id (`node_of_param`).
_NUMBERED_SID = re.compile(r"([a-z]+)\.([1-9][0-9]*)")
# a hands guide node's store id (`hands.1.guide`)
_GUIDE_SID = re.compile(r"hands\.[1-9][0-9]*\.guide")
_KEY_SID = ".key"


def node_store(r: Registry) -> dict[str, Any]:
    """The states the per-node params write, by the id they hang under: the
    view state's (`ViewState.nodes`, which the renderer reads once a frame),
    kept by `build_patch` as `r.node_state`; a dict of the registry's own
    for one built without a view."""
    state = getattr(r, "node_state", None)
    if not isinstance(state, dict):
        state = r.node_state = {}
    return state


def store_kind(sid: str) -> str | None:
    """The kind of the state stored under `sid`: `delay` for `delay.1`,
    `key` for a keyed node's `<node>.key`, `guide` for a hands guide's
    `hands.1.guide`; None for any other id."""
    if sid.endswith(_KEY_SID):
        return KEY_GROUP
    if _GUIDE_SID.fullmatch(sid):
        return GUIDE_KIND
    m = _NUMBERED_SID.fullmatch(sid)
    return m.group(1) if m is not None and m.group(1) in NODE_PARAMS else None


def node_ids(kind: str, sid: str) -> list[str]:
    """The params of the state stored under `sid`, of `kind`, in order:
    `node_ids("delay", "delay.2")` → `delay.2.every` …"""
    return [f"{sid}.{k}" for k in NODE_PARAMS[kind].keys]


def node_of_param(pid: str) -> str | None:
    """The store id a per-node param hangs under, read off the id —
    `delay.2.every` → `delay.2`, `acid.1.key.level` → `acid.1.key`, an
    effect's `acid.1.mix` → `acid.1` — or None for an id that is no
    per-node param."""
    effect = effect_owner(pid)
    if effect is not None:
        return effect
    head = pid.rpartition(".")[0]
    for sid in (head, pid.rsplit(".", 2)[0] if pid.count(".") >= 2 else ""):
        kind = store_kind(sid) if sid else None
        if kind is not None and pid[len(sid) + 1:] in NODE_PARAMS[kind].keys:
            return sid
    return None


def is_node_param(pid: str) -> bool:
    """Is `pid` a per-node param — one that exists only while a loadable
    patch's graph holds its node? A load sorts such ids against the graph
    it lands. A node every deck has (`NodeParams.always`: the shape's) is
    none."""
    sid = node_of_param(pid)
    if sid is None:
        return False
    kind = store_kind(sid)
    return kind is None or sid not in NODE_PARAMS[kind].always


def declare_nodes(r: Registry, kind: str, names: Iterable[str]) -> list[str]:
    """The params of every node of `kind` `names` holds, by the id rule:
    `<node id>.<key>` for each of the kind's keys (`NODE_PARAMS`), group
    `kind` or the spec's (a patch group: the loadable patch's), over the node's state in
    the store (`node_store`) — made when first declared, kept while the name
    stays (never replaced by class: after a hot reload of `view` a live state
    is the old class's, its params bound to it) — and those of every node of
    the kind no longer named dropped, with their states. A node whose params
    are only partly there is declared again, whole. Returns the ids that
    appeared or went."""
    spec = NODE_PARAMS[kind]
    group = spec.group or kind
    store = node_store(r)
    want = {spec.sid(n): n for n in dict.fromkeys(names)}
    ids = {sid: node_ids(kind, sid) for sid in want}
    keep = {pid for got in ids.values() for pid in got}
    changed: list[str] = []

    def gone(p) -> bool:
        # (a kind whose params are filed under other groups — the shape's
        # sections — is found by its node: `node_of_param`)
        if p.id in keep:
            return False
        if p.group == group:
            return True
        sid = node_of_param(p.id)
        return sid is not None and store_kind(sid) == kind and sid not in want
    for p in [p for p in r if gone(p)]:
        r.remove(p.id)
        changed.append(p.id)
    for sid in [s for s in store if store_kind(s) == kind and s not in want]:
        del store[sid]
    for sid, name in want.items():
        st = store.get(sid)
        if st is None:
            st = store[sid] = spec.state()
        if all(pid in r for pid in ids[sid]):
            continue
        for pid in ids[sid]:
            if pid in r:
                r.remove(pid)
        whole, each = spec.params, spec.param
        if whole is not None:
            whole(r, name, st)
        elif each is not None:
            for pid, key in zip(ids[sid], spec.keys, strict=True):
                each(r, name, st, pid, key)
        changed += ids[sid]
    return changed


def declare_keys(r: Registry, names: Iterable[str]) -> list[str]:
    """Black is clear's knobs on every node `names` keys (`declare_nodes`
    of the `key` kind): `<node>.key.level` 0–1 (0.02), `soft` 0–1 (0.1),
    `measure` (peak, luma), `feather` 0–32 px (0), `keep` (on), `invert`
    (off) and `ramp`, over a `KeyState` stored under `<node>.key`."""
    return declare_nodes(r, KEY_GROUP, names)


def key_ids(name: str) -> list[str]:
    """Keyed node `name`'s knobs (`delay.1` → `delay.1.key.level` …), in order."""
    return node_ids(KEY_GROUP, key_state_id(name))


def rename_keys(r: Registry, renames: dict[str, str]) -> None:
    """Keyed nodes renamed (an effect's later slots numbered down
    when one comes off): each old name's `KeyState` — its values — moves to
    its new name, and both names' knobs leave the registry, so the next
    `declare_keys` makes the new name's over the state it carries. A name
    with no state is left alone."""
    store = node_store(r)
    moved = {key_state_id(new): store.pop(key_state_id(old))
             for old, new in renames.items() if key_state_id(old) in store}
    store.update(moved)
    for name in {*renames, *renames.values()}:
        for pid in key_ids(name):
            if pid in r:
                r.remove(pid)


# ---- the switches' picks ----
SWITCH_GROUP = "switch"
# off, then the eight inputs (choice k is the input `in<k>`)
SWITCH_CHOICES = ["off", *(str(i) for i in range(1, 9))]


def switch_id(name: str) -> str:
    """The `select` param of switch node `name` (`switch.2` → `switch.2.select`)."""
    return f"{name}.select"


def _switch_param(r: Registry, name: str, st: SwitchState, pid: str, key: str) -> None:
    """A switch's `select`: an enum off / 1–8 (`SWITCH_CHOICES`), off when
    first declared, modulatable, so a route, a desk row, a macro, an LFO or a
    sequencer step drives it like any param."""
    r.enum(pid, f"{name} select", *_attr(st, "select"), SWITCH_CHOICES, group=SWITCH_GROUP,
           tip=f"Which of {name}'s eight inputs it passes on (in1 … in8), or off: "
               "the faces then show the pattern, a composite's under the ground. Only the "
               "picked input's picture is made.")


# ---- the delays' rate ----
DELAY_GROUP = "delay"
# `depth`: how many of its pictures it keeps for a stack reader
_DELAY_KEYS = ("every", "frames", "hz", "depth")


_DELAY_TIPS = {
    "every": "How often {name} takes its picture: every so many frames, so many times a "
             "second (Hz), or on the tempo — a sixteenth, an eighth, a quarter, a half, "
             "a bar, two bars, four bars. Between two it holds the last one.",
    "frames": "The frames between two pictures {name} takes, when it counts frames: 1 is "
              "every frame (last frame's picture), 3 every third, 5 every fifth — a "
              "coarser, more diffused look-back.",
    "hz": "The pictures a second {name} takes, when it runs in Hz, whatever the frame rate.",
    "depth": "How many of the pictures {name} takes it keeps, newest first, for what reads "
             "its stack — an echo (Read) or a trail (Trail). 1 is the one it shows. With "
             "its rate, how far back they reach.",
}


def _delay_param(r: Registry, name: str, st: DelayState, pid: str,
                 key: str) -> None:
    """A delay's param `key` (`every` (an enum over `DELAY_EVERY`), `frames`
    (1–`DELAY_FRAMES_MAX`), `hz` and `depth`)."""
    label = f"{name} {key}"
    tip = _DELAY_TIPS[key].format(name=name)
    got = _attr(st, key)
    if key == "every":
        r.enum(pid, label, *got, list(DELAY_EVERY), group=DELAY_GROUP, tip=tip)
    elif key == "frames":
        r.continuous(pid, label, *got, lo=1, hi=DELAY_FRAMES_MAX, integer=True,
                     fmt=lambda v: f"{int(v)}", group=DELAY_GROUP, tip=tip)
    elif key == "depth":
        # modulatable: a stack only grows (`DelayStack.ensure`),
        # so a depth driven down keeps what it holds
        r.continuous(pid, label, *got, lo=DELAY_DEPTH[0], hi=DELAY_DEPTH[1],
                     integer=True, fmt=lambda v: f"{int(v)}", group=DELAY_GROUP,
                     tip=tip)
    else:
        r.continuous(pid, label, *got, lo=DELAY_HZ[0], hi=DELAY_HZ[1],
                     fmt=lambda v: f"{v:.1f} Hz", group=DELAY_GROUP, tip=tip)


# ---- the resizes' values ----
RESIZE_GROUP = "resize"
_RESIZE_KEYS = ("size", "aspect", "fit", "filter", "crop_x", "crop_y", "crop_w", "crop_h")


_RESIZE_TIPS = {
    "size": "The long side {name} makes its picture at, in pixels: what comes after "
            "it (a delay, an effect) runs at that size.",
    "aspect": "{name}'s shape: its input's aspect, or square.",
    "fit": "How {name}'s crop is laid into its size: cover crops, contain "
           "letterboxes, stretch fills.",
    "filter": "How {name} samples its input: linear (mipmapped for a big "
              "reduction), or nearest — hard pixels.",
    "crop_x": "The centre of {name}'s crop across its input, 0 left … 1 right.",
    "crop_y": "The centre of {name}'s crop down its input, 0 top … 1 bottom.",
    "crop_w": "The width of {name}'s crop, a share of its input's.",
    "crop_h": "The height of {name}'s crop, a share of its input's.",
}


def _resize_param(r: Registry, name: str, st: ResizeState, pid: str,
                  key: str) -> None:
    """A resize's param `key` (`size` (an enum over `RESIZE_SIDES`), `aspect`, `fit` and `filter`
    (enums), and the crop (`crop_x`, `crop_y` 0–1; `crop_w`, `crop_h` 0.01–1))."""
    enums = {"size": [str(x) for x in RESIZE_SIDES], "aspect": list(RESIZE_ASPECTS),
             "fit": list(RESIZE_FITS), "filter": list(RESIZE_FILTERS)}
    label = f"{name} {key.replace('_', ' ')}"
    tip = _RESIZE_TIPS[key].format(name=name)
    if key in enums:
        r.enum(pid, label, *_attr(st, key), enums[key], group=RESIZE_GROUP, tip=tip)
    else:
        lo = 0.0 if key in ("crop_x", "crop_y") else 0.01
        r.continuous(pid, label, *_attr(st, key), lo=lo, hi=1.0,
                     group=RESIZE_GROUP, tip=tip)


# ---- the shape's pose, as a helper a point cloud's shares ----
INSTANCES_TIP = ("Synchronized copies of the geometry wired in, laid out as Layout says — "
                 "one at a time to 64, then faster to 4096. Fit frames them to the "
                 "screen. 0 draws nothing: the ground, the echoes and the effects carry "
                 "on.")


def _pose_params(r: Registry, obj, pid: Callable[[str], str], label: Callable[[str], str],
                 g: str, pan_tip: str, turn_widget: str = "slider") -> None:
    """An object's place and turn in the world — `position.x`, `.y` (world
    units, y down), `.z` (toward the default camera) and `orientation.x`,
    `.y`, `.z` (the rotation vector of its turn, radians, in the world's
    axes, y up: `world.POSE_KEYS`) — over `obj`'s `pan`, `depth` and
    `orientation` (`view.Placed`): the shape's `shape.1.position.x` … and a
    point cloud's `cloud.<n>.position.x` …, one set of ranges and words.
    `turn_widget` is how the orientation's are drawn where the panel may
    choose: "knob" is an endless ring."""
    for i, axis in enumerate("xy"):
        r.continuous(pid(f"position.{axis}"), label(f"Position {axis.upper()}"),
                     (lambda i=i: obj.pan[i]), (lambda v, i=i: _pan_put(obj, i, v)),
                     lo=-PAN_RANGE, hi=PAN_RANGE, fmt=lambda v: f"{v:+.2f}", group=g,
                     tip=pan_tip)
    r.continuous(pid("position.z"), label("Position Z"), (lambda: obj.depth),
                 (lambda v: setattr(obj, "depth", v)), lo=-PAN_RANGE, hi=PAN_RANGE,
                 fmt=lambda v: f"{v:+.2f}", group=g,
                 tip="How far toward the camera it sits, in shape radii: nearer draws larger.")
    # each wraps: the turn is a rotation vector, with no up vector to flip,
    # so tumbling over the top is just more turn
    for i, axis in enumerate("xyz"):
        r.continuous(pid(f"orientation.{axis}"), label(f"Turn {axis.upper()}"),
                     (lambda i=i: obj.orientation[i]), (lambda v, i=i: _turn_put(obj, i, v)),
                     lo=-math.pi, hi=math.pi, wrap=True, widget=turn_widget,
                     fmt=lambda v: f"{math.degrees(v):.0f}°", group=g,
                     tip=f"Its turn about the world's {axis.upper()} axis: a part of its "
                         "orientation's rotation vector (the three together are the "
                         "axis it is turned about, their length the angle).")


def _pan_put(obj, i: int, v) -> None:
    """Axis `i` of `obj.pan` to `v`, the pan written whole (a shape's is
    its pose's position, read as a new list each time)."""
    pan = list(obj.pan)
    pan[i] = v
    obj.pan = pan


def _turn_put(obj, i: int, v) -> None:
    """Part `i` of `obj.orientation` to `v`, the orientation written whole."""
    r = list(obj.orientation)
    r[i] = float(v)
    obj.orientation = r


INSTANCES_GROUP = INSTANCES_KIND


def _instances_params(r: Registry, name: str, st: InstancesState) -> None:
    """An instancing node `name`'s params over its state `st`
    (`<name>.<key>`, what `field.field` reads): how many copies, their
    layout, Fit, the spacing, a lattice's perspective, the motion, its
    amplitude and rate, its clock (`lfo.declare_clock`), and where the motion
    is in its turn (`phase`, integrated by the host: no base, never saved)."""
    g = INSTANCES_GROUP
    title = name.replace(".", " ").capitalize()
    label = lambda w: f"{title} {w.lower()}"
    r.continuous(f"{name}.count", label("Count"), *_attr(st, "count"),
                 taper=tapers.T_INSTANCES, lo=0, hi=tapers.T_INSTANCES.map(
                     tapers.T_INSTANCES.steps), integer=True,
                 fmt=lambda v: f"{int(v)} cop{'y' if int(v) == 1 else 'ies'}" if int(v) > 0
                 else "0 · nothing drawn", group=g, tip=INSTANCES_TIP)
    r.enum(f"{name}.layout", label("Layout"), *_attr(st, "layout"), INST_LAYOUT,
           group=g, tip="How the copies are laid out. Flat: a square grid, a honeycomb "
                        "growing from the centre, or one ring. 3D lattices, turned by the "
                        "geometry's orientation: cubic, body-centred cubic, face-centred "
                        "cubic, hexagonal close-packed, stacked honeycombs (hex prism) "
                        "and diamond — neighbours one cell apart in each.")
    r.toggle(f"{name}.fit", label("Fit"), *_attr(st, "fit"), group=g,
             tip="Fit the field to the screen: every copy whole, none cut by the edge. A "
                 "grid or honeycomb takes the rows and columns that suit the screen and "
                 "fills it in even cells; zooming in snaps to whole cells and panning "
                 "moves a cell at a time. A ring or a lattice is framed whole and centred.")
    r.continuous(f"{name}.spacing", label("Spacing"), *_attr(st, "spacing"),
                 lo=0.5, hi=4.0, log=True, fmt=lambda v: f"spacing {v:.2f}", group=g,
                 tip="The room between neighbours, in cells: 1 is shoulder to shoulder; "
                     "below 1 the copies overlap. With Fit on, more room makes each copy "
                     "smaller in its cell.")
    r.continuous(f"{name}.perspective", label("Perspective"), *_attr(st, "perspective"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"perspective {v:.2f}", group=g,
                 tip="A 3D lattice's own perspective: 0 every copy one size, 1 the "
                     "nearest copies drawn 2.5× the middle's. Nearer copies draw over "
                     "farther ones, which fade.")
    r.enum(f"{name}.motion", label("Motion"), *_attr(st, "motion"), INST_MOTION,
           group=g, tip="Trigonometric motion over the field of copies — each copy's phase "
                        "comes from its place in the layout, so the field moves as one "
                        "figure.")
    r.continuous(f"{name}.amplitude", label("Amplitude"), *_attr(st, "amplitude"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"amplitude {v:.2f}", group=g, widget="knob",
                 tip="How far the motion moves each copy, in cells.")
    r.continuous(f"{name}.rate", label("Rate"), *_attr(st, "rate"), lo=0.0, hi=6.0,
                 fmt=lambda v: f"rate {v:.1f}", group=g, widget="knob",
                 tip="How fast the motion turns, in radians a second.")
    declare_clock(r, name, title, lambda key: _attr(st, key), g)
    # where the motion is in its turn: moved by the host every frame, so no
    # base (no undo step, no dirty dot) and never saved, but a modulation
    # target — a lane adds a phase offset on top of the integrator
    r.continuous(f"{name}.phase", label("Phase"), *_attr(st, "phase"), lo=0.0,
                 hi=float(INST_PERIOD), wrap=True, widget="knob",
                 fmt=lambda v: f"phase {v:.2f}", group=g,
                 persist=False, tip="Where the motion is in its turn right now.")
    r.continuous(f"{name}.levels", label("Levels"), *_attr(st, "levels"), lo=1,
                 hi=LEVELS_MOST, integer=True,
                 fmt=lambda v: "1 level · not nested" if int(v) <= 1 else f"{int(v)} levels",
                 group=g,
                 tip="Nest the field in itself: this many of it about its centre, each "
                     "smaller than the one outside it by Ratio. One copy nests a shape "
                     "inside itself; a grid or a lattice nests the whole field. 1 is the "
                     "field alone.")
    r.continuous(f"{name}.ratio", label("Ratio"), *_attr(st, "ratio"),
                 lo=RATIO_LEAST, hi=RATIO_MOST,
                 fmt=lambda v: f"ratio {v:.3f}", group=g,
                 tip="Each level's size against the one outside it.")
    r.continuous(f"{name}.dive", label("Dive"), *_attr(st, "dive"), lo=-4.0, hi=4.0,
                 fmt=lambda v: f"dive {v:+.2f}/{'s' if st.clock == CLOCK_FREE else 'cyc'}", group=g, widget="knob",
                 tip="How fast the view falls into the nest: levels a second while the "
                     "clock is free, levels a cycle while synced. Each level grows into "
                     "the place of the one outside it, without end. Negative climbs out.")
    # where the dive is: integrated by the host like `phase`
    r.continuous(f"{name}.depth", label("Depth"), *_attr(st, "depth"), lo=0.0, hi=1.0,
                 wrap=True, widget="knob", fmt=lambda v: f"depth {v:.2f}", group=g,
                 persist=False, tip="Where the dive is between one level and the next.")


# ---- the point clouds' values ----
CLOUD_GROUP = "cloud"
_CLOUD_LOOK = ("size", "scale", "bright", "colors")
_CLOUD_TURN = ("position.x", "position.y", "position.z", "orientation.x", "orientation.y",
               "orientation.z")
_CLOUD_KEYS = (*_CLOUD_LOOK, *_CLOUD_TURN)


class NodePad(NamedTuple):
    """Params of one node kind that its side pane draws as one pad
    (`ui_fields.pad`): their keys after the node's name, the pad's label,
    and the axes in `flip`."""
    keys: tuple[str, ...]
    label: str
    flip: str = ""


# the pads a render node kind's pane draws, by the kind its name carries
# (`graphview.kind_of`: `cloud` for `cloud.2`)
NODE_PADS: dict[str, tuple[NodePad, ...]] = {
    "cloud": (NodePad(("position.x", "position.y"), "Position", PAN_FLIP),),
}


# ---- the shape node's params ----
# `shape.1.<key>` over its `ShapeState` (`ViewState.nodes`), in four
# sections — its look, its spin, its placement, its faces' picture map — that
# `build_patch` declares in the registry's order, the copies' and the
# media channels' between them (the order a save writes `values` in), and
# `declare_nodes` all at once (`NODE_PARAMS["shape"]`)
_SHAPE_KEYS = ("form", "bright", "speed", "clock", "division", "lfo", "depth4", *(f"plane.{n}" for n in PLANE_NAMES),
               "points", "lines", "points_alpha", "lines_alpha", "screen_strokes",
               "morph", "morph_mode", "morph_time", "frac_detail", "frac_far", "frac_near", "frac_dive", "frac_top",
               "frac_additive",
               "faces", "faces_opacity", "three_d", "rotate",
               *(f"rate.{n}" for n in PLANE_NAMES), *(f"phase.{n}" for n in PLANE_NAMES),
               "reset_w", "scale", "position.x", "position.y", "position.z", "orientation.x",
               "orientation.y", "orientation.z", "reset",
               "face_map", "face_inputs", "face_turn", "face_settle")


def _shape_look(r: Registry, st: ShapeState, sid: str = SHAPE) -> None:
    """The shape's look: which shape (`form`), its brightness, speed and 4D
    depth, the planes that spin, its points, lines and their opacities,
    the strokes' space, the fractal section, its faces, the 3D switch and
    the spin's play switch (`rotate`)."""
    g = "view"
    fmt_speed = lambda x: "stop" if x <= 0 else f"{x:.3f}" if x < 1 else f"{x:.2f}"
    r.enum(f"{sid}.form", "Shape", *_attr(st, "form"), [s.name for s in SHAPES],
           group=g)
    r.continuous(f"{sid}.bright", "Brightness", *_attr(st, "bright"),
                 taper=tapers.T_BRIGHT, fmt=tapers.fmt_gain, group=g)
    r.continuous(f"{sid}.speed", "Speed", *_attr(st, "speed"),
                 taper=tapers.T_SPEED, fmt=fmt_speed, group=g, widget="knob")
    declare_clock(r, sid, "Spin", lambda key: _attr(st, key), g)
    r.continuous(f"{sid}.depth4", "4D depth", *_attr(st, "depth4"),
                 taper=tapers.T_DEPTH, fmt=lambda x: f"{x:.2f}", group=g)
    for p, name in enumerate(PLANES):
        r.toggle(f"{sid}.plane.{name}", name, *_item(lambda: st.planes, p), group=g,
                 tip=f"Rotate in the {name} plane")
    r.toggle(f"{sid}.points", "Points", *_attr(st, "points"), group=g)
    r.toggle(f"{sid}.lines", "Lines", *_attr(st, "lines"), group=g)
    # A mix on each of the two layers, at 1 (the picture unmixed);
    # patch params, modulatable
    r.continuous(f"{sid}.points_alpha", "Points opacity", *_attr(st, "points_alpha"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"points {v:.2f}", group=g,
                 tip="The points' opacity: 1 draws them as they always were, 0 not at all.")
    r.continuous(f"{sid}.lines_alpha", "Lines opacity", *_attr(st, "lines_alpha"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"lines {v:.2f}", group=g,
                 tip="The lines' opacity: 1 draws them as they always were, 0 not at all.")
    # Off: strokes in world space, × the zoom; on: screen space, a fixed
    # pixel weight. A performance switch like shape.1.lines: in the loadable patch,
    # routable and modulatable
    r.toggle(f"{sid}.screen_strokes", "Screen strokes", *_attr(st, "screen_strokes"),
             group=g,
             tip="Off: the edges and the dots are drawn in world space — they grow and "
                 "shrink with the shape as you zoom. On: screen space — they keep the "
                 "same pixel weight whatever the zoom.")
    r.toggle(f"{sid}.morph", "Morph", *_attr(st, "morph"), group=g,
             tip="On: a change of shape carries the old shape to the new one, easing out, "
                 "over the morph time, the way the morph mode says. Off: the new shape is "
                 "there at once. A fractal never morphs.")
    r.enum(f"{sid}.morph_mode", "Morph mode", *_attr(st, "morph_mode"), MORPH_MODES, group=g,
           tip="Vertices: each corner of the old shape travels to a corner of the new one, "
               "the lines staying joined, the old wireframe fading out as the new one "
               "grows out of it. Points: a cloud of points along the old shape's lines "
               "flies to the new shape's lines (shown only while Points is on).")
    r.continuous(f"{sid}.morph_time", "Morph time", *_attr(st, "morph_time"), lo=0.05,
                 hi=5.0, log=True, fmt=lambda x: f"{x:.2f} s", group=g,
                 tip="How long a morph takes from the old shape to the new one.")
    # The fractal section: what a fractal draws, the look's own —
    # persisted params, so undo, the dirty dot and a patch export hold them, but
    # a loadable patch writes them in the shape's state, under its `fractal`
    # key, only for a fractal (`loadable.FRACTAL_KEY`), never in its values
    r.continuous(f"{sid}.frac_detail", "Detail", *_attr(st, "frac_detail"), lo=0.35, hi=3.0,
                 log=True, fmt=lambda v: f"{v:.2f}×", group=g,
                 tip="A fractal only. How much detail it shows: higher splits each cell "
                     "smaller on screen, so more cells and more edges (up to the frame's "
                     "budget, then coarser); lower, fewer. 1 is the fractal's own.")
    r.continuous(f"{sid}.frac_far", "Reach", *_attr(st, "frac_far"), lo=-1.5, hi=2.0,
                 fmt=lambda v: f"{v:+.2f} oct", group=g,
                 tip="A fractal only. How far into it cells are drawn, in octaves of "
                     "distance past its own reach: up, deeper and denser; down, only "
                     "what is near. 0 is the fractal's own.")
    r.continuous(f"{sid}.frac_near", "Near", *_attr(st, "frac_near"), lo=-1.0, hi=1.0,
                 fmt=lambda v: f"{v:+.2f} oct", group=g,
                 tip="A fractal only. How near the eye a cell comes before it dissolves, in "
                     "octaves: up, cells pass closer; down, they fade sooner. 0 is the "
                     "fractal's own.")

    # A fractal's dive rate, levels a second (× 1 / ratio
    # each), signed — a velocity on the shape's scale that `fractal.step` integrates
    # and re-roots, so an LFO, a hand or a knob on it dives without end. Saved
    # and routable as the section's others are (`loadable.FRACTAL_KEY`)
    r.continuous(f"{sid}.frac_dive", "Dive", *_attr(st, "frac_dive"), lo=-2.0, hi=2.0,
                 fmt=lambda v: f"{v:+.2f} levels/s", group=g,
                 tip="A fractal only. Dives in (up) or climbs out (down), in levels a "
                     "second, about the middle of the screen, for as long as it is "
                     "set: route an LFO, a hand or a knob to it. Climbing out stops at "
                     "the whole shape. 0 holds still.")

    def to_the_top() -> None:
        # (as Reset view's scale and position, the turn left alone)
        fractal.leave(st)         # the dive's own place and turn go with it
        st.zoom, st.pan = 1.0, [0.0, 0.0]

    r.trigger(f"{sid}.frac_top", "To the top", to_the_top, group=g,
              tip="A fractal only. Out of every cell at once: the whole shape, centred, "
                  "at zoom 1 — its turn kept.")
    r.toggle(f"{sid}.frac_additive", "Additive", *_attr(st, "frac_additive"), group=g,
             persist=False, modulatable=False,
             tip="A fractal only. Off: its lines and faces are sorted far to near on "
                 "the CPU, as every shape's are. On: its cells are drawn on the GPU, "
                 "unsorted, and add up where they overlap.")
    r.toggle(f"{sid}.faces", "Faces", *_attr(st, "faces"), group=g,
             tip="Translucent fills on the true 2-faces, under the wireframe. "
                 "First build per shape takes a moment (extraction is cached).")
    r.continuous(f"{sid}.faces_opacity", "Faces opacity", *_attr(st, "faces_opacity"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"faces {v:.2f}", group=g,
                 tip="The faces' opacity: 0 the faint see-through fill, up to 1 opaque. "
                     "Opaque faces hide what is behind them — the far faces, lines and "
                     "points — and show their pattern as colour.")
    r.toggle(f"{sid}.three_d", "3D", *_attr(st, "three_d"), group=g,
             tip="Hold the fourth dimension: a 4D shape keeps the 4D pose it has and "
                 "turns on as a rigid 3D body (XY, XZ, YZ); the W planes stop until it goes "
                 "off, and the shape goes on in 4D from where it is. A 3D shape has no W "
                 "planes either way.")
    r.toggle(f"{sid}.rotate", "Rotate", *_attr(st, "playing"), group=g)


def _shape_spin(r: Registry, st: ShapeState, sid: str = SHAPE) -> None:
    """The shape's spin: each plane's rate and phase, and the 4D spin's reset."""
    # rate multiplies dt·speed·RATE[p]; signed so a lane can spin a plane
    # backwards, and as wide as the reference's plane drive (ROT_RATE_MAX).
    # phase is the plane's integrated angle, folded to one turn: not a base
    # (it moves every frame: no undo step, no dirty dot) but a modulation
    # target — a lane adds a phase offset on top of the integrator, a write
    # turns the spin on that plane by the difference (`ShapeState.set_phase`).
    # A loadable patch saves the spin's orientation all the same, in the
    # shape's state (`ShapeState.saved_spin`), and its load sets it there.
    g = "rot"
    fold = lambda a: math.remainder(a, 2 * math.pi)   # ±π stay put, the rest folds
    for p, name in enumerate(PLANES):
        r.continuous(f"{sid}.rate.{name}", f"{name} rate", *_item(lambda: st.rate, p),
                     lo=-ROT_RATE_MAX, hi=ROT_RATE_MAX, fmt=lambda v: f"{v:+.2f}×", group=g, widget="knob",
                     tip=f"Rotation rate multiplier for the {name} plane; negative reverses. "
                         "Route an audio lane here (routing.py) to drive the plane.")
    for p, name in enumerate(PLANES):
        r.continuous(f"{sid}.phase.{name}", f"{name} phase",
                     (lambda p=p: fold(st.phase(p))),
                     (lambda v, p=p: st.set_phase(p, v)),
                     lo=-math.pi, hi=math.pi, wrap=True,
                     fmt=lambda v: f"{math.degrees(v):.0f}°", group=g, persist=False,
                     widget="knob",
                     tip=f"Where the {name} plane is in its turn right now.")

    # the 4D spin back to its origin (the pad's right-stick click):
    # the W planes' rates to 0 through their params (a modulated rate's base
    # too) and the spin's W turn undone (`ShapeState.reset_w`)
    w_planes = [name for name in PLANES if name.endswith("W")]

    def reset_w():
        for name in w_planes:
            r[f"{sid}.rate.{name}"].set(0.0)
        st.reset_w()

    r.trigger(f"{sid}.reset_w", "Reset 4D spin", reset_w, group=g,
              tip="Stop the XW, YW and ZW planes (rate 0) and turn them back to 0°: "
                  "the shape's 4D pose at its origin. The other planes keep turning.")


# the shape's placement's group: its scale, turn, position and reset
SHAPE_PLACE_GROUP = "transform"


def _shape_place(r: Registry, st: ShapeState, sid: str = SHAPE) -> None:
    """The shape's placement: its scale, turn and position (its pose), and
    the reset of its spin and placement."""
    g = SHAPE_PLACE_GROUP
    # the field of thousands needs far more zoom-out than one shape did: a
    # 4096-copy grid at spacing 4 stands 184 screens tall, and 0.005 frames
    # it. The ends are geometric about 1×, so the knob's middle,
    # a fader at noon and a level hand all sit at 1× — and the range's span
    # (log: 0.005 … 200, 15.3 octaves) is the unit a push's depth is measured
    # in
    r.continuous(f"{sid}.scale", "Scale", *_attr(st, "zoom"), lo=0.005, hi=200.0, log=True,
                 fmt=lambda v: f"{v:.2f}×" if v >= 0.1 else f"{v:.3f}×", group=g)
    # the scale, the position and the orientation are the shape's pose
    # (`view.Placed`, what the world places it by) — the hands stay where the
    # performer is and only the shape grows, moves or turns. The position is
    # in world units, the shape's unit circumradius (y positive down). The
    # position and the turn are declared by the one helper a point cloud's
    # pose is
    _pose_params(r, st, lambda k: f"{sid}.{k}", lambda w: w, g,
                 "Where the shape sits in the world, in shape radii (the shape's own "
                 "size): x right, y down. The hands do not move.", turn_widget="knob")

    def reset_view():
        fractal.leave(st)         # back out of a self-similar shape (fractal.py)
        st.ang = [0.0] * 6
        st.orientation = [0.0, 0.0, 0.0]
        st.zoom, st.pan, st.depth = 1.0, [0.0, 0.0], 0.0

    r.trigger(f"{sid}.reset", "Reset view", reset_view, group=g,
              tip="Reset rotation phases, turn, zoom and pan.")


def _shape_face_map(r: Registry, st: ShapeState, sid: str = SHAPE) -> None:
    """How the shape's faces show a picture wired into them (`face_map`), and
    how several spread over them (`face_inputs`)."""
    r.enum(f"{sid}.face_map", "Faces show", *_attr(st, "face_map"), FACE_MAPS, group="view",
           tip="How a picture wired into the faces sits on the shape: per face, every "
               "face carries the whole picture and it turns with the shape; screen, "
               "the faces are windows onto one picture that stays still while the "
               "shape moves across it.")
    r.enum(f"{sid}.face_inputs", "Face inputs", *_attr(st, "face_inputs"), FACE_SPREADS,
           group="view",
           tip="How the pictures wired into faces, faces2, faces3 and faces4 spread over "
               "the faces: all, the first on every face; alternate, the first two on "
               "alternate faces; cycle, every wired picture in turn.")
    r.enum(f"{sid}.face_turn", "Face turn", *_attr(st, "face_turn"), FACE_TURNS,
           group="view",
           tip="Fixed: each face's picture is fixed to the face and turns with it. "
               "Upright: every face's picture reads upright on screen, so faces that "
               "trade places show it the same way up, but it turns on a face as the "
               "shape spins. Hand-off: a face that is seen keeps its picture fixed; "
               "a dim or inner face turns, unseen, to match the faces that are seen, "
               "so it arrives lined up when it comes to the front.")
    r.continuous(f"{sid}.face_settle", "Hand-off settle", *_attr(st, "face_settle"),
                 lo=0.05, hi=5.0, log=True, fmt=lambda x: f"{x:.2f} s", group="view",
                 tip="How long a hidden face takes to turn most of the way to match "
                     "the seen faces (hand-off only).")


def _shape_params(r: Registry, name: str, st: ShapeState) -> None:
    """The shape node's params, every section in order (`_SHAPE_KEYS`)."""
    _shape_look(r, st, name)
    _shape_spin(r, st, name)
    _shape_place(r, st, name)
    _shape_face_map(r, st, name)


# ---- the composites' under alpha ----
COMPOSITE_GROUP = "composite"
# the faces pattern node's params, `pattern.1.<key>` (`_pattern_params`), in order
PATTERN_GROUP = PATTERN_KIND
PATTERN_KEYS = ("mode", "mix", "clock", "division", "lfo", "media_alpha", "media_scale", "media_path", "media_amp",
                "media_rate", *(f"mod.{k}" for k in range(N_MOD)))


# ---- the media channels ----
# `channel.<c>.*`, one set a channel the patch has (`view.node_owner` reads
# `channel.a` off `channel.a.rate`): the bin entry on it, how it fits a frame,
# its transport and its sound — all performance, all routable; the bins
# themselves are the loadable patch's `media` section
CHANNEL_GROUP = "channel"
_CHANNEL_ID = re.compile(rf"channel\.[{media_channels.CHANNELS}]\.[a-z]+")


def is_channel_id(pid: str) -> bool:
    """Is `pid` a media channel's param (`channel.b.rate`) — one that exists
    only while the loadable patch has that channel?"""
    return bool(_CHANNEL_ID.fullmatch(pid))


def _declare_channel(r: Registry, c: str, ch) -> None:
    g, pre = CHANNEL_GROUP, f"{CHANNEL_GROUP}.{c}"
    fmt_rate = lambda v: "hold" if v == 0 else f"×{v:.2f}"
    r.continuous(f"{pre}.slot", f"{c.upper()} slot", *_attr(ch, "slot"),
                 lo=0, hi=media_channels.BIN - 1, integer=True,
                 fmt=lambda v: f"slot {int(v) + 1}", group=g,
                 tip="Which of the channel's sixteen bin entries is on it; an empty "
                     "entry, or a source not on this Mac, is black.")
    r.enum(f"{pre}.fit", f"{c.upper()} fit", *_attr(ch, "fit"),
           list(media_channels.FITS), group=g,
           tip="How the picture fills a frame of another shape: cover crops, "
               "contain letterboxes, stretch distorts.")
    r.continuous(f"{pre}.rate", f"{c.upper()} rate", *_attr(ch, "rate"),
                 lo=-4.0, hi=4.0, fmt=fmt_rate, group=g,
                 tip="× the clip's own speed; negative plays backwards, 0 holds. "
                     "On a live feed, 0 freezes the frame.")
    r.continuous(f"{pre}.pos", f"{c.upper()} position", *_attr(ch, "pos"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"pos {v:.3f}", group=g,
                 tip="The scrub: while it moves the playhead is put there; when it "
                     "rests the clip plays on at the rate from where it was left.")
    r.continuous(f"{pre}.jog", f"{c.upper()} jog", *_attr(ch, "jog"),
                 lo=-1.0, hi=1.0, fmt=lambda v: f"jog {v:+.2f}", group=g,
                 tip="A push of playhead speed that coasts back to the rate, like a "
                     "platter spun and let go — learn a relative encoder (the cue "
                     "knob) to it.")
    r.enum(f"{pre}.loop", f"{c.upper()} loop", *_attr(ch, "loop"), list(MEDIA_LOOPS),
           group=g, tip="At the clip's end: loop, play back (pingpong), or hold the "
                        "last frame (once).")
    r.toggle(f"{pre}.audio", f"{c.upper()} audio", *_attr(ch, "play_audio"), group=g,
             tip="Play the video's own sound, read at the playhead. Other rates, "
                 "reverse and a scrub sound like tape; 0 is silent.")
    r.continuous(f"{pre}.gain", f"{c.upper()} gain", *_attr(ch, "gain"),
                 taper=tapers.T_MEDIA_GAIN, fmt=tapers.fmt_level, group=g,
                 tip="The channel's sound level, off to +6 dB; unity at the notch.")


def declare_channels(r: Registry, letters: Iterable[str]) -> list[str]:
    """The media channels the patch has, by letter: the deck's `Channels`
    made to hold exactly those (`Channels.hold`: a dropped one's source to
    the closer), each new one's `channel.<c>.*` declared, each dropped one's
    removed. Returns the ids that appeared or went."""
    media = getattr(r, "media", None)
    if media is None:
        return []
    media.hold(letters)
    changed: list[str] = []
    for p in [p for p in r if is_channel_id(p.id)
              and p.id.split(".")[1] not in media.channels]:
        r.remove(p.id)
        changed.append(p.id)
    for c, ch in media.channels.items():
        if f"{CHANNEL_GROUP}.{c}.slot" in r:
            continue
        before = {p.id for p in r}
        _declare_channel(r, c, ch)
        changed += [p.id for p in r if p.id not in before]
    return changed


# ---- the cameras: each `camera.<n>` a world object a scene sees through ----
CAMERA_GROUP = CAMERA_KIND
# its params, `camera.<n>.<key>` (`_camera_params`), in order: its projection,
# the orbit that writes its pose, then flight, the other strategy that writes it
CAMERA_KEYS = ("fov", "distance", "yaw", "pitch", "target.x", "target.y", "target.z",
               "fly", "fly.roll", "fly.pitch", "fly.yaw", "fly.throttle", "fly.brake",
               "fly.level", "fly.recall")
# the orbit's pitch stops short of straight up or down: it orbits with y up
CAMERA_PITCH_MOST = 1.55
# the orbit's target's reach, world units (the shape's position's)
CAMERA_TARGET_RANGE = 12.0


def _orbit_cell(st: CameraState, get, put):
    """A param's cell over camera `st`'s orbit: a write moves the orbit and
    the orbit writes the camera's pose (`CameraState.aim`)."""
    def write(v) -> None:
        put(st.orbit, v)
        st.aim()
    return (lambda: get(st.orbit)), write


def _target_cell(st: CameraState, i: int):
    def put(o, v) -> None:
        at = list(o.target)
        at[i] = float(v)
        o.target = at
    return _orbit_cell(st, lambda o: o.target[i], put)


def _camera_params(r: Registry, name: str, st: CameraState) -> None:
    """Camera node `name`'s params over its state `st` (`<name>.<key>`):
    its field of view, the orbit that places it — how far from its
    target it stands, its yaw and pitch about it, and the target — and its
    flight (`_flight_params`). Group
    `camera`, the loadable patch's, modulatable: a lane on the field of view
    breathes the framing. The fov's taper is linear, the distance's log."""
    g = CAMERA_GROUP
    n = name.rpartition(".")[2]
    r.continuous(f"{name}.fov", f"Camera {n} field of view", *_attr(st, "fov"),
                 lo=EYE_FOV_RANGE[0], hi=EYE_FOV_RANGE[1],
                 fmt=lambda v: f"{v:.1f}°", group=g,
                 tip="How wide the camera sees, across the shorter side of the picture. "
                     f"Wider shows more of the world, smaller; {EYE_FOV:.1f}° is the "
                     "default camera's.")
    r.continuous(f"{name}.distance", f"Camera {n} distance",
                 *_orbit_cell(st, lambda o: o.distance, lambda o, v: setattr(o, "distance", v)),
                 lo=EYE_DISTANCE_RANGE[0], hi=EYE_DISTANCE_RANGE[1], log=True,
                 fmt=lambda v: f"{v:.2f}", group=g,
                 tip="How far the camera stands from its target, in shape radii. Nearer: "
                     f"a stronger perspective and a bigger picture. {EYE_DISTANCE:.2f} is "
                     "the default camera's.")
    r.continuous(f"{name}.yaw", f"Camera {n} yaw",
                 *_orbit_cell(st, lambda o: o.yaw, lambda o, v: setattr(o, "yaw", v)),
                 lo=-math.pi, hi=math.pi, wrap=True, widget="knob",
                 fmt=lambda v: f"{math.degrees(v):.0f}°", group=g,
                 tip="Where the camera stands round its target, still looking at it: 0° in "
                     "front. Turns the camera, not the shape (the shape's own turn is "
                     "shape.1.orientation.*).")
    r.continuous(f"{name}.pitch", f"Camera {n} pitch",
                 *_orbit_cell(st, lambda o: o.pitch, lambda o, v: setattr(o, "pitch", v)),
                 lo=-CAMERA_PITCH_MOST, hi=CAMERA_PITCH_MOST, widget="knob",
                 fmt=lambda v: f"{math.degrees(v):.0f}°", group=g,
                 tip="How high the camera stands over its target, looking at it: 0° level; "
                     "up to just short of straight down.")
    for i, axis in enumerate("xyz"):
        r.continuous(f"{name}.target.{axis}", f"Camera {n} target {axis}",
                     *_target_cell(st, i), lo=-CAMERA_TARGET_RANGE, hi=CAMERA_TARGET_RANGE,
                     fmt=lambda v: f"{v:+.2f}", group=g,
                     tip="The point the camera orbits and looks at, in world units (shape "
                         "radii): x right, y up, z toward the default camera. 0 is the "
                         "world's centre.")
    _flight_params(r, name, st)


def _control_cell(st: CameraState, key: str, cast):
    """A param's cell over camera `st`'s flight controls' `key`."""
    return (lambda: getattr(st.controls, key)), (lambda v: setattr(st.controls, key, cast(v)))


# the flight stick's three turns: (key, word, what +1 does)
_FLY_TURNS = (("roll", "roll", "rolls right"), ("pitch", "pitch", "lifts the nose"),
              ("yaw", "yaw", "swings the nose right"))


def _flight_params(r: Registry, name: str, st: CameraState) -> None:
    """Camera node `name`'s flight (`view.CameraState.fly_mode`): the mode,
    the stick's roll, pitch and yaw (−1…1, momentary: never saved), the
    throttle lever (saved) and the brake (never saved), and the two assists,
    wings level (saved) and the recall (never saved). Every one an ordinary
    param, so any controller flies it by a route."""
    g = CAMERA_GROUP
    n = name.rpartition(".")[2]
    r.toggle(f"{name}.fly", f"Camera {n} fly", lambda: st.fly, st.fly_mode, group=g,
             tip="Fly the camera through the world, roll, pitch and yaw and a throttle, "
                 "inside a sphere round what its scenes draw that it cannot leave. Off: "
                 "the orbit places it.")
    for key, word, does in _FLY_TURNS:
        r.continuous(f"{name}.fly.{key}", f"Camera {n} fly {word}",
                     *_control_cell(st, key, float), lo=-1.0, hi=1.0,
                     fmt=lambda v: f"{v:+.2f}", group=g, persist=False,
                     tip=f"The flight stick's {word}, −1 to 1: +1 {does} at full rate, 0 holds. "
                         "A stick or a tilt routed here flies it.")
    r.continuous(f"{name}.fly.throttle", f"Camera {n} fly throttle",
                 *_control_cell(st, "throttle", float), lo=0.0, hi=1.0, group=g,
                 tip="The speed asked for: 0 the slowest the camera flies (it never stops), "
                     "1 the fastest.")
    r.continuous(f"{name}.fly.brake", f"Camera {n} fly brake",
                 *_control_cell(st, "brake", float), lo=0.0, hi=1.0, group=g, persist=False,
                 tip="Takes the speed back toward the slowest: 1 all the way.")
    r.toggle(f"{name}.fly.level", f"Camera {n} fly level", *_control_cell(st, "level", bool),
             group=g, tip="The wings level themselves whenever the roll is centred.")
    r.toggle(f"{name}.fly.recall", f"Camera {n} fly recall", *_control_cell(st, "recall", bool),
             group=g, persist=False,
             tip="Turns the camera back toward the middle of its sphere and levels it, "
                 "until it is near the middle.")


# ---- the mattes' values ----
MATTE_GROUP = "matte"
# `matte.<n>.from` is the param; its state's field is `source` (`from` is a keyword)
# `ramp` is the key's
_MATTE_KEYS = ("from", "key", "soft", "invert", "feather", "hue", "sat", "ramp")
_MATTE_ATTR = {"from": "source"}


_MATTE_TIPS = {
    "from": "What makes a pixel of {name}'s picture pass: its brightness (luma), its "
            "own coverage (alpha), how near its colour is to {name}'s hue (chroma), or "
            "its brightest channel (peak, as a key measures).",
    "key": "Where a pixel of {name}'s picture starts to pass, 0–1: at or past it, it "
           "passes.",
    "soft": "The width of {name}'s edge either side of the key: 0 is hard, pass or not.",
    "invert": "{name} passes what it would not, and the other way round.",
    "feather": "A blur of {name}'s mask, in pixels: 0 keeps the edge as the key makes it.",
    "hue": "The colour {name} keys on in chroma, round the wheel (0 red, 0.33 green, "
           "0.67 blue).",
    "sat": "How saturated the colour {name} keys on in chroma is: 0 keys the greys.",
    "ramp": "How {name}'s soft edge runs from not passing to passing: smooth (a gentle "
            "S), or linear (a straight line — brightness as coverage, as a key's).",
}


def _matte_param(r: Registry, name: str, st: MatteState, pid: str,
                 key: str) -> None:
    """A matte's param `key` (`from` (an enum over `MATTE_FROM`), `key` 0–1, `soft` 0–0.5,
    `invert`, `feather` 0–32 px and the chroma key's `hue` and `sat` (0–1))."""
    label = f"{name} {key}"
    tip = _MATTE_TIPS[key].format(name=name)
    got = _attr(st, _MATTE_ATTR.get(key, key))
    if key == "from":
        r.enum(pid, label, *got, list(MATTE_FROM), group=MATTE_GROUP, tip=tip)
    elif key == "ramp":
        r.enum(pid, label, *got, list(KEY_RAMPS), group=MATTE_GROUP, tip=tip)
    elif key == "invert":
        r.toggle(pid, label, *got, group=MATTE_GROUP, tip=tip)
    else:
        hi = {"soft": 0.5, "feather": MATTE_FEATHER}.get(key, 1.0)
        r.continuous(pid, label, *got, lo=0.0, hi=hi, group=MATTE_GROUP, tip=tip)


# ---- the cuts' values ----
CUT_GROUP = "cut"
_CUT_KEYS = ("invert", "amount")


_CUT_TIPS = {
    "invert": "{name} keeps the hole and cuts the rest: the picture shows where the mask "
              "does not pass.",
    "amount": "How far {name} cuts, 0–1: 1 cuts to nothing where the mask does not pass, "
              "0.5 dims it by half, 0 leaves the picture whole.",
}


def _cut_param(r: Registry, name: str, st: CutState, pid: str,
               key: str) -> None:
    """A cut's param `key` (`invert` (off) and `amount` 0–1 (1))."""
    label = f"{name} {key}"
    tip = _CUT_TIPS[key].format(name=name)
    got = _attr(st, key)
    if key == "invert":
        r.toggle(pid, label, *got, group=CUT_GROUP, tip=tip)
    else:
        r.continuous(pid, label, *got, lo=0.0, hi=1.0, group=CUT_GROUP, tip=tip)


# ---- the hand masks' values ----
HANDMASK_GROUP = "handmask"
_HANDMASK_KEYS = ("grow", "feather", "invert")


_HANDMASK_TIPS = {
    "grow": "Pushes {name}'s polygon out by this many pixels, or pulls it in (negative).",
    "feather": "The width of {name}'s soft edge, in pixels: 0 keeps a crisp edge.",
    "invert": "{name} passes outside the hands' polygon instead of inside it.",
}


def _handmask_param(r: Registry, name: str, st: HandMaskState, pid: str,
                    key: str) -> None:
    label = f"{name} {key}"
    tip = _HANDMASK_TIPS[key].format(name=name)
    got = _attr(st, key)
    if key == "invert":
        r.toggle(pid, label, *got, group=HANDMASK_GROUP, tip=tip)
    elif key == "grow":
        r.continuous(pid, label, *got, lo=-HANDMASK_GROW, hi=HANDMASK_GROW,
                     group=HANDMASK_GROUP, tip=tip)
    else:
        r.continuous(pid, label, *got, lo=0.0, hi=HANDMASK_FEATHER,
                     group=HANDMASK_GROUP, tip=tip)


# ---- the body masks' values ----
BODYMASK_GROUP = "bodymask"
_BODYMASK_KEYS = ("quad", "body", "grow", "feather", "invert")


_BODYMASK_TIPS = {
    "quad": "Which of the body's joints {name}'s polygon joins: both hands and both feet, "
            "the shoulders and hips, the hands and shoulders, or the head, hands and feet.",
    "body": "Whose body {name} follows: the first person Apple Vision finds in the Kinect v2's "
            "picture (the one found in the most frames), or the skeleton fitted to the cloud. "
            "A Kinect that finds no people (the 360) gives its fitted skeleton either way.",
    "grow": "Pushes {name}'s polygon out by this many pixels, or pulls it in (negative).",
    "feather": "The width of {name}'s soft edge, in pixels: 0 keeps a crisp edge.",
    "invert": "{name} passes outside the body's polygon instead of inside it.",
}


def _bodymask_param(r: Registry, name: str, st: BodyMaskState, pid: str,
                    key: str) -> None:
    """A body mask's param `key` (`quad` (an enum over `BODYMASK_QUADS`' names), `body`
    (an enum over `BODYMASK_BODIES`' words), `grow`
    ±`BODYMASK_GROW` px, `feather` 0–`BODYMASK_FEATHER` px and `invert`)."""
    label = f"{name} {key}"
    tip = _BODYMASK_TIPS[key].format(name=name)
    got = _attr(st, key)
    if key == "quad":
        r.enum(pid, label, *got, [q for q, _ in BODYMASK_QUADS], group=BODYMASK_GROUP,
               tip=tip)
    elif key == "body":
        r.enum(pid, label, *got, [w for w, _ in BODYMASK_BODIES], group=BODYMASK_GROUP,
               tip=tip)
    elif key == "invert":
        r.toggle(pid, label, *got, group=BODYMASK_GROUP, tip=tip)
    elif key == "grow":
        r.continuous(pid, label, *got, lo=-BODYMASK_GROW, hi=BODYMASK_GROW,
                     group=BODYMASK_GROUP, tip=tip)
    else:
        r.continuous(pid, label, *got, lo=0.0, hi=BODYMASK_FEATHER,
                     group=BODYMASK_GROUP, tip=tip)


# ---- black is clear, on any picture node ----
KEY_FEATHER = MATTE_FEATHER         # the most px a key's feather blurs by (masks.MAX_FEATHER)
# `<node>.key.<k>`: the knobs of a node the loadable patch's graph keys
# (`"keys"`), in the panel's order
_KEY_KEYS = KEY_KNOBS
_KEY_WORDS = {"level": "clear level", "soft": "clear softness", "measure": "clear measure",
              "feather": "clear feather", "keep": "keep colour", "invert": "white is clear",
              "ramp": "clear ramp"}
_KEY_TIPS = {
    "level": "Black is clear on {name}: at or below this brightness a pixel is clear.",
    "soft": "How far above the level a pixel of {name} takes to become solid: 0 a hard "
            "edge, higher a gentler one. Pure black is always clear.",
    "measure": "What counts as bright in {name}: peak, the largest of red, green and blue "
               "(a saturated colour stays); luma, the eye's brightness (a deep blue goes "
               "with the black).",
    "feather": "Blurs {name}'s clear edge by this many pixels. Three passes more while "
               "above 0.",
    "keep": "Keep colour: a dim glow in {name} stays as bright over what is under it "
            "(only the alpha comes from the brightness). Off, colour goes with alpha and "
            "the edges dim. Not used with white is clear.",
    "invert": "{name}'s white is clear instead of its black.",
    "ramp": "How {name} goes from clear to solid between the level and level + softness: "
            "smooth eases in and out; linear rises straight — at level 0 and softness 1, "
            "a pixel's brightness is how much it covers (a light laid on, as a glow is).",
}


def _key_param(r: Registry, name: str, st: KeyState, pid: str,
               key: str) -> None:
    """A keyed node's black is clear, param `key` (`level` 0–1 (0.02), `soft` 0–1 (0.1), `measure`
    (peak, luma), `feather` 0–32 px (0), `keep` (on) and `invert` (off))."""
    label = f"{name} {_KEY_WORDS[key]}"
    tip = _KEY_TIPS[key].format(name=name)
    got = _attr(st, key)
    if key == "measure":
        r.enum(pid, label, *got, list(KEY_MEASURES), group=KEY_GROUP, tip=tip)
    elif key == "ramp":
        r.enum(pid, label, *got, list(KEY_RAMPS), group=KEY_GROUP, tip=tip)
    elif key in ("keep", "invert"):
        r.toggle(pid, label, *got, group=KEY_GROUP, tip=tip)
    elif key == "feather":
        r.continuous(pid, label, *got, lo=0.0, hi=KEY_FEATHER, group=KEY_GROUP,
                     fmt=lambda v: f"{v:.0f} px", tip=tip)
    else:
        r.continuous(pid, label, *got, lo=0.0, hi=1.0, group=KEY_GROUP,
                     fmt=lambda v: f"{v:.3f}", tip=tip)


# ---- the segments' values ----
SEGMENT_GROUP = "segment"
_SEGMENT_KEYS = ("mode", "quality", "feather", "smooth", "on", "sense", "learn")


_SEGMENT_TIPS = {
    "mode": "What {name} takes for its foreground: a person (a model on the Neural "
            "Engine), what moves against a still camera (motion), or any subject (not in "
            "this build).",
    "quality": "The person model's level for {name}: fast (256×192 matte), balanced, or "
               "accurate (finer edges, slower results).",
    "feather": "A blur of {name}'s matte, in pixels: 0 keeps the model's own edge.",
    "smooth": "How much of {name}'s last matte each new one keeps, 0–1: against flicker, "
              "at the cost of a little more trail.",
    "on": "{name} cuts its picture: off, its foreground is the picture whole, its "
          "background and matte nothing, and its worker idle.",
    "sense": "Motion: how far a pixel of {name}'s picture must differ from the background "
             "it has learnt to be foreground, 0–1.",
    "learn": "Motion: how many seconds a still thing takes to fade into {name}'s "
             "background.",
}


def _segment_param(r: Registry, name: str, st: SegmentState, pid: str,
                   key: str) -> None:
    """A segment's param `key` (`mode` (person / motion / subject, not modulatable: a model is not
    started per frame), `quality` (fast / balanced / accurate, not modulatable likewise),
    `feather` 0–32 px, `smooth` 0–1, `on`, and motion's `sense` 0–1 and `learn` 0.1–30 s)."""
    label = f"{name} {key}"
    tip = _SEGMENT_TIPS[key].format(name=name)
    got = _attr(st, key)
    if key in ("mode", "quality"):
        choices = SEGMENT_MODES if key == "mode" else SEGMENT_QUALITY
        r.enum(pid, label, *got, list(choices), group=SEGMENT_GROUP, tip=tip,
               modulatable=False)
    elif key == "on":
        r.toggle(pid, label, *got, group=SEGMENT_GROUP, tip=tip)
    else:
        lo, hi = {"feather": (0.0, SEGMENT_FEATHER),
                  "learn": SEGMENT_LEARN}.get(key, (0.0, 1.0))
        r.continuous(pid, label, *got, lo=lo, hi=hi, group=SEGMENT_GROUP, tip=tip)


def _cloud_params(r: Registry, name: str, st: CloudState) -> None:
    """A point cloud's params: its look (`size` in px, `scale` — its units in
    the world's, its pose's scale —, `bright`, `colors`), its turn and place
    (`_pose_params`: `position.*`, `orientation.*`), the shape's own set.
    Its copies are an instancing node's (`_instances_params`)."""
    g = CLOUD_GROUP
    title = name.replace(".", " ").capitalize()
    r.continuous(f"{name}.size", f"{title} point size", *_attr(st, "size"),
                 lo=0.5, hi=12.0, fmt=lambda v: f"{v:.1f} px", group=g,
                 tip="Each point's radius on screen, in pixels, whatever its depth.")
    r.continuous(f"{name}.scale", f"{title} scale", *_attr(st, "scale"),
                 lo=0.01, hi=10.0, log=True, fmt=lambda v: f"{v:.2f}×", group=g,
                 tip="The cloud's size in the world: its own units in the world's "
                     "(the shape's radius is 1), as the shape's zoom.")
    r.continuous(f"{name}.bright", f"{title} brightness", *_attr(st, "bright"),
                 lo=0.0, hi=2.0, fmt=lambda v: f"{v:.2f}", group=g,
                 tip="The points' colour × this; 0 draws them black (they still hide "
                     "what is behind them).")
    r.toggle(f"{name}.colors", f"{title} colours", *_attr(st, "colors"), group=g,
             modulatable=False,
             tip="The cloud's own colours, when its source has them; off, every point "
                 "is white.")
    _pose_params(r, st, lambda k, n=name: f"{n}.{k}", lambda w, t=title: f"{t} {w.lower()}",
                 g, "Where the cloud sits in the world, in shape radii: x right, y down.")


def _pattern_params(r: Registry, name: str, st: PatternState) -> None:
    """The faces pattern node `name`'s params over its state `st`
    (`<name>.<key>`): the pattern and its mix, the media layer's alpha,
    size and path (the picture is the graph's wire into `<name>.media`), and
    the eight pattern inputs — what the shaders read as u_mod[8], named by
    the convention in patterns.py (SCALE GLOW WARP SPEED COLOUR SHARP HUE
    SPREAD), base 1.0 the un-driven look a routed lane rides on."""
    g = PATTERN_GROUP
    r.enum(f"{name}.mode", "Pattern", *_attr(st, "mode"), PATTERNS, group=g,
           tip="Face pattern — edit hyperspace/shaders/patterns.glsl while the app runs; "
               "it hot-reloads on save. Every pattern but flat reads the same eight inputs: "
               + ", ".join(i.name for i in patterns.INPUTS) + ".")
    r.continuous(f"{name}.mix", "Pattern mix", *_attr(st, "mix"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"mix {v:.2f}", group=g)
    r.continuous(f"{name}.media_alpha", "Media alpha", *_attr(st, "media_alpha"),
                 lo=0.0, hi=1.0, fmt=lambda v: f"media alpha {v:.2f}", group=g)
    r.continuous(f"{name}.media_scale", "Media size", *_attr(st, "media_scale"),
                 lo=0.05, hi=2.0, fmt=lambda v: f"media size {v:.2f}", group=g)
    r.enum(f"{name}.media_path", "Media path", *_attr(st, "media_path"), MEDIA_PATHS,
           group=g, tip="The media's own path about the face centre — independent of the "
                        "instance-grid motion.")
    r.continuous(f"{name}.media_amp", "Media amp", *_attr(st, "media_amp"), lo=0.0, hi=0.5,
                 fmt=lambda v: f"amp {v:.2f}", group=g)
    r.continuous(f"{name}.media_rate", "Media rate", *_attr(st, "media_rate"),
                 lo=0.0, hi=6.0, fmt=lambda v: f"rate {v:.1f}", group=g)
    declare_clock(r, name, "Pattern", lambda key: _attr(st, key), g)
    for k in range(len(st.mod)):
        r.continuous(f"{name}.mod.{k}", patterns.label(k), *_item(lambda: st.mod, k),
                     lo=0.0, hi=2.6, fmt=lambda v: f"{v:.2f}", group=g, tip=patterns.tip(k))


def _composite_param(r: Registry, name: str, st: CompositeState, pid: str, key: str) -> None:
    """A composite's `under_alpha` 0–1, how opaque its `under` picture lies
    over the ground, and its `over_alpha` 0–1, how opaque its `over` is laid
    on (the hands' opacity, where it lays hands over a picture)."""
    title = name.replace(".", " ").capitalize()
    word = title.lower()
    if key == "over_alpha":
        r.continuous(pid, f"{title} over alpha", *_attr(st, "over_alpha"), lo=0.0, hi=1.0,
                     fmt=lambda v, t=word: f"{t} over {v:.2f}", group=COMPOSITE_GROUP,
                     tip=f"How opaque {name}'s over picture is laid on: 0 none, 1 all — "
                         "the hands' opacity, where it lays hands over a picture.")
        return
    r.continuous(pid, f"{title} under alpha", *_attr(st, "under_alpha"), lo=0.0, hi=1.0,
                 fmt=lambda v, t=word: f"{t} under {v:.2f}", group=COMPOSITE_GROUP,
                 tip=f"How opaque {name}'s under picture lies over the ground: 0 none, "
                     "1 all. Its over is laid on at its over alpha.")


@dataclass(frozen=True)
class NodeParams:
    """How a kind's nodes keep their state and declare their params
    (`declare_nodes`): a fresh state, the params' keys in order (each id
    `<store id>.<key>`), and either a declaration per key (`param`) or one
    of the whole node (`params`); `sid` the store id of a node's name (the
    name itself; a keyed node's `<name>.key`); `group` the params' group
    where it is not the kind (a hands node's `ghost`: the tracker's
    settings are `hands`, the meta controller's)."""

    state: Callable[[], Any]
    keys: tuple[str, ...]
    param: Callable[[Registry, str, Any, str, str], None] | None = None
    params: Callable[[Registry, str, Any], None] | None = None
    sid: Callable[[str], str] = lambda name: name
    group: str = ""
    # the nodes of the kind every deck has, whatever its graph holds
    # (`shape.1`, the one the deck's own controls and the dive are on):
    # declared with the registry, kept by every load, their params no
    # per-node params
    always: tuple[str, ...] = ()


# every kind whose nodes keep their state in the store, by its kind, in the
# order a load declares them (`loadable.GraphSection`)
NODE_PARAMS: dict[str, NodeParams] = {
    HANDS_KIND: NodeParams(ghosts.show_look, ghosts.KEYS, params=ghosts.register,
                           group=ghosts.GROUP),
    GUIDE_KIND: NodeParams(ghosts.GuideState, ghosts.GUIDE_KEYS, params=ghosts.register_guide,
                           group=ghosts.GUIDE_GROUP),
    SWITCH_GROUP: NodeParams(SwitchState, ("select",), _switch_param),
    RESIZE_GROUP: NodeParams(ResizeState, _RESIZE_KEYS, _resize_param),
    DELAY_GROUP: NodeParams(DelayState, _DELAY_KEYS, _delay_param),
    MATTE_GROUP: NodeParams(MatteState, _MATTE_KEYS, _matte_param),
    CUT_GROUP: NodeParams(CutState, _CUT_KEYS, _cut_param),
    HANDMASK_GROUP: NodeParams(HandMaskState, _HANDMASK_KEYS, _handmask_param),
    BODYMASK_GROUP: NodeParams(BodyMaskState, _BODYMASK_KEYS, _bodymask_param),
    SEGMENT_GROUP: NodeParams(SegmentState, _SEGMENT_KEYS, _segment_param),
    KEY_GROUP: NodeParams(KeyState, _KEY_KEYS, _key_param, sid=key_state_id),
    CLOUD_GROUP: NodeParams(CloudState, _CLOUD_KEYS, params=_cloud_params),
    COMPOSITE_GROUP: NodeParams(CompositeState, ("under_alpha", "over_alpha"), _composite_param),
    # DEBT: deck-always-holds-shape-1
    SHAPE_KIND: NodeParams(ShapeState, _SHAPE_KEYS, params=_shape_params, always=(SHAPE,)),
    PATTERN_GROUP: NodeParams(PatternState, PATTERN_KEYS, params=_pattern_params),
    CAMERA_GROUP: NodeParams(CameraState, CAMERA_KEYS, params=_camera_params),
    INSTANCES_GROUP: NodeParams(InstancesState, INSTANCES_KEYS, params=_instances_params),
}


def build_registry(view, control, audio, bank=None, fx=None,
                   restart=None, media=None, *,
                   meta_reg: MetaRegistry | None = None) -> Registry:
    """Declare every parameter the surface owns.

    `audio` is the audio engine; a stand-in without `listed` has no
    analyzer (`build_meta`). Its capture side is optional too: with `start_mic` / `stop` and a
    `devices` list (audio.AudioEngine) ``audio.mic`` and ``audio.device`` do
    something; without them they are declared anyway, so a key row (`M`)
    resolves with or without a panel. `fx` (fx.FxState, the renderer's
    effects' values, the dream's among them, `dream.<n>.*`) — a
    fresh one stands in when there is no renderer — and `media` (media.channels.MediaState, the
    channels the ``channel.<c>.*`` params write; kept as ``r.media``, the
    one the loadable patch's bins and the renderer read). `bank` is the meta controller
    (library.MetaState), whose loadable patch slots the ``preset.*`` params
    load, save and cycle. `restart` is the host's request to
    restart the process (``app.restart``; app.py polls a flag) — a no-op
    without a host. The panel adds nothing: its own state is no param.
    """
    if meta_reg is None:
        meta_reg = build_meta(control, audio, restart, media=media)
    return build_patch(view, bank, fx=fx, media=media, meta_reg=meta_reg)


def build_meta(control, audio, restart=None, media=None) -> MetaRegistry:
    """Declare the meta controller's params once: each analyzer device's
    (``band.<id>.*``, rebuilt when the set of analyzers or one's layout
    changes) and the desk's controls of the analyzer it controls (`CTL_WORDS`:
    ``band.select``, ``band.sel.*``, ``band.ctl.*``, its presets), the audio
    transport, `app.restart` and the undo keys. What every deck shares by
    reference (`MetaRegistry`); the rest of the meta controller — the clock's,
    the hands', the outputs', the desk's, the panel's — is declared later on
    a deck's registry, which hands it here (`Registry.add`). `audio` is the
    engine, or anything with `listed` and `controls` (tests pass a stand-in;
    with neither, no analyzer); `control` the desk's analyzer controls
    (`control.Control`); `restart` is the host's restart request; `media`
    the meta controller's media sources (`media.channels.MediaSources`, or
    the deck's `Channels` that reads through them), whose mixer `audio.mix`
    listens to — none, a stand-in nobody feeds, and the toggle is not
    declared."""
    r = MetaRegistry()
    control.reg = r
    shaper_tags = [s.tag for s in SHAPERS]
    curve_tags = [c.tag for c in CURVES]
    fmt_hz = lambda v: f"{v:.0f} Hz" if v < 1000 else f"{v / 1000:.2f} kHz"

    def band_params(prefix: str, idx: Callable[[], int], label_of: Callable[[str], str],
                    chain, g: str, set_shaper, alias: bool = False):
        # where the band listens: centre, Q and curve retune the analyzer in
        # place (weights recomputed, trackers keep running)
        r.continuous(f"{prefix}.f", label_of("Centre"),
                     lambda: chain().spec[idx()].f,
                     lambda v: chain().set_band(idx(), f=v),
                     lo=F_LO, hi=F_HI, log=True, fmt=fmt_hz, group=g, alias=alias,
                     tip="log, 20 Hz to 20 kHz. The band's centre frequency; the edges "
                         "follow from it and Q.")
        r.continuous(f"{prefix}.q", label_of("Q"),
                     lambda: chain().spec[idx()].q,
                     lambda v: chain().set_band(idx(), q=v),
                     lo=Q_LO, hi=Q_HI, log=True, fmt=lambda v: f"Q {v:.2f}", group=g,
                     alias=alias,
                     tip="log, 0.1 to 20. Centre over bandwidth: 1 is an octave-ish "
                         "band, 0.1 spans most of the spectrum, 20 is a sliver.")
        r.enum(f"{prefix}.curve", label_of("Curve"),
               lambda: chain().spec[idx()].curve,
               lambda c: chain().set_band(idx(), curve=c), curve_tags, group=g, alias=alias,
               tip="How the FFT bins between the edges are weighted: rect is every "
                   "bin equally (the reference), the others taper toward the edges.")
        r.enum(f"{prefix}.fn", label_of("Transfer"),
               lambda: chain().params[idx()].fn,
               lambda fn: set_shaper(idx(), fn), shaper_tags, group=g, alias=alias)
        r.enum(f"{prefix}.norm", label_of("Normalise"),
               lambda: chain().params[idx()].norm,
               lambda v: setattr(chain().params[idx()], "norm", int(v)), NORMS,
               group=g, alias=alias, modulatable=False,
               tip="auto: the reference's adaptive window — it undoes a limiter, and "
                   "cancels most of a trim (a 6–12 dB cut can even drive harder). "
                   "manual: no window; the trim is a plain gain and the band follows "
                   "its level, 1.0 at nominal.")
        for knob in tapers.KNOBS:
            r.continuous(
                f"{prefix}.{knob.key}", label_of(knob.label),
                (lambda k=knob.key: getattr(chain().params[idx()], k)),
                (lambda v, k=knob.key: setattr(chain().params[idx()], k, v)),
                taper=knob.t, fmt=knob.fmt, tip=knob.tip, group=g, alias=alias,
                widget="knob",
            )

    def master_params(pre: str, label: str, chain, g: str, alias: bool = False) -> None:
        r.continuous(f"{pre}.gain", f"{label} drive",
                     lambda: chain().gain, lambda v: setattr(chain(), "gain", v),
                     taper=tapers.T_DRIVE, fmt=tapers.fmt_gain, group=g, modulatable=False,
                     alias=alias, widget="knob",
                     tip="Gain on the routes scaled by this analyzer's drive, after the transfer stage.")
        r.continuous(f"{pre}.dyn", f"{label} dynamics",
                     lambda: chain().dyn, lambda v: setattr(chain(), "dyn", v),
                     taper=tapers.T_DYN, fmt=tapers.fmt_gain, group=g, modulatable=False,
                     alias=alias, widget="knob",
                     tip="How much of the range a limiter took is put back. At 0 the analyzer "
                         "is a plain level follower; up to 1× it blends toward the moving "
                         "window and grows the expansion; past 1× only the expansion keeps "
                         "growing.")
        r.continuous(f"{pre}.trim", f"{label} trim",
                     lambda: chain().trim, lambda v: setattr(chain(), "trim", v),
                     taper=tapers.T_TRIM, fmt=tapers.fmt_db, group=g, modulatable=False,
                     alias=alias, widget="knob",
                     tip="One offset added to every band's trim of this analyzer, at the very "
                         "head — moves a whole song down into the 56 dB working window.")

    # ---- the analyzer devices ----
    # One block per analyzer the engine lists (`AudioEngine.listed`), each
    # under ``band.<id>.``, group `analyzer`: its layout as text (what the
    # meta controller keeps; landing it rebuilds this block), its three master knobs,
    # a strip per band and each band's reset.
    def analyzer_params(lst) -> None:
        g = "analyzer"
        pre = f"band.{lst.id}"
        ch = lambda: lst.chain

        def set_layout(text: str) -> None:
            try:
                layout = json.loads(text)
                before = ch().layout_version
                ch().apply_layout(layout)
            except (ValueError, TypeError, KeyError) as e:
                warnings.warn(f"{pre}.layout: {e}", stacklevel=2)
                return
            if ch().layout_version != before:
                audio.analyzers_changed()

        def set_shaper(i: int, fn: int) -> None:
            ch().params[i].fn = fn
            ch().st[i] = {}

        r.text(f"{pre}.layout", f"{lst.label} layout",
               lambda: json.dumps(ch().layout(), sort_keys=True), set_layout, group=g,
               tip="The analyzer's bands, where each listens. Kept by the meta controller.")
        master_params(pre, lst.label, ch, g)

        def set_notes(on: bool) -> None:
            lst.notes = bool(on)
            lst.tone.rest()

        r.toggle(f"{pre}.notes", f"{lst.label} hear notes", lambda: lst.notes, set_notes,
                 group=g, modulatable=False,
                 tip="Also name the note one instrument plays here, at concert pitch: five "
                     "more outputs, pitch, note, gate, level and bend. Wire pitch into a keys "
                     "modifier to give each key its own value. One note at a time.")
        r.continuous(f"{pre}.floor", f"{lst.label} note floor", lambda: lst.tone.floor,
                     lambda v: setattr(lst.tone, "floor", v), lo=-80.0, hi=-10.0,
                     fmt=tapers.fmt_db, group=g, modulatable=False, widget=Widget.KNOB,
                     tip="The quietest sound heard as a note. Raise it until what spills in "
                         "from other instruments starts no note.")
        for i, name in enumerate(ch().band_names):
            band_params(f"{pre}.{i}", (lambda i=i: i),
                        lambda lb, b=name: f"{lst.label} {b} {lb.lower()}",
                        ch, g, set_shaper)
            r.trigger(f"{pre}.{i}.reset", f"{lst.label} {name} reset",
                      lambda i=i, ident=lst.id: control.reset_band(i, ident), group=g,
                      tip="Puts this band's whole strip back to what the analyzer's current "
                          "patch landed, or to the default strip when none is loaded.")

    # ---- the desk's controls of the analyzer it controls ----
    # The listed analyzer with the lowest id (`AudioEngine.controls`): views
    # onto its params, never saved (`CTL_WORDS`). ``band.sel.*`` is its open
    # band's strip, ``band.ctl.<i>.*`` its band i's, ``band.ctl.gain|dyn|trim``
    # its master knobs; with no analyzer, none is declared.
    def controls_params() -> None:
        g = "band"
        lst = control.lst
        if lst is None:
            return
        ch = lambda: lst.chain
        r.enum("band.select", "Analyzer band", lambda: control.selb,
               lambda i: setattr(control, "selb", i), lambda: ch().band_names, group=g,
               persist=False, modulatable=False,
               tip="Which of the analyzer's bands has its strip open; the selected-band "
                   "targets (band.sel.*) follow it.")
        # structural: never lane-driven (they rebuild this very block)
        r.trigger("band.add", "Add analyzer band", control.add_band, group=g, modulatable=False,
                  tip="A new analyzer band in the widest gap between the others; it becomes "
                      "the open strip.")
        r.trigger("band.remove", "Remove analyzer band", control.remove_band, group=g,
                  modulatable=False, tip="Drops the open band. The last one stays.")
        r.trigger("band.reset", "Reset analyzer band", control.reset_band, group=g,
                  tip="Puts this band's whole strip back to the current analyzer patch's, "
                      "or to the default strip when none is loaded.")
        # the band presets by their place in the library's list: what a desk's
        # buttons open (the APC40's clip grid); a load may rebuild this block
        r.enum("band.preset", "Analyzer patch", lambda: control.preset,
               control.open_preset, control.preset_names, group=g, persist=False,
               modulatable=False,
               tip="Opens the analyzer patch at this place in the list on the analyzer "
                   "the desk controls, layout included.")
        r.trigger("band.reload", "Reload analyzer patch", control.reload_preset, group=g,
                  modulatable=False,
                  tip="Loads the analyzer's current patch again, whole. Undo puts back "
                      "what it replaced.")
        def set_shaper(i: int, fn: int) -> None:
            ch().params[i].fn = fn
            ch().st[i] = {}

        master_params(f"band.{CTL}", lst.label, ch, g, alias=True)
        for i, name in enumerate(ch().band_names):
            band_params(f"band.{CTL}.{i}", (lambda i=i: i),
                        lambda lb, b=name: f"{b} {lb.lower()}", ch, g, set_shaper, alias=True)
            r.trigger(f"band.{CTL}.{i}.reset", f"{name} reset",
                      lambda i=i: control.reset_band(i), group=g)
        band_params("band.sel", lambda: control.selb, lambda lb: lb, ch, g, set_shaper,
                    alias=True)

    def real_of(p: Param) -> Param:
        lst = control.lst
        if lst is None:
            return p
        if p.id.startswith("band.sel."):
            return r.get(f"band.{lst.id}.{control.selb}.{p.id[9:]}") or p
        if p.id.startswith(f"band.{CTL}."):
            return r.get(f"band.{lst.id}.{p.id[len(CTL) + 6:]}") or p
        return p

    def build_analyzers() -> None:
        for pid in [p.id for p in r if p.group == "analyzer" or is_ctl_id(p.id)]:
            r.remove(pid)
        listed = list(audio.listed()) if hasattr(audio, "listed") else []
        for lst in listed:
            analyzer_params(lst)
        controls_params()
        # a value held for an analyzer listed now lands: its layout first,
        # which builds its bands, then the rest
        held = r.__dict__.get("held") or {}
        for lst in listed:
            pre = f"band.{lst.id}."
            mine = {pid: held.pop(pid) for pid in [k for k in held if k.startswith(pre)]}
            if not mine:
                continue
            layout = mine.pop(f"{pre}layout", None)
            if layout is not None:
                r.restore({f"{pre}layout": layout})
            r.restore(mine)

    r.real_of = real_of
    build_analyzers()
    if hasattr(audio, "on_analyzers"):
        audio.on_analyzers = build_analyzers

    # ---- audio transport (only what the engine exposes headlessly) ----
    g = "audio"

    def mic_on() -> bool:
        return bool(getattr(audio, "on", False) and getattr(audio, "mode", None) == "mic")

    def set_mic(on: bool) -> None:
        devices = getattr(audio, "devices", None) or []
        if on and devices and not mic_on():
            sel = min(max(int(getattr(audio, "device_sel", 0)), 0), len(devices) - 1)
            audio.start_mic(devices[sel]["index"])
        elif not on and mic_on():
            audio.stop()

    r.toggle("audio.mic", "Mic", mic_on, set_mic, group=g, persist=False,
             tip="Listen to the selected input device.")

    # The third source: the media mixer's sum, the videos' sound.
    # The mixer is the media sources' (shared, one for the room)
    def mix_on() -> bool:
        return bool(getattr(audio, "on", False) and getattr(audio, "mode", None) == "mix")

    def set_mix(on: bool) -> None:
        if on and not mix_on() and hasattr(audio, "start_mix"):
            audio.start_mix(media.live_mixer())
        elif not on and mix_on():
            audio.stop()

    # only with the host's media: a stand-in's mixer is fed by nobody, and
    # the toggle would "succeed" into silence for ever
    if media is not None:
        r.toggle("audio.mix", "Video sound", mix_on, set_mix, group=g, persist=False,
                 tip="Listen to what the room hears of the videos: the on-air channels whose "
                     "sound is on, summed after their gains. While this is on, the off-air "
                     "look's audio routes react to that sound too: the analyzer hears what the "
                     "room hears, and both looks read it. It moves only what those routes "
                     "drive, and asks nothing of the off-air channels. Silent until an on-air "
                     "channel's sound is on; no input device is opened.")
    r.enum("audio.device", "Input device",
           lambda: int(getattr(audio, "device_sel", 0)),
           lambda i: setattr(audio, "device_sel", int(i)),
           lambda: [("● " if d["loopback"] else "") + d["name"]
                    for d in (getattr(audio, "devices", None) or [])],
           group=g, persist=False, modulatable=False)
    if hasattr(audio, "device_channels"):
        r.enum("audio.channel", "Input channel",
               lambda: int(getattr(audio, "channel", 0)),
               lambda i: setattr(audio, "channel", int(i)),
               lambda: [f"input {k + 1}" for k in range(audio.device_channels)],
               group=g, persist=False, modulatable=False,
               tip="Which of the input device's channels the analyzer hears. An interface "
                   "opens all its channels; this picks one, and changing it is immediate.")
    if hasattr(audio, "rescan"):
        r.trigger("audio.rescan", "Rescan devices", audio.rescan, group=g, modulatable=False,
                  tip="Read the input device list again — for a driver or an interface "
                      "plugged in after launch.")
    r.trigger("app.restart", "Restart process",
              restart if restart is not None else (lambda: None), group="ui",
              modulatable=False,
              tip="Restart the process (Cmd+R). Full cold reload; view state is lost.")
    # undo and redo (undo.py): key rows fire them (⌘Z / Ctrl+Z,
    # with ⇧ to redo), on the stack `undo.here` names; none installed: nothing
    r.trigger("edit.undo", "Undo", lambda: undo.undo(), group="ui", modulatable=False,
              tip="Take back the last gesture or the last load, learn or delete on the "
                  "deck the panel is on; with the mouse on a meta controller setting, or in the output, "
                  "audio or hands section, the last meta controller change; over an analyzer's "
                  "controls, that analyzer's last change; over the players board, the last "
                  "player's move (Cmd+Z or Ctrl+Z). "
                  "After you come to a deck or a meta section it takes nothing back until "
                  "you change something there; after that it goes all the way down.")
    r.trigger("edit.redo", "Redo", lambda: undo.redo(), group="ui", modulatable=False,
              tip="Put back what the last undo took (Cmd+Shift+Z or Ctrl+Shift+Z). Not "
                  "straight after you come to a deck or a meta section, as Undo.")
    if hasattr(audio, "toggle_play"):
        r.toggle("audio.play", "Play",
                 lambda: bool(getattr(audio, "playing", False)),
                 lambda on: audio.toggle_play() if on != bool(audio.playing) else None,
                 group=g, persist=False, tip="Play / pause the loaded track.")
        r.trigger("audio.restart", "Restart track", audio.restart, group=g)
        r.trigger("audio.stop", "Stop source", audio.stop, group=g, modulatable=False)
    return r


def build_patch(view, bank=None, fx=None, media=None, *,
                      meta_reg: MetaRegistry | None = None) -> Registry:
    """Declare a deck's own params: the look's — the view, the
    media channels' (`media`, the deck's `Channels`), the
    shape's look, spin and placement, the clouds' and the hands' looks, the
    effects (the dream among them), the macros — and the bank's
    (`bank`, the meta controller's loadable patch slots, which load into this deck), on a
    registry that follows `meta_reg` (the meta controller's params by reference: one
    `Param` in every deck). `meta_reg` None: a fresh one of its own. The
    other arguments are `build_registry`'s."""
    r = Registry(meta_reg=meta_reg if meta_reg is not None else MetaRegistry())
    media = media if media is not None else media_channels.MediaState()
    r.media = media
    # The view the rotation params write — what a
    # loadable patch's save reads the spin's pose from and its load sets it on
    # (`ViewState.pose` / `set_pose`; a registry without a view is posed by none)
    r.view = view
    # Each node's state lives on the view state the renderer reads
    # (`ViewState.nodes`); the params over it come with the loadable patch's
    # graph (`declare_nodes`)
    store = getattr(view, "nodes", None)
    if not isinstance(store, dict):
        store = {}
        try:
            view.nodes = store
        except AttributeError:            # (a view without the field: the registry's own)
            pass
    r.node_state = store
    # The base chase, held. The deck's meta control, so every deck has
    # its own: a pad's BACK (the factory row), a pad model's own button or a learned one presses it, and it is `Deck.chase`'s
    # road: `base_chase` with this deck's undo (`chase_undo`)
    r.toggle(CHASE_PARAM, "Base chase", lambda: r.chasing, lambda v: r.base_chase(bool(v)),
             group="deck", persist=False, modulatable=False,
             tip="While held, whatever a controller or a hand is pushing on the look is "
                 "written into its values; let go and the look stays where they left it. "
                 "An LFO, an envelope or a band goes on riding it. A tap keeps it once. "
                 "One undo step per tap or hold.")
    # ---- the shape node: its state in the store, its params in the
    # registry's order, its sections between the copies' and the channels'
    # (`declare_nodes` then finds them all there)
    shape = store.get(SHAPE)
    if not isinstance(shape, ShapeState):
        shape = store[SHAPE] = ShapeState()
    _shape_look(r, shape)

    # ---- the media channels (media/channels.py): one set of params a
    # channel the patch has (`declare_channels`) ----
    for c, ch in media.channels.items():
        _declare_channel(r, c, ch)

    _shape_spin(r, shape)
    _shape_place(r, shape)

    # ---- effects: one param per annotated uniform in shaders/fx/*.glsl ----
    # (fx.py), each node's `<node id>.<key>` over its values in the node
    # store. A file edited into a new shape re-declares its own ids.
    fx = fx if fx is not None else FxState()
    fx.bind(store)
    _shape_face_map(r, shape)
    declare_nodes(r, SHAPE_KIND, [SHAPE])
    declare_fx(r, fx)
    fx.on_specs = lambda names: declare_fx(r, fx, names)
    # the effects' state their params write, for whoever declares more: a
    # loadable patch's graph landing its effect nodes (loadable.GraphSection)
    r.fx_state = fx
    # the room's mirror every hands node's state follows, the tracker's
    # (`hands.mirror`: the meta controller's); the nodes' own params come
    # with the loadable patch's graph (`declare_nodes`)
    from .hands.room import declare_mirror  # (here: the registry pulls in no part
    declare_mirror(r)                         # of the instrument)
    declare_dial(r)                     # the sticks' dial readings, this deck's

    # ---- macros: the chaining knobs ----
    # Nothing reads a macro but the router, through the macro's subscribers
    # (routing.Macro): a base subscriber follows the macro's
    # base, a depth subscriber its effective value — so a hand that
    # positions macro.2 deepens the routes macro.2 subscribes, one frame
    # later, rather than two performers pulling on one param. No object,
    # so the values live in this list, and the slot clamps itself (a
    # restore writes raw). Base 1: a route that names an untouched macro
    # runs at its full depth, the same as "× 1".
    g = "macro"
    macros = [1.0] * N_MACROS
    for k in range(N_MACROS):
        r.continuous(f"macro.{k + 1}", f"Macro {k + 1}", (lambda k=k: macros[k]),
                     (lambda v, k=k: macros.__setitem__(k, _clamp(float(v), 0.0, 1.0))),
                     lo=0.0, hi=1.0, fmt=lambda v: f"{v * 100:.0f} %", group=g,
                     tip="Does nothing on its own: it acts through its subscribers — "
                         "each sets a param's base or scales a route's depth, over its "
                         "own from → to. Own it with a hand or LFO to ride the depths.")

    # ---- the loadable patch bank ----
    if bank is not None:                   # library.MetaState: the bank of loadable patch names
        g = "preset"
        names = lambda: [n or f"SLOT {k + 1}" for k, n in enumerate(bank.bank)]
        # active is −1 until a loadable patch loads: no choice selected, no LED lit
        # meta-controls: they *apply* loadable patches, so no loadable patch stores them
        # every slot is a choice (twenty-four); `has` says
        # which hold a loadable patch, for a pad's "filled" light
        r.enum("preset.select", "Patch", lambda: bank.lit, bank.load_slot, names,
               group=g, persist=False, modulatable=False,
               has=lambda k: 0 <= k < len(bank.bank) and bank.bank[k] is not None,
               # a pad held on an empty slot saves the live state into it; a filled
               # slot held only loads — the press loaded it
               held=bank.save_empty,
               # SAVE held and a pad tapped: a new loadable patch into
               # that slot, filled or empty; the old loadable patch stays listed
               save_into=bank.save_into,
               tip="The meta controller's twenty-four pads: the desk's clip rows 1, 4 and 5, the "
                   "first eight on F1–F8. Each one points at a patch — the whole "
                   "performance: the look, its routes, its LFOs and macros, never the "
                   "tempo, the hands or the analyzer. Hold SAVE (track 8's clip stop) "
                   "and tap a pad to save the live state into it as a new patch, or "
                   "hold an empty pad. A pad always loads into the deck off air and never "
                   "touches the room; it is lit for what that deck holds. The panel's "
                   "own load goes to the deck the panel is on.")
        # the F-keys' slots have a load and a save trigger each; slots past
        # them are reached through `preset.select` and the page (no params added)
        for k in range(min(len(bank.bank), F_KEYS)):
            r.trigger(f"preset.load.{k}", f"Load patch {k + 1}",
                      lambda k=k: bank.load_slot(k), group=g,
                      tip=f"Load pad {k + 1}'s patch into the deck off air (F{k + 1}). "
                          "The room does not move.")
            r.trigger(f"preset.save.{k}", f"Save patch {k + 1}",
                      lambda k=k: bank.save_slot(k), group=g, modulatable=False)
        # save-as into the next empty slot: no desk row,
        # learnable onto a pad button, never a loadable patch's row
        r.trigger("preset.save_new", "Save as a new patch", bank.save_new,
                  group=g, modulatable=False,
                  tip="Save the live state as a new patch, named from the loaded "
                      "one (moo → moo 2), into the next empty pad. It never "
                      "overwrites a patch. On the desk, hold SAVE (track 8's clip "
                      "stop) and tap a pad instead to choose the pad.")
        r.trigger("preset.next", "Next patch", lambda: bank.cycle(1), group=g,
                  tip="Load the next filled pad's patch into the deck off air (the desk's "
                      "QUANT). The room does not move.")
        r.trigger("preset.prev", "Previous patch", lambda: bank.cycle(-1), group=g,
                  tip="Load the previous filled pad's patch into the deck off air. The "
                      "room does not move.")
        # the preset list, not the bank: they step what the PRESETS
        # page lists, saved ones included. No factory row: a pad button's Learn or
        # the bindings file puts them on a control, never a loadable patch's row
        r.trigger("preset.list.next", "Next patch in the list", lambda: bank.walk(1),
                  group=g,
                  tip="Load the next patch of the PATCHES section's list — every "
                      "patch by name, a new one included — into the deck off air, "
                      "wrapping at the end. The room does not move. "
                      "The desk's QUANT walks the pads instead.")
        r.trigger("preset.list.prev", "Previous patch in the list", lambda: bank.walk(-1),
                  group=g,
                  tip="Load the previous patch of the PATCHES section's list into the deck "
                      "off air, wrapping at the start. The room does not move.")
        # the list walked *and* faded in: the Edge's d-pad, so its player can move
        # between patches smoothly. The one verb that moves the room from a
        # controller; no loadable patch's row reaches it either
        r.trigger("preset.fade.next", "Fade into the next patch", lambda: bank.fade_to(1),
                  group=g,
                  tip="Load the patch after the one on air onto the deck off air and fade "
                      "the room into it, over the crossfader's seconds (GRAPH's fade). "
                      "The D-pad's → on a DualSense Edge. It waits while the crossfader "
                      "is away from its ends or a fade is running.")
        r.trigger("preset.fade.prev", "Fade into the previous patch", lambda: bank.fade_to(-1),
                  group=g,
                  tip="Load the patch before the one on air onto the deck off air and fade "
                      "the room into it, over the crossfader's seconds. The D-pad's ← on a "
                      "DualSense Edge.")
        # home: the meta controller's startup loadable patch. Lit
        # while it names one — the light the desk's OVERDUB shows
        r.trigger("preset.home", "Home", bank.home, group=g,
                  lit=lambda: bool(bank.startup),
                  tip="Home: load the meta controller's startup patch into the deck off air — "
                      "the Home key (fn ← on a laptop) and OVERDUB (B11) on the desk. "
                      "The room does not move. The line at the foot of the window says "
                      "whether ⌘Z takes it back.")

    return r
