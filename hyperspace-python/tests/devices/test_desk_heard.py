"""A generic desk's heard controls: its knobs and faders as heard, kept on this Mac, filled by node mode."""

from __future__ import annotations

import json

import pytest
from support.meta_controller import DESK
from support.node_desk import pick_node, rig  # noqa: F401

from hyperspace import desk_heard, node_desk
from hyperspace.desk_heard import ABS, ABS14, MIN_MSGS, HeardControls
from hyperspace.routing import ABS14 as ROUTING_ABS14


def turn14(heard: HeardControls, ch: int, n: int, steps: int = MIN_MSGS) -> None:
    """A 14-bit control moved: MSB then LSB, the MSB mostly the same (FLX4-style)."""
    for i in range(steps):
        heard.hear(ch, n, 64)
        heard.hear(ch, n + 32, i * 9)


def turn(heard: HeardControls, ch: int, n: int, values) -> None:
    for v in values:
        heard.hear(ch, n, v)


def test_controls_are_classified_and_kept_in_the_order_first_moved():
    s = HeardControls()
    turn(s, 6, 7, range(10, 10 + MIN_MSGS))         # a 7-bit fader
    turn14(s, 0, 19)                                # a 14-bit channel fader
    turn(s, 0, 33, [65] * MIN_MSGS)                 # a jog: one value again and again
    turn(s, 0, 40, [0, 127] * 3)                    # a button on a CC: two values only
    assert s.controls == [("cc:6:7", ABS), ("cc:0:19", ABS14)]
    assert s.freedoms() == [("cc:6:7",), ("cc:0:19",)]
    assert s.op_of("cc:0:19") == ABS14 and s.op_of("cc:6:7") == ABS
    assert desk_heard.ABS14 == ROUTING_ABS14


def test_nothing_is_judged_before_enough_messages():
    s = HeardControls()
    turn(s, 0, 5, range(MIN_MSGS - 1))
    assert s.controls == []
    s.hear(0, 5, 99)
    assert s.controls == [("cc:0:5", ABS)]


def test_a_low_half_heard_first_is_dropped_once_its_pair_is_known():
    s = HeardControls()
    turn(s, 0, 51, range(1, 1 + MIN_MSGS))          # LSB before anything else, judged abs
    assert s.controls == [("cc:0:51", ABS)]
    turn14(s, 0, 19)
    assert s.controls == [("cc:0:19", ABS14)]


@pytest.mark.parametrize("first", [19, 51])
def test_two_separate_faders_32_apart_stay_two_controls_in_either_order(first):
    s = HeardControls()
    second = 70 - first
    turn(s, 0, first, range(10, 10 + MIN_MSGS))
    turn(s, 0, second, range(40, 40 + MIN_MSGS + 1))   # its first message meets the other's last
    assert sorted(s.controls) == [("cc:0:19", ABS), ("cc:0:51", ABS)]


def test_the_serial_moves_when_a_low_half_is_replaced_by_its_pair():
    s = HeardControls()
    turn(s, 0, 51, range(1, 1 + MIN_MSGS))
    before = s.serial
    turn14(s, 0, 19)
    assert len(s.controls) == 1 and s.serial != before


def test_the_heard_controls_are_kept_per_port_and_merged_on_disk(tmp_path):
    s = HeardControls("DDJ-FLX4", tmp_path)
    turn14(s, 0, 19)
    assert desk_heard.wait(5)
    other = HeardControls("nanoKONTROL", tmp_path)
    turn(other, 0, 2, range(MIN_MSGS))
    assert desk_heard.wait(5)

    again = HeardControls("DDJ-FLX4", tmp_path)
    assert again.controls == [("cc:0:19", ABS14)]
    turn(again, 6, 7, range(20, 20 + MIN_MSGS))
    assert desk_heard.wait(5)
    doc = json.loads((tmp_path / desk_heard.FILE).read_text())
    assert doc["schema"] == desk_heard.SCHEMA
    assert doc["desks"]["DDJ-FLX4"] == [{"source": "cc:0:19", "op": ABS14},
                                        {"source": "cc:6:7", "op": ABS}]
    assert doc["desks"]["nanoKONTROL"] == [{"source": "cc:0:2", "op": ABS}]


def test_an_unreadable_file_reads_as_nothing_known(tmp_path):
    (tmp_path / desk_heard.FILE).write_text("{ half written")
    assert HeardControls("DDJ-FLX4", tmp_path).controls == []


def test_no_port_or_no_home_keeps_the_heard_controls_for_the_run_only(tmp_path):
    s = HeardControls(None, tmp_path)
    turn(s, 0, 1, range(MIN_MSGS))
    assert s.controls and not (tmp_path / desk_heard.FILE).exists()


def test_a_generic_desk_is_refused_until_heard_then_fills_what_it_has(rig):  # noqa: F811
    node, params = pick_node(rig.one)
    rig.desk.entry = {"profile": "generic"}
    rig.midi.heard = HeardControls()
    assert rig.nd1.refusal(DESK, node) == node_desk.NO_SHAPE.format(role=DESK)

    turn14(rig.midi.heard, 5, 3)
    turn(rig.midi.heard, 5, 9, range(30, 30 + MIN_MSGS))
    assert rig.nd1.refusal(DESK, node) is None
    assert rig.nd1.enter(DESK, node) is None
    rows = rig.nd1.rows(DESK)
    assert [(b.source, b.op) for b in rows] == [("cc:5:3", ROUTING_ABS14), ("cc:5:9", "abs")]
    assert [b.target for b in rows] == params[:2]


def test_a_heard_14_bit_control_moves_its_param_through_both_halves(rig):  # noqa: F811
    from support.midi import cc
    node, params = pick_node(rig.one)
    rig.desk.entry = {"profile": "generic"}
    rig.midi.heard = HeardControls()
    turn14(rig.midi.heard, 5, 3)
    assert rig.nd1.enter(DESK, node) is None
    p = rig.one.reg[params[0]]
    start = p.norm
    rig.push(cc(3, 0, 5), cc(35, 0, 5))             # below the param, then through it: caught
    for _ in range(30):
        rig.push(cc(3, 127, 5), cc(35, 127, 5))
    assert rig.midi._hw[("cc", 5, 3)] == pytest.approx(1.0)     # read as one 14-bit value
    assert p.norm > start
    rig.push(cc(3, 64, 5), cc(35, 1, 5))
    assert rig.midi._hw[("cc", 5, 3)] == pytest.approx((64 * 128 + 1) / 16383)


def test_node_mode_rows_follow_a_low_half_replaced_by_its_14_bit_pair(rig):  # noqa: F811
    node, _ = pick_node(rig.one)
    rig.desk.entry = {"profile": "generic"}
    rig.midi.heard = HeardControls()
    turn(rig.midi.heard, 5, 35, range(1, 1 + MIN_MSGS))
    assert rig.nd1.enter(DESK, node) is None
    assert [(b.source, b.op) for b in rig.nd1.rows(DESK)] == [("cc:5:35", "abs")]
    turn14(rig.midi.heard, 5, 3)
    assert [(b.source, b.op) for b in rig.nd1.rows(DESK)] == [("cc:5:3", ROUTING_ABS14)]
