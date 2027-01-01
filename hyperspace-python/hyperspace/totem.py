"""The Joy-Con as a 4D totem — an experiment.

A pad with motion sensors (a Joy-Con, a DualSense) held in the hand turns
the shape `totem.target` names by its node id (`shape.1`): its gyro,
integrated, drives **three of the six rotation
planes** of its spin, and its tilt holds it off centre (not a Joy-Con's:
`poi.no_position`).
Off by default
(`totem.on`), and nothing here runs while it is off.

**The planes.** A turn about one of the pad's axes is a turn in the plane
that leaves that axis out. The pad's axes (pads/gesture.py: x right, y up
out of the face, z toward the player) are the world's (geometry.model_points:
x right, y up, z toward the eye) when the pad is held face up, pointing at
the screen. So by default

    about x → YZ      about y → XZ      about z → XY

and each axis can be thrown into the fourth dimension instead (`totem.w.x`
/ `.y` / `.z`, latched by the pad's X / Y / B):

    about x → XW      about y → YW      about z → ZW

Three planes are live at once, always one per axis; a plane an axis leaves
keeps its angle and the plane it takes continues from its own. The angles
are written as the app already composes them — `<target>.phase.<plane>`, which
`geometry.rotate4` applies in its fixed order XY, XZ, YZ, XW, YW, ZW — so
three integrated angles composed in that order are not a general path
through SO(4): a big turn about two axes at once lands where Euler angles
do, not where the pad is. Fine for a test.

**While it is on the totem owns the turn**: each frame it writes all six
`<target>.phase.*` from its own angles (adopted from the phases when it took
over, so nothing jumps), so the planes' own spin (`<target>.plane.*`, the
integrator) is held where the totem has it. A performer route on a phase
(a hand) still adds its offset on top: the totem writes the base, as a
scene-setter does (`Param.set`), and adds no writer path (ARCHITECTURE
§3.2). Off, the integrator carries on from where the totem left it.

**Position.** The sensors cannot give one: the accelerometer integrated
twice drifts away in seconds. The stand-in is tilt — the pad's roll and
pitch from gravity (`gesture.Motion`), against the pose at the last reset —
moved onto the target's position (`PAN_PER_RAD` world units a radian, at most
`PAN_MAX`), smoothed: right side down moves the shape right, the far end
up moves it up, and levelling the pad brings it back. Written as a
relative move on the base (`Param.nudge`, as the sticks' turn), so it
composes with whatever else sets the pan, and it lands in undo as a
turn does. Note the coupling: tipping the pad to turn the shape about x
or z also tilts it, so the shape slides as it turns (`totem.pan` off
for the turn alone).

**The turn is integrated per report**, not here: each report's rate,
less a soft dead band (`gesture.TURN_DEADBAND_DPS`; a still Joy-Con reads
up to ~2 deg/s), times its own time — summed on the hid reader's thread
(`pads.tape.Turn`), else by `gesture.Motion.step` — into an angle the totem
takes each frame (`Motion.take_turn`). A report that stalls adds no turn,
two reports between frames both count, a slow frame loses none.

**Reset** (A, or the D-pad's down on a pad that has one; a pad with a layout
of its own, a Joy-Con, has its reset there: − on the L, + on the R, and its
A goes back to its row): the target's own `<target>.reset`
(every phase, the turn, the zoom and the pan to their rests, the 3D
switch's held pose dropped — the shape congruent with the world's axes),
then the pad's pose now becomes the reference the tilt is measured from.

**Letting go.** Off, the pan the tilt added is taken back. A pad that
stops being read for `LOST_S` (its device gone) lets the totem go: the
header says "(no pad)" and the next pad with sensors takes over. The pad
is named by its device role (its entry's `role`, "pad" for the
first), which every pad has its own of — not the router's qualifier,
which is "" for the primary.

While the totem drives a pad, that pad's rows on the buttons it uses
(`SKIP`) do not fire (the factory's A / B / X / Y toggles would otherwise
flip the faces and the points with every plane switch).

A leaf but for its sibling poi.py (a leaf: whether a poi owns the pan);
the registry and the pad are duck-typed.
"""

from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from . import poi
from .world import pose_ids

