"""Syphon's servers and one server's reader (`media.syphon.Directory`,
`SyphonSource`, `media.remote.SyphonFeeds`): with a stand-in for syphon-python,
the list read without waiting, a server that comes and goes, and a frame read
as its surface changes; then the real library, with a server in a process of
its own that is killed."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from hyperspace.media import remote
from hyperspace.media import syphon as syphon_mod
from hyperspace.media.live import HOLD_S, RETRY_S
from hyperspace.media.syphon import Directory, SyphonKind, SyphonSource


class _Image:
    def __init__(self, name):
        self.name = name

    def textureName(self):
        return self.name

    def textureSize(self):
        return SimpleNamespace(width=1920, height=1080)


class _Client:
    """A client of server `desc`: its surface holds `held`; `frame` changes
    it, the signal sent at once or left for later."""

    def __init__(self, mac, desc, new_frame_handler):
        self.mac, self.desc, self.handler = mac, desc, new_frame_handler
        self.held, self.read_at, self.reads, self.stopped = 0, None, 0, False
        mac.clients.append(self)

    @property
    def is_valid(self):
        return not self.stopped and self.desc.uuid not in self.mac.dead

    @property
    def has_new_frame(self):
        return self.read_at != self.held

    @property
    def new_frame_image(self):
        self.reads += 1
        self.read_at = self.held
        return _Image(100 + self.held)

    def frame(self, signal=True):
        self.held += 1
        if signal:
            self.handler(self)

    def stop(self):
        self.stopped = True


class _Mac:
    """Syphon on a stand-in Mac: `announce` and `retire` change the native
    list and say so to every observer, as the main run loop does; `dead`,
    the servers whose process is gone. The wrapper's own `servers` spins the
    asking thread's run loop, so here it raises."""

    def __init__(self, monkeypatch):
        self.listed, self.told, self.reads = [], [], 0
        self.clients, self.dead = [], set()
        mac = self

        class Wrapper:
            @property
            def servers(self):
                raise AssertionError("the wrapper's list waits on a run loop")

            def add_observer(self, _notification, handler):
                mac.told.append(handler)

            def close(self):
                mac.told.clear()

        def servers():
            mac.reads += 1
            return list(mac.listed)

        monkeypatch.setitem(sys.modules, "syphon", SimpleNamespace(
            SyphonServerDirectory=Wrapper, SyphonServerNotification=("announce", "update", "retire"),
            SyphonServerDescription=SimpleNamespace(from_native=lambda raw: raw),
            SyphonOpenGLClient=lambda desc, new_frame_handler: _Client(mac, desc, new_frame_handler)))
        native = SimpleNamespace(sharedDirectory=lambda: SimpleNamespace(servers=servers))
        self.gone: set[str] = set()            # servers whose process was killed: their port is gone
        monkeypatch.setattr(syphon_mod, "_port_lookup", lambda: lambda uuid: uuid not in mac.gone)
        monkeypatch.setitem(sys.modules, "objc", SimpleNamespace(
            lookUpClass=lambda _name: native, autorelease_pool=contextlib.nullcontext))

    def _say(self):
        for heard in list(self.told):
            heard(None)

    def announce(self, uuid, name="onair", app="engine"):
        self.listed.append(SimpleNamespace(uuid=uuid, name=name, app_name=app))
        self._say()

    def retire(self, uuid):
        self.listed = [d for d in self.listed if d.uuid != uuid]
        self._say()

    @property
    def read(self):
        """The uuid of each client still running."""
        return [c.desc.uuid for c in self.clients if not c.stopped]


@pytest.fixture
def mac(monkeypatch):
    with contextlib.suppress(ImportError):      # a scan of another test's may be importing it on the pool:
        import syphon  # noqa: F401              # what is put back afterwards is the whole module
    return _Mac(monkeypatch)


class _Clock:
    def __init__(self):
        self.t = 1.0

    def __call__(self):
        return self.t


# ---- the list of servers


def test_the_list_is_read_again_only_once_a_server_came_or_went(mac):
    d = Directory()
    mac.announce("u1")
    assert [d.named("onair").uuid for _ in range(50)] == ["u1"] * 50
    assert mac.reads == 1
    mac.retire("u1")
    assert d.named("onair") is None and d.named("onair") is None
    assert mac.reads == 2


def test_a_change_while_the_list_is_read_is_read_the_next_time(mac):
    d = Directory()
    listed = d._native.servers

    def servers():
        now = listed()
        mac.announce("u1")
        d._native.servers = listed
        return now

    d._native.servers = servers
    assert d.servers() == ()
    assert [s.uuid for s in d.servers()] == ["u1"]


