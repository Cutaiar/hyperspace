"""Live media feeds: the shared `LiveSource` / `LiveKind` over a fake reader
and a fake clock, then NDI, Syphon and the cameras on the device registry,
and loopbacks through the real libraries where they import."""

from __future__ import annotations

import contextlib
import gc
import json
import os
import sys
import threading
import time
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.media_channels import EIGHT
from support.media_live import _gl_context
from support.programs import source_program

from hyperspace import app, camerasource, deviceentry, devices, feedsource, ndisource
from hyperspace.camerasource import PERMISSION
from hyperspace.media import live
from hyperspace.media.camera import CameraKind
from hyperspace.media.channels import MediaState
from hyperspace.media.ndi import NdiKind
from hyperspace.media.source import LOST, READY
from hyperspace.media.syphon import SyphonKind
from tools.local_source import LocalHub


class Clock:
    def __init__(self, t: float = 100.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class FakeReader:
    """Frames while `on`; counts opens and closes."""

    def __init__(self):
        self.on = True
        self.opens = self.closes = self.reads = 0

    def open(self):
        self.opens += 1

    def read(self):
        self.reads += 1
        return np.full((4, 6, 3), 200, np.uint8) if self.on else None

    def close(self):
        self.closes += 1


def until(cond, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def quiet_reads(reader: FakeReader) -> None:
    """Wait until the source thread is past any read that made a frame."""
    n = reader.reads
    until(lambda: reader.reads > n + 2)


# ---- the source ----



def hub_of(kind: str, looker) -> LocalHub:
    """The engine's hub with that kind's program in it, in this process, each feed stepped with it."""
    return LocalHub(f"feeds:{kind}", lambda wire, more: feedsource.Feeds(
        kind, looker, lambda name: wire if name == f"feeds:{kind}" else more(name), threads=False))


class FakeKind(live.LiveKind):
    kind = "fake"
    lib = "fake"

    def __init__(self, *a, found=None, sleep=0.0, **kw):
        super().__init__(*a, **kw)
        self.found = dict(found if found is not None else {"ndi:X": "X"})
        self.sleep = sleep
        self.readers: dict[str, FakeReader] = {}
        self.threads: list[str] = []

    def discover(self):
        self.threads.append(threading.current_thread().name)
        time.sleep(self.sleep)
        return self.found

    def source(self, sid):
        r = self.readers[sid] = FakeReader()
        return live.LiveSource(sid, r, kind="ndi", clock=self.clock)


def test_a_live_feed_is_shared_and_let_go_five_seconds_after_the_last_holder():
    clk = Clock()
    k = FakeKind("ndi", {}, clock=clk)
    k.open()
    try:
        k._scan()
        src = k.media_sources()["ndi:X"]
        r = k.readers["ndi:X"]
        src.open()                        # a channel puts it on…
        assert until(lambda: src.latest() is not None)
        src.close()                       # …and takes it off
        clk.t += live.RELEASE_S - 0.1
        k.poll(0.016, 0.0)
        assert src.running and r.closes == 0
        src.open()                        # back within 5 s: the same connection
        src.close()
        clk.t += live.RELEASE_S - 0.1
        k.poll(0.016, 0.0)
        assert src.running and r.opens == 1
        clk.t += 0.2
        k.poll(0.016, 0.0)                # nobody for 5 s: let go, joined on the pool
        assert not src.running
        assert until(lambda: r.closes == 1)
        assert not any(t.name == "media-live-ndi:X" for t in threading.enumerate()
                       if t.is_alive())
        src.open()                        # asked for again: a fresh connection
        assert until(lambda: r.opens == 2 and src.latest() is not None)
    finally:
        k.close()
    assert r.closes == 2


def test_feeds_reach_a_channel_through_the_resolver(monkeypatch):
    clk = Clock()
    a = FakeKind("ndi", {}, clock=clk)
    b = FakeKind("ndi2", {}, found={"ndi:X": "X", "ndi:Y": "Y"}, clock=clk)
    off = FakeKind("ndi3", {}, found={"ndi:Z": "Z"}, clock=clk)
    reg = devices.DeviceRegistry(devices=[a, b, off])
    for d in (a, b):
        reg._open(d)
        d._scan()
    off.open()
    off._scan()                           # found, but the registry never opened it
    feeds = reg.media_feeds()
    assert list(feeds) == ["ndi:X", "ndi:Y"]
    assert feeds["ndi:X"] is a.media_sources()["ndi:X"]   # the first device's
    r = app.MediaResolver(SimpleNamespace(path=lambda sid: None), reg)
    assert r.live("ndi:Y") is b.media_sources()["ndi:Y"] and r.live("ndi:Z") is None
    assert app.MediaResolver(SimpleNamespace()).live("ndi:X") is None   # no registry yet

    # a channel puts ndi:X on: the shared source opens and shows frames
    ms = MediaState(r, letters=EIGHT)
    ms.assign("a", 0, "ndi:X")
    ms.assign("b", 0, "ndi:W")            # not on the network
    ms.poll(0.016, 0.0)
    src = feeds["ndi:X"]
    assert ms.channels["a"].source is src and src.held == 1
    assert until(lambda: ms.frame("a") is not None)
    assert ms.status("a") == READY and ms.missing() == ["ndi:W"]
    ms.close()
    assert src.held == 0
    reg.close()
    off.close()
    assert not src.running and reg.media_feeds() == {}


def test_a_feed_that_stops_holds_one_second_then_is_lost():
    clk, r = Clock(), FakeReader()
    src = live.LiveSource("ndi:X", r, kind="ndi", clock=clk)
    src.open()
    try:
        assert until(lambda: src.latest() is not None)
        f = src.latest()
        assert f.size == (6, 4) and f.pixels[0, 0, 3] == 255 and src.status == READY
        r.on = False                      # the sender stops
        quiet_reads(r)
        last = src.latest()
        clk.t = last.t + 0.5
        assert src.latest() is last and src.status == READY      # held
        clk.t = last.t + live.HOLD_S
        assert src.latest() is last
        clk.t = last.t + live.HOLD_S + 0.01
        assert src.latest() is None and src.status == LOST       # then black
        assert not src.timed and src.duration == 0.0
    finally:
        src.shut()


def test_a_feed_that_resumes_is_ready_with_no_reopen():
    clk, r = Clock(), FakeReader()
    src = live.LiveSource("ndi:X", r, kind="ndi", clock=clk)
    src.open()
    try:
        assert until(lambda: src.latest() is not None)
        r.on = False
        quiet_reads(r)
        clk.t += 5.0
        assert src.status == LOST and src.latest() is None
        n = src._n
        r.on = True                       # back on the network
        assert until(lambda: src.latest() is not None and src._n > n)
        assert src.status == READY
        assert r.opens == 1 and r.closes == 0     # never reconnected
    finally:
        src.shut()
    assert r.closes == 1


def test_a_reader_that_raises_is_reopened(monkeypatch):
    monkeypatch.setattr(live, "RETRY_S", 0.01)
    clk = Clock()

    class Flaky(FakeReader):
        def read(self):
            if self.opens == 1:
                raise OSError("wire pulled")
            return super().read()

    r = Flaky()
    src = live.LiveSource("camera:C", r, kind="camera", clock=clk)
    src.open()
    try:
        assert until(lambda: r.opens >= 2 and src.latest() is not None)
        assert src.status == READY and r.closes >= 1
    finally:
        src.shut()


def test_discovery_runs_off_the_frame_thread_every_two_seconds():
    k = FakeKind("ndi", {}, sleep=0.5)
    k.open()
    try:
        gc.disable()            # a collection of earlier tests' garbage is no cost of poll's
        try:
            t = time.perf_counter()
            k.poll(0.016, 0.0)
            spent = time.perf_counter() - t
        finally:
            gc.enable()
        assert spent < 0.010
        assert k.media_sources() == {} and k.status == "lost"
        assert until(lambda: "ndi:X" in k.media_sources())
        assert k.threads and all(n.startswith("media-pool") for n in k.threads)
        assert k.status == "connected — 1 feed" and k.last == "ndi:X"
        k.poll(0.016, 1.0)                # under SCAN_S: no second scan
        k.poll(0.016, 2.5)
        assert until(lambda: len(k.threads) == 2)
    finally:
        k.close()


def test_a_held_feed_that_vanishes_is_kept_and_found_again():
    clk = Clock()
    k = FakeKind("ndi", {}, clock=clk)
    k.open()
    try:
        k._scan()
        src = k.media_sources()["ndi:X"]
        src.open()
        k.found = {}                      # the sender quit
        k._scan()
        assert k.media_sources() == {} and k.status == "lost"
        k.poll(0.016, 0.0)
        k.found = {"ndi:X": "X"}          # and came back
        k._scan()
        assert k.media_sources()["ndi:X"] is src
    finally:
        k.close()


def test_a_channel_follows_its_device_remade_by_a_config_edit(monkeypatch):
    """An edit to the entry (extra_ips added) closes the device and opens a
    new one with new source objects; a channel holding the old one picks up
    the new one at its next recheck, with no slot switch."""
    real = devices.kinds
    monkeypatch.setattr(devices, "kinds", lambda: {**real(), "fake": FakeKind})
    entry = {"role": "net", "kind": "fake", "enabled": True}
    reg = devices.DeviceRegistry([entry])
    reg.open_all()
    first = reg.get("net")
    first._scan()
    ms = MediaState(app.MediaResolver(SimpleNamespace(path=lambda sid: None), reg), letters=EIGHT)
    ms.assign("a", 0, "ndi:X")
    ms.poll(0.016, 0.0)
    old = ms.channels["a"].source
    assert old is first.media_sources()["ndi:X"]
    assert until(lambda: ms.frame("a") is not None)

    assert reg.apply([{**entry, "extra_ips": ["10.0.0.7"]}])     # closed and made again
    second = reg.get("net")
    assert second is not first and not old.running
    second._scan()
    ms.poll(0.016, 0.5)                   # before the recheck: still the old one
    assert ms.channels["a"].source is old
    ms.poll(0.016, 0.5 + 1.0)             # channels.RECHECK_S later
    new = ms.channels["a"].source
    assert new is second.media_sources()["ndi:X"] and new is not old and new.held == 1
    assert until(lambda: ms.frame("a") is not None) and ms.status("a") == READY
    assert ms.drain(2.0) and old.held == 0       # the old one went through the closer

    # a feed that has only gone (not remade) stays held, to be found again
    second.found = {}
    second._scan()
    ms.poll(0.016, 3.0)
    assert ms.channels["a"].source is new
    ms.close()
    reg.close()


def test_a_missing_library_is_an_error_status_and_lists_nothing(monkeypatch):
    with contextlib.suppress(ImportError):      # whole before it is hidden, whoever is importing it
        import syphon  # noqa: F401
    for name, cls, looker in (("cyndilib", NdiKind, ndisource.Senders), ("syphon", SyphonKind, None),
                              ("AVFoundation", CameraKind, camerasource.Cameras)):
        monkeypatch.setitem(sys.modules, name, None)       # import raises ImportError
        k = cls(cls.kind, {}, devices.Context(sources=hub_of(cls.kind, looker()) if looker else None))
        k.open()
        try:
            k._scan()
            k._scan()                          # (asked, then answered)
            assert k.status == f"error: {name} not installed", name
            assert k.media_sources() == {}
        finally:
            k.close()


def test_an_open_live_kind_takes_the_pointer():
    """A live kind is its own io once open, so `Base.point` must not hand the
    pointer on to `self.io` (itself): no recursion."""
    k = FakeKind("ndi", {})
    k.open()
    try:
        ptr = object()
        k.point(ptr, None)
        assert k.pointer is ptr
    finally:
        k.close()


def test_the_live_kinds_are_registry_kinds_that_feed_nothing():
    kinds = devices.kinds()
    assert (kinds["ndi"], kinds["syphon"], kinds["camera"]) == (NdiKind, SyphonKind, CameraKind)
    for cls in (NdiKind, SyphonKind, CameraKind):
        assert cls.feeds == () and cls.schemes == ()
    cfg_entries, problems, _ = deviceentry.checked(
        [{"role": "ndi", "kind": "ndi"}, {"role": "cam", "kind": "camera"}], Path("."))
    assert problems == []
    assert cfg_entries == [{"role": "ndi", "kind": "ndi", "enabled": True, "extra_ips": []},
                           {"role": "cam", "kind": "camera", "enabled": True}]


def test_ndi_senders_become_stream_ids_and_two_hosts_keep_full_names():
    assert ndisource.ids_for(["STUDIO (RIG)", "LAPTOP (Arena)"]) == {
        "RIG": "STUDIO (RIG)", "Arena": "LAPTOP (Arena)"}
    # one stream name on two hosts: each by its full name
    assert ndisource.ids_for(["A (Out)", "B (Out)"]) == {"A (Out)": "A (Out)", "B (Out)": "B (Out)"}


def test_ndi_extra_ips_are_written_to_the_apps_config_before_cyndilib(monkeypatch, tmp_path):
    seen = {}

    class Finder:
        def __init__(self):
            seen["dir"] = os.environ.get("NDI_CONFIG_DIR")

        def set_change_callback(self, cb):
            pass

        def open(self):
            pass

        def get_source_names(self):
            return ["FAR (Resolume)"]

        def close(self):
            seen["closed"] = True

    monkeypatch.setitem(sys.modules, "cyndilib", SimpleNamespace(Finder=Finder))
    monkeypatch.delenv("NDI_CONFIG_DIR", raising=False)
    k = NdiKind("ndi", {"extra_ips": ["192.168.1.50", "10.0.0.7"]},
                devices.Context(home=tmp_path, sources=hub_of("ndi", ndisource.Senders())))
    k.open()
    try:
        k._scan()
        k._scan()
        folder = tmp_path / "ndi"
        assert seen["dir"] == str(folder)
        doc = json.loads((folder / ndisource.CONFIG_NAME).read_text())
        assert doc == {"ndi": {"networks": {"ips": "192.168.1.50,10.0.0.7"}}}
        assert k.status == "connected — 1 feed; extra_ips via NDI config (unverified)"
        assert list(k.media_sources()) == ["ndi:Resolume"]
    finally:
        k.close()
    assert seen["closed"]
    # no extra_ips: no file, the user's own NDI config left alone
    monkeypatch.delenv("NDI_CONFIG_DIR", raising=False)
    k = NdiKind("ndi", {}, devices.Context(home=tmp_path / "other", sources=hub_of("ndi", ndisource.Senders())))
    k.open()
    k._scan()
    k._scan()
    k.close()
    assert "NDI_CONFIG_DIR" not in os.environ and not (tmp_path / "other").exists()


@pytest.mark.live
def test_a_real_ndi_sender_is_received_as_rgba(tmp_path):
    running = source_program(tmp_path, "hyperspace.ndisource")
    cl = pytest.importorskip("cyndilib")
    w, h = 160, 90
    snd = cl.Sender("RIG")
    vf = cl.VideoSendFrame()
    vf.set_resolution(w, h)
    vf.set_frame_rate(Fraction(30, 1))
    vf.set_fourcc(cl.FourCC.BGRA)
    snd.set_video_frame(vf)
    img = np.zeros((h, w, 4), np.uint8)
    img[..., 2], img[..., 3] = 220, 255          # BGRA: red
    stop = threading.Event()

    def send():
        while not stop.is_set():
            snd.write_video(img.ravel())         # clocked to 30 fps

    snd.open()
    th = threading.Thread(target=send, daemon=True)
    th.start()
    # (by its address, so it is found with no service announcing it)
    k = NdiKind("ndi", {"extra_ips": ["127.0.0.1"]}, devices.Context(home=tmp_path, sources=running.hub))
    k.open()
    try:
        t0 = time.monotonic()
        while "ndi:RIG" not in k.media_sources() and time.monotonic() - t0 < 15.0:
            k.poll(0.016, time.monotonic())
            time.sleep(0.016)
        src = k.media_sources().get("ndi:RIG")
        assert src is not None, k.media_sources()
        src.open()
        assert until(lambda: src.latest() is not None, 3.0), src.status
        f = src.latest()
        assert f.size == (w, h) and src.status == READY
        r, g, b, a = (int(v) for v in f.pixels[h // 2, w // 2])
        assert r > 180 and g < 40 and b < 40 and a == 255    # RGBA, no swizzle
        src.close()
    finally:
        stop.set()
        th.join(2.0)
        t = time.monotonic()
        k.close()
        assert time.monotonic() - t < 2.0
        snd.close()
        running.close()


@pytest.mark.live
def test_a_real_syphon_server_is_read_without_upload(gl_window_ok):
    syphon = pytest.importorskip("syphon")
    made = _gl_context()
    if made is None:
        pytest.skip("no GL context")
    glfw, win, ctx = made
    w, h = 64, 32
    tex = ctx.texture((w, h), 4)
    fbo = ctx.framebuffer([tex])
    fbo.use()
    # not one colour: a read of the wrong texture must not pass
    # (a bind as 2D failed and read the last 2D texture, this red)
    ctx.clear(1.0, 0.0, 0.0, 1.0, viewport=(0, 0, w // 2, h))          # left: red
    ctx.clear(0.0, 0.0, 1.0, 1.0, viewport=(w // 2, 0, w - w // 2, h))  # right: blue
    ctx.clear(0.0, 1.0, 0.0, 1.0, viewport=(0, 0, w, h // 4))           # the bottom: green
    ctx.finish()
    srv = syphon.SyphonOpenGLServer("hs-t8-loop")
    k = SyphonKind("syphon", {})
    scanned_on = set()
    look = k.discover
    k.discover = lambda: (scanned_on.add(threading.current_thread()), look())[1]
    k.open()
    try:
        src = None
        t0 = time.monotonic()
        while src is None and time.monotonic() - t0 < 6.0:
            srv.publish_frame_texture(tex.glo, size=(w, h))
            glfw.poll_events()            # the app's event poll: Syphon hears servers here
            k.poll(0.016, time.monotonic())
            src = next((s for sid, s in k.media_sources().items()
                        if sid.endswith("/hs-t8-loop")), None)
            time.sleep(0.016)
        assert src is not None, k.media_sources()
        assert scanned_on and threading.main_thread() not in scanned_on
        assert src.sid.startswith("syphon:") and k.status.startswith("connected")
        src.open()
        f = None
        t0 = time.monotonic()
        while f is None and time.monotonic() - t0 < 3.0:
            srv.publish_frame_texture(tex.glo, size=(w, h))
            f = src.gl_poll()             # the frame thread, the context current
            time.sleep(0.016)
        assert f is not None, src.status
        assert f.pixels is None and f.texture and f.size == (w, h) and src.status == READY
        # the real path: an IOSurface's rectangle texture, copied on the
        # GPU into a 2D texture of our own — never uploaded — and read back
        from hyperspace.media.frame import TEX_RECT
        from hyperspace.media_tex import MediaTextures

        assert f.tex_target == TEX_RECT
        _ = ctx.error                          # (what Syphon's own calls left)
        mt = MediaTextures(ctx)
        got = mt.texture("a", f)
        assert ctx.error == "GL_NO_ERROR" and mt.error == ""
        assert got is not None and got.size == (w, h) and mt.blits == 1 and mt.uploads == 0
        px = np.frombuffer(got.read(), np.uint8).reshape(h, w, 4)     # GL rows: row 0 the bottom
        assert ctx.error == "GL_NO_ERROR"
        assert tuple(px[h // 2, w // 4]) == (255, 0, 0, 255)         # left: red
        assert tuple(px[h // 2, 3 * w // 4]) == (0, 0, 255, 255)     # right: blue
        # which way up: GL's bottom row (read first) green, its top row not
        assert tuple(px[0, w // 4]) == tuple(px[0, 3 * w // 4]) == (0, 255, 0, 255)
        assert tuple(px[h - 1, w // 4]) == (255, 0, 0, 255)
        assert tuple(px[h - 1, 3 * w // 4]) == (0, 0, 255, 255)
        mt.release()
        src.close()
        src.shut()
        assert src._client is None
    finally:
        k.close()
        srv.stop()
        ctx.release()
        glfw.destroy_window(win)
        glfw.terminate()        # (not left up for the worker's later tests)


def test_cameras_are_listed_by_name(monkeypatch):
    names = [SimpleNamespace(localizedName=lambda n=n: n) for n in ("FaceTime HD", "Cam Link")]
    pooled, listed_in_pool = [], []

    @contextlib.contextmanager
    def pool():
        pooled.append(True)
        try:
            yield
        finally:
            pooled.pop()

    def found(t):
        listed_in_pool.append(bool(pooled))
        return names

    dev = SimpleNamespace(authorizationStatusForMediaType_=lambda t: 3,
                          devicesWithMediaType_=found)
    monkeypatch.setitem(sys.modules, "objc", SimpleNamespace(autorelease_pool=pool))
    monkeypatch.setitem(sys.modules, "AVFoundation",
                        SimpleNamespace(AVCaptureDevice=dev, AVMediaTypeVideo="vide"))
    k = CameraKind("camera", {}, devices.Context(sources=hub_of("camera", camerasource.Cameras())))
    k.open()
    try:
        k._scan()
        k._scan()
        assert sorted(k.media_sources()) == ["camera:Cam Link", "camera:FaceTime HD"]
        assert all(listed_in_pool) and listed_in_pool
    finally:
        k.close()


def _fake_av(monkeypatch, takes):
    """AVFoundation allowing the camera, and an `av` whose avfoundation
    input opens only with the options in `takes` (EINVAL otherwise, as
    FFmpeg says for a mode the device does not list); the tries in order."""
    camera = camerasource
    dev = SimpleNamespace(authorizationStatusForMediaType_=lambda t: 3)
    monkeypatch.setitem(sys.modules, "AVFoundation",
                        SimpleNamespace(AVCaptureDevice=dev, AVMediaTypeVideo="vide"))
    tried = []

    def open_(name, format=None, options=None):
        tried.append(dict(options or {}))
        if dict(options or {}) not in takes:
            raise OSError(22, "Invalid argument")
        return SimpleNamespace(demux=lambda video=0: iter(()), close=lambda: None)
    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=open_))
    return camera, tried


def test_a_camera_opens_in_the_first_mode_it_takes_and_tries_it_first_next_time(monkeypatch):
    camera, tried = _fake_av(monkeypatch, [{"framerate": "30", "video_size": "1920x1080"}])
    r = camera.CameraReader("Cam Link")
    r.open()
    assert [t.get("video_size") for t in tried] == ["1280x720", "1920x1080"]
    r.close()
    tried.clear()
    r.open()
    assert [t.get("video_size") for t in tried] == ["1920x1080"]

    # a camera refusing every mode raises, listing the tries, the default last
    camera, tried = _fake_av(monkeypatch, [])
    r = camera.CameraReader("Odd Cam")
    with pytest.raises(feedsource.Fault) as e:
        r.open()
    assert str(e.value).startswith("no supported mode (tried 1280x720@30")
    assert "default" in str(e.value) and tried[-1] == {}
    assert len(tried) == len(camera.MODES)


def test_a_refused_camera_says_where_to_allow_it(monkeypatch):
    dev = SimpleNamespace(authorizationStatusForMediaType_=lambda t: 2,
                          devicesWithMediaType_=lambda t: [])
    monkeypatch.setitem(sys.modules, "AVFoundation",
                        SimpleNamespace(AVCaptureDevice=dev, AVMediaTypeVideo="vide"))
    k = CameraKind("camera", {}, devices.Context(sources=hub_of("camera", camerasource.Cameras())))
    k.open()
    try:
        k._scan()
        k._scan()
        assert k.status == f"error: {PERMISSION}"
        assert PERMISSION.startswith("camera permission (System Settings ▸ Privacy")
    finally:
        k.close()


# ---- by way of a program ----

class Scripted:
    """A looker whose feeds are what the test says: a name → the pixels it gives next."""

    def __init__(self):
        self.now: dict[str, list] = {}
        self.log: list[str] = []

    def find(self, settings):
        self.log.append("find")
        return {n: (lambda q=q: Gives(q, self.log)) for n, q in self.now.items()}

    def close(self):
        self.log.append("close")


class Gives:
    def __init__(self, queue, log):
        self.queue, self.log = queue, log

    def open(self):
        self.log.append("open")

    def read(self):
        got = self.queue.pop(0) if self.queue else None
        if isinstance(got, Exception):
            raise got
        return got

    def close(self):
        self.log.append("let go")


def test_nothing_is_looked_for_or_opened_before_it_is_asked_for_and_all_is_let_go():
    looker = Scripted()
    looker.now["A"] = [np.full((4, 6, 3), 9, np.uint8)]
    hub = hub_of("camera", looker)
    hub.first.take()
    assert looker.log == []
    k = CameraKind("camera", {}, devices.Context(sources=hub))
    k.open()
    k._scan()
    k._scan()
    assert list(k.media_sources()) == ["camera:A"] and "open" not in looker.log
    r = k.media_sources()["camera:A"].reader
    r.open()
    got = [r.read() for _ in range(8)]
    px = next(p for p in got if p is not None)
    assert px.shape == (4, 6, 4) and tuple(px[0, 0]) == (9, 9, 9, 255) and px.flags.writeable
    r.close()
    hub.first.take()
    assert looker.log[-1] in ("let go", "find") and "let go" in looker.log
    k.close()
    assert looker.log[-1] == "close"
    hub.first.take()
    assert k.media_sources() == {}


def test_a_feed_that_changes_its_size_goes_on_and_one_that_fails_is_said(monkeypatch):
    monkeypatch.setattr(feedsource, "RETRY_S", 0.0)
    looker = Scripted()
    queue = looker.now["A"] = []
    hub = hub_of("camera", looker)
    k = CameraKind("camera", {}, devices.Context(sources=hub))
    k.open()
    k._scan()
    k._scan()
    r = k.media_sources()["camera:A"].reader
    r.open()
    for w in range(2, 2 + 2 * feedsource.SIZES):
        for _ in range(6):
            queue.append(np.full((2, w, 4), w, np.uint8))
        got = None
        for _ in range(6):
            p = r.read()
            got = p if p is not None else got
        assert got is not None and got.shape == (2, w, 4) and got[0, 0, 0] == w
    queue.append(OSError("wire pulled"))
    with pytest.raises(live.Fault, match="wire pulled"):
        for _ in range(4):
            r.read()
    k.close()


def test_a_cameras_pictures_come_from_the_real_program_and_its_death_is_a_feed_lost(tmp_path):
    running = source_program(tmp_path, "hardware.cameras")
    k = CameraKind("camera", {}, devices.Context(sources=running.hub))
    k.open()

    def looked(cond) -> bool:
        return until(lambda: k.poll(0.0, time.monotonic()) or cond(), 20.0)
    try:
        assert looked(lambda: list(k.media_sources()) == ["camera:Big", "camera:Small"]), k.status
        big, small = k.media_sources().values()
        for src in (big, small):
            src.open()
        assert until(lambda: big.latest() is not None and small.latest() is not None, 10), (big.status, small.status)
        assert big.latest().size == (1280, 720) and small.latest().size == (8, 6), "no larger than a feed is kept"
        n = big.latest().frame
        assert until(lambda: big.latest() is not None and big.latest().frame > n + 3)
        running.program.kill()
        assert looked(lambda: k.media_sources() == {})
        assert until(lambda: big.latest() is None and big.status == LOST, 3)
    finally:
        k.close()
        running.close()
