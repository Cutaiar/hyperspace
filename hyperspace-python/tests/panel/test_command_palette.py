"""The command palette: one field over the panel that finds a node of the canvas, a patch or a
command; Enter goes to the node, loads the patch off air or runs the command."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import app, ui_browse, ui_command, ui_graph, ui_nav, ui_patch_browser
from hyperspace.ui_command import ALL, COMMAND, NODE, PATCH, Entry

SHAPE = "render:shape.1"


def _entries(kind: str, *labels: str) -> list[Entry]:
    return [Entry(kind, label.lower(), label) for label in labels]


def test_ranked_puts_the_best_answer_first_and_drops_what_does_not_answer():
    rows = _entries(NODE, "Great Dodecahedron", "Dodecahedron", "Camera 1")
    assert [e.label for _s, e in ui_command.ranked(rows, "dod")] == [
        "Dodecahedron", "Great Dodecahedron"]
    assert [e.label for _s, e in ui_command.ranked(rows, "  ")] == [e.label for e in rows]


def test_a_row_answers_by_its_detail_and_its_words_for_less_than_by_its_label():
    by_label = Entry(NODE, "a", "wave")
    by_detail = Entry(NODE, "b", "blocks 1", "effect · wave")
    by_words = Entry(COMMAND, "c", "Fit every node in view", words=("wave",))
    got = [e.key for _s, e in ui_command.ranked([by_words, by_detail, by_label], "wave")]
    assert got[0] == "a" and set(got) == {"a", "b", "c"}


def test_everything_is_a_headed_section_a_kind_cut_to_its_cap_the_best_section_first():
    by_kind = {NODE: _entries(NODE, *(f"shape {i}" for i in range(12))),
               PATCH: _entries(PATCH, "kinetic-wand", "moo"),
               COMMAND: _entries(COMMAND, "Fit every node in view")}
    rows = ui_command.laid_out(by_kind, ALL, "kin")
    assert rows == [PATCH, by_kind[PATCH][0]]                     # the one row that answers
    rows = ui_command.laid_out(by_kind, ALL, "")
    assert [r for r in rows if isinstance(r, str)] == [NODE, PATCH, COMMAND]
    assert sum(1 for r in rows if isinstance(r, Entry) and r.kind == NODE) == ui_command.CAP_IDLE[NODE]
    rows = ui_command.laid_out(by_kind, ALL, "fit")
    assert rows[0] == COMMAND                                     # the section holding the best row
    assert ui_command.laid_out(by_kind, NODE, "") == by_kind[NODE]     # one scope: no heading, no cap


@pytest.mark.parametrize("label, query, want", [
    ("distort-wave-twist", "wave", [8, 9, 10, 11]),     # the words whole, where the label holds them
    ("Faces pattern 1", "fp", [0, 6]),                  # else letters in order, at a word's start
    ("Camera 1", "", []),
    ("Camera 1", "xyz", []),
])
def test_lit_says_which_letters_of_a_label_the_words_light(label, query, want):
    assert ui_command.lit(label, query) == want


def test_fit_box_centres_the_content_under_what_hangs_above():
    canvas, content = (1500.0, 900.0), (100.0, 100.0, 300.0, 200.0)
    x0, y0, x1, y1 = ui_graph.fit_box(content, canvas, ("beside", 300.0), 1.0, above=400.0)
    k = canvas[0] / (x1 - x0)
    assert k == pytest.approx(canvas[1] / (y1 - y0)) and k == pytest.approx(1.0)
    mid = ((200.0 - x0) * k, (150.0 - y0) * k)
    assert mid == pytest.approx((600.0, 650.0))         # the middle of what the pane and the sheet leave


def test_inside_margin_is_the_box_the_editor_grows_back_to_the_one_asked():
    box = (0.0, 0.0, 1500.0, 900.0)
    x0, y0, x1, y1 = ui_graph.inside_margin(box)
    grow = max(x1 - x0, y1 - y0) * 0.05                 # what `navigate_to_selection` adds, each way
    assert (x0 - grow, y0 - grow, x1 + grow, y1 + grow) == pytest.approx(box)


# ---------------------------------------------------------------- on the panel

@pytest.fixture
def palette(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        yield r, d


def _rows(panel) -> list[Entry]:
    return [e for e in ui_command.rows_of(panel) if isinstance(e, Entry)]


def test_the_palette_is_on_command_k_and_its_patches_on_command_p():
    rows = {r.source: r.target for r in ui_nav.factory()}
    assert rows["key:SUPER+K"] == "ui.command" and rows["key:SUPER+P"] == "ui.command.patches"


def test_its_key_puts_it_up_and_again_takes_it_down(palette):
    r, d = palette
    ui_nav.fire(r.panel, "ui.command")
    assert not ui_command.is_open(r.panel)              # from the next frame drawn
    d.run(d.wait(2))
    assert ui_command.is_open(r.panel) and "command.query" in d.rects
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2))
    assert not ui_command.is_open(r.panel)


@pytest.mark.parametrize("name, key, scope", [("K", imgui.Key.k, ALL), ("P", imgui.Key.p, PATCH)])
def test_a_held_chord_in_the_panels_window_opens_it_once_and_command_k_held_closes_it_once(
        tmp_path, monkeypatch, name, key, scope):
    """The loop polls GLFW and imgui hears GLFW's events, so one press reaches both."""
    g, held = app.glfw, set()
    monkeypatch.setattr(g, "get_key", lambda win, k: g.PRESS if (win, k) in held else g.RELEASE)
    with build_rig(tmp_path) as r:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1600, 900)
        keys = app.Keys("render", "ctrl")

        def step(frames: int) -> list[bool]:
            """The loop's order: imgui's frame begun, the key rows, the panel drawn."""
            up = []
            for _ in range(frames):
                imgui.new_frame()
                keys.menu = ui_command.is_open(r.panel)
                keys.typing = io.want_capture_keyboard or keys.menu
                ui_nav.keys(r.panel, app.FrameKeys(keys))
                r.panel.draw(1 / 60, 60.0)
                imgui.end_frame()
                up.append(ui_command.is_open(r.panel))
            return up

        def chord(code: int, ikey, down: bool) -> None:
            for k in (g.KEY_LEFT_SUPER, code):
                (held.add if down else held.discard)(("ctrl", k))
            io.add_key_event(imgui.Key.mod_super, down)
            io.add_key_event(ikey, down)

        step(3)
        chord(getattr(g, f"KEY_{name}"), key, True)
        assert step(5) == [True] * 5
        assert ui_command._state(r.panel)["scope"] == scope
        chord(getattr(g, f"KEY_{name}"), key, False)
        assert step(3) == [True] * 3
        chord(g.KEY_K, imgui.Key.k, True)
        assert not any(step(8)[2:])             # imgui spreads a chord's events over frames
        chord(g.KEY_K, imgui.Key.k, False)
        assert not any(step(3))


