"""A pad as the handle of a poi (the app's: not a Joy-Con's, see
`no_position`) — an experiment beside the totem.

A poi is a weight on a string; the performer holds the string's other end
in a handle and swings it. Here the Joy-Con is the handle and **the shape
is the weight**: it hangs from, swings round and flies out from the
handle, as a weight on a string would, and the scene shows it where the
weight is. Off by default (`poi.on`); nothing here runs while it is off.

**The handle.** A pad cannot say where it is, only how it turns and what
it feels. So the handle is modelled as

- a *wrist*, starting at the world's origin (the screen's centre), carried
  where the pad is carried (`_hand`): the accelerometer with gravity taken
  out, rotated into the world, integrated into a velocity and that into a
  place, which **stays where it ends** — no pull home, a reference frame
  that does not centre itself, as a Wii remote's.
  Each time the pad is held still its velocity is zeroed, so a double
  integral's drift cannot run on between moves; what drift a move gathers
  stays, and A puts the hand home. The wrist is **held on the screen**
  (`box`: what the camera of the scene the main output shows sees at
  depth 0, `box_for`, set from the frame by `Renderer._poi_layer`; a
  default 16:9 before it), so what drift gathers
  cannot take it out of the picture. `poi.hand` scales the push
  (2.5 world units a metre at 1); 0 is the wrist alone.
- the *tip*, `HANDLE` world units out of the wrist along the pad's +z
  (away from the player as it is held), turned by the pad's
  attitude: every report's turn (the reader sums it, `Motion.take_turn`
  with the poi's own tap, so the totem and the poi do not share it), its
  tilt pulled to gravity while the pad is not being flung (a
  complementary filter). The string
  hangs from the tip, so a turn of the wrist swings it, as on a real poi,
  where small circles of the hand drive the weight round.

**The string** has a rest length (`poi.length`, world units — the shape's
own radius is 1) and pulls only when stretched, never pushes: a slack
string lets the weight fly. Its stiffness is `poi.spring` (0, a cord that
barely stretches; 1, a bungee), its pull damped a little along its line.
**The weight** (`poi.weight`) is the inertia: a heavy one stretches the
string further, carries its swing longer against the air (`poi.drag`) and
answers the hand later. Gravity is `poi.gravity` × the world's (a 1-unit
string swings at about a real poi's period); 0 is a poi in orbit.

The physics runs at a fixed `STEP_S` (semi-implicit Euler) whatever the
frame rate, at most `MAX_STEPS` a frame, so a stiff string stays stable.

**What it moves.** The world object `poi.target` names by its node id
(`shape.1`, a point cloud's `cloud.<n>`): the weight's position, x and y,
is where it sits (its pose's x and y, y down: `world.pose_ids`); its depth
(toward the eye) scales it (its scale, `DEPTH_OCTAVES` an octave a unit,
`poi.depth`). Written as
a scene-setter (`Param.set`, as the totem's pan and the sticks' turn), and
held to the box, its depth within `DEPTH_HALF`: the string's physics runs on
past the edge, the shape does not (`_write`):
the poi keeps the base it found (`pan_home`, `zoom_home`) and writes home
+ its offset each frame. Anyone else's write on the pan or the zoom (a
reset, a knob, a load) becomes the new home. Off, the base goes back to
home. The writes land in undo and light the loadable patch's dirty dot, as a
turn with the stick does — and a save while the weight is out saves it
out.

**With the totem.** Each runs on its own switch, both from the same pad.
While the poi is on it owns the pan (the totem's tilt-pan steps aside);
the totem's turn still turns the shape as it flies.

**Reset** (A, or the D-pad's down, as the totem's): the handle's attitude
from gravity now (its heading straight ahead), the wrist home, the weight
hanging still under the tip.

A leaf but for `geometry.camera_px_per_unit`: the registry, the pad and the
camera are duck-typed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .geometry import EYE_FOV, camera_px_per_unit
from .world import pose_ids

GROUP = "poi"
TARGET = "shape.1"                # poi.target's default: the node id of a patch's first shape
RESET_BUTTON = "S"
HAT_DOWN = 4                      # GLFW's hat bit (gamepad.HAT_DOWN; a test holds them equal)
SKIP = frozenset({f"pad:{RESET_BUTTON}", "hat:S"})

G_MPS2 = 9.81
UNITS_PER_M = 2.5                 # a 1-unit string is a real poi's 40 cm: the same period
G_WORLD = G_MPS2 * UNITS_PER_M    # world units / s², at poi.gravity 1
HANDLE = 0.3                      # wrist → tip, world units (a hand and a Joy-Con)
HAND_DEADBAND_G = 0.04            # below this the push is noise (a still Joy-Con reads ~0.02)
VALID_G = (0.3, 3.0)              # under this no gravity in it (a sensor not on): no reading;
                                  # over it a hard swing: a reading, but nothing to settle on
STILL_DPS = 15.0                  # the pad is still while it turns slower than this…
STILL_G = 0.06                    # …and its push (gravity taken out) is under this…
STILL_S = 0.2                     # …for this long: its velocity is zeroed (it is not moving;
                                  # longer than a second-long carry's zero crossing of its push)
STALL_S = 0.1                     # no new reading for this long: the push is taken as none
SPIN_DPS = 120.0                  # turning faster than this, the hand's velocity bleeds…
SPIN_BLEED = 2.0                  # …at up to this a second (a spin's leaked gravity cannot run)
QUIET_DPS = 5.0                   # turning slower than this…
QUIET_JITTER_G = 0.04             # …and within this of its own short average (`QUIET_LP_S`)…
QUIET_LP_S = 0.15                 # (a still Joy-Con's reading wanders ~0.02 g; a carry's lags more)
CALM_S = 0.35                     # …this long while the attitude sees a push is still: the
                                  # attitude is wrong (the tape's 7° read as a push for seconds)
G_MAG_S = 1.0                     # how fast a still pad's 1 g is learned (`g_mag`)…
G_MAG_LEARN_G = 0.03              # …no further than this from what it read when it settled
G_SEED_MAX = 0.25                 # a 1 g further than this from 1 is a swing, not a calibration
STEP_S = 1.0 / 960.0              # the physics' fixed step
MAX_STEPS = 96                    # …at most this many a frame (a stall drops the rest)
K_STIFF = 3000.0                  # the string's stiffness at poi.spring 0 (mass·unit/s² per unit)
K_SOFT = 6.0                      # …and at 1, geometric between
STRING_ZETA = 0.25                # the string's damping along its line, of critical
MAX_STRETCH = 4.0                 # the string never longer than this × its length
TILT_GAIN = 3.0                   # rad/s per rad: how fast gravity pulls a still pad's tilt
DEPTH_HALF = 2.0                  # the weight's depth no further than this each way (an octave)
BOX_MIN = 0.5                     # the box never narrower than this each way
DEPTH_OCTAVES = 0.5               # zoom octaves per world unit of depth toward the eye

DEFAULTS = {"weight": 0.3, "length": 1.0, "spring": 0.2, "gravity": 1.0,
            "drag": 0.15, "hand": 1.0}
RANGES = {"weight": (0.05, 2.0), "length": (0.2, 4.0), "spring": (0.0, 1.0),
          "gravity": (0.0, 2.0), "drag": (0.0, 1.0), "hand": (0.0, 2.0)}

Vec = list[float]


# ---------------------------------------------------------------- small vector maths

def _add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _mul(a, s: float):
    return [a[0] * s, a[1] * s, a[2] * s]


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _norm(a) -> float:
    return math.sqrt(_dot(a, a))


def _ident():
    return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


def _apply(R, v):
    """R·v (R a list of rows)."""
    return [_dot(R[0], v), _dot(R[1], v), _dot(R[2], v)]


def _apply_t(R, v):
    """Rᵀ·v."""
    return [R[0][0] * v[0] + R[1][0] * v[1] + R[2][0] * v[2],
            R[0][1] * v[0] + R[1][1] * v[1] + R[2][1] * v[2],
            R[0][2] * v[0] + R[1][2] * v[1] + R[2][2] * v[2]]


def _rodrigues(w, angle: float):
    """The rotation by `angle` about the unit axis `w`."""
    x, y, z = w
    c, s = math.cos(angle), math.sin(angle)
    t = 1.0 - c
    return [[c + x * x * t, x * y * t - z * s, x * z * t + y * s],
            [y * x * t + z * s, c + y * y * t, y * z * t - x * s],
            [z * x * t - y * s, z * y * t + x * s, c + z * z * t]]


def _matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _orthonormal(R):
    """Gram–Schmidt on the columns, so rounding never shears the attitude."""
    c0 = [R[0][0], R[1][0], R[2][0]]
    c1 = [R[0][1], R[1][1], R[2][1]]
    n0 = _norm(c0) or 1.0
    c0 = _mul(c0, 1.0 / n0)
    c1 = _sub(c1, _mul(c0, _dot(c0, c1)))
    n1 = _norm(c1) or 1.0
    c1 = _mul(c1, 1.0 / n1)
    c2 = _cross(c0, c1)
    return [[c0[0], c1[0], c2[0]], [c0[1], c1[1], c2[1]], [c0[2], c1[2], c2[2]]]


def from_gravity(up_body) -> list[list[float]]:
    """The attitude (body → world) that puts the pad's measured up
    (`up_body`, its axes) on the world's +y, with no turn about the
    vertical: the shortest rotation between them."""
    n = _norm(up_body)
    if n < 1e-6:
        return _ident()
    u = _mul(up_body, 1.0 / n)
    world_up = [0.0, 1.0, 0.0]
    axis = _cross(u, world_up)
    s, c = _norm(axis), _dot(u, world_up)
    if s < 1e-9:
        return _ident() if c > 0 else [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]
    return _rodrigues(_mul(axis, 1.0 / s), math.atan2(s, c))


def box_for(w: float, h: float, camera=None) -> list[float]:
    """Half the width, half the height `camera` (a `view.CameraState`, by
    its pose and field of view; None the default camera) sees at the world
    origin's depth through a frame `w` × `h` px
    (`geometry.camera_px_per_unit`), and `DEPTH_HALF`: the box the hand and
    the shape are held in, world units from the screen's centre."""
    w, h = max(float(w), 1.0), max(float(h), 1.0)
    ppu = camera_px_per_unit(w, h, getattr(camera, "pose", None),
                             float(getattr(camera, "fov", EYE_FOV)))
    return [max(BOX_MIN, w / 2.0 / ppu), max(BOX_MIN, h / 2.0 / ppu), DEPTH_HALF]


