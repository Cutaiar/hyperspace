"""The side pane: one view at a time, owned by `Panel.page`; PAGE_KEYS; walking the views; every view
reachable by the mouse."""

from __future__ import annotations

import glfw
import pytest
from imgui_bundle import imgui
from support.analyzer import engine
from support.local_client import local_client
from support.ui_pane import _click_view, _only, _spills, _st, _tall_driver
from support.ui_shell import build_rig, deck_of, frame

from hyperspace import (
    envelope,
    navtable,
    routing,
    ui,
    ui_analyzers,
    ui_graph,
    ui_nav,
    ui_pane,
    ui_switcher,
)
from hyperspace.ui import PAGE_KEYS

from ._3 import SECTION_IDS, inside, list_analyzer, pane, pane_rig  # noqa: F401


def test_the_pane_shows_one_view_at_a_time_owned_by_the_panels_page(tmp_path, monkeypatch):
    # every page draws headless, twice (the second frame has layout state); the analyzer
    # device's pane (GRAPH's side pane on its node) follows its band count
    from hyperspace.control import Control
    from hyperspace.params import build_registry
    from hyperspace.ui import Panel, apply_style, load_fonts
    from hyperspace.view import ViewState

    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280, 820)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        apply_style()
        load_fonts()
        audio, lst = engine()
        control, view = Control(audio), ViewState()
        panel = Panel(control, audio,                       # no library: no strips
                      registry=build_registry(view, control, audio, None))
        local_client(panel)
        panel.view = view
        dev = list_analyzer(panel)

        def draw(pane=False):
            imgui.new_frame()
            panel.draw(1 / 60, 60.0)
            if pane:
                imgui.begin("pane")
                ui_analyzers.body(panel, dev)
                imgui.end()
            imgui.end_frame()

        for k in range(len(PAGE_KEYS)):
            panel.go_page(k)
            draw()
            draw()
        panel.go_page(PAGE_KEYS.index("graph"))
        for change in (deck_of(panel).reg["band.remove"].fire, deck_of(panel).reg["band.add"].fire,
                       deck_of(panel).reg["band.add"].fire):
            change()
            draw(pane=True)
        assert lst.chain.n == 7
    finally:
        imgui.destroy_context(ctx)

    with pane_rig(tmp_path, monkeypatch) as (r, d):
        st = _st(r)
        # a walk through the views: each shown alone, the one before gone; GRAPH's slot is the
        # selection again
        for key in ("loadable", "seq", "audio"):
            r.panel.go_page(PAGE_KEYS.index(key))
            d.run(d.wait(2))
            assert st["pane_drawn"] == [key], key
        r.panel.go_page(PAGE_KEYS.index("graph"))
        d.run(d.wait(2))
        assert ui_pane.showing(r.panel) == "selection" and st["pane_drawn"] == ["selection"]

        # a key row pressed twice, the selection's chip clicked between: the second press shows
        # the section again
        k = PAGE_KEYS.index("seq")
        r.panel.go_page(k)
        d.run(d.wait(3))
        d.run(d.click("pane.selection"), d.park())
        assert ui_pane.showing(r.panel) == "selection"
        r.panel.go_page(k)
        d.run(d.wait(3))
        assert ui_pane.showing(r.panel) == "seq" and st["pane_drawn"] == ["seq"]

        # a click on the selection's chip with a section up: `Panel.page` says so
        # too, so the history has it
        r.panel.go_page(PAGE_KEYS.index("hands"))
        d.run(d.wait(3))
        assert r.panel.page == PAGE_KEYS.index("hands")
        d.run(d.click("pane.selection"), d.park())
        assert ui_pane.showing(r.panel) == "selection" and PAGE_KEYS[r.panel.page] == "graph"
        assert r.panel.page == PAGE_KEYS.index("graph")

        # the view is the panel's own state, no param of the engine's: a row's `set`
        # names a slot of PAGE_KEYS; one out of range moves nothing, and a page set
        # straight out of range lands on the last
        assert "ui.page" not in r.reg
        assert ui_nav.names("ui.page") == tuple(PAGE_KEYS)
        ui_nav.act(r.panel, navtable.Row("note:0:1", "ui.page", "set", 99))
        assert r.panel.page == PAGE_KEYS.index("graph")
        r.panel.page = 99
        frame(r.panel)
        assert r.panel.page == len(PAGE_KEYS) - 1


