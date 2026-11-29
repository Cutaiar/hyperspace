"""Plan 65: GRAPH's effect picker (`ui_effect_picker`), in place of the
nested effects ▸ submenu.

Driven like a person drives it (`tests/ui_driver.py`: the mouse and the
keys through imgui's queue, each control found by its id) on the headless
GRAPH page: the right-click picker's **effects…** opens it; a click on a
tile lands the very graph the menu's row landed — the same section, the
same place, unwired — and a cable's **insert ▸ effects…** splices it in as
the menu did; the search keeps the tiles whose label or tip answer; the
canvas under it is swallowed (`ui_graph._menu_up`); and nothing about it is
saved."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from test_ui_shell import frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from ui_driver import Driver

from hyperspace import ui_effect_picker as fxpick
from hyperspace import ui_graph

AT = (140.0, 60.0)


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _driver(rig, monkeypatch) -> Driver:
    d = Driver(step=lambda: frame(rig.panel, "graph"))
    d.record(monkeypatch.setattr)
    return d


def _open(rig, d: Driver, mode="add", at=AT, cable=None) -> dict:
    st = ui_graph._state(rig.panel)
    fxpick.open_picker(st, mode, at, cable)
    d.run(d.wait(2))
    assert fxpick.state(st)["up"]
    return st


# ---------------------------------------------------------------- the menus


# ---------------------------------------------------------------- the same graph as the menu


# ---------------------------------------------------------------- search, hover, keys


# ---------------------------------------------------------------- the pieces

def test_the_tiles_are_big_and_fit_the_window():
    assert fxpick.TILE_W >= 160 and fxpick.TILE_H >= 120      # a trackpad on stage
    assert fxpick.columns(10.0) == 1
    assert fxpick.columns(6 * fxpick.TILE_W + 5 * fxpick.GAP) == 6
    assert fxpick.columns(1e6) == fxpick.MAX_COLS


def test_enter_prefers_a_label_to_a_tip():
    S = lambda n, label, tip, order: NS(name=n, label=label, tip=tip, order=order, family="")
    specs = [S("prism", "Prism", "Light waves split", 41), S("wave", "Wave", "", 27),
             S("acid", "Acid", "", 10)]
    assert fxpick.first_match(specs, "wave") == "wave"
    assert fxpick.first_match(specs, "light") == "prism"
    assert fxpick.first_match(specs, "") == "acid"
    assert fxpick.first_match(specs, "zzz") is None


def test_a_file_with_no_spec_still_gets_a_tile():
    got = fxpick.specs_of(["wave", "mystery"], {"wave": type("S", (), {"name": "wave"})()})
    assert [s.name for s in got] == ["wave", "mystery"] and got[1].label == "mystery"
