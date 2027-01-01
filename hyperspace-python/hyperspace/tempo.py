"""Tempo — one free-running clock, tapped into time.

The performer taps a tempo, presses the trigger on the one, and re-taps
when the track changes — or links the clock to Rekordbox (`link`), and the
DJ's tempo and beat drive it. Hz is the base unit everywhere else (lfo.py);
this module turns BPM and a division into a phase.

Two things a tap must never do decide the shape of `Clock`:

  * **A tap never moves the downbeat.** Tapping sets the BPM; only
    `trigger` — the global LFO trigger, ``lfo.trigger``, the one button
    pressed after tapping — places the downbeat the LFOs read (`t0`).
    A fresh clock's `t0` is its construction time until the first trigger,
    so on a new launch the synced LFOs run unaligned until that press.
    A re-tap mid-set changes the tempo, not the downbeat: a BPM change
    re-anchors `t0` so that ``beat(t)`` is continuous at the instant of
    the change, and every synced LFO keeps its place in the bar and runs
    faster or slower from there.
  * **The burst is its own bookkeeping.** Taps more than `GAP` apart
    start a new burst; the BPM is the mean interval of the burst's last
    `TAPS` (8) taps, measured from the oldest of those — the burst's
    first tap until the burst runs past eight, then the eighth-last — so
    a tempo change registers within a bar of tapping rather than being
    averaged against a minute of the old one. Before and after the first
    trigger alike, a tap never places `t0`.

``beat(t) = (t − t0) · bpm / 60 + nudge``, ``bar(t) = beat mod n`` with
`n` the meter's beats to the bar, ``phase(t, ratio) = (beat · ratio) mod 1``
— `ratio` in cycles per beat, so a sixteenth is 4 and a bar-long wave
is 1/n (lfo.py's DIVISIONS and BARS).

**The meter** (`METERS`, the ``tempo.meter`` param) is beats to the bar
over the beat's note value. A beat is what the performer taps and what the
BPM counts, whatever its value: 6/8 is six taps to the bar, and its BPM
counts eighths. The value says how the bar is felt — `groups`, the
accented beats each group starts on (6/8 is 3+3, 7/8 is 2+2+3) — and
changes no timing. A new meter leaves `beat` and the downbeat alone: the
bar is cut anew from the same beat count, so the trigger is what puts
beat 1 back under the performer. `nudge` shifts the downbeat by a fraction of a beat without
touching the tempo — the APC40's NUDGE buttons step it by a hundredth.
`trigger` places `t0` so that ``beat(now) == 0`` with the current nudge
folded in: the swell lands on the "one" whatever the nudge reads, and a
nudge turned afterwards still moves the grid.

Time is handed in, never taken: `tick(t)` once a frame gives the clock
the loop's own `now`, and every call that takes an optional `t` reads it
by default, so a trigger fired from a key and the LFO step that follows
it in the same frame agree on what "now" is — the frame the trigger
fires, every synced LFO reads exactly phase 0. A trigger that arrives
*after* the frame's step (the panel's chip, a performer's rising edge)
is held by `LFOs` and lands at the start of the next step, at that
step's time, so it too reads exactly phase 0 (lfo.py). Nothing here
imports from the host but the leaf `modspec`: `register` takes the registry as a
duck-typed argument, the way hands/core.py does.

**Linked** (`link`, a `Linked`, a `linkfollow.Follower` or anything with `poll`),
each `tick` takes the session's BPM and the phase of its beat: the BPM
through `set_bpm`, then the downbeat moved by under half a beat so the
clock's beat, nudge aside, lands on the session's. The whole beats are
left alone, so the trigger still says which beat is the one — pressed
while linked, it lands on the session's nearest beat — and the nudge still
shifts the grid, now against the DJ's beat. A tap, a step or a typed BPM
holds for one frame. While the session is silent the clock runs free from
where it left it.

**A DAW's transport** (`daw`, a `Daw`) is followed the same way while no link
is, its bar with it: the DAW says which beat is one, and the trigger lands on
the nearest of the DAW's bars.
"""

