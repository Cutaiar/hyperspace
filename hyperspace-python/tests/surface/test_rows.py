"""The binding table through the control API: a panel adds a route, takes it
out and switches it, each through the table's own doors in one undo step;
what drives a param and a source's name are read in the panel's words; a
performer may send none of the table's verbs. Beside them, the reads a page
asks of the params and the graph by shape, and the pattern swatches as
pictures by name."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command, rows

BRIGHT = "shape.1.bright"
LANE = "lane@analyzer:1"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.api.control = r.control
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _land(r, *commands, by=None, dry=False, label="rows"):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), label, dry=dry), by)


def _routes(r):
    return [(b.source, b.op, b.value, b.enabled) for b in r.table.routes_to(BRIGHT)]


# ---- the verbs ----


def test_route_adds_a_push_in_one_undo_step_and_undo_takes_it_out(rig):
    before = len(labels(rig))
    reply = _land(rig, Command("route", BRIGHT, {"source": LANE, "depth": 0.3}), label="route")
    assert reply.ok and reply.results[0]["source"] == LANE
    (b,) = rig.table.routes_to(BRIGHT)
    assert (b.source, b.op, b.value, b.motion) == (LANE, "push", 0.3, DEFAULT_ROUTE_FEEL)
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: route"]
    assert _land(rig, Command("undo")).ok
    assert _routes(rig) == []


def test_a_lane_names_the_analyzer_the_desk_controls_and_none_its_open_band(rig):
    assert _land(rig, Command("route", BRIGHT, {"lane": 2})).ok
    assert _routes(rig) == [("lane@analyzer:2", "push", pytest.approx(0.12), True)]
    rig.table.set_routes([])
    rig.control.selb = 1
    assert _land(rig, Command("route", BRIGHT)).ok
    assert [b.source for b in rig.table.routes_to(BRIGHT)] == [LANE]


def test_a_route_with_no_analyzer_to_come_from_is_refused(rig):
    rig.api.control = None
    reply = _land(rig, Command("route", BRIGHT))
    assert reply.refusal.code == "refused" and "analyzer" in reply.refusal.words


def test_a_dry_route_adds_nothing(rig):
    assert _land(rig, Command("route", BRIGHT, {"source": LANE}), dry=True).ok
    assert _routes(rig) == []


def test_route_refuses_an_op_no_performer_has_a_lane_and_a_param_the_deck_lacks(rig):
    assert _land(rig, Command("route", BRIGHT, {"source": LANE, "op": "fire"})).refusal.code \
        == "bad-value"
    assert _land(rig, Command("route", BRIGHT, {"lane": -1})).refusal.code == "bad-value"
    assert _land(rig, Command("route", "nope.1.x", {"source": LANE})).refusal.code == "no-param"
    assert _land(rig, Command("route", BRIGHT, {"source": LANE, "lane": 1})).refusal.code \
        == "bad-command"


def test_unroute_takes_the_routes_from_a_source_out_in_one_step(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    _frame(rig, SETTLE)
    before = len(labels(rig))
    reply = _land(rig, Command("unroute", BRIGHT, {"source": LANE}), label="unroute")
    assert reply.ok and reply.results[0]["removed"] == 1 and _routes(rig) == []
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: unroute"]
    assert _land(rig, Command("unroute", BRIGHT, {"source": LANE})).refusal.code == "refused"


def test_enable_switches_a_route_and_waking_one_on_a_taken_param_asks_replace_or_keep(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    assert _land(rig, Command("enable", BRIGHT, {"source": LANE, "on": False})).ok
    assert _routes(rig) == [(LANE, "push", 0.25, False)]
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.5))
    reply = _land(rig, Command("enable", BRIGHT, {"source": LANE, "on": True}))
    assert reply.ok and "question" in reply.results[0]
    assert (LANE, "push", 0.25, False) in _routes(rig)
    got = _land(rig, Command("answer", reply.results[0]["question"], {"choice": "replace"}))
    assert got.ok and _routes(rig) == [(LANE, "push", 0.25, True)]
    assert _land(rig, Command("enable", BRIGHT, {"source": LANE, "on": "yes"})).refusal.code \
        == "bad-value"


def test_waking_two_routes_onto_one_param_at_once_is_refused_and_wakes_neither(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25, enabled=False))
    rig.table.add(Binding(LANE, BRIGHT, "position", 0.5, enabled=False))
    reply = _land(rig, Command("enable", BRIGHT, {"source": LANE, "on": True}))
    assert reply.refusal.code == "refused" and "one performer" in reply.refusal.words
    assert not any(b.enabled for b in rig.table.routes_to(BRIGHT))
    assert _land(rig, Command("enable", BRIGHT, {"source": LANE, "op": "push", "on": True})).ok


def test_a_desk_control_is_no_route(rig):
    reply = _land(rig, Command("route", BRIGHT, {"source": "cc:0:16"}))
    assert reply.refusal.code == "bad-value" and "Learn" in reply.refusal.words
    assert _routes(rig) == []


def test_a_performer_sends_no_table_verb(rig):
    t = rig.api.hello("telephone")
    for cmd in (Command("route", BRIGHT, {"source": LANE}),
                Command("unroute", BRIGHT, {"source": LANE}),
                Command("enable", BRIGHT, {"source": LANE, "on": True}),
                Command("tune", BRIGHT, {"source": LANE, "depth": 0.1}),
                Command("move", BRIGHT, {"source": LANE, "to_target": "shape.1.speed"}),
                Command("unmap", BRIGHT, {"source": "cc:0:48"})):
        assert _land(rig, cmd, by=t).refusal.code == "role"
    assert _routes(rig) == []


def test_a_table_verb_writes_no_param_and_its_change_is_a_table_event(rig):
    seq = rig.api.watched.seq
    _land(rig, Command("route", BRIGHT, {"source": LANE}))
    _frame(rig)
    kinds = [e["kind"] for e in rig.api.events(seq)["events"]]
    assert "written" not in kinds and "table" in kinds


def test_tune_sets_a_routes_cells_in_one_undo_step_and_undo_puts_them_back(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    _frame(rig, SETTLE)
    before = len(labels(rig))
    feel = {"mode": "follow", "atk": 0.1, "rel": 0.5}
    got = _land(rig, Command("tune", BRIGHT, {"source": LANE, "depth": -0.5, "rest": 0.2,
                                              "feel": feel}), label="tune")
    assert got.ok
    (b,) = rig.table.routes_to(BRIGHT)
    assert (b.value, b.rest, b.motion.to_json()) == (-0.5, 0.2, feel)
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: tune"]
    assert _land(rig, Command("tune", BRIGHT, {"source": LANE, "rest": None, "feel": None})).ok
    assert (b.rest, b.motion) == (None, None)
    assert _land(rig, Command("undo")).ok and _land(rig, Command("undo")).ok
    (b,) = rig.table.routes_to(BRIGHT)
    assert (b.value, b.rest) == (0.25, None)


def test_tune_refuses_a_cell_out_of_range_a_scale_that_is_no_meta_param_and_a_missing_row(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    for args in ({"depth": "deep"}, {"rest": 2.0}, {"scale": BRIGHT}, {"scale": "shape.1.scale"},
                 {"feel": {"mode": "wobble"}}, {"to_op": "fire"}):
        got = _land(rig, Command("tune", BRIGHT, {"source": LANE, **args}))
        assert not got.ok and got.refusal.code == "bad-value", args
    assert _land(rig, Command("tune", BRIGHT, {"source": LANE})).refusal.code == "bad-command"
    assert _land(rig, Command("tune", BRIGHT, {"source": "hand:3", "depth": 1})).refusal.code \
        == "refused"
    assert _routes(rig) == [(LANE, "push", 0.25, True)]


def test_tune_to_turn_drops_the_feel_and_gates_by_the_hands_clutch_and_back_lets_it_go(rig):
    yaw, spun = "hand:right.room.yaw", "shape.1.orientation.y"
    assert rig.reg[spun].wrap and not rig.reg[BRIGHT].wrap
    rig.table.add(Binding(yaw, spun, "position", 0.5, motion=DEFAULT_ROUTE_FEEL))
    assert _land(rig, Command("tune", spun, {"source": yaw, "to_op": "turn"})).ok
    (b,) = rig.table.routes_to(spun)
    assert (b.op, b.motion, b.when) == ("turn", None, "hand:right.grab")
    assert _land(rig, Command("tune", spun, {"source": yaw, "to_op": "position"})).ok
    assert (b.op, b.when) == ("position", None)
    rig.table.add(Binding(yaw, BRIGHT, "position", 0.5))           # no wrap: no turn
    assert _land(rig, Command("tune", BRIGHT, {"source": yaw, "to_op": "turn"})).refusal.code \
        == "bad-value"
    rig.table.add(Binding("lfo:0", "shape.1.orientation.x", "position", 0.5))   # no circle
    assert _land(rig, Command("tune", "shape.1.orientation.x", {"source": "lfo:0",
                                                               "to_op": "turn"})).refusal.code \
        == "bad-value"


def test_a_sleeping_row_beside_an_awake_one_is_named_by_whether_it_is_enabled(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.5, enabled=False))
    got = _land(rig, Command("tune", BRIGHT, {"source": LANE, "op": "push", "depth": 0.1}))
    assert got.refusal.code == "refused" and "enabled" in got.refusal.words
    assert _land(rig, Command("tune", BRIGHT, {"source": LANE, "op": "push", "enabled": False,
                                               "depth": 0.1})).ok
    assert sorted((b.enabled, b.value) for b in rig.table.routes_to(BRIGHT)) == [
        (False, 0.1), (True, 0.25)]


def test_a_row_whose_param_is_gone_is_still_edited_moved_and_taken_out(rig):
    rig.table.add(Binding(LANE, "gone.1.x", "push", 0.25))
    assert _land(rig, Command("route", "gone.1.x", {"source": LANE})).refusal.code == "no-param"
    assert _land(rig, Command("tune", "gone.1.x", {"source": LANE, "depth": 0.5})).ok
    assert _land(rig, Command("move", "gone.1.x", {"source": LANE, "to_target": BRIGHT})).ok
    assert _routes(rig) == [(LANE, "push", 0.5, True)]
    rig.table.add(Binding("hand:0", "gone.1.y", "push", 0.25))
    assert _land(rig, Command("unroute", "gone.1.y", {"source": "hand:0"})).ok


def test_move_retargets_a_route_and_moves_its_source_and_onto_a_taken_param_asks(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    assert _land(rig, Command("move", BRIGHT, {"source": LANE, "to_target": "shape.1.speed"})).ok
    assert [b.target for b in rig.table.routes()] == ["shape.1.speed"]
    assert _land(rig, Command("move", "shape.1.speed", {"source": LANE,
                                                        "to_source": "lfo:0"})).ok
    assert [b.source for b in rig.table.routes()] == ["lfo:0"]
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.5))
    got = _land(rig, Command("move", "shape.1.speed", {"source": "lfo:0", "to_target": BRIGHT}))
    assert got.ok and "question" in got.results[0]
    assert rig.table.owner(BRIGHT).source == "hand:0"
    assert _land(rig, Command("answer", got.results[0]["question"], {"choice": "replace"})).ok
    assert [(b.source, b.target) for b in rig.table.routes()] == [("lfo:0", BRIGHT)]
    assert _land(rig, Command("move", BRIGHT, {"source": "lfo:0", "to_target": "nope.1"})) \
        .refusal.code == "no-param"
    assert _land(rig, Command("move", BRIGHT, {"source": "lfo:0"})).refusal.code == "bad-command"


def test_a_desk_row_moved_onto_a_param_the_referee_refuses_it_is_refused(rig):
    desk = next(b for b in rig.table.desk() if b.scheme == "cc")
    held_only = next(p.id for p in rig.reg if rig.table.refusal(replace(desk, target=p.id)))
    was = desk.target
    got = _land(rig, Command("move", was, {"source": desk.source, "to_target": held_only}))
    assert got.refusal.code == "refused" and desk.target == was


def test_unmap_takes_a_desk_row_of_the_patch_out_in_one_step_and_move_retargets_one(rig):
    desk = next(b for b in rig.table.desk())
    was = [x.to_json() for x in rig.table.desk()]
    _frame(rig, SETTLE)
    before = len(labels(rig))
    got = _land(rig, Command("move", desk.target, {"source": desk.source, "to_target": BRIGHT}))
    assert got.ok and desk.target == BRIGHT
    assert _land(rig, Command("unmap", BRIGHT, {"source": desk.source}), label="unmap").ok
    assert desk not in rig.table.bindings
    _frame(rig, SETTLE)
    assert labels(rig)[before:][-1] == "panel: unmap"
    assert _land(rig, Command("unmap", BRIGHT, {"source": desk.source})).refusal.code == "refused"
    assert _land(rig, Command("undo")).ok and _land(rig, Command("undo")).ok
    assert [x.to_json() for x in rig.table.desk()] == was


def test_the_table_verbs_read_from_json_and_name_what_they_need():
    assert Command.from_json({"verb": "route", "id": BRIGHT}) == Command("route", BRIGHT)
    assert Command.from_json({"verb": "route", "id": BRIGHT, "source": 3}).code == "bad-command"
    assert Command.from_json({"verb": "unroute", "id": BRIGHT}).code == "bad-command"
    assert Command.from_json({"verb": "enable", "id": BRIGHT, "source": LANE}).code == "bad-command"
    for verb in ("move", "tune", "unmap"):
        assert Command.from_json({"verb": verb, "id": BRIGHT}).code == "bad-command"
    assert Command.from_json({"verb": "move", "id": BRIGHT, "source": LANE,
                              "to_target": 3}).code == "bad-command"


# ---- the reads ----


def test_rows_say_a_route_a_desk_control_and_a_switched_off_route_in_the_panels_words(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.5))
    rig.table.bindings.append(Binding("cc:0:48", BRIGHT, "abs", layer="global"))
    got = rig.api.rows(rig.panel, [BRIGHT])[BRIGHT]
    (route,) = got["routes"]
    assert route["source"] == LANE and route["enabled"] and "+0.5" in route["words"]
    assert "cc:0:48" in [r["source"] for r in got["meta"]]
    assert all(r["words"] for r in got["desk"] + got["meta"]) and got["macros"] == []
    rig.table.enable(rig.table.routes_to(BRIGHT)[0], False)
    assert not rig.api.rows(rig.panel, [BRIGHT])[BRIGHT]["routes"][0]["enabled"]
    assert rig.api.rows(rig.panel, "nope").code == "bad-command"


def test_rows_name_a_desk_rows_control_and_op_a_meta_rows_layer_and_the_sinks(rig):
    rig.table.add(Binding("cc:5:77", BRIGHT, "set", 0.5))
    rig.table.bindings.append(Binding("cc:5:78", BRIGHT, "abs", layer="global"))
    rig.table.bindings.append(Binding(f"param:{BRIGHT}", "bridge:3", "send", enabled=False))
    got = rig.api.rows(rig.panel, [BRIGHT])[BRIGHT]
    (desk,) = [r for r in got["desk"] if r["source"] == "note:0:94"]
    assert (desk["words"], desk["name"], desk["op_words"]) == ("B16", "B16 (▲)", "step +3")
    meta = {r["source"]: r for r in got["meta"]}
    assert (meta["cc:5:77"]["layer"], meta["cc:5:77"]["op_words"]) == (None, "set 0.5")
    assert meta["cc:5:78"]["layer"] == "global"
    assert got["sinks"] == [{"target": "bridge:3", "enabled": False}]


def test_rows_on_a_deck_with_a_learn_and_no_router_read_the_learns_table(rig):
    rig.table.add(Binding("cc:5:77", BRIGHT, "set", 0.5))
    deck = NS(reg=rig.reg, learn=NS(table=rig.table), router=None, table=None)
    api = surface.Surface(deck=deck)
    panel = api.hello("panel", role=surface.PANEL)
    got = api.rows(panel, [BRIGHT])[BRIGHT]
    assert "cc:5:77" in [r["source"] for r in got["desk"] + got["meta"]]


def test_a_source_is_named_as_its_adapter_names_it_and_one_the_deck_lacks_is_none(rig):
    names = rig.control.lst.chain.band_names
    assert rig.api.source(rig.panel, lane=0) == {"source": "lane@analyzer:0", "name": names[0]}
    assert rig.api.source(rig.panel, LANE)["name"] == names[1]
    assert rig.api.source(rig.panel, lane=len(names)) is None
    rig.api.control = None
    assert rig.api.source(rig.panel, lane=0) is None


def test_matching_reads_ids_by_their_form_and_wires_where_a_node_goes(rig):
    assert rig.api.matching(rig.panel, r"shape\.[0-9]+\.faces") == ["shape.1.faces"]
    assert rig.api.matching(rig.panel, "(").code == "bad-command"
    assert {"node": "scene", "port": "geometry"} in rig.api.wires(rig.panel, "shape.1")
    assert rig.api.wires(rig.panel, "nothing.9") == []


# ---- the pattern swatches ----


class Swatches:
    """The renderer's pattern swatches, as far as a picture's ask reaches."""

    pattern_error = "patterns.glsl:3:\n  'x' undeclared"

    def __init__(self):
        self.of = None

    def want_swatches(self, name):
        self.of = name

    def swatch(self, mode, name=None):
        return NS(glo=40 + mode) if name == self.of and mode < 2 else None


def test_a_swatch_is_its_nodes_while_asked_for_and_the_shaders_error_is_one_line():
    rend = Swatches()
    api = surface.Surface(deck=NS(reg={}, table=None, renderer=rend))
    me = api.hello("panel", role=surface.PANEL)
    assert api.picture(me, "swatch", "pattern.2:1") is None        # not asked for: another's
    assert api.ask_pictures(me, "swatch", ["pattern.2:0", "pattern.2:1"]) is None
    assert rend.of == "pattern.2"
    assert api.picture(me, "swatch", "pattern.2:1") == {"glo": 41, "uv0": (0.0, 1.0),
                                                        "uv1": (1.0, 0.0)}
    assert api.picture(me, "swatch", "pattern.2:5") is None and \
        api.picture(me, "swatch", "pattern.2") is None
    assert api.render_error(me, "pattern") == "patterns.glsl:3: 'x' undeclared"
    assert api.render_error(me, "faces").code == "bad-command"


# ---- a row's gate ----

HAND = "hand:right.y"
PINCH = "hand:right.pinch.index"


def _hand_gates(r):
    """The hands' lanes published as the tracker publishes them: names, labels, gates."""
    from hyperspace import hands
    lay = hands.Layout(hands.HandSettings.from_config({}).axes)
    ro = r.deck.router
    ro.names["hand"], ro.labels["hand"], ro.gates["hand"] = lay.index, lay.names, lay.gates
    return lay


