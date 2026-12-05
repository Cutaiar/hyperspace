"""Bank membership: stable ids, gaps, caps, and round-trips through patch
and undo."""

import math
from types import SimpleNamespace

import pytest
from support.modulator_wiring import frame, make_app, one_shot
from support.modulator_wiring import rig as wiring_rig

from hyperspace import lfo, modbank, undo
from hyperspace.lfo import SHAPES, LFOs
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.tempo import Clock
from hyperspace.tempo import register as register_tempo


class Voice:
    def __init__(self):
        self.level, self.out, self.at = 0.25, 0.0, None

    def step(self, dt, t, clock):
        self.out = self.level
        return self.out


class Toy(modbank.Bank):
    SCHEME, LABEL, KEY = "toy", "Toy", "toys"
    DEFAULT = (1, 2)

    def make(self):
        return Voice()


def declare_toy(reg, n, v):
    reg.continuous(f"toy.{n}.level", f"Toy {n} level", lambda v=v: v.level,
                   lambda x, v=v: setattr(v, "level", float(x)), group="toy")


def rig(ids=None):
    reg = Registry()
    c = Clock(now=lambda: 0.0)
    lfos = LFOs(seed=1)
    register_tempo(reg, c)
    lfo.register(reg, lfos, c)
    if ids is not None:
        lfos.set(ids)
    return reg, c, lfos


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def test_ids_are_stable_and_a_new_voice_takes_one_past_the_highest_held():
    reg = Registry()
    bank = Toy()
    bank.bind(reg, declare_toy)
    assert bank.ids() == [1, 2] and "toy.2.level" in reg
    assert bank.next_id() == 3 and bank.add() == 3 and "toy.3.level" in reg
    assert bank.remove(2) and "toy.2.level" not in reg and bank.ids() == [1, 3]
    assert not bank.remove(2)
    assert bank.next_id() == 4                  # one past the highest, never the gap
    bank.remove(3)
    assert bank.next_id() == 4                  # the top id too: never reused this session
    with pytest.raises(ValueError):
        bank.add(1)                             # there already
    while bank.can_add():
        bank.add()
    assert len(bank) == modbank.MAX == lfo.MAX == 16
    with pytest.raises(ValueError):
        bank.add()


def test_removing_lfo_2_leaves_lfo_3_on_lfo_2():
    reg, c, lfos = rig()
    three = lfos.voice(3)
    lfos.remove(2)
    assert lfos.ids() == [1, 3, 4] and lfos[2] is three
    assert "lfo.2.depth" not in reg and "lfo.3.depth" in reg
    reg["lfo.3.depth"].set(0.4)
    assert three.depth == 0.4                   # the knob is still LFO 3's
    router = Router(reg, Bindings([Binding("lfo:2", "shape.1.bright", "push", 1.0)]))
    router.use_lfos(lfos, c)
    nodes = router.modgraph.nodes
    assert "lfo:2" in nodes and "lfo:1" not in nodes and nodes["lfo:2"].kind == "lfo"
    assert ("bank", "lfo", 2) in router.__dict__["_plan"]
    assert lfos.add() == 5                      # one past the highest


def test_a_gap_publishes_nan_and_an_empty_label():
    bank = Toy([1, 3])
    bank.step(1 / 60, 0.0, None)
    assert bank.outputs[0] == 0.25 and math.isnan(bank.outputs[1]) and bank.outputs[2] == 0.25
    assert bank.labels == ["Toy 1", "", "Toy 3"]
    with pytest.raises(IndexError):
        bank[1]                                 # lane 1 is the gap


def _lfo_case():
    """(reg, step, bank, removed id, dead target, live target, labels, next id)."""
    reg, c, lfos = rig()
    reg.continuous("shape.1.bright", "bright", lambda: 0.0, lambda v: None)
    table = Bindings([Binding("lfo:1", "shape.1.bright", "push", 1.0),
                      Binding("lfo:2", "lfo.4.depth", "push", 1.0)])
    router = Router(reg, table)
    router.use_lfos(lfos, c)
    lfos.voice(3).shape = SHAPES.index("square")
    return SimpleNamespace(
        reg=reg, router=router, bank=lfos, scheme="lfo", gone=2, dead="shape.1.bright",
        live="lfo.4.depth", labels=["LFO 1", "", "LFO 3", "LFO 4"], next_id=5,
        step=lambda t: (router.modulate(None, 1 / 60, now=t), reg.apply()))


def _env_case():
    r = wiring_rig([Binding("env:5", "t.x", "push", 1.0),
                    Binding("env:6", "t.y", "push", 1.0)])
    r.reg.continuous("t.y", "y", lambda: 0.0, lambda v: None, group="view")
    assert (r.envs.add(), r.envs.add()) == (6, 7)
    for n in (6, 7):
        one_shot(r, n, attack=0.1, decay=0.2, release=0.3)
        r.envs.fire(n, at=0.0)
    return SimpleNamespace(
        reg=r.reg, router=r.router, bank=r.envs, scheme="env", gone=6, dead="t.x",
        live="t.y", labels=None, next_id=8, step=lambda t: frame(r, t))


