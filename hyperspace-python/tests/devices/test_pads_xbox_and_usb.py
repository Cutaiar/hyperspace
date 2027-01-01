"""Xbox pads over GLFW and the wired 360 over libusb, read in the pad vocabulary."""

from support.pad_learn import ScriptedPad
from support.pads_local import Joysticks, Plugged, Wired

import hyperspace.gamepad as gp
from hyperspace.gamepad import DEADZONE, Pad
from hyperspace.pads import lanes
from hyperspace.padwire import decode


def reading(monkeypatch, **how) -> tuple[Pad, Joysticks, Plugged]:
    """A pad entry, GLFW's joystick 0 that it reads, and what is plugged in."""
    sticks = Joysticks(monkeypatch, 0)
    plugged = Plugged(**how)
    pad = Pad(usb=True)
    pad.attach(plugged.claims())
    return pad, sticks, plugged


# captured off an Afterglow AX.1 (1BAD:F900) at rest: sticks
# near centre, nothing held
REST = bytes.fromhex("0014000000008701 5dff 8602 7700 000000000000".replace(" ", ""))


def report(b2=0, b3=0, lt=0, rt=0, lx=0, ly=0, rx=0, ry=0) -> bytes:
    def s16(v):
        return int(v).to_bytes(2, "little", signed=True)
    return bytes((0x00, 0x14, b2, b3, lt, rt)) + s16(lx) + s16(ly) + s16(rx) + s16(ry) + bytes(6)


def test_a_wired_360_report_decodes_onto_the_shared_vocabulary():
    buttons, hat, axes = decode(REST)
    assert not any(buttons) and hat == 0
    assert all(abs(a) < 0.05 for a in axes[:4])
    assert axes[gp.AX_LT] == axes[gp.AX_RT] == -1.0

    buttons, _, _ = decode(report(b3=0x10 | 0x80 | 0x01, b2=0x20 | 0x40))
    held = {i for i, v in enumerate(buttons) if v}
    assert held == {gp.A, gp.Y, gp.LB, gp.VIEW, gp.LSTICK}
    buttons, _, _ = decode(report(b3=0x20 | 0x40 | 0x02 | 0x04, b2=0x10 | 0x80))
    assert {i for i, v in enumerate(buttons) if v} == {gp.B, gp.X, gp.RB, gp.GUIDE, gp.MENU, gp.RSTICK}

    _, hat, _ = decode(report(b2=0x01 | 0x08))
    assert hat == lanes.HAT_UP | lanes.HAT_RIGHT
    _, hat, _ = decode(report(b2=0x02 | 0x04))
    assert hat == lanes.HAT_DOWN | lanes.HAT_LEFT

    # stick up is +y on the wire, -1 in GLFW's sense
    _, _, axes = decode(report(lx=32767, ly=32767, ry=-32768, lt=255, rt=0))
    assert axes[gp.AX_LX] == 1.0 and axes[gp.AX_LY] == -1.0 and axes[gp.AX_RY] == 1.0
    assert axes[gp.AX_LT] == 1.0 and axes[gp.AX_RT] == -1.0

    assert decode(bytes((0x01, 0x03, 0x0E))) is None    # LED status
    assert decode(bytes((0x08, 0x03, 0x00))) is None


def test_sticks_cut_their_dead_zone_and_rest_at_half_triggers_at_0(monkeypatch):
    pad, sticks, _ = reading(monkeypatch)
    fake = sticks.at[0]
    fake.axes[gp.AX_LX] = DEADZONE * 0.9
    pad.poll()
    assert pad.axis(gp.AX_LX) == 0.0
    fake.axes[gp.AX_LX] = 1.0
    pad.poll()
    assert pad.axis(gp.AX_LX) == 1.0
    fake.axes[gp.AX_LX] = -1.0
    pad.poll()
    assert pad.axis(gp.AX_LX) == -1.0

    pad.poll()
    assert pad.trigger(gp.AX_RT) == 0.0  # resting at -1
    fake.axes[gp.AX_RT] = 1.0
    pad.poll()
    assert pad.trigger(gp.AX_RT) == 1.0

    pad = ScriptedPad()
    pad.frame()
    assert pad.lanes()[:6] == [0.5, 0.5, 0.5, 0.5, 0.0, 0.0]
    assert pad.lanes() == list(gp.LANE_RESTS)
    pad.frame(axes=[1.0, -1.0, -1.0, 1.0, 1.0, -1.0])   # left stick right and up
    assert pad.lanes()[:6] == [1.0, 1.0, 0.0, 0.0, 1.0, 0.0]


def test_buttons_and_hat_fire_on_the_edge_only(monkeypatch):
    pad, sticks, _ = reading(monkeypatch)
    fake = sticks.at[0]
    pad.poll()
    assert pad.on and not pad.pressed(gp.A)
    fake.buttons[gp.A] = 1
    pad.poll()
    assert pad.pressed(gp.A)
    pad.poll()
    assert pad.down(gp.A) and not pad.pressed(gp.A)  # held, not re-fired
    fake.buttons[gp.A] = 0
    pad.poll()
    assert not pad.down(gp.A)

    fake.hats[0] = lanes.HAT_UP | lanes.HAT_RIGHT
    pad.poll()
    assert pad.hat_pressed(lanes.HAT_UP) and pad.hat_pressed(lanes.HAT_RIGHT)
    pad.poll()
    assert not pad.hat_pressed(lanes.HAT_UP)


def test_a_wired_pad_reads_through_the_same_vocabulary():
    usb = Wired()
    pad = Pad(usb=True)
    pad.attach(Plugged(wired=usb).claims())
    pad.poll()
    assert not pad.on
    usb.state = decode(report(b3=0x10))
    pad.poll()
    assert pad.on and pad.source == "usb" and pad.pressed(gp.A)
    pad.poll()
    assert pad.down(gp.A) and not pad.pressed(gp.A)
    usb.state = None
    pad.poll()
    assert not pad.on and not pad.down(gp.A)

    pad = Pad()                                      # one no device attached has none to borrow
    pad.poll()
    assert not pad.on


def test_a_lost_pad_is_inert_and_picked_up_again(monkeypatch):
    pad, sticks, plugged = reading(monkeypatch)
    fake = sticks.at[0]
    fake.buttons[gp.B] = 1
    pad.poll()
    del sticks.at[0]
    plugged.look()
    pad.poll()
    assert not pad.on and not pad.down(gp.B)
    sticks.at[0] = fake
    plugged.look()
    pad.poll()
    assert pad.on
    # state was cleared on reconnect, so a still-held button reads as one
    # fresh edge
    assert pad.pressed(gp.B)
    pad.poll()
    assert pad.down(gp.B) and not pad.pressed(gp.B)
