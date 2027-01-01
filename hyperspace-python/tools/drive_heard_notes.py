"""tools/app_driver.py script: a note node from sound to picture — a stand-in
horn plays Bb, C, Eb and G into an analyzer that hears notes, its pitch is wired
into a `keys` modifier, and that into the shape's scale. Each note's value goes
to stderr; one that is not its key's stops the run. The horn then slides from G
to B, quieter as it goes, a flat Eb fades with the value following its loudness,
and the wheel's D slice is dragged out to its rim.
Last the cable is selected: its amount, spring and time.

    uv run python tools/app_driver.py tools/drive_heard_notes.py --out <scratch>/run --every 10
"""

import sys

import numpy as np

from hyperspace import audio, ui_graph
from hyperspace.surface import Command

RATE, NOTES, HELD = 48_000.0, (58, 60, 63, 67), 50      # MIDI notes, frames each
VALUES = {"bb": 0.1, "c": 0.4, "eb": 0.9, "g": 0.6}


# ---- the engine's side ----

def horn(e):
    """An analyzer on a stand-in source, heard from the next frame on."""
    e.state.bus = audio.Bus(1, RATE)
    e.host.audio.attach_bus("horn-in", e.state.bus)
    e.host.devices.store.hold({"kind": "analyzer", "role": "horn", "source": "horn-in",
                                  "taps": [[1, 1.0]], "name": "trumpet"})
    e.host.devices.relist()
    e.state.phase = 0.0


def play(e, note, to=None, loud=(0.1, 0.1)):
    """`note` played for HELD frames, or slid `to` another; the keys' output at the end."""
    n = int(RATE / 60)
    for k in range(HELD):
        at = note + ((to if to is not None else note) - note) * k / (HELD - 1)
        amp = loud[0] + (loud[1] - loud[0]) * k / (HELD - 1)
        p = e.state.phase + 2 * np.pi * 440.0 * 2 ** ((at - 69) / 12) * np.arange(1, n + 1) / RATE
        e.state.phase = float(p[-1])
        x = 0.3 * np.sin(p) + sum(0.7 ** (k - 2) * np.sin(k * p) for k in range(2, 11))
        e.state.bus.push(amp * x)
        yield
    return e.host.audio.analyzer("horn").tone.note, float(e.host.router.feeds["mod"][1])


# ---- the panel's side ----

def script(d, panel, h):
    yield from h.engine("horn")
    yield from d.wait(20)
    panel.select_graph_node("device:horn")
    yield from d.wait(20)
    yield from h.set("band.horn.notes", True)
    yield from d.park()
    yield from d.wait(20)
    yield from h.send(Command("add_modifier", "keys", {"inputs": ["tone@horn:pitch"], "params": VALUES}))
    yield from h.send(Command("route", "shape.1.scale", {"source": "mod:1", "op": "push", "depth": 0.3}))
    st = ui_graph._state(panel)
    st["side_w"] = 340.0
    for note, want in zip(NOTES, VALUES.values(), strict=True):
        panel.select_graph_node("device:horn" if note == NOTES[0] else "mod.1")
        heard, out = yield from h.engine("play", note)
        print(f"played {note}, heard {heard}, keys {out:.3f}", file=sys.stderr)
        assert heard == note and abs(out - want) < 0.02
    yield from h.engine("play", 67, 71, (0.1, 0.01))
    yield from h.set("mod.1.loudness", True)
    yield from h.engine("play", 62.8, 62.8, (0.08, 0.02))
    yield from h.set("mod.1.loudness", False)
    x0, y0, x1, y1 = d.rect("keywheel")
    x, y, out = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0) / 2
    yield from d.move((x + 0.45 * out, y - 0.26 * out))
    yield from d.press(True)
    yield from d.move((x + 0.8 * out, y - 0.46 * out), 6)
    yield from d.wait(12)
    yield from d.press(False)
    yield from d.wait(10)
    wid = "bundle:mod.1>render:shape.1"
    st["wire_click"] = {"ours": ui_graph._id(st, "c:" + wid), "theirs": 0, "add": False, "frames": 3}
    yield from h.engine("play", 60)
    yield from h.engine("play", 63)