def test_of_two_servers_of_one_name_the_newest_is_found_and_a_refused_one_never(mac):
    d = Directory()
    mac.announce("old")
    mac.announce("new")
    assert d.named("onair").uuid == "new"
    d.refuse("new")
    assert d.named("onair").uuid == "old"
    mac.retire("new")
    assert d.named("onair").uuid == "old" and not d._refused


def test_a_sweep_refuses_each_server_whose_port_went_with_its_process(mac):
    d = Directory()
    mac.announce("killed", "out", "Resolume")
    mac.announce("live", "onair", "engine")
    assert not d.sweep()
    mac.gone.add("killed")                       # killed: it never retires
    assert not d.sweep()                         # one miss: a lookup that failed once is no death
    assert d.sweep() and [s.uuid for s in d.servers()] == ["live"]
    assert not d.sweep()


def test_a_server_whose_port_comes_back_is_let_back_and_this_processs_own_never_looked_up(mac, monkeypatch):
    monkeypatch.setattr(syphon_mod, "OURS", set())
    syphon_mod.ours("mine")
    d = Directory()
    mac.announce("blip", "out", "Python")
    mac.announce("mine", "onair", "Python")
    mac.announce("dead", "preview", "Python")         # another process of the same app name, killed
    mac.gone |= {"blip", "mine", "dead"}
    d.sweep()
    assert d.sweep() and [s.uuid for s in d.servers()] == ["mine"]
    mac.gone.discard("blip")
    assert d.sweep() and [s.uuid for s in d.servers()] == ["blip", "mine"]
    syphon_mod.ours("mine", publishing=False)
    d.sweep()
    assert d.sweep() and [s.uuid for s in d.servers()] == ["blip"]


def test_a_directory_with_no_way_to_look_a_port_up_never_sweeps(mac, monkeypatch):
    monkeypatch.setattr(syphon_mod, "_port_lookup", lambda: None)
    d = Directory()
    mac.announce("u1")
    mac.gone.add("u1")
    assert not d.sweep() and [s.uuid for s in d.servers()] == ["u1"]


def test_a_closed_directory_hears_nothing_more(mac):
    d = Directory()
    d.close()
    assert mac.told == []


# ---- the panel's feeds: the directory looked at every frame


def test_a_server_that_is_not_there_yet_is_read_the_frame_after_it_announces(mac):
    src = remote.SyphonFeeds().open("onair")
    assert src.gl_poll() is None and mac.clients == []
    mac.announce("u1")
    assert src.gl_poll().texture == 100


def test_a_server_that_retires_shows_nothing_and_its_next_life_is_read_at_once(mac):
    src = remote.SyphonFeeds().open("onair")
    mac.announce("u1")
    assert src.gl_poll() is not None
    mac.dead.add("u1")
    mac.retire("u1")
    assert src.gl_poll() is None
    mac.announce("u2")
    assert src.gl_poll() is not None
    assert mac.read == ["u2"]


def test_a_server_that_comes_back_beside_its_killed_self_is_read_instead_of_it(mac):
    src = remote.SyphonFeeds().open("onair")
    mac.announce("killed")                      # never retires, and its clients never hear
    assert src.gl_poll() is not None
    mac.announce("back")
    assert src.gl_poll() is not None
    assert mac.read == ["back"]


def test_a_dead_server_is_tried_once_and_the_live_one_of_its_name_read(mac):
    src = remote.SyphonFeeds().open("onair")
    mac.announce("live")
    mac.announce("dead")
    mac.dead.add("dead")
    for _ in range(5):
        src.gl_poll()
    assert [c.desc.uuid for c in mac.clients] == ["dead", "live"]
    assert mac.read == ["live"] and src.gl_poll() is not None


def test_a_still_server_keeps_its_picture_while_it_is_there(mac):
    clock = _Clock()
    src = remote.SyphonFeeds(clock).open("onair")
    mac.announce("u1")
    first = src.gl_poll()
    clock.t += 100 * HOLD_S
    assert src.gl_poll() is first and mac.clients[0].reads == 1


def test_the_seam_closes_its_directory(mac):
    feeds = remote.SyphonFeeds()
    remote.Pictures(feeds.open, done=feeds.close).close()
    assert mac.told == []


# ---- the engine's kind


def test_a_scanned_source_and_a_named_one_follow_their_server_between_scans(mac):
    kind = SyphonKind("syphon")
    kind.open()
    mac.announce("u1", "out", "Resolume")
    kind._scan()
    scanned, named = kind.media_sources()["syphon:Resolume/out"], kind.named("out")
    for src in (scanned, named):
        src.open()
        assert src.gl_poll() is not None
    mac.announce("u2", "out", "Resolume")       # no scan since
    for src in (scanned, named):
        src.gl_poll()
    assert mac.read == ["u2", "u2"]
    mac.announce("u3", "out", "VDMX")           # another app's of the same name
    assert scanned.lookup().uuid == "u2" and named.lookup().uuid == "u3"
    kind.close()
    assert mac.read == [] and mac.told == []


