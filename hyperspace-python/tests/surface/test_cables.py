"""GRAPH's cables through the control API: a cable verb names pins or a cable
of the client's last graph read, lands through the edit layer as one undo
step labelled with its client, is refused whole in the edit layer's words,
writes nothing dry or under a stale epoch, and asks the engine's route
questions where a param is taken or a pair's poles have rows."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import ddjflx4, devices, surface, undo
from hyperspace.learn import KEEP_BOTH
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.learns import desk_profile

BRIGHT = "shape.1.bright"
LANE = "out:lane@analyzer:1"
PICTURE = "wire:scene>output.all/image"
PAIR = "out:pair:hat.N/hat.S"    # the factory table's hat rows are on its poles


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    r.api.graph(r.panel)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _land(r, *commands, by=None, dry=False, epoch=None, label=""):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), label, epoch, dry), by)


def _connect(src, dst, **args):
    return Command("connect", dst, {"from": src, **args})


def _sources(r, pid=BRIGHT):
    return [b.source for b in r.table.routes_to(pid)]


def _rows(r):
    return [b.to_json() for b in r.table.bindings]


def _doc(r):
    return r.loaded_patch.graph.doc


def test_a_cable_into_a_mod_pin_lands_a_route_as_one_step_that_undoes_it(rig):
    got = _land(rig, _connect(LANE, f"mod:{BRIGHT}"), label="connect lane 1 → Brightness")
    assert got.ok, got.refusal
    assert _sources(rig) == ["lane@analyzer:1"]
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: connect lane 1 → Brightness"
    assert rig.undo.undo() and _sources(rig) == []


def test_either_end_first_is_the_same_cable(rig):
    assert _land(rig, _connect(f"mod:{BRIGHT}", LANE)).ok
    assert _sources(rig) == ["lane@analyzer:1"]


def test_a_cable_the_edit_layer_refuses_is_said_in_its_words_and_lands_nothing(rig):
    before, depth = _rows(rig), len(rig.undo.stack)
    got = _land(rig, _connect("out:hand:right.y", f"base:{BRIGHT}"))
    assert not got.ok and got.refusal.code == "refused"
    assert got.refusal.words == "a hand sets no base; aim at mod"
    _frame(rig, SETTLE)
    assert _rows(rig) == before and len(rig.undo.stack) == depth


def test_dry_and_a_stale_epoch_write_nothing(rig):
    before = _rows(rig)
    got = _land(rig, _connect(LANE, f"mod:{BRIGHT}"), dry=True)
    assert got.ok and got.dry and _rows(rig) == before
    stale = _land(rig, _connect(LANE, f"mod:{BRIGHT}"), epoch=rig.api.epoch_of(rig.deck) + 1)
    assert not stale.ok and stale.refusal.code == "stale-epoch" and _rows(rig) == before


def test_a_cable_onto_a_performed_param_asks_and_replace_lands_it_as_the_answers_step(rig):
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.25))
    _frame(rig, SETTLE)
    before = _rows(rig)
    got = _land(rig, _connect(LANE, f"mod:{BRIGHT}"))
    assert got.ok and "question" in got.results[0]
    (q,) = rig.api.asked.open.values()
    assert q.kind == "replace" and q.asker == rig.panel.id
    assert q.detail["target"] == BRIGHT and q.detail["asks"].startswith("lane 1")
    assert _rows(rig) == before                       # nothing moved while it asks
    assert rig.deck.learn.held                        # no source completes a learn meanwhile
    other = rig.api.hello("panel", role=surface.PANEL)
    assert _land(rig, Command("answer", q.id, {"choice": "replace"}), by=other).ok
    assert _sources(rig) == ["lane@analyzer:1"] and not rig.deck.learn.held
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == f"{other.id}: replace {BRIGHT}"
    assert rig.undo.undo() and _sources(rig) == ["hand:0"]


def test_a_cables_end_moved_onto_a_performed_param_asks_and_replace_moves_the_row_there(rig):
    speed = rig.table.add(Binding("hand:1", "shape.1.speed", "position"))
    holder = rig.table.add(Binding("hand:0", BRIGHT, "position"))
    _frame(rig, SETTLE)
    rig.api.graph(rig.panel)
    got = _land(rig, _connect("mod:shape.1.speed", f"mod:{BRIGHT}"))
    assert got.ok and "question" in got.results[0]
    assert speed.target == "shape.1.speed" and rig.table.owner(BRIGHT) is holder
    assert _land(rig, Command("answer", got.results[0]["question"], {"choice": "replace"})).ok
    assert speed.target == BRIGHT and holder not in rig.table.bindings


def test_a_cable_from_a_pair_whose_poles_have_rows_asks_the_pairs_question(rig):
    got = _land(rig, _connect(PAIR, f"mod:{BRIGHT}"))
    assert got.ok and "question" in got.results[0]
    (q,) = rig.api.asked.open.values()
    assert q.kind == "pair" and q.detail["target"] == BRIGHT
    assert rig.table.owner(BRIGHT) is None
    assert _land(rig, Command("answer", q.id, {"choice": KEEP_BOTH})).ok
    assert rig.table.owner(BRIGHT).source == PAIR.partition(":")[2]


def test_a_client_that_asked_to_be_refused_is_refused_rather_than_asked(rig):
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.25))
    _frame(rig, SETTLE)
    rig.panel.refuse_questions = True
    got = _land(rig, _connect(LANE, f"mod:{BRIGHT}"))
    assert not got.ok and got.refusal.code == "would-ask"
    assert rig.api.asked.open == {}


def test_a_cable_verb_is_a_batch_of_its_own_and_the_performers_have_none(rig):
    mixed = _land(rig, Command("set", BRIGHT, {"norm": 0.2}), _connect(LANE, f"mod:{BRIGHT}"))
    assert not mixed.ok and mixed.refusal.code == "bad-command"
    t = rig.api.hello("telephone")
    got = _land(rig, _connect(LANE, f"mod:{BRIGHT}"), by=t)
    assert not got.ok and got.refusal.code == "role"


def test_disconnect_takes_a_route_out_and_refuses_the_meta_controllers_rows(rig):
    assert _land(rig, _connect(LANE, f"mod:{BRIGHT}")).ok
    view = rig.api.graph(rig.panel)
    route = next(c for c in view.cables if c.kind == "route" and c.dst_port == f"mod:{BRIGHT}")
    assert _land(rig, Command("disconnect", route.id)).ok and _sources(rig) == []
    setter = next(c for c in view.cables if c.kind == "setter" and c.ref.meta)
    before = _rows(rig)
    got = _land(rig, Command("disconnect", setter.id))
    assert not got.ok and got.refusal.words.endswith("is the meta controller's: "
                                                     "edit it in machine.json, meta.desk")
    assert _rows(rig) == before
    gone = _land(rig, Command("disconnect", "route:nope>nothing"))
    assert not gone.ok and gone.refusal.code == "no-node"


def test_a_modifier_goes_into_a_route_and_not_onto_a_desk_row(rig):
    assert _land(rig, _connect(LANE, f"mod:{BRIGHT}")).ok
    view = rig.api.graph(rig.panel)
    route = next(c for c in view.cables if c.kind == "route")
    _frame(rig, SETTLE)
    assert _land(rig, Command("insert_modifier", route.id, {"kind": "smooth"})).ok
    (m,) = rig.table.modifiers
    assert m.inputs == ("lane@analyzer:1",) and _sources(rig) == [m.address]
    _frame(rig, SETTLE)
    assert rig.undo.undo() and _sources(rig) == ["lane@analyzer:1"]
    setter = next(c for c in view.cables if c.kind == "setter")
    got = _land(rig, Command("insert_modifier", setter.id, {"kind": "smooth"}))
    assert not got.ok and got.refusal.words == "a modifier goes onto a route or a modifier's input"


def test_a_picture_cables_delete_lands_the_section_as_one_step(rig):
    before = _doc(rig)
    got = _land(rig, Command("disconnect", PICTURE), label="delete cable")
    assert got.ok, got.refusal
    assert {"from": "scene", "to": "output.all.image"} not in _doc(rig).get("wires", [])
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: delete cable"
    rig.undo.undo()
    assert _doc(rig) == before


def test_a_picture_cables_verbs_refuse_in_the_edit_layers_words_and_wait_while_a_step_is_held(rig):
    before = _doc(rig)
    put = _land(rig, Command("put_onto", PICTURE, {"node": "shape.1"}))
    assert not put.ok and put.refusal.words.startswith("Shape 1 makes geometry, not a picture")
    deep = _land(rig, Command("depth", PICTURE, {"depth": 0.5}))
    assert not deep.ok and "only a field into a knob takes one" in deep.refusal.words
    assert _doc(rig) == before
    undo.keep_open("a dial held", rig.undo)
    held = _land(rig, Command("disconnect", PICTURE))
    assert not held.ok and held.refusal.code == "busy"


def test_a_new_voice_into_a_param_is_added_and_routed_in_one_step(rig):
    bank = rig.deck.router.lfos
    ids = bank.ids()
    got = _land(rig, Command("connect", f"mod:{BRIGHT}", {"new": "lfo"}), label="add LFO")
    assert got.ok, got.refusal
    k = int(got.results[0]["node"].removeprefix("lfo."))
    assert bank.ids() == [*ids, k]
    assert rig.deck.router.lane(rig.table.owner(BRIGHT).source) == ("lfo", k - 1)
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: add LFO"
    assert rig.undo.undo() and bank.ids() == ids and rig.table.owner(BRIGHT) is None


def test_the_reads_say_where_a_node_may_not_go_and_what_a_stub_offers(rig):
    onto = rig.api.onto_refusals(rig.panel)
    assert PICTURE not in onto
    assert onto["wire:shape.1>scene/geometry"].endswith("a node goes onto a picture cable")
    choices = {c[0]: c[3] for c in rig.api.land_choices(rig.panel, LANE, "render:shape.1")}
    assert choices["mod:shape.1.form"] is None
    assert choices["base:shape.1.form"] == "an analyzer sets no base; aim at mod"
    t = rig.api.hello("telephone")
    assert rig.api.onto_refusals(t).code == "role"


def test_a_new_voice_into_a_param_no_voice_may_drive_is_refused_and_adds_nothing(rig):
    bank = rig.deck.router.lfos
    ids = bank.ids()
    fixed = next(p.id for p in rig.reg if not p.modulatable and not p.alias)
    for dry in (True, False):
        got = _land(rig, Command("connect", f"mod:{fixed}", {"new": "lfo"}), dry=dry)
        assert not got.ok and got.refusal.code == "refused"
    assert bank.ids() == ids


def test_a_picture_node_onto_a_route_is_refused_in_words(rig):
    assert _land(rig, _connect(LANE, f"mod:{BRIGHT}")).ok
    route = next(c for c in rig.api.graph(rig.panel).cables if c.kind == "route")
    got = _land(rig, Command("put_onto", route.id, {"node": "acid.1"}))
    assert not got.ok and got.refusal.words == "acid.1 goes onto a picture cable, not a route"


def _flx4(rig, role):
    """An FLX4 listed as `role`, second to the APC40, as the engine's registry holds it."""
    rig.table.midi_roles = ("apc40", role)
    ctx = devices.Context(reg=rig.reg, table=rig.table)
    desk = devices.MidiDevice(role, {"profile": "ddj-flx4"}, ctx, io=NS(on=True, error="", profile=ddjflx4))
    rig.api.devices = devices.DeviceRegistry(devices=[desk], ctx=ctx)


