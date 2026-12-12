"""The effect strip while its effect is idle: its rows are dimmed only while a
switch holds it dark, and it gives a notice only for a cause that is not on
the strip."""

from __future__ import annotations

import pytest

from hyperspace import ui_fx
from hyperspace.surface import effects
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
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg["palette.1.on"].set(on)
        r.reg["palette.1.mix"].set_value(1.0)
        r.reg["shape.1.faces"].set(True)
        for pid, v in (mix or {}).items():
            r.reg[pid].set_value(v)
        if switch_off:
            r.reg[switch_off].set(False)
        d.run(d.wait(2))
        veils.clear()
        said.clear()
        d.run(d.wait(1))
    return bool(veils), set(said)


@pytest.mark.parametrize("where", [effects.UNREACHED, effects.UNFED])
def test_an_unwired_effect_has_no_notice_and_no_veil(tmp_path, monkeypatch, where):
    assert _veils(tmp_path, monkeypatch, where) == (False, set())


def test_an_effect_that_is_off_is_dimmed_with_no_notice(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, effects.UNREACHED, on=False) == (True, set())


def test_a_running_effect_has_no_line_and_no_veil(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, effects.RUN) == (False, set())


def test_an_effect_at_its_own_mix_0_has_no_notice_and_no_veil(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, effects.RUN, mix={"palette.1.mix": 0.0}) == (False, set())


def test_faces_off_holds_an_effect_on_the_faces_dark_with_a_notice_and_a_veil(
        tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, effects.FACES, switch_off="shape.1.faces") == (
        True, {"faces off"})


def test_no_switch_over_every_effect_holds_one_dark(tmp_path, monkeypatch):
    """Every effect runs at its own settings: nothing but its own switch, its wires and Faces can
    idle it."""
    assert set(ui_fx.IDLE) == {"faces off"}
    assert ui_fx.why_idle({"on": True, "mix": 1.0}) is None


def test_the_faces_on_chip_switches_the_faces_on(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_fx, "_where", lambda panel, name: [effects.FACES])
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg["palette.1.on"].set(True)
        r.reg["palette.1.mix"].set_value(1.0)
        r.reg["shape.1.faces"].set(False)
        d.run(d.wait(2))
        d.run(d.click("idle.shape.1.faces"), d.wait(2))
        assert r.reg["shape.1.faces"].base is True
