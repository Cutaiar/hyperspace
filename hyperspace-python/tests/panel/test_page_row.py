"""A page's row (`ui_kit.row`): cells wrapped to the content's width, each drawn in its own
rect with the content region ending there, and imgui's flow advanced by the block."""

import pytest
from imgui_bundle import imgui
from support.ui_pane import WIDE, _st
from support.ui_shell import build_rig, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from ui_driver import Driver

from hyperspace import ui, ui_graph, ui_kit, ui_pane
from hyperspace.ui_kit import Cell


def _window(width: float, draw):
    """`draw()` in a window `width` wide; what it returns."""
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(width, 400))
    imgui.begin("##row")
    try:
        return draw()
    finally:
        imgui.end()
        imgui.end_frame()


def _rects(width: float, cells_of, **kw):
    """The row of `cells_of(note)` in a window `width` wide: ({name: the rect its draw was
    given}, the block, (the content's left, its right), the cursor's y after the row). A
    cell made with `note(name)` records its rect."""
    def draw():
        seen = {}

        def note(name):
            return lambda r: seen.__setitem__(name, r)

        left = imgui.get_cursor_screen_pos().x
        right = left + imgui.get_content_region_avail().x
        block = ui_kit.row(cells_of(note), **kw)
        return seen, block, (left, right), imgui.get_cursor_screen_pos().y

    return _window(width, draw)


@pytest.mark.usefixtures("shell_rig")
def test_cells_that_fit_share_one_line_in_order():
    seen, block, (left, _), _ = _rects(400, lambda n: [Cell(60, n("a")), Cell(80, n("b")),
                                                       Cell(40, n("c"))], gap=8)
    assert [seen[k][0] - left for k in "abc"] == [0, 68, 156]
    assert len({seen[k][1] for k in "abc"}) == 1
    assert block[3] == imgui.get_frame_height()


@pytest.mark.usefixtures("shell_rig")
def test_a_cell_that_does_not_fit_starts_the_next_line():
    seen, block, (left, right), _ = _rects(200, lambda n: [Cell(100, n("a")), Cell(100, n("b")),
                                                           Cell(40, n("c"))], gap=8, line_gap=4)
    fh = imgui.get_frame_height()
    assert seen["a"][1] == block[1]
    assert seen["b"][0] == left and seen["b"][1] == block[1] + fh + 4
    assert seen["c"][1] == seen["b"][1]
    assert block[3] == 2 * fh + 4
    assert all(r[0] + r[2] <= right for r in seen.values())


@pytest.mark.usefixtures("shell_rig")
def test_no_cell_is_given_more_than_the_content_whatever_it_asks():
    seen, _, (left, right), _ = _rects(160, lambda n: [Cell(900, n("wide")),
                                                       Cell(900, n("stiff"), least=700)])
    for r in seen.values():
        assert r[0] == left and r[0] + r[2] == pytest.approx(right, abs=1)


@pytest.mark.usefixtures("shell_rig")
def test_a_cell_gives_up_room_down_to_its_least_before_the_next_wraps():
    def cells(n):
        return [Cell(150, n("name"), least=40), Cell(100, n("tick"))]

    seen, _, (_, right), _ = _rects(240, cells, gap=8)
    assert seen["name"][1] == seen["tick"][1]
    assert 40 <= seen["name"][2] < 150 and seen["tick"][2] == 100
    assert seen["tick"][0] + seen["tick"][2] == pytest.approx(right, abs=1)
    seen, _, _, _ = _rects(140, cells, gap=8)
    assert seen["tick"][1] > seen["name"][1]


@pytest.mark.usefixtures("shell_rig")
def test_a_growing_cell_takes_what_its_line_leaves():
    seen, _, (_, right), _ = _rects(300, lambda n: [Cell(50, n("label")),
                                                    Cell(60, n("field"), grow=1.0),
                                                    Cell(70, n("chip"))], gap=8)
    assert seen["chip"][0] + seen["chip"][2] == pytest.approx(right, abs=1)
    assert seen["field"][0] + seen["field"][2] + 8 == pytest.approx(seen["chip"][0], abs=1)


@pytest.mark.usefixtures("shell_rig")
def test_the_flow_goes_on_under_the_block_and_an_empty_row_takes_no_room():
    def draw():
        y0 = imgui.get_cursor_screen_pos().y
        ui_kit.row([])
        y1 = imgui.get_cursor_screen_pos().y
        _, by, _, bh = ui_kit.row([Cell(500, lambda r: None), Cell(500, lambda r: None)],
                                  line_gap=4)
        return y0, y1, by, bh, imgui.get_cursor_screen_pos().y

    y0, y1, by, bh, y2 = _window(200, draw)
    assert y1 == y0 == by
    assert y2 == by + bh + imgui.get_style().item_spacing.y


