"""The LFOs — performers that own a parameter, and are themselves ownable.

An LFO is a source like a hand or an audio lane: `LFOs.step` runs once a
frame and `publish` hands the outputs to the router as ``lfo:<i>``.
Every knob on an LFO — shape, rate, sync,
depth, phase — is a registry param, modulatable and persistent, which is
what makes them chainable: a hand can own LFO 1's depth while LFO 1 owns
brightness, and a loadable patch carries the whole arrangement. Layering is a
property of the graph, never two performers on one knob.

Per LFO:

  shape   sine · tri · saw · square · random — random is sample-and-hold,
          one value per cycle, drawn when the cycle count changes
  sync    Hz, or a division: 4 bars · 2 bars · 1 bar (BARS, in the
          clock's meter: a bar of 3/4 is three beats) · 1/2 · 1/4 · 1/8 ·
          1/16 (DIVISIONS, in cycles per beat, the beat a quarter)
  rate    Hz, used only in Hz mode; the phase integrates rate · dt
  depth   0–1; the output is ``u = 0.5 + 0.5 · depth · wave`` with the
          wave in [−1, 1], so an LFO *rests* at 0.5 (REST) — the rest a
          push row is centred on — and depth 0 is silence
  phase   0–1, an offset added on top of the cycle in either mode
  reset   a trigger: this one LFO's cycle restarts now, in either mode —
          a per-LFO gesture hook

In a division the cycle count is the clock's beat scaled to the
division, ``clock.beat(t) · ratio + shift`` (+ phase; tempo.py), so
bar-long waves land on the downbeat and the **global
trigger** — ``lfo.trigger``, the one button pressed after tapping a tempo
— re-aligns all of them at once: it sets the clock's downbeat to now and
every synced LFO reads its own phase offset that same frame. Free-running
Hz LFOs are untouched by it. A per-LFO `reset` in a division keeps its
own offset from the clock (`shift`), so one LFO can be restarted without
moving the clock or the others; the global trigger clears those offsets.

Frame order: the LFOs step **inside** `Router.modulate`, one
at a time in the modulation patch's order (`LFOs.begin`, then
`LFOs.step_one` per LFO node): an LFO is a source with inputs, its knob
params land before it steps, so an LFO that owns another LFO's depth moves
that LFO's output **the same frame**. An LFO with no cable
still steps and publishes. `LFOs.step` — begin, then every LFO in index
order — is the whole bank at once, for a caller without a router.
`publish` also hands the router the rest (0.5) a push row from an LFO is
centred on (`Router.rests`).

**Exactly phase 0, on every path.** A key fires the trigger before the
frame's step, so the step reads the new downbeat at once. The panel's
chip and a performer-fired trigger (`Registry.apply`) run *after* it, and
a downbeat placed then would be read a frame late at phase ≈ dt · bpm /
60 · ratio. So a trigger or a per-LFO reset that arrives at the time the
bank was last stepped is **held** and applied at the start of the next
step, at that step's own time: the first frame the LFOs see it, they
read phase 0 (+ their own `phase`). One frame of latency on those two
paths, no partial phase on any.

**A switch to Hz carries the phase.** Leaving a division for Hz continues
from where the wave is — the accumulator takes the current phase rather
than resuming from a stale one — and a random LFO keeps its held value.
Switching *to* a division is not carried: a division lands on the clock's
beat, whether a knob or a loadable patch set it, so a bar-long wave is on the bar
the moment it is chosen.

Addresses: the router's source addresses are 0-based (``lfo:0`` is
"LFO 1") while the param ids are 1-based (``lfo.1.depth``).

**The trigger is the clock's control.** The panel draws ``lfo.trigger``
beside tap and nudge (`ui_tempo`) and GRAPH on the tempo node
(``group:tempo``). Each deck registers its own, whose press also restarts
that deck's synced LFOs; a patch with no LFOs still has it.

**N of them**: the bank is a `modbank.Bank` — none in a new patch
(`FRESH`), four in a file without ``"lfos"`` (`N`, `DEFAULT`), up to 16,
each added or removed by its stable id. Ids
never compact: with LFO 2 removed, LFO 3 is still ``lfo:2`` and
``lfo.3.*``, so every route and loadable patch keeps its meaning, and
LFO 2's lane reads NaN (dormant). The membership is the loadable patch's
``"lfos"`` key and part of undo; `declare` is this kind's half of
`Bank.bind`.

Nothing here imports from the host but the leaves `modbank` and `modspec`: the clock,
the registry and the router are duck-typed arguments, the boundary rule
hands/ has (tests/modulators/test_boundary.py).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import ClassVar

from .modbank import MAX, Bank
from .modspec import (
    CLOCK_DIVISIONS,
    CLOCK_MODES,
    CLOCK_TEMPO,
    LFO_GROUP,
    LFO_REST,
    LFO_SYNCS,
)
from .writes import Observed, cell

SHAPES = ["sine", "tri", "saw", "square", "random"]
SYNCS = LFO_SYNCS
# a note division's cycles per beat, the tapped beat counted as a quarter
DIVISIONS = {"1/2": 1 / 2, "1/4": 1.0, "1/8": 2.0, "1/16": 4.0}
# a bar division's bars per cycle: its cycles per beat are 1 / (bars · the
# clock's beats to the bar), so a bar-long wave spans the bar in any meter
BARS = {"4 bars": 4, "2 bars": 2, "1 bar": 1}
BEATS_PER_BAR = 4     # a clock that names no meter (a test's) is in 4/4
RATE_LO, RATE_HI = 0.01, 20.0
N = 4                 # the default bank: LFO 1–4 (a file without "lfos")
REST = LFO_REST
GROUP = LFO_GROUP
RANDOM = SHAPES.index("random")
# the knobs that feed an LFO's node in the modulation patch, in the order
# `declare` makes them (modgraph.LFO_KNOBS, which the router reads)
KNOBS = ("shape", "rate", "sync", "depth", "phase", "reset")


def wave(shape: int, x: float) -> float:
    """The shape's value at phase x ∈ [0, 1), in [−1, 1]. Random is not
    here — it is a held value, not a function of the phase."""
    if shape == 0:
        return math.sin(2 * math.pi * x)
    if shape == 1:
        return 1.0 - 4.0 * abs(x - 0.5)
    if shape == 2:
        return 2.0 * x - 1.0
    if shape == 3:
        return 1.0 if x < 0.5 else -1.0
    return 0.0


def cycles_per_beat(division: str, clock=None) -> float:
    """The cycles a beat of `division` (a key of `BARS` or `DIVISIONS`), a bar
    one in `clock`'s meter."""
    if division in BARS:
        return 1.0 / (BARS[division] * getattr(clock, "beats_per_bar", BEATS_PER_BAR))
    return DIVISIONS[division]