def test_gate_puts_a_switch_on_a_route_in_one_undo_step_and_undo_takes_it_off(rig):
    lay = _hand_gates(rig)
    rig.table.add(Binding(HAND, BRIGHT, "position", 1.0))
    _frame(rig, SETTLE)
    before = len(labels(rig))
    reply = _land(rig, Command("gate", BRIGHT, {"source": HAND, "when": PINCH}), label="gate")
    assert reply.ok and reply.results[0]["rows"] == 1
    assert rig.table.routes_to(BRIGHT)[0].when == PINCH
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: gate"]
    assert _land(rig, Command("undo")).ok
    assert rig.table.routes_to(BRIGHT)[0].when is None
    rig.table.routes_to(BRIGHT)[0].when = f"hand:{lay.index['right.pinch.index']}"
    assert _land(rig, Command("gate", BRIGHT, {"source": HAND})).ok      # no switch: ungated
    assert rig.table.routes_to(BRIGHT)[0].when is None


def test_a_gate_no_source_offers_or_on_no_route_is_refused(rig):
    _hand_gates(rig)
    rig.table.add(Binding(HAND, BRIGHT, "position", 1.0))
    for when in ("hand:right.y", "hand:right.pinch.nope", LANE):
        got = _land(rig, Command("gate", BRIGHT, {"source": HAND, "when": when}))
        assert got.refusal.code == "bad-value", when
    assert _land(rig, Command("gate", BRIGHT, {"source": LANE, "when": PINCH})).refusal.code \
        == "refused"
    assert _land(rig, Command("gate", BRIGHT, {"source": HAND, "when": PINCH}), dry=True).ok
    assert rig.table.routes_to(BRIGHT)[0].when is None
    t = rig.api.hello("telephone")
    assert _land(rig, Command("gate", BRIGHT, {"source": HAND, "when": PINCH}), by=t).refusal.code \
        == "role"