def test_every_node_of_the_canvas_is_a_row(palette):
    r, d = palette
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2), d.type("@"), d.wait(2))
    assert ui_command._state(r.panel)["scope"] == NODE
    view = ui_graph.view_of(r.panel)
    assert {e.key for e in _rows(r.panel)} == {n.id for n in view.nodes} | {g.id for g in view.groups}


def test_enter_on_a_node_selects_it_frames_it_and_closes(palette):
    r, d = palette
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2), d.type("shape"), d.wait(2))
    assert _rows(r.panel)[0].key == SHAPE
    d.run(d.key(imgui.Key.enter))
    st = ui_graph._state(r.panel)
    assert not ui_command.is_open(r.panel)
    assert st["spot"]["id"] == SHAPE and st["spot"]["t0"] is not None     # ringed, fading
    d.run(d.wait(4))
    assert r.panel.graph_selected == SHAPE


def test_enter_on_a_patch_loads_it_off_air(palette, monkeypatch):
    r, d = palette
    r.lib.loaded_patch.save_as("party/ALPHA")
    loads: list[str] = []
    monkeypatch.setattr(ui_browse, "load_named", lambda panel, name: loads.append(name))
    ui_nav.fire(r.panel, "ui.command.patches")
    d.run(d.wait(2))
    assert ui_command._state(r.panel)["scope"] == PATCH
    d.run(d.type("alph"), d.wait(2), d.key(imgui.Key.enter))
    assert loads == ["party/ALPHA"] and not ui_command.is_open(r.panel)


def test_a_command_runs_what_its_key_runs(palette):
    r, d = palette
    was = ui_nav.value(r.panel, "ui.side")
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2), d.type(">"), d.type("toggle the side"), d.wait(2), d.key(imgui.Key.enter))
    assert ui_nav.value(r.panel, "ui.side") is not was


@pytest.mark.parametrize("text, want", [
    ("", (ALL, "")),
    ("blocks", (ALL, "blocks")),
    ("@", (NODE, "")),
    ("@blocks", (NODE, "blocks")),
    ("> fit", (COMMAND, "fit")),
    ("#a@b", (PATCH, "a@b")),           # a prefix is the first character alone
    ("a>b", (ALL, "a>b")),
])
def test_split_reads_the_scope_off_the_text_s_first_character(text, want):
    assert ui_command.split(text) == want


def test_a_scope_s_prefix_stays_in_the_field_s_text(palette):
    r, d = palette
    st = ui_command._state(r.panel)
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2), d.type(">"), d.type("fit"), d.wait(2))
    assert (st["text"], st["scope"], st["query"]) == (">fit", COMMAND, "fit")
    d.run(d.key(imgui.Key.backspace), d.key(imgui.Key.backspace), d.key(imgui.Key.backspace),
          d.wait(2))
    assert (st["text"], st["scope"]) == (">", COMMAND)
    d.run(d.key(imgui.Key.backspace), d.wait(2))          # the prefix is deleted as any letter is
    assert (st["text"], st["scope"]) == ("", ALL)


def test_tab_puts_the_next_scope_s_prefix_before_the_words(palette):
    r, d = palette
    st = ui_command._state(r.panel)
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2), d.type("sha"), d.wait(2), d.key(imgui.Key.tab), d.wait(3))
    assert (st["text"], st["scope"], st["query"]) == ("@sha", NODE, "sha")
    d.run(d.type("p"), d.wait(2))                         # the caret is after the words, nothing selected
    assert st["text"] == "@shap"


