"""tools/app_driver.py's script for node mode on a pad: the real app, a stand-in pad.

The controller picked from the node's chip, the rows on the node, a stick moving the param and the
view leaving that stick and no other, an LFO's route riding beside the stick, the pad window saying
what the stick holds, and leaving by the same row. Run from `hyperspace-python/`, once for a pad and once for a Joy-Con, whose
stick would read NaN with the totem off if `PadDevice.quiet_stick` did not stand down:

    uv run python tools/app_driver.py tools/drive_node_mode_pad.py --out <scratch>/pad --every 30
    NODE_PAD=joycon-l uv run python tools/app_driver.py tools/drive_node_mode_pad.py --out <scratch>/joy

Each step's words go to stderr, and a step that doesn't do what it should stops the run. Touches no
`~/Hyperspace`: the driver's home is a fresh one. A stand-in proves the app's half: the pad itself is
checked by hand.
"""

import os
import sys

from hyperspace import devices, gamepad, nodemode, padwire, ui_pad
from hyperspace.pads.models import MODELS
from hyperspace.routing import Binding

ROLE = "pad"
CHIP = "graph.side.node_mode"           # the controllers' chip, which opens their menu
ROW = f"{CHIP}.{ROLE}"                  # this controller's row in it
MODEL = MODELS[os.environ.get("NODE_PAD", "x360")]
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
RIGHT = (1.0, 0.0, 0.0, 0.0, -1.0, -1.0)
BOTH = (1.0, 1.0, 0.0, 0.0, -1.0, -1.0)


def say(*a):
    print(f"node mode on {MODEL.id}:", *a, file=sys.stderr, flush=True)