def synced_cycles(mode: int, division: int, lfo_id: int, tempo,
                  lfos) -> tuple[float, tuple] | None:
    """The cycles gone on the source a node's clock is synced to, and what names
    that source: another key means it was newly chosen, restarted or
    triggered. None where there is no such source (an LFO removed)."""
    if mode == CLOCK_TEMPO:
        words = CLOCK_DIVISIONS[division]
        return (tempo.beat() * cycles_per_beat(words, tempo),
                (mode, words, tempo.epoch, tempo.beats_per_bar))
    lf = lfos.voice(lfo_id) if lfos is not None else None
    if lf is None:
        return None
    return lf.cycles, (mode, lfo_id, tempo.epoch, lf.sync, lf.restarts)


def cycles_gone(lock: tuple | None, mode: int, division: int, lfo_id: int,
                sources: tuple) -> tuple[float, tuple | None]:
    """The cycles a synced node's source (`sources`: the tempo clock and the
    LFO bank) went since `lock` was read, and the lock to keep for the next
    read. 0 on a source newly chosen, restarted or triggered, and where there
    is none."""
    got = synced_cycles(mode, division, lfo_id, *sources)
    if got is None:
        return 0.0, None
    cycles, key = got
    gone = cycles - lock[1] if lock is not None and lock[0] == key else 0.0
    return gone, (key, cycles)


def declare_clock(reg, pre: str, label: str, bind, group: str) -> None:
    """The params every synced node clock has, ``<pre>.clock`` / ``.division`` /
    ``.lfo``; `bind(key)` gives a key's (get, set). The last two are kept as
    ints, whatever a knob or a route writes."""
    def whole(key):
        get, put = bind(key)
        return get, lambda v: put(round(v))
    reg.enum(f"{pre}.clock", f"{label} clock", *bind("clock"), CLOCK_MODES, group=group,
             tip="What moves it: free runs at its speed; tempo takes one cycle per "
                 "division of the tempo; lfo one cycle per cycle of an LFO.")
    reg.continuous(f"{pre}.division", f"{label} division", *whole("division"),
                   lo=0, hi=len(CLOCK_DIVISIONS) - 1, integer=True,
                   fmt=lambda x: CLOCK_DIVISIONS[int(x)], group=group, widget="knob",
                   tip="How long one cycle takes while the clock is on tempo: longer to "
                       "the left, shorter to the right.")
    reg.continuous(f"{pre}.lfo", f"{label} lfo", *whole("lfo"), lo=1, hi=MAX, integer=True,
                   fmt=lambda x: f"LFO {int(x)}", group=group, modulatable=False,
                   tip="The LFO whose cycle it follows while its clock is on lfo. A "
                       "removed LFO holds it still.")


