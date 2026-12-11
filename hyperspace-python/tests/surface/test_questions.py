"""The questions the engine holds, as clients see and answer them: a held
Learn's Replace / Keep and a pair's overlap are questions with words and
choices; a panel answers, the first answer wins, a second is told it; a
question answered elsewhere closes; a performer cannot answer."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import learn as learning
from hyperspace import surface, undo
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command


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


def _held(r) -> None:
    """A hand's learn onto a param another hand performs: held, asking."""
    r.learn.arm("shape.1.bright")
    r.learn.learn_source("hand:3")
    r.learn.arm("shape.1.bright")
    r.learn.learn_source("hand:7")
    assert r.learn.pending is not None


def _answer(r, c, qid: str, choice: str):
    got = []
    r.cd.send(c, Batch(c.id, (Command("answer", qid, {"choice": choice}),)), got.append)
    _frame(r)
    return got[0]


def _open(r):
    return list(r.api.asked.open.values())


def test_a_held_learn_is_a_question_with_words_and_choices(rig):
    seq = rig.api.watched.seq
    _held(rig)
    _frame(rig)
    (q,) = _open(rig)
    assert (q.kind, q.choices, q.default, q.destructive) == ("replace", ("replace", "keep"), "keep",
                                                               "replace")
    assert q.words[0].startswith(f"{rig.reg['shape.1.bright'].label} is already performed by ")
    asked = [e for e in rig.api.events(seq)["events"] if e["kind"] == "question"]
    assert asked and asked[0]["id"] == q.id and asked[0]["choices"] == ["replace", "keep"]
    assert asked[0]["type"] == "replace"
    assert rig.api.snapshot(rig.panel)["questions"][0]["id"] == q.id


def test_replace_swaps_the_performer_as_one_undo_step_labelled_with_its_client(rig):
    _held(rig)
    _frame(rig)
    (q,) = _open(rig)
    got = _answer(rig, rig.panel, q.id, "replace")
    assert got.ok and rig.learn.pending is None
    assert rig.table.owner("shape.1.bright").source == "hand:7"
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: replace shape.1.bright"
    rig.undo.undo()
    assert rig.table.owner("shape.1.bright").source == "hand:3"


def test_keep_leaves_the_table_and_a_second_answer_is_told_the_first(rig):
    _held(rig)
    _frame(rig)
    (q,) = _open(rig)
    assert _answer(rig, rig.panel, q.id, "keep").ok
    assert rig.table.owner("shape.1.bright").source == "hand:3" and _open(rig) == []
    other = rig.api.hello("panel", role=surface.PANEL)
    late = _answer(rig, other, q.id, "replace")
    assert not late.ok and late.refusal.code == "answered"
    assert late.refusal.words == "already answered: keep, by panel"


def test_a_question_answered_on_the_panels_own_modal_closes(rig):
    seq = rig.api.watched.seq
    _held(rig)
    _frame(rig)
    rig.learn.resolve_pending(False)
    _frame(rig)
    assert _open(rig) == []
    answered = [e for e in rig.api.events(seq)["events"] if e["kind"] == "answered"]
    assert answered and answered[0]["choice"] is None


def test_a_performer_may_not_answer_and_a_choice_must_be_one_offered(rig):
    t = rig.api.hello("telephone")
    _held(rig)
    _frame(rig)
    (q,) = _open(rig)
    assert _answer(rig, t, q.id, "replace").refusal.code == "role"
    bad = _answer(rig, rig.panel, q.id, "maybe")
    assert not bad.ok and bad.refusal.code == "bad-value"
    assert _answer(rig, rig.panel, "q999", "keep").refusal.code == "no-question"