def test_rows_say_a_routes_gate_by_its_switchs_name_and_gates_list_the_switches(rig):
    lay = _hand_gates(rig)
    rig.table.add(Binding(HAND, BRIGHT, "position", 1.0, when=f"hand:{lay.index[PINCH[5:]]}"))
    (route,) = rig.api.rows(rig.panel, [BRIGHT])[BRIGHT]["routes"]
    assert route["scheme"] == "hand" and route["when"] == f"hand:{lay.index[PINCH[5:]]}"
    assert route["gate"] == PINCH
    gates = rig.api.gates(rig.panel, "hand")
    assert gates[0] == {"source": "hand:left.pinch.index", "name": "L ind"}
    assert {"source": "hand:right.grab", "name": "R grab"} in gates
    assert rig.api.gates(rig.panel, "lfo") == [] and rig.api.gates(rig.panel, 3).code == "bad-command"


def test_a_hands_node_ghosts_error_is_its_own_words():
    rend = NS(made_ghosts=lambda: {"hands.1": NS(error="ghost: RuntimeError: no\nGL")})
    api = surface.Surface(deck=NS(reg={}, table=None, renderer=rend))
    me = api.hello("panel", role=surface.PANEL)
    assert api.render_error(me, "ghost:hands.1") == "ghost: RuntimeError: no\nGL"
    assert api.render_error(me, "ghost:hands.2") == ""


