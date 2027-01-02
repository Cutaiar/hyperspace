"""Syphon out: the servers a program runs (syphonsink.py), and the engine drawing into their surfaces
(media/syphonservers.py, media/publish.py), with surfaces made up and the GPU's own copy. Then the real
ones, read by the panel's own reader."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from OpenGL import GL
from support.made_up_syphon import Hub
from support.programs import source_program

from hyperspace import sources, syphonsink
from hyperspace.media import iosurface, publish
from hyperspace.media.frame import TEX_RECT
from hyperspace.media.shared import Shared
from hyperspace.media.syphonservers import PLACES, Servers


class Native:
    """One of Syphon's servers: its surface, and what it told its clients."""

    def __init__(self, mac, name):
        self.mac, self.name, self.number, self.size = mac, name, 0, None
        self.told: list[int] = []
        self.stopped = False
        mac.servers.append(self)

    def surface(self, w, h):
        if self.size != (w, h):
            self.number, self.size = self.mac.make(w, h), (w, h)
        return self.number

    def publish(self):
        self.told.append(self.number)

    def stop(self):
        self.stopped = True


class Mac:
    """Surfaces that are rectangle textures of `ctx`, by number, as the engine's calls find them."""

    def __init__(self, ctx):
        self.ctx, self.servers, self.surfaces, self.held, self.broken = ctx, [], {}, [], False

    def make(self, w, h):
        name = int(GL.glGenTextures(1))
        GL.glBindTexture(TEX_RECT, name)
        GL.glTexImage2D(TEX_RECT, 0, GL.GL_RGBA8, w, h, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, None)
        GL.glBindTexture(TEX_RECT, 0)
        number = 100 + len(self.surfaces)
        self.surfaces[number] = name, (w, h)
        return number

    def pixels(self, number):
        name, (w, h) = self.surfaces[number]
        GL.glBindTexture(TEX_RECT, name)
        got = GL.glGetTexImage(TEX_RECT, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
        GL.glBindTexture(TEX_RECT, 0)
        return np.frombuffer(got, np.uint8).reshape(h, w, 4)

    look_up = lambda self, n: self.held.append(n) or n
    let_go = lambda self, n: self.held.remove(n)
    form = lambda self, n: iosurface.BGRA
    size = lambda self, n: self.surfaces[n][1]
    delete = lambda self, texture: None

    def texture(self, n):
        if self.broken:
            raise RuntimeError("CGLTexImageIOSurface2D: error 10008")
        return self.surfaces[n][0]

    def __getattr__(self, name):
        raise AssertionError(f"the engine asked for {name}")


class Rig:
    def __init__(self, ctx):
        self.ctx, self.mac, self.now = ctx, Mac(ctx), [10.0]
        self.why = ""

        def make(name):
            if self.why:
                raise RuntimeError(self.why)
            return Native(self.mac, name)
        self.hub = Hub(lambda source: syphonsink.Sink(source(syphonsink.NAME), make))
        self.hub.pump()
        self.servers = Servers(self.hub)

    def out(self, name="hs"):
        return publish.SyphonOut(name, self.ctx, self.servers, lambda: self.now[0], calls=lambda: self.mac)

    def turn(self):
        if self.hub.running is not None:
            self.hub.running.step()
        self.hub.pump()

    def picture(self, size, top, bottom):
        tex = self.ctx.texture(size, 4)
        fbo = self.ctx.framebuffer([tex])
        fbo.clear(*top)
        fbo.clear(*bottom, viewport=(0, 0, size[0], size[1] // 2))
        return tex


RED, BLUE = (1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0)


@pytest.fixture
def rig(ctx):
    return Rig(ctx)


def sent(rig, out, tex, turns=3):
    for _ in range(turns):
        out.publish(tex, 0.0)
        rig.turn()
    return rig.mac.servers[-1]


def test_a_picture_is_drawn_into_the_servers_own_surface_the_way_up_it_is_and_its_clients_are_told(rig):
    out, tex = rig.out(), rig.picture((8, 6), RED, BLUE)
    out.publish(tex, 0.0)
    assert out.status == "waiting" and out.missed and not rig.mac.servers
    server = sent(rig, out, tex)
    px = rig.mac.pixels(server.number)
    assert server.name == "hs" and tuple(px[0, 0]) == (0, 0, 255, 255) and tuple(px[5, 7]) == (255, 0, 0, 255)
    assert server.told and not out.missed and out.status == "sending"
    n = len(server.told)
    rig.turn()
    assert len(server.told) == n, "told once a picture"
    sent(rig, out, tex, 1)
    assert len(server.told) == n + 1


def test_a_copy_leaves_the_frame_bound_and_its_scissor_as_they_were_and_is_cut_by_neither(rig):
    out, tex = rig.out(), rig.picture((8, 6), RED, RED)
    target = rig.ctx.framebuffer([rig.ctx.texture((32, 32), 4)])
    target.use()
    target.scissor = (0, 0, 2, 2)
    target.use()
    server = sent(rig, out, tex)
    assert (rig.mac.pixels(server.number) == (255, 0, 0, 255)).all()
    assert rig.ctx.fbo is target and int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING)) == target.glo
    assert GL.glIsEnabled(GL.GL_SCISSOR_TEST) and rig.ctx.error == "GL_NO_ERROR"
    target.scissor = None
    GL.glDisable(GL.GL_SCISSOR_TEST)


def test_another_size_is_another_surface_of_the_same_server_and_the_old_one_is_let_go(rig):
    out = rig.out()
    server = sent(rig, out, rig.picture((8, 6), RED, RED))
    old = server.number
    assert sent(rig, out, rig.picture((16, 4), BLUE, BLUE)) is server
    assert server.number != old and server.told[-1] == server.number and len(rig.mac.servers) == 1
    assert (rig.mac.pixels(server.number) == (0, 0, 255, 255)).all() and rig.mac.held == [server.number]


def test_a_program_started_again_is_given_every_server_and_a_still_picture_again(rig):
    out, tex = rig.out(), rig.picture((8, 6), RED, RED)
    sent(rig, out, tex)
    rig.hub.cut()
    out.publish(tex, 0.0)
    assert out.status == "waiting" and out.missed
    rig.hub.again()
    rig.hub.pump()
    rig.turn()
    assert out.missed, "it is for who published it to hand over again"
    server = sent(rig, out, tex)
    assert len(rig.mac.servers) == 2 and server.told and not out.missed
    assert (rig.mac.pixels(server.number) == (255, 0, 0, 255)).all()


def test_a_shared_picture_that_changed_once_reaches_its_server_though_it_was_not_there_yet(rig):
    tex = rig.picture((8, 6), RED, RED)
    still = NS(want=lambda: None, mark=lambda: 1, get=lambda: (tex, (0, 1), (1, 0)))
    shared = Shared(lambda name, _ctx: rig.out(name), clock=lambda: rig.now[0])
    for _ in range(4):
        shared.ask_whole("panel", "wire 1", still)
        shared.frame(rig.ctx)
        rig.turn()
    (server,) = rig.mac.servers
    assert server.name == "hyperspace wire 1" and len(server.told) == 1
    frames = shared.pics["wire 1"].frames
    shared.frame(rig.ctx)
    assert shared.pics["wire 1"].frames == frames, "it stands still: not published again"
    rig.now[0] += 60
    shared.frame(rig.ctx)
    rig.turn()
    assert server.stopped and not rig.mac.held, "nobody holds it"


def test_servers_come_and_go_by_their_places_and_two_of_one_name_are_two(rig):
    tex = rig.picture((4, 4), RED, RED)
    one, two = rig.out("hs"), rig.out("hs")
    for _ in range(3):
        one.publish(tex, 0.0)
        two.publish(tex, 0.0)
        rig.turn()
    a, b = rig.mac.servers
    assert a.number != b.number and a.told and b.told
    one.close()
    rig.turn()
    assert a.stopped and not b.stopped
    three = rig.out("other")
    c = sent(rig, three, tex)
    assert c.name == "other" and c.told and [s.name for s in rig.mac.servers if not s.stopped] == ["hs", "other"]


def test_why_it_cannot_be_sent_is_said(rig):
    out, tex = rig.out(), rig.picture((4, 4), RED, RED)
    rig.why = "Syphon could not make the server"
    for _ in range(3):
        out.publish(tex, 0.0)
        rig.turn()
    assert out.status == "error: RuntimeError: Syphon could not make the server"
    rig.why, rig.mac.broken = "", True
    other = rig.out("b")
    sent(rig, other, tex)
    assert "CGLTexImageIOSurface2D" in other.status
    rig.mac.broken = False
    rig.now[0] += 10
    sent(rig, other, tex)
    assert other.status == "sending"
    outs = [rig.out(str(i)) for i in range(PLACES)]
    assert outs[-1].status == "error: too many Syphon servers"


def test_by_way_of_the_real_program_the_clients_are_told_soon(tmp_path):
    from devices._12 import until
    running = source_program(tmp_path, "hardware.syphon_out")
    servers = Servers(running.hub)
    try:
        place = servers.place()
        servers.want(place, "hs", (8, 6))
        assert until(lambda: (servers.hear(), servers.made.get(place))[1] == (7, 8, 6), 20)
        made = Path(running.engine.dir).parent / "told"
        for n in range(1, 4):
            servers.drew(place)
            assert until(lambda n=n: made.exists() and made.read_text().count("hs") >= n, 2)
        servers.drop(place)
        assert until(lambda: made.read_text().endswith("stopped\n"), 2)
    finally:
        running.close()


@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="Syphon is macOS's")
def test_a_real_server_shows_what_the_engine_drew_and_outlives_its_program(tmp_path, gl_window_ok):
    pytest.importorskip("syphon")
    from support.media_live import _gl_context

    from hyperspace.media.syphonclient import SyphonFeeds
    from hyperspace.media_tex import MediaTextures
    made = _gl_context()
    if made is None:
        pytest.skip("no GL context")
    glfw, win, ctx = made
    running = source_program(tmp_path, "hyperspace.syphonsink")
    out = publish.SyphonOut("hs-sink", ctx, Servers(running.hub))
    feeds, mt = SyphonFeeds(), MediaTextures(ctx)
    src = feeds.open("hs-sink")
    tex = ctx.texture((64, 32), 4)
    fbo = ctx.framebuffer([tex])

    def until(colour, wait=15.0):
        end = time.monotonic() + wait
        while time.monotonic() < end:
            glfw.poll_events()
            fbo.clear(*colour)
            fbo.clear(0.0, 1.0, 0.0, 1.0, viewport=(0, 0, 64, 8))
            out.publish(tex, time.monotonic())
            got = mt.texture("a", src.gl_poll())
            if got is not None and got.size == (64, 32):
                px = np.frombuffer(got.read(), np.uint8).reshape(32, 64, 4)
                if tuple(px[30, 9]) == tuple(round(c * 255) for c in colour) and tuple(px[1, 9]) == (0, 255, 0, 255):
                    return True
            time.sleep(0.016)
        return False
    try:
        assert until(RED), (out.status, [d.name for d in feeds.dir.servers()])
        signalled = src.signalled
        assert until(BLUE) and src.signalled > signalled and out.status == "sending"
    finally:
        out.close()
        src._drop()
        feeds.close()
        mt.release()
        running.close()
        ctx.release()
        glfw.destroy_window(win)
        glfw.terminate()


def test_a_hub_with_no_program_is_waited_for(ctx):
    out = publish.SyphonOut("hs", ctx, Servers(sources.Hub()))
    out.publish(ctx.texture((4, 4), 4), 0.0)
    assert out.status == "waiting" and out.fps == 0.0
    out.close()
