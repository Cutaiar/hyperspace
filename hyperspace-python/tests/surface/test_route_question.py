"""A route onto a performed param, or from a pair of controls whose poles have
rows, through the control API: the engine lands nothing and asks; replace
lands it through the table as one undo step labelled with the client that
answered, keep and cancel land nothing; the pair's three choices do what
they say; the question is withdrawn when the table moves under it; the
first answer wins; a client that asked to be refused is refused."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.learn import CANCEL, KEEP_BOTH, TAKE_OVER
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command

BRIGHT = "shape.1.bright"
SCALE = "shape.1.scale"
LANE = "lane@analyzer:1"
HAND = "hand:0"
PAIR = "pair:hat.N/hat.S"       # the factory table's hat rows are on its poles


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


def _land(r, *commands, by=None, dry=False, label=""):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), label, dry=dry), by)


def _route(r, pid=BRIGHT, source=LANE, by=None, dry=False):
    return _land(r, Command("route", pid, {"source": source, "depth": 0.3}), by=by, dry=dry)


def _answer(r, qid, choice, by=None):
    return _land(r, Command("answer", qid, {"choice": choice}), by=by)


def _sources(r, pid=BRIGHT):
    return [b.source for b in r.table.routes_to(pid)]


def _rows(r):
    return [b.to_json() for b in r.table.bindings]


def _taken(r):
    r.table.add(Binding(HAND, BRIGHT, "push", 0.25))
    _frame(r, SETTLE)


def test_a_route_onto_a_performed_param_asks_and_lands_nothing(rig):
    _taken(rig)
    seq, before, depth = rig.api.watched.seq, _rows(rig), len(rig.undo.stack)
    got = _route(rig)
    assert got.ok and "question" in got.results[0]
    (q,) = rig.api.asked.open.values()
    assert got.results[0]["question"] == q.id
    assert (q.kind, q.choices, q.default, q.destructive, q.asker) == (
        "replace", ("replace", "keep"), "keep", "replace", rig.panel.id)
    assert q.detail["target"] == BRIGHT and q.detail["performer"] and q.detail["asks"]
    assert "already performed by" in q.words[0]
    events = rig.api.events(seq)["events"]
    assert [e["id"] for e in events if e["kind"] == "question"] == [q.id]
    assert not [e for e in events if e["kind"] in ("written", "table")]
    _frame(rig, SETTLE)
    assert _rows(rig) == before and len(rig.undo.stack) == depth
    assert [x["id"] for x in rig.api.open_questions()] == [q.id]


def test_replace_lands_the_route_as_one_step_labelled_with_who_answered_and_undo_takes_it_back(rig):
    _taken(rig)
    before, depth = _rows(rig), len(rig.undo.stack)
    qid = _route(rig).results[0]["question"]
    other = rig.api.hello("panel", role=surface.PANEL)
    got = _answer(rig, qid, "replace", by=other)
    assert got.ok and got.results[0]["said"].startswith("replaced: ")
    assert _sources(rig) == [LANE]
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == depth + 1 and labels(rig)[-1] == f"{other.id}: replace {BRIGHT}"
    assert _land(rig, Command("undo")).ok
    assert _rows(rig) == before


def test_keep_lands_nothing_and_a_second_answer_is_told_the_first(rig):
    _taken(rig)
    before, depth = _rows(rig), len(rig.undo.stack)
    qid = _route(rig).results[0]["question"]
    got = _answer(rig, qid, "keep")
    assert got.ok and got.results[0]["said"].startswith("kept ")
    _frame(rig, SETTLE)
    assert _rows(rig) == before and len(rig.undo.stack) == depth
    late = _answer(rig, qid, "replace")
    assert not late.ok and late.refusal.code == "answered"
    assert late.refusal.words == f"already answered: keep, by {rig.panel.id}"
    assert _sources(rig) == [HAND]


def test_the_question_is_withdrawn_when_the_table_moves_under_it(rig):
    _taken(rig)
    seq = rig.api.watched.seq
    qid = _route(rig).results[0]["question"]
    rig.table.add(Binding(HAND, SCALE, "push", 0.5))       # another row lands meanwhile
    _frame(rig)
    assert qid not in rig.api.asked.open
    closed = [e for e in rig.api.events(seq)["events"] if e["kind"] == "answered"]
    assert [(e["id"], e["choice"]) for e in closed] == [(qid, None)]
    got = _answer(rig, qid, "replace")
    assert not got.ok and got.refusal.code == "no-question" and "withdrawn" in got.refusal.words
    assert _sources(rig) == [HAND]


def test_a_route_from_a_pair_whose_poles_have_rows_asks_the_pairs_question(rig):
    before, depth = _rows(rig), len(rig.undo.stack)
    got = _route(rig, SCALE, PAIR)
    assert got.ok and "question" in got.results[0]
    (q,) = rig.api.asked.open.values()
    assert (q.kind, q.choices, q.default, q.destructive) == (
        "pair", (KEEP_BOTH, TAKE_OVER, CANCEL), CANCEL, TAKE_OVER)
    assert q.words[-1].endswith("asks to move " + rig.reg[SCALE].label + ".")
    assert q.detail["target"] == SCALE and q.detail["lets_go"] is None
    _frame(rig, SETTLE)
    assert _rows(rig) == before and len(rig.undo.stack) == depth


@pytest.mark.parametrize("choice", [KEEP_BOTH, TAKE_OVER, CANCEL])
def test_each_answer_to_a_routes_pair_question_does_what_it_says(rig, choice):
    poles = [b.to_json() for b in rig.table.bindings if b.source in ("hat:N", "hat:S")]
    assert poles
    depth = len(rig.undo.stack)
    qid = _route(rig, SCALE, PAIR).results[0]["question"]
    got = _answer(rig, qid, choice)
    assert got.ok and got.results[0]["said"]
    left = [b.to_json() for b in rig.table.bindings if b.source in ("hat:N", "hat:S")]
    _frame(rig, SETTLE)
    if choice == CANCEL:
        assert _sources(rig, SCALE) == [] and left == poles
        assert len(rig.undo.stack) == depth
        return
    assert _sources(rig, SCALE) == [PAIR]
    assert (left == poles) == (choice == KEEP_BOTH)
    assert any(s.label == f"{rig.panel.id}: pair {SCALE}" for s in rig.undo.stack[depth:])


def test_a_route_that_asks_is_a_batch_of_its_own_and_dry_asks_nothing(rig):
    _taken(rig)
    got = _land(rig, Command("route", BRIGHT, {"source": LANE}),
                Command("set", SCALE, {"norm": 0.5}))
    assert not got.ok and got.refusal.code == "bad-command" and got.refusal.at == 0
    assert _route(rig, dry=True).ok
    assert not rig.api.asked.open and _sources(rig) == [HAND]


def test_a_client_that_asked_to_be_refused_is_refused_and_a_performer_may_not_route(rig):
    _taken(rig)
    shy = rig.api.hello("tool", role=surface.PANEL, refuse_questions=True)
    got = _route(rig, by=shy)
    assert not got.ok and got.refusal.code == "would-ask" and "one performer" in got.refusal.words
    pair = _route(rig, SCALE, PAIR, by=shy)
    assert pair.refusal.code == "would-ask" and "pair of controls" in pair.refusal.words
    assert "performer" not in pair.refusal.words
    t = rig.api.hello("phone", role=surface.PERFORMER)
    assert _route(rig, by=t).refusal.code == "role"
    assert not rig.api.asked.open and _sources(rig) == [HAND]


def test_a_replace_the_referee_now_refuses_lands_nothing_and_pushes_no_step(rig, monkeypatch):
    _taken(rig)
    qid = _route(rig).results[0]["question"]
    _frame(rig, SETTLE)
    depth = len(rig.undo.stack)
    monkeypatch.setattr(rig.table, "refusal", lambda b: "refused meanwhile")
    got = _answer(rig, qid, "replace")
    assert got.ok and got.results[0]["said"] == "nothing landed: refused meanwhile"
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == depth and _sources(rig) == [HAND]
