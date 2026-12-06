"""Several shape nodes and several faces pattern nodes in one scene: each
drawn from its own state — its own faces, its own pattern, its own picture
— and each adding its own faces to the scene's cover."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _fbo, _media, _px, _rgba
from support.media_render import Switches, View

from hyperspace import graph as G
from hyperspace.view import SHAPE, PatternState, ShapeState, ViewState

from ._4 import wired_renderer

SIZE = (160, 120)
ALL = "output.all.image"
RED, BLUE = (255, 0, 0), (0, 0, 255)


def _shape(x: float, form: int) -> ShapeState:
    """A shape with its faces on, alone, set `x` world units to the side."""
    return ShapeState.at(form=form, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4, pitch=0.25,
                         faces=True, lines=False, points=False, bright=2.0, zoom=0.8,
                         pan=(x, 0.0))


def _view() -> ViewState:
    return ViewState(nodes={SHAPE: _shape(-0.45, 3), "shape.2": _shape(0.45, 10),
                            "pattern.1": PatternState(mode=2), "pattern.2": PatternState(mode=7)})


def _frame(ctx, r, s=None):
    v = View(Switches(), SIZE, target=_fbo(ctx, *SIZE))
    r.draw_outputs(_view() if s is None else s, *SIZE, 1.0, [v], t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return _px(v.target)


def _cover(r) -> np.ndarray:
    """The scene's cover as its last frame left it: where a face is."""
    with r.scene_pass("scene"):
        tex = r._draw_cover(*SIZE)
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w, -1)[..., 0] > 0


def _drawn(img: np.ndarray) -> np.ndarray:
    return img[..., :3].any(axis=-1)


def _apart(both, one, two):
    """Each alone, both together: outside the overlap each is its own alone."""
    a, b = _drawn(one), _drawn(two)
    assert (a & b).any() and (a & ~b).any() and (b & ~a).any()      # (they overlap)
    assert np.array_equal(both[a & ~b], one[a & ~b])
    assert np.array_equal(both[b & ~a], two[b & ~a])
    assert not _drawn(both)[~a & ~b].any()


@pytest.mark.parametrize("by", ["patterns", "pictures"])
def test_two_shapes_in_one_scene_each_draw_their_own_faces(ctx, by):
    """Two shape nodes in one scene, the faces of each from its own pattern
    node (or its own picture): each outside the overlap is itself drawn
    alone, and the cover is both shapes' faces."""
    if by == "patterns":
        media, feed = None, {SHAPE: "pattern.1", "shape.2": "pattern.2"}
    else:
        media = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(16, 9, BLUE)))
        feed = {SHAPE: "channel.a", "shape.2": "channel.b"}

    def rig(*shapes):
        pairs = [p for s in shapes for p in ((s, "scene.geometry"), (feed[s], f"{s}.faces"))]
        return wired_renderer(ctx, media, (*pairs, ("scene", ALL)))

    one, two, both = rig(SHAPE), rig("shape.2"), rig(SHAPE, "shape.2")
    pics = [_frame(ctx, r) for r in (both, one, two)]
    _apart(*pics)
    if by == "pictures":
        # each its own picture, in a target of its own
        assert set(both.face_pics.of) == {SHAPE, "shape.2"}
        tex = [both.face_pics[n].tex for n in (SHAPE, "shape.2")]
        assert tex[0] is not tex[1]
        a, b = _drawn(pics[1]), _drawn(pics[2])
        assert pics[0][a & ~b][..., 0].mean() > pics[0][a & ~b][..., 2].mean()
        assert pics[0][b & ~a][..., 2].mean() > pics[0][b & ~a][..., 0].mean()
    covers = [_cover(r) for r in (both, one, two)]
    assert covers[1].any() and covers[2].any()
    assert np.array_equal(covers[0], covers[1] | covers[2])
    assert both.scene_pass_of("scene").copies == 2


def test_each_pattern_runs_its_own_clock():
    """A pattern node's clock moves at its own SPEED, never another's."""
    from hyperspace.patterns import SPEED
    from hyperspace.render import Renderer

    s = _view()
    s.nodes["pattern.2"].mod[SPEED] = 2.0
    r = Renderer.__new__(Renderer)
    r._ptime = {}
    assert r._pattern_clock(s, 1.0, "pattern.1") == 1.0
    assert r._pattern_clock(s, 1.0, "pattern.2") == 2.0
    assert r._pattern_clock(s, 1.5, "pattern.1") == 1.5
    assert r._pattern_clock(s, 1.5, "pattern.2") == 3.0


def test_a_section_holds_any_number_of_shapes_and_patterns():
    sec = {"frame": "wired",
           "nodes": [{"kind": "shape", "instance": 3}, {"kind": "pattern", "instance": 2}],
           "wires": [{"from": "shape.1", "to": "scene.geometry"},
                     {"from": "shape.2", "to": "scene.geometry"},
                     {"from": "pattern.2", "to": "shape.2.faces"},
                     {"from": "scene", "to": ALL}]}
    spec = G.read_graph(sec)
    assert spec.notes == ()
    assert spec.to_json()["nodes"] == sec["nodes"]
    assert G.read_graph(spec.to_json()) == spec
    g = G.build_graph([View(Switches(), SIZE)], spec.wiring())
    shapes = [n for n in g.order if isinstance(n, G.Shape)]
    assert [n.name for n in shapes] == ["shape.1", "shape.2"]
    assert shapes[1].pattern().name == "pattern.2" and shapes[0].pattern() is None
