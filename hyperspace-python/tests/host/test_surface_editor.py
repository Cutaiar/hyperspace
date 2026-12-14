"""A display's surface edited from its row with the mouse and keys: a corner dragged and
nudged, a mask drawn point by point and closed, the slice list, split, welded corners, solo
and the source canvas, the test card and the handles reaching the projector's window while
the editor is open, and every window presented through its own display's surface. The
editor's sliders (feathers, the split count, a warp's cols and rows) are the panel's raw
sliders, on the kit and without it: a drag writes, ⇧ moves a tenth as far, the hand is
reported."""

from __future__ import annotations

import sys
from dataclasses import replace

import pytest
from imgui_bundle import imgui
from panel._1 import drag
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import app, surfaces, ui, ui_kit, ui_surface, undo
from hyperspace.deck import NoRows
from hyperspace.displays import CONTROL, DisplayList, Running, row
from hyperspace.outputs import MARK_SELECTED, Handoff
from hyperspace.params import Registry
from hyperspace.placement import Screen
from hyperspace.surface import Reply
from hyperspace.surface.refusal import BUSY, Refusal
from hyperspace.surfacelist import Kept, SurfaceList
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
        r.panel.go_page(PAGE_KEYS.index("output"))
        d.run(d.wait(3))
        r.d = d
        yield r


def _open(r) -> tuple[float, float, float, float]:
    d = r.d
    d.run(d.click("display.1.surface"), d.park(), d.wait(2))
    assert r.surfaces.editing is not None and r.surfaces.editing.tag == "TV"
    d.run(d.reveal("surface.1.canvas"), d.wait(1))
    return ui_surface.window_rect(d.rect("surface.1.canvas"))


def _ed(r) -> ui_surface.Editor:
    """The panel's own editor state on "TV": the selection, the mode, the drag."""
    return ui_surface.editor(r.panel, "TV")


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


def test_a_dragged_corner_is_one_step_on_the_meta_stack_and_its_undo_drops_the_selection(ed):
    meta = undo.Undo(Registry(), NoRows())
    meta.holds(Kept(ed.surfaces))
    undo.install_meta(meta)
    try:
        x0, y0, x1, y1 = _open(ed)
        w, h = x1 - x0, y1 - y0
        before = ed.surfaces.get("TV")
        _drag(ed.d, (x0 + 1, y0 + 1), (x0 + 0.1 * w, y0 + 0.2 * h))
        assert ed.surfaces.get("TV") != before and _ed(ed).picked == ("dst", 0, 0)
        assert [s.label for s in meta.stack] == ["panel: move a corner on the wall"]
        assert meta.undo() and ed.surfaces.get("TV") == before
        ed.d.run(ed.d.wait(1))
        assert _ed(ed).picked == (), "a row the editor did not choose drops its selection"
    finally:
        undo.install_meta(None)
        undo.by_hand(False)


def test_a_choice_that_lands_frames_later_keeps_the_selection_and_another_row_drops_it():
    e = ui_surface.Editor("TV")
    a, b, c, other = (Surface(slices=(Slice(name=n),)) for n in "abcd")
    ui_surface._follow(e, a)
    e.picked = ("dst", 0, 0)
    ui_surface._choose(e, b, "one")
    ui_surface._choose(e, c, "two")
    ui_surface._follow(e, a)                         # neither has landed yet
    assert ui_surface._now(e) == c and e.picked == ("dst", 0, 0)
    ui_surface._follow(e, b)
    assert e.chosen == [c] and e.picked == ("dst", 0, 0)
    ui_surface._follow(e, c)
    assert e.chosen == [] and e.picked == ("dst", 0, 0)
    ui_surface._follow(e, other)
    assert e.picked == ()


def test_a_refused_write_is_no_longer_awaited_and_the_projectors_view_goes_again():
    e = ui_surface.Editor("TV")
    ui_surface._follow(e, Surface())
    b = Surface(on=False)
    ui_surface._choose(e, b, "off")
    e.shown = {"testcard": True}
    ui_surface._refused(e, b)(Reply(False, Refusal(BUSY, "busy")))
    assert e.chosen == [] and e.shown == {} and ui_surface._now(e) == Surface()
    e.shown = {"testcard": True}
    ui_surface._refused(e)(Reply(True, results=[{"superseded": True}]))
    assert e.shown == {}


