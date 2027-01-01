"""The panel's navigation: its own rows (`ui_nav`), the factory's under the
differences its own file holds, acted on by the panel — its keys, the desk's and the pads' presses the
engine says, and the LEDs it lights through the control API. None of it is
a param of the engine's."""

from __future__ import annotations

import json
from types import SimpleNamespace

import glfw
from support.midi import leds, note, push, rig  # noqa: F401 — the MIDI adapter's rig
from support.presses import press_keys

from hyperspace import apc40, navtable, routing, ui, ui_nav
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
    rows = {(r.source, r.target, r.op, r.feedback) for r in navtable.factory()}
    assert ("key:H", "ui.panel", "toggle", None) in rows
    assert ("key:TAB", "ui.deck.other", "fire", None) in rows
    assert (DEVICE_ON, "ui.panel", "toggle", "led") in rows
    assert (f"note:0:{apc40.N_DETAIL}", "ui.cheatsheet", "toggle", "led") in rows
    assert not [r for r in navtable.factory("launchpad") if r.scheme == "note"]
    engine = Bindings.factory()
    assert not [b for b in engine.bindings if b.target in navtable.TARGETS]
    assert not [b for b in json.loads(routing.FACTORY_FILE.read_text())["bindings"]
                if b["target"] in navtable.TARGETS]


def test_a_files_rows_lie_over_the_factorys(tmp_path):
    path = tmp_path / navtable.FILE
    factory = navtable.factory()
    assert navtable.Table.load(path).rows == factory
    # a row on a free source is added; one on a factory row's source stands in its place
    mine = [navtable.Row("key:J", "ui.panel", "toggle"), navtable.Row(DEVICE_ON, "ui.page", "set", 9),
            navtable.Row("key:h", "ui.cheatsheet", "toggle")]
    path.write_text(navtable.dumps(mine))
    got = navtable.Table.load(path)
    assert got.said == "" and got.rows[:3] == mine
    assert got.rows[3:] == [r for r in factory if r.source not in ("key:H", DEVICE_ON)]
    assert [r.target for r in got.rows if r.key == ("H", frozenset())] == ["ui.cheatsheet"]
    # a file that repeats the factory's rows, in any order, and an empty one: no file
    for rows in (factory, factory[::-1], []):
        path.write_text(navtable.dumps(rows))
        got = navtable.Table.load(path)
        assert got.said == "" and len(got.rows) == len(factory)
        assert all(r in factory for r in got.rows)
    # the factory's rows are this build's and this profile's, whatever the file was written beside
    path.write_text(navtable.dumps(factory[1:-1]))
    assert sorted(r.source for r in navtable.Table.load(path).rows) == sorted(
        r.source for r in factory)
    path.write_text(navtable.dumps(navtable.factory("launchpad")))
    assert not [r for r in navtable.Table.load(path, "launchpad").rows if r.scheme == "note"]


def test_a_file_row_takes_the_factory_rows_a_press_of_it_reaches():
    led = navtable.Row(DEVICE_ON, "ui.panel", "toggle", feedback="led")
    for row, stands in ((navtable.Row(DEVICE_ON, "ui.desk", "toggle", layer="global"), False),
                        (navtable.Row(f"note:*:{apc40.N_DEVICE_ON}", "ui.desk", "toggle"), False),
                        (navtable.Row(f"note@launch:0:{apc40.N_DEVICE_ON}", "ui.desk", "toggle"), True),
                        (navtable.Row("key:SHIFT+H", "ui.desk", "toggle"), True),
                        (navtable.Row("pad:S", "ui.desk", "toggle"), True)):
        got = navtable.merged([row])
        assert (led in got) is stands, row
        assert navtable.Row("key:H", "ui.panel", "toggle") in got
    both = navtable.Row("pad:S", "ui.desk", "toggle")
    assert navtable.on_source(both, navtable.Row("pad:S", "ui.desk", "toggle", layer="preset"))
    assert not navtable.on_source(navtable.Row("pad:S", "ui.desk", "toggle", layer="global"),
                                navtable.Row("pad:S", "ui.desk", "toggle", layer="preset"))


