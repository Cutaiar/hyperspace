"""The step sequencer — five lanes of up to sixteen steps, read straight off the clock.

A sequencer is a source like the LFOs: `Sequencer.step` runs
once a frame, fires each lane's envelope on the steps it crosses, and
`publish` hands the router five trigger-kind lanes, ``seq:<i>``, that
pulse on the frame a lane fires, so a lane can drive a strobe as well as its
envelope. (``preset.next`` is not a target: `routing.meta_refusal`, as no loadable patch's row loads.) Every step is a registry param —
``seq.<l>.<s>``, a toggle — so the APC40's clip grid is a plain
toggle row with LED feedback, and Learn, undo, the loadable patch and "a
performer owns a step" all come with it. The model stores a
step as a float, 0 off and > 0 its velocity, so the toggle can become a
velocity later without a new file format.

Per sequencer (all global):

  span    1/2 bar · 1 bar · 2 bars · 4 bars of the clock's meter. It sets
          a step's note value — a 16th, an 8th, a quarter or a half
          (`PER_QUARTER`) — and the span holds as many steps as fit
          (`columns`): in 4/4 eight at every span, at 1 bar six in 3/4,
          ten in 5/4, seven in 7/8, twelve in 12/8. ``steps_per_beat =
          PER_QUARTER · 4 / v``, v the beat's note value, since a beat of
          an /8 meter is an eighth. A clock that names no meter is in 4/4
  length  1–16: the pattern wraps after this many steps, and never later
          than the span's last (`pattern`): a length past the span plays
          the whole span, and comes back when a meter or a span has room
  swing   0–0.5 of a step: how late every odd step of the span lands
  gate    0.05–1 of a step: how long a fired gate-mode envelope holds
          before it releases (`gate_seconds`; a one-shot ignores it)
  run     the transport; meta controller state, never in a loadable patch

Per lane: the sixteen steps, `mute`, and `env`, the envelope it fires —
lane l fires envelope l by default.

**The position is the clock's, never integrated.** ``s(t) = (clock.beat(t)
+ shift) · steps_per_beat``, so the grid cannot drift from the synced
LFOs, a `set_bpm` (which keeps the beat continuous) needs nothing, and a
frame's length does not matter. Each frame fires every step k in
(k_last, K], in order, where K is the last boundary s has reached — odd
boundaries sit `swing` late — and each fire carries ``at = t_k``, the
clock time of that boundary found by inverting tempo.py's ``beat``, so an
envelope fired from a step that fell between two frames renders exactly.
Three things are not crossings and fire nothing extra:

  * **A stall.** More than a page of eight steps in one call (`STALL`,
    whatever `length` is, so a slow frame on a short pattern keeps its
    steps) — a two-second hitch, a laptop lid — fires only the current
    step: one hit late is a glitch, a burst of sixteen is a drum roll nobody played.
  * **A step backwards** — a backward nudge, a swing turned up past s.
    `k_last` stays where it is, so the steps already fired do not fire
    again on the way back up. A jump back of more than a whole pattern
    (STEPS) is a re-anchored clock, not a nudge, and starts afresh.
  * **A span change** rescales s, so it re-anchors and starts at the
    next boundary.

**Re-align.** `Clock.trigger` — the global ``lfo.trigger`` — bumps
`clock.epoch`; a new epoch fires step 0 that call, at the trigger time,
so the button that puts the LFOs on the one puts the grid there too, and
clears the sequencer's own offset. ``seq.trigger`` is the per-LFO
`reset`'s counterpart: the sequencer alone restarts at step 0, keeping an
offset (`shift`, in beats) from the clock, which stays where it is. It is
held to the next `step` and lands at that step's t, whichever path fired
it — a key before the step or the panel after it — so step 0's time is
always a frame's own. Pressed while stopped it stays held until `run`
goes on, and step 0 lands on that frame.

**Transport.** `run` gates firing only. While it is off nothing fires and
`pulses` stay 0, but `k_last` keeps following the clock, so turning it
on starts at the first boundary after the last stepped frame — never a
catch-up — and the grid is where the clock says. `playhead` is None while
stopped (the clip-stop row goes dark rather than marching over a silent
pattern); `seq.step` reads 0 then, else the 1-based step. The call that
sees `run` go off sets `stopped` (one frame) and calls the optional
``release(lane, env, at)`` for every lane, so a gate the pattern opened
can close; what releasing means is the host's (`envs.release`).

Callbacks, both 0-based in the lane like the router's addresses
(``seq:0`` is lane 1, the param ids are 1-based ``seq.1.3``):

  fire(lane, env, at, velocity)    a step on an unmuted lane (the host
                                   adds ``gate=gate_seconds(clock)``)
  release(lane, env, at)           `run` went off

Class-level defaults for the runtime state, so a hot-reloaded instance
keeps its `k_last` and one from before an attribute existed still steps.
Nothing here imports from the host but the leaves `writes` and `modspec`: the
clock, the registry and the router are duck-typed arguments (tests/modulators/test_boundary.py, the boundary
rule of lfo.py).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import writes
from .modspec import SEQ_GROUP

LANES = 5
STEPS = 16                   # a lane's cells: twelve hold a bar of 12/8 in eighths
SPANS = ["1/2 bar", "1 bar", "2 bars", "4 bars"]
BARS = {"1/2 bar": 0.5, "1 bar": 1.0, "2 bars": 2.0, "4 bars": 4.0}
# a step's note value at each span, as steps to a quarter: 16ths, 8ths, quarters, halves
PER_QUARTER = {"1/2 bar": 4.0, "1 bar": 2.0, "2 bars": 1.0, "4 bars": 0.5}
BEATS_PER_BAR = 4            # a clock that names no meter (a test's) is in 4/4
BEAT_VALUE = 4               # …of quarters
SWING_HI = 0.5
GATE_LO, GATE_HI, GATE = 0.05, 1.0, 0.5   # a fired note's gate, in steps
# the highest envelope id a lane may name: modbank.MAX_ID, copied (a leaf
# imports nothing from the host). Not the bank's cap of 16 voices — ids
# never compact, so a bank of 16 can hold env 17 and up (a lane on an id
# the bank lacks fires nothing)
ENV_HI = 64
REST = 0.0                   # a trigger lane rests low: a pulse is its rising edge
STALL = 8                    # more steps than this in one call is a stall, not a slow frame
HAIR = 1e-6          # steps; the float error a trigger's position may carry
REALIGN = STEPS              # a jump back further than this is a re-anchor, not a nudge
GROUP = SEQ_GROUP


def _clamp(x, a, b):
    # tapers.clamp again — the price of importing nothing from the host
    return a if x < a else min(x, b)


@dataclass
class Lane(writes.Observed):
    """One row of the grid: its steps (0 off, > 0 a velocity), mute, and
    the envelope it fires. Whatever list `steps` is set to is copied into one
    that says when an item of it is written (writes.py)."""

    steps: list[float] = field(default_factory=lambda: [0.0] * STEPS)
    mute: bool = False
    env: int = 1

    def __setattr__(self, name, value):
        if name == "steps" and not isinstance(value, writes.ObservedList):
            value = writes.ObservedList(value)
        super().__setattr__(name, value)


class Sequencer(writes.Observed):
    """Five lanes × up to sixteen steps over a span, stepped off the tempo clock."""

    LANES = LANES
    STEPS = STEPS

    # runtime, never saved; class-level so a hot-reloaded instance keeps
    # what it has and one from before an attribute existed gets a default
    k_last: int | None = None       # the last step boundary crossed (absolute, off the clock)
    epoch_seen: int | None = None   # the clock epoch last seen
    jumps_seen: int = 0             # the clock's `jumps` last seen
    playhead: int | None = None     # 0..length-1 while running, else None
    pulses: tuple | list = (0.0,) * LANES   # per lane: the velocity fired this call
    shift: float = 0.0              # beats: seq.trigger's offset from the clock
    pending: bool = False           # a seq.trigger held for the next step
    last_spb: float | None = None   # the span last stepped in
    last_cycle: int | None = None   # its steps, which place the swing
    t_last: float | None = None     # the time of the last call
    was_running: bool = False
    stopped: bool = False           # this call saw `run` go off

    def __init__(self):
        self.lanes = [Lane(env=i + 1) for i in range(LANES)]
        self.span = SPANS.index("1 bar")
        self.length = STEPS          # the whole span, whatever it holds
        self.swing = 0.0
        self.gate = GATE
        self.run = False

    def steps_per_beat(self, clock=None) -> float:
        """The span's step to `clock`'s beat: in 4/4, 4 (16ths) at 1/2 bar …
        0.5 (halves) at 4 bars; in an /8 meter half that, a beat being an eighth."""
        v = getattr(clock, "beat_value", BEAT_VALUE)
        return PER_QUARTER[SPANS[self.span]] * 4.0 / v

    def columns(self, clock=None) -> int:
        """The steps the span holds in `clock`'s meter: 8 in 4/4, 6 at 1 bar of 3/4."""
        n = getattr(clock, "beats_per_bar", BEATS_PER_BAR)
        cells = round(BARS[SPANS[self.span]] * n * self.steps_per_beat(clock))
        return int(_clamp(cells, 1, STEPS))

    def pattern(self, clock=None) -> int:
        """The steps that play: `length`, never past the span's last."""
        return min(int(_clamp(self.length, 1, STEPS)), self.columns(clock))

    def gate_seconds(self, clock) -> float:
        """How long a step's fire holds a gate-mode envelope open: `gate`
        of one (unswung) step at the clock's bpm and this span —
        ``gate · 60 / (bpm · steps_per_beat)``, so a tempo change or a new
        span changes the next note's gate."""
        g = float(_clamp(getattr(self, "gate", GATE), GATE_LO, GATE_HI))
        return g * 60.0 / (clock.bpm * self.steps_per_beat(clock))

    @property
    def labels(self) -> list[str]:
        return [f"Seq {i + 1}" for i in range(LANES)]

    # ---- the grid in step units ----

    @staticmethod
    def offbeat(k: int, cycle: int = STEPS) -> bool:
        """Whether step k swings: an odd step of its span's cycle of
        `cycle` steps, so the cycle's first step is on time even when the
        cycle is odd (seven steps of 7/8)."""
        return (k % cycle) % 2 == 1

    def boundary(self, k: int, cycle: int = STEPS) -> float:
        """Where step k starts, in steps: an offbeat sits `swing` late."""
        return k + (self.swing if self.offbeat(k, cycle) else 0.0)

    def reached(self, s: float, cycle: int = STEPS) -> int:
        """The last step whose boundary s has reached."""
        f = math.floor(s)
        if self.offbeat(f, cycle) and s < f + self.swing:
            return f - 1
        return f

    def time_of(self, k: int, clock) -> float:
        """t_k: the clock time step k's boundary falls on — tempo.py's
        ``beat(t) = (t − t0) · bpm / 60 + nudge`` inverted."""
        beat = self.boundary(k, self.columns(clock)) / self.steps_per_beat(clock) - self.shift
        return clock.t0 + (beat - clock.nudge) * 60.0 / clock.bpm

    # ---- the frame ----

    def restart(self) -> None:
        """``seq.trigger``: step 0 now, the clock untouched — held to the
        next running `step`, which fires it at its own t."""
        self.pending = True

    def step(self, t: float, clock, fire, release=None) -> list[float]:
        """One frame at time t: fire every step crossed since the last call
        (see the module docstring), set `playhead` and `pulses`, and return
        `pulses`."""
        spb = self.steps_per_beat(clock)
        length = self.pattern(clock)
        restart = False
        epoch = getattr(clock, "epoch", 0)
        if self.epoch_seen is not None and epoch != self.epoch_seen:
            self.shift = 0.0             # the global trigger re-aligns the grid to the clock
            restart = True
        self.epoch_seen = epoch
        jumps = getattr(clock, "jumps", 0)
        jumped, self.jumps_seen = jumps != self.jumps_seen, jumps
        running = bool(self.run)
        # after the epoch: a held restart is the later word. While stopped
        # it stays held — a restart then play puts step 0 on the frame that
        # starts the transport, not a pattern later
        if self.pending and running:
            self.pending = False
            self.shift = -clock.beat(t)
            restart = True
        s = (clock.beat(t) + self.shift) * spb
        cycle = self.columns(clock)
        k = self.reached(s, cycle)
        landed = False               # a hit for a step the clock was put inside, not one it crossed
        if restart:
            # step 0's boundary is the trigger's time, and it fires this call
            # even when the float puts s a hair under 0 (the nudge folded in)
            if s > -HAIR:            # short of 0 by more: the clock is before the downbeat
                k = max(k, 0)        # off 0, the step it is on fires alone
            self.k_last, landed = k - 1, k != 0
        elif jumped and self.k_last is not None:
            k = self.reached(s + HAIR, cycle)   # a loop's start, a hair short of it
            self.k_last, landed = k - 1, True   # the step it landed on fires, and no other
        elif self.k_last is None or spb != self.last_spb:
            # first call, or a new span: start at the next boundary — one
            # exactly now counts, so a fresh clock at beat 0 fires step 0
            self.k_last = k - 1 if s == self.boundary(k, cycle) else k
        # a new meter at the same rate moves only the swung boundaries: the
        # steps keep their numbers, and one it moves before the last call
        # has passed unheard
        regrid = not restart and self.last_cycle is not None and cycle != self.last_cycle
        t_prev = self.t_last if regrid else None
        self.last_spb, self.last_cycle = spb, cycle

        self.stopped = self.was_running and not running
        self.was_running = running
        pulses = [0.0] * LANES
        if k < self.k_last:
            if self.k_last - k > REALIGN:
                self.k_last = k          # a re-anchored clock: start afresh
            # else a nudge back: hold k_last, so nothing fires twice
        else:
            crossed = range(self.k_last + 1, k + 1)
            # a stall — more than a whole page of eight crossed in one call,
            # whatever the length, so a slow frame on a 1- or 2-step
            # pattern keeps its steps — fires the current step, no burst
            if len(crossed) > STALL:
                crossed = range(k, k + 1)
            if running:
                for j in crossed:
                    # a step landed inside has no boundary that was ever played
                    at = t if landed else self.time_of(j, clock)
                    if t_prev is not None and at < t_prev:
                        continue
                    i_step = j % length
                    for i, lane in enumerate(self.lanes):
                        v = lane.steps[i_step]
                        if v > 0.0 and not lane.mute:
                            fire(i, lane.env, at, v)
                            pulses[i] = max(pulses[i], v)
            self.k_last = k
        self.t_last = t
        self.pulses = pulses
        self.playhead = (max(k, 0) % length) if running else None
        if self.stopped and release is not None:
            for i, lane in enumerate(self.lanes):
                release(i, lane.env, t)
        return pulses

    def publish(self, router) -> None:
        """This frame's pulses to the router as the ``seq`` source: trigger
        lanes resting at 0, so a pulse is the rising edge a trigger param
        fires on."""
        router.feed(GROUP, list(self.pulses))
        router.labels[GROUP] = self.labels
        router.rests[GROUP] = [REST] * LANES
        # a pulse is a hit, not a level: each lane's signal kind is a
        # trigger, as a threshold modifier's output is — on a
        # router that keeps kinds (routing.Router.lane_kinds)
        kinds = getattr(router, "lane_kinds", None)
        if kinds is not None:
            kinds[GROUP] = ["trigger"] * LANES


