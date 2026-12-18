"""Params declared from a patch graph's nodes alone, and the instance naming rule they follow."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from support.analyzer import engine

from hyperspace import devices, graphview, headless, library, params, view
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.params import (
    KEY_GROUP,
    PATCH_GROUPS,
    Kind,
    Registry,
    build_registry,
    declare_keys,
    declare_nodes,
    is_channel_id,
    is_node_param,
    key_ids,
)
from hyperspace.view import MatteState, ViewState

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "fixtures" / "clouds" / "knot.npz"
CLOUDS = HERE.parents[1] / "loadable" / "clouds"
PATCH = CLOUDS / "cloud-test.json"
KNOBS = ("level", "soft", "measure", "feather", "keep", "invert", "ramp")


def test_every_effect_node_is_numbered_from_one_and_its_params_read_off_its_id():
    # every effect's (the dream's among them) params as registered are its
    # node's, `<file>.<n>.<key>`, read back to that node by their id alone
    audio, _ = engine()
    fx = FxState()
    reg = build_registry(ViewState(), Control(audio), audio, None,
                         fx=fx)
    assert "dream.1" in fx.names() and "acid.1" in fx.names()
    assert all(view.node_owner(name) is None for name in fx.names())
    seen = set()
    for p in reg:
        if p.group != "fx":
            continue
        node = view.node_owner(p.id)
        assert node in fx.specs and is_node_param(p.id), p.id
        assert p.id.startswith(f"{node}.") and not p.id.startswith("fx."), p.id
        seen.add(node)
    assert seen == set(fx.names())
    # the faces' picture map is the shape's, read off its id; no store holds it
    assert view.node_owner("shape.1.face_map") == view.SHAPE
    assert not is_node_param("shape.1.face_map") and view.before_id_rule("fx.face_map")
    # the old names are no node's, and say so
    for old in ("fx.acid.mix", "fx.acid.2.mix", "acid.key.level"):
        assert view.node_owner(old) in (None, "acid") and view.before_id_rule(old)
    assert not view.before_id_rule("acid.1.mix") and not view.before_id_rule("shape.1.face_map")


def test_node_mode_rows_take_only_their_own_instances_params():
    reg = Registry()
    for pid in ("composite.1.under_alpha", "composite.2.under_alpha", "acid.1.mix",
                "acid.2.mix", "matte.1.key", "matte.2.key"):
        reg.continuous(pid, pid, lambda: 0.0, lambda v: None, lo=0.0, hi=1.0, group="t")
    declare_keys(reg, ["composite.1", "composite.2"])
    one = graphview.param_ids(reg, "render:composite.1")
    two = graphview.param_ids(reg, "render:composite.2")
    assert "composite.1.under_alpha" in one and not [
        p for p in one if p.startswith("composite.2")]
    assert "composite.2.under_alpha" in two and any(
        p.startswith("composite.2.key.") for p in two)
    assert "composite.1.under_alpha" not in two
    assert graphview.param_ids(reg, "render:acid.1") == ["acid.1.mix"]
    # a keyed node of any kind lists its black is clear knobs, read off their ids
    declare_keys(reg, ["composite.1", "composite.2", "acid.1"])
    acid = graphview.param_ids(reg, "render:acid.1")
    assert acid[0] == "acid.1.mix" and set(acid[1:]) == {f"acid.1.key.{k}" for k in KNOBS}
    assert graphview.param_ids(reg, "render:matte.1") == ["matte.1.key"]


def _composites():
    audio, _ = engine()
    state = ViewState()
    reg = params.build_registry(state, Control(audio), audio)
    assert not [p for p in reg if p.group == "composite"]
    assert reg.node_state is state.nodes
    got = params.declare_nodes(reg, "composite", ["composite.1", "composite.2", "composite.3"])
    assert sorted(got) == sorted(f"composite.{n}.{k}" for n in (1, 2, 3)
                                 for k in ("under_alpha", "over_alpha"))
    assert reg["composite.2.under_alpha"].group == "composite"
    assert reg["composite.2.over_alpha"].group == "composite"
    assert "composite" in params.PATCH_GROUPS and "backdrop" not in params.PATCH_GROUPS
    assert reg["composite.1.under_alpha"].value == 1.0
    assert reg["composite.1.over_alpha"].value == 1.0
    reg["composite.2.under_alpha"].set(0.3)
    reg["composite.2.over_alpha"].set(0.5)
    assert state.nodes["composite.2"].under_alpha == 0.3
    assert state.nodes["composite.2"].over_alpha == 0.5
    assert sorted(params.declare_nodes(reg, "composite", ["composite.1", "composite.2"])) == [
        "composite.3.over_alpha", "composite.3.under_alpha"]
    assert "composite.3" not in state.nodes
    assert params.declare_nodes(reg, "composite", ["composite.1", "composite.2"]) == []   # (nothing moved)
    assert state.nodes["composite.2"].under_alpha == 0.3
    assert params.is_node_param("composite.1.under_alpha")
    assert params.is_node_param("composite.12.under_alpha")
    assert not params.is_node_param("composite.under_alpha")
    assert not params.is_node_param("composite.1.blend")


def _keys():
    r = Registry()
    got = declare_keys(r, ["scene", "acid.2"])
    assert set(got) == set(key_ids("scene")) | set(key_ids("acid.2"))
    assert key_ids("scene") == [f"scene.key.{k}" for k in KNOBS]
    level, soft, measure, feather, keep, invert, ramp = (r[i] for i in key_ids("scene"))
    assert ramp.choices == ["smooth", "linear"] and ramp.value == 0
    assert all(p.group == KEY_GROUP and p.persist and p.modulatable
               for p in (level, soft, measure, feather, keep, invert))
    assert (level.value, soft.value, feather.value) == (0.02, 0.1, 0.0)
    assert measure.choices == ["peak", "luma"] and measure.value == 0
    assert keep.kind is Kind.TOGGLE and keep.value is True and invert.value is False
    level.set(0.3)
    assert r.node_state["scene.key"].level == 0.3
    declare_keys(r, ["scene"])                            # acid.2 no longer keyed: gone
    assert not any(i in r for i in key_ids("acid.2")) and "acid.2.key" not in r.node_state
    assert r["scene.key.level"].value == 0.3             # the one kept keeps its value
    assert is_node_param("channel.a.key.soft") and is_node_param("scene.2.key.invert")
    assert not is_node_param("media.a.key") and not is_node_param("key.scene.colour")


def _mattes():
    assert MatteState().ramp == 0
    reg = params.Registry()
    params.declare_nodes(reg, "matte", ["matte.1"])
    assert reg["matte.1.from"].choices == list(view.MATTE_FROM)
    assert reg["matte.1.ramp"].choices == list(view.KEY_RAMPS) == ["smooth", "linear"]
    reg["matte.1.ramp"].set(1)
    assert reg.node_state["matte.1"].ramp == 1
    assert params.is_node_param("matte.2.ramp")


def _clouds():
    audio, _ = engine()
    state = ViewState()
    reg = build_registry(state, Control(audio), audio)
    assert "cloud" in PATCH_GROUPS and not [p for p in reg if p.group == "cloud"]
    declare_nodes(reg, "cloud", ["cloud.1", "cloud.2"])
    ids = [p.id for p in reg if p.group == "cloud"]
    assert ids[:4] == ["cloud.1.size", "cloud.1.scale", "cloud.1.bright", "cloud.1.colors"]
    pose = ("position.x", "position.y", "position.z", "orientation.x", "orientation.y",
            "orientation.z")
    assert ids[4:10] == [f"cloud.1.{k}" for k in pose]
    assert ids[10:] == [f"cloud.2.{k}" for k in (x.split(".", 2)[2] for x in ids[:10])]
    for k in pose:
        mine, shapes = reg[f"cloud.2.{k}"], reg[f"shape.1.{k}"]
        assert (mine.lo, mine.hi, mine.kind, mine.choices) == \
            (shapes.lo, shapes.hi, shapes.kind, shapes.choices), k
    # its copies are an instancing node's: none of a cloud's own
    assert not [x for x in ids if "inst" in x]
    assert reg["cloud.1.size"].value == 2.0 and reg["cloud.1.scale"].value == 0.3
    assert reg["cloud.1.bright"].value == 1.0 and reg["cloud.1.colors"].value is True
    reg["cloud.2.scale"].set(0.5)
    reg["cloud.2.orientation.y"].set(0.25)
    assert state.nodes["cloud.2"].scale == 0.5 == state.nodes["cloud.2"].zoom
    assert state.nodes["cloud.2"].orientation[1] == 0.25 and state.nodes["cloud.1"].scale == 0.3
    declare_nodes(reg, "cloud", ["cloud.1"])
    assert "cloud.2.size" not in reg and [n for n in state.nodes if n.startswith("cloud.")] == [
        "cloud.1"]
    pts = devices.read_clouds(FIXTURE).points
    assert 0.8 < float(np.abs(pts).max()) * 0.3 < 1.0


@pytest.mark.parametrize("declares", [_composites, _keys, _mattes, _clouds],
                         ids=["composites", "keys", "mattes", "clouds"])
def test_declare_adds_a_nodes_params_once_keeps_them_and_drops_the_gone(declares):
    declares()


def test_the_cloud_test_patch_opens_with_its_clouds_declared(tmp_path):
    doc = json.loads(PATCH.read_text())
    folder = tmp_path / library.LOADABLE / "clouds"
    folder.mkdir(parents=True)
    shutil.copy(PATCH, folder / PATCH.name)
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load("clouds/cloud-test") == []
    assert app.loaded_patch.notes == []
    spec = app.loaded_patch.graph.spec
    assert [(c.name, c.device) for c in spec.clouds] == [
        ("cloud.1", "scan"), ("cloud.2", "kinect-360"), ("cloud.3", "")]
    geo = [w.src for w in spec.wires if w.dst == "scene.geometry"]
    # cloud 1's copies are an instancing node's, in its place in the scene
    assert "instances.2" in geo and "cloud.2" in geo and "cloud.3" not in geo
    assert [w.src for w in spec.wires if w.dst == "instances.2.geometry"] == ["cloud.1"]
    assert list(app.reg.media.channels) == []      # it wires and fills no channel
    for pid, value in doc["values"].items():
        if is_channel_id(pid):
            assert pid not in app.reg, pid
            continue
        assert app.reg[pid].base == pytest.approx(value), pid
    assert app.reg["instances.2.count"].base == 4
