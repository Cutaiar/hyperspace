"""Every picture a page draws reaches a panel in a process of its own
(`media.remote.Pictures` over the control API's JSON, `media.shared` on the
engine's side, the stand-in transport in place of Syphon): a swatch, a
wireframe, a channel's picture, a loadable patch's thumbnail, the GRAPH
backdrop the Canvas node or the deck off air makes, and an atlas's
pictures past its cells, each drawn with something in it; a glyph drawn by
the panel itself. A picture nobody holds is neither drawn, nor copied, nor
published, and two panels asking for one picture share one publish."""

from __future__ import annotations

import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
from PIL import Image
from support.undo import boot
from support.wire import over_wire  # noqa: F401

from hyperspace import surface, ui_client
from hyperspace.library import thumb_path
from hyperspace.media import remote as R
from hyperspace.media import shared as S
from hyperspace.surface import patchpics

DT = 1 / 60
SWATCH = 64
NODES = [f"fx.{k}.slot.1" for k in range(S.CELLS + 12)]


class Clock:
    def __init__(self, t: float = 100.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def _painted(ctx, size, rgb):
    return ctx.texture(size, 4, bytes([*rgb, 255]) * (size[0] * size[1]))


class Thumbs:
    """A deck's node thumbnails (`outputs.PreviewTextures`): one painted per node."""

    def __init__(self, ctx):
        self.tex = {n: _painted(ctx, (192, 108), (40, 160 + k % 90, 220)) for k, n in enumerate(NODES)}
        self.made = dict.fromkeys(NODES, 1.0)
        self.wanted = 0

    def want(self, how):
        self.wanted += 1

    def get(self, name):
        return self.tex.get(name)

    def shade(self, name):
        return 1.0


class Renderer:
    """The deck's renderer as the pictures read it, each picture a painted
    texture, counting what it was asked to draw."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.swatches = {m: _painted(ctx, (SWATCH, SWATCH), (200, 20 * m, 40)) for m in range(4)}
        self.swatch_of = None
        self.wire = _painted(ctx, (128, 128), (255, 255, 255))
        self.wire_asked = None
        self.media = _painted(ctx, (320, 180), (10, 200, 90))
        self.media_watch: set[str] = set()
        self.uploads: dict = {}
        self.thumbs = Thumbs(ctx)
        self.drawn = {"swatch": 0, "wire": 0, "channel": 0}

    def want_swatches(self, name):
        self.swatch_of = name
        self.drawn["swatch"] += 1

    def swatch(self, mode, name=None):
        return self.swatches.get(mode) if name == self.swatch_of else None

    def swatch_drawn(self, mode):
        return 1

    def want_wire(self, px, name):
        self.wire_asked = (px, 0.0, name)
        self.drawn["wire"] += 1

    def wire_texture(self):
        return self.wire if self.wire_asked is not None else None

    def media_shown(self, c):
        if c not in self.media_watch:
            return None
        self.drawn["channel"] += 1
        return self.media, False

    def ui_texture(self, key):
        return self.uploads.get(key)

    def ui_upload(self, key, size, data):
        self.uploads[key] = self.ctx.texture(tuple(size), 4, bytes(data))


class Preview:
    """The panel window's backdrop (`outputs.Preview`): the Canvas node's own picture."""

    def __init__(self, ctx):
        self.tex = _painted(ctx, (160, 90), (230, 120, 0))
        self.own = True
        self.wanted = 0

    def want(self):
        self.wanted += 1


pytestmark = pytest.mark.usefixtures("over_wire")


def _rig(tmp_path, ctx, panels: int = 1):
    r = boot(tmp_path / "home")
    r.ctx = ctx
    lib = r.loaded_patch.lib
    Image.new("RGB", (64, 36), (200, 40, 200)).save(thumb_path(lib.loaded_patch.save_as("ALPHA")))
    r.clock = Clock()
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.rend = r.deck.renderer = Renderer(ctx)
    r.api.preview = Preview(ctx)
    r.loop = R.Loopback(r.clock)
    r.api.shared = S.Shared(r.loop.out, kind=R.LoopOut.kind, clock=r.clock)
    r.shared = []
    real = r.api.share_picture
    r.api.share_picture = lambda *a, **k: r.shared.append(a[1]) or real(*a, **k)
    r.panels = []
    for _ in range(panels):
        pics = R.Pictures(r.loop.source, ctx=ctx, clock=r.clock)
        pc = ui_client.PanelClient(r.api, r.cd, pictures=pics)
        r.panels.append(NS(pc=pc, pics=pics))
    return r


def _frames(r, n, pages=None):
    """`n` frames of each panel and of the engine, in that order: a page's
    asks, the panel's frame, then the engine's frame after its draw."""
    for _ in range(n):
        r.clock.t += DT
        for p in r.panels:
            if pages is not None:
                pages(p.pc)
            p.pc.frame()
        for p in r.panels:
            p.pc.device.poll(DT, r.clock.t)     # what it has just sent, delivered and read
        r.api.shared.frame(r.ctx)
        patchpics.wait(r.api)


def _texels(pics, got):
    """What `got` (a picture answer) shows: its texels in the panel's
    texture, between its corners."""
    tex = next((f.tex for f in pics.feeds.values() if f.tex is not None and f.tex.glo == got["glo"]), None)
    if tex is None and pics.glyphs is not None and pics.glyphs.tex is not None:
        tex = pics.glyphs.tex
    assert tex is not None and tex.glo == got["glo"]
    w, h = tex.size
    px = np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)
    xs = sorted(round(v * w) for v in (got["uv0"][0], got["uv1"][0]))
    ys = sorted(round(v * h) for v in (got["uv0"][1], got["uv1"][1]))
    return px[ys[0]:max(ys[1], ys[0] + 1), xs[0]:max(xs[1], xs[0] + 1)]


# each kind: what a page asks, the picture it then draws, and what the engine is asked to draw for it
KINDS = {
    "swatch": (["pattern.1:0", "pattern.1:1", "pattern.1:2", "pattern.1:3"], "pattern.1:2", "swatch"),
    "wire": (["shape.1:128"], "shape.1", "wire"),
    "channel": (["a"], "a", "channel"),
    "patch": (["ALPHA"], "ALPHA", None),
    "canvas": (["backdrop"], "backdrop", None),
}


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_each_kind_is_drawn_in_a_panel_process_with_something_in_it(tmp_path, ctx, kind):
    r = _rig(tmp_path, ctx)
    ids, pid, _ = KINDS[kind]
    got = None

    def page(pc):
        nonlocal got
        pc.ask_pictures(kind, ids)
        got = pc.picture(kind, pid)

    _frames(r, 30, page)
    p = r.panels[0]
    assert got is not None, f"{kind}: nothing drawn"
    assert r.shared
    seen = _texels(p.pics, got)
    assert seen.size and seen[..., :3].max() > 0


def test_the_backdrop_is_output_1s_picture_while_the_deck_is_on_air_and_its_canvas_node_draws_none(
        tmp_path, ctx):
    r = _rig(tmp_path, ctx)
    r.api.preview.own = False
    out1 = _painted(ctx, (96, 54), (0, 0, 255))

    def page(pc):
        pc.ask_pictures("canvas", ["backdrop", "on_air"])

    for _ in range(20):
        r.clock.t += DT
        page(r.panels[0].pc)
        r.panels[0].pc.frame()
        r.panels[0].pc.device.poll(DT, r.clock.t)
        pic = r.api.shared.onair(ctx, lambda c: None)
        if pic is not None:
            pic.publish(out1, r.clock.t)
        r.api.shared.frame(ctx)
    pics = r.panels[0].pics
    assert list(pics.feeds) == ["hyperspace onair"]          # one picture, read once
    assert r.api.preview.wanted == 0                          # and the backdrop never copied for it
    assert r.panels[0].pc.picture("canvas", "backdrop")["glo"] == out1.glo


def test_a_glyph_is_drawn_by_the_panel_itself_and_asks_the_engine_nothing(tmp_path, ctx):
    r = _rig(tmp_path, ctx)
    got = None

    def page(pc):
        nonlocal got
        pc.ask_pictures("glyph", [])
        got = pc.picture("glyph", "3")

    end = time.monotonic() + 60.0              # the glyphs are drawn on a thread of their own
    while got is None and time.monotonic() < end:
        _frames(r, 1, page)
        time.sleep(0.01)
    p = r.panels[0]
    assert got is not None and not r.shared
    assert r.api.shared.asked == {} and r.loop.servers == {}
    assert _texels(p.pics, got)[..., 3].max() > 0           # white, the glyph its alpha


def test_an_atlas_past_its_cells_draws_the_rest_from_a_second_page(tmp_path, ctx):
    r = _rig(tmp_path, ctx)
    drawn = {}

    def page(pc):
        pc.ask_pictures("node", {n: "picture" for n in NODES})
        drawn.update({n: pc.picture("node", n) for n in NODES})

    _frames(r, 30, page)
    assert all(drawn[n] is not None for n in NODES), [n for n in NODES if drawn[n] is None]
    assert sorted(k for k in r.api.shared.pics if k.startswith("nodes")) == ["nodes 1", "nodes 1 page 2"]
    pics = r.panels[0].pics
    for n in (NODES[0], NODES[S.CELLS - 1], NODES[S.CELLS], NODES[-1]):
        seen = _texels(pics, drawn[n])
        assert seen[..., 2].max() == 220                     # the thumbnail's blue, in its cell
    assert drawn[NODES[0]]["glo"] != drawn[NODES[-1]]["glo"]


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_kind_nobody_holds_is_not_drawn_copied_or_published(tmp_path, ctx, kind):
    r = _rig(tmp_path, ctx)
    ids, pid, draws = KINDS[kind]
    _frames(r, 10)                                          # no page asks
    assert r.api.shared.asked == {} and r.api.shared.pics == {} and r.loop.servers == {}
    assert r.rend.drawn == {"swatch": 0, "wire": 0, "channel": 0} and r.api.preview.wanted == 0
    assert r.rend.uploads == {} and r.rend.thumbs.wanted == 0

    def page(pc):
        pc.ask_pictures(kind, ids)
        pc.picture(kind, pid)

    _frames(r, 10, page)
    assert r.loop.servers, f"{kind}: never published"
    for _ in range(int((S.HOLD_S + R.LET_GO_S) / DT) + 2):     # the page no longer shows it: the holds lapse
        _frames(r, 1)
    assert r.api.shared.asked == {} and r.api.shared.pics == {} and r.loop.servers == {}
    assert r.panels[0].pics.feeds == {} and r.panels[0].pics.wishes == {}
    before = (dict(r.rend.drawn), r.api.preview.wanted, len(r.rend.uploads))
    _frames(r, 30)
    assert (r.rend.drawn, r.api.preview.wanted, len(r.rend.uploads)) == before
    if draws is not None:
        assert before[0][draws] > 0                          # it was drawn while held


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_two_panels_asking_for_one_picture_share_one_publish(tmp_path, ctx, kind):
    r = _rig(tmp_path, ctx, panels=2)
    ids, pid, _ = KINDS[kind]
    made = []
    out = r.api.shared.make
    r.api.shared.make = lambda name, c: made.append(name) or out(name, c)

    def page(pc):
        pc.ask_pictures(kind, ids)
        pc.picture(kind, pid)

    _frames(r, 30, page)
    assert len(made) == 1 and len(r.loop.servers) == 1
    (server,) = r.loop.servers
    holders = next(iter(r.api.shared.asked.values()))
    assert set(holders) == {p.pc.me.id for p in r.panels}
    assert all(server in p.pics.feeds for p in r.panels)
    frames = r.loop.servers[server].frames
    _frames(r, 1, page)
    assert r.loop.servers[server].frames - frames <= 1        # one publish a frame, whoever reads