def register(reg, seq: Sequencer, clock=None) -> None:
    """The grid and its globals as params in the ``seq`` group. The steps,
    mutes, envelope ids, span, length and swing persist — the pattern is
    the loadable patch's; `run` and the read-only playhead do not.
    `clock` says how many steps the span holds (``seq.columns``)."""
    if f"{GROUP}.run" in reg:
        return
    g = GROUP
    for li, lane in enumerate(seq.lanes):
        p, name = f"{g}.{li + 1}", f"Seq lane {li + 1}"
        for si in range(STEPS):
            def put(v, lane=lane, si=si):
                # on keeps a velocity it already has: the toggle is a view
                # of a float, so a later velocity survives a press. Round the
                # list's own mark: `Param.set` marks, a performer's write does not
                if not v:
                    list.__setitem__(lane.steps, si, 0.0)
                elif lane.steps[si] <= 0.0:
                    list.__setitem__(lane.steps, si, 1.0)
            reg.toggle(f"{p}.{si + 1}", f"{name} step {si + 1}",
                       writes.item(lane, "steps", si, lambda x: x > 0.0), put, group=g,
                       tip="This step fires the lane's envelope when the playhead "
                           "reaches it.")
        reg.toggle(f"{p}.mute", f"{name} mute", *writes.cell(lane, "mute", bool), group=g,
                   tip="A muted lane keeps its pattern and fires nothing.")
        # not lane-driven: retargeting a lane mid-gate would strand the
        # envelope it opened
        reg.continuous(f"{p}.env", f"{name} envelope", *writes.cell(lane, "env", lambda v: int(_clamp(round(v), 1, ENV_HI))),
                       lo=1, hi=ENV_HI, integer=True, fmt=lambda v: f"env {int(v)}",
                       group=g, modulatable=False,
                       tip="The envelope this lane's steps fire.")
    reg.enum(f"{g}.span", "Seq span", *writes.cell(seq, "span", lambda v: int(_clamp(int(v), 0, len(SPANS) - 1))), SPANS,
             group=g,
             tip="A step's note value: 1/2 bar is 16ths, 1 bar 8ths, 2 bars quarters, 4 "
                 "bars halves. The span holds as many as fit the meter: eight in 4/4, six "
                 "at 1 bar of 3/4, seven at 1 bar of 7/8.")
    reg.continuous(f"{g}.length", "Seq length", *writes.cell(seq, "length", lambda v: int(_clamp(round(v), 1, STEPS))),
                   lo=1, hi=STEPS, integer=True,
                   fmt=lambda v: f"{min(int(v), seq.columns(clock))} steps", group=g,
                   tip="The pattern wraps after this many steps, and at the span's last "
                       "at the latest.")
    reg.continuous(f"{g}.columns", "Seq columns", lambda: seq.columns(clock), lambda v: None,
                   lo=1, hi=STEPS, integer=True, fmt=lambda v: f"{int(v)} steps a span",
                   group=g, persist=False, modulatable=False,
                   tip="The steps the span holds in the clock's meter, read only.")
    reg.continuous(f"{g}.swing", "Seq swing", *writes.cell(seq, "swing", lambda v: float(_clamp(v, 0.0, SWING_HI))),
                   lo=0.0, hi=SWING_HI, fmt=lambda v: f"swing {v:.2f}", group=g,
                   tip="How late every second step (2, 4, 6…) lands, as a fraction of a step.")
    reg.continuous(f"{g}.gate", "Seq gate", *writes.cell(seq, "gate", lambda v: float(_clamp(v, GATE_LO, GATE_HI))),
                   lo=GATE_LO, hi=GATE_HI, fmt=lambda v: f"gate {v:.2f}", group=g,
                   tip="How long a step holds a gate-mode envelope open, as a fraction "
                       "of a step. One-shot envelopes ignore it.")
    reg.toggle(f"{g}.run", "Seq run", lambda: seq.run,
               lambda v: setattr(seq, "run", bool(v)), group=g, persist=False,
               tip="The transport. Starting waits for the next step; the grid is "
                   "always where the clock is.")
    reg.continuous(f"{g}.step", "Seq step",
                   lambda: 0 if seq.playhead is None else seq.playhead + 1,
                   lambda v: None, lo=0, hi=STEPS, integer=True,
                   fmt=lambda v: "stopped" if int(v) == 0 else f"step {int(v)}",
                   group=g, persist=False, modulatable=False,
                   tip="The playhead, read only: 0 while stopped.")
    reg.trigger(f"{g}.trigger", "Seq restart", seq.restart, group=g,
                lit=lambda: seq.playhead == 0,
                tip="The pattern restarts at step 0 on this press; the clock and the "
                    "LFOs stay where they are. The LFO trigger re-aligns both.")