DEFAULT_BOX = box_for(1920, 1080)      # a 16:9 output through the default camera


# ---------------------------------------------------------------- the state

@dataclass
class PoiState:
    """The poi's switches and dials (the `poi.*` params read and write
    them) and what it keeps between frames."""

    on: bool = False
    depth: bool = True
    guide: bool = True            # the handle, the string and the weight drawn (poi_guide.py)
    target: str = TARGET          # the node id of the world object the weight is
    weight: float = DEFAULTS["weight"]
    length: float = DEFAULTS["length"]
    spring: float = DEFAULTS["spring"]
    gravity: float = DEFAULTS["gravity"]
    drag: float = DEFAULTS["drag"]
    hand: float = DEFAULTS["hand"]
    driving: str | None = None    # the role of the pad it reads
    att: list = field(default_factory=_ident)       # the handle's attitude, body → world
    wrist: Vec = field(default_factory=lambda: [0.0, 0.0, 0.0])     # the hand, from home
    wrist_v: Vec = field(default_factory=lambda: [0.0, 0.0, 0.0])   # …and its velocity
    still: float = 0.0            # how long the pad has been still (STILL_S)
    calm: float = 0.0             # how long it has read quiet (`QUIET_*`, CALM_S)
    g_mag: float = 1.0            # the 1 g this pad reads: at settling, then learned while still
    g_seed: float = 1.0           # …what it read at settling (G_MAG_LEARN_G)
    a_lp: list | None = None      # the reading's short average (QUIET_LP_S, QUIET_JITTER_G)
    box: list = field(default_factory=lambda: list(DEFAULT_BOX))   # half-extents, world units
    reading: int = -1             # the pad's last reading seen (`Motion.reports`)
    stale: float = 0.0            # how long since a new one came (STALL_S)
    ball: Vec = field(default_factory=lambda: [0.0, -1.0, 0.0])
    ball_v: Vec = field(default_factory=lambda: [0.0, 0.0, 0.0])
    left: float = 0.0             # time not yet stepped (less than STEP_S)
    settled: bool = False         # the attitude has been set from gravity
    pan_home: list | None = None  # the pan's base under the poi; None: not adopted
    pan_last: list | None = None  # what the poi last wrote
    zoom_home: float | None = None
    zoom_last: float | None = None
    note: str = ""
    # the registry the homes and lasts are of: one `PoiState` is on both decks
    # (`app._share_experiments`), one pad's, and what it holds of a look goes no
    # further than the deck it took it from
    on_reg: Any = None
    on_deck: Any = None           # …and the deck that is, as a hand's commands name it

    def say(self, note: str) -> None:
        import sys
        self.note = note
        print(f"poi: {note}", file=sys.stderr)

    def stiffness(self) -> float:
        s = min(1.0, max(0.0, self.spring))
        return K_STIFF * (K_SOFT / K_STIFF) ** s

    def tip(self) -> Vec:
        """Where the string hangs from: the wrist, and the handle along the
        pad's +z — away from the player as the Joy-Con is held
        (−z would draw the tip toward the player)."""
        return _add(self.wrist, _apply(self.att, [0.0, 0.0, HANDLE]))

    def hang(self) -> None:
        """The weight still under the tip, the string stretched by its
        weight (m·g / k) as it would hang."""
        sag = max(self.weight, 1e-3) * G_WORLD * self.gravity / self.stiffness()
        drop = max(self.length, 1e-3) + sag
        self.ball = _add(self.tip(), [0.0, -min(drop, MAX_STRETCH * self.length), 0.0])
        self.ball_v = [0.0, 0.0, 0.0]

    def offset(self) -> Vec:
        """The weight in the world: where the shape is drawn from home. Its
        depth is measured from the tip's at rest (`HANDLE` toward the
        eye), so a weight hanging still is drawn at home's size."""
        return [self.ball[0], self.ball[1], self.ball[2] - HANDLE]


