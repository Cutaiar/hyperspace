"""tools/app_driver.py's script for a `gate` modifier: the real app, a stand-in pad.

LFO 1 into a gate whose switch is the pad's right back button, the gate's one lane pushing camera
yaw and camera zoom. Shut, both routes sit at the centre; held, both swing; released, both return;
with `latch` on one press holds it open and the next shuts it; and a pad that is lost shuts it.
Run from `hyperspace-python/`:

    uv run python tools/app_driver.py tools/drive_gate.py --out <scratch>/run

Each step's words go to stderr with the frame they start on, and a step that doesn't do what it
should stops the run. Touches no `~/Hyperspace`: the driver's home is a fresh one. A stand-in proves
the app's half: the pad itself is checked by hand.
"""

import sys

from imgui_bundle import imgui

from hyperspace import devices, gamepad, ui_graph
from hyperspace.pads.models import MODELS
from hyperspace.routing import Binding

ROLE = "pad"
ROUTES = (("camera.yaw", 0.5), ("camera.zoom", 0.1))
TAP = 12                # frames a press is held


class StandIn(gamepad.Pad):
    """A real `Pad` whose buttons are what the script sets."""

    def __init__(self):
        super().__init__()
        self.source, self.model = "usb", MODELS["edge"]
        self.axes = [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]
        self.buttons = [0] * (gamepad.RP + 1)     # the back buttons sit past the standard ones

    def poll(self, dt=0.0):
        self.prev_buttons, self.prev_hat = list(self.buttons), self.hat


def _pad(panel):
    """A stand-in pad, as `app.main` would have listed it, on the panel's deck."""
    meta, reg_ = panel.meta, panel.devices
    io = StandIn()
    dev = devices.PadDevice(ROLE, {}, reg_.ctx, io=io)
    reg_.devices.append(dev)
    reg_._opened.add(ROLE)              # (open already: it is this)
    dev.point(meta.pointer(ROLE), meta.panel_pointer)
    panel.pad = io
    return meta.panel, io, dev


def script(d, panel):
    deck, io, dev = _pad(panel)
    frame = [0]

    def wait(n):
        for _ in range(n):
            frame[0] += 1
            imgui.get_io().add_mouse_pos_event(-1.0, -1.0)      # off the window: no tooltip in a shot
            yield

    def say(text):
        print(f"gate @{frame[0]}:", text, file=sys.stderr, flush=True)

    def press():
        io.buttons[gamepad.RP] = 1
        yield from wait(TAP)
        io.buttons[gamepad.RP] = 0

    yield from wait(5)
    table, reg, router = deck.table, deck.reg, deck.router
    reg["camera.zoom"].set_value(1.35)          # a known camera, whatever the home opened on
    reg["camera.yaw"].set_value(0.0)
    reg["camera.pitch"].set_value(0.3)
    reg["lfo.1.sync"].set(0)
    reg["lfo.1.rate"].set_norm(0.62)
    reg["lfo.1.depth"].set_norm(1.0)
    gate = table.add_modifier("gate", ["lfo:0", "pad:RP"], reg)
    for target, depth in ROUTES:
        table.add(Binding(gate.address, target, "push", depth)).motion = None
    yield from wait(8)
    st = ui_graph._state(panel)
    st.setdefault("open", set()).update({gate.id, "lfo.1"})
    panel.select_graph_node(gate.id)
    ui_graph.ask_fit(st)
    yield from wait(50)
    yaw = reg["camera.yaw"]

    def watch(n):
        """Run `n` frames: how far yaw's effective value ranged, and the gate lane's last reading."""
        seen = []
        for _ in range(n):
            yield from wait(1)
            seen.append(yaw.eff_norm)
        return max(seen) - min(seen), float(router.feeds["mod"][gate.n])

    say("Shut: the LFO runs, the gate puts out its rest (0.5). Nothing moves.")
    moved, out = yield from watch(150)
    assert moved == 0.0 and out == 0.5 == router.rests["mod"][gate.n], (moved, out)

    say("Right back button held: the gate opens. One gate, two routes: yaw and zoom.")
    io.buttons[gamepad.RP] = 1
    moved, out = yield from watch(240)
    assert moved > 0.05, moved

    say("Released: both routes are back at the centre, not pushed to one side.")
    io.buttons[gamepad.RP] = 0
    moved, out = yield from watch(120)
    assert moved == 0.0 and out == 0.5, (moved, out)

    say("Latch on. One press, button up: the gate stays open.")
    reg[f"{gate.id}.latch"].set(1)
    yield from wait(30)
    yield from press()
    moved, out = yield from watch(210)
    assert moved > 0.05, moved

    say("A second press shuts it.")
    yield from press()
    moved, out = yield from watch(110)
    assert moved == 0.0 and out == 0.5, (moved, out)

    say("Latched open again.")
    yield from press()
    moved, out = yield from watch(120)
    assert moved > 0.05, moved

    say("Pad lost: the switch is not live, so the gate is shut, never left open.")
    panel.devices.devices.remove(dev)
    router.pad_lost()
    moved, out = yield from watch(120)
    assert moved == 0.0 and out == 0.5, (moved, out)
    say("all good")