def test_a_pairs_overlap_is_a_question_too(rig):
    rig.table.add(Binding("hat:N", "shape.1.speed", "step", 1.0))
    new = Binding("pair:hat.N/hat.S", "shape.1.speed", "step", 1.0)
    landed = []
    rig.learn.pair_ask = learning.PairAsk(rig.table, new, lambda: landed.append(1),
                                          replaced=rig.table.routes_replaced_n)
    _frame(rig)
    (q,) = _open(rig)
    assert q.kind == "pair" and q.default == learning.CANCEL and q.words
    got = _answer(rig, rig.panel, q.id, learning.CANCEL)
    assert got.ok and rig.learn.pair_ask is None and landed == []


def _pair(r):
    r.table.add(Binding("hat:N", "shape.1.speed", "step", 1.0))
    new = Binding("pair:hat.N/hat.S", "shape.1.speed", "step", 1.0)
    r.learn.pair_ask = learning.PairAsk(r.table, new, lambda: r.table.add(new),
                                        replaced=r.table.routes_replaced_n)
    _frame(r)
    (q,) = _open(r)
    return q


def test_take_over_lands_the_pair_and_takes_the_poles_row(rig):
    q = _pair(rig)
    got = _answer(rig, rig.panel, q.id, learning.TAKE_OVER)
    assert got.ok and got.results[0]["said"]
    sources = {b.source for b in rig.table.bindings if b.target == "shape.1.speed"}
    assert "pair:hat.N/hat.S" in sources and "hat:N" not in sources


def test_keep_both_lands_the_pair_beside_the_poles_row(rig):
    q = _pair(rig)
    assert _answer(rig, rig.panel, q.id, learning.KEEP_BOTH).ok
    sources = {b.source for b in rig.table.bindings if b.target == "shape.1.speed"}
    assert {"pair:hat.N/hat.S", "hat:N"} <= sources


def test_an_answer_to_a_question_whose_cause_went_is_refused_as_withdrawn(rig):
    _held(rig)
    _frame(rig)
    (q,) = _open(rig)
    rig.learn.resolve_pending(False)              # the panel's modal, before the next look
    late = _answer(rig, rig.panel, q.id, "replace")
    assert not late.ok and late.refusal.code == "no-question"
    assert late.refusal.words == f"{q.id} was withdrawn: what it asked about changed"
    assert rig.table.owner("shape.1.bright").source == "hand:3"


def test_an_answer_is_a_batch_of_its_own(rig):
    _held(rig)
    _frame(rig)
    (q,) = _open(rig)
    got = []
    rig.cd.send(rig.panel, Batch(rig.panel.id, (Command("answer", q.id, {"choice": "keep"}),
                                                 Command("answer", q.id, {"choice": "replace"}))),
                got.append)
    _frame(rig)
    assert not got[0].ok and got[0].refusal.code == "bad-command" and rig.learn.pending is not None


def test_a_replace_answered_on_the_other_deck_is_a_step_on_that_decks_stack(tmp_path):
    from hyperspace import lfo
    from hyperspace.deck import Deck, MetaController
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    try:
        undo.install(r.undo)
        api = surface.Surface(meta=meta)
        cd = ClientsDevice(api)
        panel = api.hello("panel", role=surface.PANEL)
        panel.pointer.deck = two
        two.table.set_routes([])
        two.learn.arm("shape.1.bright")
        two.learn.learn_source("hand:3")
        two.learn.arm("shape.1.bright")
        two.learn.learn_source("hand:7")
        for _ in range(SETTLE):                     # the learns' own steps settle first
            r.t += DT
            cd.poll(DT, r.t)
            r.undo.tick(r.t)
            two.undo.tick(r.t)
        one_steps = len(r.undo.stack)
        (q,) = list(api.asked.open.values())
        got = []
        cd.send(panel, Batch(panel.id, (Command("answer", q.id, {"choice": "replace"}),)), got.append)
        for _ in range(SETTLE):
            r.t += DT
            cd.poll(DT, r.t)
            r.undo.tick(r.t)
            two.undo.tick(r.t)
        assert got[0].ok and two.table.owner("shape.1.bright").source == "hand:7"
        assert len(r.undo.stack) == one_steps
        assert [s.label for s in two.undo.stack][-1] == "panel: replace shape.1.bright"
    finally:
        undo.install(None)