# ---- the macros and the modifiers ----


def test_a_macros_label_and_subscribers_are_edited_one_undo_step_each(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    _frame(rig, SETTLE)
    before, serial = len(labels(rig)), rig.table.macros_serial
    assert _land(rig, Command("label_macro", "macro.1", {"label": "heat"}), label="name").ok
    got = _land(rig, Command("add_sub", "macro.1", {"base": "shape.1.scale", "lo": 0.2, "hi": 0.8}),
                label="base")
    assert got.ok and got.results[0]["at"] == 0
    assert _land(rig, Command("add_sub", "macro.1", {"route": [LANE, BRIGHT]}), label="depth").ok
    assert _land(rig, Command("edit_sub", "macro.1", {"at": 0, "hi": 0.9}), label="edit").ok
    m = rig.table.macros["macro.1"]
    assert m.label == "heat" and [(s.base, s.depth, s.lo, s.hi) for s in m.subs] == [
        ("shape.1.scale", None, 0.2, 0.9), (None, (LANE, BRIGHT), 0.0, 1.0)]
    assert _land(rig, Command("remove_sub", "macro.1", {"at": 1}), label="drop").ok
    assert len(m.subs) == 1 and rig.table.macros_serial > serial
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == [f"panel: {x}" for x in ("name", "base", "depth", "edit", "drop")]
    for _ in range(5):
        assert _land(rig, Command("undo")).ok
    assert rig.table.macros.get("macro.1") is None or not rig.table.macros["macro.1"].subs


def test_a_subscriber_on_a_meta_param_a_missing_route_or_place_is_refused(rig):
    assert _land(rig, Command("add_sub", "macro.1", {"base": "output.dim"})).refusal.code \
        == "refused"
    assert _land(rig, Command("add_sub", "macro.1", {"route": [LANE, BRIGHT]})).refusal.code \
        == "refused"
    assert _land(rig, Command("add_sub", "macro.1", {"base": "nope.1"})).refusal.code == "no-param"
    assert _land(rig, Command("edit_sub", "macro.1", {"at": 0, "lo": 0.1})).refusal.code \
        == "bad-value"
    assert _land(rig, Command("label_macro", BRIGHT, {"label": "x"})).refusal.code == "bad-command"
    assert not rig.table.macros.get("macro.1")


def test_a_modifier_is_added_rewired_and_removed_one_undo_step_each(rig):
    _frame(rig, SETTLE)
    before = len(labels(rig))
    got = _land(rig, Command("add_modifier", "scale", {"inputs": [LANE], "params": {"mul": 2.0}}),
                label="add")
    assert got.ok
    mid = got.results[0]["id"]
    assert rig.table.modifier(mid).inputs == (LANE,) and rig.reg[f"{mid}.mul"].value == 2.0
    assert _land(rig, Command("modifier_input", mid, {"at": 0, "source": "lfo:0"}),
                 label="input").ok
    assert rig.table.modifier(mid).inputs == ("lfo:0",)
    assert _land(rig, Command("modifier_input", mid, {"at": 0, "source": "lfo:0"})).refusal.code \
        == "refused"
    assert _land(rig, Command("remove_modifier", mid), label="drop").ok
    assert rig.table.modifier(mid) is None and not rig.reg.group("mod")
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: add", "panel: input", "panel: drop"]
    assert _land(rig, Command("undo")).ok
    assert rig.table.modifier(mid).inputs == ("lfo:0",)


def test_a_modifier_of_no_kind_bad_params_or_none_by_that_id_is_refused(rig):
    for cmd in (Command("add_modifier", "wobble"),
                Command("add_modifier", "scale", {"params": {"bend": 1.0}}),
                Command("add_modifier", "scale", {"inputs": [LANE, LANE]}),
                Command("modifier_input", "mod.9", {"at": 0}),
                Command("remove_modifier", "mod.9")):
        got = _land(rig, cmd)
        assert not got.ok and got.refusal.code in ("bad-value", "refused"), cmd
    assert rig.table.modifiers == ()


def test_a_modifier_is_added_with_its_params_clamped_to_their_kinds_range_and_says_so(rig):
    got = _land(rig, Command("add_modifier", "scale",
                             {"inputs": [LANE], "params": {"mul": 9.0, "offset": -5, "clamp": 3}}))
    mid = got.results[0]["id"]
    assert got.results[0]["notes"] == ["mul 9 is clamped to 4, inside -4…4",
                                       "offset -5 is clamped to -1, inside -1…1",
                                       "clamp 3 is clamped to 1, inside 0…1"]
    assert rig.table.modifier(mid).params == {"mul": 4.0, "offset": -1.0, "clamp": 1.0}
    assert rig.reg[f"{mid}.mul"].value == 4.0
    mid = _land(rig, Command("add_modifier", "combine", {"params": {"how": 9}})).results[0]["id"]
    assert rig.table.modifier(mid).params["how"] == 4.0


# ---- the routing read and the sinks ----


def test_the_routing_read_gives_each_route_its_cells_and_where_its_source_is_offered(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25, rest=0.3, when=None))
    rig.table.set_macros({"macro.1": {"label": "heat", "subs": [
        {"depth": {"source": LANE, "target": BRIGHT}, "from": 0.0, "to": 1.0},
        {"base": "shape.1.scale", "from": 0.2, "to": 0.8}]}}, rig.reg)
    got = rig.api.routing(rig.panel)
    (r,) = got["routes"]
    assert (r["source"], r["target"], r["op"], r["depth"], r["rest"], r["enabled"]) == (
        LANE, BRIGHT, "push", 0.25, 0.3, True)
    assert r["exists"] and r["modulatable"] and r["scaled"] == ["macro.1"]
    assert r["label"] == rig.reg[BRIGHT].label and r["words"]
    assert got["sources"][r["at_source"]][0] == LANE
    assert got["macros"]["macro.1"] == {"label": "heat", "subs": [
        {"base": None, "route": [LANE, BRIGHT], "lo": 0.0, "hi": 1.0, "window": False,
         "range": {k: f"macro.1.s1.{k}" for k in ("lo", "hi", "center", "width")}},
        {"base": "shape.1.scale", "route": None, "lo": 0.2, "hi": 0.8, "window": False,
         "range": {k: f"macro.1.s2.{k}" for k in ("lo", "hi", "center", "width")}}]}
    assert set(got["macros"]) >= {f"macro.{k}" for k in range(1, 9)}
    assert got["modifiers"] == [] and got["shared"] == {}


