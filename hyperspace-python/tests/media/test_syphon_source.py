"""Syphon's servers as sources (syphonsource.py) and the surfaces they draw into as the engine shows
them (media/syphon.py), with a Mac made up: its servers, their clients and its IOSurfaces. Then the
real ones, a server of a process of its own."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.made_up_syphon import Mac
from support.programs import source_program

from hyperspace import devices, feedsource, sources, syphonsource
from hyperspace.media import iosurface, live, syphonlist
from hyperspace.media.frame import TEX_RECT
from hyperspace.media.source import LOST, READY
from hyperspace.media.syphon import SurfaceSource, SyphonKind
from tools.local_source import WHOSE, Wire


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def mac(monkeypatch):
    return Mac(monkeypatch)


class Said(Wire):
    over = False

    def close(self):
        self.over = True


class Hub(sources.Hub):
    """What the program `program` declares and says, brought by `pump`."""

    def __init__(self, program):
        super().__init__()
        self.wires, self.program = {}, program
        self.running = program(self.make)

    def make(self, name):
        self.wires[name] = wire = Said()
        wire.source = SimpleNamespace(step=lambda: None)
        return wire

    def pump(self):
        for name, wire in self.wires.items():
            link = self.link(name)
            link.stands(WHOSE, sources.Standing(name, not wire.over, tuple(wire.ports)), wire)
            said, wire.said = wire.said, []
            link.hear(WHOSE, said)

    def cut(self):
        for wire in self.wires.values():
            wire.over = True
        self.running = None
        self.pump()

    def again(self):
        self.running = self.program(self.make)


class Rig:
    """The kind and the program it asks, in one process: `frame` is one of the engine's."""

    def __init__(self, mac, pixels=False):
        self.mac, self.clock = mac, Clock()
        feed = feedsource.Feed if pixels else syphonsource.Shown

        def program(make):
            looker = syphonsource.Servers(pixels)
            feeds = feedsource.Feeds("syphon", looker, make, threads=False, feed=feed)
            looker.on_change(feeds.soon)
            return feeds
        self.hub = Hub(program)
        self.kind = SyphonKind("syphon", {}, devices.Context(sources=self.hub), clock=self.clock)
        self.kind.open()

    def frame(self, n: int = 1):
        for _ in range(n):
            self.clock.t += 1 / 60
            program = self.hub.running
            program.looker.turn()
            program.step()
            self.hub.pump()
            self.kind._scan()
            self.kind.poll(1 / 60, self.clock.t)

    def source(self, sid):
        return self.kind.media_sources()[sid]


@pytest.fixture
def rig(mac):
    r = Rig(mac)
    yield r
    r.kind.close()


def shown(rig, src, n=4):
    for _ in range(n):
        rig.frame()
        got = src.gl_poll()
    return got


def test_a_server_is_a_feed_whose_surface_is_sampled_where_it_lies(rig, mac):
    out = mac.server("out", "Resolume", size=(1920, 1080))
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    assert mac.clients == [], "nobody shows it yet"
    src.open()
    f = shown(rig, src)
    assert (f.pixels, f.tex_size, f.tex_target) == (None, (1920, 1080), TEX_RECT)
    assert mac.textures[f.texture] == out.surface and src.status == READY
    assert mac.pixels_read == 0


def test_a_frame_shows_as_it_is_drawn_with_no_word_from_the_program(rig, mac):
    out = mac.server("out", "Resolume")
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    src.open()
    f = shown(rig, src)
    assert src.gl_poll() is f, "nothing new was drawn"
    out.draw(signal=False)
    assert src.gl_poll().frame == f.frame + 1 and src.gl_poll().texture == f.texture


def test_a_server_that_changes_its_size_goes_on_on_its_new_surface(rig, mac):
    out = mac.server("out", "Resolume", size=(640, 480))
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    src.open()
    f = shown(rig, src)
    old = out.surface
    out.resize((1280, 720))
    g = shown(rig, src)
    assert g.tex_size == (1280, 720) and mac.textures[g.texture] == out.surface
    assert f.texture in mac.textures and old in mac.held, "a frame still held keeps its picture"
    del f
    src.gl_poll()
    assert list(mac.textures) == [g.texture] and mac.held == [out.surface]


def test_the_picture_goes_on_while_the_program_is_gone_and_is_lost_once_its_server_is(rig, mac):
    out = mac.server("out", "Resolume")
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    src.open()
    shown(rig, src)
    rig.hub.cut()                       # the program crashed
    n = src.latest().frame
    for _ in range(int(3 * live.HOLD_S * 60)):
        rig.clock.t += 1 / 60
        out.draw()
        rig.kind._scan()
        assert rig.source("syphon:Resolume/out") is src and src.gl_poll().frame > n and src.status == READY
    for _ in range(int(live.HOLD_S * 60) + 2):
        rig.clock.t += 1 / 60
        src.gl_poll()
    rig.kind._scan()
    assert src.gl_poll() is None and src.status == LOST and not rig.kind.media_sources()


