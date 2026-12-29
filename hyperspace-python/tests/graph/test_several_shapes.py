"""Several shape nodes and several faces pattern nodes in one scene: each
drawn from its own state — its own faces, its own pattern, its own picture
— and each adding its own faces to the scene's cover."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _fbo, _media, _px, _rgba
from support.media_render import OutputDraw, Switches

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
    v = OutputDraw(Switches(), SIZE, target=_fbo(ctx, *SIZE))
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


def test_the_cover_draws_hold_no_renderer(ctx):
    """What each shape leaves for the scene's cover holds no renderer, so
    none makes a cycle with it: the pass's draws are handed one."""
    import gc

    r = wired_renderer(ctx, None, ((SHAPE, "scene.geometry"), ("shape.2", "scene.geometry"),
                                   ("scene", ALL)))
    _frame(ctx, r)
    covers = r.scene_pass_of("scene").covers
    assert len(covers) == 2
    assert not any(x is r for c in covers for x in gc.get_referents(*(
        getattr(c, "__closure__", None) or ())))
    assert not any(isinstance(cell.cell_contents, type(r))
                   for c in covers for cell in (c.__closure__ or ()))


@pytest.mark.parametrize("pick", [1, 2])
def test_a_switch_over_two_patterns_draws_the_faces_from_the_one_it_picks(ctx, pick):
    """Two pattern nodes into a switch into the faces: the faces read the
    pattern the switch picks — its state and its clock — as if it were wired
    straight in."""
    from hyperspace.view import SwitchState

    s = _view()
    s.nodes["switch.1"] = SwitchState(select=pick)
    switched = wired_renderer(ctx, None, (("shape.1", "scene.geometry"),
                                          ("pattern.1", "switch.1.in1"),
                                          ("pattern.2", "switch.1.in2"),
                                          ("switch.1", "shape.1.faces"), ("scene", ALL)),
                              [{"kind": "switch"}])
    straight = wired_renderer(ctx, None, (("shape.1", "scene.geometry"),
                                          (f"pattern.{pick}", "shape.1.faces"), ("scene", ALL)))
    got, want = _frame(ctx, switched, s), _frame(ctx, straight, s)
    assert _drawn(want).any() and np.array_equal(got, want)
    shape = next(n for n in switched._graph.order if isinstance(n, G.Shape))
    assert shape.pattern() is not None                       # (no frame: any input)


def test_a_pattern_not_picked_keeps_its_clock_moving_at_its_own_speed(ctx):
    """A switch away from a pattern, its speed changed while hidden, and back:
    its clock went on at each speed in turn, never jumping by the speed now
    over the whole hidden time."""
    from hyperspace.patterns import SPEED
    from hyperspace.view import SwitchState

    s = _view()
    s.nodes["switch.1"] = SwitchState(select=2)
    r = wired_renderer(ctx, None, (("shape.1", "scene.geometry"),
                                   ("pattern.1", "switch.1.in1"),
                                   ("pattern.2", "switch.1.in2"),
                                   ("switch.1", "shape.1.faces"), ("scene", ALL)),
                       [{"kind": "switch"}])

    def at(t: float) -> float:
        v = OutputDraw(Switches(), SIZE, target=_fbo(ctx, *SIZE))
        r.draw_outputs(s, *SIZE, 1.0, [v], t_now=t)
        return r._ptime["pattern.2"][0]

    assert at(2.0) == 2.0
    s.nodes["switch.1"].select = 1                       # away
    assert at(3.0) == 3.0
    s.nodes["pattern.2"].mod[SPEED] = 3.0               # faster, while hidden
    assert at(4.0) == 6.0
    s.nodes["switch.1"].select = 2                       # and back
    assert at(5.0) == 9.0


def test_two_fractals_in_one_scene_each_cover_their_own_cells(ctx):
    """Two fractal shapes drawn on the GPU in one scene: the cover is both,
    each from its own cells, as the union of each drawn alone."""
    from hyperspace.geometry import shape_index

    s = _view()
    for sid, form in ((SHAPE, "Menger sponge"), ("shape.2", "Sierpinski tetrahedron")):
        s.nodes[sid].form = shape_index(form)

    def rig(*shapes):
        return wired_renderer(ctx, None, (*((x, "scene.geometry") for x in shapes),
                                          ("scene", ALL)))

    one, two, both = rig(SHAPE), rig("shape.2"), rig(SHAPE, "shape.2")
    for r in (both, one, two):
        _frame(ctx, r, s)
    covers = [_cover(r) for r in (both, one, two)]
    assert covers[1].any() and covers[2].any() and (covers[1] != covers[2]).any()
    assert np.array_equal(covers[0], covers[1] | covers[2])