def test_the_routing_read_gives_a_modifier_its_inputs_params_and_lane(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))      # a row names the lane: it is offered
    mid = _land(rig, Command("add_modifier", "scale", {"inputs": [LANE]})).results[0]["id"]
    (m,) = rig.api.routing(rig.panel)["modifiers"]
    assert (m["id"], m["kind"], m["inputs"], m["address"]) == (mid, "scale", [LANE], "mod:1")
    assert {p["pid"] for p in m["params"]} >= {f"{mid}.mul", f"{mid}.offset"}
    offered = [a for a, _ in rig.api.routing(rig.panel)["mod_sources"] if a != m["address"]]
    assert offered[m["at_inputs"][0]] == LANE


def test_a_smooth_modifiers_feel_in_the_routing_read_follows_its_params_as_they_move(rig):
    mid = _land(rig, Command("add_modifier", "smooth", {"inputs": [LANE]})).results[0]["id"]
    assert rig.api.routing(rig.panel)["modifiers"][0]["feel"]["atk"] == pytest.approx(0.05)
    rig.reg[f"{mid}.attack"].set(1.5)
    rig.reg[f"{mid}.release"].set(2.0)
    (m,) = rig.api.routing(rig.panel)["modifiers"]
    assert (m["feel"]["atk"], m["feel"]["rel"]) == (pytest.approx(1.5), pytest.approx(2.0))
    rig.reg[f"{mid}.spring"].set(True)
    assert rig.api.routing(rig.panel)["modifiers"][0]["feel"]["mode"] == "spring"


