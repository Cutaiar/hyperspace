"""Spawning a patch through the control API: one that collides with the
loadable patch's rows is a question the engine holds, its conflicts in words
and its answers per row; spawn lands it as one undo step labelled with the
client that answered, cancel lands nothing; the first answer wins; one that
collides with nothing lands at once; a client that asked to be refused is
refused, and a performer may not spawn."""

from __future__ import annotations

import json
import shutil

import pytest
from support.graph_groups import BREATH
from support.patches import ACID_WASH
from support.undo import DT, SETTLE, boot, labels

from hyperspace import graphview, surface, undo
from hyperspace.library import PATCHES
from hyperspace.surface import Batch, ClientsDevice, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    lib = r.deck.loaded_patch.lib
    home = getattr(lib, "home", None) or lib.base.home
    (home / PATCHES).mkdir(exist_ok=True)
    shutil.copy(ACID_WASH, home / PATCHES / "acid-wash.json")
    (home / PATCHES / "breath.json").write_text(json.dumps(BREATH))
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


def _send(r, c, *commands, dry=False):
    got = []
    r.cd.send(c, Batch(c.id, tuple(commands), dry=dry), got.append)
    _frame(r)
    return got[0]


def _spawn(r, c, slug="acid-wash", dry=False, **args):
    return _send(r, c, Command("spawn", slug, {"at": [100.0, 50.0], **args}), dry=dry)


def _answer(r, c, qid, choice, sides=None):
    args = {"choice": choice, **({"sides": sides} if sides is not None else {})}
    return _send(r, c, Command("answer", qid, args))


def _state(r):
    lp, table = r.deck.loaded_patch, r.deck.table
    return (lp.graph.spec.to_json(), [dict(g) for g in lp.groups],
            [b.to_json() for b in table.bindings])


def _desk(r, control="cc:0:48"):
    return [b.target for b in r.deck.table.bindings if b.source == control and b.layer == "preset"]


def test_a_conflicting_spawn_asks_and_lands_nothing(rig):
    seq, before, depth = rig.api.watched.seq, _state(rig), len(rig.undo.stack)
    got = _spawn(rig, rig.panel)
    assert got.ok and "question" in got.results[0]
    (q,) = rig.api.asked.open.values()
    assert got.results[0]["question"] == q.id
    assert (q.kind, q.choices, q.default, q.destructive, q.asker) == (
        "spawn", ("spawn", "cancel"), "cancel", "spawn", rig.panel.id)
    (c,) = q.detail["conflicts"]
    assert (c["kind"], c["control"]) == ("desk", "cc:0:48") and c["what"] and c["loadable"]
    assert q.detail["sides"] == {"rows": {"0": graphview.PATCH_SIDE}, "devices": {}}
    assert q.detail["title"].startswith("spawn ")
    assert q.words[1] == got.results[0]["said"]
    events = rig.api.events(seq)["events"]
    assert [e["id"] for e in events if e["kind"] == "question"] == [q.id]
    assert not [e for e in events if e["kind"] == "written"]
    _frame(rig, SETTLE)
    assert _state(rig) == before and len(rig.undo.stack) == depth


def test_spawn_lands_with_the_answers_as_one_step_and_a_second_answer_is_told(rig):
    host = _desk(rig)
    before = _state(rig)
    _frame(rig, SETTLE)
    depth = len(rig.undo.stack)
    qid = _spawn(rig, rig.panel).results[0]["question"]
    other = rig.api.hello("panel", role=surface.PANEL)
    got = _answer(rig, other, qid, "spawn", {"rows": {"0": graphview.LOADABLE_SIDE}})
    assert got.ok and got.results[0]["said"].startswith("spawned ")
    assert got.results[0]["nodes"]
    assert _desk(rig) == host                       # the loadable patch kept its row
    assert len(rig.deck.loaded_patch.groups) == 1
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == depth + 1 and labels(rig)[-1].startswith(f"{other.id}: spawn ")
    late = _answer(rig, rig.panel, qid, "cancel")
    assert not late.ok and late.refusal.code == "answered"
    assert late.refusal.words == f"already answered: spawn, by {other.id}"
    rig.undo.undo()
    assert _state(rig) == before


def test_cancel_lands_nothing(rig):
    before = _state(rig)
    qid = _spawn(rig, rig.panel).results[0]["question"]
    got = _answer(rig, rig.panel, qid, "cancel")
    assert got.ok and got.results[0]["said"] == graphview.SPAWN_CANCELLED.format(name="acid wash")
    assert _state(rig) == before and not rig.api.asked.open


def test_a_spawn_that_collides_with_nothing_lands_at_once(rig):
    _frame(rig, SETTLE)
    depth = len(rig.undo.stack)
    got = _spawn(rig, rig.panel, "breath")
    assert got.ok and "question" not in got.results[0]
    assert got.results[0]["said"].startswith("spawned breath")
    assert not rig.api.asked.open and len(rig.deck.loaded_patch.groups) == 1
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == depth + 1


def test_a_dry_spawn_lands_and_asks_nothing(rig):
    before = _state(rig)
    for slug in ("acid-wash", "breath"):
        got = _spawn(rig, rig.panel, slug, dry=True)
        assert got.ok and got.dry
    assert _state(rig) == before and not rig.api.asked.open


def test_who_may_not_spawn_or_be_asked_is_refused_in_words(rig):
    perf = rig.api.hello("telephone", role=surface.PERFORMER)
    assert _spawn(rig, perf).refusal.code == "role"
    shy = rig.api.hello("script", role=surface.PANEL, refuse_questions=True)
    got = _spawn(rig, shy)
    assert not got.ok and got.refusal.code == "would-ask"
    assert "asks a person first" in got.refusal.words
    assert not rig.api.asked.open
    assert _spawn(rig, shy, "breath").ok      # nothing to ask: it lands


def test_bad_arguments_and_answers_are_refused_in_words(rig):
    assert _spawn(rig, rig.panel, "no-such-patch").refusal.code == "refused"
    assert _spawn(rig, rig.panel, at=[1.0]).refusal.code == "bad-value"
    assert _spawn(rig, rig.panel, into=["scene"]).refusal.code == "bad-value"
    qid = _spawn(rig, rig.panel).results[0]["question"]
    for sides in ({"rows": {"7": "patch"}}, {"rows": {"0": "mine"}}, {"0": "patch"},
                  {"devices": {"0": "patch"}}, ["patch"]):
        assert _answer(rig, rig.panel, qid, "spawn", sides).refusal.code == "bad-value"
    assert qid in rig.api.asked.open


def test_a_spawn_question_is_withdrawn_when_the_graph_moves_under_it(rig):
    seq = rig.api.watched.seq
    qid = _spawn(rig, rig.panel).results[0]["question"]
    assert _send(rig, rig.panel, Command("spawn", "breath", {"at": [0.0, 0.0]})).ok
    _frame(rig)
    assert qid not in rig.api.asked.open
    answered = [e for e in rig.api.events(seq)["events"] if e["kind"] == "answered"]
    assert [(e["id"], e["choice"]) for e in answered] == [(qid, None)]
    stale = _answer(rig, rig.panel, qid, "spawn")
    assert not stale.ok and stale.refusal.code == "no-question"
    assert "withdrawn" in stale.refusal.words
    assert len(rig.deck.loaded_patch.groups) == 1          # breath alone
