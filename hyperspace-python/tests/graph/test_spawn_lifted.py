"""A patch lifted from an older form spawns at the settings it was saved with."""

from __future__ import annotations

import json

import pytest
from support.graph_groups import spawned
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace.library import PATCHES
from tools.migration import fragments


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    return shell_rig


def test_a_lifted_patch_spawns_its_shape_at_its_fractal_settings(rig):
    old = {"schema": "hyperspace.patch/15", "name": "fine", "note": "",
           "nodes": [{"kind": "shape"}], "wires": [], "keys": [],
           "values": {"shape.1.frac_detail": 1.75}, "modifiers": [], "routes": [],
           "desk": [], "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {}}
    doc = fragments.forward(old)
    (rig.lib.home / PATCHES / "fine.json").write_text(json.dumps(doc))
    before = {p for p in rig.reg.ids() if p.endswith(".frac_detail")}
    assert spawned(rig, "fine", keep=True) is None
    (new,) = {p for p in rig.reg.ids() if p.endswith(".frac_detail")} - before
    assert rig.reg[new].value == pytest.approx(1.75)
