"""Undo on write (hyperspace/writes.py): a write marks, an offset does not, and
`Undo.tick` takes a fingerprint only when something was marked."""

import importlib
from dataclasses import dataclass, field

import pytest

from hyperspace import undo, writes
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings


@dataclass
class Box(writes.Observed):
    a: float = 0.0
    b: float = 0.0
    run: float = 0.0
    items: list = field(default_factory=lambda: [0.0])

    @property
    def twice(self):
        return self.run * 2

    @twice.setter
    def twice(self, v):
        self.run = v / 2


@pytest.fixture
def rig():
    box, reg = Box(), Registry()
    reg.continuous("x.a", "A", *writes.cell(box, "a"), group="view")
    reg.continuous("x.b", "B", *writes.cell(box, "b"), group="view")
    reg.continuous("x.item", "I", lambda: box.items[0],
                   lambda v: box.items.__setitem__(0, v), group="view")
    table = Bindings([])
    table.bindings = [Binding("lane:0", "x.a", "push", 0.5)]
    u = undo.Undo(reg, table)
    u.box, u.looks = box, []
    take = u._fingerprint

    def counted():
        u.looks.append(1)
        return take()

    u._fingerprint = counted
    return u


def looked(u, now=1.0) -> bool:
    """Did this tick take a fingerprint? (Off the oracle, which takes one always.)"""
    was, undo.oracle = undo.oracle, None
    u.looks.clear()
    try:
        u.tick(now)
    finally:
        undo.oracle = was
    return bool(u.looks)


def test_an_idle_or_performer_only_frame_takes_no_fingerprint(rig):
    assert not looked(rig) and not looked(rig)

    p = rig.reg["x.a"]
    p.modulate(0.1)
    p.apply()
    assert looked(rig)
    for k in range(5):                       # the offset moves the object every frame
        p.modulate(0.1 * k)
        p.apply()
        assert not looked(rig)
    p.apply()
    assert looked(rig)
    rig.tick(9.0)
    assert not rig.stack

    from hyperspace import sequencer as sq
    reg, seq = Registry(), sq.Sequencer()
    sq.register(reg, seq)
    q = reg["seq.1.1"]
    q.modulate(0.0)
    q.apply()
    at = writes.serial()
    for u in (1.0, 0.0, 1.0):
        q.modulate(u)
        q.apply()
        assert seq.lanes[0].steps[0] == u
    assert writes.serial() == at


def _declare_second_param_on_a_cell(u):
    u.reg.continuous("x.too", "Too", *writes.cell(u.box, "b"), group="other", persist=False)
    other = u.reg["x.too"]
    other.modulate(0.4)                      # an offset there is x.b's base
    other.apply()


def _then_offset_on_the_shared_cell(u):
    other = u.reg["x.too"]
    other.modulate(0.7)
    other.apply()


def _unmarking_row(u):
    class Row:
        pass

    row = Row()
    for k in undo.ROW_FIELDS:
        setattr(row, k, None)
    u.table.bindings.append(row)


def _discarded_fingerprint(u):
    u.reg["x.a"].set(0.5)
    u._fingerprint()


@pytest.mark.parametrize("write, every_frame, after", [
    (lambda u: u.reg["x.a"].set(0.5), False, None),
    (lambda u: u.reg["x.a"].nudge(0.25), False, None),
    (lambda u: u.reg["x.a"].follow(0.25), False, None),
    (lambda u: setattr(u.box, "a", 0.5), False, None),                     # round Param
    (lambda u: u.box.items.__setitem__(0, 0.5), False, None),              # read, not marked
    (lambda u: setattr(u.table.bindings[0], "value", 0.75), False, None),  # a row in place
    (lambda u: u.table.bindings.append(Binding("lane:1", "x.b", "push")), False, None),
    (lambda u: u.table.bindings.clear(), False, None),
    (lambda u: u.reg.toggle("x.new", "N", lambda: False, lambda v: None, group="view"),
     False, None),
    (_declare_second_param_on_a_cell, False, _then_offset_on_the_shared_cell),
    (_unmarking_row, True, None),
    (_discarded_fingerprint, False, None),
], ids=["set", "nudge", "follow", "cell_attr", "item", "row_in_place", "row_append",
        "rows_clear", "declare", "shared_cell", "unmarking_rows", "discarded_fingerprint"])
