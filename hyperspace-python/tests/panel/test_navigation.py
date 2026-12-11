"""The panel's navigation: its own rows (`ui_nav`), kept in its own file and
acted on by the panel — its keys, the desk's and the pads' presses the
engine says, and the LEDs it lights through the control API. None of it is
a param of the engine's."""

from __future__ import annotations

import json
from types import SimpleNamespace

import glfw
from support.midi import leds, note, push, rig  # noqa: F401 — the MIDI adapter's rig

from hyperspace import apc40, routing, ui, ui_nav
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.surface import ClientsDevice, Surface
from hyperspace.ui_client import PanelClient

DEVICE_ON = f"note:0:{apc40.N_DEVICE_ON}"


class Panel:
    """A panel's navigation state alone."""

    def __init__(self):
        self.open, self.cheatsheet, self.desk, self.pad_diagram = True, False, False, False
        self.pad_view, self.page = 0, 0


class Keys:
    """One frame's keys: `name` pressed with `held` modifiers."""

    def __init__(self, name, *held):
        self.code, self.held = getattr(glfw, f"KEY_{name}"), {m.lower() for m in held}

    def pressed(self, code):
        return code == self.code

    def shift(self):
        return "shift" in self.held

    def super(self):
        return "super" in self.held

    def control(self):
        return "control" in self.held


def test_the_factory_rows_are_the_panels_and_the_engine_holds_none():
    rows = {(r.source, r.target, r.op, r.feedback) for r in ui_nav.factory()}
    assert ("key:H", "ui.panel", "toggle", None) in rows
    assert (DEVICE_ON, "ui.panel", "toggle", "led") in rows
    assert (f"note:0:{apc40.N_DETAIL}", "ui.cheatsheet", "toggle", "led") in rows
    assert not [r for r in ui_nav.factory("launchpad") if r.scheme == "note"]
    engine = Bindings.factory()
    assert not [b for b in engine.bindings if b.target in ui_nav.TARGETS]
    assert not [b for b in json.loads(routing.FACTORY_FILE.read_text())["bindings"]
                if b["target"] in ui_nav.TARGETS]


def test_a_file_is_read_and_one_this_build_does_not_read_is_left_alone(tmp_path):
    path = tmp_path / ui_nav.FILE
    assert ui_nav.Table.load(path).rows == ui_nav.factory()
    mine = [ui_nav.Row("key:J", "ui.panel", "toggle"), ui_nav.Row(DEVICE_ON, "ui.page", "set", 9)]
    path.write_text(ui_nav.dumps(mine))
    got = ui_nav.Table.load(path)
    assert got.rows == mine and got.said == ""
    for doc in ({"schema": "hyperspace.navigation/2", "bindings": []},
                {"schema": ui_nav.SCHEMA, "bindings": [{"source": "key:J", "target": "ui.nope",
                                                       "op": "toggle"}]},
                {"schema": ui_nav.SCHEMA, "bindings": [{"source": "key:J", "target": "ui.panel",
                                                       "op": "momentary"}]}):
        text = json.dumps(doc)
        path.write_text(text)
        got = ui_nav.Table.load(path)
        assert got.rows == ui_nav.factory() and "The file is untouched" in got.said
        assert path.read_text() == text


def test_each_op_moves_its_target_and_a_choice_out_of_range_moves_nothing():
    p = Panel()
    ui_nav.act(p, ui_nav.Row("key:H", "ui.panel", "toggle"))
    assert p.open is False
    ui_nav.act(p, ui_nav.Row("key:H", "ui.panel", "set", 1))
    assert p.open is True
    ui_nav.act(p, ui_nav.Row("key:H", "ui.page", "set", ui.PAGE_KEYS.index("seq")))
    assert p.page == ui.PAGE_KEYS.index("seq")
    ui_nav.act(p, ui_nav.Row("key:H", "ui.page", "set", len(ui.PAGE_KEYS)))
    assert p.page == ui.PAGE_KEYS.index("seq")
    n = len(ui_nav.names("ui.pad_view"))
    for k in range(1, n + 1):
        ui_nav.act(p, ui_nav.Row("key:V", "ui.pad_view", "toggle"))
        assert p.pad_view == k % n                               # round its end
    ui_nav.act(p, ui_nav.Row("key:V", "ui.pad_view", "step", -5))
    assert p.pad_view == 0                                       # a step stops at it
    ui_nav.act(p, ui_nav.Row("key:H", "ui.desk", "toggle", enabled=False))
    assert p.desk is False


