"""The Mandelbrot's lock in a saved file: one that says nothing of it was made
without it, and loads and spawns with it off; a save says which it is."""

from __future__ import annotations

import json

import frame_runs
import pytest
from support.graph_groups import spawned
from support.loadable import boot, put
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import patches
from hyperspace.library import PATCHES

N = "mandel.1"
VIEW = {f"{N}.on": True, f"{N}.zoom": 1e6, f"{N}.slice": 0.2}


def test_an_older_patch_loads_with_it_off_and_a_save_keeps_a_new_one_on(tmp_path):
    rig = boot(tmp_path)
    graph = frame_runs.as_saved(frame_runs.over(
        frame_runs.section(), nodes=[{"kind": "effect", "file": "mandel"}]))
    put(rig.home, "OLD", values=VIEW, graph=graph)
    put(rig.home, "NEW", values={**VIEW, f"{N}.lock": 1}, graph=graph)
    rig.loaded_patch.load("OLD")
    assert rig.reg[f"{N}.lock"].value == 0
    assert not rig.loaded_patch.is_dirty()
    rig.loaded_patch.load("NEW")
    assert rig.reg[f"{N}.lock"].value == 1
    saved = json.loads(rig.loaded_patch.save_as("Again").read_text())
    assert saved["values"][f"{N}.lock"] == 1


@pytest.mark.parametrize("said, lock", [({}, 0), ({f"{N}.lock": 1}, 1)], ids=["older", "newer"])
def test_a_spawn_reads_it_as_a_load_does(shell_rig, said, lock):  # noqa: F811
    home = shell_rig.lib.home / PATCHES
    home.mkdir(exist_ok=True)
    doc = {"schema": patches.SCHEMA, "name": "dive", "note": "",
           "nodes": [{"kind": "effect", "file": "mandel"}], "wires": [],
           "values": {**VIEW, **said}, "modifiers": [], "routes": [], "desk": [], "macros": {},
           "lfos": [], "envs": [], "ports": [], "layout": {f"render:{N}": [0, 0]}}
    (home / "dive.json").write_text(json.dumps(doc))
    before = {p for p in shell_rig.reg.ids() if p.endswith(".lock")}
    assert spawned(shell_rig, "dive", keep=True) is None
    new = {p for p in shell_rig.reg.ids() if p.endswith(".lock")} - before or {f"{N}.lock"}
    assert [shell_rig.reg[p].value for p in new if p.startswith("mandel.")] == [lock]
