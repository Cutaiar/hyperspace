"""`tools/record_frames.py` reads a recording frame by frame and says each gap
in its timestamps and each run of frames that repeat the one before, as the
recorder's fill writes them for frames the engine missed."""

from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest

from tools import record_frames

av = pytest.importorskip("av")

W, H, FPS = 64, 48, 60


def _write(path, pts_and_picture):
    with av.open(str(path), "w", format="mp4") as out:
        vs = out.add_stream("libx264", rate=FPS)
        vs.width, vs.height, vs.pix_fmt = W, H, "yuv420p"
        vs.time_base = Fraction(1, FPS)
        vs.options = {"crf": "10", "preset": "ultrafast"}
        for pts, k in pts_and_picture:
            img = np.zeros((H, W, 3), np.uint8)
            img[:, :, 0] = (np.arange(W)[None, :] * 4 + k * 37) % 256      # moves every frame
            img[:, :, 1] = (np.arange(H)[:, None] * 5 + k * 11) % 256
            frame = av.VideoFrame.from_ndarray(img, format="rgb24")
            frame.pts = pts
            for packet in vs.encode(frame):
                out.mux(packet)
        for packet in vs.encode():
            out.mux(packet)


def test_a_whole_recording_says_none_missing(tmp_path):
    f = tmp_path / "whole.mp4"
    _write(f, [(k, k) for k in range(30)])
    rep = record_frames.read(f)
    assert rep.frames == 30 and rep.fps == FPS and not rep.gaps and not rep.repeats
    assert record_frames.main([str(f)]) == 0


def test_a_gap_and_a_filled_repeat_are_each_said_where_they_start(tmp_path, capsys):
    f = tmp_path / "missed.mp4"
    # frame 10's picture written again at 11 and 12 (the fill), then 3 slots never written
    frames = [(k, k) for k in range(11)] + [(11, 10), (12, 10)] + [(k, k) for k in range(16, 30)]
    _write(f, frames)
    rep = record_frames.read(f)
    assert rep.gaps == [(pytest.approx(13 / FPS), 3)]
    assert rep.repeats == [(pytest.approx(11 / FPS), 2)]
    assert record_frames.main([str(f)]) == 1
    out = capsys.readouterr().out
    assert "missing 3 frames in 1 gap, repeated 2 in 1 run" in out