def test_a_disabled_row_switches_the_factorys_off_and_holds_its_chord(tmp_path):
    path = tmp_path / navtable.FILE
    path.write_text(navtable.dumps([navtable.Row("key:H", "ui.panel", "toggle", enabled=False),
                                  navtable.Row(DEVICE_ON, "ui.panel", "toggle", enabled=False)]))
    p, sent = Panel(), []
    p.nav = navtable.Table.load(path)
    assert [r.enabled for r in p.nav.rows if r.source in ("key:H", DEVICE_ON)] == [False, False]
    ui_nav.keys(p, Keys("H"))
    assert p.open is True and not ui_nav.fires(p, "H", set())
    assert ("H", frozenset()) in ui_nav.key_chords(p)        # the chord is still the panel's
    p.client = SimpleNamespace(take_presses=lambda: [(DEVICE_ON, "preset")],
                               send=lambda *cmds, label="": sent.extend(cmds))
    ui_nav.frame(p)
    assert p.open is True
    assert DEVICE_ON not in [c.id for c in sent]             # no light, no claim
    ui_nav.keys(p, Keys("2"))                                # the other factory rows stand
    assert [c.id for c in sent if c.verb == "claim"] == [f"note:0:{apc40.N_DETAIL}"]


def test_a_tables_differences_read_back_as_the_table():
    factory = navtable.factory()
    assert navtable.differences(factory) == [] == navtable.differences(factory[::-1])
    page = navtable.Row(DEVICE_ON, "ui.page", "set", 9, layer="global")
    table = [r for r in factory if r.source != "key:H"] + [navtable.Row("key:J", "ui.desk", "toggle"),
                                                           page]
    diff = navtable.differences(table)
    # the factory row a row of the table shares a source with is written beside it
    assert diff == [navtable.Row(DEVICE_ON, "ui.panel", "toggle", feedback="led"),
                    navtable.Row("key:J", "ui.desk", "toggle"), page,
                    navtable.Row("key:H", "ui.panel", "toggle", enabled=False)]
    got = navtable.merged(diff)
    assert sorted(map(repr, (r for r in got if r.enabled))) == sorted(map(repr, table))
    assert navtable.differences(got) == diff


def test_a_file_this_build_does_not_read_is_left_alone(tmp_path):
    path = tmp_path / navtable.FILE
    for doc in ({"schema": "hyperspace.navigation/2", "bindings": []},
                {"schema": navtable.SCHEMA, "bindings": [{"source": "key:J", "target": "ui.nope",
                                                       "op": "toggle"}]},
                {"schema": navtable.SCHEMA, "bindings": [{"source": "key:J", "target": "ui.panel",
                                                       "op": "momentary"}]}):
        text = json.dumps(doc)
        path.write_text(text)
        got = navtable.Table.load(path)
        assert got.rows == navtable.factory() and "The file is untouched" in got.said
        assert path.read_text() == text


def test_each_op_moves_its_target_and_a_choice_out_of_range_moves_nothing():
    p = Panel()
    ui_nav.act(p, navtable.Row("key:H", "ui.panel", "toggle"))
    assert p.open is False
    ui_nav.act(p, navtable.Row("key:H", "ui.panel", "set", 1))
    assert p.open is True
    ui_nav.act(p, navtable.Row("key:H", "ui.page", "set", ui.PAGE_KEYS.index("seq")))
    assert p.page == ui.PAGE_KEYS.index("seq")
    ui_nav.act(p, navtable.Row("key:H", "ui.page", "set", len(ui.PAGE_KEYS)))
    assert p.page == ui.PAGE_KEYS.index("seq")
    n = len(ui_nav.names("ui.pad_view"))
    for k in range(1, n + 1):
        ui_nav.act(p, navtable.Row("key:V", "ui.pad_view", "toggle"))
        assert p.pad_view == k % n                               # round its end
    ui_nav.act(p, navtable.Row("key:V", "ui.pad_view", "step", -5))
    assert p.pad_view == 0                                       # a step stops at it
    ui_nav.act(p, navtable.Row("key:H", "ui.desk", "toggle", enabled=False))
    assert p.desk is False