def test_a_program_started_again_takes_the_picture_up_without_a_new_texture(rig, mac):
    mac.server("out", "Resolume").draw()
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    src.open()
    f = shown(rig, src)
    rig.hub.cut()
    rig.hub.again()
    mac.servers[0].draw()
    g = shown(rig, src, 6)
    assert g.texture == f.texture and g.frame > f.frame and src._met == src.link.met


def test_a_killed_app_leaves_the_list_and_one_started_again_is_read(rig, mac):
    mac.server("out", "Resolume").killed()
    live_one = mac.server("onair", "VDMX")
    for _ in range(4):
        rig.hub.running.looker._next = 0.0
        rig.frame()
    assert list(rig.kind.media_sources()) == ["syphon:VDMX/onair"]
    src = rig.source("syphon:VDMX/onair")
    src.open()
    shown(rig, src)
    live_one.killed()
    back = mac.server("onair", "VDMX", size=(320, 200))
    assert shown(rig, src).tex_size == (320, 200) and mac.textures[src.gl_poll().texture] == back.surface
    assert [c.server for c in mac.clients if not c.stopped] == [back]


def test_a_killed_app_is_seen_to_be_gone_though_a_port_looked_up_is_kept_until_its_pool_is_emptied(rig, mac, monkeypatch):
    out = mac.server("out", "Resolume")
    kept: set[str] = set()                  # the ports looked up in the pool there is now

    @contextlib.contextmanager
    def pool():
        yield
        kept.clear()

    def there(uuid):
        if out.alive:
            kept.add(uuid)
        return uuid in kept
    monkeypatch.setattr(sys.modules["objc"], "autorelease_pool", pool)
    monkeypatch.setattr(syphonlist, "_port_lookup", lambda: there)
    rig.frame(3)
    assert list(rig.kind.media_sources()) == ["syphon:Resolume/out"]
    out.killed()
    for _ in range(syphonlist.MISSES + 1):
        rig.hub.running.looker._next = 0.0
        rig.frame()
    assert not rig.kind.media_sources()


@pytest.mark.parametrize("how, words", [("gone", "its picture is gone"), ("form", "a form that is not read"),
                                        ("refused", "CGLTexImageIOSurface2D")])
def test_a_surface_that_cannot_be_shown_is_said_and_tried_again(rig, mac, how, words):
    out = mac.server("out", "Resolume")
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    src.open()
    mac.broken = how
    assert shown(rig, src) is None and words in src.status
    mac.broken = ""
    rig.clock.t += live.RETRY_S
    out.draw()
    assert src.gl_poll() is not None and src.status == READY
    assert len(mac.held) == 1 and len(mac.textures) == 1, "what failed was let go"


def test_a_source_let_go_lets_the_surface_and_the_client_go(rig, mac):
    mac.server("out", "Resolume")
    rig.frame(3)
    src = rig.source("syphon:Resolume/out")
    src.open()
    shown(rig, src)
    src.close()
    rig.clock.t += live.RELEASE_S
    rig.frame(2)
    assert src.latest() is None and not mac.held and not mac.textures and all(c.stopped for c in mac.clients)
    mac.servers[0].resize((320, 200))               # meanwhile
    del mac.surfaces[min(mac.surfaces)]
    src.open()
    assert shown(rig, src, 5).tex_size == (320, 200)


def test_a_server_by_its_name_alone_is_whichever_apps_is_there(rig, mac):
    canvas = rig.kind.named("hyperspace panel graph")
    assert rig.kind.named("hyperspace panel graph") is canvas
    rig.frame(2)
    canvas.open()
    assert canvas.gl_poll() is None
    first = mac.server("hyperspace panel graph", "Python")
    assert mac.textures[shown(rig, canvas).texture] == first.surface
    first.retire()
    second = mac.server("hyperspace panel graph", "Hyperspace")
    assert mac.textures[shown(rig, canvas, 6).texture] == second.surface
    both = rig.source("syphon:Hyperspace/hyperspace panel graph")
    both.open()
    assert both.gl_poll() is canvas.gl_poll(), "one source, however it is asked for"
    canvas.close()
    assert canvas.gl_poll() is None and both.held == 1