def readout(state: PoiState) -> str:
    """The dials in a few characters: ``1.00 · 0.30 · 0.20`` (length,
    weight, springiness)."""
    return f"{state.length:.2f} · {state.weight:.2f} · {state.spring:.2f}"


# ---------------------------------------------------------------- the params

def register(reg, state: PoiState, cfg: dict | None = None) -> None:
    """The `poi.*` params: meta switches, never saved (persist off) and
    never a performer's (modulatable off), as the totem's. `cfg`, the
    store's ``poi`` namespace, gives the dials' starting values (the only
    way they outlast a launch). `reg.poi` is the state the pad reads."""
    if f"{GROUP}.on" in reg:
        return
    reg.poi = state
    cfg = cfg if isinstance(cfg, dict) else {}
    for key, (lo, hi) in RANGES.items():
        v = cfg.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            setattr(state, key, min(hi, max(lo, float(v))))
    for key in ("depth", "guide"):
        if isinstance(cfg.get(key), bool):
            setattr(state, key, cfg[key])

    def release() -> None:
        for p, by in _released(state, reg):
            p.nudge(by)

    def set_on(v) -> None:
        v = bool(v)
        if v == state.on:
            return
        if not v:
            release()
        state.on = v
        state.driving = None
        state.say(f"on — {readout(state)}" if v else "off")
    reg.toggle(f"{GROUP}.on", "Poi", lambda: state.on, set_on, group=GROUP,
               persist=False, modulatable=False,
               tip="A DualSense as the handle of a poi (an experiment): the shape "
                   "is the weight on its string, swung by the pad. ✕ (or D-pad ↓) resets. A Joy-Con "
                   "doesn't drive it: its sensors move no position.")

    tips = {
        "weight": ("Poi weight", "{:.2f}", True,
                   ("The weight on the string: heavier stretches the string further, "
                    "carries its swing longer and answers the hand later.")),
        "length": ("Poi string length", "{:.2f}", True,
                   "The string's rest length, in the shape's radii."),
        "spring": ("Poi springiness", "{:.2f}", False,
                   "0, a cord that barely stretches; 1, a bungee that bounces."),
        "gravity": ("Poi gravity", "{:.2f}×", False,
                    "Gravity on the weight, × the world's; 0 is a poi in orbit."),
        "drag": ("Poi air drag", "{:.2f}", False,
                 "How fast the air takes the swing out."),
        "hand": ("Poi hand push", "{:.2f}×", False,
                 ("How much the hand's push (the accelerometer) moves the handle; 0 is "
                  "the wrist's turn alone.")),
    }
    for key, (label, f, log, tip) in tips.items():
        lo, hi = RANGES[key]

        def put(v, key=key, lo=lo, hi=hi) -> None:
            v = float(v)
            if math.isfinite(v):
                setattr(state, key, min(hi, max(lo, v)))
        reg.continuous(f"{GROUP}.{key}", label, lambda key=key: getattr(state, key), put,
                       lo=lo, hi=hi, log=log, fmt=lambda v, f=f: f.format(v), group=GROUP,
                       persist=False, modulatable=False, tip=tip)
    reg.toggle(f"{GROUP}.depth", "Poi depth zooms", lambda: state.depth,
               lambda v: setattr(state, "depth", bool(v)), group=GROUP,
               persist=False, modulatable=False,
               tip="The weight swinging toward the eye grows the shape, away shrinks it.")

    def set_target(v) -> None:
        v = str(v).strip()
        if v != state.target:
            release()                     # the old target back where the poi found it
            state.target = v
    reg.text(f"{GROUP}.target", "Poi target", lambda: state.target, set_target, group=GROUP,
             persist=False,
             tip="The node the weight is, by its id: shape.1, a point cloud's cloud.1.")

    reg.toggle(f"{GROUP}.guide", "Poi guide", lambda: state.guide,
               lambda v: setattr(state, "guide", bool(v)), group=GROUP,
               persist=False, modulatable=False,
               tip="The handle, the string and a marker on the weight, drawn over each "
                   "output that shows the hands (its hands switch mutes them too).")

    def fire_reset() -> None:
        reset(state)
    reg.trigger(f"{GROUP}.reset", "Poi reset", fire_reset, group=GROUP, modulatable=False,
                tip="The handle's heading straight ahead from where the pad is, the weight "
                    "hanging still. The pad's ✕ (or D-pad ↓).")


