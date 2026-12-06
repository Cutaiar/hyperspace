"""The base chase (`deck.chase`): while held, each landing commits what a param shows into its
base and nothing shown changes; let go, the look stays where the performer left it. Taking
another deck's running state (`take_running`) carries what a param is in the middle of."""

from __future__ import annotations

import math
import random
from types import SimpleNamespace

import pytest
from support.undo import boot, frames, labels

from hyperspace import writes
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.params import (
    CHASE_LABEL,
    CHASE_PARAM,
    Registry,
    build_meta,
    build_patch,
    chase_reaches,
    part_of,
)
from hyperspace.routing import Binding
from hyperspace.tapers import T_DRIVE
from hyperspace.undo import SETTLE_S
from hyperspace.view import ViewState


def declare(r: Registry, pid: str, v: float = 0.5, **kw):
    """A continuous param of the look's over a one-cell object."""
    cell = [v]
    kw.setdefault("group", "view")
    return r.continuous(pid, pid, lambda: cell[0], lambda x: cell.__setitem__(0, x), **kw)


def land(p, push: float = 0.0, pos: float | None = None, mark=None) -> None:
    """One frame of this param's sources, then its landing."""
    p.modulate(push)
    if pos is not None:
        p.modulate(pos - p.norm, position=True)
    p.apply(mark)


@pytest.fixture()
def reg():
    return Registry()


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def routed(r, pid="shape.1.bright"):
    """A hand axis pushing `pid` as the real router drives it. `out` is its
    reading (rests at 0.5); the frame loop feeds it."""
    for row in r.table.routes_to(pid):
        r.table.remove(row)
    r.table.add(Binding("hand:0", pid, "push", 1.0, rest=0.5))
    r.out_value = [0.5]
    settle_with(r)
    r.undo.clear()
    return r.reg[pid]


def feed(r):
    return lambda _t: [r.out_value[0]] * 16


def go(r, n=1):
    frames(r, n, hand=feed(r))


def settle_with(r):
    go(r, int(SETTLE_S * 60) + 5)


SWEEP = [{}, {"wrap": True}, {"lo": 1.0, "hi": 100.0, "log": True}, {"taper": T_DRIVE},
         {"lo": 0.0, "hi": 20.0, "integer": True}]


@pytest.mark.parametrize("kw", SWEEP, ids=["plain", "wrap", "log", "taper", "integer"])
def test_what_shows_goes_into_the_base_and_letting_go_jumps_nothing(kw):
    # what shows goes into the base and stays
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    land(p, 0.2)
    assert p.value == pytest.approx(0.7) and p.base == pytest.approx(0.5)
    reg.base_chase(True)
    land(p, 0.2)
    assert p.value == pytest.approx(0.7), "the press moves nothing"
    assert p.base == pytest.approx(0.7), "and the base holds what shows"
    land(p, 0.3)
    assert p.value == pytest.approx(0.8) and p.base == pytest.approx(0.8)
    reg.base_chase(False)
    land(p, 0.3)
    assert p.value == pytest.approx(0.8) and p.base == pytest.approx(0.8), "no jump at the release"

    # the press and the whole hold are invisible: a twin nobody chases shows the same every
    # frame, past the range's ends too
    reg = Registry()
    rnd = random.Random(52)
    v = kw.get("lo", 0.0) + (kw.get("hi", 1.0) - kw.get("lo", 0.0)) / 3 if "taper" not in kw else 2.0
    a, b = declare(reg, "view.a", v, **kw), declare(reg, "view.b", v, **kw)
    for held in (False, True):
        if held:
            reg.base_chase(True)
            b._chase = False                   # the twin is out of the verb's reach
        off = 0.0
        for _ in range(300):
            off = max(-1.5, min(1.5, off + rnd.uniform(-0.1, 0.1)))
            land(a, off)
            land(b, off)
            assert a.value == pytest.approx(b.value, abs=1e-6)
            if held:
                assert a.base == pytest.approx(a.value, abs=1e-6)

    # an LFO's swing, let go anywhere: the frame after moves by no more than the source
    # itself moved, and the base is what it showed
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    for k in range(40):
        w = [0.2 * math.sin(i * 0.3 + k) for i in range(30)]
        reg.base_chase(True)
        for off in w[:15]:
            land(p, off)
        shown = p.value
        reg.base_chase(False)
        assert p.base == pytest.approx(shown)
        prev = shown
        for i, off in enumerate(w[15:]):
            land(p, off)
            assert abs(p.value - prev) <= abs(off - w[14 + i]) + 1e-9
            prev = p.value
        p.apply()                              # let go, the next round starts clean
        p.set(0.5)