GROUP = "totem"
TARGET = "shape.1"        # totem.target's default: the node id of a patch's first shape
# the six planes in the app's order (geometry.PLANES; a test holds them equal)
PLANES = ("XY", "XZ", "YZ", "XW", "YW", "ZW")
AXES = ("x", "y", "z")
# body axis → (its 3-space plane, its W plane)
AXIS_PLANES = (("YZ", "XW"), ("XZ", "YW"), ("XY", "ZW"))
# rotate4 turns axis a toward axis b by +angle in plane (a, b): a right-hand
# turn about +x takes y toward z (YZ +), about +z takes x toward y (XY +),
# about +y takes z toward x (XZ −). A W plane takes its axis's sign
AXIS_SIGN = (1.0, -1.0, 1.0)
W_BUTTON = ("W", "N", "E")        # the button that throws each axis into W (west, north, east)
RESET_BUTTON = "S"
HAT_DOWN = 4                      # GLFW's hat bit (gamepad.HAT_DOWN; a test holds them equal)
# the pad's rows the totem holds off while it drives (`Router.pad(skip=)`)
SKIP = frozenset({*(f"pad:{b}" for b in (*W_BUTTON, RESET_BUTTON)), "hat:S"})

LOST_S = 0.5                      # no step from the pad it reads this long: it lets go
PAN_PER_RAD = 1.5                 # world units of pan per radian of tilt
PAN_MAX = 3.0                     # …and no further each way
PAN_SMOOTH_S = 0.08


def _fold(a: float) -> float:
    return math.remainder(a, 2 * math.pi)


def _ease(dt: float, tau: float) -> float:
    return 1.0 - math.exp(-dt / tau) if tau > 0 else 1.0


def plane_of(axis: int, w: bool) -> str:
    """The plane a turn about body axis `axis` (0 x, 1 y, 2 z) drives."""
    return AXIS_PLANES[axis][1 if w else 0]


def live_planes(w) -> tuple[str, str, str]:
    """The three planes the gyro drives, one per axis."""
    return tuple(plane_of(i, bool(w[i])) for i in range(3))


def readout(state: TotemState) -> str:
    """The live mode in a few characters: ``YZ · XZ · ZW``."""
    return " · ".join(live_planes(state.w))


@dataclass
class TotemState:
    """The totem's switches (the `totem.*` params read and write them) and
    what it keeps between frames."""

    on: bool = False
    w: list[bool] = field(default_factory=lambda: [False, False, False])
    pan: bool = True
    ang: list[float] = field(default_factory=lambda: [0.0] * 6)   # radians, PLANES order
    driving: str | None = None    # the role of the pad it reads, None while it reads none
    seen: float = 0.0             # when (monotonic) the pad it reads last stepped it
    ref: tuple[float, float] | None = None    # (roll, pitch) radians at the reset
    pan_out: list[float] = field(default_factory=lambda: [0.0, 0.0])   # the pan it has added
    target: str = TARGET          # the node id of the world object it turns and moves
    note: str = ""                # the last change, for the terminal and the pad window
    # the registry `ang`, `ref` and `pan_out` are of: one `TotemState` is on both
    # decks (`app._share_experiments`), one pad's, and what it holds of a look
    # goes no further than the deck it took it from
    on_reg: Any = None
    on_deck: Any = None           # …and the deck that is, as a hand's commands name it

    def say(self, note: str) -> None:
        self.note = note
        print(f"totem: {note}", file=sys.stderr)