def test_a_key_chord_is_settled_over_both_tables():
    p = Panel()
    p.nav = navtable.Table([navtable.Row("key:H", "ui.panel", "toggle")])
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
    press_keys(router, Keys("B", "SHIFT"), beside=[("B", frozenset({"SHIFT"}))])
    assert hit == []
    press_keys(router, Keys("B"), beside=[("B", frozenset({"SHIFT"}))])
    assert hit == ["tap"]


def test_the_brackets_shut_and_open_the_rail_and_the_side_pane_and_no_engine_row_hears_them():
    p = Panel()                                          # (no attribute yet: both are open)
    assert ui_nav.value(p, "ui.side") is True and ui_nav.value(p, "ui.rail") is True
    router = Router(Registry(), Bindings.factory())
    assert not [b for b in router.table.of("key") if "BRACKET" in b.key_name.upper()]
    for key, rail, side in (("RIGHT_BRACKET", True, False), ("LEFT_BRACKET", False, False),
                            ("RIGHT_BRACKET", False, True), ("LEFT_BRACKET", True, True)):
        keys = Keys(key)
        press_keys(router, keys, beside=ui_nav.key_chords(p))
        ui_nav.keys(p, keys, [(b.key_name.upper(), b.modifiers) for b in router.table.of("key")])
        assert (ui_nav.value(p, "ui.rail"), ui_nav.value(p, "ui.side")) == (rail, side)


def test_a_press_reaches_the_rows_on_its_control_and_layer():
    p, sent = Panel(), []
    p.nav = navtable.Table([navtable.Row(DEVICE_ON, "ui.panel", "toggle", feedback="led"),
                          navtable.Row("note:*:60", "ui.cheatsheet", "toggle"),
                          navtable.Row("note:0:61", "ui.desk", "toggle", layer="global"),
                          navtable.Row("pad@p2:S", "ui.pad_diagram", "toggle")])
    presses = [(DEVICE_ON, "preset"), ("note:3:60", "preset"), ("note:0:61", "preset"),
               ("pad:S", None), ("pad@p2:S", None)]
    p.client = SimpleNamespace(take_presses=lambda: presses,
                               send=lambda *cmds, label="": sent.extend(cmds))
    ui_nav.frame(p)
    assert (p.open, p.cheatsheet, p.desk, p.pad_diagram) == (False, True, False, True)
    lights = [(c.id, c.args) for c in sent if c.verb == "light"]
    assert lights == [(DEVICE_ON, {"velocity": 0})]
    claimed = [c.id for c in sent if c.verb == "claim"]
    assert claimed == [DEVICE_ON, "note:*:60", "note:0:61", "pad@p2:S"]
    n = len(sent)
    presses = [("note:0:61", "global")]
    ui_nav.frame(p)
    assert p.desk is True and len(sent) == n             # its light unchanged: not sent again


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


def test_a_hand_edited_row_with_a_bad_field_is_refused_not_raised(tmp_path):
    path = tmp_path / navtable.FILE
    for bad, words in (({"value": "x"}, "no number"), ({"value": None}, "no number"),
                       ({"on": 300}, "0 to 127"), ({"layer": "both"}, "no layer"),
                       ({"enabled": "yes"}, "true or false"), ({"feedback": "ring"}, "no feedback")):
        text = json.dumps({"schema": navtable.SCHEMA, "bindings": [
            {"source": "key:H", "target": "ui.panel", "op": "toggle", **bad}]})
        path.write_text(text)
        got = navtable.Table.load(path)
        assert got.rows == navtable.factory() and words in got.said, bad
        assert path.read_text() == text


def test_a_table_made_before_a_reload_is_kept():
    p = Panel()
    old = SimpleNamespace(rows=[navtable.Row("key:J", "ui.panel", "toggle")])
    p.nav = old                                  # another class than today's `Table`
    assert ui_nav.table_of(p) is old