def test_a_base_subscriber_added_with_no_ends_starts_where_its_param_sits(rig):
    rig.reg["shape.1.scale"].set_norm(0.4)
    assert _land(rig, Command("add_sub", "macro.1", {"base": "shape.1.scale"})).ok
    (s,) = rig.table.macros["macro.1"].subs
    assert (s.base, s.lo, s.hi) == ("shape.1.scale", pytest.approx(0.4), 1.0)


def test_a_sink_row_is_switched_and_taken_out_writing_the_file_one_meta_step_each(rig):
    row = rig.learn.learn_sink(BRIGHT, "bridge:2")
    _frame(rig, SETTLE)
    (s,) = [x for x in rig.api.routing(rig.panel)["sinks"] if x["target"] == "bridge:2"]
    assert s["enabled"] and s["source"] == row.source
    assert _land(rig, Command("enable", "bridge:2", {"source": row.source, "on": False})).ok
    assert not row.enabled
    assert _land(rig, Command("unroute", "bridge:2", {"source": row.source})).ok
    assert row not in rig.table.sinks(enabled=False)
    _frame(rig, SETTLE)
    steps = [x.label for x in rig.meta_undo.stack]
    assert [x for x in steps if x.startswith("panel: ")] == ["panel: rows", "panel: rows"]
    assert steps[-2:] == ["panel: rows", "panel: rows"]


