"""The repository's spawnable patch sets (`spawnable/<set>/*.json`): each reads as a
patch this build spawns, lands on the canvas through GRAPH's spawn with nothing
refused, and draws through the renderer with its inlets fed a moving picture and
its outlet shown."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from support.graph_faces import _faces, _fbo, _px
from support.graph_groups import spawned, wires
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import patches
from hyperspace.library import PATCHES

ROOT = Path(__file__).resolve().parents[2] / "spawnable"
FILES = sorted(ROOT.glob("*/*.json"))
IDS = [f"{f.parent.name}/{f.stem}" for f in FILES]


def test_there_are_spawnable_sets():
    assert FILES


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_a_shipped_patch_reads_and_is_named_as_its_file(path):
    doc = json.loads(path.read_text())
    assert patches.check(doc) == []
    patches.read(doc)
    assert patches.slug(doc["name"]) == path.stem
    assert doc["note"]


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_a_shipped_patch_spawns_onto_the_canvas(shell_rig, path):  # noqa: F811
    doc = json.loads(path.read_text())
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    shutil.copy(path, shell_rig.lib.home / PATCHES / path.name)
    before = len(wires(shell_rig))
    assert spawned(shell_rig, path.stem) is None
    assert len(wires(shell_rig)) == before + len(doc["wires"])


def section_of(doc: dict) -> dict:
    """The patch as a wired frame of its own: a Wave over the scene into every
    inlet, every outlet onto an output, the Wave onto the next."""
    out = [p for p in doc["ports"] if "from" in p]
    ins = [p for p in doc["ports"] if "to" in p]
    nodes = [*doc["nodes"], {"kind": "effect", "file": "wave"}]
    w = [{"from": "shape.1", "to": "scene.geometry"},
         {"from": "scene", "to": "wave.1.slot.1.image"},
         *doc["wires"],
         *({"from": "wave.1.slot.1", "to": p["to"]} for p in ins),
         *({"from": p["from"], "to": f"output.{k + 1}.image"} for k, p in enumerate(out)),
         {"from": "wave.1.slot.1", "to": f"output.{len(out) + 1}.image"}]
    return {"frame": "wired", "nodes": nodes, "wires": w}


@pytest.mark.slow
@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_a_shipped_patch_draws_a_moving_picture(ctx, path):
    from hyperspace.fx import FxState
    from hyperspace.outputs import OutputDraw, Switches
    from hyperspace.render import Renderer

    doc = json.loads(path.read_text())
    spec = G.read_graph(section_of(doc), effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.wiring = spec.wiring()
    r.fx.state.values["wave.1"].update(on=True, mix=1.0, amount=0.2)
    for pid, v in doc["values"].items():
        node, key = pid.rsplit(".", 1)
        if node in r.fx.state.values:
            r.fx.state.values[node].update({key: v})
    n = sum(1 for p in doc["ports"] if "from" in p) + 1
    vs = [OutputDraw(Switches(), (160, 120), target=_fbo(ctx, 160, 120)) for _ in range(n)]
    for k in range(5):
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0 + k / 30)
        assert ctx.error == "GL_NO_ERROR" and not r.fx.errors, r.fx.errors
    shown, source = _px(vs[0].target).astype(int), _px(vs[-1].target).astype(int)
    assert shown[..., :3].max() > 0
    assert not np.array_equal(shown, source)
