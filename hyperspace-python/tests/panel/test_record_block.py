"""The recorder's block on GRAPH's head (ui_record): the pad, its rail, and where it sits."""

from __future__ import annotations

import pytest

from hyperspace import ui_graph, ui_record, ui_tempo
from hyperspace.media import record

from ._3 import pane  # noqa: F401


class Recorder:
    """A recorder that starts and stops the moment it is asked."""

    def __init__(self):
        self.preset, self.audio = record.PRESETS[0], record.NO_SOUND
        self.on = False
        self.folder, self.src_size, self.work = "/movies", None, None
        self.fps, self.dropped, self.said, self.secs = 60.0, 0, "", 0.0

    @property
    def recording(self):
        return self.on

    def ask(self, on):
        self.on = bool(on)

    def choose(self, preset=None, audio=None):
        self.preset = record.preset_of(preset) if preset is not None else self.preset
        self.audio = audio if audio is not None else self.audio

    def elapsed(self):
        return self.secs if self.on else 0.0

    def line(self):
        return self.said

    def note(self, src=None):
        return ""


@pytest.fixture()
def rec(pane):  # noqa: F811
    r, d = pane
    r.panel.recorder = got = Recorder()
    record.register(r.reg, got)
    d.run(d.wait(2))
    return r, d, got


def test_nothing_is_drawn_without_a_recorder(pane):  # noqa: F811
    r, d = pane
    assert not ui_record.shown(r.panel) and ui_record.ON not in d.rects


def test_the_block_sits_left_of_the_clocks_from_the_heads_top(rec):
    _r, d, _got = rec
    pad, tap = d.rects[ui_record.ON], d.rects[ui_tempo.TAP]
    assert pad[1] == pytest.approx(tap[1]) and pad[3] == pytest.approx(tap[3])
    gap = ui_graph.TEMPO_GAP + 2 * ui_graph.CARD_PAD         # a card's edge each side of it
    assert d.rects[ui_record.PRESET][2] == pytest.approx(tap[0] - gap)
    assert pad[0] > d.rects["graph.canvas"][2]
    both = ui_graph.blocks_w((ui_record.BLOCK_W, ui_tempo.BLOCK_W))
    least = both + ui_graph.TEMPO_GAP + ui_graph.HEAD_ROWS_MIN
    assert ui_graph.blocks_beside(least, both) and not ui_graph.blocks_beside(least - 1, both)


def test_a_click_on_the_pad_starts_and_another_stops(rec):
    r, d, got = rec
    d.run(d.click(ui_record.ON), d.park())
    assert got.on
    assert r.panel.client.recorder()["recording"]
    d.run(d.click(ui_record.ON), d.park())
    assert not got.on


def test_the_rail_picks_the_preset_and_the_sound_and_is_shut_while_recording(rec):
    _r, d, got = rec
    hd = record.PRESETS[1].key
    d.run(d.click(ui_record.PRESET), d.wait(1))
    d.run(d.click(f"{ui_record.PRESET}.{hd}"), d.park())
    assert got.preset.key == hd
    d.run(d.click(ui_record.AUDIO), d.wait(1))
    assert f"{ui_record.AUDIO}.{record.NO_SOUND}" in d.rects
    d.run(d.click(f"{ui_record.AUDIO}.{record.NO_SOUND}"), d.park())
    got.on = True
    d.run(d.wait(1), d.click(ui_record.PRESET), d.wait(2))
    assert f"{ui_record.PRESET}.{hd}" not in d.rects


def test_the_red_pulses_once_a_second():
    assert ui_record.pulse(0.0) == pytest.approx(1.0) == pytest.approx(ui_record.pulse(3.0))
    assert ui_record.pulse(0.5) == pytest.approx(ui_record.PULSE_LOW)
    assert ui_record.PULSE_LOW < ui_record.pulse(0.25) < 1.0


def test_a_presets_shape_reads_as_its_ratio():
    assert [ui_record.ratio(p.size) for p in record.PRESETS] == ["9:16", "16:9"]


def _read(**over):
    return {"on": False, "line": "", "audio_label": "No sound", "dropped": 0, "fps": 59.6,
            "preset": {"fps": 60}, **over}


def test_the_corner_says_the_presets_frame_rate_then_the_one_the_file_gets():
    assert ui_record.corner_words(_read(fps=0.0)) == "60 fps"
    assert ui_record.corner_words(_read(on=True)) == "60 fps"
    assert ui_record.corner_words(_read(on=True, fps=48.2)) == "48 fps"


def test_the_line_leaves_out_what_the_pad_says_and_keeps_an_error_whole():
    assert ui_record.line_words(_read()) == "No sound"
    running = _read(on=True, line="REC reel 00:12 · 60 fps · h264_videotoolbox")
    assert ui_record.line_words(running) == "h264_videotoolbox"
    assert ui_record.line_words(_read(on=True, line="REC reel 00:01 · 60 fps")) == "No sound"
    assert ui_record.line_words(_read(line="saved /movies/reel.mp4 (00:12)")) == "saved 00:12"
    kept = "saved /here/reel.mp4 (00:12) — no folder"
    assert ui_record.line_words(_read(line=kept)) == kept
    failed = _read(on=True, line="error: disk full")
    assert ui_record.line_words(failed) == "error: disk full" and ui_record.trouble(failed)