def test_two_sink_rows_on_one_port_are_refused_and_a_sink_edit_keeps_the_loads_notes(rig):
    row = rig.learn.learn_sink(BRIGHT, "bridge:2")
    twin = Binding(row.source, row.target, row.op, enabled=False)
    rig.table.bindings.append(twin)
    got = _land(rig, Command("unroute", "bridge:2", {"source": row.source}))
    assert got.refusal.code == "refused" and "sink rows" in got.refusal.words
    rig.table.bindings.remove(twin)
    rig.table.dropped = [(Binding("hand:9", BRIGHT, "push", 0.1), "dropped at load")]
    assert _land(rig, Command("enable", "bridge:2", {"source": row.source, "on": False})).ok
    assert len(rig.api.routing(rig.panel)["dropped"]) == 1        # the load's note stands


def test_a_deck_with_no_table_reads_every_part_empty():
    deck = NS(reg=None, router=None, table=None)
    got = rows.routing(NS(deck_of=lambda by: deck), None)
    assert got["mod_sources"] == [] and all(not v for k, v in got.items() if k != "notes")
    assert got["notes"] == {"dropped": [], "table": [], "loops": []}


def test_the_routing_read_says_the_loads_refusals_the_tables_notes_and_the_loops_kept_off(rig):
    rig.table.set_routes([Binding("lfo:0", "lfo.2.rate", "push", 0.5),
                          Binding("lfo:1", "lfo.1.depth", "push", 0.5)])
    rig.table.dropped = [(Binding("hand:9", BRIGHT, "push", 0.1), "taken by R height")]
    rig.table.notes = ["moved a row onto shape.1.bright"]
    got = rig.api.routing(rig.panel)["notes"]
    assert got["dropped"] == [f"hand:9 → {BRIGHT}: taken by R height"]
    assert got["table"] == ["moved a row onto shape.1.bright"]
    assert got["loops"] == list(rig.deck.router.modgraph_notes) and len(got["loops"]) == 1
    assert "lfo:1 → lfo.1.depth is off" in got["loops"][0]
