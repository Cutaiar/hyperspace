"""A shape's faces show the pictures wired into `faces` … `faces4`, spread
over them by `shape.<n>.face_inputs`: all (the first wired on every face),
alternate (the first two on alternate faces) or cycle (every wired one in
turn). A face whose input has no picture this frame draws its pattern."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _draw, _faces, _media, _rgba
from support.graph_wired import wired
from support.undo import boot

from hyperspace import graph as G
from hyperspace.nodespec import (
    ALL_FACES,
    ALTERNATE,
    CYCLE,
    FACE_PORTS,
    FACE_SPREADS,
    face_input,
    face_table,
)
from hyperspace.view import SHAPE

from ._4 import wired_renderer

RED, BLUE, GREEN = (255, 0, 0), (0, 0, 255), (0, 255, 0)
BASE = (("shape.1", "scene.geometry"), ("scene", "output.all.image"))
TWO = (*BASE, ("channel.a", "shape.1.faces"), ("channel.b", "shape.1.faces2"))
THREE = (*TWO, ("channel.c", "shape.1.faces3"))


def test_a_face_shows_its_tables_entry_wrapping_by_face_number():
    assert [face_input((), f) for f in range(3)] == [1, 1, 1]
    assert [face_input((1, 2), f) for f in range(5)] == [1, 2, 1, 2, 1]
    assert [face_input((1, 3, 4), f) for f in range(7)] == [1, 3, 4, 1, 3, 4, 1]


@pytest.mark.parametrize("spread, wired_in, table", [
    (ALL_FACES, [1, 2, 3], (1,)),
    (ALL_FACES, [3, 2], (2,)),          # the first wired, input 1 or not
    (ALTERNATE, [1, 2, 3], (1, 2)),
    (ALTERNATE, [4, 2], (2, 4)),
    (ALTERNATE, [1], (1,)),             # one wired: on every face
    (CYCLE, [3, 1, 2], (1, 2, 3)),
    (CYCLE, [1, 2, 3, 4], (1, 2, 3, 4)),
    (CYCLE, [], ()),                    # none wired: every face its pattern
])
def test_the_spread_makes_the_table_of_the_wired_inputs(spread, wired_in, table):
    assert face_table(spread, wired_in) == table


def test_the_spread_is_a_shape_setting_of_three_choices(tmp_path):
    assert FACE_SPREADS == ["all", "alternate", "cycle"]
    r = boot(tmp_path / "home")
    p = r.reg["shape.1.face_inputs"]
    assert p.choices == FACE_SPREADS and p.base == ALL_FACES and p.group == "view"
    p.set(CYCLE)
    r.reg.apply()
    assert r.deck.view.nodes[SHAPE].face_inputs == CYCLE


def test_each_face_input_is_its_own_picture_port():
    assert G.Shape.INPUTS == {p: G.IMAGE for p in FACE_PORTS}
    spec = G.read_graph(wired(*TWO, ("channel.c", "shape.1.faces4")))
    assert not spec.notes, spec.notes
    assert {w.dst for w in spec.wires} >= {"shape.1.faces", "shape.1.faces2", "shape.1.faces4"}


def test_a_camera_into_a_face_input_through_a_delay_is_no_loop():
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", "output.all.image"),
                              ("shape.1", "scene.2.geometry"), ("camera.2", "scene.2.camera"),
                              ("scene.2", "delay.1.image"), ("delay.1", "shape.1.faces2"),
                              nodes=[{"kind": "delay"}, {"kind": "camera", "instance": 2}]))
    assert not spec.notes, spec.notes
    assert G.Wire("delay.1", "shape.1.faces2") in spec.wires
    straight = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", "output.all.image"),
                                  ("scene", "shape.1.faces2")))
    assert any("makes a loop" in n for n in straight.notes), straight.notes


def _view(spread):
    s = _faces()
    s.nodes[SHAPE].face_inputs = spread
    return s


def _frame(ctx, spread, pairs=THREE, frames=1):
    m = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(16, 9, BLUE)),
               c=Still(_rgba(16, 9, GREEN)))
    r = wired_renderer(ctx, m, pairs)
    (px,) = _draw(ctx, r, _view(spread), frames=frames)
    assert r.face_error == "", r.face_error
    return px[..., :3]


def _colours(px):
    lit = px.sum(axis=2) > 60
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    return (int((lit & (r > g + 40) & (r > b + 40)).sum()),
            int((lit & (b > r + 40) & (b > g + 40)).sum()),
            int((lit & (g > r + 40) & (g > b + 40)).sum()))


def test_all_shows_the_first_input_on_every_face(ctx):
    red, blue, green = _colours(_frame(ctx, ALL_FACES))
    assert red > 200 and blue == 0 and green == 0, (red, blue, green)


def test_alternate_shows_the_first_two_inputs(ctx):
    red, blue, green = _colours(_frame(ctx, ALTERNATE))
    assert red > 100 and blue > 100 and green == 0, (red, blue, green)


def test_cycle_shows_every_wired_input(ctx):
    red, blue, green = _colours(_frame(ctx, CYCLE))
    assert red > 50 and blue > 50 and green > 50, (red, blue, green)


def test_with_one_input_wired_every_spread_is_the_same_frame(ctx):
    one = (*BASE, ("channel.a", "shape.1.faces"))
    frames = [_frame(ctx, k, one) for k in (ALL_FACES, ALTERNATE, CYCLE)]
    assert np.array_equal(frames[0], frames[1]) and np.array_equal(frames[0], frames[2])


def test_with_nothing_wired_into_the_faces_every_spread_draws_the_pattern(ctx):
    plain = _frame(ctx, ALL_FACES, BASE)
    assert np.array_equal(_frame(ctx, CYCLE, BASE), plain)


def test_a_second_scene_through_a_delay_reaches_its_faces_a_frame_later(ctx):
    pairs = (("shape.1", "scene.geometry"), ("scene", "output.all.image"),
             ("shape.1", "scene.2.geometry"), ("camera.2", "scene.2.camera"),
             ("scene.2", "delay.1.image"), ("delay.1", "shape.1.faces2"))
    nodes = [{"kind": "delay"}, {"kind": "camera", "instance": 2}]
    r = wired_renderer(ctx, None, pairs, nodes)
    first = _draw(ctx, r, _view(CYCLE))[0]
    assert r.face_error == "", r.face_error
    # the delay's first frame holds nothing: every face draws the pattern
    plain = _draw(ctx, wired_renderer(ctx, None, pairs[:2]), _faces())[0]
    assert np.array_equal(first, plain)
    # from the next frame the faces show what scene.2 drew the frame before
    later = _draw(ctx, r, _view(CYCLE), frames=2)[0]
    assert r.face_error == "", r.face_error
    plain_later = _draw(ctx, wired_renderer(ctx, None, pairs[:2]), _faces(), frames=2)[0]
    assert not np.array_equal(later, plain_later)


def test_the_face_cameras_patch_feeds_three_cameras_into_its_cubes_faces():
    import json
    from pathlib import Path

    doc = json.loads((Path(__file__).parents[2] / "loadable/faces/face-cameras.json").read_text())
    spec = G.read_graph(doc["graph"])
    assert not spec.notes, spec.notes
    into = {w.dst: w.src for w in spec.wires}
    assert [into[f"shape.1.{p}"] for p in FACE_PORTS[:3]] == ["delay.1", "delay.2", "delay.3"]
    assert [into[f"delay.{m}.image"] for m in (1, 2, 3)] == ["scene.2", "scene.3", "scene.4"]
    assert [into[f"scene.{n}.camera"] for n in (2, 3, 4)] == ["camera.2", "camera.3", "camera.4"]
    assert doc["values"]["shape.1.face_inputs"] == CYCLE
    assert face_table(CYCLE, [1, 2, 3]) == (1, 2, 3)
