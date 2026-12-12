"""The binding table through the control API: a panel adds a route, takes it
out and switches it, each through the table's own doors in one undo step;
what drives a param and a source's name are read in the panel's words; a
performer may send none of the table's verbs. Beside them, the reads a page
asks of the params and the graph by shape, and the pattern swatches as
pictures by name."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command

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


def test_route_onto_a_performed_param_is_refused_and_a_dry_route_adds_nothing(rig):
    assert _land(rig, Command("route", BRIGHT, {"source": LANE}), dry=True).ok
    assert _routes(rig) == []
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.25))
    reply = _land(rig, Command("route", BRIGHT, {"source": LANE}))
    assert reply.refusal.code == "refused" and "one performer" in reply.refusal.words
    assert [b.source for b in rig.table.routes_to(BRIGHT)] == ["hand:0"]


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


def test_enable_switches_a_route_and_waking_one_on_a_taken_param_is_refused(rig):
    rig.table.add(Binding(LANE, BRIGHT, "push", 0.25))
    assert _land(rig, Command("enable", BRIGHT, {"source": LANE, "on": False})).ok
    assert _routes(rig) == [(LANE, "push", 0.25, False)]
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.5))
    reply = _land(rig, Command("enable", BRIGHT, {"source": LANE, "on": True}))
    assert reply.refusal.code == "refused"
    assert (LANE, "push", 0.25, False) in _routes(rig)
    assert _land(rig, Command("enable", BRIGHT, {"source": "hand:0", "on": "yes"})).refusal.code \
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
                Command("enable", BRIGHT, {"source": LANE, "on": True})):
        assert _land(rig, cmd, by=t).refusal.code == "role"
    assert _routes(rig) == []


def test_a_table_verb_writes_no_param_and_its_change_is_a_table_event(rig):
    seq = rig.api.watched.seq
    _land(rig, Command("route", BRIGHT, {"source": LANE}))
    _frame(rig)
    kinds = [e["kind"] for e in rig.api.events(seq)["events"]]
    assert "written" not in kinds and "table" in kinds


def test_the_table_verbs_read_from_json_and_name_what_they_need():
    assert Command.from_json({"verb": "route", "id": BRIGHT}) == Command("route", BRIGHT)
    assert Command.from_json({"verb": "route", "id": BRIGHT, "source": 3}).code == "bad-command"
    assert Command.from_json({"verb": "unroute", "id": BRIGHT}).code == "bad-command"
    assert Command.from_json({"verb": "enable", "id": BRIGHT, "source": LANE}).code == "bad-command"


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
