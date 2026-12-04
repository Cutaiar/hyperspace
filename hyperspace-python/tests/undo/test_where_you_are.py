"""Which stack Cmd+Z reaches, chosen by the section or param under the mouse."""

import pytest
from imgui_bundle import imgui
from support.ui_pane import _click_view
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import ui_graph, ui_kit, ui_pane, undo
from hyperspace.params import part_of
from hyperspace.ui import META_SECTIONS, PAGE_KEYS


@pytest.fixture()
def pane(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        frame(r.panel, "graph")
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d



def _drawn_params(r, d, part: str) -> list[str]:
    """Ids of the params undo watches, of one layer, drawn last frame."""
    ids = {k.rpartition("##")[2] for k in d.rects}
    return sorted(k for k in ids if k in r.reg and undo.watched(r.reg[k])
                  and part_of(r.reg[k]) == part)




def _a_meta_sections_body_is_meta_and_another_sections_is_not(pane):
    """Driven with the mouse: over a meta section's body it is meta; over
    another section's it is not; over the chips above them, nothing."""
    r, d = pane
    st = ui_graph._state(r.panel)
    p = r.panel
    d.run(_click_view(d, "analyzer"), d.wait(1))
    assert st["pane_drawn"] == ["analyzer"]
    d.run(d.reveal("scene.select"))
    x0, y0, _x1, _y1 = d.rect("scene.select")          # its top: the pane may clip its bottom
    d.run(d.move((x0 + 4, y0 + 3)), d.wait(1))
    assert ui_pane.where(p) == "analyzer" and p.in_meta_section()
    d.run(d.click("pane.loadable"), d.park(), d.wait(1))
    new = "strip.loadable:new" if ui_kit.ready() else "new##new"     # (ui_strip on the kit)
    d.run(d.move(new), d.wait(1))                       # the loadable patches section
    assert ui_pane.where(p) == "loadable" and not p.in_meta_section()
    d.run(d.move("pane.sections"), d.wait(1))
    assert ui_pane.where(p) is None


def _the_focus_never_says_where_you_are(pane):
    """A key row or a pad focused the analyzer, or a click did an hour ago, and the
    mouse is off the panel, on the desk or in the render window: the deck."""
    r, d = pane
    p = r.panel
    d.run(d.park(), d.wait(1))
    frame(p, "analyzer")
    assert ui_pane.showing(p) == "analyzer"
    d.run(d.move((-50.0, -50.0)), d.wait(2))
    assert ui_pane.where(p) is None and not p.in_meta_section()
    assert undo.here() is undo.installed()


def _a_mixed_sections_param_says_by_its_own_layer(pane):
    """The hands section is a meta section that also draws the loadable patch's params: the
    param under the mouse decides, and off every param the section does."""
    r, d = pane
    p = r.panel
    frame(p, "hands")
    d.run(d.wait(2))
    meta, loadable = _drawn_params(r, d, "shared_meta"), _drawn_params(r, d, "patch")
    assert meta and loadable, (meta[:5], loadable[:5])
    d.run(d.reveal(meta[0]), d.move(meta[0]), d.wait(2))
    assert p._param_under is r.reg[meta[0]] and p.in_meta_section()
    d.run(d.reveal(loadable[0]), d.move(loadable[0]), d.wait(2))
    assert p._param_under is r.reg[loadable[0]] and not p.in_meta_section()


def _a_meta_param_in_a_decks_section_takes_the_meta_stack(pane):
    """SYSTEM is no meta section and draws `desk.slew`: over it, meta; off it, the deck."""
    r, d = pane
    p = r.panel
    frame(p, "system")
    d.run(d.reveal("desk.slew"), d.move("desk.slew"), d.wait(2))
    assert p.in_meta_section()
    d.run(d.move((-50.0, -50.0)), d.wait(2))
    assert not p.in_meta_section()


def _a_param_undo_does_not_watch_leaves_it_to_the_section(pane):
    """`band.sel.*` are aliases: over one in the analyzer section, the section says."""
    r, d = pane
    p = r.panel
    frame(p, "analyzer")
    d.run(d.move("band.sel.thr"), d.wait(2))
    assert p._param_under is not None and not undo.watched(p._param_under)
    assert p.in_meta_section()


def _the_canvas_is_the_panels_deck_whatever_has_the_focus(pane):
    r, d = pane
    p = r.panel
    frame(p, "analyzer")
    (x, y), _size = ui_graph._state(p)["details_rect"]
    d.run(d.move((x - 200, y + 200)), d.wait(2))       # left of the pane: the canvas
    assert ui_pane.where(p) is None and not p.in_meta_section()


def _a_selected_meta_nodes_param_takes_the_meta_stack(pane):
    """The selection section shows a node's params: over a meta one of a fixture node
    it is the meta stack, though the selection is no meta section."""
    r, d = pane
    p = r.panel
    view = ui_graph.view_of(p)

    def metas(n):
        return [k for _g, pids in ui_graph.side_groups(p, n)[:1] for k in pids
                if undo.watched(r.reg[k]) and part_of(r.reg[k]) == "shared_meta"]

    node = next((n for n in view.nodes if ui_graph.page_node(n) is None and metas(n)), None)
    assert node is not None, sorted({n.kind for n in view.nodes})
    p.select_graph_node(node.id)
    d.run(d.wait(3))
    st = ui_graph._state(p)
    assert "selection" in st["pane_drawn"]
    meta = metas(node)
    d.run(d.reveal(meta[0]), d.move(meta[0]), d.wait(2))
    assert ui_pane.where(p) == "selection" and p.in_meta_section()


@pytest.mark.parametrize("scenario", [
    _a_meta_sections_body_is_meta_and_another_sections_is_not,
    _the_focus_never_says_where_you_are,
    _a_mixed_sections_param_says_by_its_own_layer,
    _a_meta_param_in_a_decks_section_takes_the_meta_stack,
    _a_param_undo_does_not_watch_leaves_it_to_the_section,
    _the_canvas_is_the_panels_deck_whatever_has_the_focus,
    _a_selected_meta_nodes_param_takes_the_meta_stack,
], ids=lambda f: f.__name__.strip("_"))
def test_cmd_z_reaches_the_stack_of_the_section_or_param_under_the_mouse(pane, scenario):
    scenario(pane)


def test_every_meta_section_named_is_a_real_panel_section():
    """The owner's three, and audio, which holds the master faders."""
    assert {"analyzer", "hands", "output"} <= set(META_SECTIONS)
    assert set(META_SECTIONS) <= set(PAGE_KEYS)
    assert not {"view", "graph", "routing", "lfo", "loadable"} & set(META_SECTIONS)