def test_page_keys_are_append_only_so_saved_indices_keep_their_slot(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    # a retired slot (view, fx, camera, analyzer, fractal: no section of that name) stays in
    # its place, so a key row or a binding that names one lands on the selection
    assert PAGE_KEYS == [
        "output", "view", "faces", "media", "camera", "lookback", "fx", "audio", "analyzer",
        "routing", "graph", "lfo", "seq", "hands", "loadable", "system", "players", "playlist",
        "fractal"]                                       # (appended, every slot kept)
    for retired in ("view", "fx", "camera", "analyzer", "fractal"):
        r.panel.go_page(PAGE_KEYS.index(retired))
        assert PAGE_KEYS[r.panel.page] == retired
        d.run(d.wait(3))
        assert ui_pane.showing(r.panel) == "selection" and st["pane_drawn"] == ["selection"]
    # set straight, not through the param (⌘[ / ⌘]'s history): the same
    r.panel.page = PAGE_KEYS.index("seq")
    d.run(d.wait(3))
    assert ui_pane.showing(r.panel) == "seq" and st["pane_drawn"] == ["seq"]
    # the LFO page is gone: its slot shows the selection, where an LFO node is edited
    r.panel.page = PAGE_KEYS.index("lfo")
    d.run(d.wait(3))
    assert ui_pane.showing(r.panel) == "selection" and "lfo" not in st["pane_drawn"]

    # the table `Panel.page` indexes names a section in every slot, GRAPH's being the selection;
    # the retired slots are kept for saved bindings and show the selection
    assert ui_pane.section_of("graph") == "selection"
    retired = {"view", "faces", "playlist", "lookback", "fx", "camera", "lfo", "media",
               "analyzer", "fractal"}
    assert {k for k in PAGE_KEYS if ui_pane.section_of(k) != k} == {"graph"} | retired
    assert {ui_pane.section_of(k) for k in retired} == {"selection"}
    assert set(ui_pane.KEYS) - set(PAGE_KEYS) == {"selection"}
    # append-only: every saved binding keeps its slot
    assert PAGE_KEYS.index("players") == 16 and PAGE_KEYS.index("system") == 15
    assert "players" in ui_pane.KEYS

    # nothing stranded: the selection and every section reachable by the mouse — its own chip,
    # or a row of the sections menu — and by a row's `set` on `ui.page`
    assert set(ui_pane.TABS) | set(ui_pane.MENU) == set(ui_pane.KEYS)
    assert not set(ui_pane.TABS) & set(ui_pane.MENU)
    assert ui_pane.MENU == tuple(k for k in ui_pane.KEYS if k in ui_pane.MENU)   # in order
    for k in ui_pane.KEYS:
        assert ui_pane.section_of(PAGE_KEYS[ui_pane.slot_of(k)]) == k


def test_every_section_has_an_icon_and_a_place_in_the_row():
    """Any section can be a tab, so each needs a glyph; the row's order holds
    every section once, the ones no canvas node leads to first."""
    from hyperspace import ui_switcher
    from hyperspace.dkit import icons

    assert set(ui_switcher.ICONS) == set(ui_pane.KEYS) | {ui_switcher.MORE}
    for key, name in ui_switcher.ICONS.items():
        assert name in icons.ICONS, (key, name)
    whole = ui_switcher.order()
    assert sorted(whole) == sorted(ui_pane.KEYS)
    assert whole[:len(ui_pane.TABS)] == ui_pane.TABS


@pytest.mark.parametrize("w, kept", [(0.0, 1), (80.0, 1), (320.0, 7), (10_000.0, 9)])
def test_the_row_holds_what_its_width_allows_and_the_ellipsis_the_rest(w, kept):
    """`split` hands the row as many sections as fit and the ellipsis the
    rest — every section, once, in the row's order; a row wide enough for all
    of them leaves nothing over, and so has no ellipsis."""
    from hyperspace import ui_switcher

    shown, rest = ui_switcher.split(w)
    assert shown + rest == list(ui_switcher.order())
    assert len(shown) == kept
    assert (rest == []) == (len(shown) == len(ui_pane.KEYS))


def test_the_number_row_picks_a_section_and_minus_and_equal_step_round_them(pane):  # noqa: F811
    r, d = pane
    whole = ui_switcher.order()
    rows = {b.source: b.target for b in navtable.factory() if b.target.startswith("ui.tab.")}
    assert rows == {**{f"key:{(n + 1) % 10}": f"ui.tab.{n}" for n in range(navtable.TAB_KEYS)},
                    "key:MINUS": "ui.tab.prev", "key:EQUAL": "ui.tab.next"}
    assert not any(b.target.startswith("ui.") for b in routing.keymap())

    def press(name):
        ui_nav.keys(r.panel, Pressed(name))
        d.run(d.wait(2))

    # 1 is the first tab, 0 the tenth: the row's own order, the menu's sections after
    for n in (3, 0, min(navtable.TAB_KEYS, len(whole)) - 1):
        press(str((n + 1) % 10))
        assert ui_pane.showing(r.panel) == whole[n], n
    # = and - walk every section, round the end, back to where they began
    press("1")
    seen = []
    for _ in whole:
        press("EQUAL")
        seen.append(ui_pane.showing(r.panel))
    assert seen == [*whole[1:], whole[0]]
    press("MINUS")
    assert ui_pane.showing(r.panel) == whole[-1]


class Pressed:
    """One frame's keys with `name` alone pressed, no modifier held."""

    def __init__(self, name):
        self.code = getattr(glfw, f"KEY_{name}")

    def pressed(self, code):
        return code == self.code

    def shift(self):
        return False

    super = control = shift


@pytest.mark.slow
@pytest.mark.parametrize("key", [k for k in ui_pane.KEYS if k != "selection"])
def test_every_view_is_reachable_by_the_mouse(pane, key):  # noqa: F811
    """Each section, from the selection, by its chip or by the sections
    chip and its row: shown alone, its chip lit, `Panel.page` saying so — and
    the selection's chip brings the selection back."""
    r, d = pane
    st = _st(r)
    d.run(_click_view(d, key), d.wait(2))
    assert ui_pane.showing(r.panel) == key and st["pane_drawn"] == [key]
    assert r.panel.page == PAGE_KEYS.index(key)
    d.run(d.click("pane.selection"), d.park(), d.wait(1))
    assert ui_pane.showing(r.panel) == "selection" and st["pane_drawn"] == ["selection"]
    if key == "players":
        assert "players" in ui_pane.TABS            # no node leads there: a chip of its own


def test_cmd_brackets_walk_back_and_forth_through_every_view_shown(pane):  # noqa: F811
    """⌘[ / ⌘] (`ui.PageHistory`, noted each frame by `ui_keys.claim` as
    `ui.view_of`, stepped by `ui.go_view`) through views brought up every
    way — a chip, a menu row, a node's open on …, its ← chip — and through
    the nodes the selection view showed, each one selected again."""
    r, d = pane
    p = r.panel
    hist = p.history = ui.PageHistory(ui.view_of(p))       # the selection, as at launch

    def note(frames=1):
        for _ in range(frames):
            yield
            hist.note(ui.view_of(p))

    def step(by):
        view = hist.step(by)
        assert view is not None
        ui.go_view(p, view)
        d.run(note(4))
        assert ui.view_of(p) == view
        return ui_pane.showing(p), p.graph_selected

    envs = envelope.Envelopes()                        # an envelope's node opens on SEQ
    envelope.register(p.reg, envs, r.clock)
    r.router.use_bank(envs, r.clock)
    ui_graph.reveal_node(_st(r), "env.2")
    d.run(d.wait(1))
    view = ui_graph.view_of(p)
    a, b = view.node("render:hands.1"), view.node("env.2")
    assert ui_graph.drawn_node(_st(r), a) and ui_graph.drawn_node(_st(r), b)
    home = ui_graph.home_page(b)[0]
    d.run(_click_view(d, "loadable"), note())
    d.run(_click_view(d, "seq"), note())
    p.select_graph_node(a.id)                          # by code, in a section: no step
    d.run(note(3))
    d.run(d.click("pane.selection"), d.park(), note(2))
    p.select_graph_node(b.id)                          # in the selection's view: a step
    d.run(note(3))
    d.run(d.click("graph.side.open"), d.park(), note(2))
    d.run(d.click("pane.back"), d.park(), note(2))
    assert len(hist.visited) == 7
    assert step(-1) == (home, b.id)
    assert step(-1) == ("selection", b.id)
    assert step(-1) == ("selection", a.id)             # A selected and centred again
    assert step(-1)[0] == "seq"
    assert step(-1)[0] == "loadable"
    assert step(-1) == ("selection", None)             # launch: nothing selected
    assert hist.step(-1) is None
    assert step(1)[0] == "loadable"
    assert step(1)[0] == "seq"
    assert step(1) == ("selection", a.id)


@pytest.mark.parametrize("key", sorted(SECTION_IDS))
def test_a_section_shown_by_a_click_has_its_controls_found_by_id(pane, key):  # noqa: F811
    r, d = pane
    st = _st(r)
    pid = SECTION_IDS[key]
    from hyperspace import ui_kit
    if pid == "new##new" and ui_kit.ready():
        pid = "strip.loadable:new"      # the kit strip's (ui_strip): a Button has no words in its id
    assert key not in st["pane_drawn"]
    with pytest.raises(KeyError):
        d.rect(pid)
    d.run(_click_view(d, key), d.wait(1))
    assert st["pane_drawn"] == [key]
    assert inside(d.rect(pid), st["details_rect"])   # drawn in the pane, under its page's id


STAGE2_IDS = {
    "seq": "chip.seq.run",
    "audio": "audio.mic",
    "output": "output.fullscreen",
}


def _with_seq(r):
    """The sequencer and its envelopes, as app.py gives the panel them
    (the shell's rig has the clock and the LFOs, not these)."""
    from hyperspace import envelope, sequencer
    envs, seq = envelope.Envelopes(), sequencer.Sequencer()
    envelope.register(r.reg, envs, r.panel.clock)
    sequencer.register(r.reg, seq, r.panel.clock)
    r.deck.envs, r.deck.seq = envs, seq


@pytest.mark.parametrize("key", sorted(STAGE2_IDS))
@pytest.mark.parametrize("width", ["min", "default"])
def test_each_later_section_draws_in_the_pane_and_nothing_passes_its_edge(
        tmp_path, monkeypatch, key, width):
    """Every later section, alone open, at the pane's narrowest
    (`SIDE_MIN`) and at its default width: its page's control found by
    its page's id inside the pane, and no control past the pane's right
    edge (a row that would spill wraps, the grids lay out for the room)."""
    with build_rig(tmp_path) as r:
        _with_seq(r)
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        d.run(d.wait(2))
        st = _st(r)
        st["side_w"] = ui_graph.SIDE_MIN if width == "min" else ui_graph.SIDE_W
        _only(r, key)
        d.run(d.wait(3))
        assert st["pane_drawn"] == [key]
        assert inside(d.rect(STAGE2_IDS[key]), st["details_rect"])
        spills = _spills(d, st)
        assert not spills, sorted(spills)



STAGE3_IDS = {
    "routing": "macro.1",
    "hands": "hands.mirror",
    "system": "ui.cheatsheet",
}



def test_the_hands_page_holds_the_rooms_mirror_under_the_status_and_no_hands_nodes_block(
        pane):  # noqa: F811
    """The HANDS page is the tracker's: the room's Mirror (`hands.mirror`) on the row
    after the status, above every other control of the page, a click on it flipping it;
    no hands node's switch or look, which are each node's own block on its selection."""
    r, d = pane
    _only(r, "hands")
    d.run(d.wait(3))
    rects = {k.split("##")[-1]: v for k, v in d.rects.items()}
    mirror = rects["hands.mirror"]
    below = [k for k in rects if k.startswith("hands.") and k != "hands.mirror"]
    assert below and all(rects[k][1] >= mirror[3] for k in below), below
    assert not [k for k in rects if k.startswith("hands.1.")]
    was = bool(r.reg["hands.mirror"].value)
    d.run(d.click("hands.mirror"), d.park(), d.wait(1))
    assert bool(r.reg["hands.mirror"].value) is not was


@pytest.mark.parametrize("key", sorted(STAGE3_IDS))
@pytest.mark.parametrize("width", ["min", "default"])
def test_each_last_section_draws_in_the_pane_and_nothing_passes_its_edge(
        tmp_path, monkeypatch, key, width):
    """The last four pages, alone open, at the pane's narrowest and
    at its default width: the page's control found by its id inside the
    pane, and no control past the pane's right edge."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        d.run(d.wait(2))
        st = _st(r)
        st["side_w"] = ui_graph.SIDE_MIN if width == "min" else ui_graph.SIDE_W
        if key == "system":         # its setup fold open, so its switches are measured too
            monkeypatch.setattr(imgui, "collapsing_header", lambda *a, **k: True)
        _only(r, key)
        d.run(d.wait(3))
        assert st["pane_drawn"] == [key]
        assert inside(d.rect(STAGE3_IDS[key]), st["details_rect"])
        spills = _spills(d, st)
        assert not spills, sorted(spills)
