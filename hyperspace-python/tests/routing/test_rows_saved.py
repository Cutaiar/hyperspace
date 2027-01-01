# ruff: noqa: F811 — the fixture `pair_rig` is support.paired_axes', taken as an argument

"""A Binding row saved and read back."""

import dataclasses
import json

import pytest
from support.paired_axes import ScriptedPad
from support.paired_axes import rig as pair_rig  # noqa: F401
from support.presses import deliver

from hyperspace.motion import DEFAULT_ROUTE_FEEL, OFF, Motion
from hyperspace.pads import lanes
from hyperspace.routing import Binding, Bindings, Router

PAIR = "pair:hat.N/hat.S"


def _a_pair_push_survives_a_save_and_reload(rig, row):
    rig.table.add(row)
    rig.table.write()
    saved = [b.to_json() for b in rig.table.routes()]
    assert saved[0]["source"] == PAIR and saved[0]["op"] == "push"
    assert set(saved[0]) <= set(Binding.__dataclass_fields__)      # no new key in a file
    other = Binding.from_json(json.loads(json.dumps(saved[0])))
    assert (other.source, other.op, other.value) == (PAIR, "push", 0.25)
    assert other.motion == DEFAULT_ROUTE_FEEL
    # read and acted on again by a fresh router over fresh sources
    back = Bindings.load(rig.path)
    back.set_routes([other])
    router = Router(rig.reg, back)
    pad = ScriptedPad()
    pad.frame(hat=lanes.HAT_UP)
    deliver(router, pad, 0.0)
    assert router.feeds["pair"][router.lane(PAIR)[1]] == 1.0
    assert router.lane(other.source)[1] >= 0


def _a_pair_step_survives_a_save_and_reload(rig, row):
    rig.table.add(row)
    rig.table.write()
    back = Bindings.load(rig.path)
    assert any(b.source == PAIR and b.op == "step" and b.target == "shape.1.speed"
               for b in back.bindings)


CASES = [
    pytest.param(
        Binding("key:RIGHT", "shape.1.form", "step", 1),
        {"source": "key:RIGHT", "target": "shape.1.form", "op": "step"}, {}, (),
        id="plain"),
    pytest.param(
        Binding("cc:0:48", "shape.1.bright", "abs", feedback="ring", ring=2, pickup=False),
        {"source": "cc:0:48", "target": "shape.1.bright", "op": "abs",
         "feedback": "ring", "pickup": False}, {}, ("caught",),
        id="cc-abs-pickup"),
    pytest.param(
        Binding("lane@analyzer:1", "x", "push", -2, False), None, {"enabled": False}, ("rest",),
        id="disabled-push-without-rest"),
    pytest.param(
        Binding("lane@analyzer:1", "x", "push", 0.5), None, {}, ("rest",), id="rest-is-the-sources"),
    pytest.param(
        Binding("lfo:0", "x", "push", 0.5, rest=0.5), None, {"rest": 0.5}, (), id="own-rest"),
    pytest.param(
        Binding("lfo:0", "x", "push", rest=0.0), None, {"rest": 0.0}, (), id="rest-override"),
    *(pytest.param(
        Binding(src, "shape.1.bright", op, value, pickup=pickup), None, {}, ("pickup",),
        id=f"performer-{src.partition(':')[0]}-{op}")
      for src in ("hand:3", "lane@analyzer:0", "lfo:1", "ext:2")
      for op, value, pickup in (("position", 1.0, False), ("push", 0.5, True))),
    pytest.param(
        Binding("hand:7", "shape.1.bright", "position"), None, {}, ("when",), id="ungated"),
    pytest.param(
        Binding("hand:7", "shape.1.bright", "position", when="hand:18"), None,
        {"when": "hand:18"}, (), id="gated"),
    pytest.param(
        Binding(PAIR, "shape.1.bright", "push", 0.25, motion=DEFAULT_ROUTE_FEEL), None,
        {"source": PAIR, "op": "push"}, (), id="pair-push"),
    pytest.param(
        Binding(PAIR, "shape.1.speed", "step", 2.0), None, {"source": PAIR, "op": "step"}, (),
        id="pair-step"),
]


@pytest.mark.parametrize(("row", "written", "present", "absent"), CASES)
def test_a_row_writes_only_what_differs_and_reads_back_equal(pair_rig, row, written, present,
                                                             absent):
    d = row.to_json()
    if written is not None:
        assert d == written
    assert {k: d[k] for k in present} == present
    assert not set(absent) & set(d)
    # a performer row never carries pickup: it reads back as the default
    same = dataclasses.replace(row, pickup=True) if row.is_performer else row
    assert Binding.from_json(d) == same
    assert Binding.from_json({**d, "junk": 1}) == same       # an unknown key is ignored
    if row.source == PAIR and row.op == "push":
        _a_pair_push_survives_a_save_and_reload(pair_rig, row)
    if row.source == PAIR and row.op == "step":
        _a_pair_step_survives_a_save_and_reload(pair_rig, row)


def test_a_rows_motion_files_only_its_modes_knobs_and_reads_back_the_same_spring():
    assert Motion("follow", 0.01, 0.5).to_json() == {"mode": "follow", "atk": 0.01, "rel": 0.5}
    assert Motion("spring", dur=0.5, bounce=0.3).to_json() == \
        {"mode": "spring", "dur": 0.5, "bounce": 0.3}
    assert Motion.from_json({"mode": "wobble", "zzz": 1}) == OFF
    assert Motion.from_json(None) is None
    # a row with no motion has no key; a spring on it round-trips equal
    b = Binding("axis:LX", "instances.1.amplitude", "push", 0.5)
    assert "motion" not in b.to_json()
    b.motion = Motion("spring", dur=0.5, bounce=0.5)
    d = b.to_json()
    assert d["motion"] == {"mode": "spring", "dur": 0.5, "bounce": 0.5}
    back = Binding.from_json(d)
    assert back.motion == b.motion and back == b
    assert Binding.from_json({**d, "motion": {"mode": "off"}}).motion == OFF
    # a spring written as hz and damping reads as the same spring, and files out as dur/bounce
    old = Motion.from_json({"mode": "spring", "hz": 2.0, "damp": 0.7})
    assert (old.dur, old.bounce) == pytest.approx((0.5, 0.3))
    assert (old.hz, old.damp) == pytest.approx((2.0, 0.7))
    assert old.to_json() == {"mode": "spring", "dur": pytest.approx(0.5),
                             "bounce": pytest.approx(0.3)}
    # the new knobs win over stale ones beside them
    both = Motion.from_json({"mode": "spring", "dur": 1.0, "bounce": 0.0, "hz": 9})
    assert (both.dur, both.bounce) == (1.0, 0.0)
