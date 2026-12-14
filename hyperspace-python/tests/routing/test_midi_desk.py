"""The MIDI desk: a message goes to its own device's rows and layer, `set_desk`
replaces the patch layer's rows, and a note row's light is one rule."""

# ruff: noqa: F811


import pytest
from support.midi import FakeIn, FakeOut, rig  # noqa: F401

from hyperspace import apc40, devices, routing, ui_desk
from hyperspace.learn import blocked
from hyperspace.midi import MidiIO
from hyperspace.params import CHASE_PARAM, Registry
from hyperspace.routing import Binding, Bindings, latch_refusal
from hyperspace.surface import desks

SHIFT = apc40.N_SHIFT
DESK = {"role": "apc40", "kind": "midi", "enabled": True, "port": "APC40", "profile": "apc40"}


def row(r, target, layer="any"):
    return next(b for b in r.midi.bindings
                if b.target == target and (layer == "any" or b.layer == layer))


def test_a_midi_message_goes_to_its_own_devices_rows_only():
    """`cc@<role>:<ch>:<n>`: the scheme is still `cc`, the role is the qualifier, the
    address parts are unchanged, and two rows on the same numbers of two devices are
    two controls; an unqualified row is the first MIDI role's, whatever its profile."""
    b = Binding("cc@launch:0:7", "shape.1.bright", "abs")
    assert (b.scheme, b.kind, b.device, b.channel, b.number) == ("cc", "cc", "launch", 0, 7)
    assert b.is_midi and not b.is_performer and b.bare == "cc:0:7"
    assert Binding.midi_source("cc", 0, 7, "launch") == "cc@launch:0:7"
    assert Binding.midi_source("pitch", 3, role="launch") == "pitch@launch:3"
    assert Binding.midi_source("note", None, 60) == "note:*:60"         # unqualified as ever
    p = Binding("pitch@launch:3", "x", "abs")
    assert (p.scheme, p.device, p.channel) == ("pitch", "launch", 3)
    plain = Binding("cc:0:7", "shape.1.speed", "abs")
    assert plain.device == "" and plain.bare == "cc:0:7"
    assert not b.overlaps(plain) and not plain.overlaps(b)
    assert b.overlaps(Binding("cc@launch:*:7", "shape.1.speed", "abs"))
    assert b.matches("cc", 0, 7)                     # (the table picks the device: `serves`)
    # any scheme takes the qualifier, and the qualified head stays the Router key
    h = Binding("hand@x:1", "x", "push")
    assert (h.scheme, h.device, h.head, h.bare) == ("hand", "x", "hand@x", "hand:1")
    assert routing.is_continuous("hand") and routing.is_continuous("osc")
    assert not routing.is_continuous("cc@launch") and not routing.is_continuous("pad")

    t = Bindings([Binding("cc:0:7", "shape.1.speed", "abs"),
                  Binding("cc@apc40:0:7", "shape.1.bright", "abs"),
                  Binding("cc@gen:0:7", "instances.1.amplitude", "abs")])
    # a table told no roles: the unqualified rows are its one desk's, a qualified row
    # some other device's
    assert [b.target for b in t.dispatch("cc", 0, 7)] == ["shape.1.speed"]
    t.midi_roles = ("gen", "apc40")                  # an environment listing the generic desk first
    assert [b.target for b in t.dispatch("cc", 0, 7, "gen")] == ["shape.1.speed", "instances.1.amplitude"]
    assert [b.target for b in t.dispatch("cc", 0, 7, "apc40")] == ["shape.1.bright"]
    assert [b.target for b in t.dispatch("cc", 0, 7)] == ["shape.1.speed", "instances.1.amplitude"]
    t.midi_roles = ("apc40", "gen")
    assert [b.target for b in t.dispatch("cc", 0, 7, "apc40")] == ["shape.1.speed", "shape.1.bright"]
    assert [b.target for b in t.dispatch("cc", 0, 7, "gen")] == ["instances.1.amplitude"]
    assert t.role_of(t.bindings[0]) == "apc40" and t.role_of(t.bindings[2]) == "gen"


def test_only_the_first_apc_desk_reserves_its_controls():
    """Another desk's CC 14 and 15 are its own, as SHIFT's note is."""
    t = Bindings.factory("apc40")
    t.midi_roles = ("apc40", "launch")
    for source in (f"cc@launch:0:{apc40.CC_XFADE}", f"cc@launch:0:{apc40.CC_MASTER}"):
        assert not t.is_invariant(Binding(source, "x", "abs", layer="preset")), source
        assert blocked(t, source) is None
    assert t.is_invariant(Binding(f"cc@apc40:0:{apc40.CC_XFADE}", "x", "abs", layer="preset"))
    other = Bindings([], profile="launchpad")
    assert not other.is_invariant(Binding(f"cc:0:{apc40.CC_XFADE}", "x", "abs", layer="preset"))


