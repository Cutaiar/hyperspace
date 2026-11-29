"""Params declared from a patch graph's nodes and the instance naming rule."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.cloud_node import FIXTURE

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
    key_ids,
)
from hyperspace.view import MatteState, ViewState

KNOBS = ("level", "soft", "measure", "feather", "keep", "invert", "ramp")
CLOUDS = Path(__file__).resolve().parents[2] / "loadable" / "clouds"
PATCH = CLOUDS / "cloud-test.json"


def test_the_first_instance_keeps_its_id_and_extras_carry_a_number():
    """The first instance of a node is its plain id; instance n >= 2 carries
    n as a segment right after the node's prefix, never a new first
    segment; `instance_of` reads either back. Every registered node param reads
    as instance 1 of its own id, its group is its id's first segment, and no
    effect file or key is purely decimal (which would read as a number)."""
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
    """The first backdrop's params never take a later
    backdrop's (`param_ids`, node mode's rows), its key's neither — nor any
    numbered kind's first its later instances' (`fx.acid` / `fx.acid.2`)."""
    reg = Registry()
    for pid in ("backdrop.alpha", "backdrop.2.alpha", "fx.acid.mix", "fx.acid.2.mix",
                "matte.key", "matte.2.key"):
        reg.continuous(pid, pid, lambda: 0.0, lambda v: None, lo=0.0, hi=1.0, group="t")
    declare_keys(reg, ["backdrop", "backdrop.2"])
    one = graphview.param_ids(reg, "render:backdrop")
    two = graphview.param_ids(reg, "render:backdrop.2")
    assert "backdrop.alpha" in one and not [p for p in one if p.startswith(("backdrop.2", "key.backdrop.2"))]
    assert "backdrop.2.alpha" in two and any(p.startswith("key.backdrop.2.") for p in two)
    assert "backdrop.alpha" not in two
    assert graphview.param_ids(reg, "render:acid") == ["fx.acid.mix"]
    assert graphview.param_ids(reg, "render:matte") == ["matte.key"]


def _declare_backdrops():
    chain = Analyzer(Analyser())
    view = ViewState()
    reg = params.build_registry(view, Control(chain), NS(chain=chain))
    assert "backdrop.alpha" in reg and reg.backdrop_state is view.backdrops
    got = params.declare_backdrops(reg, ["backdrop", "backdrop.2", "backdrop.3"])
    assert sorted(got) == ["backdrop.2.alpha", "backdrop.3.alpha"]
    assert reg["backdrop.2.alpha"].group == "backdrop" and "backdrop" in params.PATCH_GROUPS
    reg["backdrop.2.alpha"].set(0.3)
    assert view.backdrops["backdrop.2"].alpha == 0.3
    assert params.declare_backdrops(reg, ["backdrop", "backdrop.2"]) == ["backdrop.3.alpha"]
    assert "backdrop.alpha" in reg and "backdrop.3" not in view.backdrops
    assert params.declare_backdrops(reg, ["backdrop.2"]) == []           # (nothing moved)
    assert params.is_backdrop_id("backdrop.2.alpha") and params.is_backdrop_id("backdrop.12.alpha")
    assert not params.is_backdrop_id("backdrop.alpha") and not params.is_backdrop_id("backdrop.1.alpha")


def _declare_keys():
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


def _declare_mattes():
    assert MatteState().ramp == 0
    reg = params.Registry()
    params.declare_mattes(reg, ["matte"])
    assert reg["matte.from"].choices == list(view.MATTE_FROM)
    assert reg["matte.ramp"].choices == list(view.KEY_RAMPS) == ["smooth", "linear"]
    reg["matte.ramp"].set(1)
    assert reg.matte_state["matte"].ramp == 1
    assert params.is_matte_id("matte.2.ramp")


def _declare_clouds():
    chain = Analyzer(Analyser())
    view = ViewState()
    reg = build_registry(view, Control(chain), NS(chain=chain))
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
    assert view.clouds["cloud.2"].scale == 0.5 == view.clouds["cloud.2"].zoom
    assert view.clouds["cloud.2"].yaw == 0.25 and view.clouds["cloud"].scale == 0.3
    declare_clouds(reg, ["cloud"])
    assert "cloud.2.size" not in reg and list(view.clouds) == ["cloud"]
    pts = devices.read_clouds(FIXTURE).points
    assert 0.8 < float(np.abs(pts).max()) * 0.3 < 1.0


@pytest.mark.parametrize("declare", [_declare_backdrops, _declare_keys, _declare_mattes, _declare_clouds],
                         ids=["backdrops", "keys", "mattes", "clouds"])
def test_declare_adds_a_nodes_params_once_keeps_them_and_drops_the_gone(declare):
    """Declaring adds the node's params once, at build defaults and writing its state;
    declaring again keeps the changed values; a node no longer named loses its params
    and its state; the ids that came and went are returned; `is_*_id` recognises them."""
    declare()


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
    for pid, value in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(value), pid
    assert app.reg["cloud.instances"].base == 4
