"""A saved look with several scenes: each declared, each its own eye and target."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.graph_masks import _views

from hyperspace import graph as G
from hyperspace import graphview, params
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.view import SHAPE, EyeState, ShapeState, ViewState

SIZE = (160, 100)
TURN = math.radians(60)
TESSERACT = 3                     # (geometry.SHAPES[3], the tesseract)


def _two(*extra: dict, nodes=({"kind": "scene", "instance": 2},)) -> dict:
    """One tesseract, seen by two scenes, each into its own output."""
    return {"frame": "wired", "nodes": list(nodes), "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "shape.1", "to": "scene.2.geometry"},
        {"from": "scene", "to": "output.1.image"}, {"from": "scene.2", "to": "output.2.image"},
        *extra]}


def _one(*extra: dict) -> dict:
    return {"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "scene", "to": "output.1.image"},
        *extra]}


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _px(f) -> np.ndarray:
    w, h = f.size
    return np.frombuffer(f.read(components=4), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def _draw(ctx, s, section, n=2):
    """(renderer, each output's pixels) of one frame of `section`."""
    from hyperspace.outputs import Switches, View
    from hyperspace.render import Renderer
    r = Renderer(ctx)
    r.wiring = G.read_graph(section).wiring()
    vs = [View(Switches(), SIZE, target=_fbo(ctx, *SIZE)) for _ in range(n)]
    r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return r, [_px(v.target) for v in vs]


def test_a_scene_entry_brings_its_own_eye_params_and_keeps_the_firsts_ids():
    chain = Analyzer(Analyser())
    view = ViewState()
    reg = params.build_registry(view, Control(chain), NS(chain=chain))
    assert {"eye.fov", "eye.distance"} <= {p.id for p in reg} and reg.eye_state is view.eyes
    # the first eye keeps exactly its ids: no orbit, so no saved show moves
    assert {p.id for p in reg if p.id.startswith("eye.")} == {"eye.fov", "eye.distance"}
    assert "eye.yaw" not in reg and "eye.pitch" not in reg
    got = params.declare_scenes(reg, ["scene", "scene.2", "scene.3"])
    assert sorted(got) == sorted(f"eye.{n}.{k}" for n in (2, 3) for k in params.EYE_KEYS)
    # a new scene's eye is the default eye, on the world's origin
    assert view.eyes["scene.2"] == EyeState()
    reg["eye.2.yaw"].set(TURN)
    assert view.eyes["scene.2"].eye_yaw == pytest.approx(TURN)
    assert params.declare_scenes(reg, ["scene", "scene.2"]) == [
        f"eye.3.{k}" for k in params.EYE_KEYS]
    assert "scene.3" not in view.eyes and "eye.fov" in reg
    assert not any(p.id.startswith("eye.3.") for p in reg)

    # each eye is listed on its scene's node only
    rule = graphview.OWNERS["eye"]
    ctx = graphview._Ctx(names={"scene", "scene.2"})
    assert rule("eye.fov", ctx) == "scene" and rule("eye.2.yaw", ctx) == "scene.2"
    assert rule("eye.3.yaw", ctx) is None                  # (no such scene in the frame)
    assert params.eye_prefix("scene.2") == "eye.2" and params.eye_prefix("scene") == "eye"

    # adding a scene makes the next one, seeing what the first sees
    doc = _one({"from": "hands.1", "to": "scene.geometry"})
    assert graphview.next_scene(doc) == 2
    seen = graphview._seen_copied(doc, "scene.2")
    assert seen == ["shape.1", "hands.1"]
    assert [w for w in doc["wires"] if w["to"] == "scene.2.geometry"] == [
        {"from": "shape.1", "to": "scene.2.geometry"}, {"from": "hands.1", "to": "scene.2.geometry"}]
    assert graphview.next_scene({"nodes": [{"kind": "scene", "instance": 2}]}) == 3


def test_a_bad_scene_instance_refuses_the_load_and_an_undeclared_wire_is_said():
    for n in (0, -1, True, "2"):
        with pytest.raises(G.GraphError):
            G.read_graph({"frame": "wired", "nodes": [{"kind": "scene", "instance": n}]})
    spec = G.read_graph(_two(nodes=()))
    assert any('no scene.2 node in this graph (add one: {"kind": "scene", "instance": 2})'
               in n for n in spec.notes)


def test_two_scenes_draw_one_world_from_two_eyes(ctx):
    # one tesseract seen by two scenes, each into its own output through its own eye,
    # its CPU half (turn, projection, sort) made once that frame
    s = ViewState(eyes={"scene.2": EyeState(eye_yaw=TURN)},
                  nodes={SHAPE: ShapeState(form=TESSERACT)})
    r, (front, side) = _draw(ctx, s, _two())
    assert r.stats.get("posed") == 1                       # once a frame, not once a scene
    assert (front[..., :3] > 0).sum() > 100 and (side[..., :3] > 0).sum() > 100
    assert not np.array_equal(front, side)                 # two angles
    # each is what one scene draws through that eye: the first, at rest...
    _, (alone,) = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), _one(), n=1)
    assert np.array_equal(front, alone)
    # ...and the second, the tesseract seen from 60 degrees round: the same as the
    # first scene's eye standing there (the orbit is the eye's alone)
    _, (turned,) = _draw(ctx, ViewState(eyes={"scene.2": EyeState(eye_yaw=TURN)},
                                        nodes={SHAPE: ShapeState(form=TESSERACT)}),
                         {"frame": "wired", "nodes": [{"kind": "scene", "instance": 2}],
                          "wires": [{"from": "shape.1", "to": "scene.2.geometry"},
                                    {"from": "scene.2", "to": "output.1.image"}]}, n=1)
    assert np.array_equal(side, turned)

    # each scene has its own target, dropped with the scene
    r, _ = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), _two())
    one, two = r.scene_pass_of("scene"), r.scene_pass_of("scene.2")
    assert one is not two and one.target.tex is not None and two.target.tex is not None
    assert one.target.tex is not two.target.tex and r.scene is one.target
    from hyperspace.outputs import Switches, View
    r.wiring = G.read_graph(_one()).wiring()
    r.draw_outputs(ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), *SIZE, 1.0,
                   [View(Switches(), SIZE, target=_fbo(ctx, *SIZE))], t_now=2.0)
    assert "scene.2" not in r._scene_passes()

    # a keyed scene's cover masks its own pass, by name
    for keyed in ("scene", "scene.2"):
        doc = _two({"from": "scene.2.cover", "to": "cut.1.mask"}, {"from": "scene", "to": "cut.1.image"},
                   {"from": "scene.cover", "to": "cut.2.mask"}, {"from": "scene.2", "to": "cut.2.image"},
                   nodes=({"kind": "scene", "instance": 2}, {"kind": "cut"},
                          {"kind": "cut", "instance": 2}))
        doc["wires"] = [w for w in doc["wires"] if not w["to"].startswith("output.")]
        doc["wires"] += [{"from": "cut.1", "to": "output.1.image"},
                         {"from": "cut.2", "to": "output.2.image"}]
        doc["keys"] = [keyed]
        assert G.read_graph(doc).notes == ()
        g = G.build_graph(_views(), G.read_graph(doc).wiring())
        assert g.nodes["scene(cover)"].of() == "scene" and g.nodes["scene.2(cover)"].of() == "scene.2"
        r, (one, two) = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT, faces=True)}),
                              doc)
        assert "scene(key)" not in r._scene_passes() and "scene.2(key)" not in r._scene_passes()
        assert (one[..., :3] > 0).any() and (two[..., :3] > 0).any()