def test_an_arrow_moves_the_selected_corner_one_projector_pixel_and_shift_ten(ed):
    _, _, x1, y1 = _open(ed)
    d = ed.d
    d.run(d.click((x1 - 1, y1 - 1)), d.park(), d.wait(1))
    assert _ed(ed).picked == ("dst", 0, 2)
    d.run(d.key(imgui.Key.left_arrow), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].dst[2][0] == pytest.approx(1 - 1 / 1920)
    d.run(d.key(imgui.Key.up_arrow, imgui.Key.mod_shift), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].dst[2][1] == pytest.approx(1 - 10 / 1080)
    assert imgui.get_io().want_capture_keyboard, "the loop's arrows stand aside meanwhile"
    d.run(d.key(imgui.Key.escape), d.wait(2))
    assert _ed(ed).picked == ()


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
    assert len(_ed(ed).adding) == 3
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
    assert _ed(ed).picked == ()
    d.run(d.click((x0 + tl[0] * w, y0 + tl[1] * h)), d.park(), d.wait(1))
    assert _ed(ed).picked == ("dst", 0, 0)


def test_leaving_the_section_closes_the_editor_and_its_test_card(ed):
    _open(ed)
    d = ed.d
    d.run(d.click("surface.1.card"), d.park(), d.wait(1))
    ed.surfaces.look()                                   # the loop's, each frame
    d.run(d.wait(1))
    assert ed.surfaces.shown("TV")[1] is True
    ed.panel.go_page(PAGE_KEYS.index("seq"))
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
    if n != _ed(ed).split:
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
    assert set(_ed(ed).welded) == {(0, 1), (1, 0)}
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
    assert len(s.slices) == 2 and _ed(ed).slice == 1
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
    assert _ed(ed).slice == 1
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


def _hold(key: imgui.Key, mod: imgui.Key, down: bool):
    io = imgui.get_io()
    io.add_key_event(key, down)
    io.add_key_event(mod, down)
    yield


def _warp(ed, cols: int = 3, rows: int = 3) -> tuple[float, float, float, float]:
    """The editor open in warp mode on a slice with a cols × rows grid; the wall's window
    rect."""
    _open(ed)
    d = ed.d
    d.run(d.click("surface.1.warp"), d.park(), d.wait(1))
    assert _ed(ed).mode == "warp"
    for axis, n in (("cols", cols), ("rows", rows)):
        if n != 3:
            d.run(d.reveal(f"surface.1.{axis}"), d.enter(f"surface.1.{axis}", n), d.park(), d.wait(1))
    d.run(d.click("surface.1.grid"), d.park(), d.wait(1))
    g = ed.surfaces.get("TV").slices[0].grid
    assert (g.cols, g.rows) == (cols, rows) and not any(any(o) for o in g.offsets)
    return _wall(ed)


def _point(r, sl, i) -> tuple[float, float]:
    x0, y0, x1, y1 = r
    p = surfaces.control_points(sl)[i]
    return x0 + p[0] * (x1 - x0), y0 + p[1] * (y1 - y0)


def test_warp_gives_the_slice_a_grid_that_bends_nothing_and_clear_takes_it_away(ed):
    _warp(ed, 5, 3)
    s = ed.surfaces.get("TV")
    assert s.words() == "pinned · warped"
    marks = ed.surfaces.shown("TV")[2]
    assert len(marks) == 6 * 4                                     # every control point
    d = ed.d
    d.run(d.click("surface.1.card"), d.park(), d.wait(1))
    assert ed.surfaces.card("TV")[:2] == (5.0, 3.0)                # the card's lines follow
    assert ed.surfaces.card("Built-in") == ()
    d.run(d.click("surface.1.unwarp"), d.park(), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].grid is None and ed.surfaces.card("TV") == ()


def test_shift_click_takes_several_points_and_a_drag_moves_them_together(ed):
    r = _warp(ed)
    w, h = r[2] - r[0], r[3] - r[1]
    d = ed.d
    sl = ed.surfaces.get("TV").slices[0]
    a, b = _point(r, sl, 5), _point(r, sl, 6)
    d.run(d.click(a), d.wait(1), _hold(imgui.Key.left_shift, imgui.Key.mod_shift, True),
          d.click(b), _hold(imgui.Key.left_shift, imgui.Key.mod_shift, False), d.wait(1))
    assert _ed(ed).points == (5, 6)
    _drag(d, a, (a[0] + 0.05 * w, a[1] + 0.1 * h))
    after = surfaces.control_points(ed.surfaces.get("TV").slices[0])
    before = surfaces.control_points(sl)
    for i in (5, 6):
        assert after[i] == pytest.approx((before[i][0] + 0.05, before[i][1] + 0.1), abs=2 / w)
    assert all(after[i] == pytest.approx(before[i]) for i in range(16) if i not in (5, 6))
    assert ed.surfaces.editing.draft is None
    assert {k for *_, k in ed.surfaces.shown("TV")[2]} == {MARK_SELECTED, ui_surface.MARK_POINT}


