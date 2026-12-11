"""A batch through the control API: landed whole or refused whole in the
engine's words, as one undo step labelled with its client; dry runs,
compare-and-set and the graph epoch."""

from __future__ import annotations

import pytest
from support.undo import boot, labels, settle

from hyperspace import lfo, surface, undo, writes
from hyperspace.deck import Deck, MetaController
from hyperspace.routing import Binding
from hyperspace.surface import Batch, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    yield r
    undo.install(None)


def _one(s, client, *cmds, **kw):
    return s.land(Batch(client.id, tuple(cmds), **kw), client)


def _set(pid, **args):
    return Command("set", pid, args)


def test_set_by_norm_value_choice_and_on_lands_and_says_all_three_forms(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    reply = _one(s, t, _set("shape.1.bright", norm=0.25), _set("shape.1.speed", value=0.5),
                 _set("shape.1.form", choice="Cube"), _set("shape.1.plane.XY", on=False))
    assert reply.ok, reply.refusal
    bright, speed, form, plane = reply.results
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.25)
    assert bright["norm"] == pytest.approx(0.25) and bright["text"] == rig.reg["shape.1.bright"].text()
    assert "detent" in bright and "value" in bright
    assert speed["value"] == pytest.approx(rig.reg["shape.1.speed"].base)
    assert form["choice"] == "Cube" and rig.reg["shape.1.form"].text() == "Cube"
    assert plane["value"] is False and rig.reg["shape.1.plane.XY"].base is False
    assert reply.deck == "the deck"


