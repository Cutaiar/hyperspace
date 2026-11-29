# ruff: noqa: F811 — `rig` is test_midi's fixture, taken as each test's argument
"""The owner's APC40 findings of 2026-10-16, reproduced with the fake port.

The owner's meta controller file is copied to tests/fixtures/desk-findings/ (its
MIDI rows are the factory map's meta controller part, row for row). Every symptom
of the report — the activator row (G8) taking two presses to go off and
one to go on, the solo row (G9) that never goes dark while the rec-arm
row (G10) lights and darkens press by press, track select (G7) and
MASTER select that do nothing the app sees, QUANT (B10) dead — is what
the APC40 does in its **Generic mode** (0x40, Akai's protocol rev 1, the
"Mode 0 Button Type" column): ACTIVATOR, SOLO, RECORD ARM, PAN, SEND A–C
and the four left device buttons are toggles kept in the device (one
message a press: note-on when it turns on, note-off when it turns off),
TRACK SELECTION and MASTER send nothing, and the eight device buttons
(CLIP/TRACK … METRONOME) and knobs send on the channel of the track the
device itself selected. The app puts the device in Alternate Ableton mode
(0x42) when the port opens, where every button is momentary; a device
that fell back to Generic mode under a running app (it starts in Mode 0
whenever it powers up) was never put back.

`Apc40` below plays the device in either mode, from the protocol table:
the LED the host sent is the toggle's state, as on the owner's desk (the
only reading that gives the owner's two-presses-off, one-press-on).
"""

import json
from pathlib import Path

from test_midi import FakeIn, FakeOut, note, push, rig  # noqa: F401 — the fixture

from hyperspace import apc40, routing
from hyperspace.routing import Binding

OWNER = Path(__file__).parent / "fixtures" / "desk-findings" / "owner-bindings.json"
ACT, SOLO, ARM = apc40.N_ACTIVATOR, apc40.N_SOLO, apc40.N_ARM

# Akai's "Mode 0 Button Type" column: the toggles the device keeps itself,
# and the buttons that send nothing
MODE0_TOGGLE = {apc40.N_ARM, apc40.N_SOLO, apc40.N_ACTIVATOR, apc40.N_CLIPTRACK,
                apc40.N_DEVICE_ON, apc40.N_DEV_L, apc40.N_DEV_R, apc40.N_PAN,
                apc40.N_SEND_A, apc40.N_SEND_B, apc40.N_SEND_C}
MODE0_SILENT = {apc40.N_SELECT, apc40.N_MASTER_SEL}
BANKED = range(apc40.N_CLIPTRACK, apc40.N_METRO + 1)


class Apc40:
    """The device's side of the cable, in Generic (0x40) or Alternate
    Ableton (0x42) mode — the mode is the last intro SysEx the host sent
    after `mode` was forced (a power-up puts it in 0x40). A Mode-0 toggle
    flips its own state on a press and sends it; a light the host sends
    sets that state (the owner's desk: two presses off, one press on)."""

    def __init__(self, r, mode=apc40.MODE_GENERIC):
        self.r, self.mode, self.track = r, mode, 0
        self.state: dict = {}
        self._seen = 0
        self._follow()
        self.mode = mode

    def _follow(self):
        for m in self.r.out.sent[self._seen:]:
            if m.type == "sysex" and list(m.data)[:6] == [0x47, 0x7F, 0x73, 0x60, 0, 4]:
                self.mode = list(m.data)[6]
            elif m.type == "note_on":               # a light sent is the toggle's state
                self.state[(m.note, m.channel)] = m.velocity > 0
        self._seen = len(self.r.out.sent)

    def press(self, n, ch=0):
        self._follow()
        if self.mode != apc40.MODE_GENERIC:
            push(self.r, note(n, 127, ch), note(n, 0, ch))
        elif n in MODE0_SILENT:
            if n == apc40.N_SELECT:
                self.track = ch               # banks the device section, locally
        elif n in MODE0_TOGGLE:
            on = self.state[(n, ch)] = not self.state.get((n, ch), False)
            push(self.r, note(n, 127 if on else 0, ch))
        else:
            ch = self.track if n in BANKED else ch
            push(self.r, note(n, 127, ch), note(n, 0, ch))
        self._follow()


def intros(r) -> list[int]:
    return [list(m.data)[6] for m in r.out.sent if m.type == "sysex"]


def test_the_owners_file_holds_the_factory_meta_rows_and_nothing_else():
    """No stale, duplicated or conflicting row: every MIDI row of the
    owner's file is a factory map row (the meta controller part); what the
    factory has beyond it is the patch layer, which lives in loadable patches."""
    own = json.loads(OWNER.read_text())["bindings"]
    # (the file as a load moves it: plan 44 D5d's crossfader and MASTER)
    own = [b.to_json() | {"op": b.op, "value": b.value, "layer": b.layer}
           for b in routing.remap_factory(routing.old_words(
               [routing.Binding.from_json(r) for r in own])[0])[0]]

    def key(r):
        return (r["source"], r["target"], r.get("op"), float(r.get("value", 1.0)),
                r.get("layer"))
    mine = {key(r) for r in own if r["source"].split(":")[0] in ("cc", "note")}
    factory = {key(r) for r in apc40.DEFAULT_MAP}
    assert mine <= factory
    # beyond it: the patch layer, and SEND A — the sequencer page (plan 31
    # §A), newer than the file, added at its load (`APC_NEW_ROWS`)
    send_a = (routing.SEQ_PAGE_SOURCE, routing.SEQ_PAGE_PARAM, "toggle", 1.0, None)
    assert {r[4] for r in factory - mine - {send_a}} == {"preset"}


def test_a_learn_on_a_toggle_button_is_no_sign_of_generic_mode(rig):
    """The release of a press a desk learn took is not a note-off with
    no press: it puts nothing back and does nothing."""
    rig.midi.learner.arm("view.points")
    push(rig, note(SOLO, 127, 2), note(SOLO, 0, 2))
    assert len(intros(rig)) == 1


def test_the_diagram_says_what_the_band_rows_and_the_corner_do(rig):
    from hyperspace import ui_desk
    reg = rig.reg
    text = ui_desk.text
    sub = reg["band.select"].names[0]
    assert text(reg, Binding("note:0:51", "band.select", "set", 0.0)) == f"analyzer {sub}"
    fn = reg["band.0.fn"]
    assert text(reg, Binding("note:0:49", "band.0.fn", "toggle")) == \
        f"{fn.label}: {fn.text()} · next"
    assert text(reg, Binding("note:0:80", "output.overlay", "toggle")) == "Overlay (if config allows)"
    assert text(reg, Binding("note:0:87", "output.passthrough", "toggle")) == \
        "Click-through (overlay)"
    assert text(reg, Binding("note:0:81", "scene.reset_all", "toggle")) == \
        "Reset analyzer (again: undo)"
    assert text(reg, Binding("note:0:63", "preset.next", "toggle")) == "Next bank patch"