@pytest.mark.parametrize("case", [_lfo_case, _env_case], ids=["lfo", "extra-envelope"])
def test_a_route_from_a_removed_voice_goes_dormant(case):
    k = case()
    k.step(0.05)
    assert k.reg[k.dead].modulated and k.reg[k.live].modulated   # both drive while they exist
    assert k.bank.remove(k.gone)
    k.step(0.1)
    lane = k.gone - 1
    assert math.isnan(k.router.feeds[k.scheme][lane])
    assert not k.reg[k.dead].modulated          # NaN: no reading, the row lets go
    assert k.reg[k.live].modulated              # a neighbour still drives
    if k.labels is not None:
        assert k.router.labels[k.scheme] == k.labels
    assert k.bank.next_id() == k.next_id        # the id is not reused


def test_parse_cleans_a_files_membership_list():
    assert Toy.parse(None) == ([1, 2], [])
    ids, notes = Toy.parse([7, 3, 3, "x", True, 0, 1])
    assert ids == [1, 3, 7] and len(notes) == 4
    ids, notes = Toy.parse("nope")
    assert ids == [1, 2] and notes
    ids, notes = Toy.parse(list(range(1, 20)))
    assert ids == list(range(1, 17)) and notes


def test_set_touches_only_the_voices_that_differ():
    reg = Registry()
    bank = Toy([1, 2, 3])
    bank.bind(reg, declare_toy)
    keep = reg["toy.1.level"]
    bank.voice(1).level = 0.9
    bank.set([1, 3, 5])
    assert bank.ids() == [1, 3, 5] and reg["toy.1.level"] is keep
    assert bank.voice(1).level == 0.9 and bank.voice(5).level == 0.25


def test_undo_of_an_add_or_remove_restores_the_voice_and_its_params():
    reg, _, lfos = rig()
    u = undo.Undo(reg, Bindings([]), banks=lambda: {"lfo": lfos})
    undo.install(u)
    try:
        t = [0.0]

        def settle():
            for _ in range(3):
                t[0] += 1.0
                u.tick(t[0])

        reg["lfo.2.depth"].set(0.3)
        settle()
        undo.push("delete LFO 2")
        lfos.remove(2)
        settle()
        assert "lfo.2.depth" not in reg
        assert u.undo()
        assert lfos.ids() == [1, 2, 3, 4] and reg["lfo.2.depth"].base == pytest.approx(0.3)
        assert lfos.voice(2).depth == pytest.approx(0.3)
        assert u.redo() and lfos.ids() == [1, 3, 4]
        assert u.undo() and reg["lfo.2.depth"].base == pytest.approx(0.3)
        settle()
        undo.push("add LFO")
        n = lfos.add()
        reg[f"lfo.{n}.rate"].set(3.0)
        settle()
        assert u.undo() and lfos.ids() == [1, 2, 3, 4] and "lfo.5.rate" not in reg
        assert u.redo() and lfos.ids() == [1, 2, 3, 4, 5]
        assert reg["lfo.5.rate"].base == pytest.approx(3.0)
    finally:
        undo.install(None)


def test_a_patch_with_gaps_in_its_lfos_round_trips(app):
    app.lfos.set([1, 3, 7])
    app.reg["lfo.7.depth"].set(0.25)
    app.reg["lfo.3.sync"].set(2)
    doc = app.loaded_patch.document("gaps")
    assert doc["lfos"] == [1, 3, 7] and doc["values"]["lfo.7.depth"] == 0.25
    app.lfos.set([1, 2, 3, 4])                  # somewhere else entirely
    assert app.loaded_patch.load_doc(doc) == []       # every id known: none unknown
    assert app.lfos.ids() == [1, 3, 7]
    assert app.reg["lfo.7.depth"].value == pytest.approx(0.25)
    assert app.reg["lfo.3.sync"].value == 2
    assert app.loaded_patch.document("gaps")["values"] == doc["values"]


def test_an_old_patch_without_the_keys_loads_the_default_banks_and_an_empty_pattern(app):
    app.lfos.set([1, 3])
    app.envs.add()
    app.seq.lanes[0].steps[0] = 1.0
    doc = app.loaded_patch.document("old")
    assert doc["lfos"] == [1, 3] and doc["envs"] == [1, 2, 3, 4, 5, 6]
    for key in ("lfos", "envs"):                # a file written without the keys
        del doc[key]
    doc["values"] = {k: v for k, v in doc["values"].items()
                     if not k.startswith(("env.", "seq."))}
    app.loaded_patch.load_doc(doc)
    assert app.lfos.ids() == [1, 2, 3, 4] and "lfo.2.depth" in app.reg
    assert app.envs.ids() == [1, 2, 3, 4, 5]
    assert all(not any(lane.steps) for lane in app.seq.lanes)    # an empty pattern
    again = app.loaded_patch.document("again")
    assert "lfos" not in again and "envs" not in again    # the default writes no key


def test_a_membership_change_rebuilds_the_routers_patch():
    reg, c, lfos = rig()
    router = Router(reg, Bindings([]))
    router.use_lfos(lfos, c)
    before = router.modgraph
    serial = reg.serial
    lfos.add()
    assert reg.serial > serial                  # the registry says so...
    after = router.modgraph
    assert after is not before and "lfo:4" in after.nodes   # ...and the patch follows
    assert router.modgraph is after                # cached until the next change