from __future__ import annotations

import math
import time
from typing import Protocol

from .modspec import CLOCK_SCHEME, METERS, TEMPO_GROUP

GAP = 2.0                # s between taps that starts a new burst
TAPS = 8                 # the BPM is the mean of the burst's last this many
BPM_LO, BPM_HI = 20.0, 300.0
METER = METERS.index("4/4")
# how a meter is felt, where it is not one group of all its beats: the
# beats each group spans, in order
GROUPS = {"5/4": (3, 2), "6/8": (3, 3), "7/8": (2, 2, 3), "9/8": (3, 3, 3),
          "12/8": (3, 3, 3, 3)}
LIT = 0.15               # the fraction of a beat the beat light stays on
GROUP = TEMPO_GROUP


class Followed(Protocol):
    """What a clock may follow (`linkfollow.Follower`, `Linked`, `Daw`): at
    `t`, a tempo,
    a beat (None: the tempo alone) and, from one that knows where bars start,
    a meter (an index into METERS) after them."""

    def poll(self, t: float) -> tuple | None: ...


def _clamp(x, a, b):
    # tapers.clamp again — the price of importing nothing from the host
    return a if x < a else min(x, b)


class Daw:
    """A DAW's transport as the plugin in it sends it (`hear`), for a clock to
    follow (`poll`).

    A reading is ``{"bpm": quarter notes a minute, "ppq": the playhead in
    quarter notes, "bar": where its bar started, in quarter notes, "meter":
    [beats, value], "playing": bool, "at": seconds on the machine's monotonic
    clock at "ppq"}``. ``bar`` and ``meter`` may be left out. A meter in METERS
    is followed: the clock counts its beat value, from the DAW's bar. One that
    is not, or whose beat value counts past the clock's range, leaves the clock's meter and bar alone, and the beat is followed in
    quarter notes. Stopped, only the tempo and the meter are followed. A
    reading `STALE` seconds old is none."""

    STALE = 2.0      # s a reading is followed for
    SKEW = 5.0       # s past which "at" is taken to be on another clock
    MAX_BPM = 1000.0 # quarter notes a minute, and MAX_PPQ quarter notes: past
    MAX_PPQ = 1e9    # these a reading is nonsense, and its arithmetic unsafe

    def __init__(self, now=time.perf_counter):
        self.now = now
        self.owner = None          # who sent the reading held
        self.got: tuple | None = None

    def hear(self, said, owner=None) -> bool:
        """Keep `said` as `owner`'s reading; False when it is not one."""
        try:
            bpm, ppq = float(said["bpm"]), float(said["ppq"])
            bar = float(said.get("bar", 0.0))
            num, den = (int(x) for x in said.get("meter", (4, 4)))
            at, playing = float(said["at"]), said["playing"] is True
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return False
        if not (math.isfinite(at) and 0.0 < bpm <= self.MAX_BPM
                and abs(ppq) <= self.MAX_PPQ and abs(bar) <= self.MAX_PPQ):
            return False
        heard = self.now()
        if abs(heard - at) > self.SKEW:
            at = heard
        words = f"{num}/{den}"
        meter = METERS.index(words) if words in METERS else None
        if meter is not None and not BPM_LO <= bpm * den / 4.0 <= BPM_HI:
            meter = None
        scale = den / 4.0 if meter is not None else 1.0
        beat = (ppq - bar if meter is not None else ppq) * scale
        self.owner = owner
        self.got = (bpm * scale, beat if playing else None, meter, at, heard)
        return True

    def drop(self, owner) -> None:
        """`owner` has gone, and its reading with it."""
        if owner == self.owner:
            self.got = None

    def poll(self, t: float) -> tuple | None:
        """``(bpm, beat or None, meter or None)`` as of now, or None."""
        if self.got is None:
            return None
        bpm, beat, meter, at, heard = self.got
        now = self.now()
        if now - heard > self.STALE:
            return None
        if beat is not None:
            beat += (now - at) * bpm / 60.0
        return bpm, beat, meter