@pytest.mark.parametrize("sign", [1, -1], ids=["positive", "negative"])
def test_after_the_release_a_source_going_home_or_leaving_moves_nothing(sign):
    def at(x: float) -> float:
        """The value `x` of the positive run, as this sign's run reads it."""
        return 0.5 + sign * (x - 0.5)

    # going home moves nothing
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, sign * 0.3)
    reg.base_chase(False)
    assert p.base == pytest.approx(at(0.8))
    for off in (0.3, 0.2, 0.1, 0.0):
        land(p, sign * off)
        assert p.value == pytest.approx(at(0.8)), off
    # home: the route rides the new base in full, nothing left in the ledger
    assert p._trim == 0.0
    land(p, sign * 0.1)
    assert p.value == pytest.approx(at(0.9))
    land(p, -sign * 0.2)
    assert p.value == pytest.approx(at(0.6))
    assert p.base == pytest.approx(at(0.8)), "and the base is the committed value throughout"

    # past zero it rides in full
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, sign * 0.3)
    reg.base_chase(False)
    land(p, sign * 0.1)
    assert p.value == pytest.approx(at(0.8))
    land(p, -sign * 0.1)
    assert p.value == pytest.approx(at(0.7))

    # a source pushing further moves on from where the look stands
    reg = Registry()
    p = declare(reg, "view.a", at(0.2))
    reg.base_chase(True)
    land(p, sign * 0.3)
    reg.base_chase(False)
    land(p, sign * 0.4)
    assert p.value == pytest.approx(at(0.6))       # 0.5 committed, 0.1 further
    land(p, sign * 0.35)
    assert p.value == pytest.approx(at(0.55))      # back toward where it was let go
    land(p, sign * 0.2)
    assert p.value == pytest.approx(at(0.5)), "below the commit point the look holds"
    land(p, sign * 0.3)
    assert p.value == pytest.approx(at(0.6)), "the ledger fell with it: 0.2 is the new zero"

    # the source leaving keeps the commit
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, sign * 0.3)
    reg.base_chase(False)
    p.apply()                                  # nothing called: the source is gone
    assert not p.modulated and p.value == pytest.approx(at(0.8))
    land(p, sign * 0.1)
    assert p.value == pytest.approx(at(0.8)), "back lower than it left: still on its way home"
    land(p, 0.0)
    land(p, sign * 0.1)
    assert p.value == pytest.approx(at(0.9)), "home, it rides in full"


def test_a_source_flickering_under_the_hold_commits_once(reg):
    """A lane gone NaN, a shut gate, a pad off for one frame: a source that
    has not moved adds nothing however often it drops out."""
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    for _ in range(6):
        land(p, 0.1)
        assert p.value == pytest.approx(0.6)
        p.apply()                              # the gap
        assert p.value == pytest.approx(0.6)
    assert p.base == pytest.approx(0.6)


def test_a_push_past_a_range_end_keeps_its_cut_off_part_on_the_offset_side(reg):
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, 0.8)                               # 1.3 cut off at 1
    assert p.value == 1.0 and p.base == 1.0
    land(p, 0.6)                               # 1.1, cut off still: with no verb it reads 1
    assert p.value == 1.0
    land(p, 0.4)
    assert p.value == pytest.approx(0.9)
    land(p, 0.8)
    reg.base_chase(False)
    land(p, 0.8)
    assert p.value == 1.0, "no jump at the end stop either"
    land(p, 0.6)
    land(p, 0.3)
    assert p.value == 1.0, "and going home it holds"