def reset(state: PoiState) -> None:
    """The handle re-levelled from gravity on the next step, the wrist
    home, the weight hanging still."""
    state.settled = False
    state.att = _ident()
    state.wrist, state.wrist_v = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    state.still, state.stale, state.calm, state.a_lp = 0.0, 0.0, 0.0, None
    state.left = 0.0
    state.hang()
    state.say(f"reset — {readout(state)}")


def configured(cfg) -> dict:
    """The store's ``poi`` namespace, or {} (a scalar ``"poi": true`` is no object)."""
    section = cfg.get("poi") if isinstance(cfg, dict) else None
    return section if isinstance(section, dict) else {}


def drives(state: PoiState | None, role: str) -> bool:
    """Is the poi reading the pad of `role` now?"""
    return state is not None and state.on and state.driving == role


def will_drive(state: PoiState | None, pad, role: str) -> bool:
    """Will the poi read the pad of `role` this frame — it reads it now, or
    reads none and this pad has sensors? What Learn asks before `act`."""
    if state is None or not state.on or not _live(pad):
        return False
    return state.driving is None or state.driving == role


def state_of(reg) -> PoiState | None:
    """The registry's poi state (`reg.poi`), or None."""
    s = getattr(reg, "poi", None) if reg is not None else None
    return s if is_state(s) else None


