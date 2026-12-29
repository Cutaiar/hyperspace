"""Which stack Cmd+Z reaches, chosen by the section or param under the mouse."""

import pytest
from imgui_bundle import imgui
from support.ui_pane import _click_view
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import ui_client, ui_graph, ui_kit, ui_pane, undo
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
    d.run(_click_view(d, "audio"), d.wait(1))
    assert st["pane_drawn"] == ["audio"]
    d.run(d.reveal("audio.mic"))
    x0, y0, _x1, _y1 = d.rect("audio.mic")           # its top: the pane may clip its bottom
    d.run(d.move((x0 + 4, y0 + 3)), d.wait(1))
    assert ui_pane.where(p) == "audio" and p.in_meta_section()
    d.run(d.click("pane.loadable"), d.park(), d.wait(1))
    new = "strip.loadable:new" if ui_kit.ready() else "new##new"     # (ui_strip on the kit)
    d.run(d.move(new), d.wait(1))                       # the loadable patches section
    assert ui_pane.where(p) == "loadable" and not p.in_meta_section()
    d.run(d.move("pane.sections"), d.wait(1))
    assert ui_pane.where(p) is None


def _the_focus_never_says_where_you_are(pane):
    """A key row or a pad focused the audio section, or a click did an hour ago, and the
    mouse is off the panel, on the desk or in the render window: the deck."""
    r, d = pane
    p = r.panel
    d.run(d.park(), d.wait(1))
    frame(p, "audio")
    assert ui_pane.showing(p) == "audio"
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
    assert p._param_under.id == meta[0] and p.in_meta_section()
    d.run(d.reveal(loadable[0]), d.move(loadable[0]), d.wait(2))
    assert p._param_under.id == loadable[0] and not p.in_meta_section()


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
    """`audio.mic` is never saved: over it in the audio section, the section says. A
    desk's alias of an analyzer's param (`band.ctl.*`) is none of undo's either; an
    analyzer device's own param says its own stack."""
    r, d = pane
    p = r.panel
    frame(p, "audio")
    d.run(d.move("audio.mic"), d.wait(2))
    assert p._param_under.id == "audio.mic" and not undo.watched(p._param_under)
    assert p.in_meta_section()
    p._param_under = ui_client.of(p).view("band.ctl.0.thr")
    assert not undo.watched(p._param_under) and p.in_meta_section() is True
    p._param_under = ui_client.of(p).view("band.analyzer.0.thr")
    assert p.in_meta_section() == undo.DEVICE + "analyzer"


def _the_canvas_is_the_panels_deck_whatever_has_the_focus(pane):
    r, d = pane
    p = r.panel
    frame(p, "audio")
    (x, y), _size = ui_graph._state(p)["details_rect"]
    d.run(d.move((x - 200, y + 200)), d.wait(2))       # left of the pane: the canvas
    assert ui_pane.where(p) is None and not p.in_meta_section()


@pytest.mark.parametrize("scenario", [
    _a_meta_sections_body_is_meta_and_another_sections_is_not,
    _the_focus_never_says_where_you_are,
    _a_mixed_sections_param_says_by_its_own_layer,
    _a_meta_param_in_a_decks_section_takes_the_meta_stack,
    _a_param_undo_does_not_watch_leaves_it_to_the_section,
    _the_canvas_is_the_panels_deck_whatever_has_the_focus,
], ids=lambda f: f.__name__.strip("_"))
def test_cmd_z_reaches_the_stack_of_the_section_or_param_under_the_mouse(pane, scenario):
    scenario(pane)


def test_every_meta_section_named_is_a_real_panel_section():
    """Output, hands and audio; an analyzer's settings are its device's, on no section."""
    assert {"audio", "hands", "output"} <= set(META_SECTIONS)
    assert set(META_SECTIONS) <= set(PAGE_KEYS) and set(META_SECTIONS) <= set(ui_pane.KEYS)
    assert not {"view", "graph", "routing", "lfo", "loadable", "analyzer"} & set(META_SECTIONS)