def test_an_engine_on_another_computer_is_sent_the_pixels_the_way_up_they_are_drawn(mac):
    rig = Rig(mac, pixels=True)
    out = mac.server("out", "Resolume", size=(4, 2))
    out.memory[0] = (10, 20, 30, 255)           # the bottom row, as GL has it: blue, green, red
    rig.frame(2)
    link = rig.hub.links["syphon:Resolume/out"]
    link.say("settings", b'{"open": true}')
    rig.frame()
    link.want("frame 4x2", 1000.0)
    out.draw()
    rig.frame()
    px, _ = link.picture("frame 4x2")
    assert tuple(px[1, 0]) == (30, 20, 10, 255) and tuple(px[0, 0]) == (0, 0, 0, 0)
    rig.kind.close()


def test_a_feed_of_a_paired_mac_is_read_as_pixels_and_one_of_this_mac_as_a_surface(mac):
    hub = sources.Hub()
    hub.link("syphon:VDMX/out@studio", "studio")
    kind = SyphonKind("syphon", {}, devices.Context(sources=hub))
    assert isinstance(kind.source("syphon:VDMX/out"), SurfaceSource)
    assert not isinstance(kind.source("syphon:VDMX/out@studio"), SurfaceSource)


def test_a_mac_with_no_syphon_says_so(monkeypatch):
    monkeypatch.setitem(sys.modules, "syphon", None)
    with pytest.raises(feedsource.Fault, match="syphon not installed"):
        syphonsource.Servers().find({})


# ---- the real ones

SERVER = """
import sys, time
from support.media_live import _gl_context
from hyperspace.media.publish import SyphonOut
glfw, win, ctx = _gl_context()
tex = ctx.texture((64, 32), 4)
fbo = ctx.framebuffer([tex])
fbo.use()
out = SyphonOut(sys.argv[1], ctx)
end = time.monotonic() + 60.0
print(out.status, flush=True)
while time.monotonic() < end:
    ctx.clear(1.0, 0.0, 0.0, 1.0)
    ctx.clear(0.0, 0.0, 1.0, 1.0, viewport=(0, 0, 64, 16))
    out.publish(tex, time.monotonic())
    glfw.poll_events()
    time.sleep(0.016)
"""


@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="Syphon is macOS's")
def test_a_real_server_is_shown_by_way_of_the_real_program_and_outlives_it(tmp_path, gl_window_ok):
    pytest.importorskip("syphon")
    from support.media_live import _gl_context

    from hyperspace.media_tex import MediaTextures
    made = _gl_context()
    if made is None:
        pytest.skip("no GL context")
    glfw, win, ctx = made
    here = Path(__file__).resolve().parents[1]
    server = subprocess.Popen([sys.executable, "-c", SERVER, "hs-handed"], cwd=here.parent,
                              env={**os.environ, "PYTHONPATH": f"{here.parent}:{here}"}, stdout=subprocess.PIPE, text=True)
    running = source_program(tmp_path, "hyperspace.syphonsource")
    kind = SyphonKind("syphon", {}, devices.Context(sources=running.hub))
    kind.open()
    mt = MediaTextures(ctx)
    canvas = kind.named("hs-handed")
    canvas.open()

    def frame():
        glfw.poll_events()
        kind.poll(0.016, time.monotonic())
        f = canvas.gl_poll()
        time.sleep(0.016)
        return f

    def until(ok, wait=10.0):
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if ok(frame()):
                return True
        return False
    try:
        assert server.stdout.readline().strip() == "waiting"
        assert until(lambda f: f is not None), (kind.status, sorted(running.hub.links))
        f = frame()
        assert f.tex_target == TEX_RECT and f.tex_size == (64, 32)
        px = np.frombuffer(mt.texture("a", f).read(), np.uint8).reshape(32, 64, 4)
        assert mt.error == "" and mt.uploads == 0
        assert tuple(px[4, 9]) == (0, 0, 255, 255) and tuple(px[28, 9]) == (255, 0, 0, 255)
        running.program.kill()
        running.program.wait()
        n = frame().frame
        assert until(lambda f: f is not None and f.frame > n + 60), "it goes on without the program"
        server.kill()
        server.wait()
        assert until(lambda f: f is None, live.HOLD_S + 2)
    finally:
        server.kill()
        server.wait()
        canvas.close()
        kind.close()
        mt.release()
        running.close()
        ctx.release()
        glfw.destroy_window(win)
        glfw.terminate()


@pytest.mark.skipif(sys.platform != "darwin", reason="the Mac's calls")
def test_every_call_on_a_surface_is_there():
    assert iosurface.calls().look_up(0) is None


def test_away_from_a_mac_the_calls_say_they_are_not_there():
    if sys.platform == "darwin":
        pytest.skip("a Mac has them")
    with pytest.raises(OSError):
        iosurface.calls()

