"""Pair learns: two presses on one pad, the keep both / take over question, and
which undo stack it lands on. Each road over the real table, router, Learn and
Edit; the undo over `boot`'s real three stacks."""

# ruff: noqa: F811

import json
from types import SimpleNamespace as NS

import pytest
from support.paired_axes import ScriptedPad, clear_pad_rows, press, rig  # noqa: F401 — the fixture
from support.undo import DT, SETTLE, boot

from hyperspace import devices, graphview, lfo, routing, undo
from hyperspace import gamepad as gp
from hyperspace.deck import Deck, MetaController
from hyperspace.learn import (
    CANCEL,
    KEEP_BOTH,
    META_UNDO,
    PAIR_SPRING_WANT,
    PAIR_WANT,
    TAKE_OVER,
    Learn,
    PairAsk,
    pair_lines,
    settle_pair,
)
from hyperspace.routing import Binding

UP_DOWN = "pair:hat.N/hat.S"
TARGET = "shape.1.speed"
UP = gp.HATS["N"]
DOWN = gp.HATS["S"]


def edit(rig) -> graphview.Edit:
    devs = devices.DeviceRegistry(devices=[devices.PadDevice("pad", io=ScriptedPad())])
    view = graphview.build(rig.table, rig.reg, rig.router, devs, None, None)
    return graphview.Edit(rig.table, rig.reg, rig.router, view)


def stepped(rig) -> str:
    return next(q.id for q in rig.reg
                if q.modulatable and q.integer and q.kind.name == "CONTINUOUS")


def two_presses(rig, want, pid=TARGET) -> PairAsk | None:
    rig.learn.arm(pid, want)
    rig.learn.learn_pad_button("hat:N")
    rig.learn.learn_pad_button("hat:S")
    return rig.learn.pair_ask


def by_learn_pair(rig):
    return two_presses(rig, PAIR_WANT)


def by_learn_spring(rig):
    return two_presses(rig, PAIR_SPRING_WANT)


def by_learn_source(rig):
    rig.learn.arm(TARGET, "pad")
    rig.learn.learn_source(UP_DOWN, centred=True)
    return rig.learn.pair_ask


def by_cable(rig):
    return edit(rig).connect(f"out:{UP_DOWN}", f"mod:{TARGET}")


def by_cable_stepped(rig):
    return edit(rig).connect(f"out:{UP_DOWN}", f"mod:{stepped(rig)}")


ROADS = [by_learn_pair, by_learn_spring, by_learn_source, by_cable, by_cable_stepped]


def test_a_pair_is_two_controls_of_one_pad(rig):
    rig.learn.arm("shape.1.speed", PAIR_WANT)
    assert rig.learn.learn_pad_button("hat:N")
    assert rig.learn.learn_pad_button("hat@p2:S")
    assert rig.learn.refused and rig.learn.learning == "shape.1.speed"
    assert rig.learn.learn_pad_button("hat:S")
    assert rig.learn.learning is None
    assert rig.learn.pair_ask.new.source == "pair:hat.N/hat.S"


def test_a_pair_learn_on_a_toggle_is_refused_and_ends(rig):
    rig.learn.arm("shape.1.faces", PAIR_WANT)
    rig.learn.learn_pad_button("hat:N")
    assert rig.learn.learn_pad_button("hat:S")
    assert rig.learn.refused and rig.learn.learning is None
    assert not rig.table.of("pair")


@pytest.mark.parametrize("rows, first, targets", [
    ([Binding("hat:W", "shape.1.bright", "step", 1.0)], False, [TARGET]),
    ([Binding("hat@p2:N", "shape.1.bright", "step", 1.0)], False, [TARGET]),
    ([Binding("hat:N", "shape.1.bright", "step", 1.0, enabled=False)], False, [TARGET]),
    ([], True, [TARGET]),
    ([Binding(UP_DOWN, "shape.1.bright", "step", 1.0)], False, sorted(["shape.1.bright", TARGET])),
], ids=["other-pole", "another-pad", "switched-off", "same-pair-same-param", "same-pair-other-param"])
def test_a_pair_that_conflicts_with_nothing_lands_without_asking(rig, rows, first, targets):
    clear_pad_rows(rig.table)
    for row in rows:
        rig.table.add(row)
    if first:
        two_presses(rig, PAIR_WANT)
    assert by_learn_pair(rig) is None
    assert any(b.source == UP_DOWN for b in rig.table.bindings)
    assert sorted(b.target for b in rig.table.of("pair")) == targets
    assert {b.source for b in rig.table.of("pair")} == {UP_DOWN}


