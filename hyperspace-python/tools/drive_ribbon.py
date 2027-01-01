"""tools/app_driver.py's script for the ribbon: the real app, two analyzers and an APC40 on fake
ports.

A band and an LFO dragged onto a param in the side pane, a controller onto a node (node mode) and
onto a param (a learn its next knob completes); then a knob from the tray's picture of the desk,
and the picture up while a learn waits. Run from `hyperspace-python/`:

    uv run python tools/app_driver.py tools/drive_ribbon.py --out <scratch>/run --every 4

Each step's words go to stderr, and a step that doesn't do what it should stops the run. Nothing
plays in a fresh home, so the analyzers' lanes are fed a made-up level each frame.
"""

import math
import sys
from pathlib import Path

import mido

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drive_node_mode import ROLE, In, Out, _wait

from hyperspace import devices
from hyperspace.midi import MidiIO

NODE = "render:shape.1"
BRIGHT, SPEED = "shape.1.bright", "shape.1.speed"


def say(*a):
    print("ribbon:", *a, file=sys.stderr, flush=True)


# ---- the engine's side ----

def begin(e):
    meta, reg_ = e.host.meta, e.host.devices
    deck = e.state.deck = meta.panel
    inp, out = In(), Out()
    for d in meta.decks:
        d.table.midi_roles = (ROLE,)
    midi = devices.MidiDevice(ROLE, {"profile": "apc40"}, reg_.ctx, io=MidiIO(
        deck.reg, deck.table, inp=inp, out=out, learner=deck.learn, role=ROLE))
    reg_.devices.append(midi)
    reg_._opened.add(ROLE)              # (open already: its ports are these)
    midi.point(meta.pointer(ROLE), meta.panel_pointer)
    e.state.inp = inp
    meta.players.tell([ROLE], (ROLE,))
    audio = deck.table.meta_table.inputs.controls.__self__
    audio.add_analyzer("main", "audio").name = "Main"
    audio.add_analyzer("zkick", "audio").name = "Kick"
    for k in (1, 2, 3):
        if k not in deck.lfos:
            deck.lfos.add(k)
    publish, tick = audio.publish, [0]

    def fed(sources, *a, **k):
        got = publish(sources, *a, **k)
        tick[0] += 1
        for j, lst in enumerate(audio.listed()):
            n = len(lst.chain.spec)
            sources.feed(f"lane@{lst.id}", tuple(
                0.5 + 0.45 * math.sin(tick[0] * 0.07 + i * 1.3 + j * 2.0) for i in range(n)))
        return got
    audio.publish = fed
    yield from _wait(3)


def moved_by(e, pid):
    """What drives `pid`: its tag's words and its routes' sources."""
    t = e.state.deck.table
    return ([x.to for x in t.tags if x.param == pid], [b.source for b in t.routes() if b.target == pid])


def pointed(e):
    return e.state.deck.loaded_patch.node_mode.of(1, "midi")


def on(e, source):
    return [b.target for b in e.state.deck.table.desk() if b.source == source and b.layer == "preset"]


def turn(e, cc):
    for v in (20, 40, 60):
        e.state.inp.queue.append(mido.Message("control_change", channel=0, control=cc, value=v))
        yield
    yield from _wait(4)
    return [b.target for b in e.state.deck.table.desk() if b.source.endswith(f"cc:0:{cc}")]


# ---- the panel's side ----

def _drag(d, a, to, hold=6):
    if isinstance(to, str):
        yield from d.reveal(to)
        to = d.centre(to)
    yield from d.move(a)
    yield from d.press(True)
    yield from d.move(to, 12)
    yield from d.wait(hold)
    yield from d.press(False)
    yield from d.wait(4)


def script(d, panel, h):
    from hyperspace import ui_graph
    yield from h.engine("begin")
    panel.select_graph_node(NODE)
    yield from d.wait(10)
    yield from _drag(d, "ribbon.Kick.bass", BRIGHT, 20)
    got = yield from h.engine("moved_by", BRIGHT)
    say(f"Kick's bass on {BRIGHT}: {got}")
    assert got == (["audio:bass@Kick"], [])
    yield from _drag(d, "ribbon.lfo.1", BRIGHT, 20)
    got = yield from h.engine("moved_by", BRIGHT)
    say(f"LFO 1 in its place: {got}")
    assert got == ([], ["lfo:0"])
    yield from _drag(d, "ribbon.Main.mid", SPEED, 4)

    yield from _drag(d, f"ribbon.controller.{ROLE}", SPEED, 20)
    target = yield from h.engine("turn", 0x37)
    say(f"the desk's next knob is bound to {target}")
    assert target == [SPEED]

    st = ui_graph._state(panel)
    seen = st["seen_rect"]
    box, size = _box(st, NODE)
    ox, oy = panel.canvas_px[0]
    at = (ox + (box.x + size.x / 2 - seen[0][0]) / st["zoom"],
          oy + (box.y + 12 - seen[0][1]) / st["zoom"])
    yield from _drag(d, f"ribbon.controller.{ROLE}", at, 20)
    node = yield from h.engine("pointed")
    say(f"the desk is in node mode on {node}")
    assert node == NODE

    yield from d.click("ribbon.tray")
    yield from d.wait(40)
    yield from d.click(f"ribbon.tray.{ROLE}")
    yield from d.wait(40)
    yield from _drag(d, f"ribbon.tray.{ROLE}.cc:0:48", BRIGHT, 20)
    on = yield from h.engine("on", "cc:0:48")
    say(f"K1 dragged from the tray's picture is on {on}")
    assert on == [BRIGHT]
    yield from _drag(d, f"ribbon.tray.whole.{ROLE}", SPEED, 4)
    yield from d.park()
    yield from d.wait(40)
    say("all good")


def _box(st, nid):
    from imgui_bundle import imgui_node_editor as ed

    from hyperspace import ui_graph
    ed.set_current_editor(st["editor"])
    k = ed.NodeId(ui_graph._id(st, "n:" + nid))
    return ed.get_node_position(k), ed.get_node_size(k)
