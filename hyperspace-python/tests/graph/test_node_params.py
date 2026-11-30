"""Each graph node's params come with its node and go with it, and land in the
renderer's view state."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from lifted import lifted
from support.graph_segment import FIXTURE
from support.graph_switch import section
from support.loadable import boot
from support.modulator_wiring import make_app

from hyperspace import params, view
from hyperspace.view import BODYMASK_QUADS, HANDMASK_EYES, MatteState, SegmentState


def _switch():
    from hyperspace.params import Kind, Registry, declare_switches

    r = Registry()
    assert declare_switches(r, ["switch", "switch.2"]) == ["switch.select", "switch.2.select"]
    p = r["switch.2.select"]
    assert p.kind is Kind.ENUM and p.names == ["off", *[str(i) for i in range(1, 9)]]
    assert p.value == 0 and p.group == "switch" and p.modulatable and p.persist
    p.set(4)
    assert declare_switches(r, ["switch", "switch.2"]) == []
    assert r["switch.2.select"].value == 4                 # kept while it is named
    assert declare_switches(r, ["switch"]) == ["switch.2.select"]
    assert "switch.2.select" not in r and "switch.select" in r


def _delay():
    from hyperspace.view import DELAY_EVERY

    reg = params.Registry()
    made = params.declare_delays(reg, ["delay", "delay.2"])
    assert sorted(made) == sorted(params.delay_ids("delay") + params.delay_ids("delay.2"))
    assert all(reg[pid].group == params.DELAY_GROUP == "delay" for pid in made)
    assert params.DELAY_GROUP in params.PATCH_GROUPS
    reg["delay.frames"].set(5)
    reg["delay.2.every"].set(DELAY_EVERY.index("1/4"))
    assert reg.delay_state["delay"].frames == 5
    assert DELAY_EVERY[reg.delay_state["delay.2"].every] == "1/4"
    kept = reg.delay_state["delay"]
    assert params.declare_delays(reg, ["delay", "delay.2"]) == []
    assert reg.delay_state["delay"] is kept
    gone = params.declare_delays(reg, ["delay"])
    assert sorted(gone) == sorted(params.delay_ids("delay.2"))
    assert "delay.2" not in reg.delay_state
    assert params.is_delay_id("delay.12.hz") and not params.is_delay_id("delay.1.hz")
    assert not params.is_delay_id("delay.rate")


def _resize():
    reg = params.Registry()
    got = params.declare_resizes(reg, ["resize", "resize.2"])
    ids = params.resize_ids("resize") + params.resize_ids("resize.2")
    assert sorted(got) == sorted(ids) and len(ids) == 16
    for pid in ids:
        assert reg[pid].group == params.RESIZE_GROUP == "resize", pid
        assert reg[pid].modulatable, pid
        assert params.is_resize_id(pid), pid
    assert reg["resize.2.size"].choices == [str(s) for s in view.RESIZE_SIDES]
    assert reg["resize.2.size"].value == 4
    assert reg["resize.crop_w"].value == 1.0
    assert reg["resize.2.crop_h"].lo == 0.01 and reg["resize.crop_x"].lo == 0.0
    assert reg["resize.size"].label == "resize size" and reg["resize.crop_h"].label == (
        "resize crop h")
    gone = params.declare_resizes(reg, ["resize"])
    assert sorted(gone) == sorted(params.resize_ids("resize.2"))
    assert not [p for p in reg if p.id.startswith("resize.2.")]
    assert "resize.2" not in reg.resize_state
    reg["resize.crop_x"].set(0.25)
    assert reg.resize_state["resize"].crop_x == 0.25
    kept = reg.resize_state["resize"]
    assert params.declare_resizes(reg, ["resize"]) == []
    assert reg.resize_state["resize"] is kept
    assert not params.is_resize_id("resize.1.size") and not params.is_resize_id("resize.crop")
    assert params.is_resize_id("resize.12.filter")
    assert params.RESIZE_GROUP in params.PATCH_GROUPS
    groups = params.PATCH_GROUPS
    assert groups.index("resize") == groups.index("switch") + 1


def _segment():
    reg = params.Registry()
    got = params.declare_segments(reg, ["segment", "segment.2"])
    ids = params.segment_ids("segment") + params.segment_ids("segment.2")
    assert sorted(got) == sorted(ids) and len(ids) == 14
    for pid in ids:
        assert reg[pid].group == params.SEGMENT_GROUP == "segment", pid
        assert params.is_segment_id(pid), pid
        key = pid.rpartition(".")[2]
        assert reg[pid].modulatable is (key not in ("mode", "quality")), pid
    st = SegmentState()
    assert (st.mode, st.quality, st.feather, st.smooth, st.on, st.sense, st.learn) == \
        (0, 0, 0.0, 0.0, True, 0.1, 3.0)
    assert reg["segment.mode"].choices == ["person", "motion", "subject"]
    assert reg["segment.quality"].choices == ["fast", "balanced", "accurate"]
    assert (reg["segment.feather"].lo, reg["segment.feather"].hi) == (0.0, 32.0)
    assert (reg["segment.learn"].lo, reg["segment.learn"].hi) == (0.1, 30.0)
    gone = params.declare_segments(reg, ["segment"])
    assert sorted(gone) == sorted(params.segment_ids("segment.2"))
    assert "segment.2" not in reg.segment_state
    reg["segment.smooth"].set(0.5)
    assert reg.segment_state["segment"].smooth == 0.5
    kept = reg.segment_state["segment"]
    assert params.declare_segments(reg, ["segment"]) == []
    assert reg.segment_state["segment"] is kept
    assert not params.is_segment_id("segment.1.on") and params.is_segment_id("segment.12.mode")
    groups = params.PATCH_GROUPS
    assert groups.index("segment") == groups.index("cut") + 1


def _matte():
    reg = params.Registry()
    got = params.declare_mattes(reg, ["matte", "matte.2"])
    ids = params.matte_ids("matte") + params.matte_ids("matte.2")
    assert sorted(got) == sorted(ids) and len(ids) == 16
    for pid in ids:
        assert reg[pid].group == params.MATTE_GROUP == "matte", pid
        assert reg[pid].modulatable, pid
        assert params.is_matte_id(pid), pid
    assert reg["matte.from"].choices == ["luma", "alpha", "chroma", "peak"] == list(view.MATTE_FROM)
    st = MatteState()
    assert (st.source, st.key, st.soft, st.invert, st.feather) == (0, 0.5, 0.0, False, 0.0)
    assert reg["matte.key"].value == 0.5 and reg["matte.soft"].hi == 0.5
    assert reg["matte.feather"].hi == 32.0 and reg["matte.2.sat"].value == 1.0
    assert reg["matte.invert"].value is False
    gone = params.declare_mattes(reg, ["matte"])
    assert sorted(gone) == sorted(params.matte_ids("matte.2"))
    assert "matte.2" not in reg.matte_state
    reg["matte.from"].set(2)
    assert reg.matte_state["matte"].source == 2
    kept = reg.matte_state["matte"]
    assert params.declare_mattes(reg, ["matte"]) == []
    assert reg.matte_state["matte"] is kept
    assert not params.is_matte_id("matte.1.key") and params.is_matte_id("matte.12.hue")
    groups = params.PATCH_GROUPS
    assert groups.index("matte") == groups.index("resize") + 1


def _handmask():
    reg = params.Registry()
    params.declare_handmasks(reg, ["handmask", "handmask.2"])
    ids = [p.id for p in reg if p.group == params.HANDMASK_GROUP]
    assert ids == [*params.handmask_ids("handmask"), *params.handmask_ids("handmask.2")]
    assert params.handmask_ids("handmask") == ["handmask.eye", "handmask.grow",
                                                "handmask.feather", "handmask.invert"]
    assert all(params.is_handmask_id(i) for i in ids)
    assert not params.is_handmask_id("handmask.key") and not params.is_handmask_id("cut.invert")
    assert params.HANDMASK_GROUP in params.PATCH_GROUPS
    reg["handmask.2.grow"].set(12.0)
    assert reg["handmask.grow"].lo == -64.0 and reg["handmask.feather"].hi == 32.0
    assert reg["handmask.eye"].choices == list(HANDMASK_EYES)
    assert all(reg[i].modulatable for i in ids)
    assert reg.handmask_state["handmask.2"].grow == 12.0
    params.declare_handmasks(reg, ["handmask"])
    assert [p.id for p in reg if p.group == params.HANDMASK_GROUP] == \
        params.handmask_ids("handmask")
    assert list(reg.handmask_state) == ["handmask"]


def _bodymask():
    reg = params.Registry()
    params.declare_bodymasks(reg, ["bodymask", "bodymask.2"])
    ids = [p.id for p in reg if p.group == params.BODYMASK_GROUP]
    assert ids == [*params.bodymask_ids("bodymask"), *params.bodymask_ids("bodymask.2")]
    assert params.bodymask_ids("bodymask") == ["bodymask.quad", "bodymask.grow",
                                                "bodymask.feather", "bodymask.invert"]
    assert all(params.is_bodymask_id(i) for i in ids)
    assert not params.is_bodymask_id("bodymask.eye") and not params.is_bodymask_id("handmask.grow")
    assert params.BODYMASK_GROUP in params.PATCH_GROUPS
    reg["bodymask.2.quad"].set(1)
    assert reg["bodymask.quad"].choices == [q for q, _ in BODYMASK_QUADS]
    assert all(reg[i].modulatable for i in ids)
    assert reg.bodymask_state["bodymask.2"].quad == 1
    params.declare_bodymasks(reg, ["bodymask"])
    assert [p.id for p in reg if p.group == params.BODYMASK_GROUP] == \
        params.bodymask_ids("bodymask")
    assert list(reg.bodymask_state) == ["bodymask"]


@pytest.mark.parametrize("check", [_switch, _delay, _resize, _segment, _matte, _handmask,
                                   _bodymask],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_nodes_params_come_and_go_with_it(check):
    check()


@pytest.mark.parametrize(
    ("declare", "state", "pid", "value", "field"),
    [("declare_resizes", "resize", "resize.size", 2, "size"),
     ("declare_segments", "segments", "segment.mode", 1, "mode"),
     ("declare_mattes", "mattes", "matte.feather", 8.0, "feather")],
    ids=["resize", "segment", "matte"])
def test_a_nodes_params_write_the_view_state_the_renderer_reads(declare, state, pid, value,
                                                                field):
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control

    v = view.ViewState()
    assert getattr(v, state) == {}
    chain = Analyzer(Analyser())
    reg = params.build_registry(v, Control(chain), SimpleNamespace(chain=chain))
    node = pid.partition(".")[0]
    assert getattr(reg, f"{node}_state") is getattr(v, state)
    getattr(params, declare)(reg, [node])
    reg[pid].set(value)
    assert getattr(getattr(v, state)[node], field) == value


def test_a_load_declares_the_saved_nodes_params_and_a_new_patch_holds_none(tmp_path):
    app = make_app(tmp_path / "app")
    doc = {"schema": "hyperspace.preset/5", "name": "two",
           "values": {"switch.2.select": 5},
           "graph": section(("frame", "fx.image"), ("media.a", "switch.2.in5"),
                            ("switch.2", "output.2.image"),
                            nodes=[{"kind": "switch", "instance": 2}])}
    assert app.loaded_patch.load_doc(lifted(doc)) == []
    assert app.reg["switch.2.select"].value == 5 and app.reg["switch.2.select"].group == "switch"
    assert app.loaded_patch.document("two")["values"]["switch.2.select"] == 5
    assert app.loaded_patch.load_doc(lifted({"schema": "hyperspace.preset/4", "name": "none",
                                             "values": {}})) == []
    assert "switch.2.select" not in app.reg

    home = tmp_path / "h"
    (home / "loadable").mkdir(parents=True)
    (home / "loadable" / FIXTURE.name).write_text(FIXTURE.read_text())
    r = boot(home)
    r.loaded_patch.load("segment-motion")
    r.loaded_patch.new()
    saved = json.loads(r.loaded_patch.save_as("fresh").read_text())
    assert not [k for k in saved["values"] if params.is_segment_id(k)]