def test_a_layered_row_on_a_reserved_control_never_acts():
    t = Bindings([Binding(f"cc:0:{apc40.CC_XFADE}", "output.xfade", "abs", enabled=False),
                  Binding(f"cc:0:{apc40.CC_XFADE}", "shape.1.bright", "abs", layer="global"),
                  Binding("cc:0:1", "shape.1.speed", "abs", layer="global")])
    t.set_layer("global")
    assert t.dispatch("cc", 0, apc40.CC_XFADE) == []
    assert [b.target for b in t.active() if b.layer == "global"] == ["shape.1.speed"]
    assert t.is_invariant(t.bindings[1], [])
    other = Bindings([Binding(f"cc:0:{apc40.CC_XFADE}", "shape.1.bright", "abs", layer="global")],
                     profile="generic")
    other.set_layer("global")
    assert [b.target for b in other.dispatch("cc", 0, apc40.CC_XFADE)] == ["shape.1.bright"]


def test_a_qualified_midi_row_wants_its_own_role():
    t = Bindings([Binding("cc@launch:0:7", "shape.1.bright", "abs", layer="preset"),
                  Binding("cc:0:48", "view.zoom", "abs", layer="preset")])
    ws = devices.wants(t, devices.DeviceRegistry([DESK]))
    by = {w.role: w for w in ws}
    assert by["launch"].state == "missing" and by["launch"].rows == ("CC 7 ch1",)
    assert by["apc40"].state == "lost" and by["apc40"].rows == ("K1",)    # the desk's glyph
    assert by["apc40"].count == "1 control"


def test_set_desk_drops_rows_on_invariant_controls_with_a_note(rig):
    t = rig.midi.table
    notes = t.set_desk([
        {"source": "cc:0:14", "target": "shape.1.speed", "op": "abs"},         # MASTER
        {"source": f"note:0:{SHIFT}", "target": "shape.1.faces", "op": "toggle"},  # SHIFT
        {"source": "key:Z", "target": "shape.1.faces", "op": "toggle"},        # not the desk's
        {"source": "cc:0:16", "target": "shape.1.speed", "op": "abs", "layer": "global"},
    ])
    assert len(notes) == 3
    assert "cc:0:14 → shape.1.speed" in notes[0] and "invariant" in notes[0]
    assert f"note:0:{SHIFT}" in notes[1] and "invariant" in notes[1]
    assert "key:Z" in notes[2] and "not a desk control" in notes[2]
    assert [(b.source, b.layer) for b in t.desk()] == [("cc:0:16", "preset")]  # layer forced
    assert row(rig, "output.dim").source == "cc:0:14"                         # untouched


@pytest.mark.parametrize("row", [Binding("key:S", CHASE_PARAM, "toggle"),
                                 Binding("note:0:94", CHASE_PARAM, "toggle"),
                                 Binding("note:0:94", CHASE_PARAM, "set", 1.0)],
                         ids=["key", "note-toggle", "set"])
def test_a_row_that_could_latch_the_held_only_param_is_refused(row):
    assert latch_refusal(row) is not None
    with pytest.raises(ValueError):
        Bindings().bind(row, write=False)
    with pytest.raises(ValueError, match="takes only a momentary row"):
        Bindings.from_json({"schema": routing.SCHEMA, "bindings": [row.to_json()]})


def _light_reg() -> Registry:
    reg = Registry()
    state = {"on": True, "off": False, "pick": 1, "norm": 0.5}
    reg.toggle("t.on", "on", lambda: state["on"], lambda v: None)
    reg.toggle("t.off", "off", lambda: state["off"], lambda v: None)
    reg.enum("e.pick", "pick", lambda: state["pick"], lambda v: None, ["a", "b", "c"],
             has=lambda k: True)
    reg.continuous("c.norm", "norm", lambda: state["norm"], lambda v: None)
    reg.trigger("g.echo", "echo", lambda: None)
    return reg


# (target, op, value, row echoes its press, level)
LIGHTS = [
    pytest.param("t.on", "toggle", 0.0, False, 2, id="toggle-on"),
    pytest.param("e.pick", "set", 1.0, False, 2, id="enum-chosen"),
    pytest.param("c.norm", "set", 0.5, False, 2, id="continuous-at-its-norm"),
    pytest.param("g.echo", "toggle", 0.0, True, 2, id="trigger-echo"),
    pytest.param("e.pick", "set", 2.0, False, 1, id="bank-pad-filled-not-loaded"),
    pytest.param("t.off", "toggle", 0.0, False, 0, id="off-row"),
]


@pytest.mark.parametrize(("target", "op", "value", "echo", "level"), LIGHTS)
def test_a_note_rows_light_is_one_rule_for_the_device_and_the_screen(target, op, value, echo, level):
    reg = _light_reg()
    b = Binding(f"note:0:{apc40.N_CLIP[0]}", target, op, value,
                feedback="led", on=apc40.GREEN, off=0)
    b.lit = echo
    table = Bindings([b])
    out = FakeOut()
    io = MidiIO(reg, table, inp=FakeIn(), out=out)
    io.feedback()
    sent = [m.velocity for m in out.sent if m.type == "note_on" and m.note == b.number]
    assert sent, "the device sent no light"
    device = 2 if sent[-1] == apc40.GREEN else 1 if sent[-1] == apc40.YELLOW else 0
    assert sent[-1] in (apc40.GREEN, apc40.YELLOW, 0)
    colour = ui_desk.led(ui_desk.row_of(desks.row_table(b)), desks.shows(reg, b))
    screen = (0 if colour is None else 2 if colour == ui_desk._LED[apc40.GREEN] else 1)
    assert device == screen == level