def test_one_refused_command_refuses_the_whole_batch_and_writes_nothing(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    p = rig.reg["shape.1.bright"]
    was, serial = p.norm, writes.serial()
    reply = _one(s, t, _set("shape.1.bright", norm=0.9), _set("shape.1.form", choice="Blob"))
    assert not reply.ok and reply.results == []
    assert reply.refusal.code == "no-choice" and reply.refusal.at == 1
    assert "shape.1.form has no choice 'Blob'" in reply.refusal.words
    assert p.norm == was and writes.serial() == serial


@pytest.mark.parametrize(("cmd", "code", "words"), [
    (Command("set", "nope.1.zoom", {"norm": 0.5}), "no-param", "there is no param nope.1.zoom on the deck"),
    (Command("set", "shape.1.bright", {"norm": 1.5}), "bad-value", "from 0 to 1"),
    (Command("set", "shape.1.bright", {"norm": float("nan")}), "bad-value", "from 0 to 1"),
    (Command("set", "shape.1.form", {"value": 3}), "kind", "set it by a norm or a choice"),
    (Command("set", "shape.1.bright", {"on": True}), "kind", "set it by a norm or a value"),
    (Command("set", "shape.1.reset", {"norm": 1.0}), "kind", "is a trigger: press it"),
    (Command("set", "grip.target", {"norm": 1.0}), "kind", "is text"),
    (Command("press", "shape.1.bright", {}), "kind", "not a trigger"),
    (Command("nudge", "shape.1.form", {"norm": 0.1}), "kind", "a nudge moves only a continuous param"),
])
def test_a_command_the_param_cannot_take_is_refused_in_words(rig, cmd, code, words):
    s = surface.Surface(deck=rig.deck)
    reply = _one(s, s.hello("telephone"), cmd)
    assert not reply.ok and reply.refusal.code == code and reply.refusal.at == 0
    assert words in reply.refusal.words


def test_a_dry_batch_says_it_would_land_and_writes_nothing(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    serial, was = writes.serial(), rig.reg["shape.1.bright"].norm
    reply = _one(s, t, _set("shape.1.bright", norm=0.9), dry=True)
    assert reply.ok and reply.dry and reply.results == [{"id": "shape.1.bright", "verb": "set"}]
    assert writes.serial() == serial and rig.reg["shape.1.bright"].norm == was
    refused = _one(s, t, _set("shape.1.bright", norm=2.0), dry=True)
    assert not refused.ok and refused.refusal.code == "bad-value"


def test_compare_and_set_lands_within_a_detent_and_is_refused_beyond_it(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.6)
    read = p.norm
    assert _one(s, t, _set("shape.1.bright", norm=0.4, **{"if": read})).ok
    assert p.norm == pytest.approx(0.4)
    moved = _one(s, t, _set("shape.1.bright", norm=0.2, **{"if": read}))
    assert not moved.ok and moved.refusal.code == "moved"
    assert moved.refusal.words.startswith("shape.1.bright has moved since it was read: its base is 0.400")
    assert p.norm == pytest.approx(0.4)


def test_a_batch_read_under_an_older_graph_epoch_is_refused(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    read = s.epoch_of(rig.deck)
    assert read > 0
    reply = _one(s, t, _set("shape.1.bright", norm=0.3), epoch=read)
    assert reply.ok and reply.epoch == read
    gs = rig.loaded_patch.graph
    gs.land(gs.spec, gs.doc)
    assert s.epoch_of(rig.deck) == writes.epoch() > read
    stale = _one(s, t, _set("shape.1.bright", norm=0.5), epoch=read)
    assert not stale.ok and stale.refusal.code == "stale-epoch"
    assert stale.refusal.words == "the graph changed since you read it; read again"
    assert _one(s, t, _set("shape.1.bright", norm=0.5), epoch=s.epoch_of(rig.deck)).ok


def test_a_landing_on_the_other_deck_leaves_a_clients_epoch_good(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    try:
        s = surface.Surface(meta=meta)
        t = s.hello("telephone")
        read = s.epoch_of(r.deck)
        gs = two.loaded_patch.graph
        gs.land(gs.spec, gs.doc)
        assert s.epoch_of(two) != read
        assert _one(s, t, _set("shape.1.bright", norm=0.3), epoch=read).ok
        t.pointer.deck = two
        moved = _one(s, t, _set("shape.1.bright", norm=0.3), epoch=read)
        assert not moved.ok and moved.refusal.code == "stale-epoch"
    finally:
        undo.install(None)


def test_a_batch_is_one_undo_step_labelled_with_its_client_and_undoes_whole(rig):
    undo.install(rig.undo)
    settle(rig)
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    a, b = rig.reg["shape.1.bright"], rig.reg["shape.1.speed"]
    was = (a.norm, b.norm)
    assert _one(s, t, _set("shape.1.bright", norm=0.1), _set("shape.1.speed", norm=0.9),
                label="warm it up").ok
    settle(rig)
    assert labels(rig)[-1] == "telephone: warm it up"
    rig.undo.undo()
    assert (a.norm, b.norm) == pytest.approx(was)


def test_two_batches_landed_before_a_tick_are_two_undo_steps(rig):
    undo.install(rig.undo)
    settle(rig)
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    a, b = rig.reg["shape.1.bright"], rig.reg["shape.1.speed"]
    was_b = b.norm
    assert _one(s, t, _set("shape.1.bright", norm=0.1), label="first").ok
    assert _one(s, t, _set("shape.1.speed", norm=0.9), label="second").ok
    settle(rig)
    assert labels(rig)[-2:] == ["telephone: first", "telephone: second"]
    rig.undo.undo()
    assert a.norm == pytest.approx(0.1) and b.norm == pytest.approx(was_b)


def test_a_command_after_a_load_in_its_batch_is_checked_again_against_the_new_graph(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("panel", role=surface.PANEL)
    gs = rig.loaded_patch.graph

    def load():
        gs.land(gs.spec, gs.doc)
        rig.reg.remove("shape.1.speed")

    rig.reg.trigger("test.load", "load", load)
    bright = rig.reg["shape.1.bright"]
    reply = _one(s, t, _set("shape.1.bright", norm=0.2), Command("press", "test.load"),
                 _set("shape.1.speed", norm=0.9))
    assert not reply.ok and reply.refusal.code == "no-param" and reply.refusal.at == 2
    assert "an earlier command loaded a patch" in reply.refusal.words
    assert len(reply.results) == 2 and bright.norm == pytest.approx(0.2)


def test_an_owned_param_has_its_base_written_and_the_reply_names_its_performer(rig):
    s = surface.Surface(deck=rig.deck)
    rig.table.add(Binding("hand:0", "shape.1.bright", "push", 0.25))
    reply = _one(s, s.hello("telephone"), _set("shape.1.bright", norm=0.5))
    assert reply.ok
    owner = reply.results[0]["owner"]
    assert owner.endswith(f": the base is {rig.reg['shape.1.bright'].text()}; the performer rides on it")
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.5)


def test_compare_and_set_on_a_toggle_or_a_choice_refuses_any_change(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    plane = rig.reg["shape.1.plane.XY"]
    plane.set(False)
    read = plane.norm
    plane.set(True)
    moved = _one(s, t, _set("shape.1.plane.XY", on=False, **{"if": read}))
    assert not moved.ok and moved.refusal.code == "moved"
    form = rig.reg["shape.1.form"]
    form.set(3)
    read = form.norm
    form.set(4)
    assert _one(s, t, _set("shape.1.form", choice="Cube", **{"if": read})).refusal.code == "moved"
    form.set(3)
    assert _one(s, t, _set("shape.1.form", choice="Cube", **{"if": read})).ok


def test_a_nudge_smaller_than_a_detent_still_moves_the_base(rig):
    s = surface.Surface(deck=rig.deck)
    p = rig.reg["shape.1.speed"]
    p.set_norm(0.5)
    was = p.norm
    d = 0.25 / p.steps
    assert _one(s, s.hello("telephone"), Command("nudge", "shape.1.speed", {"norm": d})).ok
    assert p.norm == pytest.approx(was + d, abs=1e-6)


def test_nudge_and_press_land(rig):
    s = surface.Surface(deck=rig.deck)
    t = s.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.5)
    assert _one(s, t, Command("nudge", "shape.1.bright", {"norm": 0.1})).ok
    assert p.norm == pytest.approx(0.6)
    before = p.base
    assert _one(s, t, Command("nudge", "shape.1.bright", {"value": -0.01})).ok
    assert p.base == pytest.approx(before - 0.01)
    fired = []
    rig.reg["shape.1.reset"].fire = lambda: fired.append(1)
    assert _one(s, t, Command("press", "shape.1.reset")).ok and fired == [1]


def test_hello_gives_each_client_its_own_id_and_an_unknown_client_is_refused(rig):
    s = surface.Surface(deck=rig.deck)
    a, b = s.hello("telephone"), s.hello("telephone")
    assert (a.id, b.id) == ("telephone", "telephone.2")
    assert s.hello("x", role="god").code == "bad-command"
    s.bye(a.id)
    reply = _one(s, a, _set("shape.1.bright", norm=0.5))
    assert not reply.ok and reply.refusal.code == "no-client"


def test_a_batch_naming_another_client_is_refused_so_no_one_takes_anothers_role(rig):
    s = surface.Surface(deck=rig.deck)
    s.hello("panel", role=surface.PANEL)
    t = s.hello("telephone")
    p = rig.reg["output.dim"]
    was = p.norm
    reply = s.land(Batch("panel", (_set("output.dim", norm=0.0),)), t)
    assert not reply.ok and reply.refusal.code == "no-client"
    assert reply.refusal.words == "this connection said hello as telephone, not panel"
    assert p.norm == was


def test_a_client_lands_on_the_panels_deck_and_the_reply_names_it(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    try:
        meta.point_panel(two)
        s = surface.Surface(meta=meta)
        t = s.hello("telephone")
        reply = _one(s, t, _set("shape.1.bright", norm=0.2))
        assert reply.ok and reply.deck == "deck 2 · off air"
        assert two.reg["shape.1.bright"].norm == pytest.approx(0.2)
        assert r.deck.reg["shape.1.bright"].norm != pytest.approx(0.2)
    finally:
        undo.install(None)