@dataclass
class LFO(Observed):
    """One oscillator: its settings (the params) and its running state."""

    shape: int = 0
    rate: float = 1.0
    sync: int = 0            # index into SYNCS; 0 is Hz
    depth: float = 0.5
    phase: float = 0.0
    # runtime, never saved
    acc: float = field(default=0.0, repr=False)     # Hz: the integrated cycles
    shift: float = field(default=0.0, repr=False)   # division: this LFO's offset (reset)
    hold: float = field(default=0.0, repr=False)    # random: the held value
    cycle: int | None = field(default=None, repr=False)  # the cycle `hold` was drawn in
    x: float = field(default=0.0, repr=False)       # this frame's phase
    cycles: float = field(default=0.0, repr=False)  # cycles gone, `x` its fraction
    out: float = field(default=REST, repr=False)    # this frame's u
    last_sync: int | None = field(default=None, repr=False)  # the mode last stepped in
    last_ratio: float | None = field(default=None, repr=False)  # the cycles per beat last stepped at
    pending: bool = field(default=False, repr=False)  # a reset held for the next step
    restarts: int = field(default=0, repr=False)    # how often `restart` has run
    fresh: bool = field(default=False, repr=False)    # restarted: the next step begins the cycle
    at: float | None = field(default=None, repr=False)  # the t this LFO last stepped at

    @property
    def synced(self) -> bool:
        return self.sync > 0

    def ratio(self, clock=None) -> float:
        """Cycles per beat in a division, a bar one in `clock`'s meter; 0 in Hz mode."""
        return cycles_per_beat(SYNCS[self.sync], clock) if self.synced else 0.0

    def wave_at(self, x: float) -> float:
        return self.hold if self.shape == RANDOM else wave(self.shape, x)

    def step(self, dt: float, t: float, clock, rng: random.Random) -> float:
        carried = False
        if self.pending:                  # a reset held since the last step: now
            self.pending = False
            self.restart(clock, t)
        elif self.last_sync is not None and self.sync != self.last_sync:
            if self.fresh:
                # a reset this frame wins over the carry: restart again in
                # the new mode, so it still reads phase 0
                self.restart(clock, t)
            elif not self.synced:
                # a division → Hz: the accumulator takes the wave's position
                # so nothing jumps
                self.acc = self.x - self.phase
                carried = True
            else:
                # into a division: on the clock's beat, whether a knob or a
                # loadable patch set it — an earlier per-LFO reset's offset belonged
                # to the old ratio and goes
                self.shift = 0.0
        ratio = self.ratio(clock)
        if (self.synced and not self.fresh and self.sync == self.last_sync
                and self.last_ratio is not None and ratio != self.last_ratio):
            self.shift = 0.0              # a new meter: the offset was in the old bar's units
        self.last_sync, self.last_ratio = self.sync, ratio
        if self.fresh:                    # the cycle begins at this step, not dt into it
            self.fresh, dt = False, 0.0
        if self.synced:
            cycles = clock.beat(t) * ratio + self.shift
        else:
            self.acc += self.rate * dt
            cycles = self.acc
        cycles += self.phase
        self.cycles = cycles
        self.x = cycles % 1.0
        if self.shape == RANDOM:
            k = math.floor(cycles)
            if carried:
                self.cycle = k            # the held value survives the switch
            if k != self.cycle:           # once per cycle: a new value, held
                self.cycle, self.hold = k, rng.uniform(-1.0, 1.0)
        self.out = REST + 0.5 * self.depth * self.wave_at(self.x)
        return self.out

    def restart(self, clock=None, t: float | None = None) -> None:
        """The cycle begins now (its `phase` offset stays on top): the next
        step reads phase 0 exactly, whether it comes before or after this."""
        if self.synced:
            self.shift = 0.0 if clock is None else -clock.beat(t) * self.ratio(clock)
        else:
            self.acc = 0.0
        self.fresh = True
        self.cycle = None                 # random: a fresh draw
        self.restarts += 1


