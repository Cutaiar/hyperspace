"""Sequencer rigs shared by the modulators' sequencer tests: a deterministic clock
(``Clock(now=lambda: 0.0)``) with explicit times. At 120 BPM ``beat(t) = 2t``, so at the
default span of one bar (8ths, 2 steps a beat) a step is 0.25 s."""

from hyperspace.params import Registry
from hyperspace.sequencer import SPANS, STEPS, Sequencer, register
from hyperspace.tempo import Clock

STEP_S = 0.25                               # one bar of 8ths at 120 BPM


class Log:
    """The fire callback: (lane, env, at, velocity) per call, in order."""

    def __init__(self):
        self.calls = []

    def __call__(self, lane, env, at, velocity):
        self.calls.append((lane, env, at, velocity))

    def lane(self, i=0):
        return [c for c in self.calls if c[0] == i]

    def times(self, i=0):
        return [c[2] for c in self.lane(i)]

    def indexes(self, i=0):
        """Which step fired, read off the velocity (step j has (j + 1) / 10)."""
        return [round(c[3] * 10) - 1 for c in self.lane(i)]


def rig(span="1 bar", bpm=120.0, run=True):
    clock = Clock(bpm=bpm, now=lambda: 0.0)
    seq = Sequencer()
    seq.span = SPANS.index(span)
    seq.run = run
    seq.lanes[0].steps = [(j + 1) / 10 for j in range(STEPS)]   # every step on, tagged
    return clock, seq, Log()


def frames(seq, clock, fire, times, release=None):
    for t in times:
        clock.tick(t)
        seq.step(t, clock, fire, release)


def at_60fps(t0, t1):
    n = round((t1 - t0) * 60)
    return [t0 + i / 60 for i in range(n)]


def registered():
    reg, clock, seq = Registry(), Clock(now=lambda: 0.0), Sequencer()
    register(reg, seq, clock)
    register(reg, seq, clock)                          # idempotent
    return reg, clock, seq