class Said:
    """The tempo and beat a source says (`hear`): the newest reading of one
    sender.

    A reading is ``{"bpm": beats a minute or null, "beat": the beat or null,
    "at": seconds on the machine's monotonic clock at "beat", "words": the
    source's state for the panel}``. Null ``bpm``: nothing to follow. Null
    ``beat``: the tempo alone. A reading `STALE` seconds old is none."""

    STALE = 1.0      # s a reading is followed for
    SKEW = 5.0       # s past which "at" is taken to be on another clock
    MAX_BPM = 1000.0 # past these a reading is nonsense, and its
    MAX_BEAT = 1e9   # arithmetic unsafe
    WORDS = 80       # characters of "words" kept

    def __init__(self, now=time.perf_counter):
        self.now = now
        self.owner = None          # who sent the reading held
        self.got: tuple | None = None

    def hear(self, said, owner=None) -> bool:
        """Keep `said` as `owner`'s reading; False when it is not one."""
        try:
            bpm, beat = (None if said[k] is None else float(said[k]) for k in ("bpm", "beat"))
            at, words = float(said["at"]), str(said.get("words", ""))[:self.WORDS]
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            return False
        if not (math.isfinite(at) and (bpm is None or 0.0 < bpm <= self.MAX_BPM)
                and (beat is None or abs(beat) <= self.MAX_BEAT)):
            return False
        heard = self.now()
        if abs(heard - at) > self.SKEW:
            at = heard
        self.owner = owner
        self.got = (bpm, beat, words, at, heard)
        return True

    def drop(self, owner=None) -> None:
        """`owner` has gone, and its reading with it (None: whoever's it is)."""
        if owner is None or owner == self.owner:
            self.got = None

    def fresh(self) -> tuple | None:
        """The reading held, unless it is too old."""
        got = self.got
        return None if got is None or self.now() - got[4] > self.STALE else got

    def poll(self, t: float) -> tuple[float, float | None] | None:
        """``(bpm, beat or None)`` as of now, or None."""
        got = self.fresh()
        if got is None or got[0] is None:
            return None
        bpm, beat, _, at, _ = got
        return bpm, None if beat is None else beat + (self.now() - at) * bpm / 60.0


class Linked:
    """A clock's link to a source named `name`: what the source says, once the
    engine hands it over (`said`), and nothing until then."""

    def __init__(self, name: str):
        self.name = name
        self.said: Said | None = None

    def poll(self, t: float) -> tuple[float, float | None] | None:
        return None if self.said is None else self.said.poll(t)

    @property
    def linked(self) -> bool:
        got = None if self.said is None else self.said.fresh()
        return got is not None and got[0] is not None

    def words(self) -> str:
        got = None if self.said is None else self.said.fresh()
        return got[2] if got is not None else f"Reading {self.name}…"

    def close(self) -> None:
        pass


PULSES = ("beat", "bar")             # the clock's lanes, by name
_NAMES = {n: i for i, n in enumerate(PULSES)}   # one map: a router's lane cache is kept by it


def pulse(phase: float) -> float:
    """What a clock lane reads at `phase` (0 on the beat or the bar): 1 there,
    falling to 0 by the next, fast at first."""
    return (1.0 - phase) ** 2


