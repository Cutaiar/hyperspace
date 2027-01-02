"""A node's pane draws a declared coordinate group as one XY pad or XYZ volume: the camera's target,
the shape's position and a point cloud's pan. Each knob and the square write the params as one undo
step, a y-down pair is dragged up to move up, and everything stays inside the pane."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.graph_edit import panel_edit
from support.ui_pane import WIDE, _focus_rig, _spills, _st
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import ui_fields, undo
from hyperspace.params import NODE_PADS, PAN_IDS
from panel._1 import shift

TALL = 2400
LAYOUTS = ["min", "default"]

CAMERA = ("render:camera.1", [f"camera.1.target.{a}" for a in "xyz"], "")
SHAPE = ("render:shape.1", list(PAN_IDS), "y")
CLOUD = ("render:cloud.1", ["cloud.1.position.x", "cloud.1.position.y"], "y")
ADDED = {"render:camera.1": "camera", "render:cloud.1": "cloud"}      # the rig's patch has neither
CASES = [pytest.param(CAMERA, id="camera target"), pytest.param(SHAPE, id="shape position"),
         pytest.param(CLOUD, id="cloud pan")]


def select(r, d, node: str) -> None:
    """Node `node` selected, its pane drawn."""
    if node in ADDED:
        assert panel_edit(r.panel).add_node(ADDED[node]) is None
    r.panel.select_graph_node(node)
    d.run(d.wait(6))
    if node == CAMERA[0]:                   # its target is folded away until asked for
        d.run(d.click("section.camera.1.aim"), d.park(), d.wait(6))


def tall_rig(r, monkeypatch, layout: str) -> Driver:
    """The pane at `layout` ("min": SIDE_MIN, "default": SIDE_W), the window tall enough for
    every row."""
    d = _focus_rig(r, monkeypatch, layout)
    imgui.get_io().display_size = imgui.ImVec2(WIDE[0], TALL)
    d.run(d.wait(2))
    return d


def drag(d, pids, tx: float, ty: float) -> None:
    """Press in the pad's square and drag to the fraction (`tx`, `ty`) of it, `ty` from its top."""
    x0, y0, x1, y1 = d.rect(f"pad.{pids[0]}")
    d.run(d.move(f"pad.{pids[0]}"), d.press(True),
          d.move((x0 + tx * (x1 - x0), y0 + ty * (y1 - y0)), 6), d.press(False), d.park())


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("case", CASES)
def test_each_group_is_one_pad_with_a_knob_per_axis_inside_the_pane(tmp_path, monkeypatch, case,
                                                                    layout):
    node, pids, _flip = case
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, layout)
        select(r, d, node)
        x0, y0, x1, y1 = d.rect(f"pad.{pids[0]}")
        assert abs((x1 - x0) - (y1 - y0)) < 1 and x1 - x0 >= 100
        for pid in pids:
            d.rect(pid)                                      # each axis keeps its own knob
        (px, py), (pw, ph) = _st(r)["details_rect"]
        assert px <= x0 and x1 <= px + pw and py <= y0 and y1 <= py + ph
        assert not _spills(d, _st(r))
        for pid in pids:
            x0, y0, x1, y1 = d.rect(pid)
            assert x1 <= px + pw + 1 and y1 <= py + ph


@pytest.mark.parametrize("case", CASES)
def test_the_square_writes_the_params_as_one_undo_step(tmp_path, monkeypatch, case):
    node, pids, flip = case
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, "default")
        select(r, d, node)
        ps = [r.reg[pid] for pid in pids]
        u = undo.Undo(r.reg, r.router.table)
        clock = [0.0]
        step = d.step

        def tick():
            step()
            clock[0] += 1 / 60
            u.tick(clock[0])

        d.step = tick
        d.run(d.wait(40))
        u.clear()
        before = [p.base for p in ps]
        drag(d, pids, 0.75, 0.25)                            # right of centre, above it
        d.run(d.wait(40))
        assert ps[0].base > before[0]
        assert (ps[1].base < before[1]) if flip else (ps[1].base > before[1])
        assert u.undo()
        assert [p.base for p in ps] == pytest.approx(before)
        assert not u.undo()                                  # one step, not one a frame


