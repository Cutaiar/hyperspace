"""Params declared from a patch graph's nodes alone, and the instance naming rule they follow."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import devices, graphview, headless, library, params, view
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.ghost import GhostState
from hyperspace.params import (
    KEY_GROUP,
    PATCH_GROUPS,
    Kind,
    Registry,
    build_registry,
    declare_clouds,
    declare_keys,
    instance_id,
    instance_of,
    is_key_id,
    is_media_id,
    key_ids,
)
from hyperspace.view import MatteState, ViewState

HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "fixtures" / "clouds" / "knot.npz"
CLOUDS = HERE.parents[1] / "loadable" / "clouds"
PATCH = CLOUDS / "cloud-test.json"
KNOBS = ("level", "soft", "measure", "feather", "keep", "invert", "ramp")


def test_the_first_instance_keeps_its_id_and_extras_carry_a_number():
    for node, key in (("fx.acid", "mix"), ("ghost", "alpha"), ("dream", "mix")):
        assert instance_id(node, key) == instance_id(node, key, 1) == f"{node}.{key}"
        assert instance_of(f"{node}.{key}", node) == (1, key)
        for n in (2, 3, 12):
            pid = instance_id(node, key, n)
            assert pid.split(".")[0] == node.split(".")[0]          # the group stays
            assert instance_of(pid, node) == (n, key)
    assert instance_id("fx.acid", "mix", 2) == "fx.acid.2.mix"
    assert instance_id("ghost", "alpha", 2) == "ghost.2.alpha"
    assert instance_of("fx.acid.mix", "fx.warp") is None
    # an explicit `.1.` is never written, so it reads as a key, by design
    assert instance_of("fx.acid.1.mix", "fx.acid") == (1, "1.mix")
    with pytest.raises(ValueError):
        instance_id("fx.acid", "mix", 0)

    # every effect's (the dream's among them) and the hands' params as registered read back
    # as instance 1 under their own id, in the group of their id's first segment
    chain = Analyzer(Analyser())
    fx = FxState()
    reg = build_registry(ViewState(), Control(chain), NS(chain=chain), None,
                         fx=fx, ghost=GhostState())
    nodes = [f"fx.{name}" for name in fx.names()] + ["ghost"]
    assert "fx.dream" in nodes
    assert len(nodes) > 2
    assert not any(name.isdecimal() for name in fx.names())
    seen = set()
    for p in reg:
        for node in nodes:
            got = instance_of(p.id, node)
            if got is None:
                continue
            n, key = got
            assert n == 1 and f"{node}.{key}" == p.id, p.id
            assert not key.split(".")[0].isdecimal(), p.id
            assert p.group == p.id.split(".")[0], (p.id, p.group)
            seen.add(node)
    assert seen == set(nodes)


def test_node_mode_rows_take_only_their_own_instances_params():
    reg = Registry()
    for pid in ("composite.under_alpha", "composite.2.under_alpha", "fx.acid.mix",
                "fx.acid.2.mix", "matte.key", "matte.2.key"):
        reg.continuous(pid, pid, lambda: 0.0, lambda v: None, lo=0.0, hi=1.0, group="t")
    declare_keys(reg, ["composite", "composite.2"])
    one = graphview.param_ids(reg, "render:composite")
    two = graphview.param_ids(reg, "render:composite.2")
    assert "composite.under_alpha" in one and not [
        p for p in one if p.startswith(("composite.2", "key.composite.2"))]
    assert "composite.2.under_alpha" in two and any(
        p.startswith("key.composite.2.") for p in two)
    assert "composite.under_alpha" not in two
    assert graphview.param_ids(reg, "render:acid") == ["fx.acid.mix"]
    assert graphview.param_ids(reg, "render:matte") == ["matte.key"]


def _composites():
    chain = Analyzer(Analyser())
    state = ViewState()
    reg = params.build_registry(state, Control(chain), NS(chain=chain))
    assert not [p for p in reg if p.group == "composite"]
    assert reg.composite_state is state.composites
    got = params.declare_composites(reg, ["composite", "composite.2", "composite.3"])
    assert sorted(got) == ["composite.2.under_alpha", "composite.3.under_alpha",
                           "composite.under_alpha"]
    assert reg["composite.2.under_alpha"].group == "composite"
    assert "composite" in params.PATCH_GROUPS and "backdrop" not in params.PATCH_GROUPS
    assert reg["composite.under_alpha"].value == 1.0
    reg["composite.2.under_alpha"].set(0.3)
    assert state.composites["composite.2"].under_alpha == 0.3
    assert params.declare_composites(reg, ["composite", "composite.2"]) == [
        "composite.3.under_alpha"]
    assert "composite.3" not in state.composites
    assert params.declare_composites(reg, ["composite", "composite.2"]) == []   # (nothing moved)
    assert state.composites["composite.2"].under_alpha == 0.3
    assert params.is_composite_id("composite.under_alpha")
    assert params.is_composite_id("composite.12.under_alpha")
    assert not params.is_composite_id("composite.1.under_alpha")
    assert not params.is_composite_id("composite.blend")


def _keys():
    r = Registry()
    got = declare_keys(r, ["scene", "acid.2"])
    assert set(got) == set(key_ids("scene")) | set(key_ids("acid.2"))
    assert key_ids("scene") == [f"key.scene.{k}" for k in KNOBS]
    level, soft, measure, feather, keep, invert, ramp = (r[i] for i in key_ids("scene"))
    assert ramp.choices == ["smooth", "linear"] and ramp.value == 0
    assert all(p.group == KEY_GROUP and p.persist and p.modulatable
               for p in (level, soft, measure, feather, keep, invert))
    assert (level.value, soft.value, feather.value) == (0.02, 0.1, 0.0)
    assert measure.choices == ["peak", "luma"] and measure.value == 0
    assert keep.kind is Kind.TOGGLE and keep.value is True and invert.value is False
    level.set(0.3)
    assert r.key_state["scene"].level == 0.3
    declare_keys(r, ["scene"])                            # acid.2 no longer keyed: gone
    assert not any(i in r for i in key_ids("acid.2")) and "acid.2" not in r.key_state
    assert r["key.scene.level"].value == 0.3             # the one kept keeps its value
    assert is_key_id("key.channel.a.soft") and is_key_id("key.hands.2.layer.invert")
    assert not is_key_id("media.a.key") and not is_key_id("key.scene.colour")


def _mattes():
    assert MatteState().ramp == 0
    reg = params.Registry()
    params.declare_mattes(reg, ["matte"])
    assert reg["matte.from"].choices == list(view.MATTE_FROM)
    assert reg["matte.ramp"].choices == list(view.KEY_RAMPS) == ["smooth", "linear"]
    reg["matte.ramp"].set(1)
    assert reg.matte_state["matte"].ramp == 1
    assert params.is_matte_id("matte.2.ramp")


def _clouds():
    chain = Analyzer(Analyser())
    state = ViewState()
    reg = build_registry(state, Control(chain), NS(chain=chain))
    assert "cloud" in PATCH_GROUPS and not [p for p in reg if p.group == "cloud"]
    declare_clouds(reg, ["cloud", "cloud.2"])
    ids = [p.id for p in reg if p.group == "cloud"]
    assert ids[:4] == ["cloud.size", "cloud.scale", "cloud.bright", "cloud.colors"]
    assert ids[4:16] == [f"cloud.{k}" for k in (
        "yaw", "pitch", "pan.x", "pan.y", "instances", "inst_layout", "inst_motion",
        "inst_amp", "inst_rate", "inst_fit", "inst_spacing", "inst_persp")]
    assert ids[16:] == [f"cloud.2.{k}" for k in (x.partition(".")[2] for x in ids[:16])]
    for k in ("yaw", "pitch", "pan.x", "instances", "inst_layout", "inst_spacing"):
        mine, shapes = reg[f"cloud.2.{k}"], reg[f"camera.{k}" if k in ("yaw", "pitch", "pan.x")
                                                 else f"view.{k}"]
        assert (mine.lo, mine.hi, mine.kind, mine.choices) == \
            (shapes.lo, shapes.hi, shapes.kind, shapes.choices), k
    assert reg["cloud.size"].value == 2.0 and reg["cloud.scale"].value == 0.3
    assert reg["cloud.bright"].value == 1.0 and reg["cloud.colors"].value is True
    assert reg["cloud.instances"].value == 1
    reg["cloud.2.scale"].set(0.5)
    reg["cloud.2.yaw"].set(0.25)
    assert state.clouds["cloud.2"].scale == 0.5 == state.clouds["cloud.2"].zoom
    assert state.clouds["cloud.2"].yaw == 0.25 and state.clouds["cloud"].scale == 0.3
    declare_clouds(reg, ["cloud"])
    assert "cloud.2.size" not in reg and list(state.clouds) == ["cloud"]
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
        ("cloud", "scan"), ("cloud.2", "room"), ("cloud.3", "")]
    geo = [w.src for w in spec.wires if w.dst == "scene.geometry"]
    assert "cloud" in geo and "cloud.2" in geo and "cloud.3" not in geo
    assert list(app.reg.media.channels) == []      # it wires and fills no channel
    for pid, value in doc["values"].items():
        if is_media_id(pid):
            assert pid not in app.reg, pid
            continue
        assert app.reg[pid].base == pytest.approx(value), pid
    assert app.reg["cloud.instances"].base == 4