class Clock:
    """Tap tempo, a downbeat, and the phase of any division at any time."""

    # how many triggers this clock has seen: a reader that
    # follows the beat — the step sequencer — compares it with the one it
    # last saw to tell a re-aligned downbeat from a backward nudge, which
    # moves `beat` the same way. Class-level so a clock from before a hot
    # reload has it
    epoch: int = 0
    # how many times a DAW has moved the playhead out from under the clock (a
    # loop, a seek): the step sequencer plays on from where it landed
    jumps: int = 0
    JUMP = 0.2          # beats; a followed bar moving further than this has jumped
    meter: int = METER      # an index into METERS; class-level so a reloaded clock has it
    # what the clock follows: `poll(t)` → (bpm, beat) or None. Class-level
    # so a clock from before a hot reload has it
    link: Followed | None = None
    # the DAW's transport (`Daw`), followed while no `link` is
    daw: Followed | None = None

    def __init__(self, bpm: float = 120.0, now=time.perf_counter):
        self.bpm = float(bpm)
        self.nudge = 0.0
        self.t = now()          # the frame's time; tick() keeps it current
        self.t0 = self.t        # the downbeat the LFOs read (trigger)
        self.taps: list[float] = []   # the current burst

    # ---- time ----

    def tick(self, t: float) -> None:
        """Once a frame: the loop's `now`, the default `t` for everything below,
        and the tempo and beat of the link, or else the DAW, when it follows one."""
        self.t = t
        self._follow_source(t)

    def _follow_source(self, t: float) -> None:
        source = self.link if self.link is not None else self.daw
        if source is not None:
            got = source.poll(t)
            if got is not None:
                bpm, beat, *meter = got
                self.follow(bpm, beat, t, *meter)

    def follow(self, bpm: float, beat: float | None, t: float | None = None,
               meter: int | None = None) -> None:
        """Take `bpm`, and put the clock's beat (nudge aside) on `beat`'s phase
        by the shorter way round. Its whole beats, so the bar, stay; with a
        `meter`, `beat` counts from a bar's start, the meter is taken and the
        bar is put on it too. A `beat` of None leaves the phase alone, as does
        a BPM past the clock's range, which is clamped."""
        t = self._t(t)
        if meter is not None:
            self.set_meter(meter)
        self.set_bpm(bpm, t)
        if self.bpm != bpm or beat is None:
            return
        span = self.beats_per_bar if meter is not None else 1.0
        err = (beat - (self.beat(t) - self.nudge) + span / 2) % span - span / 2
        self.t0 -= err * 60.0 / self.bpm
        if meter is not None and abs(err) > self.JUMP:
            self.jumps += 1

    def _t(self, t: float | None) -> float:
        return self.t if t is None else t

    # ---- tempo ----

    def tap(self, t: float | None = None) -> None:
        """One tap. A gap over GAP starts a burst; two or more taps set the BPM."""
        t = self._t(t)
        if self.taps and t - self.taps[-1] > GAP:
            self.taps = []
        self.taps.append(t)
        recent = self.taps[-TAPS:]               # a tempo change lands within a bar
        if len(recent) >= 2:
            mean = (recent[-1] - recent[0]) / (len(recent) - 1)
            if mean > 0.0:                       # two in one frame is not a tempo
                self.set_bpm(60.0 / mean, t)
        # never t0: set_bpm moved it only enough to keep beat(t) continuous,
        # and the downbeat is the trigger's alone

    def set_bpm(self, bpm: float, t: float | None = None) -> None:
        """A new tempo that keeps ``beat(t)`` where it is: the downbeat is
        moved so nothing running jumps, only its rate changes."""
        t = self._t(t)
        bpm = _clamp(float(bpm), BPM_LO, BPM_HI)
        if bpm == self.bpm:
            return
        self.t0 = t - (t - self.t0) * self.bpm / bpm
        self.bpm = bpm

    def trigger(self, t: float | None = None) -> None:
        """The downbeat is now: ``beat(t) == 0`` exactly, so every synced
        LFO reads phase 0 this frame whatever the nudge. The nudge value is
        untouched — it is folded into where the downbeat is placed, so a
        *later* change of it still shifts the running phase as it should.
        The burst keeps counting. A clock that follows a link or a DAW goes
        straight to the source's nearest beat or bar."""
        t = self._t(t)
        self.t0 = t + self.nudge * 60.0 / self.bpm
        self.epoch += 1
        # in the same call, so nothing reads a beat the source is about to move
        self._follow_source(t)

    # ---- phase ----

    def beat(self, t: float | None = None) -> float:
        return (self._t(t) - self.t0) * self.bpm / 60.0 + self.nudge

    def bar(self, t: float | None = None) -> float:
        """Beats into the bar, 0 ≤ bar < `beats_per_bar`."""
        return self.beat(t) % self.beats_per_bar

    # ---- the meter ----

    @property
    def meter_words(self) -> str:
        return METERS[int(_clamp(self.meter, 0, len(METERS) - 1))]

    @property
    def beats_per_bar(self) -> int:
        return int(self.meter_words.split("/")[0])

    @property
    def beat_value(self) -> int:
        """The beat's note value: 4 for a quarter, 8 for an eighth."""
        return int(self.meter_words.split("/")[1])

    def groups(self) -> tuple[int, ...]:
        """The bar's groups, in beats: (3, 3) for 6/8, (4,) for 4/4."""
        return GROUPS.get(self.meter_words, (self.beats_per_bar,))

    def accents(self) -> tuple[int, ...]:
        """The beats (0-based) that start a group: beat 0 always."""
        out, k = [], 0
        for g in self.groups():
            out.append(k)
            k += g
        return tuple(out)

    def set_meter(self, i: int) -> None:
        """A new meter: the beat count and the downbeat stay, the bar is cut anew."""
        self.meter = int(_clamp(int(i), 0, len(METERS) - 1))

    def phase(self, t: float | None = None, ratio: float = 1.0) -> float:
        """Where a wave of `ratio` cycles per beat is, in [0, 1)."""
        return (self.beat(t) * ratio) % 1.0

    def on_beat(self, t: float | None = None) -> bool:
        """The first LIT of every beat: the beat light and the METRONOME LED."""
        return self.beat(t) % 1.0 < LIT

    def publish(self, sources) -> None:
        """This clock's lanes to the shared sources, once a frame as every
        source's: ``tempo.clock:beat``, a `pulse` a beat, and ``tempo.clock:bar``, one a
        bar. They rest at 0, so a push from one adds nothing between them."""
        sources.labels[CLOCK_SCHEME] = list(PULSES)
        sources.names[CLOCK_SCHEME] = _NAMES
        sources.feed(CLOCK_SCHEME, (pulse(self.phase()), pulse(self.bar() / self.beats_per_bar)))


