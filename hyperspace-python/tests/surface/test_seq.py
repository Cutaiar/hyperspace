"""The step sequencer and its envelopes through the control API: the grid,
the playhead and the bank read as they stand; an extra envelope added and
removed through the bank's own doors, each one undo step; a lane envelope,
a full bank and a held step refused in the engine's words; a performer may
send neither verb."""

from __future__ import annotations

import json

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import envelope, surface, undo
from hyperspace.modbank import MAX_ID
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_COMMAND, BUSY, NO_NODE, REFUSED, ROLE


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck, control=r.control)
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


def _land(r, *commands, by=None, dry=False, label="seq"):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), label, dry=dry), by)


# ---- the reading ----


def test_the_reading_is_the_grid_the_playhead_and_the_bank_as_they_stand(rig):
    seq, envs = rig.deck.seq, rig.deck.envs
    seq.lanes[2].steps[4] = 0.5
    seq.lanes[1].mute = True
    seq.lanes[0].env = 3
    seq.playhead = 2
    seq.run = True
    envs.voice(2).rel, envs.voice(2).stage, envs.voice(2).out = 1.5, envelope.DECAY, 0.4
    got = rig.api.sequencer(rig.panel)
    assert json.loads(json.dumps(got)) == got                  # JSON as it stands
    assert (got["run"], got["playhead"]) == (True, 2)
    assert got["columns"] == seq.columns(rig.clock) and got["pattern"] == seq.pattern(rig.clock)
    assert got["lanes"][2]["steps"][4] == 0.5 and got["lanes"][1]["mute"]
    assert got["lanes"][0]["env"] == 3 and len(got["lanes"]) == len(seq.lanes)
    bank = got["envs"]
    assert bank["ids"] == envs.ids() and bank["max"] == envs.MAX
    assert bank["next"] == envs.next_id() and bank["refusal"] is None
    two = next(v for v in bank["voices"] if v["id"] == 2)
    assert (two["release"], two["stage"], two["out"]) == (1.5, envelope.DECAY, 0.4)
    seq.playhead = None
    assert rig.api.sequencer(rig.panel)["playhead"] is None


def test_a_deck_without_a_sequencer_reads_none_and_refuses_the_verbs(rig):
    rig.api.deck = type("Bare", (), {"reg": rig.reg})()
    assert rig.api.sequencer(rig.panel) is None
    reply = _land(rig, Command("add_voice", "env"))
    assert not reply.ok and reply.refusal.code == REFUSED and "no envelope bank" in reply.refusal.words


# ---- the verbs ----


def test_add_voice_adds_an_extra_envelope_in_one_undo_step_and_undo_takes_it_out(rig):
    envs, before = rig.deck.envs, len(labels(rig))
    reply = _land(rig, Command("add_voice", "env"), label="add envelope")
    assert reply.ok and reply.results[0] == {"verb": "add_voice", "id": "env.6"}
    assert envs.ids() == [1, 2, 3, 4, 5, 6] and "env.6.decay" in rig.reg
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: add envelope"]
    assert _land(rig, Command("undo")).ok
    assert envs.ids() == [1, 2, 3, 4, 5] and "env.6.decay" not in rig.reg


def test_remove_voice_takes_an_extra_out_in_one_undo_step_that_carries_the_marks(rig):
    envs = rig.deck.envs
    envs.add()
    _frame(rig, SETTLE)
    before = len(labels(rig))
    reply = _land(rig, Command("remove_voice", "env.6"), label="delete envelope 6")
    assert reply.ok and envs.ids() == [1, 2, 3, 4, 5] and "env.6.decay" not in rig.reg
    _frame(rig, SETTLE)
    assert labels(rig)[before:] == ["panel: delete envelope 6"]
    assert rig.undo.stack[-1].load
    assert _land(rig, Command("undo")).ok
    assert envs.ids() == [1, 2, 3, 4, 5, 6]


def test_a_lane_envelope_and_one_the_bank_lacks_are_refused_and_nothing_changes(rig):
    envs, depth = rig.deck.envs, len(rig.undo.stack)
    for n in envelope.LANE_ENVS:
        reply = _land(rig, Command("remove_voice", f"env.{n}"))
        assert not reply.ok and reply.refusal.code == REFUSED
        assert reply.refusal.words == f"env {n} is a sequencer lane's envelope: it stays (an extra one can go)"
    for pid in ("env.12", "lfo.1", "env.x", "env.05", "env.٦"):
        reply = _land(rig, Command("remove_voice", pid))
        assert not reply.ok and reply.refusal.code == NO_NODE, pid
    reply = _land(rig, Command("add_voice", "lfo"))
    assert not reply.ok and reply.refusal.code == NO_NODE
    _frame(rig, SETTLE)
    assert envs.ids() == [1, 2, 3, 4, 5] and len(rig.undo.stack) == depth


def test_a_full_bank_refuses_another_in_the_banks_words(rig):
    envs = rig.deck.envs
    while envs.can_add():
        envs.add()
    reply = _land(rig, Command("add_voice", "env"))
    assert not reply.ok and reply.refusal.code == REFUSED and reply.refusal.words == envs.refusal()
    assert rig.api.sequencer(rig.panel)["envs"]["refusal"] == envs.refusal()
    used = rig.deck.envs
    while len(used) > len(envelope.LANE_ENVS):
        used.remove(used.ids()[-1])
    used.add(MAX_ID)                                 # under the cap, but no id left
    reply = _land(rig, Command("add_voice", "env"))
    assert not reply.ok and str(MAX_ID) in reply.refusal.words


def test_dry_lands_nothing_and_each_verb_is_a_batch_of_its_own(rig):
    envs = rig.deck.envs
    assert _land(rig, Command("add_voice", "env"), dry=True).ok
    assert envs.ids() == [1, 2, 3, 4, 5]
    reply = _land(rig, Command("add_voice", "env"), Command("set", "seq.1.1", {"on": True}))
    assert not reply.ok and reply.refusal.code == BAD_COMMAND and envs.ids() == [1, 2, 3, 4, 5]


def test_both_verbs_wait_while_a_step_is_held_on_the_deck(rig):
    rig.deck.envs.add()
    _frame(rig, SETTLE)
    undo.keep_open("held", rig.undo)
    try:
        for cmd in (Command("remove_voice", "env.6"), Command("add_voice", "env")):
            reply = _land(rig, cmd)
            assert not reply.ok and reply.refusal.code == BUSY, cmd.verb
        assert rig.deck.envs.ids() == [1, 2, 3, 4, 5, 6]
    finally:
        undo.let_close(rig.undo)


def test_a_performer_sends_neither_verb(rig):
    perf = rig.api.hello("telephone")
    for cmd in (Command("add_voice", "env"), Command("remove_voice", "env.6")):
        reply = _land(rig, cmd, by=perf)
        assert not reply.ok and reply.refusal.code == ROLE
    assert rig.deck.envs.ids() == [1, 2, 3, 4, 5]


def test_the_verbs_read_from_json(rig):
    for doc in ({"verb": "add_voice", "id": "env"}, {"verb": "remove_voice", "id": "env.6"}):
        assert Command.from_json(doc) == Command(doc["verb"], doc["id"])
    assert isinstance(Command.from_json({"verb": "add_voice", "id": "env", "n": 7}),
                      surface.Refusal)