def test_each_op_acts_as_the_engines_op_acts_on_a_param():
    p, shown = Panel(), []
    import hyperspace.ui_switcher as sw
    real = sw.pick
    sw.pick = lambda panel, n: shown.append(n)
    try:
        ui_nav.act(p, navtable.Row("note:0:60", "ui.tab.2", "step"))     # a trigger fires
        ui_nav.act(p, navtable.Row("note:0:60", "ui.tab.2", "set", 0))
    finally:
        sw.pick = real
    assert shown == [2, 2]
    ui_nav.act(p, navtable.Row("note:0:61", "ui.panel", "step", 0))       # no detent: no flip
    ui_nav.act(p, navtable.Row("note:0:61", "ui.panel", "fire"))          # a switch: no fire
    assert p.open is True
    ui_nav.act(p, navtable.Row("note:0:61", "ui.panel", "step", 1))
    assert p.open is False


def test_one_light_a_note_the_invariant_row_drawing_it_and_a_refused_one_sent_again():
    p, sent, take = Panel(), [], [False]
    p.cheatsheet = False
    p.nav = navtable.Table([navtable.Row(DEVICE_ON, "ui.cheatsheet", "toggle", feedback="led",
                                     layer="preset"),
                          navtable.Row(DEVICE_ON, "ui.panel", "toggle", feedback="led")])

    def send(*cmds, label=""):
        sent.extend((c.id, c.args["velocity"]) for c in cmds if c.verb == "light")
        return take[0]
    p.client = SimpleNamespace(take_presses=list, send=send)
    ui_nav.frame(p)
    ui_nav.frame(p)
    assert sent == [(DEVICE_ON, 1), (DEVICE_ON, 1)]       # refused busy: sent again
    take[0] = True
    sent.clear()
    for _ in range(3):
        ui_nav.frame(p)
    assert sent == [(DEVICE_ON, 1)]                       # the panel's row, once: no flicker


def test_a_panel_key_stands_down_for_a_row_of_either_table():
    p = Panel()
    p.nav = navtable.Table([navtable.Row("key:SUPER+O", "ui.cheatsheet", "toggle")])
    assert ui_nav.fires(p, "O", {"SUPER"})
    assert not ui_nav.fires(p, "O", {"CONTROL"})
    assert not ui_nav.fires(p, "O", set(), beside=[("O", frozenset())])
    assert ui_nav.key_chords(p) == [("O", frozenset({"SUPER"}))]
    bare = [Binding("key:O", "shape.1.points", "toggle")]
    assert routing.keys_fire(bare, "O", {"SUPER"})                     # alone: bare O takes ⌘O
    assert not routing.keys_fire(bare, "O", {"SUPER"}, {"SUPER"})     # beside the panel's ⌘O


def test_a_learn_onto_a_control_the_panel_holds_is_refused_in_its_words(rig):  # noqa: F811
    api = Surface(deck=SimpleNamespace(reg=rig.reg, table=rig.midi.table, router=None))
    p = Panel()
    p.client = PanelClient(api, ClientsDevice(api), lands=True)
    p.client.frame()
    ui_nav.frame(p)
    p.client.frame()                                    # the claims have landed
    meta = rig.midi.table.meta_table
    assert meta.claimed(DEVICE_ON) == "the panel's: shows and hides the panel"
    lrn = rig.midi.learner
    lrn.arm("shape.1.points", "desk")
    push(rig, note(apc40.N_DEVICE_ON), note(apc40.N_DEVICE_ON, 0))
    assert lrn.last == "B6 (DEVICE ON/OFF) is the panel's: shows and hides the panel — not learned"
    assert not [b for b in rig.midi.table.bindings if b.source == DEVICE_ON]
    assert p.open is True                               # the learn's press hides nothing
    # the panel gone, the button is free to learn again
    api.bye(p.client.me.id)
    assert meta.claimed(DEVICE_ON) is None