def register(reg, state: TotemState) -> None:
    """The `totem.*` params: meta switches, never saved (persist off) and
    never a performer's (modulatable off) — an experiment touches no
    loadable patch and nothing saves it. `reg.totem` is the state the pad device reads."""
    if f"{GROUP}.on" in reg:
        return
    reg.totem = state

    def give_back() -> None:
        for p, by in _given_back(state, reg):
            p.nudge(by)

    def set_on(v) -> None:
        v = bool(v)
        if v != state.on:
            state.on = v
            state.driving = None           # the next step takes over afresh
            if not v:
                give_back()
            state.say(f"on — {readout(state)}" if v else "off")
    reg.toggle(f"{GROUP}.on", "Totem", lambda: state.on, set_on, group=GROUP,
               persist=False, modulatable=False,
               tip="The Joy-Con as a 4D totem (an experiment): its gyro turns "
                   "three of the six rotation planes, and a DualSense's tilt moves the shape (a Joy-Con's "
                   "moves nothing). The west / north / east buttons "
                   "throw the x / y / z turn into the W planes; the south button (a Joy-Con's − or +) resets.")
    for i, axis in enumerate(AXES):
        def set_w(v, i=i, axis=axis) -> None:
            v = bool(v)
            if v != state.w[i]:
                state.w[i] = v
                state.say(f"{axis} → {plane_of(i, v)}  ({readout(state)})")
        reg.toggle(f"{GROUP}.w.{axis}", f"Totem {axis} in W",
                   lambda i=i: state.w[i], set_w, group=GROUP,
                   persist=False, modulatable=False,
                   tip=f"A turn about the pad's {axis} drives {plane_of(i, True)} instead of "
                       f"{plane_of(i, False)}. The pad's {('west', 'north', 'east')[i]} button latches it.")
    def set_target(v) -> None:
        v = str(v).strip()
        if v != state.target:
            give_back()                   # the old target's pan back where it was
            state.target = v
            state.driving = None          # the next step adopts the new target's phases
    reg.text(f"{GROUP}.target", "Totem target", lambda: state.target, set_target,
             group=GROUP, persist=False,
             tip="The node the totem turns and moves, by its id: shape.1 (a point "
                 "cloud's cloud.1 has no phases: only its tilt moves it).")
    reg.toggle(f"{GROUP}.pan", "Totem tilt pans", lambda: state.pan,
               lambda v: setattr(state, "pan", bool(v)), group=GROUP,
               persist=False, modulatable=False,
               tip="The pad's tilt (from gravity) moves the shape off centre; level, it "
                   "comes back. The stand-in for a position the sensors cannot give.")

    def fire_reset() -> None:
        reset(state, reg)
    reg.trigger(f"{GROUP}.reset", "Totem reset", fire_reset, group=GROUP, modulatable=False,
                tip="The view's own reset (every phase, the turn, the zoom and the pan) "
                    "and the pad's pose now the reference. The pad's south button (a Joy-Con's − or +).")


def reset(state: TotemState, reg) -> None:
    """The target's own reset (`<target>.reset`) — one reset, not a copy of its list —
    then the totem's angles read back from the phases it left and the tilt
    re-referenced on the next step."""
    get = reg.get if hasattr(reg, "get") else (lambda pid: None)
    phases = [q for n in PLANES if (q := get(f"{state.target}.phase.{n}")) is not None]
    # a phase a route modulates keeps its base apart from the view: the
    # view's write would land in that base as a turn at the frame's apply
    # (Param.apply), so its object is put back and the base goes to 0
    held = {id(q): q.get() for q in phases if q.modulated}
    p = get(f"{state.target}.reset")
    if p is not None:
        p.fire()
    for q in phases:
        if id(q) in held:
            q.put(held[id(q)])
        q.set(0.0)
    if state.on_reg is None or state.on_reg is reg:
        state.ang = [_base(reg, f"{state.target}.phase.{n}") for n in PLANES]
        state.ref = None
        state.pan_out = [0.0, 0.0]      # the reset zeroed the pan, the totem's share with it
    # (else a reset of a deck the totem is not on: that deck's view, none of its angles)
    state.say(f"reset — {readout(state)}")


def _given_back(state: TotemState, reg) -> list[tuple[Any, float]]:
    """The moves that take back the pan the tilt added (off, or a pad letting go), on the deck
    it added it to, whichever deck asks; the totem's share is none from here."""
    moves = []
    reg = state.on_reg if state.on_reg is not None else reg
    ids = pose_ids(state.target) or {}
    for j, axis in enumerate("xy"):
        pid = ids.get(axis)
        p = reg.get(pid) if pid is not None and hasattr(reg, "get") else None
        if state.pan_out[j] and p is not None:
            moves.append((p, -state.pan_out[j]))    # what was applied, so never past a stop
    state.pan_out = [0.0, 0.0]
    return moves


def _take_back(state: TotemState, reg, hand) -> None:
    """`_given_back`, by the pad's own hand."""
    hand = hand.to(state.on_deck if state.on_reg is not None else hand.deck)
    hand.nudge(*_given_back(state, reg))