@pytest.mark.usefixtures("shell_rig")
def test_a_draw_sees_the_content_end_at_its_rect_and_the_window_gets_it_back():
    def draw():
        avail = imgui.get_content_region_avail().x
        seen = {}

        def fill(r):
            seen["avail"] = imgui.get_content_region_avail().x
            seen["cursor"] = imgui.get_cursor_screen_pos().x
            imgui.set_next_item_width(-1)
            imgui.slider_float("##fill", 0.5, 0.0, 1.0)
            seen["item"] = imgui.get_item_rect_min().x, imgui.get_item_rect_max().x
            seen["rect"] = r

        ui_kit.row([Cell(60, lambda r: None), Cell(40, fill, grow=1.0), Cell(60, lambda r: None)])
        return seen, avail, imgui.get_content_region_avail().x

    seen, before, after = _window(320, draw)
    x, _, w, _ = seen["rect"]
    assert seen["cursor"] == x and seen["avail"] == w
    assert seen["item"][0] == x and seen["item"][1] == pytest.approx(x + w, abs=1)
    assert after == before


@pytest.mark.usefixtures("shell_rig")
def test_the_window_gets_its_content_back_when_a_draw_raises():
    def draw():
        avail = imgui.get_content_region_avail().x

        def boom(_r):
            raise RuntimeError("a cell's draw failed")

        with pytest.raises(RuntimeError):
            ui_kit.row([Cell(30, boom)])
        return avail, imgui.get_content_region_avail().x

    before, after = _window(320, draw)
    assert after == before


@pytest.mark.parametrize("kit", ("1", "0"))
@pytest.mark.parametrize("width", (240, 320))
def test_stock_widgets_as_cells_stay_inside_the_content(tmp_path, monkeypatch, kit, width):
    """A check, a chip, a button and cut text, each called as a page calls it, with the kit
    and without: none passes the content's right edge. On the kit a check too wide for the
    content is cut to it (stock imgui's checkbox draws its words whole)."""
    monkeypatch.setenv(ui_kit.ENV, kit)
    long = "a check whose words are far wider than any pane" if kit == "1" else "short"
    with build_rig(tmp_path) as r:
        def draw():
            right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
            ends = {}

            def cell(name, w, fn):
                def run(_rect):
                    fn()
                    ends[name] = imgui.get_item_rect_max().x
                return Cell(w, run)

            ui_kit.row([
                cell("check", ui.check_w("Overlay"), lambda: r.panel._check("output.overlay")),
                cell("chip", ui.chip_w("open on graph"), lambda: ui.chip("open on graph##row.chip")),
                cell("button", ui.button_w("Reset"), lambda: ui.button("Reset##row.button")),
                cell("long", ui.check_w(long), lambda: ui.checkbox(f"{long}##row.long", True)),
                ui.text_cell("words that are cut to the cell they are given, whole on hover"),
            ])
            return ends, right

        ends, right = _window(width, draw)
        assert set(ends) == {"check", "chip", "button", "long"}
        assert all(x <= right + 0.5 for x in ends.values()), (ends, right)
        # the window's content is no wider than the window: no sideways scroll
        win = next(w for w in imgui.get_current_context().windows if w.name == "##row")
        assert win.scroll_max.x == 0


# ---- OUTPUT, the page laid out with it ----

OUTPUT_IDS = ("output.1.picture", "output.1.hands", "through.1", "output.1.cut_through",
              "output.2.dim", "output.2.flip_x", "output.2.flip_y", "graph.output.1",
              "picture.output.1.image", "media.ndi.send1", "output.render", "output.overlay",
              "display.0.fullscreen", "display.0.flip_x")


@pytest.mark.parametrize("side", (ui_graph.SIDE_MIN, ui_graph.SIDE_W, 640))
def test_outputs_controls_keep_their_ids_and_stay_inside_the_pane(tmp_path, monkeypatch, side):
    with build_rig(tmp_path) as r:
        r.panel.output.allowed = True
        imgui.get_io().display_size = imgui.ImVec2(WIDE[0], 2400)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        _st(r)["side_w"] = side
        ui_pane.show(r.panel, "output")
        d.run(d.wait(4))
        (x, _), (w, _) = _st(r)["details_rect"]
        drawn = [k for k in OUTPUT_IDS if k in d.rects]
        assert drawn == [k for k in OUTPUT_IDS if k in d.rects or not k.startswith("display.")]
        for k in drawn:
            x0, _, x1, _ = d.rects[k]
            assert x <= x0 and x1 <= x + w + 1, (k, d.rects[k], side)


def test_in_the_narrowest_pane_a_windows_picture_keeps_its_words_and_its_chip_goes_under(
        tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(WIDE[0], 2400)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        ui_pane.show(r.panel, "output")
        rows = {}
        for side in (ui_graph.SIDE_MIN, ui_graph.SIDE_W):
            _st(r)["side_w"] = side
            d.run(d.wait(4))
            combo, chip = d.rects["picture.output.1.image"], d.rects["graph.output.1"]
            rows[side] = combo, chip
        combo, chip = rows[ui_graph.SIDE_W]
        assert chip[1] == combo[1] and chip[0] > combo[2]
        combo, chip = rows[ui_graph.SIDE_MIN]
        assert chip[1] > combo[1]
        assert combo[2] - combo[0] >= ui.PICTURE_ROOM