def test_a_click_on_a_grid_line_takes_its_row_or_column_and_arrows_nudge_it(ed):
    r = _warp(ed)
    d = ed.d
    sl = ed.surfaces.get("TV").slices[0]
    a, b = _point(r, sl, 4), _point(r, sl, 5)                    # row 1, between columns 0 and 1
    d.run(d.click(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)), d.wait(1))
    assert _ed(ed).points == (4, 5, 6, 7)
    d.run(d.key(imgui.Key.down_arrow), d.wait(1))
    pts = surfaces.control_points(ed.surfaces.get("TV").slices[0])
    assert [p[1] for p in pts[4:8]] == pytest.approx([1 / 3 + 1 / 1080] * 4)
    d.run(d.key(imgui.Key.right_arrow, imgui.Key.mod_shift), d.wait(1))
    pts = surfaces.control_points(ed.surfaces.get("TV").slices[0])
    assert pts[4][0] == pytest.approx(10 / 1920)
    assert imgui.get_io().want_capture_keyboard
    top, below = _point(r, sl, 1), _point(r, sl, 5)            # column 1, rows 0 and 1
    d.run(d.click((top[0], (top[1] + below[1]) / 2)), d.wait(1))
    assert _ed(ed).points == (1, 5, 9, 13)


def test_a_box_dragged_across_the_wall_takes_the_points_in_it(ed):
    r = _warp(ed)
    w, h = r[2] - r[0], r[3] - r[1]
    d = ed.d
    _drag(d, (r[0] + 0.2 * w, r[1] + 0.2 * h), (r[0] + 0.9 * w, r[1] + 0.9 * h))
    assert _ed(ed).points == (5, 6, 9, 10)
    assert ed.surfaces.get("TV").slices[0].grid.offsets == ((0.0, 0.0),) * 16


def test_cmd_drag_spreads_the_selection_about_its_centre(ed):
    r = _warp(ed)
    w = r[2] - r[0]
    d = ed.d
    _drag(d, (r[0] + 0.2 * w, r[1] + 0.2 * (r[3] - r[1])), (r[0] + 0.9 * w, r[1] + 0.9 * (r[3] - r[1])))
    sl = ed.surfaces.get("TV").slices[0]
    a = _point(r, sl, 10)                                        # (2/3, 2/3), the centre (1/2, 1/2)
    far = (r[0] + (0.5 + 2 * (2 / 3 - 0.5)) * w, r[1] + (0.5 + 2 * (2 / 3 - 0.5)) * (r[3] - r[1]))
    d.run(_hold(imgui.Key.left_super, d.ctrl, True), d.move(a), d.press(True),
          d.move(((a[0] + far[0]) / 2, (a[1] + far[1]) / 2)), d.move(far, frames=2),
          d.press(False), _hold(imgui.Key.left_super, d.ctrl, False), d.wait(2))
    pts = surfaces.control_points(ed.surfaces.get("TV").slices[0])
    assert pts[5] == pytest.approx((1 / 6, 1 / 6), abs=3 / w)      # twice as far from the centre
    assert pts[10] == pytest.approx((5 / 6, 5 / 6), abs=3 / w)


def test_a_new_size_resamples_the_bend(ed):
    r = _warp(ed)
    w, h = r[2] - r[0], r[3] - r[1]
    d = ed.d
    sl = ed.surfaces.get("TV").slices[0]
    a = _point(r, sl, 5)
    d.run(d.click(a), d.wait(1))
    _drag(d, a, (a[0], a[1] + 0.1 * h))
    bent = ed.surfaces.get("TV").slices[0]
    d.run(d.reveal("surface.1.cols"), d.enter("surface.1.cols", 6), d.park(), d.wait(1))
    d.run(d.reveal("surface.1.rows"), d.enter("surface.1.rows", 6), d.park(), d.wait(1))
    finer = ed.surfaces.get("TV").slices[0]
    assert (finer.grid.cols, finer.grid.rows, finer.grid.curve) == (6, 6, "spline")
    assert surfaces.control_points(finer)[finer.grid.index(2, 2)] == pytest.approx(
        surfaces.control_points(bent)[5], abs=1e-9)                # 3 × 3's points are on 6 × 6
    u = [i / 20 for i in range(21)]
    assert abs(surfaces.lattice(finer, u, u) - surfaces.lattice(bent, u, u)).max() < 2 / w
    d.run(d.click("surface.1.linear"), d.park(), d.wait(1))
    assert ed.surfaces.get("TV").slices[0].grid.curve == "linear"