def test_the_patches_key_opens_on_the_patches_prefix(palette):
    r, d = palette
    st = ui_command._state(r.panel)
    ui_nav.fire(r.panel, "ui.command.patches")
    d.run(d.wait(3), d.type("al"), d.wait(2))
    assert (st["text"], st["scope"]) == ("#al", PATCH)


def test_under_the_top_sheet_the_canvas_follows_the_selection_and_esc_puts_it_back(palette):
    r, d = palette
    ui_command._state(r.panel)["style"] = ui_command.TOP
    asked: list[dict] = []
    real = ui_graph._fit_when_asked

    def noted(panel, st, view, lay, size):
        if st.get("fit") and st["fit"] not in asked:
            asked.append(dict(st["fit"]))
        return real(panel, st, view, lay, size)

    ui_graph._fit_when_asked, restore = noted, real
    try:
        d.run(d.wait(8))
        asked.clear()
        ui_nav.fire(r.panel, "ui.command")
        d.run(d.wait(2))
        assert not asked                                # nothing moves until a word or an arrow
        d.run(d.type("shape"), d.wait(14))
        only = [a for a in asked if a.get("only")]
        assert only and only[-1]["only"] == ["n:" + SHAPE] and only[-1]["above"] > 0
        assert ui_graph._state(r.panel)["spot"] == {"id": SHAPE, "t0": None}     # ringed, steadily
        d.run(d.key(imgui.Key.escape), d.wait(3))
        assert asked[-1].get("box") is not None         # back to the view it opened on
        assert ui_graph._state(r.panel)["spot"] is None
    finally:
        ui_graph._fit_when_asked = restore


def test_the_floating_palette_moves_nothing_until_enter(palette):
    r, d = palette
    ui_command._state(r.panel)["style"] = ui_command.FLOAT
    d.run(d.wait(8))
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(2), d.type("shape"), d.wait(14))
    st = ui_graph._state(r.panel)
    assert not st.get("fit") and not st.get("spot")


def test_the_patches_with_no_words_are_the_recent_ones_as_cards_walked_by_the_arrows(
        palette, monkeypatch):
    r, d = palette
    names = [f"P{i}" for i in range(8)]
    for n in names:
        r.lib.loaded_patch.save_as(n)
    loads: list[str] = []
    monkeypatch.setattr(ui_browse, "load_named", lambda panel, name: loads.append(name))
    ui_command._state(r.panel)["style"] = ui_command.FLOAT
    ui_nav.fire(r.panel, "ui.command.patches")
    d.run(d.wait(3))
    cards = [k for k in d.rects if k.startswith("command.card.")]
    shown = [e.key for e in _rows(r.panel)][:ui_command.CARDS]
    assert sorted(cards) == sorted(f"command.card.{n}" for n in shown)
    assert not [k for k in d.rects if k.startswith("command.patch.")]
    d.run(d.key(imgui.Key.right_arrow), d.key(imgui.Key.down_arrow), d.key(imgui.Key.enter))
    assert loads == [shown[ui_patch_browser.stepped(1, len(shown), ui_command.CARD_COLS, 0, 1)]]


def test_a_word_puts_the_list_back_over_every_patch_and_the_top_sheet_has_no_cards(palette):
    r, d = palette
    for n in ("ALPHA", "BETA"):
        r.lib.loaded_patch.save_as(n)
    st = ui_command._state(r.panel)
    st["style"] = ui_command.FLOAT
    ui_nav.fire(r.panel, "ui.command.patches")
    d.run(d.wait(3), d.type("alp"), d.wait(3))
    assert "command.patch.ALPHA" in d.rects and "command.card.ALPHA" not in d.rects
    d.run(d.key(imgui.Key.escape), d.wait(2))
    st["style"] = ui_command.TOP
    ui_nav.fire(r.panel, "ui.command.patches")
    d.run(d.wait(3))
    assert "command.patch.ALPHA" in d.rects and "command.card.ALPHA" not in d.rects


def test_the_nodes_the_canvas_draws_come_before_the_ones_it_leaves_off(palette):
    r, _d = palette
    quiet = [e.quiet for e in ui_command.node_entries(r.panel)]
    assert quiet == sorted(quiet) and not all(quiet)


def test_the_close_button_takes_the_palette_down(palette):
    r, d = palette
    ui_nav.fire(r.panel, "ui.command")
    d.run(d.wait(3), d.click("command.close"), d.wait(2))
    assert not ui_command.is_open(r.panel)


def test_over_the_start_screen_the_chord_opens_the_palette_in_its_place(palette):
    r, d = palette
    r.lib.loaded_patch.save_as("P0")
    r.panel.start_screen = True
    d.run(d.wait(3))
    assert r.panel.start_screen                 # the start screen is up, a modal with the keyboard
    d.run(d.key(imgui.Key.k, imgui.Key.mod_super), d.wait(3))
    assert ui_command.is_open(r.panel) and not r.panel.start_screen
