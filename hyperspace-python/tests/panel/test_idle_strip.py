"""The effect strip while its effect is idle: its rows are dimmed only while a
switch holds it dark, and it gives a notice only for a cause that is not on
the strip."""

from __future__ import annotations

import pytest

from hyperspace import ui_fx
from panel._1 import strip


def _veils(tmp_path, monkeypatch, where: str, on: bool = True, mix: dict | None = None,
           switch_off: str | None = None) -> tuple[bool, set[str]]:
    """Whether a frame of Palette's strip, wired to end in `where`, draws a
    veil, and the reasons it gives a notice for. `mix` sets mix params
    (by id) away from 1; `switch_off` names a switch to turn off."""
    veils, said = [], []
    monkeypatch.setattr(ui_fx, "_where", lambda panel, name: [where])
    monkeypatch.setattr(ui_fx, "_dim", lambda lo, hi: veils.append((lo, hi)))
    real = ui_fx._idle_line
    monkeypatch.setattr(ui_fx, "_idle_line",
                        lambda panel, name, why: (said.append(why), real(panel, name, why))[1])
    with strip(tmp_path, monkeypatch, "palette") as (r, d, _st):
        r.reg["fx.on"].set(True)
        r.reg["fx.mix"].set_value(1.0)
        r.reg["fx.palette.on"].set(on)
        r.reg["fx.palette.mix"].set_value(1.0)
        r.reg["view.faces"].set(True)
        for pid, v in (mix or {}).items():
            r.reg[pid].set_value(v)
        if switch_off:
            r.reg[switch_off].set(False)
        d.run(d.wait(2))
        veils.clear()
        said.clear()
        d.run(d.wait(1))
    return bool(veils), set(said)


@pytest.mark.parametrize("where", [ui_fx.UNREACHED, ui_fx.UNFED])
def test_an_unwired_effect_has_no_notice_and_no_veil(tmp_path, monkeypatch, where):
    assert _veils(tmp_path, monkeypatch, where) == (False, set())


def test_an_effect_that_is_off_is_dimmed_with_no_notice(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, ui_fx.UNREACHED, on=False) == (True, set())


def test_a_running_effect_has_no_line_and_no_veil(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, ui_fx.RUN) == (False, set())


def test_an_effect_at_its_own_mix_0_has_no_notice_and_no_veil(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, ui_fx.RUN, mix={"fx.palette.mix": 0.0}) == (False, set())


def test_fx_mix_at_0_gives_a_notice_and_no_veil(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, ui_fx.RUN, mix={"fx.mix": 0.0}) == (False, {"fx mix 0"})


@pytest.mark.parametrize("pid, where, why", [("fx.on", ui_fx.RUN, "bypassed"),
                                             ("view.faces", ui_fx.FACES, "faces off")])
def test_a_switch_elsewhere_that_holds_it_dark_gives_a_notice_and_a_veil(
        tmp_path, monkeypatch, pid, where, why):
    assert _veils(tmp_path, monkeypatch, where, switch_off=pid) == (True, {why})