def test_the_test_card_draws_the_warp_grid(ctx):
    """The card's lines are the warp grid's, cols × rows across the slice's part of the
    picture, not its tenths."""
    import numpy as np

    from hyperspace.outputs import Presenter
    pres = Presenter(ctx)
    try:
        out = ctx.framebuffer(color_attachments=[ctx.texture((200, 100), 4)])
        grid = surfaces.card_grid(surfaces.warped(Slice(), 4, 2))
        pres.present(Handoff(None, (200, 100), (0, 0, 200, 100), testcard=True, card_grid=grid),
                     (200, 100), target=out)
        img = np.frombuffer(out.read(components=4), np.uint8).reshape(100, 200, 4)[::-1]
        row = img[30, :, 0]                       # clear of the middle's cross and circle
        assert row[50] > 150 and row[150] > 150     # a quarter across: the 4 × 2 grid's lines
        assert row[40] < 50 and row[160] < 50       # a fifth: the tenths' lines, not drawn
        col = img[:, 30, 0]
        assert col[50] > 150 and col[20] < 50
    finally:
        pres.release()


def test_on_a_fine_grid_a_click_takes_the_point_under_it_and_a_line_between_points(ed):
    r = _warp(ed, 16, 16)
    d = ed.d
    sl = ed.surfaces.get("TV").slices[0]
    g = sl.grid
    mid = g.index(8, 8)
    d.run(d.click(_point(r, sl, mid)), d.wait(1))
    assert _ed(ed).points == (mid,)
    a, b = _point(r, sl, g.index(3, 8)), _point(r, sl, g.index(4, 8))
    d.run(d.click(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)), d.wait(1))
    assert _ed(ed).points == tuple(g.index(i, 8) for i in range(17))


def test_a_long_slice_name_leaves_the_warp_sizes_inside_the_pane(ed):
    _warp(ed)
    s = ed.surfaces.get("TV")
    ed.surfaces.set("TV", surfaces.with_slice(s, 0, Slice(name="w" * surfaces.MAX_NAME,
                                                          grid=s.slices[0].grid)))
    d = ed.d
    d.run(d.wait(2))
    right = d.rect("surface.1.canvas")[2]
    for axis in ("cols", "rows"):
        d.run(d.reveal(f"surface.1.{axis}"), d.wait(1))
        assert d.rect(f"surface.1.{axis}")[2] <= right + 1


def test_a_crowded_row_leaves_the_other_handles_their_whole_reach(ed):
    r = _warp(ed)
    d = ed.d
    s = ed.surfaces.get("TV")
    sl = s.slices[0]
    top = {i: (p[0], 0.32) for i, p in enumerate(surfaces.control_points(sl)[:4])}
    ed.surfaces.set("TV", surfaces.with_slice(s, 0, surfaces.with_points(sl, top)))
    d.run(d.wait(2))
    sl = ed.surfaces.get("TV").slices[0]
    x, y = _point(r, sl, 9)                                      # row 2, far from the crowd
    d.run(d.click((x + 3, y)), d.wait(1))
    assert _ed(ed).points == (9,)


def test_the_editor_shows_why_and_no_controls_while_no_file_could_keep_an_edit(ed):
    old = '{"schema": "surfaces/2", "displays": {}}'
    ed.surfaces._copy_refused = f"surfaces.last.json: surfaces/2 is an older schema: {old}"
    ed.surfaces._shared_ok = False
    d = ed.d
    d.run(d.click("display.1.surface"), d.park(), d.wait(2))
    assert ed.surfaces.editing is not None
    assert not {"surface.1.canvas", "surface.1.on"} & set(d.rects)
    assert ed.surfaces.editing.draft is None and ed.surfaces.editing.marks == ()


# ---- the sliders ----


@pytest.fixture(params=["kit", "stock"])
def either(request, monkeypatch):
    """`ed`, on the kit or with ``HYPERSPACE_KIT=0``."""
    if request.param == "stock":
        monkeypatch.setenv(ui_kit.ENV, "0")
    else:
        monkeypatch.delenv(ui_kit.ENV, raising=False)
    r = request.getfixturevalue("ed")
    assert ui_kit.ready() is (request.param == "kit")
    return r


def _slice_feather(r):
    s = r.surfaces.get("TV")
    return (lambda: r.surfaces.get("TV").slices[0].feather,
            lambda: r.surfaces.set("TV", surfaces.with_slice(s, 0, replace(s.slices[0], feather=50.0))))


def _split_count(r):
    e = _ed(r)
    return lambda: e.split, lambda: setattr(e, "split", 2)