class LFOs(Bank):
    """The bank (modbank.Bank): stepped once a frame, published as the ``lfo`` source."""

    SCHEME, LABEL, KEY = GROUP, "LFO", "lfos"
    DEFAULT = tuple(range(1, N + 1))   # a file without "lfos": LFO 1–4
    FRESH = ()                         # a new patch: none, each added as a node
    REST = REST
    KNOBS = KNOBS
    SHARED: ClassVar[dict[str, str]] = {f"{GROUP}.trigger": "trigger"}

    # class-level so an instance built before this attribute existed still has it
    pending = False                    # a global trigger held for the next step

    def __init__(self, n: int = N, seed: int | None = None):
        self.rng = random.Random(seed)
        super().__init__(range(1, n + 1))

    def make(self) -> LFO:
        return LFO()

    @property
    def lfos(self) -> list[LFO]:
        """The LFOs in id order (a gap skipped)."""
        return self.voices

    def step_voice(self, lf: LFO, dt: float, t: float, clock) -> float:
        return lf.step(dt, t, clock, self.rng)

    def begin(self, t: float, clock) -> None:
        """The frame's start for the bank, before any LFO steps: a global
        trigger held since the last step lands now, at this t; `outputs`
        becomes this frame's list (last frame's values until each LFO steps)."""
        if self.pending:
            self.pending = False
            self._trigger(clock, t)
        super().begin(t, clock)

    def reset(self, i: int, clock=None, t: float | None = None) -> None:
        """The LFO on lane `i` restarts now, in either mode; the clock and
        the rest stay. Late — held for its next step — only if *this* LFO
        has stepped at this frame's t: a reset landed by the pass before
        its LFO's node reads phase 0 that same step."""
        if t is None:
            t = getattr(clock, "t", None)
        if self.late_one(i, clock, t):
            self[i].pending = True
        else:
            self[i].restart(clock, t)

    def trigger(self, clock=None, t: float | None = None) -> None:
        """The global trigger: the downbeat is now and every synced LFO
        restarts together. Free-running (Hz) ones are untouched. Fired
        after this frame's step, it is held for the next one. With no LFO the
        bank's `begin` marks the step: the sequencer has read the clock by then."""
        if t is None:
            t = getattr(clock, "t", None)
        begun = t is not None and t == getattr(self, "begun_at", None)
        if self.late(clock, t) or (not self.voices and begun):
            self.pending = True
        else:
            self._trigger(clock, t)

    def _trigger(self, clock, t: float | None) -> None:
        if clock is not None:
            clock.trigger(t)
        for lf in self.voices:
            if lf.synced:
                lf.shift = 0.0
                lf.cycle = None
                lf.pending = False        # the global trigger supersedes a held reset


def register(reg, lfos: LFOs, clock) -> None:
    """Every LFO knob as a param in the ``lfo`` group, plus the global
    trigger. All of them modulatable and persistent: a performer can own
    an LFO's depth, and a loadable patch carries the arrangement. The bank is
    bound to `reg` (modbank.Bank.bind), so an LFO added later declares its
    knobs the same way and one removed drops them."""
    if f"{GROUP}.trigger" in reg:
        return
    # DEBT: lfo-trigger-id
    reg.trigger(f"{GROUP}.trigger", "Trigger", lambda: lfos.trigger(clock), group=GROUP,
                lit=clock.on_beat,
                tip="The downbeat is now: every synced LFO and the sequencer's grid "
                    "restart together, on this press (⇧B, the APC's METRONOME — its LED "
                    "blinks on the beat). Free-running Hz LFOs are untouched.")
    lfos.bind(reg, lambda reg, n, lf: declare(reg, lfos, clock, n, lf))


def declare(reg, lfos: LFOs, clock, n: int, lf: LFO) -> None:
    """LFO `n`'s knobs, ``lfo.<n>.*`` — the bank's `declare` for this kind."""
    hz = lambda v: f"{v:.2f} Hz" if v < 10 else f"{v:.1f} Hz"
    p, name = f"{GROUP}.{n}", f"LFO {n}"
    reg.enum(f"{p}.shape", f"{name} shape", *cell(lf, "shape", int), SHAPES, group=GROUP,
             tip="The wave. Random is sample-and-hold: one value per cycle.")
    reg.continuous(f"{p}.rate", f"{name} rate", *cell(lf, "rate", float),
                   lo=RATE_LO, hi=RATE_HI, log=True, fmt=hz, group=GROUP, widget="knob",
                   tip="Cycles per second while Sync is Hz; a division ignores it.")
    reg.enum(f"{p}.sync", f"{name} sync", *cell(lf, "sync", int), SYNCS, group=GROUP,
             tip="Free-running at the rate, or locked to the clock: a division "
                 "lands on the downbeat and follows the global trigger.")
    reg.continuous(f"{p}.depth", f"{name} depth", *cell(lf, "depth", float),
                   lo=0.0, hi=1.0, fmt=lambda v: f"depth {v:.2f}", group=GROUP,
                   widget="knob",
                   tip="How far the output swings about its rest of 0.5; 0 is still.")
    reg.continuous(f"{p}.phase", f"{name} phase", *cell(lf, "phase", float),
                   lo=0.0, hi=1.0, wrap=True, fmt=lambda v: f"phase {v:.2f}",
                   group=GROUP, widget="knob",
                   tip="An offset into the cycle, on top of the clock or the "
                       "free-running phase.")
    reg.trigger(f"{p}.reset", f"{name} reset", lambda n=n: lfos.reset(n - 1, clock),
                group=GROUP,
                tip="This LFO's cycle restarts now, in either mode — the clock and "
                    "the other LFOs stay where they are.")
