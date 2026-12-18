"""The flow-obstacle loadables (`loadable/flow/`): each reads with nothing refused,
draws through the renderer over a stand-in matte, stops the field's push inside
the matte and not outside it, and (the skeleton's and the Vive's) lands a lane on
the well's Point."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from support.graph_faces import _fbo, _px
from support.graph_segment import FakeWorker, _draw, _s, _sources

from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches

ROOT = Path(__file__).resolve().parents[2] / "loadable" / "flow"
FILES = sorted(ROOT.glob("*.json"))
IDS = [f.stem for f in FILES]
SIZE = (64, 48)
GATE = "combine.5"


def test_there_are_flow_loadables():
    assert sorted(IDS) == ["flow-obstacle", "flow-obstacle-skeleton", "flow-obstacle-vive"]


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_a_flow_loadable_reads_with_nothing_refused(path):
    from hyperspace.fx import FxState

    doc = json.loads(path.read_text())
    spec = G.read_graph(doc["graph"], effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    assert doc["note"] and doc["media"]["channels"]["a"]


def _blob() -> np.ndarray:
    """A matte passing the middle of the frame, rows top first."""
    m = np.zeros((24, 32), np.uint8)
    m[6:18, 10:22] = 255
    return m


@pytest.mark.slow
def test_the_push_stops_inside_the_matte_and_the_background_is_dragged(ctx):
    from hyperspace.render import Renderer

    doc = json.loads((ROOT / "flow-obstacle.json").read_text())
    graph = {**doc["graph"], "wires": [
        *[w for w in doc["graph"]["wires"] if w["to"] != "output.all.image"],
        {"from": "composite.1", "to": "output.1.image"},
        {"from": f"{GATE}.slot.1", "to": "output.2.image"}]}
    worker = FakeWorker(_blob())
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = _sources()
    r.segment_cfg = {}
    r.segment_factory = lambda c, name: worker
    spec = G.read_graph(graph, effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.hold(spec.effect_names())
    # the shipped push is a few thousandths of a frame height, under what 8 bits of grey show
    loud = {**doc["values"], "scale.1.mul": 0.4}
    for pid, v in loud.items():
        node, key = pid.rsplit(".", 1)
        if node in r.fx.state.values:
            r.fx.state.values[node].update({key: v})
    # the stand-in matte is unfeathered, so the edges are sharp
    views = [OutputDraw(Switches(), SIZE, target=_fbo(ctx, *SIZE)) for _ in range(2)]
    state = _s(feather=0.0, smooth=0.0)
    for k in range(8):
        r.draw_outputs(state, *SIZE, 1.0, views, t_now=2.0 + k / 30)
        assert ctx.error == "GL_NO_ERROR" and not r.fx.errors, r.fx.errors
    field = _px(views[1].target)[..., :2].astype(int)
    inside, outside = field[24, 32], field[3, 3]
    assert np.abs(inside - 128).max() <= 2          # no push where you stand
    assert np.abs(outside - 128).max() > 2          # the push is there elsewhere


@pytest.mark.parametrize(("name", "lane", "scheme", "names"), [
    ("flow-obstacle-skeleton", "r_wrist", "skel", ["r_wrist.x", "r_wrist.y"]),
    ("flow-obstacle-vive", "right", "vive", ["right/x", "right/y"])])
def test_a_lane_lands_on_the_wells_point(name, lane, scheme, names):
    doc = json.loads((ROOT / f"{name}.json").read_text())
    routes = {r["source"]: r for r in doc["routes"]}
    assert set(routes) == {f"{scheme}:{n}" for n in names}
    assert {r["target"] for r in doc["routes"]} == {"point.1.x", "point.1.y"}
    assert all(r["op"] == "position" for r in doc["routes"])


@pytest.mark.parametrize(("name", "scheme", "names"), [
    ("flow-obstacle-skeleton", "skel", {"r_wrist.x": 0, "r_wrist.y": 1}),
    ("flow-obstacle-vive", "vive", {"right/x": 0, "right/y": 1})])
def test_a_fed_lane_moves_the_wells_point_over_its_whole_range(tmp_path, name, scheme, names):
    import shutil

    from conftest import boot_home

    home = tmp_path / "home"
    (home / "loadable").mkdir(parents=True)
    shutil.copyfile(ROOT / f"{name}.json", home / "loadable" / f"{name}.json")
    app = boot_home(home)
    assert app.loaded_patch.load(name) == []
    router, reg = app.router, app.reg
    router.names[scheme] = names
    router.rests[scheme] = [0.5, 0.5]
    for lane, (x, y) in {"left": (0.0, 1.0), "right": (1.0, 0.0), "mid": (0.5, 0.5)}.items():
        router.feed(scheme, np.array([x, y]))
        router.modulate(dt=1 / 60)
        reg.apply()
        assert reg["point.1.x"].modulated and reg["point.1.y"].modulated
        assert reg["point.1.x"].value == pytest.approx(x * 2 - 1, abs=1e-6), lane
        assert reg["point.1.y"].value == pytest.approx(y * 2 - 1, abs=1e-6), lane
