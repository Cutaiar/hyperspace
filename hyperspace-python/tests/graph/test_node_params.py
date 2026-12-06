"""Each graph node's params come with its node and go with it, and land in the
renderer's view state."""

from __future__ import annotations

import json
from types import SimpleNamespace

import frame_runs
import pytest
from built import patch
from support.graph_segment import FIXTURE
from support.graph_switch import section
from support.loadable import boot
from support.modulator_wiring import make_app

from hyperspace import params, view
from hyperspace.view import BODYMASK_QUADS, MatteState, SegmentState


def _switch():
    from hyperspace.params import Kind, Registry, declare_nodes

    r = Registry()
    assert declare_nodes(r, "switch", ["switch.1", "switch.2"]) == ["switch.1.select", "switch.2.select"]
    p = r["switch.2.select"]
    assert p.kind is Kind.ENUM and p.names == ["off", *[str(i) for i in range(1, 9)]]
    assert p.value == 0 and p.group == "switch" and p.modulatable and p.persist
    p.set(4)
    assert declare_nodes(r, "switch", ["switch.1", "switch.2"]) == []
    assert r["switch.2.select"].value == 4                 # kept while it is named
    assert declare_nodes(r, "switch", ["switch.1"]) == ["switch.2.select"]
    assert "switch.2.select" not in r and "switch.1.select" in r


def _delay():
    from hyperspace.view import DELAY_EVERY

    reg = params.Registry()
    made = params.declare_nodes(reg, "delay", ["delay.1", "delay.2"])
    assert sorted(made) == sorted(params.node_ids("delay", "delay.1") + params.node_ids("delay", "delay.2"))
    assert all(reg[pid].group == params.DELAY_GROUP == "delay" for pid in made)
    assert params.DELAY_GROUP in params.PATCH_GROUPS
    reg["delay.1.frames"].set(5)
    reg["delay.2.every"].set(DELAY_EVERY.index("1/4"))
    assert reg.node_state["delay.1"].frames == 5
    assert DELAY_EVERY[reg.node_state["delay.2"].every] == "1/4"
    kept = reg.node_state["delay.1"]
    assert params.declare_nodes(reg, "delay", ["delay.1", "delay.2"]) == []
    assert reg.node_state["delay.1"] is kept
    gone = params.declare_nodes(reg, "delay", ["delay.1"])
    assert sorted(gone) == sorted(params.node_ids("delay", "delay.2"))
    assert "delay.2" not in reg.node_state
    assert params.is_node_param("delay.12.hz") and params.is_node_param("delay.1.hz")
    assert not params.is_node_param("delay.1.rate")


def _resize():
    reg = params.Registry()
    got = params.declare_nodes(reg, "resize", ["resize.1", "resize.2"])
    ids = params.node_ids("resize", "resize.1") + params.node_ids("resize", "resize.2")
    assert sorted(got) == sorted(ids) and len(ids) == 16
    for pid in ids:
        assert reg[pid].group == params.RESIZE_GROUP == "resize", pid
        assert reg[pid].modulatable, pid
        assert params.is_node_param(pid), pid
    assert reg["resize.2.size"].choices == [str(s) for s in view.RESIZE_SIDES]
    assert reg["resize.2.size"].value == 4
    assert reg["resize.1.crop_w"].value == 1.0
    assert reg["resize.2.crop_h"].lo == 0.01 and reg["resize.1.crop_x"].lo == 0.0
    assert reg["resize.1.size"].label == "resize.1 size" and reg["resize.1.crop_h"].label == (
        "resize.1 crop h")
    gone = params.declare_nodes(reg, "resize", ["resize.1"])
    assert sorted(gone) == sorted(params.node_ids("resize", "resize.2"))
    assert not [p for p in reg if p.id.startswith("resize.2.")]
    assert "resize.2" not in reg.node_state
    reg["resize.1.crop_x"].set(0.25)
    assert reg.node_state["resize.1"].crop_x == 0.25
    kept = reg.node_state["resize.1"]
    assert params.declare_nodes(reg, "resize", ["resize.1"]) == []
    assert reg.node_state["resize.1"] is kept
    assert not params.is_node_param("resize.1.crop") and not params.is_node_param("resize.size")
    assert params.is_node_param("resize.12.filter")
    assert params.RESIZE_GROUP in params.PATCH_GROUPS
    groups = params.PATCH_GROUPS
    assert groups.index("resize") == groups.index("switch") + 1