def test_a_learn_that_moves_its_lane_does_not_count_its_own_route(rig):
    clear_pad_rows(rig.table)
    rig.table.add(Binding(UP_DOWN, "shape.1.scale", "push", 0.5))
    assert by_learn_spring(rig) is None
    assert rig.table.owner(TARGET).source == UP_DOWN and rig.table.owner("shape.1.scale") is None


def test_another_decks_route_on_a_pole_is_neither_read_nor_touched(stacks):
    s = stacks
    for b in s.table.of("hat"):
        s.table.remove(b)
    theirs = s.two.table.add(Binding("pair:hat.N/hat.W", "shape.1.scale", "push", 0.5))
    s.learn.arm(TARGET, PAIR_WANT)
    s.learn.learn_pad_button("hat:N")
    s.learn.learn_pad_button("hat:S")
    assert s.learn.pair_ask is None                               # nothing of this deck's
    assert any(x is theirs for x in s.two.table.bindings)


@pytest.mark.parametrize("road", ROADS)
def test_take_over_lands_the_pair_and_the_poles_rows_go(rig, road):
    asked = road(rig)
    said = settle_pair(asked, TAKE_OVER, rig.reg)
    assert "took over" in said and rig.reg["shape.1.bright"].label in said
    assert any(b.source == UP_DOWN for b in rig.table.bindings)
    assert not {b.source for b in rig.table.of("hat")} & {"hat:N", "hat:S"}
    held = {r["source"] for r in json.loads(rig.path.read_text())["bindings"]}
    assert not held & {"hat:N", "hat:S"}          # the meta row is gone from its file


@pytest.mark.parametrize("choice, moves_old", [(KEEP_BOTH, True), (TAKE_OVER, False)])
def test_after_keep_both_a_press_moves_both_and_after_take_over_only_the_pair(rig, choice, moves_old):
    settle_pair(by_learn_pair(rig), choice, rig.reg)
    speed, bright = rig.reg[TARGET], rig.reg["shape.1.bright"]
    s0, b0 = speed.position(), bright.position()
    pad = ScriptedPad()
    pad.frame()
    press(rig, pad, 0.0, hat=UP)
    assert speed.position() == s0 + 1
    if moves_old:
        assert bright.position() > b0
    else:
        assert bright.position() == b0


@pytest.mark.parametrize("gate", [{}, {"when": "hand:right.pinch.index", "scale": 0.5}],
                         ids=["ungated", "gated"])
def test_take_over_of_a_pair_sharing_a_pole_splits_it_keeping_sign_gate_and_scale(rig, gate):
    clear_pad_rows(rig.table)
    row = rig.table.add(Binding("pair:hat.N/hat.W", "shape.1.bright", "step", 3.0, **gate))
    asked = by_learn_pair(rig)
    assert any("pair D-pad up / left" in line for line in pair_lines(asked, rig.reg))
    said = settle_pair(asked, TAKE_OVER, rig.reg)
    assert [b.source for b in rig.table.of("pair")] == [UP_DOWN]
    assert [(b.source, b.value) for b in rig.table.of("hat")] == [("hat:W", -3.0)]
    assert "keeps" in said
    left = next(b for b in rig.table.of("hat") if b.source == "hat:W")
    assert (left.value, left.when, left.scale) == (-3.0, row.when, row.scale)
    if gate:
        assert (left.when, left.scale) == (gate["when"], gate["scale"])
        saved = next(r for r in json.loads(rig.path.read_text())["bindings"]
                     if r["source"] == "hat:W")
        assert saved["when"] == gate["when"]


