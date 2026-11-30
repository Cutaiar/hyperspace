"""A display's surface edited from its row with the mouse and keys: a corner dragged and
nudged, a mask drawn point by point and closed, the slice list, split, welded corners, solo
and the source canvas, the test card and the handles reaching the projector's window while
the editor is open, and every window presented through its own display's surface."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import app, surfaces, ui_surface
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
    assert ed.surfaces.editing.picked == ("dst", 0, 2)
    d.run(d.key(imgui.Key.left_arrow), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].dst[2][0] == pytest.approx(1 - 1 / 1920)
    d.run(d.key(imgui.Key.up_arrow, imgui.Key.mod_shift), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].dst[2][1] == pytest.approx(1 - 10 / 1080)
    assert imgui.get_io().want_capture_keyboard, "the loop's arrows stand aside meanwhile"
    d.run(d.key(imgui.Key.escape), d.wait(2))
    assert ed.surfaces.editing.picked == ()


def test_a_mask_is_drawn_point_by_point_and_closed_on_its_first_point(ed):
    _open(ed)
    d = ed.d
    d.run(d.click("surface.1.masks"), d.park(), d.wait(1))
    d.run(d.click("surface.1.new"), d.park(), d.wait(2))
    x0, y0, x1, y1 = ui_surface.window_rect(d.rect("surface.1.canvas"))
    w, h = x1 - x0, y1 - y0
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
    assert ed.surfaces.editing.picked == ("dst", 0, 0)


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


def _hold_alt(down: bool):
    io = imgui.get_io()
    io.add_key_event(imgui.Key.left_alt, down)
    io.add_key_event(imgui.Key.mod_alt, down)
    yield


def _split(ed, n: int, across: bool = True):
    d = ed.d
    if n != ed.surfaces.editing.split:
        d.run(d.reveal("surface.1.split"), d.enter("surface.1.split", n), d.park(), d.wait(1))
    words = "across" if across else "down"
    d.run(d.reveal(f"surface.1.split.{words}"), d.click(f"surface.1.split.{words}"), d.park(),
          d.wait(2))


def _wall(ed) -> tuple[float, float, float, float]:
    ed.d.run(ed.d.reveal("surface.1.canvas"), ed.d.wait(1))
    return ui_surface.window_rect(ed.d.rect("surface.1.canvas"))


def test_split_makes_n_slices_side_by_side_or_stacked(ed):
    _open(ed)
    _split(ed, 3)
    got = ed.surfaces.get("TV").slices
    assert [s.name for s in got] == ["1 of 3", "2 of 3", "3 of 3"]
    assert [s.dst[0][0] for s in got] == pytest.approx([0, 1 / 3, 2 / 3])
    assert all(s.src == s.dst for s in got)
    _split(ed, 2, across=False)
    assert [s.dst[3][1] for s in ed.surfaces.get("TV").slices] == pytest.approx([0.5, 1.0])
    assert ed.surfaces.get("TV").words() == "2 slices"


def test_a_welded_corner_drags_and_nudges_both_slices_and_alt_pulls_it_apart(ed):
    _open(ed)
    _split(ed, 2)
    x0, y0, x1, y1 = _wall(ed)
    w, h = x1 - x0, y1 - y0
    d = ed.d
    _drag(d, (x0 + 0.5 * w, y0 + 1), (x0 + 0.6 * w, y0 + 0.1 * h + 1))      # the shared top
    a, b = ed.surfaces.get("TV").slices
    assert a.dst[1] == b.dst[0] == pytest.approx((0.6, 0.1), abs=2 / w)
    assert set(ed.surfaces.editing.welded) == {(0, 1), (1, 0)}
    d.run(d.key(imgui.Key.right_arrow), d.wait(1))
    a2, b2 = ed.surfaces.get("TV").slices
    assert a2.dst[1] == b2.dst[0] and a2.dst[1][0] == pytest.approx(a.dst[1][0] + 1 / 1920)
    held = a2.dst[1]
    at = (x0 + held[0] * w, y0 + held[1] * h)
    d.run(_hold_alt(True), d.move(at), d.press(True), d.move((at[0] + 10, at[1] + 20)),
          d.move((at[0] + 20, at[1] + 40), frames=2), d.press(False), _hold_alt(False), d.wait(2))
    a3, b3 = ed.surfaces.get("TV").slices
    moved, stayed = (a3, b3) if a3.dst[1] != held else (b3, a3)
    assert stayed.dst[1 if stayed is a3 else 0] == pytest.approx(held)
    assert moved.dst[1 if moved is a3 else 0] != pytest.approx(held, abs=1e-3)
    # dragged back near, it snaps onto the other again
    far = moved.dst[1 if moved is a3 else 0]
    _drag(d, (x0 + far[0] * w, y0 + far[1] * h), (x0 + held[0] * w + 4, y0 + held[1] * h + 3))
    a4, b4 = ed.surfaces.get("TV").slices
    assert a4.dst[1] == b4.dst[0] == pytest.approx(held)


def test_the_slice_list_adds_duplicates_renames_turns_off_reorders_and_deletes(ed):
    _open(ed)
    d = ed.d
    d.run(d.click("surface.1.add"), d.park(), d.wait(1))
    s = ed.surfaces.get("TV")
    assert len(s.slices) == 2 and ed.surfaces.editing.slice == 1
    d.run(d.click("surface.1.name"), d.key(imgui.Key.a, d.ctrl), d.type("top"),
          d.key(imgui.Key.enter), d.park(), d.wait(1))
    assert ed.surfaces.get("TV").slices[1].name == "top"
    d.run(d.click("surface.1.duplicate"), d.park(), d.wait(1))
    assert [sl.name for sl in ed.surfaces.get("TV").slices] == ["", "top", "top"]
    d.run(d.click("surface.1.slice.0.on"), d.park(), d.wait(1))
    assert not ed.surfaces.get("TV").slices[0].on
    d.run(d.click("surface.1.slice.0.down"), d.park(), d.wait(1))
    assert [sl.on for sl in ed.surfaces.get("TV").slices] == [True, False, True]
    d.run(d.click("surface.1.slice.1"), d.park(), d.wait(1))
    assert ed.surfaces.editing.slice == 1
    d.run(d.click("surface.1.delete"), d.park(), d.wait(1))
    assert [sl.on for sl in ed.surfaces.get("TV").slices] == [True, True]


def test_solo_shows_only_the_selected_slice_with_the_test_card(ed):
    _open(ed)
    _split(ed, 3)
    d = ed.d
    d.run(d.click("surface.1.slice.1"), d.park(), d.wait(1))
    d.run(d.click("surface.1.solo"), d.park(), d.wait(1))
    shown, card, marks = ed.surfaces.shown("TV")
    assert shown.slices == (ed.surfaces.get("TV").slices[1],) and card and len(marks) == 4
    assert len(ed.surfaces.get("TV").slices) == 3                # nothing chosen
    d.run(d.click("surface.1.solo"), d.park(), d.wait(1))
    assert len(ed.surfaces.shown("TV")[0].slices) == 3 and not ed.surfaces.shown("TV")[1]


def test_a_corner_on_the_source_canvas_chooses_the_slices_part_of_the_picture(ed):
    _open(ed)
    d = ed.d
    d.run(d.reveal("surface.1.source"), d.wait(1))
    x0, y0, x1, y1 = ui_surface.window_rect(d.rect("surface.1.source"))
    w, h = x1 - x0, y1 - y0
    _drag(d, (x0 + w - 1, y0 + h - 1), (x0 + 0.5 * w, y0 + 0.5 * h))
    (sl,) = ed.surfaces.get("TV").slices
    assert sl.src[2] == pytest.approx((0.5, 0.5), abs=2 / w) and sl.dst == surfaces.WHOLE
    _drag(d, (x0 + 0.5 * w, y0 + 0.5 * h), (x1 + 30, y1 + 30))         # held on the picture
    assert ed.surfaces.get("TV").slices[0].src[2] == (1.0, 1.0)


def test_a_corner_near_a_snap_that_would_fold_its_slice_lands_where_it_was_let_go(ed):
    _open(ed)
    _split(ed, 2)
    x0, y0, x1, y1 = _wall(ed)
    w, h = x1 - x0, y1 - y0
    to = (0.48, 0.02)                    # in reach of the right slice's (0.5, 0): that folds this one
    reach = ui_surface.ui.HANDLE_PICK * 1920 / w
    assert ((to[0] - 0.5) * 1920) ** 2 + (to[1] * 1080) ** 2 < reach ** 2
    _drag(ed.d, (x0 + 1, y0 + 1), (x0 + to[0] * w + 1, y0 + to[1] * h + 1))
    assert ed.surfaces.get("TV").slices[0].dst[0] == pytest.approx(to, abs=2 / w)


def test_a_feather_typed_past_its_range_is_kept_as_the_file_reads_it(ed):
    _open(ed)
    d = ed.d
    d.run(d.reveal("surface.1.feather"), d.enter("surface.1.feather", 250), d.park(), d.wait(2))
    shown = ed.surfaces.get("TV").slices[0].feather
    assert shown == surfaces.MAX_FEATHER
    ed.surfaces.sync()
    assert SurfaceList(ed.surfaces.root).get("TV").slices[0].feather == shown