def _segment():
    reg = params.Registry()
    got = params.declare_nodes(reg, "segment", ["segment.1", "segment.2"])
    ids = params.node_ids("segment", "segment.1") + params.node_ids("segment", "segment.2")
    assert sorted(got) == sorted(ids) and len(ids) == 14
    for pid in ids:
        assert reg[pid].group == params.SEGMENT_GROUP == "segment", pid
        assert params.is_node_param(pid), pid
        key = pid.rpartition(".")[2]
        assert reg[pid].modulatable is (key not in ("mode", "quality")), pid
    st = SegmentState()
    assert (st.mode, st.quality, st.feather, st.smooth, st.on, st.sense, st.learn) == \
        (0, 0, 0.0, 0.0, True, 0.1, 3.0)
    assert reg["segment.1.mode"].choices == ["person", "motion", "subject"]
    assert reg["segment.1.quality"].choices == ["fast", "balanced", "accurate"]
    assert (reg["segment.1.feather"].lo, reg["segment.1.feather"].hi) == (0.0, 32.0)
    assert (reg["segment.1.learn"].lo, reg["segment.1.learn"].hi) == (0.1, 30.0)
    gone = params.declare_nodes(reg, "segment", ["segment.1"])
    assert sorted(gone) == sorted(params.node_ids("segment", "segment.2"))
    assert "segment.2" not in reg.node_state
    reg["segment.1.smooth"].set(0.5)
    assert reg.node_state["segment.1"].smooth == 0.5
    kept = reg.node_state["segment.1"]
    assert params.declare_nodes(reg, "segment", ["segment.1"]) == []
    assert reg.node_state["segment.1"] is kept
    assert not params.is_node_param("segment.on") and params.is_node_param("segment.12.mode")
    groups = params.PATCH_GROUPS
    assert groups.index("segment") == groups.index("cut") + 1


def _matte():
    reg = params.Registry()
    got = params.declare_nodes(reg, "matte", ["matte.1", "matte.2"])
    ids = params.node_ids("matte", "matte.1") + params.node_ids("matte", "matte.2")
    assert sorted(got) == sorted(ids) and len(ids) == 16
    for pid in ids:
        assert reg[pid].group == params.MATTE_GROUP == "matte", pid
        assert reg[pid].modulatable, pid
        assert params.is_node_param(pid), pid
    assert reg["matte.1.from"].choices == ["luma", "alpha", "chroma", "peak"] == list(view.MATTE_FROM)
    st = MatteState()
    assert (st.source, st.key, st.soft, st.invert, st.feather) == (0, 0.5, 0.0, False, 0.0)
    assert reg["matte.1.key"].value == 0.5 and reg["matte.1.soft"].hi == 0.5
    assert reg["matte.1.feather"].hi == 32.0 and reg["matte.2.sat"].value == 1.0
    assert reg["matte.1.invert"].value is False
    gone = params.declare_nodes(reg, "matte", ["matte.1"])
    assert sorted(gone) == sorted(params.node_ids("matte", "matte.2"))
    assert "matte.2" not in reg.node_state
    reg["matte.1.from"].set(2)
    assert reg.node_state["matte.1"].source == 2
    kept = reg.node_state["matte.1"]
    assert params.declare_nodes(reg, "matte", ["matte.1"]) == []
    assert reg.node_state["matte.1"] is kept
    assert not params.is_node_param("matte.key") and params.is_node_param("matte.12.hue")
    groups = params.PATCH_GROUPS
    assert groups.index("matte") == groups.index("resize") + 1


def _handmask():
    reg = params.Registry()
    params.declare_nodes(reg, "handmask", ["handmask.1", "handmask.2"])
    ids = [p.id for p in reg if p.group == params.HANDMASK_GROUP]
    assert ids == [*params.node_ids("handmask", "handmask.1"), *params.node_ids("handmask", "handmask.2")]
    assert params.node_ids("handmask", "handmask.1") == ["handmask.1.grow",
                                                "handmask.1.feather", "handmask.1.invert"]
    assert all(params.is_node_param(i) for i in ids)
    assert not params.is_node_param("handmask.1.key") and not params.is_node_param("handmask.eye")
    assert params.HANDMASK_GROUP in params.PATCH_GROUPS
    reg["handmask.2.grow"].set(12.0)
    assert reg["handmask.1.grow"].lo == -64.0 and reg["handmask.1.feather"].hi == 32.0
    assert all(reg[i].modulatable for i in ids)
    assert reg.node_state["handmask.2"].grow == 12.0
    params.declare_nodes(reg, "handmask", ["handmask.1"])
    assert [p.id for p in reg if p.group == params.HANDMASK_GROUP] == \
        params.node_ids("handmask", "handmask.1")
    assert list(reg.node_state) == ["handmask.1"]


