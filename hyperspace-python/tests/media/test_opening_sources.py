"""Opening a source from an id: any id a slot names becomes a source, and one
that cannot be opened is black with a status that says why, never a raise."""

from __future__ import annotations

import re
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image
from support.media_channels import EIGHT, FakeOpener, FakeSource, Here

from hyperspace.media import adapters, ids, source, still, video
from hyperspace.media.channels import MediaState
from hyperspace.media.panel import GRAPH
from hyperspace.media.source import MISSING


def state(*files, **kw):
    op = FakeOpener(**kw)
    return MediaState(Here(*files), opener=op, letters=EIGHT), op


class _Resolver:
    def __init__(self, path=None):
        self._path = path

    def path(self, sid):
        return self._path

    def live(self, sid):
        return None


def _write_clip(path: Path, seconds=3, w=320, h=240, fps=30):
    with av.open(str(path), "w") as out:
        s = out.add_stream("libx264", rate=fps)
        s.width, s.height, s.pix_fmt = w, h, "yuv420p"
        s.options = {"crf": "10", "g": "30"}
        for i in range(seconds * fps):
            arr = np.full((h, w, 3), min(255, i * 2), np.uint8)
            for p in s.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")):
                out.mux(p)
        for p in s.encode():
            out.mux(p)


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    p = tmp_path_factory.mktemp("clips") / "ramp.mp4"
    _write_clip(p)
    return p


@pytest.mark.parametrize("sid, want, is_file", [
    ("shared:loops/a.mp4", ids.SourceId("shared", "loops/a.mp4"), True),
    ("ndi:RIG (Arena)", ids.SourceId("ndi", "RIG (Arena)"), False),
    (GRAPH, ids.SourceId("panel", "graph"), False),
    ("nope", None, None),
    ("bogus:x", None, None),
    ("canvas:graph", None, None),
])
def test_an_id_parses_to_its_kind_and_a_bad_one_is_refused_by_name(sid, want, is_file):
    if want is None:
        with pytest.raises(ValueError, match=re.escape(sid)):
            ids.parse(sid)
        return
    parsed = ids.parse(sid)
    assert parsed == want
    assert parsed.kind in ids.KINDS
    assert (parsed.kind in ids.FILE_KINDS) is is_file


@pytest.mark.parametrize("name", ["a.png", "a.mp4", "a.xyz"])
def test_each_file_id_opens_as_its_kind_and_an_unsupported_one_is_an_error(
        name, tmp_path, request):
    if name.endswith(".png"):
        p = tmp_path / name
        Image.new("RGB", (4, 4)).save(p)
    elif name.endswith(".mp4"):
        p = request.getfixturevalue("clip")
    else:
        p = tmp_path / name
        p.write_text("x")
    s = adapters.open_source("file:" + str(p), _Resolver(p))
    try:
        if name.endswith(".png"):
            assert isinstance(s, still.StillSource)
        elif name.endswith(".mp4"):
            assert isinstance(s, video.VideoSource)
        else:
            assert s.status == "error: unsupported"
    finally:
        s.close()


@pytest.mark.parametrize("sid", ["shared:gone.png", "local:gone.png"])
def test_an_empty_slot_is_empty_and_an_id_nobody_has_is_black_and_missing(sid):
    m, op = state()
    m.poll(1 / 60, 0.0)
    assert m.frame("a") is None and m.status("a") == "empty" and op.opens == 0
    m.assign("a", 0, sid)
    m.poll(1 / 60, 0.1)
    assert m.frame("a") is None and m.status("a") == MISSING
    assert m.playhead("a") is None
    s = adapters.open_source(sid, _Resolver(None))
    assert s.status == source.MISSING and s.latest() is None


def test_a_source_whose_open_raises_is_an_error_not_a_crash():
    class Bad(FakeSource):
        def open(self):
            raise OSError("no")
    m = MediaState(Here("shared:x.png"), opener=lambda sid, r: Bad(sid, FakeOpener()), letters=EIGHT)
    m.assign("a", 0, "shared:x.png")
    m.poll(1 / 60, 0.0)
    assert m.status("a").startswith("error:") and m.frame("a") is None


@pytest.mark.parametrize("where", ["step", "freeze"])
def test_a_source_that_raises_while_stepped_or_frozen_is_an_error_and_the_others_go_on(where):
    class Bad(FakeSource):
        def want(self, t):
            raise RuntimeError("step")

        def latest(self):
            raise RuntimeError("freeze")

    def opener(sid, resolver):
        if sid == "shared:bad":
            if where == "step":
                return Bad(sid, op, timed=True, duration=10.0, kind="video")
            return Bad(sid, op, kind="camera")
        return FakeSource(sid, op)

    op = FakeOpener()
    m = MediaState(Here("shared:bad", "shared:ok.png"), opener=opener, letters=EIGHT)
    m.assign("a", 0, "shared:bad")
    m.assign("b", 0, "shared:ok.png")
    m.channels["a"].rate = 0.0 if where == "freeze" else 1.0
    for k in range(3):
        m.poll(1 / 60, k / 60)
    assert m.status("a").startswith("error:")
    assert m.frame("a") is None
    assert m.frame("b") is m.channels["b"].source.frame
    assert m.status("b") == source.READY