@pytest.mark.parametrize("role", ["ddj-flx4", "ddj-flx4-2"])
def test_a_cable_and_a_bind_from_an_flx4_knob_read_it_as_14_bit(rig, role):
    _flx4(rig, role)
    knob = f"cc@{role}:6:23"
    got = _land(rig, _connect(f"out:{knob}", f"base:{BRIGHT}"))
    assert got.ok, got.refusal
    got = _land(rig, Command("bind", "shape.1.scale", {"source": f"cc@{role}:6:24"}))
    assert got.ok, got.refusal
    ops = {b.source: b.op for b in rig.table.bindings if b.device == role}
    assert ops == {knob: "abs14", f"cc@{role}:6:24": "abs14"}


def test_a_bare_address_is_read_by_the_tables_own_profile_with_no_desk_listed(rig):
    rig.table.profile = "ddj-flx4"
    assert desk_profile("cc:6:23", rig.table, None) is ddjflx4
    assert desk_profile("cc@nobody:6:23", rig.table, None) is None


def test_a_knob_re_cabled_while_its_desk_is_not_listed_keeps_its_ring(rig):
    rig.table.midi_roles = ("apc40",)
    knob = "cc@apc40-2:0:16"        # a second APC40's device knob, saved and not plugged in
    rig.table.bindings.append(Binding(knob, "shape.1.scale", "abs", layer="preset",
                                      feedback="ring", ring=2))
    rig.table.redraw_serial = getattr(rig.table, "redraw_serial", 0) + 1
    _frame(rig, SETTLE)
    rig.api.graph(rig.panel)
    got = _land(rig, _connect(f"out:{knob}", f"base:{BRIGHT}"))
    assert got.ok, got.refusal
    assert next(b.feedback for b in rig.table.bindings if b.source == knob and b.target == BRIGHT) == "ring"