def _bodymask():
    reg = params.Registry()
    params.declare_nodes(reg, "bodymask", ["bodymask.1", "bodymask.2"])
    ids = [p.id for p in reg if p.group == params.BODYMASK_GROUP]
    assert ids == [*params.node_ids("bodymask", "bodymask.1"), *params.node_ids("bodymask", "bodymask.2")]
    assert params.node_ids("bodymask", "bodymask.1") == ["bodymask.1.quad", "bodymask.1.grow",
                                                "bodymask.1.feather", "bodymask.1.invert"]
    assert all(params.is_node_param(i) for i in ids)
    assert not params.is_node_param("bodymask.1.eye") and not params.is_node_param("bodymask.quad")
    assert params.BODYMASK_GROUP in params.PATCH_GROUPS
    reg["bodymask.2.quad"].set(1)
    assert reg["bodymask.1.quad"].choices == [q for q, _ in BODYMASK_QUADS]
    assert all(reg[i].modulatable for i in ids)
    assert reg.node_state["bodymask.2"].quad == 1
    params.declare_nodes(reg, "bodymask", ["bodymask.1"])
    assert [p.id for p in reg if p.group == params.BODYMASK_GROUP] == \
        params.node_ids("bodymask", "bodymask.1")
    assert list(reg.node_state) == ["bodymask.1"]


@pytest.mark.parametrize("check", [_switch, _delay, _resize, _segment, _matte, _handmask,
                                   _bodymask],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_nodes_params_come_and_go_with_it(check):
    check()


@pytest.mark.parametrize(
    ("kind", "pid", "value", "field"),
    [("resize", "resize.1.size", 2, "size"),
     ("segment", "segment.1.mode", 1, "mode"),
     ("matte", "matte.1.feather", 8.0, "feather")],
    ids=["resize", "segment", "matte"])
def test_a_nodes_params_write_the_view_state_the_renderer_reads(kind, pid, value, field):
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control

    v = view.ViewState()
    assert list(v.nodes) == [view.SHAPE]                 # the shape alone
    chain = Analyzer(Analyser())
    reg = params.build_registry(v, Control(chain), SimpleNamespace(chain=chain))
    node = pid.rpartition(".")[0]
    assert reg.node_state is v.nodes
    params.declare_nodes(reg, kind, [node])
    reg[pid].set(value)
    assert getattr(v.nodes[node], field) == value


def test_a_load_declares_the_saved_nodes_params_and_a_new_patch_holds_none(tmp_path):
    app = make_app(tmp_path / "app")
    doc = patch("two", values={"switch.2.select": 5}, graph=frame_runs.as_saved(frame_runs.over(
        frame_runs.section(), ("channel.a", "switch.2.in5"), ("switch.2", "output.2.image"),
        nodes=[{"kind": "switch", "instance": 2}])))
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/5", "name": "two", "values": {"switch.2.select": 5}, "graph": section(("frame", "fx.image"), ("media.a", "switch.2.in5"), ("switch.2", "output.2.image"), nodes=[{"kind": "switch", "instance": 2}])}, {**doc, "schema": "x"})  # TEMP-EQ
    assert app.loaded_patch.load_doc(doc) == []
    assert app.reg["switch.2.select"].value == 5 and app.reg["switch.2.select"].group == "switch"
    assert app.loaded_patch.document("two")["values"]["switch.2.select"] == 5
    assert app.loaded_patch.load_doc(patch("none", graph=frame_runs.as_saved(
        frame_runs.section()))) == []
    assert "switch.2.select" not in app.reg

    home = tmp_path / "h"
    (home / "loadable").mkdir(parents=True)
    (home / "loadable" / FIXTURE.name).write_text(FIXTURE.read_text())
    r = boot(home)
    r.loaded_patch.load("segment-motion")
    r.loaded_patch.new()
    saved = json.loads(r.loaded_patch.save_as("fresh").read_text())
    assert not [k for k in saved["values"] if params.is_node_param(k)]
