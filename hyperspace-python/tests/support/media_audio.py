"""Helpers for the media-audio tests: a synthesized clip writer (PyAV), a
bounded poll and a peak-frequency reader."""

import time
from pathlib import Path

import av
import numpy as np

from hyperspace.media import video

RATE = video.AUDIO_RATE


WAIT_S = 10.0   # every gate and poll waits this long at most: headroom for a loaded machine


def _write_clip(path: Path, *, seconds=3.0, arate=44100, acodec="pcm_s16le",
                tones=(440.0, 880.0), tone_at=None, video_too=True, offset_s=0.0,
                audio_offset_s=None, drop=None):
    """A clip with `tones` (Hz, one per channel; one tone = mono) in its
    audio and, unless `video_too` is False, a grey ramp of video. With
    `tone_at` = (t_s, hz) every channel switches to `hz` from `t_s` on.
    `offset_s` puts both streams' first pts that far after zero (a file
    whose timeline does not start at 0); `audio_offset_s` the audio's alone.
    `drop` = (from_s, to_s) leaves the audio frames starting in that span
    out of the file (a pts gap; only a .mkv keeps one)."""
    if audio_offset_s is None:
        audio_offset_s = offset_s
    fmt = "fltp" if acodec == "aac" else "s16"
    n = int(seconds * arate)
    t = np.arange(n) / arate
    planes = []
    for hz in tones:
        f = np.full(n, hz)
        if tone_at is not None:
            f[t >= tone_at[0]] = tone_at[1]
        planes.append(0.5 * np.sin(2 * np.pi * np.cumsum(f) / arate))
    with av.open(str(path), "w") as out:
        a = out.add_stream(acodec, rate=arate)
        a.layout = "stereo" if len(tones) == 2 else "mono"
        a.format = fmt
        if video_too:          # every stream before the first mux
            v = out.add_stream("libx264", rate=30)
            v.width, v.height, v.pix_fmt = 64, 48, "yuv420p"
            v.options = {"crf": "30", "preset": "ultrafast"}
        chunk = a.codec_context.frame_size or 1024
        aoff = round(audio_offset_s * arate)
        for i in range(0, n, chunk):
            if drop is not None and drop[0] <= i / arate < drop[1]:
                continue
            part = [p[i:i + chunk] for p in planes]
            if fmt == "fltp":
                arr = np.stack(part).astype(np.float32)
            else:
                arr = (np.stack(part, 1).reshape(1, -1) * 32767).astype(np.int16)
            fr = av.AudioFrame.from_ndarray(arr, format=fmt, layout=a.layout.name)
            fr.sample_rate = arate
            fr.pts = aoff + i
            fr.time_base = a.codec_context.time_base
            for p in a.encode(fr):
                out.mux(p)
        for p in a.encode():
            out.mux(p)
        if video_too:
            voff = round(offset_s * 30)
            for i in range(int(seconds * 30)):
                vf = av.VideoFrame.from_ndarray(np.full((48, 64, 3), (i * 2) % 256, np.uint8),
                                                format="rgb24")
                if offset_s or audio_offset_s:
                    vf.pts = voff + i
                    vf.time_base = v.codec_context.time_base
                for p in v.encode(vf):
                    out.mux(p)
            for p in v.encode():
                out.mux(p)
    return path


def _until(fn, timeout=WAIT_S):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.01)
    return None


def _peak_hz(samples: np.ndarray) -> float:
    """The loudest frequency in one channel of samples at RATE."""
    spec = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    return float(np.fft.rfftfreq(len(samples), 1.0 / RATE)[int(spec.argmax())])
