"""Helpers the modulators-1 files share: a triggered clock and a frame runner."""

from hyperspace.tempo import Clock

DT = 1 / 60


def clock_at(bpm=120.0):
    c = Clock(bpm=bpm, now=lambda: 0.0)
    c.trigger(0.0)
    return c


def run(lfos, clock, t0, t1, dt=DT):
    """Step from t0 to t1 in dt frames; returns the last outputs."""
    t, out = t0, lfos.outputs
    while t < t1 - 1e-9:
        t += dt
        out = lfos.step(dt, t, clock)
    return out
