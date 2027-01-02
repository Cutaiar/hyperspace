"""The DDJ-FLX4's profile: the order node mode fills it in, and what it leaves alone."""

from support.meta_controller import DESK
from support.midi import cc
from support.node_desk import pick_node, rig  # noqa: F401

from hyperspace import ddjflx4
from hyperspace.routing import ABS14

FILTER_1, FILTER_2 = "cc:6:23", "cc:6:24"


def test_node_mode_fills_the_flx4_in_its_ranked_order_with_nothing_heard(rig):  # noqa: F811
    node, params = pick_node(rig.one)
    rig.desk.entry = {"profile": "ddj-flx4"}
    rig.midi.heard = None
    rig.one.table.midi_roles = ("the-desk", DESK)   # as the app lists it: not the bare rows' desk
    assert rig.nd1.enter(DESK, node) is None
    rows = rig.nd1.rows(DESK)
    assert [b.bare for b in rows] == list(ddjflx4.FREEDOMS[:len(rows)])
    assert {b.device for b in rows} == {DESK}
    assert [b.target for b in rows] == params[:len(rows)]
    assert [b.op for b in rows[:3]] == [ABS14, ABS14, "abs"][:len(rows[:3])]


def test_a_ranked_knob_moves_its_param_through_both_halves(rig):  # noqa: F811
    node, params = pick_node(rig.one)
    rig.desk.entry = {"profile": "ddj-flx4"}
    rig.midi.heard = None
    assert rig.nd1.enter(DESK, node) is None
    p = rig.one.reg[params[0]]
    rig.push(cc(23, 0, 6), cc(55, 0, 6))
    for _ in range(30):
        rig.push(cc(23, 127, 6), cc(55, 127, 6))
    assert p.norm == 1.0


def test_the_music_controls_are_never_filled():
    names = {c.source: c.label for c in ddjflx4.LAYOUT}
    left_alone = {"CH FADER", "CROSSFADER", "TEMPO", "MASTER LEVEL", "HEADPHONES MIX",
                  "HEADPHONES LEVEL"}
    assert not left_alone & {names[s] for s in ddjflx4.FREEDOMS}
    assert ddjflx4.rank(FILTER_1) == 1 and ddjflx4.rank(FILTER_2) == 2


def test_the_layout_names_each_address_once_inside_its_grid():
    sources = [c.source for c in ddjflx4.LAYOUT]
    assert len(sources) == len(set(sources))
    for i, a in enumerate(ddjflx4.LAYOUT):
        assert a.x >= 0 and a.y >= 0
        assert a.x + a.w <= ddjflx4.LAYOUT_W + 1e-6 and a.y + a.h <= ddjflx4.LAYOUT_H + 1e-6
        for b in ddjflx4.LAYOUT[i + 1:]:
            assert (a.x + a.w <= b.x + 1e-6 or b.x + b.w <= a.x + 1e-6
                    or a.y + a.h <= b.y + 1e-6 or b.y + b.h <= a.y + 1e-6), (a.name, b.name)
    # the Beat FX knob answers to either channel its switch picks
    assert ddjflx4.control_name("cc@ddj-flx4:5:2") == "BEAT FX LEVEL"
    assert ddjflx4.control_name("cc:0:7") == "EQ HI, channel 1"