def _mask_feather(r):
    s = r.surfaces.get("TV")
    m = Mask(((0.1, 0.1), (0.9, 0.1), (0.5, 0.9)), feather=50.0)
    r.surfaces.set("TV", replace(s, masks=(m,)))
    r.d.run(r.d.click("surface.1.masks"), r.d.park(), r.d.wait(1))
    return (lambda: r.surfaces.get("TV").masks[0].feather,
            lambda: r.surfaces.set("TV", replace(r.surfaces.get("TV"), masks=(m,))))


def _cells(r):
    r.d.run(r.d.click("surface.1.warp"), r.d.park(), r.d.wait(1))
    e = _ed(r)
    return lambda: e.cells[0], lambda: setattr(e, "cells", (1, 3))


def _grid_rows(r):
    r.d.run(r.d.click("surface.1.warp"), r.d.park(), r.d.wait(1))
    s = r.surfaces.get("TV")
    warped = surfaces.with_slice(s, 0, surfaces.warped(s.slices[0], 3, 1))
    return (lambda: r.surfaces.get("TV").slices[0].grid.rows,
            lambda: r.surfaces.set("TV", warped))


# the control's id, what sets its value up and reads it, a plain drag's px that stays in range
SLIDERS = {
    "slice feather": ("surface.1.feather", _slice_feather, 20.0),
    "split": ("surface.1.split", _split_count, 6.0),
    "mask feather": ("surface.1.mask.0.feather", _mask_feather, 20.0),
    "cols": ("surface.1.cols", _cells, 10.0),
    "grid rows": ("surface.1.rows", _grid_rows, 10.0),
}


def _plain(d, key, read, reset, dx) -> float:
    """The value after a plain drag of `dx` px from the control's centre, from `reset`."""
    reset()
    d.run(d.wait(2), d.reveal(key), drag(d, key, dx), d.wait(1))
    return read()


def _fine(d, key, read, reset, dx) -> float:
    """How far a ⇧ drag of `dx` px moves the value, from `reset`."""
    reset()
    d.run(d.wait(2), d.reveal(key))
    before = read()
    d.run(drag(d, key, dx, held=True), d.wait(1))
    return read() - before


@pytest.mark.parametrize("case", SLIDERS)
def test_a_slider_drag_writes_and_a_shift_drag_goes_a_tenth_as_far(case, either):
    """A plain drag's further `dx` px (past the press's jump) moves the value as far as a ⇧
    drag ten times as long: a feather to a tenth of its own move, a count to the step."""
    key, setup, dx = SLIDERS[case]
    _open(either)
    read, reset = setup(either)
    d = either.d
    plain = _plain(d, key, read, reset, 2 * dx) - _plain(d, key, read, reset, dx)
    fine = _fine(d, key, read, reset, dx / ui.FINE)
    assert plain >= 1
    assert fine == pytest.approx(plain, abs=max(1.0, 0.1 * plain))
    short = _fine(d, key, read, reset, dx)
    assert 0 <= short <= max(1.0, 0.15 * plain)


@pytest.mark.parametrize("case", ["slice feather", "mask feather", "grid rows"])
def test_a_slider_let_go_chooses_the_surface_and_reaches_the_file(case, either):
    key, setup, dx = SLIDERS[case]
    _open(either)
    read, reset = setup(either)
    d = either.d
    reset()
    d.run(d.wait(2), d.reveal(key))
    before = read()
    d.run(drag(d, key, 3 * dx), d.wait(1))
    after = read()
    assert after != before and either.surfaces.editing.draft is None
    either.surfaces.sync()
    fresh = SurfaceList(either.surfaces.root).get("TV")
    assert fresh == either.surfaces.get("TV")


# the sliders that set the editor's own count, which reaches a surface only by a chip
EDITOR_COUNTS = ("split", "cols")


@pytest.mark.parametrize("case", SLIDERS)
def test_a_slider_drag_reports_the_hand_to_undo(case, either, monkeypatch):
    """The frame's start reports the held mouse (`ui_pane.left`); a slider that writes the
    surface is reported again where the engine lands its write (`Surface.land`)."""
    key, setup, dx = SLIDERS[case]
    _open(either)
    read, reset = setup(either)
    reset()
    d = either.d
    d.run(d.wait(2), d.reveal(key))
    said: list[str] = []
    real = undo.by_hand

    def noted(on: bool) -> None:
        if on:
            said.append(sys._getframe(1).f_code.co_name)
        real(on)

    monkeypatch.setattr(undo, "by_hand", noted)
    before = read()
    d.run(drag(d, key, 3 * dx))
    assert read() != before
    assert "left" in said
    assert ("land" in said) == (case not in EDITOR_COUNTS)