def _turn(state: TotemState, reg, hand) -> None:
    """The target's six phases at the totem's angles, as one batch."""
    got = reg.get if hasattr(reg, "get") else (lambda pid: None)
    phases = [got(f"{state.target}.phase.{n}") for n in PLANES]
    hand.nudge(*((p, a - float(p.base)) for p, a in zip(phases, state.ang, strict=True) if p is not None))


def _base(reg, pid: str) -> float:
    p = reg.get(pid) if hasattr(reg, "get") else None
    return float(p.base) if p is not None else 0.0


def drives(state: TotemState | None, role: str) -> bool:
    """Is the totem reading the pad of `role` now?"""
    return state is not None and state.on and state.driving == role


def will_drive(state: TotemState | None, pad, role: str, now: float | None = None) -> bool:
    """Will the totem read the pad of `role` this frame — it reads it now,
    or it reads none (or a pad gone quiet) and this pad has sensors? What
    Learn asks before `act` runs the take-over (`step`)."""
    if state is None or not state.on or not _live(pad):
        return False                  # a pad with no live sensors is let go (`step`)
    now = time.monotonic() if now is None else now
    return state.driving is None or state.driving == role or now - state.seen > LOST_S


def reading(state: TotemState | None, now: float | None = None) -> str | None:
    """The role of the pad the totem reads, or None — off, reading none, or
    the pad it read not heard from for `LOST_S` (its device gone)."""
    if state is None or not state.on or state.driving is None:
        return None
    now = time.monotonic() if now is None else now
    return state.driving if now - state.seen <= LOST_S else None


def state_of(reg) -> TotemState | None:
    """The registry's totem state (`reg.totem`), or None — none registered,
    or a stub's something else. The one rule the pad device and the deck
    ask."""
    s = getattr(reg, "totem", None) if reg is not None else None
    return s if is_state(s) else None


def is_state(obj) -> bool:
    """Duck-typed: is `obj` a totem state? Not `isinstance` — a hot reload
    of this module makes a new class the live state is not an instance of
    (until it is re-classed); a stub registry's function is not one."""
    return (not callable(obj) and isinstance(getattr(obj, "on", None), bool)
            and hasattr(obj, "driving") and hasattr(obj, "ang"))


def _live(pad) -> bool:
    has = getattr(pad, "has", None)
    lanes = getattr(pad, "motion_lanes", None)
    return (bool(getattr(pad, "on", False)) and has is not None and has("motion")
            and lanes is not None and lanes() is not None)


def step(state: TotemState | None, pad, reg, dt: float, role: str = "",
         now: float | None = None, *, hand: Any) -> None:
    """One frame of the pad of device role `role` (gamepad.Pad,
    duck-typed), written by its `hand` (`surface.controller.On`, on `reg`'s deck): the buttons, the turn since the last frame into the three
    live planes, the tilt onto the pan. Nothing while the totem is off, or
    reads another pad heard from within `LOST_S` (`now`, monotonic)."""
    if state is None or not state.on:
        return
    now = time.monotonic() if now is None else now
    if state.driving is not None and now - state.seen > LOST_S:
        # the pad it read went quiet (its device gone): let go — the same
        # pad coming back takes over afresh, as any other would
        state.say(f"{state.driving or 'the pad'} went quiet")
        state.driving = None
        _take_back(state, reg, hand)              # …and the shape comes back meanwhile
    if state.driving is not None and state.driving != role:
        return                                    # another pad holds it
    if not _live(pad):
        if state.driving == role:
            state.driving = None
            _take_back(state, reg, hand)
            state.say("the pad's sensors went quiet")
        return
    motion = pad.motion
    take = getattr(motion, "take_turn", None)
    turn = take() if take is not None else (0.0, 0.0, 0.0)
    if state.driving is not None and state.on_reg is not reg:
        state.driving = None                      # its pad moved decks: this deck's angles
    if state.driving is None:                     # taking over: nothing jumps
        _take_back(state, reg, hand)
        state.driving, state.on_reg, state.on_deck = role, reg, hand.deck
        state.ang = [_base(reg, f"{state.target}.phase.{n}") for n in PLANES]
        state.ref = None
        turn = (0.0, 0.0, 0.0)                    # what it turned before is not ours
        state.say(f"reading {role or 'the pad'} — {readout(state)}")
    state.seen = now
    _buttons(state, pad, reg, hand)
    dt = max(0.0, float(dt))
    for i in range(3):                            # degrees, dead-banded per report
        p = PLANES.index(plane_of(i, state.w[i]))
        state.ang[p] = _fold(state.ang[p] + AXIS_SIGN[i] * math.radians(float(turn[i])))
    _turn(state, reg, hand)
    _pan(state, motion, reg, dt, pad, hand=hand)


