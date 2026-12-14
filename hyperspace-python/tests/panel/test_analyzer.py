"""The analyzer device's pane on GRAPH (its node's side pane), and what the panel calls it."""

import ast
from pathlib import Path

import pytest
from imgui_bundle import imgui
from support.ui_shell import _selected_frame, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devices as D
from hyperspace import groupwords, ui, ui_analyzers
from hyperspace.analyzer import N_MAX
from hyperspace.bandshape import F_LO, Q_HI, centre_q
from hyperspace.routing import Binding

from ._3 import ANALYZER_NODE, list_analyzer


@pytest.fixture()
def rig(shell_rig):  # noqa: F811 — pytest hands the shell's rig through under its name
    shell_rig.dev = list_analyzer(shell_rig.panel)
    return shell_rig


# ---------------------------------------------------------------- the analyzer's pane

@pytest.mark.slow
def test_adding_or_removing_a_band_rebuilds_the_params_and_the_pane_follows(rig, monkeypatch):
    panel, control, chain, reg = rig.panel, rig.panel.control, rig.chain, rig.reg
    drawn = []
    body = ui_analyzers.body
    monkeypatch.setattr(ui_analyzers, "body", lambda p, dev: (drawn.append(dev.role), body(p, dev)))
    _selected_frame(panel, ANALYZER_NODE)
    assert drawn and set(drawn) == {"analyzer"}, "a click on its node opens its pane"
    reg["band.add"].fire()
    assert chain.n == 7 and "band.analyzer.6.f" in reg
    frame(panel)
    reg["band.select"].set(6)
    reg["band.remove"].fire()
    assert chain.n == 6 and "band.analyzer.6.f" not in reg
    frame(panel)
    control.move_band(0, 5)
    frame(panel)
    while chain.n > 1:
        control.remove_band()
        frame(panel)
    assert chain.n == 1
    frame(panel)
    while chain.n < N_MAX:
        control.add_band()
        frame(panel)
    assert chain.n == N_MAX and control.selb < N_MAX
    frame(panel)
    # the pane's open band is the Control's: a desk's band buttons and the pane agree
    assert ui_analyzers.selected(panel, "analyzer") == control.selb


def test_the_pane_draws_meters_a_preset_row_and_says_which_one_the_desk_controls(
        rig, monkeypatch):
    panel = rig.panel
    met, said = [], []
    real = panel.meters
    monkeypatch.setattr(panel, "meters", lambda dt, role, *a: (met.append(role), real(dt, role, *a))[1])
    text = imgui.text_colored
    monkeypatch.setattr(imgui, "text_colored", lambda c, s: (said.append(s), text(c, s)))
    combos, chips = [], []
    begin, chip = imgui.begin_combo, ui.chip
    monkeypatch.setattr(imgui, "begin_combo", lambda label, *a: (combos.append(label),
                                                                 begin(label, *a))[1])
    monkeypatch.setattr(ui, "chip", lambda label, *a, **k: (chips.append(label),
                                                            chip(label, *a, **k))[1])
    _selected_frame(panel, ANALYZER_NODE)
    assert met and set(met) == {"analyzer"}
    assert ui_analyzers.CONTROLS in said
    assert "##preset.analyzer" in combos
    assert {"reload##analyzer", "save##analyzer", "as##analyzer"} <= set(chips)
    # a second analyzer, its id above the first's: no desk reaches it, and its pane does not
    # say so
    other = D.make({"role": "room", "kind": "analyzer", "source": "audio"},
                   D.Context(audio=panel.audio))
    other.open()
    panel.devices = D.DeviceRegistry([], devices=[rig.dev, other])
    assert ui_analyzers.controls_this(panel, "analyzer")
    assert not ui_analyzers.controls_this(panel, "room")
    rig.router.table.add(Binding("lane@room:0", "shape.1.speed", "push", 0.2))  # not idle: drawn
    frame(panel)
    _selected_frame(panel, "device:room")
    assert panel.graph_selected == "device:room"
    said.clear()
    met.clear()
    frame(panel)
    assert met == ["room"] and ui_analyzers.CONTROLS not in said and "##preset.room" in combos
    # a click on a meter of an analyzer no desk reaches opens that band (``open_band``)
    button, clicked = imgui.invisible_button, []

    def invisible(label, *a, **k):
        return button(label, *a, **k) or (label == "##meter.room.2" and not clicked
                                          and not clicked.append(label))
    monkeypatch.setattr(imgui, "invisible_button", invisible)
    assert ui_analyzers.selected(panel, "room") != 2
    frame(panel)
    frame(panel)                                            # the verb lands in the next frame
    assert clicked and ui_analyzers.selected(panel, "room") == 2


def test_a_bands_f_and_q_write_the_analyzer_through_the_registry_and_clamp(rig):
    reg, chain = rig.reg, rig.chain
    f, q = centre_q(200.0, 800.0)
    reg["band.analyzer.1.f"].set_value(f)
    reg["band.analyzer.1.q"].set_value(q)
    assert chain.edges(1) == pytest.approx((200.0, 800.0))
    assert reg["band.analyzer.1.f"].value == pytest.approx(400.0)
    # only the centre: q keeps
    reg["band.analyzer.1.f"].set_value(1000.0)
    assert chain.spec[1].f == 1000.0 and chain.spec[1].q == pytest.approx(q)
    # the params clamp
    reg["band.analyzer.1.f"].set_value(1.0)
    reg["band.analyzer.1.q"].set_value(99.0)
    assert (chain.spec[1].f, chain.spec[1].q) == (F_LO, Q_HI)


# ---------------------------------------------------------------- what the panel calls it

def test_the_analyzer_groups_are_called_the_analyzer_in_every_word(rig):
    assert (groupwords.group_word("band"), groupwords.group_title("band"),
            groupwords.group_part("band")) == ("analyzer", "analyzer tuning", "band")
    assert (groupwords.group_word("analyzer"), groupwords.group_title("analyzer"),
            groupwords.group_part("analyzer")) == ("analyzers", "analyzer devices", "band")
    for other in ("view", "eye", ""):
        assert (groupwords.group_word(other), groupwords.group_title(other),
                groupwords.group_part(other)) == (other,) * 3
    for odd in (None, 3, 1.5, ["band"], ("band",), {"band": 1}, b"band"):
        for words in (groupwords.group_word, groupwords.group_title, groupwords.group_part):
            assert words(odd) == str(odd)
    # an analyzer's own settings are group `analyzer`, ids `band.<id>.*`; the desk's
    # controls of the one it reaches are group `band`
    assert rig.reg["band.analyzer.0.f"].group == "analyzer"
    assert rig.reg["band.ctl.0.f"].group == "band"
    assert rig.reg.group_word("band") == "analyzer"
    assert rig.reg.group_word("analyzer") == "analyzers"
    imported = {n.module for n in ast.walk(ast.parse(Path(groupwords.__file__).read_text()))
                if isinstance(n, ast.ImportFrom) and n.module}
    assert not {m for m in imported if m == "hyperspace" or m.startswith("hyperspace.")}
    assert not [n for n in ast.walk(ast.parse(Path(groupwords.__file__).read_text()))
                if isinstance(n, ast.ImportFrom) and n.level]