def test_a_row_refused_at_the_answer_lands_nothing_and_leaves_the_poles(rig):
    asked = by_cable(rig)

    def refuse():
        raise ValueError("no")
    asked.land = refuse
    assert "nothing landed" in settle_pair(asked, TAKE_OVER, rig.reg)
    assert {b.source for b in rig.table.of("hat")} >= {"hat:N", "hat:S"}


# ---- undo: one step on the stack it belongs to ----

@pytest.fixture()
def stacks(tmp_path):
    r = boot(tmp_path / "home")
    second = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, second)
    r.lib.pointer = meta.panel_pointer
    inside = {"meta": False}
    undo.where(lambda: inside["meta"])
    table = r.deck.table
    for b in table.of("pair"):
        table.remove(b)
    return NS(r=r, reg=r.reg, table=table, meta=meta, inside=inside, two=second,
              learn=Learn(r.reg, table, lane=r.deck.router.lane))


def go(s, n: int = SETTLE) -> None:
    for _ in range(n):
        s.r.t += DT
        for u in s.meta.stacks:
            u.tick(s.r.t)


def depth(s) -> tuple[int, int]:
    return len(s.r.deck.undo.stack), len(s.meta.undo.stack)


def z(s, meta: bool) -> None:
    (s.meta.undo if meta else s.r.deck.undo).undo()
    go(s)


def press_z(s, meta: bool) -> None:
    s.inside["meta"] = meta
    undo.undo()
    go(s)


def hat_rows(table) -> set[str]:
    return {b.source for b in table.of("hat")}


def spring(s) -> PairAsk:
    s.learn.arm(TARGET, PAIR_SPRING_WANT)
    s.learn.learn_pad_button("hat:N")
    s.learn.learn_pad_button("hat:S")
    return s.learn.pair_ask


def stacks_as_they_are(s) -> tuple:
    """Everything a refused landing must leave alone, of all three stacks."""
    return (undo._focused, *((len(u.stack), len(u.redos), u.latched, u._opens, u._open)
                             for u in s.meta.stacks))


@pytest.mark.slow
@pytest.mark.parametrize("choice", [KEEP_BOTH, TAKE_OVER])
@pytest.mark.parametrize("hand", [False, True])
def test_a_refused_answer_leaves_every_stack_and_latch_as_it_was(stacks, choice, hand):
    """The referee refuses at the answer (a loadable patch's row on a meta param):
    nothing is pushed, focus does not move, and no latch opens or shuts."""
    s = stacks
    go(s)
    undo.by_hand(hand)
    s.meta.undo.latched = True           # a shut stack is the case a push could open
    row = Binding(UP_DOWN, "band.analyzer.gain", "push", 0.5)
    asked = PairAsk(s.table, row, lambda: s.table.replace_owner(row))
    asked.replaced = s.table.routes_replaced_n
    before, rows = stacks_as_they_are(s), list(s.table.bindings)
    said = settle_pair(asked, choice, s.reg)
    assert "nothing landed" in said
    assert stacks_as_they_are(s) == before
    go(s)
    undo.by_hand(False)
    assert stacks_as_they_are(s) == before and s.table.bindings == rows


def test_a_cancelled_pair_question_is_no_undo_step(stacks):
    s = stacks
    go(s)
    was = depth(s)
    settle_pair(spring(s), CANCEL, s.reg)
    go(s)
    assert depth(s) == was


def test_a_step_row_take_over_writes_bindings_json_once(rig, monkeypatch):
    asked = by_learn_pair(rig)
    written = []
    real = routing.MetaTable.write

    def write(self, rows=None):
        written.append(1)
        real(self, rows)
    monkeypatch.setattr(routing.MetaTable, "write", write)
    settle_pair(asked, TAKE_OVER, rig.reg)
    assert len(written) == 1


@pytest.mark.parametrize("choice", [KEEP_BOTH, TAKE_OVER, None], ids=["keep", "take", "no-question"])
def test_a_step_rows_words_say_which_stack_to_undo_on(rig, choice):
    if choice is None:
        clear_pad_rows(rig.table)
        assert by_learn_pair(rig) is None and META_UNDO in rig.learn.last
    else:
        assert META_UNDO in settle_pair(by_learn_pair(rig), choice, rig.reg)


