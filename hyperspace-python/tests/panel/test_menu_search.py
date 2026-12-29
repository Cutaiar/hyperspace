"""A menu that searches: typing filters every row under it to one ranked,
breadcrumbed list, Enter takes the top match, and the field's characters are
the field's — not the menu's typeahead, and not the canvas's keys."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from support.wire import heard
from ui_driver import Driver

from hyperspace import ui_client, ui_graph, ui_kit, ui_menu
from hyperspace.dkit import menu as M
from hyperspace.ui_menu import ITEM, NOTE, SUB


def _tree() -> ui_menu.Menu:
    """A menu two levels deep, with a row only the search sees."""
    m = ui_menu.Menu("t.menu")
    m.search("search rows")
    m.heading("add")
    with m.sub("modifier"):
        m.item("smooth", id="t.smooth")
        m.item("combine", id="t.combine")
    with m.sub("pictures"):
        m.item("switch", id="t.switch")
        with m.sub("effects"):
            m.item("acid", id="t.acid", search_only=True)
    m.item("smooth sailing", id="t.sailing")
    return m


# ---- the filter, which is pure ----


def test_a_query_flattens_every_row_to_breadcrumbs():
    m = _tree()
    rows = ui_menu.flat(m, "smooth")
    # the row the query NAMES first, a row it is only the start of next, and
    # a row out of a submenu carries the path it came from, dimmed before it
    assert [r.label for r in rows][:2] == ["smooth", "smooth sailing"]
    assert [r.prefix for r in rows][:2] == ["modifier › ", ""]
    assert {r.id for r in rows} >= {"t.sailing", "t.smooth"}
    # headings, notes and rules are the shape the search dissolved: gone
    assert all(r.kind == ITEM for r in rows)


def test_a_subsequence_and_a_path_both_match():
    m = _tree()
    assert ui_menu.flat(m, "swt")[0].id == "t.switch"           # a subsequence
    # a submenu's name reaches what is under it
    assert ui_menu.flat(m, "pictures")[0].id == "t.switch"
    assert ui_menu.flat(m, "zzz")[0].kind == NOTE               # nothing matched


def test_a_search_only_row_is_in_the_search_and_not_in_the_menu():
    m = _tree()
    acid = ui_menu.flat(m, "acid")[0]
    assert (acid.prefix, acid.label) == ("pictures › effects › ", "acid")
    # the menu itself shows neither the row nor the submenu it was alone in
    shown = ui_menu.shown(m.rows)
    assert [r.label for r in shown if r.kind == SUB] == ["modifier", "pictures"]
    pictures = next(r for r in shown if r.label == "pictures")
    assert [r.label for r in pictures.rows] == ["switch"]
    assert m.row("pictures", "effects") is not None             # still described


def test_the_graph_add_menu_searches_and_reaches_every_effect_file(tmp_path):
    with build_rig(tmp_path) as r:
        frame(r.panel)
        view = ui_graph.view_of(r.panel)

        def opened() -> ui_menu.Menu:
            m = ui_menu.Menu("t.add")
            ui_graph.picker(r.panel, view, (0.0, 0.0), m)
            return m
        m = heard(ui_client.of(r.panel), opened)     # the menu as it opens, once what it reads is in
        assert m.hint == ui_graph.ADD_SEARCH
        # the effect files are rows of the search alone: the menu offers the
        # tile picker where their submenu used to be
        files = [f"{row.prefix}{row.label}" for row in ui_menu.flat(m, "acid")]
        assert files and files[0].endswith("acid")
        assert "acid" not in [row.label for row in ui_menu.shown(m.rows)]
        top = ui_menu.flat(m, "smooth")[0]
        assert (top.prefix, top.label) == ("modifier › ", "smooth")


# ---- the field and its keys, on the kit's panel ----


@pytest.fixture()
def menu_rig(tmp_path, monkeypatch):
    """A searchable menu open in a host window, with the driver on it."""
    monkeypatch.delenv(ui_kit.ENV, raising=False)
    ran: list[str] = []
    with build_rig(tmp_path) as r:
        assert ui_kit.ready()
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(800, 600)

        extra: list[str] = []           # rows a test adds, to make it scroll

        def build(m: ui_menu.Menu) -> None:
            m.search("search rows")
            with m.sub("modifier"):
                for kind in ("smooth", "combine"):
                    m.item(kind, lambda kind=kind: ran.append(kind), id=f"t.{kind}")
            m.item("switch", lambda: ran.append("switch"), id="t.switch")
            for name in extra:
                m.item(name, lambda name=name: ran.append(name), id=f"t.{name}")
        opened: list[bool] = []

        def step() -> None:
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.begin("host")
            if not opened:
                imgui.open_popup("t.menu")
                opened.append(True)
            ui_graph._popup(r.panel, "t.menu", build, at=(100.0, 100.0))
            imgui.end()
            imgui.end_frame()
        d = Driver(step=step)
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        yield r, d, ran, opened, extra


def _rows(d: Driver) -> list[str]:
    """The menu's rows the last frame that drew any submitted. A frame that
    draws NO row leaves the last one that did as the latest (`Driver.rects`),
    so this says which rows are there and never that there are none."""
    return sorted(k for k in d.rects if k.startswith("t."))


def _query(panel) -> str:
    """What is in the menu's field, read off the kit's store rather than
    through `ui_kit.begin`, which wants a window to draw into."""
    return M.query(panel.__dict__[ui_kit.STATE]["ui"], "t.menu")


def test_typing_filters_the_rows_and_enter_takes_the_top_match(menu_rig):
    r, d, ran, _opened, _extra = menu_rig
    assert _rows(d) == ["t.switch"]                 # a sub's rows are not drawn
    d.run(d.type("comb"), d.wait(2))
    assert _query(r.panel) == "comb"
    assert _rows(d) == ["t.combine"]                # the submenu dissolved
    # Enter takes the top match, with nothing clicked and no arrow pressed
    d.run(d.key(imgui.Key.enter), d.wait(2))
    assert ran == ["combine"]
    # a pick closes the panel, and a closed panel holds no query: the field
    # is empty again the next time it opens
    assert _query(r.panel) == ""


def test_backspace_takes_a_character_and_space_is_one(menu_rig):
    r, d, ran, _opened, _extra = menu_rig
    d.run(d.type("swx"), d.wait(2))
    assert _query(r.panel) == "swx"                 # no row matches it
    d.run(d.key(imgui.Key.backspace), d.wait(2))
    assert _query(r.panel) == "sw" and _rows(d) == ["t.switch"]
    # Space is a character here, not the key that takes a row
    d.run(d.type(" "), d.wait(2))
    assert _query(r.panel) == "sw " and ran == []
    # ⌘⌫ clears the lot
    d.run(d.key(imgui.Key.backspace, imgui.Key.mod_super), d.wait(2))
    assert _query(r.panel) == ""


def test_the_key_that_opens_the_menu_is_not_typed_into_it(menu_rig):
    r, d, _ran, opened, _extra = menu_rig
    d.run(d.key(imgui.Key.escape), d.wait(3))
    opened.clear()                              # the host opens it again next frame
    # a character in the queue on the frame the panel appears is the key
    # that OPENED it — the graph's A — and the field does not take it
    d.run(d.type("s"), d.wait(2))
    assert _query(r.panel) == ""
    d.run(d.type("s"), d.wait(2))               # the next one is the field's
    assert _query(r.panel) == "s"


def test_a_live_field_holds_the_hosts_own_keys_off(menu_rig):
    r, d, _ran, _opened, _extra = menu_rig
    # the field takes characters with no imgui text item active, so the
    # loop's polled keys (Q quits) have nothing else to ask
    assert not imgui.get_io().want_text_input
    assert ui_kit.typing_in_menu(r.panel) is True
    d.run(d.key(imgui.Key.escape), d.wait(4))
    assert ui_kit.typing_in_menu(r.panel) is False


def test_a_row_scrolled_under_the_field_takes_no_click(menu_rig):
    r, d, ran, _opened, extra = menu_rig
    extra.extend(f"zoom{i}" for i in range(20))     # more rows than the cap
    d.run(d.type("zoom"), d.wait(3))
    assert len(_rows(d)) > M.SEARCH_ROWS - 1
    ui = r.panel.__dict__[ui_kit.STATE]["ui"]
    # scrolled half a row: the top row is cut by the field above it
    ui.anim.store.setdefault("menu_scroll", {})["t.menu"] = M.ITEM_H / 2
    d.run(d.wait(2))
    x, y, w, _h = M.LAST_RECT["t.menu"]
    top = y + M.PAD + M.head_h("search rows")
    d.run(d.click((x + w * 0.5, top - M.ITEM_H / 4)), d.wait(3))
    assert ran == []                                # the field was clicked, not the row
