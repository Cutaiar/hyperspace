# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The AUDIO page on the panel's client: a track picked in the file dialog
plays by ``play_file`` and the page reads it back, and a dialog that would
not open says why on the status line."""

from __future__ import annotations

import numpy as np
import soundfile as sf
from support.audio import fake_sd  # noqa: F401
from support.ui_shell import build_rig, page_frame

from hyperspace import ui_client


class _Picked:
    def __init__(self, path):
        self.path = path

    def ready(self):
        return True

    def result(self):
        return [str(self.path)]


def _track(tmp_path):
    sr = 22_050
    t = np.arange(sr) / sr
    path = tmp_path / "tone.wav"
    sf.write(path, np.sin(2 * np.pi * 220 * t) * 0.5, sr)
    return path


def test_a_picked_track_plays_and_the_page_reads_it(tmp_path, fake_sd):
    with build_rig(tmp_path) as r:
        r.panel._file_dialog = _Picked(_track(tmp_path))        # the dialog has answered
        page_frame(r.panel, "audio")                        # the pick is sent
        page_frame(r.panel, "audio")                        # …and lands
        said = ui_client.of(r.panel).audio_source()
        assert said is not None and said["mode"] == "file" and said["label"] == "tone.wav"


def test_a_dialog_that_would_not_open_says_why_on_the_status_line(tmp_path, monkeypatch):
    from hyperspace import ui
    with build_rig(tmp_path) as r:
        r.panel.dialog_error = "no file dialog on this Mac"
        monkeypatch.setattr(r.panel, "open_file_dialog", lambda *a: None)
        real = ui.button
        monkeypatch.setattr(ui, "button", lambda label, *a, **k: (
            label == "Load track" or real(label, *a, **k)))
        page_frame(r.panel, "audio")
        assert ui_client.of(r.panel).warning == "no file dialog on this Mac"
