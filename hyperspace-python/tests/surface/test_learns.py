"""Learn's verbs through the control API: a panel arms a param for a source,
lets it go, takes what is bound to a param off in one undo step, sends a
param out on a sink port and puts the picked desk control on a param, each
by the Learn's own call and in its words; a performer may send none of them,
and each is a batch of its own."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command

BRIGHT = "shape.1.bright"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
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


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "learn", dry=dry), by)


def test_arm_waits_for_the_source_named_and_disarm_lets_it_go(rig):
    reply = _land(rig, Command("arm", BRIGHT, {"want": "desk"}))
    assert reply.ok and (rig.deck.learn.learning, rig.deck.learn.want) == (BRIGHT, "desk")
    assert _land(rig, Command("disarm")).ok and rig.deck.learn.learning is None


def test_an_arm_for_a_source_nothing_here_completes_is_refused_and_arms_nothing(rig):
    reply = _land(rig, Command("arm", BRIGHT, {"want": "theremin"}))
    assert reply.refusal.code == "bad-value" and "desk" in reply.refusal.words
    assert rig.deck.learn.learning is None


def test_a_dry_arm_arms_nothing_and_a_param_the_deck_lacks_is_refused(rig):
    assert _land(rig, Command("arm", BRIGHT), dry=True).ok and rig.deck.learn.learning is None
    assert _land(rig, Command("arm", "nope.1.x")).refusal.code == "no-param"


def test_unbind_takes_a_route_off_in_one_undo_step_of_the_learns_own(rig):
    rig.table.add(Binding("hand:0", BRIGHT, "push", 0.25))
    rig.table.add(Binding("cc:0:20", BRIGHT, "abs"))
    _frame(rig, SETTLE)
    before = len(labels(rig))
    reply = _land(rig, Command("unbind", BRIGHT, {"desk": False}))
    assert reply.ok and reply.results[0]["removed"] == 1
    sources = [b.source for b in rig.table.bindings if b.target == BRIGHT]
    assert "cc:0:20" in sources and "hand:0" not in sources
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["unbind shape.1.bright"]


def test_unbind_takes_flags_as_true_or_false(rig):
    assert _land(rig, Command("unbind", BRIGHT, {"routes": "no"})).refusal.code == "bad-value"


def test_a_sink_sends_the_param_out_on_its_port_and_a_bad_port_is_said_refused(rig):
    got = _land(rig, Command("sink", BRIGHT, {"port": "bridge:3"})).results[0]
    assert not got.get("refused")
    assert any(b.source == f"param:{BRIGHT}" and b.target == "bridge:3"
               for b in rig.deck.learn.table.bindings)
    got = _land(rig, Command("sink", BRIGHT, {"port": "nowhere"})).results[0]
    assert got["refused"] and got["said"]


def test_map_puts_the_picked_control_on_the_param_and_is_refused_with_none_picked(rig):
    assert _land(rig, Command("map", BRIGHT)).refusal.code == "no-learn"
    rig.deck.learn.pick("cc:0:20")
    assert _land(rig, Command("map", BRIGHT)).ok
    assert any(b.source == "cc:0:20" and b.target == BRIGHT for b in rig.table.bindings)


def test_a_performer_sends_no_learn_verb_and_each_is_a_batch_of_its_own(rig):
    t = rig.api.hello("telephone")
    assert _land(rig, Command("arm", BRIGHT), by=t).refusal.code == "role"
    reply = _land(rig, Command("arm", BRIGHT), Command("set", BRIGHT, {"norm": 0.5}))
    assert reply.refusal.code == "bad-command" and rig.deck.learn.learning is None


def test_a_deck_with_no_learn_refuses_them(rig):
    rig.deck.learn = None
    assert _land(rig, Command("disarm")).refusal.code == "no-learn"


def test_the_verbs_read_from_json_and_refuse_a_want_that_is_not_words():
    assert Command.from_json({"verb": "disarm"}) == Command("disarm")
    assert Command.from_json({"verb": "arm", "id": BRIGHT, "want": 3}).code == "bad-command"
    assert Command.from_json({"verb": "sink", "id": BRIGHT}).code == "bad-command"


def test_a_learn_verb_says_no_param_was_written(rig):
    seq = rig.api.watched.seq
    _land(rig, Command("arm", BRIGHT))
    assert not [e for e in rig.api.events(seq)["events"] if e["kind"] == "written"]


def test_the_learn_read_says_what_is_armed_what_was_said_and_what_can_complete_it(rig):
    got = rig.api.learn_state(rig.panel)
    assert (got["learning"], got["want"], got["only"], got["refused"]) == (None, None, None, False)
    assert "desk" in got["wants"] and not got["desk"] and got["hands"] is None and not got["pad"]
    _land(rig, Command("arm", BRIGHT, {"want": "desk"}))
    got = rig.api.learn_state(rig.panel)
    assert (got["learning"], got["want"]) == (BRIGHT, "desk")
    said = got["said"]
    _land(rig, Command("sink", BRIGHT, {"port": "nowhere"}))
    got = rig.api.learn_state(rig.panel)
    assert got["refused"] and got["last"] and got["said"] == said + 1


def test_the_learn_read_says_the_adapters_open_and_the_sides_the_tracker_has(rig):
    hands = NS(axes=[NS(side="right"), NS(side="right")])
    adapters = {"midi": NS(), "hands": hands, "gamepad": NS(on=True)}
    rig.api.devices = NS(adapter=adapters.get, live_adapter=adapters.get)
    got = rig.api.learn_state(rig.panel)
    assert got["desk"] and got["hands"] == ["right"] and got["pad"]
    rig.deck.learn.pair_first = "pad:A"
    assert rig.api.learn_state(rig.panel)["pair_first"] == "pad:A"


def test_the_learn_read_is_the_panels_alone_and_none_with_no_learn(rig):
    assert rig.api.learn_state(rig.api.hello("telephone")).code == "role"
    rig.deck.learn = None
    assert rig.api.learn_state(rig.panel) is None


def test_bind_puts_a_desk_control_on_a_param_with_no_learn_left_armed(rig):
    before = len(labels(rig))
    got = _land(rig, Command("bind", BRIGHT, {"source": "cc:0:48"})).results[0]
    assert not got.get("refused") and rig.deck.learn.learning is None
    assert [b.target for b in rig.table.desk() if b.source == "cc:0:48"] == [BRIGHT]
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["learn shape.1.bright"]


def test_bind_puts_a_pad_button_on_a_param(rig):
    assert not _land(rig, Command("bind", BRIGHT, {"source": "pad:LB"})).results[0].get("refused")
    assert [b.target for b in rig.table.bindings if b.source == "pad:LB"] == [BRIGHT]


def test_a_bind_the_learn_refuses_changes_nothing_and_leaves_no_learn_armed(rig):
    rows = [b.source for b in rig.table.bindings]
    rig.table.set_layer("global")
    got = _land(rig, Command("bind", BRIGHT, {"source": "cc:0:48"})).results[0]
    assert got["refused"] and got["said"] and rig.deck.learn.learning is None
    assert [b.source for b in rig.table.bindings] == rows


@pytest.mark.parametrize("source", ["axis:LX", "hand:right.y", "pad", 4])
def test_bind_takes_one_control_and_no_continuous_source(rig, source):
    assert _land(rig, Command("bind", BRIGHT, {"source": source})).refusal.code == "bad-value"
