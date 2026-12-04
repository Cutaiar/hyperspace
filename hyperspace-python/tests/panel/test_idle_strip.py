"""The effect strip's veil: an idle effect's rows are dimmed for the reasons a
switch mends, and never because of where it is wired or a mix at 0."""

from __future__ import annotations

import pytest

from hyperspace import ui_fx
from panel._1 import strip


def _veils(tmp_path, monkeypatch, where: str, on: bool = True,
           mix: dict | None = None) -> tuple[bool, set[str]]:
    """Whether a frame of Palette's strip, wired to end in `where`, draws a
    veil, and the reasons it gives for being idle. `mix` sets mix params
    (by id) away from 1."""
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
        for pid, v in (mix or {}).items():
            r.reg[pid].set_value(v)
        d.run(d.wait(2))
        veils.clear()
        said.clear()
        d.run(d.wait(1))
    return bool(veils), set(said)


@pytest.mark.parametrize("where", [ui_fx.UNREACHED, ui_fx.UNFED])
def test_an_unwired_effect_says_so_and_keeps_its_rows_at_full_strength(tmp_path, monkeypatch,
                                                                      where):
    assert _veils(tmp_path, monkeypatch, where) == (False, {where})


def test_an_unwired_effect_that_is_off_is_dimmed_as_any_off_effect(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, ui_fx.UNREACHED, on=False) == (True, {"off"})


def test_a_running_effect_has_no_line_and_no_veil(tmp_path, monkeypatch):
    assert _veils(tmp_path, monkeypatch, ui_fx.RUN) == (False, set())


@pytest.mark.parametrize("pid, why", [("fx.palette.mix", "mix 0"), ("fx.mix", "fx mix 0")])
def test_an_effect_mixed_to_zero_says_so_and_keeps_its_rows_at_full_strength(
        tmp_path, monkeypatch, pid, why):
    assert _veils(tmp_path, monkeypatch, ui_fx.RUN, mix={pid: 0.0}) == (False, {why})