def test_a_killed_apps_feed_leaves_the_kinds_list_within_a_second_with_no_client_tried(mac, monkeypatch):
    monkeypatch.setattr(syphon_mod, "ALIVE_S", 0.05)
    kind = SyphonKind("syphon")
    kind.open()
    mac.announce("u1", "out", "Resolume")
    mac.announce("u2", "onair", "VDMX")
    kind._scan()
    assert sorted(kind.media_sources()) == ["syphon:Resolume/out", "syphon:VDMX/onair"]
    kind._scanned = 0.0
    mac.gone.add("u1")
    end = time.monotonic() + 1.0
    while time.monotonic() < end and kind._scanned is not None:
        time.sleep(0.01)
    assert kind._scanned is None                  # the next poll scans
    kind._scan()
    assert sorted(kind.media_sources()) == ["syphon:VDMX/onair"] and mac.clients == []
    kind.close()


def test_a_kind_closed_while_its_first_scan_makes_the_directory_keeps_none(mac, monkeypatch):
    kind = SyphonKind("syphon")
    kind.open()
    made = []
    real = syphon_mod.Directory

    def directory(*a, **kw):
        kind.close()                              # the close lands while the scan imports
        made.append(real(*a, **kw))
        return made[-1]

    monkeypatch.setattr(syphon_mod, "Directory", directory)
    assert kind.discover() == {} and kind._dir is None
    assert made[0]._stop is None and mac.told == []    # closed, and no sweeps started


def test_a_named_source_reads_nothing_before_the_first_scan(mac):
    kind = SyphonKind("syphon")
    src = kind.named("out")
    src.open()
    assert src.gl_poll() is None and mac.clients == []


# ---- one server's frames


def _source(mac, clock=None, **kw) -> SyphonSource:
    desc = SimpleNamespace(uuid="u1")
    src = SyphonSource("syphon:app/onair", lambda: desc, clock=clock or (lambda: 1.0), **kw)
    src._opened()
    return src


def test_a_frame_is_read_as_its_pixels_land_whenever_its_signal_comes(mac):
    src = _source(mac)
    assert src.gl_poll().texture == 100          # what the server held as the client was made
    cl = mac.clients[0]
    cl.frame(signal=False)
    assert src.gl_poll().texture == 101 and src.signalled == 0
    cl.handler(cl)                               # its signal, late
    assert src.signalled == 1 and cl.reads == 2


def test_an_unchanged_server_hands_over_the_same_frame_and_is_not_read(mac):
    src = _source(mac)
    first = src.gl_poll()
    assert first.tex_size == (1920, 1080)
    assert all(src.gl_poll() is first for _ in range(10))
    assert mac.clients[0].reads == 1
    mac.clients[0].frame()
    assert src.gl_poll().frame == first.frame + 1


def test_a_server_that_stopped_sending_is_held_only_hold_s(mac):
    clock = _Clock()
    src = _source(mac, clock)
    assert src.gl_poll() is not None
    clock.t += HOLD_S / 2
    mac.clients[0].frame()
    assert src.gl_poll().t == clock.t
    clock.t += HOLD_S * 0.9
    assert src.gl_poll() is not None
    clock.t += HOLD_S * 0.2
    assert src.gl_poll() is None


def test_the_last_servers_image_is_kept_until_the_next_ones_first(mac):
    src = _source(mac)
    old = src.gl_poll()
    image = src._img
    src.lookup = lambda: SimpleNamespace(uuid="u2")
    client = _Client.new_frame_image
    try:
        _Client.new_frame_image = property(lambda self: None)     # connected, nothing received yet
        assert src.gl_poll() is old and src._img is image
    finally:
        _Client.new_frame_image = client
    assert src.gl_poll() is not old and src._img is not image


def test_a_source_let_go_holds_no_frame_of_a_texture_it_freed(mac):
    src = _source(mac)
    assert src.gl_poll() is not None
    src._drop()
    assert src.latest() is None and src._img is None and mac.read == []


def test_a_refusal_with_no_directory_to_tell_is_tried_again_only_after_a_while(mac):
    clock = _Clock()
    src = _source(mac, clock)
    mac.dead.add("u1")
    for _ in range(5):
        assert src.gl_poll() is None
    assert len(mac.clients) == 1
    clock.t += RETRY_S
    mac.dead.clear()
    assert src.gl_poll() is not None


