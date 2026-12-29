"""A panel in a process of its own draws the engine's pictures through the
seam its host hands its client (`media.remote.Pictures`): a texture picture
a page asks for is asked of the engine as a shared picture over the control
API's JSON and read into the panel's own context; a hue still crosses as
numbers; a client with no seam reads the render context's textures."""

from __future__ import annotations

import pytest
from support.undo import boot
from support.wire import over_wire  # noqa: F401

from hyperspace import surface, ui_client
from hyperspace.media import remote as R
from hyperspace.media import shared as S


class Clock:
    def __init__(self, t: float = 100.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


pytestmark = pytest.mark.usefixtures("over_wire")


def _rig(tmp_path, ctx, *, seam: bool = True):
    r = boot(tmp_path / "home")
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.clock = Clock()
    r.loop = R.Loopback(r.clock)
    r.api.shared = S.Shared(r.loop.out, kind=R.LoopOut.kind, clock=r.clock)
    r.pics = R.Pictures(r.loop.source, ctx=ctx, clock=r.clock) if seam else None
    r.asks = _spy(r.api)
    r.pc = ui_client.PanelClient(r.api, r.cd, pictures=r.pics)
    return r


def _spy(api) -> list[str]:
    """The names of the picture asks `api` answers, as they come."""
    seen: list[str] = []
    for name in ("share_picture", "ask_pictures"):
        real = getattr(api, name)
        setattr(api, name, lambda *a, real=real, name=name, **k: seen.append(name) or real(*a, **k))
    return seen


def _engine_frame(r, ctx, tex) -> None:
    """The engine's frame: what the panel has sent read (every request
    delivered, so no ask is left on the socket), then output 1's picture
    handed to its shared publisher."""
    r.pc.device.poll(1 / 60, r.clock.t)
    pic = r.api.shared.onair(ctx, lambda c: None)
    if pic is not None:
        pic.publish(tex, r.clock.t)
    r.api.shared.frame(ctx)


def test_the_inset_crosses_as_a_shared_picture_read_into_the_panels_context(tmp_path, ctx):
    r = _rig(tmp_path, ctx)
    out1 = ctx.texture((96, 54), 4)
    for _ in range(3):
        r.clock.t += 1 / 60
        r.pc.ask_pictures("canvas", ["on_air"])
        r.pc.picture("canvas", "on_air")
        r.pc.frame()
        _engine_frame(r, ctx, out1)
    assert set(r.api.shared.asked["onair"]) == {r.pc.me.id}
    assert "share_picture" in r.asks
    got = r.pc.picture("canvas", "on_air")
    assert got["glo"] == out1.glo and got["size"] == [96, 54]


def test_a_hidden_inset_lets_the_engine_stop_publishing(tmp_path, ctx):
    r = _rig(tmp_path, ctx)
    out1 = ctx.texture((96, 54), 4)
    r.pc.ask_pictures("canvas", ["on_air"])
    r.pc.frame()
    _engine_frame(r, ctx, out1)
    assert "onair" in r.api.shared.pics
    for _ in range(int((S.HOLD_S + R.LET_GO_S) * 60) + 2):     # the page no longer shows it
        r.clock.t += 1 / 60
        r.pc.frame()
        _engine_frame(r, ctx, out1)
    assert r.api.shared.pics == {} and r.pics.feeds == {}


def test_a_hue_is_numbers_and_still_asks_the_engine(tmp_path, ctx):
    r = _rig(tmp_path, ctx)
    for _ in range(3):
        r.pc.ask_pictures("hue", ["on"])
        assert r.pc.picture("hue", "shape.1") is None
        r.pc.frame()
    assert "hue" not in r.pics.wishes and "ask_pictures" in r.asks


def test_a_client_with_no_seam_reads_the_render_contexts_textures(tmp_path, ctx):
    r = _rig(tmp_path, ctx, seam=False)
    r.pc.ask_pictures("canvas", ["on_air"])
    assert r.pc.picture("canvas", "on_air") is None         # this engine has no panel window
    assert "share_picture" not in r.asks and r.api.shared.asked == {}