def test_every_road_of_a_write_is_looked_at_the_frame_it_lands(rig, write, every_frame, after):
    write(rig)
    assert looked(rig)
    if every_frame:
        assert looked(rig) and looked(rig)
        return
    assert not looked(rig)
    if after is not None:
        after(rig)
        assert looked(rig)


def test_a_write_under_a_performer_marks_when_the_base_takes_it(rig):
    p = rig.reg["x.a"]
    p.modulate(0.1)
    p.apply()
    rig.tick(1.0)
    rig.box.a = 0.9
    rig.tick(1.1)
    p.modulate(0.1)
    p.apply()
    assert looked(rig, 1.2)
    assert rig.stack and rig._open is not None


def test_a_param_declared_again_under_its_id_is_looked_at(rig):
    """A shader reload builds a new value and declares its param again over it:
    nothing is written, and the ids keep their order. The next tick looks, and
    an undo of a later edit restores the new base."""
    new = Box(b=3.0)
    rig.tick(0.0)
    assert not looked(rig, 1.0)
    ids = [q.id for q in rig.reg]
    rig.reg.remove("x.item")
    rig.reg.remove("x.b")
    rig.reg.continuous("x.b", "B", *writes.cell(new, "b"), group="view")
    rig.reg.continuous("x.item", "I", lambda: rig.box.items[0],
                       lambda v: rig.box.items.__setitem__(0, v), group="view")
    assert [q.id for q in rig.reg] == ids                   # the same ids, in the same order
    assert looked(rig, 2.0)
    assert not looked(rig, 3.0)                             # once: the fast path is back
    rig.reg["x.b"].set(5.0)
    rig.tick(4.0)
    rig.tick(4.0 + undo.SETTLE_S + 1.0)
    assert new.b == 5.0
    assert rig.undo()
    assert new.b == 3.0


def test_an_observed_attribute_marks_only_on_a_real_change(rig):
    at = writes.serial()
    rig.box.a = rig.box.a
    rig.box.run = 5.0
    Box()
    assert writes.serial() == at

    rig.box.a = 0.5
    rig.tick(1.0)
    rig.tick(2.0)
    assert [s.label for s in rig.stack] == ["A 0.00 → 0.50"]


_DICT_CHANGES = [
    lambda d: d.__setitem__("k", 2), lambda d: d.update(k=2), lambda d: d.pop("k"),
    lambda d: d.clear(), lambda d: d.setdefault("z", 1), lambda d: d.__delitem__("k"),
    lambda d: d.popitem(), lambda d: d.__ior__({"k": 3})]
_LIST_CHANGES = [
    lambda x: x.__setitem__(0, 2), lambda x: x.__setitem__(slice(None), [5]),
    lambda x: x.append(1), lambda x: x.extend([1]), lambda x: x.insert(0, 1),
    lambda x: x.pop(), lambda x: x.clear(), lambda x: x.remove(1), lambda x: x.reverse(),
    lambda x: x.sort(), lambda x: x.__delitem__(0), lambda x: x.__iadd__([1]),
    lambda x: x.__imul__(2)]


@pytest.mark.parametrize("cls, of, make, change", (
    [(writes.ObservedDict, dict, lambda: writes.ObservedDict(k=1), c) for c in _DICT_CHANGES]
    + [(writes.ObservedList, list, lambda: writes.ObservedList([1]), c)
       for c in _LIST_CHANGES]))
def test_every_mutation_of_an_observed_dict_or_list_marks(cls, of, make, change):
    x = make()
    at = writes.serial()
    change(x)
    assert writes.serial() > at

    # A method a later Python gives a dict or a list is one more road.
    reads = {"copy", "count", "fromkeys", "get", "index", "items", "keys", "values"}
    roads = {n for n in vars(of) if not n.startswith("__")} - reads
    roads |= {"__setitem__", "__delitem__"} | ({"__ior__"} if of is dict else
                                              {"__iadd__", "__imul__"})
    assert roads <= set(vars(cls)), of