# ---- the real library


@pytest.mark.skipif(sys.platform != "darwin", reason="Syphon is macOS's")
def test_looking_up_a_server_never_spins_a_run_loop(monkeypatch):
    """A panel's feed polled for frames on end with the real directory:
    nothing on the way asks syphon-python to spin this thread's run loop."""
    import syphon

    spun = []
    monkeypatch.setattr(syphon.SyphonServerDirectory, "update_run_loop", lambda self: spun.append(self))
    feeds = remote.SyphonFeeds()
    try:
        src = feeds.open("hs-no-such-server")
        t = time.perf_counter()
        for _ in range(600):
            assert src.gl_poll() is None
        assert time.perf_counter() - t < 0.5 and not spun
    finally:
        feeds.close()


SERVER = """
import sys, time
import glfw, moderngl
from support.media_live import _gl_context
from hyperspace.media.publish import SyphonOut
glfw, win, ctx = _gl_context()
tex = ctx.texture((64, 32), 4)
fbo = ctx.framebuffer([tex])
fbo.use()
out = SyphonOut(sys.argv[1], ctx)
r, end = float(sys.argv[2]), time.monotonic() + 20.0
print(out.status, flush=True)
while time.monotonic() < end:
    ctx.clear(r, 0.0, 1.0, 1.0)          # nothing here flushes: the publisher's to do
    out.publish(tex, time.monotonic())
    glfw.poll_events()
    time.sleep(0.016)
"""


@pytest.mark.live
def test_a_killed_server_that_starts_again_is_read_again_with_what_it_drew(gl_window_ok):
    pytest.importorskip("syphon")
    import numpy as np
    from support.media_live import _gl_context

    from hyperspace.media_tex import MediaTextures

    made = _gl_context()
    if made is None:
        pytest.skip("no GL context")
    glfw, win, ctx = made
    here = Path(__file__).resolve().parents[1]
    procs = []

    def serve(red: float) -> subprocess.Popen:
        p = subprocess.Popen([sys.executable, "-c", SERVER, "hs-killed", str(red)], cwd=here.parent,
                             env={**os.environ, "PYTHONPATH": f"{here.parent}:{here}"},
                             stdout=subprocess.PIPE, text=True)
        procs.append(p)
        assert p.stdout is not None and p.stdout.readline().strip() == "waiting"
        return p

    feeds = remote.SyphonFeeds()
    src, mt = feeds.open("hs-killed"), MediaTextures(ctx)
    slowest = 0.0

    def until(red: int) -> bool:
        nonlocal slowest
        end = time.monotonic() + 8.0
        while time.monotonic() < end:
            glfw.poll_events()
            t = time.perf_counter()
            tex = mt.texture("a", src.gl_poll())
            slowest = max(slowest, time.perf_counter() - t)
            if tex is not None and tuple(np.frombuffer(tex.read(), np.uint8)[:4]) == (red, 0, 255, 255):
                return True
            time.sleep(0.016)
        return False

    try:
        first = serve(1.0)
        assert until(255)
        first.kill()
        first.wait()
        serve(0.0)
        assert until(0)
        assert slowest < 0.5                    # no poll waited on a run loop
    finally:
        for p in procs:
            p.kill()
            p.wait()
        src._drop()
        feeds.close()
        mt.release()
        ctx.release()
        glfw.destroy_window(win)
        glfw.terminate()


@pytest.mark.live
def test_a_killed_server_leaves_the_engines_feed_list_within_a_second(gl_window_ok):
    pytest.importorskip("syphon")
    import glfw

    here = Path(__file__).resolve().parents[1]
    p = subprocess.Popen([sys.executable, "-c", SERVER, "hs-gone", "1.0"], cwd=here.parent,
                         env={**os.environ, "PYTHONPATH": f"{here.parent}:{here}"},
                         stdout=subprocess.PIPE, text=True)
    assert glfw.init()
    kind = SyphonKind("syphon")
    kind.open()
    try:
        assert p.stdout is not None and p.stdout.readline().strip() == "waiting"

        def listed() -> bool:
            glfw.poll_events()                  # the run loop the announcements arrive on
            kind._scan()
            return any(sid.endswith("/hs-gone") for sid in kind.media_sources())

        end = time.monotonic() + 8.0
        while time.monotonic() < end and not listed():
            time.sleep(0.05)
        assert listed()
        p.kill()
        p.wait()
        killed = time.monotonic()
        while time.monotonic() < killed + 5.0 and listed():
            time.sleep(0.05)
        assert not listed() and time.monotonic() - killed < 1.5
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        kind.close()
        glfw.terminate()
