"""tools/app_driver.py's script for node mode: the real app, an APC40 on fake ports.

The controller picked from the node's chip, the rows on the node, its knob moving the param, its
ring following, an LFO's route riding beside the knob, and leaving by the same row. Run from `hyperspace-python/`:

    uv run python tools/app_driver.py tools/drive_node_mode.py --out <scratch>/run --every 30

Each step's words go to stderr, and a step that doesn't do what it should stops the run. Touches no
`~/Hyperspace`: the driver's home is a fresh one. A fake port proves the app's half: the desk itself
is checked by hand.
"""

import sys

import mido
from local_desk import desk as local_desk

from hyperspace import devices, node_desk, nodemode
from hyperspace.routing import Binding

ROLE = "apc40"
CHIP = "graph.side.node_mode"           # the controllers' chip, which opens their menu
ROW = f"{CHIP}.{ROLE}"                  # this controller's row in it


def say(*a):
    print("node mode:", *a, file=sys.stderr, flush=True)


class In:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class Out:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


def _node(deck) -> tuple[str, str]:
    """A node to point at, with a modulatable param a row of it will hold."""
    patch = deck.loaded_patch
    for n in ("render:pattern", *sorted(patch._pointable(), reverse=True)):
        params = nodemode.fillable(deck.reg, patch.node_params(n))
        kept = node_desk.NodeDesk._kept(deck.table.node_desk, set(params))     # rows that stay
        free = [p for p in params if p not in {t for _, t in kept}]
        if free and deck.reg[free[0]].modulatable and n.startswith("render:"):
            return n, free[0]
    raise SystemExit("no node to point at")


def _ring(out, cc: int) -> int | None:
    """The last ring value knob `cc` was sent."""
    got = [m.value for m in out.sent if m.type == "control_change" and m.control == cc]
    return got[-1] if got else None


def _ring(out, cc: int) -> int | None:
    """The last ring value knob `cc` was sent."""
    got = [m.value for m in out.sent if m.type == "control_change" and m.control == cc]
    return got[-1] if got else None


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

def desk(e):
    """An APC40 on fake ports, listed as the app lists one, on deck 1; an LFO's
    route on the param one of its knobs will hold. Returns that node and param."""
    meta, reg_ = e.host.meta, e.host.devices
    deck = meta.panel
    inp, out = In(), Out()
    for d in meta.decks:
        d.table.midi_roles = (ROLE,)
    io = local_desk(deck.reg, deck.table, inp=inp, out=out, learner=deck.learn, role=ROLE)
    midi = devices.MidiDevice(ROLE, {"profile": "apc40"}, reg_.ctx, io=io)
    reg_.devices.append(midi)
    reg_._opened.add(ROLE)              # (open already: its ports are these)
    midi.point(meta.pointer(ROLE), meta.panel_pointer)
    e.state.deck, e.state.inp, e.state.out = deck, inp, out
    yield from _wait(3)
    node, pid = _node(deck)
    say(f"deck's patch {deck.loaded_patch.current!r}, node {node}, a knob will hold {pid}")

    # an LFO's route on the param a knob will hold, and it moves it
    if 1 not in deck.lfos:                          # a new patch has no LFO
        deck.lfos.add(1)
    route = Binding("lfo:0", pid, "push", 0.4)
    deck.table.set_routes([*(b for b in deck.table.routes() if b.target != pid), route])
    deck.reg[pid].set_norm(0.5)
    e.state.route, e.state.saved, e.state.pid, e.state.node = route, route.to_json(), pid, node
    deck.reg["lfo.1.sync"].set(0)                   # free-running: no tempo to wait for
    deck.reg["lfo.1.rate"].set_norm(0.9)
    deck.reg["lfo.1.depth"].set_norm(1.0)
    moved = yield from _span(deck, pid)
    say(f"the route rides: {pid} moved {moved:.3f} over 60 frames")
    assert moved > 0.01
    return node


def picked(e):
    """The pick wrote the node's rows, and the LFO's route still rides."""
    deck, pid, node, route = e.state.deck, e.state.pid, e.state.node, e.state.route
    table = deck.table
    assert deck.loaded_patch.node_mode.of(1, "midi") == node, "the pick wrote nothing"
    rows = table.node_rows(ROLE)
    row = next(b for b in rows if b.target == pid)
    e.state.cc = cc = int(row.source.removeprefix("cc:0:"))
    say(f"picked: node_mode saved, {len(rows)} rows on {node}; cc {cc:#x} → {row.target}")
    still = yield from _span(deck, pid)
    say(f"under node mode: {pid} moved {still:.3f} over 60 frames")
    assert still > 0.01
    assert any(b is route for b in table.routes()) and route.to_json() == e.state.saved


def knob(e):
    """The knob turned moves the param, and its ring follows a move from the panel's side."""
    deck, pid, cc, inp, out = e.state.deck, e.state.pid, e.state.cc, e.state.inp, e.state.out
    p = deck.reg[pid]
    before = p.norm
    want = 0.16 if before > 0.5 else 0.84
    mark = len(out.sent)
    for v in range(int(before * 127), int(want * 127), 4 if want > before else -4):
        inp.queue.append(mido.Message("control_change", channel=0, control=cc, value=v))
        yield
    inp.queue.append(mido.Message("control_change", channel=0, control=cc, value=int(want * 127)))
    yield from _wait(4)
    say(f"cc {cc:#x} turned: {pid} {before:.3f} → {p.norm:.3f}")
    assert abs(p.norm - before) > 0.1

    p.set_norm(0.5)
    yield from _wait(4)
    ring = _ring(out, cc)
    say(f"ring after the param went to 0.50: {ring} ({len(out.sent) - mark} messages since)")
    assert ring is not None and abs(ring - 0.5 * 127) <= 3


def left(e):
    """Off the node: no rows, and the route goes on, unedited."""
    deck, pid, route = e.state.deck, e.state.pid, e.state.route
    assert not deck.table.node_rows(ROLE)
    assert deck.loaded_patch.node_mode.of(1, "midi") is None
    back = yield from _span(deck, pid)
    say(f"left: no rows, route as saved {route.to_json() == e.state.saved}, {pid} moved {back:.3f}")
    assert back > 0.01 and route.to_json() == e.state.saved


# ---- the panel's side ----

def _pick(d):
    """The controller's row, picked from the chip's menu: onto the node, or off it."""
    yield from d.reveal(CHIP)
    yield from d.click(CHIP)
    yield from d.wait(3)
    yield from d.click(ROW)
    yield from d.wait(3)


def script(d, panel, h):
    node = yield from h.engine("desk")
    panel.select_graph_node(node)           # the controller, picked from the chip's menu
    yield from d.wait(4)
    yield from _pick(d)
    yield from h.engine("picked")
    yield from h.engine("knob")
    yield from d.wait(2)
    yield from _pick(d)                     # leave, by the same row
    yield from h.engine("left")
    say("all good")