def is_state(obj) -> bool:
    """Duck-typed, as `totem.is_state`: a hot reload of this module makes a
    new class the live state is not an instance of (until re-classed)."""
    return (not callable(obj) and isinstance(getattr(obj, "on", None), bool)
            and hasattr(obj, "driving") and hasattr(obj, "ball"))


def owns_pan(reg) -> bool:
    """Is a poi swinging this deck's target (the totem's tilt-pan steps aside)?"""
    state = state_of(reg)
    return state is not None and state.on and (state.on_reg is None or state.on_reg is reg)


def guides(state: PoiState, reg) -> bool:
    """Is its guide on the picture of the deck over `reg`? The deck its pad is on,
    or with no pad driving, the deck on air (the meta controller's lead). A renderer with
    no deck behind it (`reg` None: a test's) draws it."""
    if reg is None:
        return True
    if state.on_reg is not None:
        return state.on_reg is reg
    meta_reg = getattr(reg, "meta_reg", None)
    return meta_reg is None or meta_reg.on_air_reg is None or meta_reg.on_air_reg is reg


NO_POSITION = "a Joy-Con moves no position: the poi needs a DualSense"


def no_position(pad) -> bool:
    """Is `pad` one whose sensors move no position? The Nintendo pads
    (buttons, sticks, the gyro and shake; an IMU this size cannot hold a
    place). Every other pad is unaffected."""
    return getattr(getattr(pad, "model", None), "family", "") == "nintendo"


def _live(pad) -> bool:
    has = getattr(pad, "has", None)
    lanes = getattr(pad, "motion_lanes", None)
    if no_position(pad):
        return False
    return (bool(getattr(pad, "on", False)) and has is not None and has("motion")
            and lanes is not None and lanes() is not None)


# ---------------------------------------------------------------- one frame

