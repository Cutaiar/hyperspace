"""A fake motion pad, a totem rig and recorded Joy-Con reports shared by the totem tests."""

from types import SimpleNamespace

from hyperspace import gamepad, totem
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.pads import gesture
from hyperspace.params import build_registry
from hyperspace.view import ViewState
from support import pads_joycon_real as real

DT = 1 / 60
FLAT = (0.0, 1.0, 0.0)              # lying face up: +1 g out of the face


class FakePad:
    """A pad with motion sensors, as `gamepad.Pad` answers the totem."""

    def __init__(self):
        self.on = True
        self.motion = gesture.Motion()
        self.buttons_named = {"S": gamepad.A, "E": gamepad.B, "W": gamepad.X, "N": gamepad.Y}
        self.held: set[int] = set()
        self.was: set[int] = set()
        self.hat = self.prev_hat = 0

    def has(self, cap):
        return cap == "motion"

    def motion_lanes(self):
        return self.motion.lanes()

    def lanes(self):
        return [0.5, 0.5, 0.5, 0.5, 0.0, 0.0]

    def axis(self, i):
        return 0.0

    def trigger(self, i):
        return 0.0

    def down(self, c):
        return c in self.held

    def pressed(self, c):
        return c in self.held and c not in self.was

    def released(self, c):
        return c in self.was and c not in self.held

    def hat_pressed(self, bit):
        return bool(self.hat & bit) and not (self.prev_hat & bit)

    def hat_released(self, bit):
        return bool(self.prev_hat & bit) and not (self.hat & bit)

    def frame(self, gyro=(0.0, 0.0, 0.0), accel=FLAT, hold=(), hat=0, dt=DT):
        """One report: the sensors stepped, the buttons held now."""
        self.was, self.prev_hat = self.held, self.hat
        self.held = {self.buttons_named[b] for b in hold}
        self.hat = hat
        self.motion.step(gyro, accel, dt)


def rig():
    view = ViewState()
    chain = Analyzer(Analyser())
    reg = build_registry(view, Control(chain), SimpleNamespace(chain=chain), None)
    state = totem.TotemState()
    totem.register(reg, state)
    return reg, state, view


def phase(reg, plane):
    return reg[f"rot.phase.{plane}"].value


class ShimRouter:
    def __init__(self, reg):
        self.reg = reg
        self.calls = []

    def pad(self, io, **kw):
        self.calls.append(kw)

    def felt(self, scheme, lanes, dt):
        return None


def real_reports():
    return real.windows(), real.calibration()
