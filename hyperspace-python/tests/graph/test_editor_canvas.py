"""The canvas draws the whole graph and its head fits the page: the pad's
details, the far threshold, the fit box, the head's chips and notes, and the
head's two menus."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.save_live import _graph
from support.ui_shell import build_rig, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devices, graphview, ui, ui_graph, ui_nav, ui_pad
from hyperspace.pads import layout


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def test_sketches_another_sketch_class_made_are_dropped_not_read():
    # the canvas keeps a node's size and pin places on the panel, which outlives a
    # reload of ui_graph; a sketch from before one has the fields that Sketch had then
    st = {"sketches": {"render:acid.1": ui_graph.Sketch(key=())}}
    ui_graph.own_sketches(st)
    assert "render:acid.1" in st["sketches"]      # this module's own: kept
    ui_graph.own_sketches(st)
    assert "render:acid.1" in st["sketches"]      # and kept again, frame after frame

    @dataclasses.dataclass
    class Sketch:                               # what a reload leaves behind: no `head`
        key: tuple

    st["sketches"]["render:acid.1"] = Sketch(key=())
    st["sketch_kind"] = Sketch
    ui_graph.own_sketches(st)
    assert st["sketches"] == {}


def test_the_pad_nodes_details_draw_the_pad(rig, monkeypatch):
    panel = rig.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    pad, other = SimpleNamespace(on=False), SimpleNamespace(on=False)
    panel.pad = pad
    drew, real = [], ui_pad.inline
    monkeypatch.setattr(ui_pad, "inline", lambda p: (drew.append(1), real(p)))
    picked, combo = [], panel._combo
    monkeypatch.setattr(panel, "_combo",
                        lambda pid, *a, **k: (picked.append(pid), combo(pid, *a, **k))[1])
    nav_combo = ui_nav.combo
    monkeypatch.setattr(ui_nav, "combo",
                        lambda p, nid, *a, **k: (picked.append(nid), nav_combo(p, nid, *a, **k))[1])
    said, disabled = [], imgui.text_disabled
    monkeypatch.setattr(imgui, "text_disabled", lambda s: (said.append(s), disabled(s))[1])
    port = graphview.VPort("pad:S", "A", "out", patched=True)
    nodes = (("edge", SimpleNamespace(kind="gamepad", io=pad), [1]),
             ("pad", SimpleNamespace(kind="gamepad", io=pad), [1]),
             ("xbox", SimpleNamespace(kind="gamepad", io=other), []),
             ("off", SimpleNamespace(kind="gamepad", io=None), []),
             ("apc40", SimpleNamespace(kind="midi", io=pad), []))
    for role, dev, want in nodes:
        drew.clear()
        picked.clear()
        said.clear()
        imgui.new_frame()
        imgui.begin("side")
        ui_graph._side(panel, st, st["view"],
                       ("node", graphview.VNode(f"device:{role}", "device", role, [port],
                                                ref=graphview.node_ref(dev, panel.pad))))
        imgui.end()
        imgui.end_frame()
        assert drew == want, role
        # the readout's drop-down, and under the picture the sticks' dials
        assert picked == (["ui.pad_view", "pad.dial.left", "pad.dial.right"] if want else []), role
        assert ("A: not live" in said) is (not want), role         # the port lines: not under it
    assert ui_pad.rect(panel, layout.LAYOUT[0]) is not None    # it really laid the pad out


def test_far_and_near_hold_between_their_thresholds_and_while_a_button_is_down():
    text = 20.0
    out, back = text / ui_graph.FAR_PX, text / ui_graph.NEAR_PX
    between = (out + back) / 2
    assert back < between < out
    assert not ui_graph.is_far(False, between, text) and ui_graph.is_far(True, between, text)
    assert ui_graph.is_far(False, out * 1.01, text) and not ui_graph.is_far(True, back * 0.99, text)
    assert not ui_graph.is_far(False, out * 2, text, held=True)     # a drag keeps its pin
    assert ui_graph.is_far(True, 1.0, text, held=True)


def _visible(box, canvas):
    """Where, on the screen from the canvas's left, the editor puts content
    when it fits `box` to `canvas` (the box's aspect is the canvas's)."""
    x0, y0, x1, y1 = box
    k = canvas[0] / (x1 - x0)
    assert k == pytest.approx(canvas[1] / (y1 - y0))
    return k, (lambda x, y: ((x - x0) * k, (y - y0) * k))


@pytest.mark.parametrize("content, canvas, pane, start, middle, inside, zoom", [
    ((0, 0, 2000, 400), (1500.0, 800.0), ("beside", 300.0), 10.0, (600, 400), (1200, 800), None),
    ((0, 0, 300, 900), (1500.0, 800.0), ("beside", 300.0), 10.0, (600, 400), (1200, 800), None),
    ((-50, 10, 950, 610), (1500.0, 800.0), ("beside", 300.0), 10.0, (600, 400), (1200, 800), None),
    ((0, 0, 400, 100), (1000.0, 900.0), ("below", 300.0), 10.0, (500, 300), (None, 600), None),
    ((0, 0, 50, 20), (1000.0, 900.0), ("beside", 200.0), 1.3, None, None, 1.3),
])
def test_fit_box_centres_the_content_beside_the_pane_or_under_the_band(
        content, canvas, pane, start, middle, inside, zoom):
    box = ui_graph.fit_box(content, canvas, pane, start)
    k, at = _visible(box, canvas)
    (a, b), (c, d) = at(content[0], content[1]), at(content[2], content[3])
    if middle is not None:
        assert (a + c) / 2 == pytest.approx(middle[0])    # the middle of what the pane leaves
        assert (b + d) / 2 == pytest.approx(middle[1])
    if inside is not None:
        right, bottom = inside
        assert c <= right + 1e-6 if right is not None else True
        assert d <= bottom + 1e-6
        if pane[0] == "beside":
            assert 0 <= a + 1e-6 and 0 <= b + 1e-6
    if zoom is not None:
        assert k == pytest.approx(zoom)                    # three nodes: not blown up


def test_fit_box_centres_the_content_between_the_rail_and_the_pane():
    content, canvas = (0, 0, 2000, 400), (1500.0, 800.0)
    box = ui_graph.fit_box(content, canvas, ("beside", 300.0), 10.0, left=200.0)
    _k, at = _visible(box, canvas)
    (a, b), (c, d) = at(content[0], content[1]), at(content[2], content[3])
    assert a == pytest.approx(200.0) and c == pytest.approx(1200.0)   # rail's edge to pane's
    assert (b + d) / 2 == pytest.approx(400.0)


def test_a_surface_slides_fast_first_never_past_its_end_and_bends_round_a_change_of_mind():
    st: dict = {}
    assert ui_graph._slide(st, "t", True, 1 / 60) == 1.0             # first seen: there
    shut = [ui_graph._slide(st, "t", False, 1 / 60) for _ in range(4)]
    assert 1.0 > shut[0] > shut[1] > shut[2] > shut[3] > 0.0
    assert shut[3] < 0.5                                             # most of the way in four frames
    back = [ui_graph._slide(st, "t", True, 1 / 60) for _ in range(3)]
    assert shut[3] < back[0] < back[1] < back[2]
    assert back[0] - shut[3] < back[1] - back[0]    # turned back: it spends its speed first
    rest = [ui_graph._slide(st, "t", True, 1 / 60) for _ in range(30)]
    assert max(rest) == 1.0 == rest[-1] and st["t_v"] == 0.0         # at rest, never past it


@pytest.mark.slow
@pytest.mark.parametrize("width", [1600, 1100, 820, 540, 480])
def test_the_head_and_the_status_lines_notes_stay_inside_the_page_and_move_no_node(
        tmp_path, monkeypatch, width):
    long_note = ("a refusal long enough that no status line of a narrow page could ever hold it "
                 "whole, to its last word, on a page of 1600 px or one of 540 px, however many "
                 "devices are missing from the patch: it is cut, and whole on its hover")
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(width, 900)
        frame(r.panel, "graph")
        frame(r.panel, "graph")
        st = ui_graph._state(r.panel)
        # a message moves no node: the canvas starts where it did
        y = r.panel.canvas_px[0][1]
        for key in ("note", "said"):
            st[key] = "cables: 2 cut"
            frame(r.panel, "graph")
            assert r.panel.canvas_px[0][1] == y, key
            st[key] = ""
        # a warning, short or long, is on the status line inside the page: cut where it must be
        imgui.get_io().display_size = imgui.ImVec2(width, 820)
        for note in ("no", long_note):
            seen: list[tuple[str, float, float]] = []
            real = imgui.text_colored

            def spy(col, text, _seen=seen, _real=real):
                _real(col, text)
                if text.startswith(("·  no", "·  a refusal")):
                    _seen.append((text, imgui.get_item_rect_min().x, imgui.get_item_rect_max().x))
            with monkeypatch.context() as m:
                m.setattr(ui.imgui, "text_colored", spy)
                st["note"] = note
                frame(r.panel, "graph")
            assert seen and all(0 <= a and b <= width for _t, a, b in seen), seen
            assert seen[-1][0] == f"·  {note}" or seen[-1][0].endswith("…")
        st["note"] = ""
        # with every mark lit, every head chip is inside the head, or its card is a bar
        monkeypatch.setattr(devices, "missing_chip", lambda ws: "2 devices missing")
        rects: dict[str, tuple[float, float, float]] = {}
        with monkeypatch.context() as m:
            for name in ("chip", "lit_chip"):
                real_chip = getattr(ui, name)

                def chip_spy(label, *a, _r=real_chip, **k):
                    hit = _r(label, *a, **k)
                    rects[label] = (imgui.get_item_rect_min().x, imgui.get_item_rect_max().x,
                                    imgui.internal.get_current_window().clip_rect.max.x)
                    return hit
                m.setattr(ui, name, chip_spy)
            frame(r.panel, "graph")
            for key, _ in ui_graph.CANVAS_TOGGLES:          # every word the chip can say
                st[key] = True
            frame(r.panel, "graph")
            rects.clear()
            frame(r.panel, "graph")
        head = {k: v for k, v in rects.items() if k.endswith(("##graph", "##graph.canvas"))}
        if "canvas" in st["head_bars"]:
            assert not head
        else:
            assert ui_graph.TIDY_CHIP in head
            said = [k.split("##")[0] for k in head if k.endswith("##graph.canvas")]
            full = ui_graph.canvas_words(st)
            assert said in ([full], [f"canvas: {len(ui_graph.CANVAS_TOGGLES)} on"])
            for k, (x0, x1, right) in head.items():
                assert 0 <= x0 and x1 <= right, (k, x0, x1, right)
        # the device missing is the status line's to say
        assert any("2 devices missing" in text for text, _tip, _click in r.panel._standing())


def test_the_canvas_menu_toggles_in_two_clicks(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        d = _graph(r, monkeypatch)
        d.run(d.wait(2))
        st = ui_graph._state(r.panel)
        top, was = d.rects["graph.canvas"], st["patch_only"]
        d.run(d.click("graph.canvas", frames=2), d.wait(2))
        assert d.rects["patch only##graph"][1] > top[3]          # under its chip
        d.run(d.click("patch only##graph", frames=2))
        assert st["patch_only"] is not was
        d.run(d.click(ui_graph.COST_LABEL, frames=2))            # still open
        assert st["cost"] is True
        d.run(d.key(imgui.Key.escape), d.wait(2))
        assert ui_graph.COST_LABEL not in d.rects