def test_a_position_row_is_left_out_of_the_ledger():
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, pos=0.2)
    assert p.value == pytest.approx(0.2) and p.base == pytest.approx(0.2)
    land(p, pos=0.3)
    assert p.value == pytest.approx(0.3) and p.base == pytest.approx(0.3)
    reg.base_chase(False)
    assert p._trim == pytest.approx(0.0)
    land(p, pos=0.3)
    assert p.value == pytest.approx(0.3)
    land(p, pos=0.6)
    assert p.value == pytest.approx(0.6), "the row is still the fader"
    assert p.base == pytest.approx(0.3)
    p.apply()                                  # the row gone: the committed value
    assert p.value == pytest.approx(0.3)

    # a push beside a fader row is committed once
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, 0.1, pos=0.3)
    assert p.value == pytest.approx(0.4) and p.base == pytest.approx(0.4)
    land(p, 0.2, pos=0.3)
    assert p.value == pytest.approx(0.5) and p.base == pytest.approx(0.5)
    reg.base_chase(False)
    land(p, 0.2, pos=0.3)
    assert p.value == pytest.approx(0.5)
    land(p, 0.2)                               # the fader row goes: the push alone
    assert p.value == pytest.approx(0.5), "the base already holds the push"


def test_a_knob_turned_under_the_hold_moves_the_base_and_the_look(reg):
    p = declare(reg, "view.a", 0.5)
    reg.base_chase(True)
    land(p, 0.1)
    p.set(0.3)
    land(p, 0.1)
    assert p.value == pytest.approx(0.3) and p.base == pytest.approx(0.3)


def test_the_hold_reaches_continuous_modulatable_patch_params_and_new_ones(reg):
    chain = Analyzer(Analyser())
    meta_reg = build_meta(Control(chain), SimpleNamespace(chain=chain))
    deck = build_patch(ViewState(), meta_reg=meta_reg)
    reached = {p.id for p in deck if chase_reaches(p)}
    assert "shape.1.bright" in reached and "shape.1.rate.XY" in reached and "shape.1.orientation.y" in reached
    for p in deck:
        if p.id in reached:
            assert p.modulatable and p.kind.value == "continuous"
    assert "master.gain" not in reached, "a meta controller param is the room's"
    assert not any(p.id in reached for p in meta_reg)
    deck["macro.1"]                            # declared
    assert not any(i.startswith("macro.") for i in reached), "a macro's base moves its subscribers"
    assert CHASE_PARAM not in reached and not deck[CHASE_PARAM].persist
    assert CHASE_PARAM not in meta_reg, "every deck has its own"

    # a param declared while held joins it
    reg.base_chase(True)
    p = declare(reg, "view.late", 0.5)
    land(p, 0.1)
    assert p.base == pytest.approx(0.6)
    q = declare(reg, "master.late", 0.5, group="master")
    land(q, 0.1)
    assert q.base == pytest.approx(0.5)
    reg.base_chase(False)
    assert not p._chase


def test_one_deck_chasing_leaves_the_other_deck_and_the_shared_params_alone():
    chain = Analyzer(Analyser())
    meta_reg = build_meta(Control(chain), SimpleNamespace(chain=chain))
    a = build_patch(ViewState(), meta_reg=meta_reg)
    b = build_patch(ViewState(), meta_reg=meta_reg)
    a[CHASE_PARAM].set(True)
    assert a.chasing and not b.chasing and not b[CHASE_PARAM].value
    pa, pb = a["shape.1.bright"], b["shape.1.bright"]
    was_a, was_b = pa.base, pb.base
    m = meta_reg["master.gain"]
    gain = m.base
    for q in (pa, pb, m):
        q.modulate(0.05)
        q.apply()
    assert pa.base != pytest.approx(was_a), "this deck's look took it"
    assert pb.base == pytest.approx(was_b), "the other deck's did not"
    assert m.base == pytest.approx(gain), "nor the room's"