def test_an_undone_delete_gives_a_shape_back_its_spin_and_a_pattern_its_phase(tmp_path):
    """A paused shape turned away from rest, deleted and the delete undone,
    comes back at its pose (no param holds it); a pattern its media path's
    phase. The spin that moves every frame makes no undo step of its own."""
    from support.graph_edit import free_rig
    from support.undo import settle

    rig, e, _ = free_rig(tmp_path, ("shape.1", "scene.geometry"),
                         ("shape.2", "scene.geometry"), ("pattern.2", "shape.2.faces"),
                         ("scene", ALL), undo_rig=True)
    store = rig.reg.node_state
    rig.reg["shape.2.rotate"].set(False)
    rig.reg["pattern.2.media_rate"].set(0.0)            # (its path held still)
    store["shape.2"].ang = [0.3, -0.7, 1.1, 0.5, -0.9, 1.3]
    store["pattern.2"].media_phase = 2.5
    settle(rig)
    rig.undo.clear()
    store["shape.1"].ang[0] += 0.4                  # a spin: no step
    settle(rig)
    assert rig.undo.stack == []
    assert e.drop_node("shape.2") is None and e.drop_node("pattern.2") is None
    assert "shape.2" not in store and "pattern.2" not in store
    settle(rig)
    assert rig.undo.undo()
    assert store["shape.2"].ang == [0.3, -0.7, 1.1, 0.5, -0.9, 1.3]
    assert store["pattern.2"].media_phase == 2.5
    assert rig.reg["shape.2.rotate"].value is False


def test_a_mark_taken_before_a_hot_reload_still_gives_a_shape_its_spin_back(tmp_path):
    """A graph mark whose held state was taken by loadable.py as it was
    before a reload (another `_Held` class) still gives a re-made shape its
    spin, and is still equal to a mark taken now."""
    import importlib.util

    from support.graph_edit import free_rig

    from hyperspace import loadable

    rig, e, _ = free_rig(tmp_path, ("shape.1", "scene.geometry"),
                         ("shape.2", "scene.geometry"), ("scene", ALL))
    store, gs = rig.reg.node_state, rig.loaded_patch.graph
    store["shape.2"].ang = [0.3, -0.7, 1.1, 0.5, -0.9, 1.3]
    spec = importlib.util.spec_from_file_location("hyperspace.loadable_before", loadable.__file__)
    before = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(before)
    mark = (*gs.mark()[:4], before._Held.take(store))
    assert type(mark[4]) is not loadable._Held and mark == gs.mark()
    assert e.drop_node("shape.2") is None and "shape.2" not in store
    gs.put(mark)
    assert store["shape.2"].ang == [0.3, -0.7, 1.1, 0.5, -0.9, 1.3]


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


def test_the_faces_read_the_pattern_node_their_shape_handed_over(ctx):
    """In a frame the faces read the pattern node `Shape.prepare` handed the
    pass (None: none, the un-driven pattern); outside a frame, `pattern.1`."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    for handed, want in ((False, "pattern.1"), (None, None), ("pattern.2", "pattern.2")):
        r._face_pattern = handed
        assert r._faces_pattern() == want, handed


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
    g = G.build_graph([OutputDraw(Switches(), SIZE)], spec.wiring())
    shapes = [n for n in g.order if isinstance(n, G.Shape)]
    assert [n.name for n in shapes] == ["shape.1", "shape.2"]
    assert shapes[1].pattern().name == "pattern.2" and shapes[0].pattern() is None


def test_the_picker_adds_another_shape_and_pattern_each_with_its_own_params(tmp_path):
    """The picker adds `shape.2` beside `shape.1` and `pattern.2` beside
    `pattern.1`, each unwired, its params its own; a shape deleted takes its
    params and its state with it."""
    from support.graph_edit import free_rig

    free, e, pushed = free_rig(tmp_path, ("shape.1", "scene.geometry"),
                               ("pattern.1", "shape.1.faces"), ("scene", ALL))
    assert e.add_node("shape") is None and e.added == "shape.2"
    assert e.add_node("pattern") is None and e.added == "pattern.2"
    assert e.add_node("shape") is None and e.added == "shape.3"
    spec = free.loaded_patch.graph.spec
    assert {"shape.2", "shape.3", "pattern.2"} <= {x.name for x in spec.frame_nodes}
    assert pushed == ["add shape.2", "add pattern.2", "add shape.3"]
    reg, store = free.reg, free.reg.node_state
    for pid in ("shape.2.form", "shape.2.position.x", "shape.3.faces", "pattern.2.mix"):
        assert pid in reg, pid
    reg["shape.2.form"].set(5)
    reg["pattern.2.mode"].set(4)
    assert store["shape.2"].form == 5 and store["shape.1"].form != 5
    assert store["pattern.2"].mode == 4 and store["pattern.1"].mode != 4
    assert e.drop_node("shape.3") is None
    assert "shape.3.form" not in reg and "shape.3" not in store and "shape.2.form" in reg