def test_taking_a_meta_pole_is_one_step_on_the_meta_stack(stacks):
    s = stacks
    go(s)
    was = depth(s)
    s.learn.arm(TARGET, PAIR_WANT)
    s.learn.learn_pad_button("hat:N")
    s.learn.learn_pad_button("hat:S")
    settle_pair(s.learn.pair_ask, TAKE_OVER, s.reg)
    go(s)
    assert depth(s) == (was[0], was[1] + 1)
    z(s, meta=True)
    assert {"hat:N", "hat:S"} <= hat_rows(s.table)
    assert not s.table.of("pair")


def test_taking_a_patch_route_pushes_a_step_on_each_stack(stacks):
    """A meta row's answer takes this patch's route."""
    s = stacks
    for b in s.table.of("hat"):
        s.table.remove(b)
    s.table.add(Binding("pair:hat.N/hat.W", "shape.1.scale", "push", 0.5))
    go(s)
    was = depth(s)
    s.learn.arm(TARGET, PAIR_WANT)
    s.learn.learn_pad_button("hat:N")
    s.learn.learn_pad_button("hat:S")
    asked = s.learn.pair_ask
    assert any("this patch's" in line for line in pair_lines(asked, s.reg))
    settle_pair(asked, TAKE_OVER, s.reg)
    go(s)
    assert depth(s) == (was[0] + 1, was[1] + 1)
    assert s.table.owner("shape.1.scale") is None
    z(s, meta=False)
    assert s.table.owner("shape.1.scale").source == "pair:hat.N/hat.W"
    assert any(b.source == UP_DOWN for b in s.table.bindings)     # the meta step not taken


def test_one_answer_on_the_step_road_is_one_press_of_z(stacks):
    """`settle_pair` and `_land_step` both push on the meta stack, in one frame: the
    inner push is the same action (`Undo.push`), so one press takes the whole answer."""
    s = stacks
    go(s)
    was = depth(s)
    undo.by_hand(True)
    s.learn.arm(TARGET, PAIR_WANT)
    s.learn.learn_pad_button("hat:N")
    s.learn.learn_pad_button("hat:S")
    settle_pair(s.learn.pair_ask, TAKE_OVER, s.reg)
    go(s)
    assert depth(s) == (was[0], was[1] + 1)
    press_z(s, meta=True)
    undo.by_hand(False)
    assert depth(s) == was
    assert {"hat:N", "hat:S"} <= hat_rows(s.table) and not s.table.of("pair")


def test_under_the_latch_the_meta_push_is_last(stacks):
    """The latch shuts a stack you come to. The answer's meta push comes last, so that
    stack is in focus and open: the person's own click, then Ctrl+Z over a meta section."""
    s = stacks
    go(s)
    undo.by_hand(True)
    settle_pair(spring(s), TAKE_OVER, s.reg)
    go(s)
    press_z(s, meta=True)
    undo.by_hand(False)
    assert {"hat:N", "hat:S"} <= hat_rows(s.table)
    assert s.table.owner(TARGET).source == UP_DOWN
    press_z(s, meta=False)                           # the deck is shut: it says so
    assert s.table.owner(TARGET).source == UP_DOWN


def test_with_bindings_json_refused_keep_both_lands_the_patch_route_and_take_over_is_refused(rig):
    rig.table.refused = True                     # the launch refused the file
    said = settle_pair(by_learn_spring(rig), KEEP_BOTH, rig.reg)
    assert "nothing landed" not in said
    assert any(b.source == UP_DOWN and b.target == TARGET for b in rig.table.routes())
    assert not rig.path.exists()                 # a patch route: nothing for the file
    rig.table.remove(next(b for b in rig.table.routes() if b.source == UP_DOWN))
    said = settle_pair(by_learn_spring(rig), TAKE_OVER, rig.reg)
    assert said.startswith("nothing landed") and "refused at launch" in said
    assert rig.table.of("hat") and not rig.path.exists()
