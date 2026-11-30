"""The analyzer's scenes and resets, its band editor, and what the panel calls it."""

import ast
import math
from pathlib import Path

import pytest
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import groupwords, ui_bands
from hyperspace.analysis import Analyser
from hyperspace.analyzer import F_HI, F_LO, N_MAX, Q_HI, Q_LO, Analyzer, centre_q, edges
from hyperspace.control import UNDO_S, Control


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture()
def ctl():
    clock = FakeClock()
    c = Control(Analyzer(Analyser()), clock=clock)
    return c, clock


@pytest.fixture()
def rig(shell_rig):  # noqa: F811 — pytest hands the shell's rig through under its name
    return shell_rig


# ---------------------------------------------------------------- scenes and resets

def test_reset_goes_to_the_selected_scene(ctl):
    c, _ = ctl
    c.select_scene(4)  # Bass Engine — MID band trim −10 dB
    c.chain.params[3].trim = 5.0  # fiddle
    c.reset_band(3)
    assert c.chain.params[3].trim == -10, "reset must go to the scene, not defaults"


def _second_press_undoes(c, clock):
    c.chain.params[1].pre = 3.3
    c.reset_all_clicked()  # resets to Balanced
    assert c.chain.params[1].pre == 1
    assert c.undo_armed
    c.reset_all_clicked()  # second click inside the window = undo
    assert c.chain.params[1].pre == 3.3
    assert not c.undo_armed


def _the_window_lapses(c, clock):
    c.chain.params[1].pre = 3.3
    c.reset_all_clicked()
    clock.t += UNDO_S + 0.1
    assert not c.undo_armed  # lapsed
    c.reset_all_clicked()  # this is a fresh reset, not an undo
    assert c.chain.params[1].pre == 1


def _a_scene_change_drops_the_undo(c, clock):
    c.chain.params[0].post = 2.0
    c.reset_all_clicked()
    assert c.undo_armed
    c.select_scene(2)
    assert not c.undo_armed, "the snapshot belongs to the old scene"


@pytest.mark.parametrize("case", [_second_press_undoes, _the_window_lapses,
                                  _a_scene_change_drops_the_undo], ids=lambda f: f.__name__.strip("_"))
def test_reset_all_is_undone_by_a_second_press_within_the_window(ctl, case):
    case(*ctl)


# ---------------------------------------------------------------- the band editor

@pytest.mark.slow
def test_adding_or_removing_a_band_rebuilds_the_params_and_the_editor_follows(rig):
    panel, control, chain, reg = rig.panel, rig.panel.control, rig.chain, rig.reg
    frame(panel, "analyzer")
    reg["band.add"].fire()
    assert chain.n == 7 and "band.6.f" in reg
    frame(panel)
    reg["band.select"].set(6)
    reg["band.remove"].fire()
    assert chain.n == 6 and "band.6.f" not in reg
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
    # the state the editor keeps is only the gesture and the colormap id
    st = ui_bands._state(panel)
    assert st["box"] is None and st["cmap"] >= 0
    assert ui_bands.HINT and ui_bands.PLOT_H > 0


def _apply_fq_writes_through_the_registry(rig):
    reg, chain = rig.reg, rig.chain
    ui_bands.apply_fq(reg, 1, *ui_bands.fit_box(200.0, 800.0))
    assert chain.edges(1) == pytest.approx((200.0, 800.0))
    assert reg["band.1.f"].value == pytest.approx(400.0)
    # only the centre: q keeps
    q = chain.spec[1].q
    ui_bands.apply_fq(reg, 1, f=1000.0)
    assert chain.spec[1].f == 1000.0 and chain.spec[1].q == q
    # the params clamp
    ui_bands.apply_fq(reg, 1, f=1.0, q=99.0)
    assert (chain.spec[1].f, chain.spec[1].q) == (F_LO, Q_HI)


