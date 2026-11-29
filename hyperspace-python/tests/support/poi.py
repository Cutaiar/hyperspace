"""A poi rig, its driver and a wrist-circling helper shared by the poi tests."""

import math

from hyperspace import poi
from support.totem import DT, FakePad  # noqa: F401
from support.totem import rig as totem_rig


def rig(**cfg):
    reg, _, view = totem_rig()
    state = poi.PoiState()
    poi.register(reg, state, cfg)
    return reg, state, view


def run(reg, state, pad, n, **kw):
    for _ in range(n):
        pad.frame(**kw)
        poi.step(state, pad, reg, kw.get("dt", DT))


def on(reg, state, pad, settle=60):
    reg["poi.on"].set(True)
    run(reg, state, pad, settle)


class Truth:
    """Where a real pad would be: its attitude turned by the gyro it is fed,
    so its accelerometer reads gravity as a turned pad does (a fake pad fed
    a turn but a fixed accel would read a push that is not there)."""

    def __init__(self):
        self.R = poi._ident()

    def frame(self, pad, gyro, dt, push=(0.0, 0.0, 0.0)):
        w = [math.radians(v) for v in gyro]
        a = math.sqrt(sum(v * v for v in w)) * dt
        if a > 1e-12:
            self.R = poi._matmul(self.R, poi._rodrigues([v * dt / a for v in w], a))
        up = [0.0 + push[0], 1.0 + push[1], 0.0 + push[2]]     # specific force, world, in g
        pad.frame(gyro=gyro, accel=tuple(poi._apply_t(self.R, up)), dt=dt)


def circle(reg, state, pad, seconds, f=0.8, amp=150.0, dt=DT, t0=0.0, truth=None):
    """The wrist circling: the far end traces a cone (gyro about x and z
    in quadrature) — what drives a poi round. The pad's accel turns with
    it (`Truth`)."""
    truth = truth if truth is not None else pad.__dict__.setdefault("truth", Truth())
    for i in range(int(seconds / dt)):
        t = t0 + i * dt
        w = 2 * math.pi * f * t
        truth.frame(pad, (amp * math.cos(w), 0.0, amp * math.sin(w)), dt)
        poi.step(state, pad, reg, dt)