def step(state: PoiState | None, pad, reg, dt: float, role: str = "", *, hand: Any) -> None:
    """One frame of the pad of `role` (gamepad.Pad, duck-typed), written by its `hand`
    (`surface.controller.On`, on `reg`'s deck): the reset
    button, the handle from the sensors, the weight on its string, the
    shape where the weight is. Nothing while the poi is off or reads
    another pad."""
    if state is None or not state.on:
        return
    if state.driving is not None and state.driving != role:
        return
    if not _live(pad):
        if state.driving == role:
            state.driving = None
            state.say("the pad's sensors went quiet")
        elif state.driving is None and no_position(pad) and state.note != NO_POSITION:
            state.say(NO_POSITION)              # once: on, with only a Joy-Con, nothing moves
        return
    if state.on_reg is not None and state.on_reg is not reg:
        # another deck than it last wrote, by whichever road (a move, a pad back
        # after its sensors dropped, another pad): that deck's shape back home
        here, hand = hand, hand.to(state.on_deck)
        hand.nudge(*_released(state, state.on_reg))
        hand = here
        state.on_reg, state.on_deck, state.driving = None, None, None
    if state.driving is None:
        state.driving, state.on_reg, state.on_deck = role, reg, hand.deck
        reset(state)
        state.say(f"reading {role or 'the pad'} — {readout(state)}")
    _buttons(state, pad, reg, hand)
    dt = min(max(0.0, float(dt)), MAX_STEPS * STEP_S)
    motion = pad.motion
    gyro_dps = [float(v) for v in getattr(motion, "gyro", (0.0, 0.0, 0.0))]
    accel = [float(v) for v in getattr(motion, "accel", None) or
             getattr(motion, "gravity", None) or (0.0, 1.0, 0.0)]
    take = getattr(motion, "take_turn", None)
    try:
        turn = take("poi") if take is not None else None    # every report's, our own share
    except TypeError:
        turn = None                    # a Motion without taps: the frame's reading
    if turn is None:
        turn = [v * dt for v in gyro_dps]
    reports = getattr(motion, "reports", None)
    fresh = reports is None or reports != state.reading
    state.reading = reports if reports is not None else state.reading
    state.stale = 0.0 if fresh else state.stale + dt
    stalled = state.stale >= STALL_S
    reading = accel if not stalled and _has_gravity(accel) else None
    if not state.settled:
        g = list(getattr(motion, "gravity", None) or accel)
        if reading is None or not _has_gravity(g) or _norm(g) > VALID_G[1]:
            _write(state, reg, hand)             # the sensor not yet on: wait for gravity
            return
        state.att = from_gravity(g)
        state.g_mag = state.g_seed = _seed_of(_norm(g), _norm(reading))
        state.settled = True
        state.hang()
    _stillness(state, reading, stalled, gyro_dps, dt)
    _attitude(state, [math.radians(v) for v in turn], reading, dt)
    tip0 = state.tip()
    _hand(state, reading, dt, _norm(gyro_dps))
    tip1 = state.tip()
    state.left += dt
    n = min(MAX_STEPS, int(state.left / STEP_S))
    state.left -= n * STEP_S
    for k in range(n):                 # the tip moved over the frame: each step a part of the way
        f = (k + 1) / n
        _physics(state, [a + (b - a) * f for a, b in zip(tip0, tip1, strict=True)], STEP_S)
    _write(state, reg, hand)


def _seed_of(low_passed: float, reading: float) -> float:
    """This pad's 1 g at settling, so its calibration is no push: the low-passed
    gravity if the reading agrees and it could be a calibration. Otherwise 1: a
    swing (one sample of 2 g is no 1 g) or `gravity` still rising from a sensor
    not yet on, and a pad off by a little then learns the rest."""
    if abs(low_passed - reading) < STILL_G and abs(low_passed - 1.0) <= G_SEED_MAX:
        return low_passed
    return 1.0


def _has_gravity(accel) -> bool:
    """Is there gravity in the reading (`VALID_G`)? A sensor not yet on reads
    zeros. A hard swing reads well over 1 g, and is a reading."""
    n = _norm(accel)
    return math.isfinite(n) and n >= VALID_G[0]


def _buttons(state: PoiState, pad, reg, hand) -> None:
    named = getattr(pad, "buttons_named", {}) or {}
    code = named.get(RESET_BUTTON)
    if (code is not None and pad.pressed(code)) or pad.hat_pressed(HAT_DOWN):
        p = reg.get(f"{GROUP}.reset") if hasattr(reg, "get") else None
        if p is not None:
            hand.move(p, "fire")
        else:
            reset(state)


def _stillness(state: PoiState, accel, stalled: bool, gyro_dps, dt: float) -> None:
    """How long the pad has been still: turning slower than `STILL_DPS` with
    a push (its accel through the attitude, the 1 g it reads taken out) under
    `STILL_G`. Not |accel| near 1 g alone: a gentle push sideways reads near
    1 g too, and taking it for gravity would tilt the attitude into it and
    swallow the move. But a wrong attitude reads as a push, a push means "not
    still", and only a still pad is corrected: so the sensors alone can say so
    too, in `CALM_S`: hardly turning (`QUIET_DPS`) and the reading within
    `QUIET_JITTER_G` of its own short average (a carry's push leads that by
    more than a resting pad's noise; a steady one that long can't be told from
    a wrong attitude). Still, with the attitude agreeing, the 1 g this pad
    reads is learned within `G_MAG_LEARN_G` of what it settled on. A stalled
    pad is still; a reading with no gravity in it says nothing, so isn't."""
    if accel is None:
        state.still = state.still + dt if stalled else 0.0
        state.calm, state.a_lp = 0.0, None
        return
    rate, a = _norm(gyro_dps), _norm(accel)
    lp = state.a_lp if state.a_lp is not None else list(accel)
    steady = _norm(_sub(accel, lp)) < QUIET_JITTER_G
    k = 1.0 - math.exp(-dt / QUIET_LP_S)
    state.a_lp = [p + (q - p) * k for p, q in zip(lp, accel, strict=True)]
    lin = _norm(_sub(_apply(state.att, accel), [0.0, state.g_mag, 0.0]))
    quiet = rate < QUIET_DPS and steady
    state.calm = state.calm + dt if quiet else 0.0
    if rate < STILL_DPS and (lin < STILL_G or state.calm >= CALM_S):
        state.still += dt
    else:
        state.still = 0.0
    if state.still >= STILL_S and lin < STILL_G:
        state.g_mag += (a - state.g_mag) * (1.0 - math.exp(-dt / G_MAG_S))
        state.g_mag = min(state.g_seed + G_MAG_LEARN_G, max(state.g_seed - G_MAG_LEARN_G, state.g_mag))