def test_one_hold_is_one_undo_step_and_a_restore_brings_its_ledger(rig):
    # one hold is one undo step, however still it goes, and a second hold is a second
    p = routed(rig)
    start = p.base
    rig.reg[CHASE_PARAM].set(True)
    for off in (0.6, 0.65, 0.65):
        rig.out_value[0] = off
        go(rig, 2)
        settle_with(rig)                       # quiet well past the settle time, still held
    assert len(rig.undo.stack) == 1
    rig.reg[CHASE_PARAM].set(False)
    assert labels(rig) == [CHASE_LABEL]
    moved = p.base
    assert moved != pytest.approx(start)
    rig.reg[CHASE_PARAM].set(True)
    rig.out_value[0] = 0.7
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    assert labels(rig) == [CHASE_LABEL, CHASE_LABEL]
    assert rig.undo.undo()
    assert p.base == pytest.approx(moved)
    assert rig.undo.undo()
    assert p.base == pytest.approx(start)

    # an undo under the verb takes the hold back and ends the verb
    rig.undo.clear()
    rig.reg[CHASE_PARAM].set(True)
    rig.out_value[0] = 0.6
    go(rig, 2)
    assert rig.undo.undo()
    assert not rig.reg.chasing and not rig.reg[CHASE_PARAM].value

    # an action open at the press is not pinned
    routed(rig)
    rig.undo.push("an action")
    rig.reg["shape.1.bright"].set(0.123)
    rig.reg[CHASE_PARAM].set(True)
    settle_with(rig)
    rig.reg[CHASE_PARAM].set(False)
    assert labels(rig) == ["an action"]
    assert rig.undo._open is None

    # a restore brings the ledger of the base it brings; a load's holds none
    reg = Registry()
    p = declare(reg, "view.a", 0.5)
    land(p, 0.2)
    reg.base_chase(True)
    land(p, 0.2)
    reg.base_chase(False)
    assert p.base == pytest.approx(0.7)
    # an undo's state says what that base held
    reg.restore({"view.a": 0.7}, trims={"view.a": 0.2})
    land(p, 0.2)
    assert p.value == pytest.approx(0.7), "not 0.9"
    # a base that held nothing: the route rides in full
    reg.restore({"view.a": 0.5}, trims={})
    land(p, 0.2)
    assert p.value == pytest.approx(0.7) and p.base == pytest.approx(0.5)
    # the same base through a road with no state, a load's: it holds no commit
    reg.restore({"view.a": 0.7}, trims={"view.a": 0.2})
    reg.restore({"view.a": 0.7})
    land(p, 0.2)
    assert p.value == pytest.approx(0.9)


def test_take_running_makes_the_next_landing_here_equal_the_next_landing_there():
    chain = Analyzer(Analyser())
    meta_reg = build_meta(Control(chain), SimpleNamespace(chain=chain))
    a = build_patch(ViewState(), meta_reg=meta_reg)
    b = build_patch(ViewState(), meta_reg=meta_reg)
    only_a = declare(a, "view.only_a", 0.3)
    only_b = declare(b, "view.only_b", 0.3)
    fired = {"a": 0, "b": 0}
    trig = {name: deck.trigger("view.kick", "kick", lambda n=name: fired.__setitem__(n, fired[n] + 1),
                               group="view") for name, deck in (("a", a), ("b", b))}
    ids = [p.id for p in a if part_of(p) == "patch" and p.modulatable and p.id in b
           and p.kind.value != "trigger"]
    kinds = {a[i].kind.value for i in ids}
    assert {"continuous", "toggle"} <= kinds
    # deck a is in the middle of a chase: bases adopted, a ledger committed, toggles on
    a.base_chase(True)
    for pid in ids:
        a[pid].modulate(0.6)
        a[pid].apply()
    a.base_chase(False)
    assert any(a[pid]._trim for pid in ids)
    assert all(b[pid]._base is None for pid in ids)
    only_a.modulate(0.2)
    only_a.apply()
    trig["a"].modulate(1.0)                    # deck a's trigger is past its rising edge
    trig["a"].apply()
    assert fired == {"a": 1, "b": 0}
    shared = {p.id: (p.base, p.get()) for p in meta_reg if p.kind.value != "trigger"}
    before = writes.serial()
    b.take_running(a)
    assert writes.serial() > before, "a take is a write"
    assert {p.id: (p.base, p.get()) for p in meta_reg if p.kind.value != "trigger"} == shared
    # the trigger's edge came along: held high, neither deck fires again
    for t in trig.values():
        t.modulate(1.0)
        t.apply()
    assert fired == {"a": 1, "b": 0}
    # the next landing here equals the next landing there, for every patch param
    for push in (0.1, -0.2, 0.0):
        for pid in ids:
            a[pid].modulate(push)
            b[pid].modulate(push)
        a.apply()
        b.apply()
        for pid in ids:
            assert b[pid].get() == pytest.approx(a[pid].get()), (pid, push)
    # shared params are one object, and a missing id is left alone
    assert all(b[p.id] is a[p.id] for p in meta_reg)
    assert only_b._base is None and only_b.value == pytest.approx(0.3)
    assert "view.only_a" not in b
