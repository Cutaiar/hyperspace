"""A display's surface edited from its row with the mouse and keys: a corner dragged and
nudged, a mask drawn point by point and closed, the test card and the handles reaching the
projector's window while the editor is open, and every window presented through its own
display's surface."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import app, ui_surface
from hyperspace.displays import CONTROL, DisplayList, Running, row
from hyperspace.outputs import MARK_SELECTED, Handoff
from hyperspace.placement import Screen
from hyperspace.surfacelist import SurfaceList
from hyperspace.surfaces import Mask, Slice, Surface
from hyperspace.ui import PAGE_KEYS

LAPTOP = Screen("Built-in", 0, 38, 1728, 1041, (0, 0))
TV = Screen("TV", 1728, 0, 1920, 1080, (1728, 0))


@pytest.fixture
def ed(tmp_path, monkeypatch):
    """The real panel, a display "TV" showing output 1 in a 1920 × 1080 window, and real
    stores in a scratch library."""
    root, home = tmp_path / "Drive", tmp_path / "home"
    root.mkdir()
    home.mkdir()
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 1400)
        store = DisplayList(root, home, seed={"Built-in": row(CONTROL), "TV": row("output.1")})
        store.sync()
        r.surfaces = SurfaceList(root, home)
        slots = r.panel.outputs
        slots[0].win, slots[0].display, slots[0].size = "w1", "TV", (1920, 1080)
        slots[0].output = r.panel.output
        for sl in slots[1:]:
            sl.win = None
        r.panel.displays = Running(store, lambda: [LAPTOP, TV], slots,
                                   {"Built-in": CONTROL, "TV": "output.1"}, surfaces=r.surfaces)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        r.reg["ui.page"].set(PAGE_KEYS.index("output"))
        d.run(d.wait(3))
        r.d = d
        yield r


def _open(r) -> tuple[float, float, float, float]:
    d = r.d
    d.run(d.click("display.1.surface"), d.park(), d.wait(2))
    assert r.surfaces.editing is not None and r.surfaces.editing.tag == "TV"
    d.run(d.reveal("surface.1.canvas"), d.wait(1))
    return ui_surface.window_rect(d.rect("surface.1.canvas"))


def _drag(d, a, b):
    d.run(d.move(a), d.press(True), d.move(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)),
          d.move(b, frames=2), d.press(False), d.wait(2))


def test_a_corner_dragged_lands_where_it_was_let_go_and_reaches_the_file(ed):
    x0, y0, x1, y1 = _open(ed)
    w, h = x1 - x0, y1 - y0
    _drag(ed.d, (x0 + 3, y0 + 2), (x0 + 0.1 * w + 3, y0 + 0.2 * h + 2))   # taken off its centre
    tl = ed.surfaces.get("TV").slices[0].dst[0]
    assert tl == pytest.approx((0.1, 0.2), abs=2 / w)
    assert ed.surfaces.editing.draft is None
    ed.surfaces.sync()
    assert SurfaceList(ed.surfaces.root).get("TV").pinned


def test_an_arrow_moves_the_selected_corner_one_projector_pixel_and_shift_ten(ed):
    _, _, x1, y1 = _open(ed)
    d = ed.d
    d.run(d.click((x1 - 1, y1 - 1)), d.park(), d.wait(1))
    assert ed.surfaces.editing.picked == ("corner", 2)
    d.run(d.key(imgui.Key.left_arrow), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].dst[2][0] == pytest.approx(1 - 1 / 1920)
    d.run(d.key(imgui.Key.up_arrow, imgui.Key.mod_shift), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].dst[2][1] == pytest.approx(1 - 10 / 1080)
    assert imgui.get_io().want_capture_keyboard, "the loop's arrows stand aside meanwhile"
    d.run(d.key(imgui.Key.escape), d.wait(2))
    assert ed.surfaces.editing.picked == ()


def test_a_mask_is_drawn_point_by_point_and_closed_on_its_first_point(ed):
    x0, y0, x1, y1 = _open(ed)
    w, h = x1 - x0, y1 - y0
    d = ed.d
    d.run(d.click("surface.1.masks"), d.park(), d.wait(1))
    d.run(d.click("surface.1.new"), d.park(), d.wait(2))
    x0, y0, x1, y1 = ui_surface.window_rect(d.rect("surface.1.canvas"))
    pts = [(0.2, 0.2), (0.8, 0.25), (0.5, 0.8)]
    for fx, fy in pts:
        d.run(d.click((x0 + fx * w, y0 + fy * h)), d.wait(1))
    assert len(ed.surfaces.editing.adding) == 3
    assert any(k == MARK_SELECTED for *_, k in ed.surfaces.editing.marks)
    d.run(d.click((x0 + 0.2 * w, y0 + 0.2 * h)), d.park(), d.wait(2))
    (m,) = ed.surfaces.get("TV").masks
    assert [p for p in m.points] == [pytest.approx(p, abs=2 / w) for p in pts]
    d.run(d.click("surface.1.mask.0.invert"), d.park(), d.wait(1))
    assert ed.surfaces.get("TV").masks[0].invert


def test_the_test_card_and_the_handles_reach_only_the_display_being_edited(ed):
    _open(ed)
    d = ed.d
    d.run(d.click("surface.1.card"), d.park(), d.wait(1))
    _, card, marks = ed.surfaces.shown("TV")
    assert card and len(marks) == 4
    assert ed.surfaces.shown("Built-in")[1:] == (False, ())
    d.run(d.click("surface.1.handles"), d.park(), d.wait(1))
    assert ed.surfaces.shown("TV")[2] == ()
    d.run(d.click("display.1.surface"), d.park(), d.wait(1))       # closed
    assert ed.surfaces.editing is None and ed.surfaces.shown("TV")[1:] == (False, ())


def test_a_window_is_presented_through_its_own_displays_surface(tmp_path):
    store = SurfaceList(tmp_path)
    pinned = Surface(slices=(Slice(dst=((0.1, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))),))
    store.set("TV", pinned)
    store.set("Other", Surface(on=False, masks=(Mask(((0, 0), (1, 0), (0, 1))),)))
    ho = Handoff(None, (4, 4), (0, 0, 4, 4))
    assert app._surfaced(ho, "TV", store).surface == pinned
    assert app._surfaced(ho, "Other", store) is ho                 # off: as it was
    assert app._surfaced(ho, "Nobody", store) is ho
    assert app._surfaced(ho, "TV", None) is ho


def test_the_mouse_on_output_one_goes_back_through_its_surface():
    left = Surface(slices=(Slice(dst=((0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0))),))
    assert app.surfaced(left, 25.0, 50.0, 100.0, 100.0) == pytest.approx((50.0, 50.0))
    assert app.surfaced(left, 75.0, 50.0, 100.0, 100.0) is None       # off the picture
    assert app.surfaced(None, 75.0, 50.0, 100.0, 100.0) == (75.0, 50.0)


def test_a_handle_dragged_past_the_window_can_be_picked_again(ed):
    x0, y0, x1, y1 = _open(ed)
    w, h = x1 - x0, y1 - y0
    cx0, cy0, _, _ = ed.d.rect("surface.1.canvas")
    _drag(ed.d, (x0 + 1, y0 + 1), (cx0 - 40, cy0 - 40))            # past the canvas, even
    tl = ed.surfaces.get("TV").slices[0].dst[0]
    assert tl == pytest.approx((-ui_surface.MARGIN, -ui_surface.MARGIN), abs=2 / w)
    d = ed.d
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert ed.surfaces.editing.picked == ()
    d.run(d.click((x0 + tl[0] * w, y0 + tl[1] * h)), d.park(), d.wait(1))
    assert ed.surfaces.editing.picked == ("corner", 0)


def test_leaving_the_section_closes_the_editor_and_its_test_card(ed):
    _open(ed)
    d = ed.d
    d.run(d.click("surface.1.card"), d.park(), d.wait(1))
    ed.surfaces.look()                                   # the loop's, each frame
    d.run(d.wait(1))
    assert ed.surfaces.shown("TV")[1] is True
    ed.reg["ui.page"].set(PAGE_KEYS.index("view"))
    d.run(d.wait(2))
    ed.surfaces.look()
    ed.surfaces.look()
    assert ed.surfaces.editing is None and ed.surfaces.shown("TV")[1:] == (False, ())
    assert ed.surfaces.get("TV").identity                # nothing chosen is lost