def _attitude(state: PoiState, turn, accel, dt: float) -> None:
    """The frame's turn (radians about the pad's x, y, z, every report's:
    R ← R·exp(turn)), then — only while the pad is still (`_stillness`),
    when the accel is gravity alone — the tilt pulled toward it. `accel`
    None: no reading, no pull."""
    w = list(turn)
    a = _norm(accel) if accel is not None else 0.0
    if a > 1e-6 and state.still >= STILL_S:
        measured = _mul(accel, 1.0 / a)               # up, in the pad's axes
        predicted = _apply_t(state.att, [0.0, 1.0, 0.0])
        w = _add(w, _mul(_cross(measured, predicted), TILT_GAIN * dt))
    angle = _norm(w)
    if angle > 1e-9:
        state.att = _orthonormal(_matmul(state.att, _rodrigues(_mul(w, 1.0 / angle), angle)))


def _push(state: PoiState, accel) -> Vec:
    """The hand's push in the world, world units / s²: the specific force
    turned into the world with the 1 g this pad reads (`g_mag`) taken out,
    × `poi.hand`; below `HAND_DEADBAND_G`, none."""
    lin = _sub(_apply(state.att, accel), [0.0, state.g_mag, 0.0])       # in g
    if _norm(lin) <= HAND_DEADBAND_G or state.hand <= 0.0:
        return [0.0, 0.0, 0.0]
    return _mul(lin, G_MPS2 * UNITS_PER_M * state.hand)


def _hand(state: PoiState, accel, dt: float, rate_dps: float = 0.0) -> None:
    """The hand where the pad has been carried: its push integrated into
    a velocity and that into a place, which stays where it ends — no pull
    home (a reference frame that does not centre
    itself, as a Wii remote's). While the pad is still (`STILL_*`) its
    velocity is zeroed, so the drift a double integral gathers cannot run
    on between moves; A puts the hand home. `accel` None (no new reading
    for `STALL_S`, or no gravity in it): no push. Held in the box (`_bound`)."""
    if state.still >= STILL_S:
        state.wrist_v = [0.0, 0.0, 0.0]
    else:
        push = _push(state, accel) if accel is not None else [0.0, 0.0, 0.0]
        state.wrist_v = _add(state.wrist_v, _mul(push, dt))
        # spinning hard (a poi swung round), the attitude's small errors leak
        # gravity into the push for as long as the spin lasts and no still
        # moment comes to zero it: the velocity bleeds, more the faster the
        # spin. A carry turns little, so it is untouched; the place is never
        # pulled home
        over = max(0.0, rate_dps - SPIN_DPS) / SPIN_DPS
        if over:
            state.wrist_v = _mul(state.wrist_v, math.exp(-min(1.0, over) * SPIN_BLEED * dt))
    state.wrist = _add(state.wrist, _mul(state.wrist_v, dt))
    _bound(state, state.wrist, state.wrist_v)


