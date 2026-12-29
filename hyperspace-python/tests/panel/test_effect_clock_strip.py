"""An effect's strip: the mix is a vertical fader beside the controls every effect
shares, the description sits behind a mark, and a timed effect's clock shows the
one control its mode reads."""

from __future__ import annotations

from contextlib import contextmanager

from imgui_bundle import imgui
from support.ui_shell import build_rig, pattern_frame
from ui_driver import Driver

from hyperspace.modspec import CLOCK_MODES
from panel._1 import shape_pane, strip

FREE, TEMPO, BY_LFO = range(len(CLOCK_MODES))


def test_the_mix_is_a_vertical_fader_that_drags_from_the_bottom(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "kaleido.1") as (r, d, _st):
        x0, y0, x1, y1 = d.rect("kaleido.1.mix")
        assert y1 - y0 > 2 * (x1 - x0)
        bx0 = d.rect("kaleido.1.blend")[0]
        assert x1 < bx0             # left of the shared controls, not the effect's own
        assert d.rect("kaleido.1.segments")[1] > y1
        x, mid = (x0 + x1) / 2, (y0 + y1) / 2

        def drag():
            yield from d.move((x, y0 + 8))
            yield from d.press(True)
            yield from d.move((x, mid), 8)
            yield from d.press(False)

        d.run(drag())
        assert 0.3 < r.reg["kaleido.1.mix"].base < 0.7


def test_shift_drags_the_mix_a_tenth_as_far(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "kaleido.1") as (r, d, _st):
        r.reg["kaleido.1.mix"].set(0.5)
        d.run(d.wait(2))
        _, y0, _, y1 = d.rect("kaleido.1.mix")
        d.run(d.turn("kaleido.1.mix", -(y1 - y0) / 2, fine=True))
        assert 0.4 < r.reg["kaleido.1.mix"].base < 0.5


def test_a_timed_effect_shows_the_control_its_clock_reads(tmp_path, monkeypatch):
    own = ("kaleido.1.speed", "kaleido.1.division", "kaleido.1.lfo")
    with strip(tmp_path, monkeypatch, "kaleido.1") as (r, d, _st):
        for mode, shown in zip((FREE, TEMPO, BY_LFO), own, strict=True):
            r.reg["kaleido.1.clock"].set(mode)
            d.run(d.wait(3))
            assert [p for p in own if p in d.rects] == [shown]


def test_a_still_effect_has_no_clock(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "bloom.1") as (_r, d, _st):
        assert "bloom.1.mix" in d.rects
        assert "bloom.1.clock" not in d.rects and "bloom.1.speed" not in d.rects


def test_the_shapes_clock_shows_a_knob_for_the_control_it_reads(tmp_path, monkeypatch):
    own = ("shape.1.speed", "shape.1.division", "shape.1.lfo")
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        for mode, shown in zip((FREE, TEMPO, BY_LFO), own, strict=True):
            r.reg["shape.1.clock"].set(mode)
            d.run(d.wait(3))
            assert [p for p in own if p in d.rects] == [shown]
        r.reg["shape.1.clock"].set(TEMPO)
        d.run(d.wait(3))
        was = r.reg["shape.1.division"].base
        d.run(d.turn("shape.1.division", 60), d.wait(2))
        assert r.reg["shape.1.division"].base != was
        assert isinstance(r.reg["shape.1.division"].base, int)


def test_a_patterns_speed_is_the_clock_rows_knob_beside_the_dropdown(tmp_path, monkeypatch):
    with pattern_pane(tmp_path, monkeypatch) as (r, d):
        _, cy0, cx1, cy1 = d.rect("pattern.1.clock")
        kx0, ky0, _, ky1 = d.rect("pattern.1.mod.3")
        assert cx1 < kx0 and ky0 < cy1 and ky1 > cy0      # side by side
        assert d.rect("pattern.1.mod.0")[1] > ky1          # not down among the inputs
        r.reg["pattern.1.clock"].set(TEMPO)
        d.run(d.wait(3))
        assert "pattern.1.mod.3" not in d.rects and "pattern.1.division" in d.rects


@contextmanager
def pattern_pane(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 2400)
        d = Driver(step=lambda: pattern_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(6))
        yield r, d