def test_a_key_chord_is_settled_over_both_tables():
    p = Panel()
    p.nav = ui_nav.Table([ui_nav.Row("key:H", "ui.panel", "toggle")])
    beside = [("H", frozenset({"SHIFT"}))]               # the engine's ⇧H row
    ui_nav.keys(p, Keys("H", "SHIFT"), beside)
    assert p.open is True                                # ⇧H is the engine's row's
    ui_nav.keys(p, Keys("H"), beside)
    assert p.open is False
    ui_nav.keys(p, Keys("H", "SUPER"), beside)           # a modifier no row names: as bare
    assert p.open is True
    # …and the engine's own rows the same way: its bare row stands down for the panel's ⇧B
    hit = []
    reg = Registry()
    reg.trigger("tempo.tap", "Tap", lambda: hit.append("tap"))
    router = Router(reg, Bindings([Binding("key:B", "tempo.tap", "fire")]))
    router.keys(Keys("B", "SHIFT"), beside=[("B", frozenset({"SHIFT"}))])
    assert hit == []
    router.keys(Keys("B"), beside=[("B", frozenset({"SHIFT"}))])
    assert hit == ["tap"]


def test_a_press_reaches_the_rows_on_its_control_and_layer():
    p, sent = Panel(), []
    p.nav = ui_nav.Table([ui_nav.Row(DEVICE_ON, "ui.panel", "toggle", feedback="led"),
                          ui_nav.Row("note:*:60", "ui.cheatsheet", "toggle"),
                          ui_nav.Row("note:0:61", "ui.desk", "toggle", layer="global"),
                          ui_nav.Row("pad@p2:S", "ui.pad_diagram", "toggle")])
    presses = [(DEVICE_ON, "preset"), ("note:3:60", "preset"), ("note:0:61", "preset"),
               ("pad:S", None), ("pad@p2:S", None)]
    p.client = SimpleNamespace(take_presses=lambda: presses,
                               send=lambda *cmds, label="": sent.extend(cmds))
    ui_nav.frame(p)
    assert (p.open, p.cheatsheet, p.desk, p.pad_diagram) == (False, True, False, True)
    assert [(c.verb, c.id, c.args) for c in sent] == [("light", DEVICE_ON, {"velocity": 0})]
    presses = [("note:0:61", "global")]
    ui_nav.frame(p)
    assert p.desk is True and len(sent) == 1             # its light unchanged: not sent again


def test_device_on_hides_the_panel_and_its_led_follows_through_the_engine(rig):  # noqa: F811
    api = Surface(deck=SimpleNamespace(reg=rig.reg, table=rig.midi.table, router=None))
    p = Panel()
    p.client = PanelClient(api, ClientsDevice(api), lands=True)

    def frame():
        p.client.frame()
        ui_nav.frame(p)

    frame()
    frame()                                     # the light it sent has landed
    push(rig)
    assert leds(rig, apc40.N_DEVICE_ON)[-1:] == [1]
    n = len(rig.out.sent)
    push(rig, note(apc40.N_DEVICE_ON), note(apc40.N_DEVICE_ON, 0))
    frame()                                     # the press heard: the panel goes
    assert p.open is False
    frame()
    push(rig)
    assert leds(rig, apc40.N_DEVICE_ON, since=n) == [0]