def own_layout(model) -> bool:
    """Has this model's stick and reset its own arrangement with the totem (a Joy-Con's)?"""
    return bool(getattr(model, "totem_layout", False))


def reads_stick(model, reg, role: str) -> bool:
    """Is the totem reading a pad of `model` and `role`, so its stick is off the steering
    job and free for a route? The one question, the device's and the pad window's."""
    return own_layout(model) and drives(state_of(reg), role)


def quiet_stick(model, reg, role: str, steers: bool = True) -> bool:
    """Does a route on this pad's stick let go, because the stick turns the target instead?
    Only where the stick has that job: a pad that doesn't `steer`
    keeps its routes, or the stick would be dead."""
    return own_layout(model) and steers and not drives(state_of(reg), role)


def keep_turn(state: TotemState | None, reg, hand: Any) -> None:
    """The phases back to the totem's angles, after the pad's rows ran: a row that fired
    the target's reset (a Joy-Con's stick click) would otherwise show the shape at no
    rotation for a frame, and the totem would put it back on the next."""
    if state is not None:
        _turn(state, reg, hand)


def skip_of(pad) -> frozenset:
    """The rows held off `pad` while the totem reads it: `SKIP`, less the
    reset for a pad whose layout has its own."""
    return SKIP - {f"pad:{RESET_BUTTON}"} if own_layout(getattr(pad, "model", None)) else SKIP


def _buttons(state: TotemState, pad, reg, hand) -> None:
    named = getattr(pad, "buttons_named", {}) or {}
    for i, b in enumerate(W_BUTTON):
        code = named.get(b)
        if code is not None and pad.pressed(code):
            p = reg.get(f"{GROUP}.w.{AXES[i]}")
            if p is not None:
                hand.move(p, "toggle")
    if own_layout(getattr(pad, "model", None)):
        return                                    # its reset is a row of its layout
    code = named.get(RESET_BUTTON)
    if (code is not None and pad.pressed(code)) or pad.hat_pressed(HAT_DOWN):
        p = reg.get(f"{GROUP}.reset")
        if p is not None:
            hand.move(p, "fire")


def _pan(state: TotemState, motion, reg, dt: float, pad=None, *, hand: Any) -> None:
    """The tilt against the reference onto the target's position (its pose's
    x and y, `world.pose_ids`), as a relative move
    of what the totem added last frame: x right for the right side down,
    up (position.y −) for the far end up. Off, while a poi owns the pan (poi.py),
    or for a pad whose sensors move no position (`poi.no_position`, a
    Joy-Con), what it added is taken back."""
    want = [0.0, 0.0]
    if state.pan and not poi.owns_pan(reg) and not poi.no_position(pad):
        roll, pitch = math.radians(motion.roll), math.radians(motion.pitch)
        if state.ref is None:
            state.ref = (roll, pitch)
        dr = _fold(roll - state.ref[0])
        dp = _fold(pitch - state.ref[1])
        want = [max(-PAN_MAX, min(PAN_MAX, PAN_PER_RAD * dr)),
                max(-PAN_MAX, min(PAN_MAX, -PAN_PER_RAD * dp))]
        k = _ease(dt, PAN_SMOOTH_S)
        want = [o + (t - o) * k for o, t in zip(state.pan_out, want, strict=True)]
    # pan_out is what the nudges applied — at the pan's stop less than
    # asked — so giving it back returns the pan exactly where it was
    out = list(state.pan_out)
    ids = pose_ids(state.target) or {}
    for j, axis in enumerate("xy"):
        d = want[j] - out[j]
        pid = ids.get(axis)
        p = reg.get(pid) if pid is not None else None
        if d and p is not None:
            was = float(p.base)
            hand.nudge((p, d))
            out[j] += float(p.base) - was
    state.pan_out = out


def configured_on(cfg) -> bool:
    """``"on": true`` in the store's `totem` namespace? (config.load keeps only a
    table and reports a scalar `totem` in cfg["error"].)"""
    section = cfg.get("totem")
    return isinstance(section, dict) and section.get("on") is True