def register(reg, clock: Clock) -> None:
    """The clock's params in the ``tempo`` group: bpm and the meter persist as
    **meta controller** state (a project's session part — a loadable patch never carries
    or moves a tempo), tap is the key's and the APC's
    button."""
    if f"{GROUP}.bpm" in reg:
        return
    reg.continuous(f"{GROUP}.bpm", "BPM", lambda: clock.bpm,
                   lambda v: clock.set_bpm(float(v)), lo=BPM_LO, hi=BPM_HI,
                   fmt=lambda v: f"{v:.1f} BPM", group=GROUP,
                   tip="The clock's tempo. Tap it (B, the APC's TAP TEMPO) or set it "
                       "here; a change keeps every synced LFO where it is and only "
                       "alters its rate.")
    # the meta controller's, so no lane may drive it, which also keeps a
    # performer from tapping on every transient. The LFO triggers stay
    # ownable (lfo.py).
    reg.trigger(f"{GROUP}.tap", "Tap tempo", clock.tap, group=GROUP,
                tip="Tap on the beat: two or more taps within 2 s of each other set "
                    "the BPM. Tapping never restarts the LFOs — the trigger does.")
    reg.enum(f"{GROUP}.meter", "Meter", lambda: clock.meter, clock.set_meter, list(METERS),
             group=GROUP, modulatable=False,
             tip="Beats to the bar over the beat's value. A tap is one beat whatever "
                 "its value, so 6/8 is six taps to the bar; the value only says how "
                 "the bar is felt (6/8 as 3+3). The bar-long LFO divisions and the "
                 "sequencer's spans follow it; the trigger puts beat 1 back on the one.")
    reg.continuous(f"{GROUP}.nudge", "Nudge", lambda: clock.nudge,
                   lambda v: setattr(clock, "nudge", float(v)), lo=-0.5, hi=0.5,
                   fmt=lambda v: f"{v:+.2f} beat", group=GROUP, persist=False,
                   tip="Shift the downbeat by a fraction of a beat without changing "
                       "the tempo — the APC's NUDGE buttons step it by a hundredth.")