def box_limits(state: PoiState) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Where the hand may be, (low, high): the box's half-extents each way
    from the screen's centre, with the pan's home offsetting it (y down), and
    the depth each way from home (a weight hanging from the tip has `offset()`'s
    depth equal to the wrist's); with `poi.depth` off, no depth shows, so no
    wall there."""
    hx, hy, hz = state.box
    home = state.pan_home if state.pan_home is not None else (0.0, 0.0)
    if not state.depth:
        hz = math.inf
    return ((-hx - home[0], home[1] - hy, -hz),
            (hx - home[0], home[1] + hy, hz))


def _bound(state: PoiState, p: Vec, v: Vec) -> None:
    """`p` (the wrist) held in the box (`box_limits`) and its velocity stopped
    at the wall, in place."""
    lo, hi = box_limits(state)
    for i in range(3):
        if p[i] < lo[i]:
            p[i] = lo[i]
            v[i] = max(v[i], 0.0)
        elif p[i] > hi[i]:
            p[i] = hi[i]
            v[i] = min(v[i], 0.0)


def _physics(state: PoiState, tip, h: float) -> None:
    """One fixed step of the weight on its string from `tip` (where the
    tip is this far into the frame; semi-implicit Euler: velocity, then
    place)."""
    m = max(state.weight, 1e-3)
    L = max(state.length, 1e-3)
    k = state.stiffness()
    d = _sub(state.ball, tip)
    dist = _norm(d)
    force = [0.0, -G_WORLD * state.gravity * m, 0.0]
    force = _sub(force, _mul(state.ball_v, state.drag))
    if dist > L and dist > 1e-9:
        u = _mul(d, 1.0 / dist)
        along = _dot(state.ball_v, u)
        c = 2.0 * STRING_ZETA * math.sqrt(k * m)
        force = _sub(force, _mul(u, k * (dist - L) + c * along))
    state.ball_v = _add(state.ball_v, _mul(force, h / m))
    state.ball = _add(state.ball, _mul(state.ball_v, h))
    d = _sub(state.ball, tip)
    dist = _norm(d)
    if dist > MAX_STRETCH * L:                        # a runaway stretch is held at the stop
        u = _mul(d, 1.0 / dist)
        state.ball = _add(tip, _mul(u, MAX_STRETCH * L))
        out = _dot(state.ball_v, u)
        if out > 0:
            state.ball_v = _sub(state.ball_v, _mul(u, out))


# ---------------------------------------------------------------- the shape where the weight is

def _param(reg, pid: str):
    return reg.get(pid) if hasattr(reg, "get") else None


def _write(state: PoiState, reg, hand) -> None:
    """Home + the weight's offset onto the pan (x right, y down) and, with
    `poi.depth`, home × 2^(depth · DEPTH_OCTAVES) onto the zoom, the shape held
    to the box (the weight itself swings on past it). A base that is not what
    the poi last wrote was written by someone else: it is that axis's new home.
    The target's pose, by its params (`world.pose_ids`); a target with none
    moves nothing."""
    ids = pose_ids(state.target)
    if ids is None:
        return
    px, py = _param(reg, ids["x"]), _param(reg, ids["y"])
    off = state.offset()
    hx, hy, hz = state.box
    if px is not None and py is not None:
        now = [float(px.base), float(py.base)]
        if state.pan_home is None or state.pan_last is None:
            state.pan_home = now
        else:                                         # each axis on its own
            state.pan_home = [n if abs(n - last) > 1e-6 else home for n, last, home
                              in zip(now, state.pan_last, state.pan_home, strict=True)]
        x = _clamp_to(px, min(hx, max(-hx, state.pan_home[0] + off[0])))
        y = _clamp_to(py, min(hy, max(-hy, state.pan_home[1] - off[1])))
        hand.nudge((px, x - now[0]), (py, y - now[1]))
        state.pan_last = [float(px.base), float(py.base)]
    zoom = _param(reg, ids["scale"])
    if zoom is not None:
        now = float(zoom.base)
        if state.zoom_home is None or state.zoom_last is None or (
                abs(now - state.zoom_last) > 1e-9 * max(1.0, abs(now))):
            state.zoom_home = now
        factor = 2.0 ** (min(hz, max(-hz, off[2])) * DEPTH_OCTAVES) if state.depth else 1.0
        hand.nudge((zoom, _clamp_to(zoom, state.zoom_home * factor) - now))
        state.zoom_last = float(zoom.base)


def _clamp_to(p, v: float) -> float:
    lo, hi = getattr(p, "lo", -math.inf), getattr(p, "hi", math.inf)
    return min(hi, max(lo, v))


def _released(state: PoiState, reg) -> list[tuple[Any, float]]:
    """Switched off: the moves that take the pan and the zoom back to the home the poi found
    (each axis unless someone else has written it since), which it forgets. On the
    deck it wrote them on, whichever deck asks."""
    moves: list[tuple[Any, float]] = []
    reg = state.on_reg if state.on_reg is not None else reg
    ids = pose_ids(state.target)
    if ids is None:
        state.pan_home = state.pan_last = None
        state.zoom_home = state.zoom_last = None
        return moves
    px, py = _param(reg, ids["x"]), _param(reg, ids["y"])
    if state.pan_home is not None and state.pan_last is not None and px is not None \
            and py is not None:
        for p, home, last in zip((px, py), state.pan_home, state.pan_last, strict=True):
            if abs(float(p.base) - last) <= 1e-6:
                moves.append((p, home - float(p.base)))
    zoom = _param(reg, ids["scale"])
    if (state.zoom_home is not None and state.zoom_last is not None and zoom is not None
            and abs(float(zoom.base) - state.zoom_last) <= 1e-9 * max(1.0, abs(state.zoom_last))):
        moves.append((zoom, state.zoom_home - float(zoom.base)))
    state.pan_home = state.pan_last = None
    state.zoom_home = state.zoom_last = None
    return moves
