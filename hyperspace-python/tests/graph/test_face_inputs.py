"""A shape's faces show its numbered picture inputs by a face table: face f
shows input table[f mod len(table)], 0 its pattern, no table every face
input 1. The table is the shape entry's, read and written with the section,
and set by the graph verb ``face_inputs``."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _draw, _faces, _media, _rgba
from support.graph_wired import wired
from support.undo import DT, boot

from hyperspace import graph as G
from hyperspace import graphview, surface, undo
from hyperspace.nodespec import (
    FACE_PORTS,
    FACE_TABLE_MAX,
    face_input,
    face_port,
    face_table_refusal,
    with_face_input,
)
from hyperspace.surface import Batch, ClientsDevice, Command

from ._4 import wired_renderer

RED, BLUE = (255, 0, 0), (0, 0, 255)
BASE = (("shape.1", "scene.geometry"), ("scene", "output.all.image"))
TWO = (*BASE, ("channel.a", "shape.1.faces"), ("channel.b", "shape.1.faces2"))


def test_a_face_shows_its_tables_entry_wrapping_by_face_number():
    assert [face_input((), f) for f in range(3)] == [1, 1, 1]
    assert [face_input((1, 2), f) for f in range(5)] == [1, 2, 1, 2, 1]
    assert [face_input((0, 3, 4), f) for f in range(7)] == [0, 3, 4, 0, 3, 4, 0]
    assert [face_port(k) for k in (1, 2, 3, 4)] == list(FACE_PORTS)


@pytest.mark.parametrize("table, words", [
    ("12", "a list of inputs"),
    ([5], "5 is no input"),
    ([-1], "-1 is no input"),
    ([True], "True is no input"),
    ([1.0], "1.0 is no input"),
    ([1] * (FACE_TABLE_MAX + 1), f"at most {FACE_TABLE_MAX}"),
])
def test_a_table_of_no_inputs_is_refused_in_words(table, words):
    assert words in face_table_refusal(table)


def test_a_table_of_inputs_is_a_table():
    for table in ([], [0], [1, 2, 3, 4], [0] * FACE_TABLE_MAX):
        assert face_table_refusal(table) is None


def test_setting_one_face_changes_that_face_alone():
    # an empty table starts as every face of the shape at input 1
    assert with_face_input((), 2, 3, faces=6) == (1, 1, 3, 1, 1, 1)
    # inside the table: that entry
    assert with_face_input((1, 2), 0, 4, faces=6) == (4, 2)
    # past its end: the table grows to every face, each new entry what the
    # wrap showed there
    got = with_face_input((1, 2), 4, 3, faces=6)
    assert got == (1, 2, 1, 2, 3, 2)
    shape = 6
    before = [face_input((1, 2), f) for f in range(shape)]
    after = [face_input(got, f) for f in range(shape)]
    assert [f for f in range(shape) if before[f] != after[f]] == [4]
    # never cut: a shape with fewer faces than the table uses its start
    assert with_face_input((1, 2, 3, 4), 0, 0, faces=2) == (0, 2, 3, 4)
    # a face past the longest table sets the entry it wraps onto
    assert with_face_input((1, 2), FACE_TABLE_MAX + 1, 4, faces=FACE_TABLE_MAX + 4) == (1, 4)


def test_the_table_is_the_shape_entrys_read_and_written_with_the_section():
    sec = wired(*TWO, nodes=[{"kind": "shape", "face_inputs": [1, 2]}])
    spec = G.read_graph(sec)
    assert not spec.notes, spec.notes
    assert spec.to_json()["nodes"] == [{"kind": "shape", "face_inputs": [1, 2]}]
    assert G.read_graph(spec.to_json()) == spec
    assert spec.wiring().face_tables == (("shape.1", (1, 2)),)
    # with no table the section is the bytes it was
    plain = G.read_graph(wired(*TWO))
    assert plain.wiring().face_tables == ()
    assert not [e for e in plain.to_json().get("nodes", []) if e.get("kind") == "shape"]


@pytest.mark.parametrize("table", ["12", [9], [1] * (FACE_TABLE_MAX + 1)])
def test_a_shape_entry_with_no_table_refuses_the_section(table):
    with pytest.raises(G.GraphError, match="face_inputs"):
        G.read_graph(wired(*BASE, nodes=[{"kind": "shape", "face_inputs": table}]))


def test_each_face_input_is_its_own_picture_port():
    assert G.Shape.INPUTS == {p: G.IMAGE for p in FACE_PORTS}
    spec = G.read_graph(wired(*TWO, ("channel.c", "shape.1.faces4"),
                              nodes=[{"kind": "shape", "face_inputs": [4, 2, 1]}]))
    assert not spec.notes, spec.notes
    assert {w.dst for w in spec.wires} >= {"shape.1.faces", "shape.1.faces2", "shape.1.faces4"}


def test_a_camera_into_a_face_input_through_a_delay_is_no_loop():
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", "output.all.image"),
                              ("shape.1", "scene.2.geometry"), ("camera.2", "scene.2.camera"),
                              ("scene.2", "delay.1.image"), ("delay.1", "shape.1.faces2"),
                              nodes=[{"kind": "delay"}, {"kind": "camera", "instance": 2},
                                     {"kind": "shape", "face_inputs": [1, 2]}]))
    assert not spec.notes, spec.notes
    assert G.Wire("delay.1", "shape.1.faces2") in spec.wires
    straight = G.read_graph(wired(("shape.1", "scene.geometry"), ("scene", "output.all.image"),
                                  ("scene", "shape.1.faces2")))
    assert any("makes a loop" in n for n in straight.notes), straight.notes


def _two(ctx, table, pairs=TWO):
    nodes = [{"kind": "shape", "face_inputs": list(table)}] if table else []
    m = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(16, 9, BLUE)))
    r = wired_renderer(ctx, m, pairs, nodes)
    (px,) = _draw(ctx, r, _faces())
    assert r.face_error == "", r.face_error
    return px[..., :3]


def _reds_blues(px):
    lit = px.sum(axis=2) > 60
    red = lit & (px[..., 0] > px[..., 2] + 40)
    blue = lit & (px[..., 2] > px[..., 0] + 40)
    return int(red.sum()), int(blue.sum())


def test_the_faces_show_the_input_their_table_names(ctx):
    red, blue = _reds_blues(_two(ctx, ()))
    assert red > 200 and blue == 0, (red, blue)          # no table: input 1 on every face
    red, blue = _reds_blues(_two(ctx, (2,)))
    assert blue > 200 and red == 0, (red, blue)          # input 2 on every face
    red, blue = _reds_blues(_two(ctx, (1, 2)))
    assert red > 100 and blue > 100, (red, blue)         # alternating faces


def test_a_face_at_the_pattern_or_an_unwired_input_draws_the_pattern(ctx):
    pattern = _two(ctx, (), pairs=BASE)
    assert np.array_equal(_two(ctx, (0,)), pattern)
    # input 3 wired to nothing: those faces fall back to the pattern too
    assert np.array_equal(_two(ctx, (3,)), pattern)


@pytest.fixture
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    yield r
    undo.install(None)


def _send(r, *cmds):
    got = []
    r.cd.send(r.panel, Batch(r.panel.id, tuple(cmds)), got.append)
    r.t += DT
    r.clock.tick(r.t)
    r.cd.poll(DT, r.t)
    r.undo.tick(r.t)
    return got[0]


def _tables(r):
    return r.loaded_patch.graph.spec.wiring().face_tables


def test_the_verb_sets_and_clears_a_shapes_table_as_a_step_that_undoes(rig):
    before = rig.loaded_patch.graph.doc
    got = _send(rig, Command("face_inputs", "shape.1", {"table": [1, 2, 0]}))
    assert got.ok, got.refusal
    assert _tables(rig) == (("shape.1", (1, 2, 0)),)
    assert rig.loaded_patch.is_dirty()
    rig.undo.undo()
    assert rig.loaded_patch.graph.doc == before and _tables(rig) == ()
    edit = graphview.Edit(graph=rig.loaded_patch.graph)
    assert graphview.set_face_inputs(edit, "shape.1", [2]) is None
    assert edit.said == "shape.1: faces show inputs 2"
    assert graphview.set_face_inputs(edit, "shape.1", []) is None
    assert edit.said == "shape.1: every face shows input 1"
    assert _tables(rig) == ()


def test_the_verb_refuses_no_table_and_no_shape_and_changes_nothing(rig):
    before = rig.loaded_patch.graph.doc
    bad = _send(rig, Command("face_inputs", "shape.1", {"table": [7]}))
    assert not bad.ok and "7 is no input" in bad.refusal.words
    gone = _send(rig, Command("face_inputs", "shape.3", {"table": [1]}))
    assert not gone.ok and gone.refusal.code == "no-node"
    assert gone.refusal.words == graphview.FACES_NO_SUCH.format(shape="shape.3")
    edit = graphview.Edit(graph=rig.loaded_patch.graph)
    assert graphview.set_face_inputs(edit, "scene", [1]) == "no scene in this patch"
    assert isinstance(Command.from_json({"verb": "face_inputs", "id": "shape.1", "table": "12"}),
                      surface.Refusal)
    assert rig.loaded_patch.graph.doc == before


def test_a_second_scene_through_a_delay_reaches_its_faces_a_frame_later(ctx):
    pairs = (("shape.1", "scene.geometry"), ("scene", "output.all.image"),
             ("shape.1", "scene.2.geometry"), ("camera.2", "scene.2.camera"),
             ("scene.2", "delay.1.image"), ("delay.1", "shape.1.faces2"))
    nodes = [{"kind": "delay"}, {"kind": "camera", "instance": 2},
             {"kind": "shape", "face_inputs": [2]}]
    r = wired_renderer(ctx, None, pairs, nodes)
    first = _draw(ctx, r, _faces())[0]
    assert r.face_error == "", r.face_error
    # the delay's first frame holds nothing: every face draws the pattern
    plain = _draw(ctx, wired_renderer(ctx, None, pairs[:2]), _faces())[0]
    assert np.array_equal(first, plain)
    # from the next frame the faces show what scene.2 drew the frame before
    later = _draw(ctx, r, _faces(), frames=2)[0]
    assert r.face_error == "", r.face_error
    plain_later = _draw(ctx, wired_renderer(ctx, None, pairs[:2]), _faces(), frames=2)[0]
    assert not np.array_equal(later, plain_later)


def test_the_read_says_a_shapes_table_and_its_wired_inputs(rig):
    assert rig.api.face_inputs(rig.panel, "shape.1") == {"table": [], "wired": []}
    for cmd in (Command("wire", "shape.1.faces3", {"from": "channel.a"}),
                Command("face_inputs", "shape.1", {"table": [3, 0]})):
        got = _send(rig, cmd)
        assert got.ok, got.refusal
    assert rig.api.face_inputs(rig.panel, "shape.1") == {"table": [3, 0], "wired": [3]}
    assert rig.api.face_inputs(rig.panel, "shape.4") is None
    assert rig.api.shape(rig.panel, 3)["faces"] == 24      # the tesseract's square faces