@pytest.mark.parametrize("case", CASES)
def test_dragging_up_the_pad_moves_up_on_screen_whatever_the_params_direction(tmp_path, monkeypatch,
                                                                              case):
    """The shape's position and the cloud's pan run y down, so a drag up lowers the param; the
    camera's target runs y up and a drag up raises it."""
    node, pids, flip = case
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, "default")
        select(r, d, node)
        y = r.reg[pids[1]]
        drag(d, pids, 0.5, 0.5)
        mid = y.base
        drag(d, pids, 0.5, 0.1)
        assert (y.base < mid) if flip else (y.base > mid)
        drag(d, pids, 0.5, 0.9)
        assert (y.base > mid) if flip else (y.base < mid)


@pytest.mark.parametrize("case", CASES)
def test_a_knob_turns_its_axis_alone_and_goes_home_on_a_double_click(tmp_path, monkeypatch, case):
    node, pids, _flip = case
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, "default")
        select(r, d, node)
        ps = [r.reg[pid] for pid in pids]
        before = [p.base for p in ps]
        d.run(d.turn(pids[1], 40), d.park())
        assert ps[1].base > before[1]                        # a knob raises the value it turns
        assert ps[0].base == before[0]
        d.run(d.click(pids[1]), d.click(pids[1]), d.park())
        assert ps[1].base == pytest.approx(before[1])


def test_the_node_pad_table_names_params_the_registry_holds(tmp_path):
    with build_rig(tmp_path) as r:
        assert panel_edit(r.panel).add_node("cloud") is None
        for kind, pads in NODE_PADS.items():
            assert pads
            for pad in pads:
                assert 2 <= len(pad.keys) <= 3 and set(pad.flip) <= set("xy")
                assert all(f"{kind}.1.{key}" in r.reg for key in pad.keys)


def test_a_pad_cell_is_as_tall_as_pad_h_for_the_width_it_gets(tmp_path):
    cell = ui_fields.pad_cell(["a", "b", "c"], "Label")
    half = ui_fields.pad_cell(["a", "b"], "Half")
    with build_rig(tmp_path) as r:
        frame(r.panel, "graph")
        for w in (240.0, 320.0, 640.0):
            out, total = ui_fields.rows(w, [[cell], [("x", 10.0)], [half, ("y", 10.0)]])
            _x, _y, cw, ch = out[cell[0]]
            assert cw == pytest.approx(w)
            assert ch == pytest.approx(ui_fields.pad_h(w, 3))
            _x, _y, hw, hh = out[half[0]]
            assert hw < w and hh == pytest.approx(ui_fields.pad_h(hw, 2))
            assert total >= ch + hh


@pytest.mark.parametrize("case", CASES)
def test_a_plain_drag_near_the_centre_cross_lands_each_axis_exactly_on_its_detent(tmp_path,
                                                                                 monkeypatch, case):
    """A pointer a pixel or two off the cross writes each axis's neutral value itself, not the
    nearest pixel's: a bipolar pan left a hair off zero would keep drifting."""
    node, pids, flip = case
    with build_rig(tmp_path) as r:
        d = tall_rig(r, monkeypatch, "default")
        select(r, d, node)
        ps = [r.reg[pid] for pid in pids[:2]]
        shapes = [ui_fields.marks_of(r.panel, pid) for pid in pids[:2]]
        if any(s.detent is None for s in shapes):
            pytest.skip("an axis without a detent")
        drag(d, pids, 0.8, 0.2)
        assert all(p.base != s.neutral for p, s in zip(ps, shapes))
        x0, y0, x1, _y1 = d.rect(f"pad.{pids[0]}")
        side = x1 - x0
        cx = x0 + side * (1 - shapes[0].detent if "x" in flip else shapes[0].detent) + 1.5
        cy = y0 + side * (shapes[1].detent if "y" in flip else 1 - shapes[1].detent) - 1.5
        d.run(d.move((cx, cy)), d.press(True), d.wait(2), d.press(False), d.park())
        assert [p.base for p in ps] == [s.neutral for s in shapes]
        drag(d, pids, 0.8, 0.2)
        d.run(d.move((cx, cy)), d.press(True), d.wait(2), shift(True), d.wait(2), d.press(False),
              shift(False), d.park())
        assert [p.base for p in ps] == [s.neutral for s in shapes]     # ⇧ held still moves nothing