def test_cell_and_key_puts_carry_a_cell_only_when_observable_and_do_not_mark():
    class Plain:
        a = 0.0

    assert not hasattr(writes.getter(Box(), "twice"), "cell")
    assert not hasattr(writes.getter(Plain(), "a"), "cell")
    get, put = writes.cell(Plain(), "a", int)
    put(2.7)
    assert get() == 2

    d = writes.ObservedDict(k=1)
    _get, put = writes.key(d, "k")
    at = writes.serial()
    put(5)
    assert d["k"] == 5 and writes.serial() == at


def test_the_settings_behind_params_mark_by_every_road():
    from hyperspace import sequencer as sq
    reg, seq = Registry(), sq.Sequencer()
    sq.register(reg, seq)
    u = undo.Undo(reg, Bindings([]))
    assert u._polled == []
    lane = seq.lanes[0]
    for write in (lambda: lane.steps.__setitem__(2, 0.5),        # in place
                  lambda: setattr(lane, "steps", [1.0] * sq.STEPS),   # a plain list...
                  lambda: lane.steps.__setitem__(slice(0, 2), [0.0, 0.0]),    # ...is one that marks
                  lambda: setattr(lane, "mute", True), lambda: setattr(lane, "env", 4),
                  lambda: setattr(seq, "gate", 0.9), lambda: reg["seq.2.3"].toggle()):
        u.tick(1.0)
        at = writes.serial()
        write()
        assert writes.serial() > at
    u.tick(1.0)
    at = writes.serial()
    seq.k_last, seq.playhead, seq.pulses = 3, 2, (1.0,) * 5      # the run's own: no edit
    assert writes.serial() == at

    from hyperspace.hands import HandSettings
    from hyperspace.hands import core as hc
    reg, s = Registry(), HandSettings.from_config({})
    hc.register(reg, s)
    u = undo.Undo(reg, Bindings([]))
    assert u._polled == []
    a = s.axes[0]
    for write in (lambda: setattr(a, "out", "cc14"), lambda: setattr(a, "invert", not a.invert),
                  lambda: setattr(s, "smooth", 3.0), lambda: reg["hands.sel.return"].set(2.0),
                  lambda: reg[f"hands.{a.name}.rest"].step(1)):
        u.tick(1.0)
        at = writes.serial()
        write()
        assert writes.serial() > at
    a.curve = 0.7
    u.tick(1.0)
    at = writes.serial()
    hc.mirror(s, a.name)                 # the other hand's axis, set round its params
    assert writes.serial() > at


def test_a_reload_keeps_the_serial_the_cells_and_live_objects_marking():
    at = writes.serial()
    names = writes._names[(Box.__module__, Box.__qualname__)]
    old = {k: writes.__dict__[k] for k in ("Observed", "ObservedDict")}
    try:
        importlib.reload(writes)
        assert writes.serial() == at
        assert writes._names[(Box.__module__, Box.__qualname__)] is names
    finally:
        writes.__dict__.update(old)          # the classes every module here was built on

    # The reloader re-classes what it knows and leaves the rest (the axes, the lanes of a
    # registry) of the old class: each still marks.
    from hyperspace import sequencer as sq
    reg, seq = Registry(), sq.Sequencer()
    sq.register(reg, seq)
    kept = dict(vars(sq))
    try:
        importlib.reload(sq)
        seq.__class__ = sq.Sequencer                  # re-classed
        seq.lanes[0].__class__ = sq.Lane
        for write in (lambda: setattr(seq, "swing", 0.2), lambda: setattr(seq.lanes[0], "mute", True),
                      lambda: setattr(seq.lanes[1], "mute", True),        # left as it was
                      lambda: setattr(seq.lanes[0], "steps", [1.0] * 8),
                      lambda: seq.lanes[0].steps.__setitem__(0, 0.0),
                      lambda: seq.lanes[1].steps.__setitem__(0, 1.0)):
            at = writes.serial()
            write()
            assert writes.serial() > at
    finally:
        vars(sq).update(kept)