def _drag_edge_moves_one_edge_and_keeps_the_other(rig):
    lo, hi = 100.0, 400.0
    f, q = ui_bands.drag_edge(lo, hi, "lo", 50.0)
    assert edges(f, q) == pytest.approx((50.0, 400.0))
    f, q = ui_bands.drag_edge(lo, hi, "hi", 800.0)
    assert edges(f, q) == pytest.approx((100.0, 800.0))
    # dragged through the other edge: the band never flips — it narrows to
    # MIN_OCT about the fixed edge, which Q_HI then widens a little
    f, q = ui_bands.drag_edge(lo, hi, "lo", 1000.0)
    assert q == Q_HI and abs(math.log2(f / 400.0)) < 0.05
    f, q = ui_bands.drag_edge(lo, hi, "hi", 10.0)
    assert q == Q_HI and abs(math.log2(f / 100.0)) < 0.05
    # a narrow-enough range that Q_HI allows keeps the fixed edge exactly
    f, q = ui_bands.drag_edge(lo, hi, "lo", 380.0)
    assert edges(f, q) == pytest.approx((380.0, 400.0))


def _fit_box_clamps_to_the_params_ranges(rig):
    # the whole axis: wider than Q_LO allows, so the band is narrower than the box
    f, q = ui_bands.fit_box(20.0, 24000.0)
    assert q == Q_LO and F_LO <= f <= F_HI
    # a sliver (a drag with no height) pins Q at the top
    f, q = ui_bands.fit_box(1000.0, 1000.5)
    assert q == Q_HI and f == pytest.approx(1000.25, rel=1e-3)
    # off the axis: the centre clamps
    assert ui_bands.fit_box(1.0, 5.0)[0] == F_LO
    assert ui_bands.fit_box(30000.0, 40000.0)[0] == F_HI


def _fit_box_is_the_frequency_extent_either_way_up(rig):
    f, q = ui_bands.fit_box(60.0, 20.0)
    lo, hi = edges(f, q)
    assert lo == pytest.approx(20.0) and hi == pytest.approx(60.0)
    assert ui_bands.fit_box(20.0, 60.0) == (f, q)
    assert (f, q) == pytest.approx(centre_q(20.0, 60.0))


@pytest.mark.parametrize("case", [
    _apply_fq_writes_through_the_registry, _drag_edge_moves_one_edge_and_keeps_the_other,
    _fit_box_clamps_to_the_params_ranges, _fit_box_is_the_frequency_extent_either_way_up],
    ids=lambda f: f.__name__.strip("_"))
def test_the_band_editor_writes_only_through_band_f_and_q(rig, case):
    case(rig)


# ---------------------------------------------------------------- what the panel calls it

def test_the_band_group_is_called_the_analyzer_in_every_word(rig):
    assert (groupwords.group_word("band"), groupwords.group_title("band"),
            groupwords.group_part("band")) == ("analyzer", "analyzer tuning", "band")
    for other in ("view", "eye", ""):
        assert (groupwords.group_word(other), groupwords.group_title(other),
                groupwords.group_part(other)) == (other,) * 3
    for odd in (None, 3, 1.5, ["band"], ("band",), {"band": 1}, b"band"):
        for words in (groupwords.group_word, groupwords.group_title, groupwords.group_part):
            assert words(odd) == str(odd)
    # the saved keys stay what they were: the group is `band`, its ids `band.*`
    assert "band.0.f" in rig.reg and rig.reg["band.0.f"].group == "band"
    assert rig.reg.group_word("band") == "analyzer"
    imported = {n.module for n in ast.walk(ast.parse(Path(groupwords.__file__).read_text()))
                if isinstance(n, ast.ImportFrom) and n.module}
    assert not {m for m in imported if m == "hyperspace" or m.startswith("hyperspace.")}
    assert not [n for n in ast.walk(ast.parse(Path(groupwords.__file__).read_text()))
                if isinstance(n, ast.ImportFrom) and n.level]