class StandIn(gamepad.Pad):
    """A real `Pad` whose stick is where the script puts it."""

    def __init__(self):
        super().__init__()
        self.source, self.model = "usb", MODEL
        self.axes = list(AT_REST)
        self.buttons = [0] * padwire.N_BUTTONS

    def poll(self, dt=0.0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat


def _node(deck) -> tuple[str, str]:
    """A node to point at, and the param the first axis will hold."""
    patch = deck.loaded_patch
    for n in ("render:pattern", *sorted(patch._pointable(), reverse=True)):
        params = nodemode.fillable(deck.reg, patch.node_params(n), routed=True)
        kept = {b.target for b in deck.table.bindings if not b.is_modulator_route}
        free = [p for p in params if p not in kept]
        if free and n.startswith("render:"):
            return n, free[0]
    raise SystemExit("no node to point at")


def _wait(n):
    for _ in range(n):
        yield


def _span(deck, pid, frames=60):
    """How far `pid` moved over some frames."""
    p = deck.reg[pid]
    seen = []
    for _ in range(frames):
        yield
        seen.append(p.eff_norm)
    return max(seen) - min(seen)


# ---- the engine's side ----

def pad(e):
    """A stand-in pad, listed as the app lists one, on deck 1; an LFO's route on
    the param its first axis will hold, and the view on that stick before."""
    meta, reg_ = e.host.meta, e.host.devices
    io = StandIn()
    dev = devices.PadDevice(ROLE, {}, reg_.ctx, io=io)
    reg_.devices.append(dev)
    reg_._opened.add(ROLE)              # (open already: it is this)
    dev.point(meta.pointer(ROLE), meta.panel_pointer)
    deck = meta.panel
    e.state.deck, e.state.io = deck, io
    yield from _wait(3)
    node, pid = _node(deck)
    table, reg = deck.table, deck.reg
    say(f"deck's patch {deck.loaded_patch.current!r}, node {node}, the first axis will hold {pid}")

    # an LFO's route on the param the stick will hold, and it moves it
    route = Binding("lfo:0", pid, "push", 0.4)
    table.set_routes([*(b for b in table.routes() if b.target != pid), route])
    reg[pid].set_norm(0.5)
    e.state.route, e.state.saved, e.state.pid, e.state.node = route, route.to_json(), pid, node
    if 1 not in deck.lfos:                          # a new patch has no LFO
        deck.lfos.add(1)
    reg["lfo.1.sync"].set(0)                        # free-running: no tempo to wait for
    reg["lfo.1.rate"].set_norm(0.9)
    reg["lfo.1.depth"].set_norm(1.0)
    moved = yield from _span(deck, pid)
    say(f"the route rides: {pid} moved {moved:.3f} over 60 frames")
    assert moved > 0.01

    # the view has the stick, before
    yaw = reg["shape.1.orientation.y"].base
    io.axes = list(RIGHT)
    yield from _wait(10)
    io.axes = list(AT_REST)
    assert reg["shape.1.orientation.y"].base != yaw, "the view was not on the stick"
    yield from _wait(2)
    return node


def picked(e):
    """The pick wrote the node's rows; a hot reload of what holds them keeps them;
    the stick moves the param and the view leaves the axes filled."""
    deck, io, pid, node, route = e.state.deck, e.state.io, e.state.pid, e.state.node, e.state.route
    table, reg = deck.table, deck.reg
    assert deck.loaded_patch.node_mode.of(1, "gamepad") == node, "the pick wrote nothing"
    rows = table.node_rows(ROLE)
    assert rows and rows[0].source == "axis:LX" and rows[0].target == pid
    say(f"picked: node_mode saved, {len(rows)} rows on {node}: "
        + ", ".join(f"{b.source} → {b.target}" for b in rows[:4]))
    assert not any(b is x for b in rows for x in table.bindings)

    # a hot reload of what holds it (the hot reloader's real swap): nothing goes
    reloader = e.host.reloader
    for name in ("devices", "node_desk"):
        reloader.status, reloader.error = "", ""
        reloader._mtimes[name] = 0.0                # as if the module had just been saved
        reloader._looked = None                     # ...and `filewatch` had said so
        for _ in range(4000):
            if reloader.status.startswith("hot:") or reloader.error:
                break
            yield
        assert not reloader.error, f"reloading {name}: {reloader.error}"
        # the swap puts a pad's reader on `gamepad.Pad` (`PadDevice.targets`), as it should a
        # real one; this one is a stand-in with no hardware behind it, so it goes back
        if type(io) is not StandIn:
            io.__class__, io.source, io.model = StandIn, "usb", MODEL
        yield from _wait(3)
        after = table.node_rows(ROLE)
        say(f"reloaded {name}: {len(after)} rows, the same {[b.source for b in after] == [b.source for b in rows]}")
        assert [(b.source, b.target) for b in after] == [(b.source, b.target) for b in rows]
    rows = table.node_rows(ROLE)

    # the route still rides on the param the stick holds
    still = yield from _span(deck, pid)
    say(f"under node mode: {pid} moved {still:.3f} over 60 frames")
    assert still > 0.01
    assert any(b is route for b in table.routes()) and route.to_json() == e.state.saved
    route.enabled = False                        # off, so the stick's own reach reads alone
    table.rows_serial += 1

    # the stick moves the param, and the view leaves the axes filled
    p = reg[pid]
    held_second = len(rows) > 1
    p.set_norm(0.5)
    yaw, pitch = reg["shape.1.orientation.y"].base, reg["shape.1.orientation.x"].base
    io.axes = list(BOTH)
    yield from _wait(40)
    say(f"stick over: {pid} shows {p.eff_norm:.3f}, base {p.base:.3f}; yaw moved "
        f"{reg['shape.1.orientation.y'].base - yaw:.4f}, pitch {reg['shape.1.orientation.x'].base - pitch:.4f}")
    assert p.eff_norm > 0.75, "the stick did not reach the param"
    assert reg["shape.1.orientation.y"].base == yaw, "the view orbits under a held stick"
    if held_second:
        assert reg["shape.1.orientation.x"].base == pitch, "the view orbits under a held stick"
    io.axes = list(AT_REST)
    yield from _wait(40)
    say(f"let go: {pid} shows {p.eff_norm:.3f}")
    assert abs(p.eff_norm - 0.5) < 0.02, "the look did not come back on release"
    return {"rows": len(rows), "word": rows[0].words, "target": rows[0].target}


def route_on(e):
    """The LFO's route back on, before the pad leaves."""
    e.state.route.enabled = True
    e.state.deck.table.rows_serial += 1


def left(e):
    """Off the node: no rows, the route goes on, unedited, and the view its stick."""
    deck, io, pid, route = e.state.deck, e.state.io, e.state.pid, e.state.route
    assert not deck.table.node_rows(ROLE)
    assert deck.loaded_patch.node_mode.of(1, "gamepad") is None
    back = yield from _span(deck, pid)
    say(f"left: no rows, route as saved {route.to_json() == e.state.saved}, {pid} moved {back:.3f}")
    assert back > 0.01 and route.to_json() == e.state.saved
    yaw = deck.reg["shape.1.orientation.y"].base
    io.axes = list(RIGHT)
    yield from _wait(10)
    io.axes = list(AT_REST)
    assert deck.reg["shape.1.orientation.y"].base != yaw, "the view did not get its stick back"


# ---- the panel's side ----

def _pick(d):
    """The controller's row, picked from the chip's menu: onto the node, or off it."""
    yield from d.reveal(CHIP)
    yield from d.click(CHIP)
    yield from d.wait(3)
    yield from d.click(ROW)
    yield from d.wait(3)


def script(d, panel, h):
    node = yield from h.engine("pad")
    panel.select_graph_node(node)           # the controller, picked from the chip's menu
    yield from d.wait(4)
    yield from _pick(d)
    rows = yield from h.engine("picked")

    # the pad window says what it holds, in the node mode's own colour
    panel.pad_diagram = True
    yield from d.wait(30)
    st = ui_pad._state(panel)
    filled = ui_pad._read(panel)["filled"]
    assert filled == rows["rows"], f"the window says {filled} filled of {rows['rows']}"
    said = ui_pad.mapped(panel)["axis:LX"]
    say(f"the window: {filled} filled, LX says {rows['word']!r}; words on its map: "
        f"{any(rows['word'] in w for w in st.get('labels', ()))}")
    assert said.target == rows["target"] and said.words == rows["word"] and said.node is not None
    assert not ui_pad._stick_quiet(panel, "axis:LX")
    panel.pad_diagram = False
    yield from d.wait(2)

    yield from h.engine("route_on")
    yield from _pick(d)                     # leave, by the same row
    yield from h.engine("left")
    say("all good")
