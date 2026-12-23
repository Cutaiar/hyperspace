"""A panel process's pictures (`media.remote`): the reader that sees output
1's frames, paced half a frame behind its new-frame signals; the seam
a panel's client hands its texture pictures to, asking the engine while a
page shows them and letting go when none does; the engine's atlases of node
thumbnails, effect tiles and media thumbnails; and the GRAPH canvas going
the other way while the engine reads ``panel:graph``."""

from __future__ import annotations

import random
from types import SimpleNamespace

import numpy as np
import pytest

from hyperspace.media import live
from hyperspace.media import remote as R
from hyperspace.media import shared as S
from hyperspace.media.panel import PanelSource
from hyperspace.media.syphon import SyphonSource
from hyperspace.surface import pictures as P
from hyperspace.surface.refusal import Refusal

PERIOD = 1 / 60


# ---- a fake Syphon: frames at a jittered 60 Hz, read by the app's SyphonSource


class Clock:
    def __init__(self, t: float = 0.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class FakeServer:
    """Frames published at `period` from `phase`, each within ±`jitter` of
    its slot, each signalled `lag` after its publish."""

    def __init__(self, *, phase: float, jitter: float, period: float = PERIOD, lag: float = 0.0005,
                 seed: int = 0, frames: int = 2000):
        rnd = random.Random(seed)
        self.at = [k * period + phase + rnd.uniform(-jitter, jitter) for k in range(frames)]
        self.lag = lag
        self.client = None

    def newest(self, t: float) -> int | None:
        """The frame the server's surface holds at `t`."""
        k = None
        for i, at in enumerate(self.at):
            if at > t:
                break
            k = i
        return k

    def run_to(self, t: float) -> None:
        """Every signal up to `t` delivered to the client's handler, each at
        its own time (Syphon's thread hears it as it comes)."""
        cl = self.client
        if cl is None:
            return
        now = cl.clock.t
        while cl.told < len(self.at) and self.at[cl.told] + self.lag <= t:
            cl.clock.t = self.at[cl.told] + self.lag
            cl.told += 1
            cl.handler(cl)
        cl.clock.t = now


class FakeImage:
    def __init__(self, k: int):
        self.k = k

    def textureSize(self):
        return SimpleNamespace(width=1920, height=1080)

    def textureName(self):
        return 1000 + self.k


class FakeClient:
    def __init__(self, server: FakeServer, clock: Clock, handler):
        self.server, self.clock, self.handler = server, clock, handler
        self.told = 0
        self.read_at: int | None = None
        self.is_valid = True
        server.client = self

    @property
    def has_new_frame(self):
        return self.server.newest(self.clock()) != self.read_at

    @property
    def new_frame_image(self):
        k = self.read_at = self.server.newest(self.clock())
        return None if k is None else FakeImage(k)

    def stop(self):
        pass


def _syphon(monkeypatch, server: FakeServer, clock: Clock) -> None:
    fake = SimpleNamespace(SyphonOpenGLClient=lambda desc, new_frame_handler: FakeClient(
        server, clock, new_frame_handler))
    monkeypatch.setattr(live, "need", lambda lib: fake)


def _read(server: FakeServer, clock: Clock, *, how: str, phase: float = 0.0, jitter: float = 0.001,
          work: float = 0.004, seconds: float = 20.0, seed: int = 1) -> tuple[float, float | None]:
    """The reader of `server` for `seconds`: ``fixed``, a 60 Hz loop at
    `phase` within ±`jitter`; ``paced``, the panel process's loop, sleeping
    `Pace.wait` and then working `work` (and up to `jitter` more). The
    share of the server's frames it read (by the frames' names) after the
    first second, and the share `Seen` counted from the signals."""
    rnd = random.Random(seed)
    pace = R.Pace()
    src = SyphonSource("syphon:engine/hyperspace onair", lambda: SimpleNamespace(uuid="u"), clock=clock,
                       heard=pace.signal if how == "paced" else None)
    src._opened()
    seen_counter, got = R.Seen(), set()
    warm, end = 1.0, 1.0 + seconds
    m, t = 0, phase

    def read_at(at: float) -> None:
        clock.t = at
        server.run_to(at)
        f = src.gl_poll()
        if at >= warm:
            seen_counter.read(src.signalled)
            if f is not None:
                got.add(f.texture)

    while t < end:
        if how == "paced":
            server.run_to(t)
            t += pace.wait(t) if len(pace.times) >= 2 else PERIOD
            read_at(t)
            t += work + rnd.uniform(0.0, jitter)
        else:
            read_at(m * PERIOD + phase + rnd.uniform(-jitter, jitter))
            m += 1
            t = m * PERIOD + phase
    published = {1000 + k for k, at in enumerate(server.at) if warm + 0.05 <= at <= end - 0.05}
    return len(got & published) / len(published), seen_counter.share


@pytest.mark.parametrize("phase", [0.0, 0.004, 0.008, 0.012, 0.016])
@pytest.mark.parametrize("seed", [1, 2])
@pytest.mark.parametrize("jitter", [0.003, 0.005])
def test_a_paced_reader_sees_at_least_95_percent_of_a_jittered_60_hz_server(monkeypatch, phase, seed, jitter):
    clock = Clock()
    server = FakeServer(phase=phase, jitter=jitter, seed=seed)
    _syphon(monkeypatch, server, clock)
    share, counted = _read(server, clock, how="paced", seed=seed)
    assert share >= 0.95
    assert counted is not None and counted >= 0.95


def test_a_reader_whose_loop_meets_the_servers_misses_frames_and_paced_it_does_not(monkeypatch):
    clock = Clock()
    server = FakeServer(phase=0.008, jitter=0.003, seed=3)
    _syphon(monkeypatch, server, clock)
    fixed, counted = _read(server, clock, how="fixed", phase=0.008)
    assert fixed < 0.9                          # two 60 Hz loops meeting: the failure
    assert counted == pytest.approx(fixed, abs=0.05)    # and the signals' count says so
    clock = Clock()
    server = FakeServer(phase=0.008, jitter=0.003, seed=3)
    _syphon(monkeypatch, server, clock)
    paced, _ = _read(server, clock, how="paced")
    assert paced >= 0.95


def test_pace_reads_half_a_period_after_the_signals_and_nothing_before_two():
    pace = R.Pace()
    assert pace.wait(5.0) == 0.0
    for k in range(40):
        pace.signal(10.0 + k * PERIOD + 0.002)
    assert pace.spacing() == pytest.approx(PERIOD)
    now = 10.0 + 40 * PERIOD
    target = (now + pace.wait(now) - 0.002 - 10.0) % PERIOD
    assert target == pytest.approx(PERIOD / 2, abs=1e-6)
    assert 0.0 <= pace.wait(now + 0.003) < PERIOD


def test_seen_counts_a_frame_per_read_that_heard_any_and_each_extra_signal_as_missed():
    seen = R.Seen()
    assert seen.share is None
    for count in (5, 6, 6, 8, 9):               # the first read only notes where it starts
        seen.read(count)
    assert (seen.seen, seen.missed) == (3, 1)
    assert seen.share == pytest.approx(0.75)


# ---- the seam: what a page asks, asked of the engine while it does


class Engine:
    """A stand-in control API's `share`: what it was asked, and its answers."""

    def __init__(self, loop: R.Loopback, clock: Clock):
        self.loop, self.clock = loop, clock
        self.asked: list[tuple] = []
        self.cells: dict[str, dict] = {}
        self.wanted = False

    def __call__(self, kind, pid, ids, page=0):
        self.asked.append((kind, pid, ids) if not page else (kind, pid, ids, page))
        if kind in ("output", "canvas"):
            out = self.loop.servers.get("hyperspace onair")
            shown = out is not None and out.tex is not None
            return {"transport": "loopback", "server": "hyperspace onair", "hold": 3.0,
                    "size": list(out.tex.size) if shown else None, "frame": out.frames if shown else 0}
        if kind == "graph":
            return {"transport": "loopback", "server": "hyperspace panel graph", "hold": 3.0,
                    "wanted": self.wanted}
        if kind == "thumb":
            return Refusal("refused", "no")
        server = f"hyperspace {kind}s 1"
        server = server if not page else f"{server} page {page + 1}"
        out = self.loop.servers.get(server)
        return {"transport": "loopback", "server": server, "hold": 3.0,
                "size": list(S.ATLAS), "frame": 0 if out is None else out.frames,
                "cells": {n: c for n, c in self.cells.items() if n in ids}}


@pytest.fixture
def seam(ctx):
    clock = Clock(100.0)
    loop = R.Loopback(clock)
    eng = Engine(loop, clock)
    pics = R.Pictures(loop.source, ctx=ctx, clock=clock)
    pics.attach(eng)
    return SimpleNamespace(clock=clock, loop=loop, eng=eng, pics=pics)


def _frames(s, n: int, dt: float = PERIOD, pages=None) -> None:
    for _ in range(n):
        s.clock.t += dt
        s.pics.frame()
        if pages is not None:
            pages()


def test_a_texture_picture_is_the_seams_and_a_hue_is_numbers_through_the_api():
    assert R.Pictures.owns("canvas") and R.Pictures.owns("node") and R.Pictures.owns("swatch")
    assert not R.Pictures.owns("hue")


def test_a_canvas_picture_is_asked_by_its_id_then_again_as_the_decks_may_move(seam, ctx):
    tex = ctx.texture((64, 36), 4)
    out = seam.loop.out("hyperspace onair", ctx)

    def page():
        seam.pics.ask("canvas", ["on_air", "backdrop"])
        seam.pics.picture("canvas", "on_air")

    page()
    _frames(seam, 1, pages=page)
    assert sorted(seam.eng.asked) == [("canvas", "backdrop", None), ("canvas", "on_air", None)]
    out.publish(tex, 1.0)
    _frames(seam, int(R.WHOLE_S / PERIOD) - 2, pages=page)
    assert len(seam.eng.asked) == 2
    _frames(seam, 4, pages=page)
    assert len(seam.eng.asked) == 4
    got = seam.pics.picture("canvas", "on_air")
    assert got["glo"] == tex.glo and got["size"] == [64, 36]
    assert (got["uv0"], got["uv1"]) == ([0.0, 1.0], [1.0, 0.0])
    # the backdrop the engine answers with output 1's server: the same picture, one reader
    assert seam.pics.picture("canvas", "backdrop")["glo"] == tex.glo
    assert list(seam.pics.feeds) == ["hyperspace onair"]


def test_a_new_sessions_engine_is_asked_every_picture_at_the_next_frame(seam, ctx):
    seam.loop.out("hyperspace onair", ctx).publish(ctx.texture((64, 36), 4), 1.0)

    def page():
        seam.pics.ask("canvas", ["on_air"])

    page()
    _frames(seam, 2, pages=page)
    assert len(seam.eng.asked) == 1                      # held: not asked again within its hold
    again = Engine(seam.loop, seam.clock)
    seam.pics.attach(again)
    _frames(seam, 1, pages=page)
    assert again.asked == [("canvas", "on_air", None)] and len(seam.eng.asked) == 1


def test_a_picture_no_page_asks_for_is_let_go_and_never_asked_again(seam, ctx):
    tex = ctx.texture((64, 36), 4)
    seam.loop.out("hyperspace onair", ctx).publish(tex, 1.0)
    seam.pics.ask("canvas", ["on_air"])
    _frames(seam, 2)
    assert "hyperspace onair" in seam.pics.feeds
    _frames(seam, int(R.LET_GO_S / PERIOD) + 2)
    assert seam.pics.feeds == {} and seam.pics.wishes == {}
    n = len(seam.eng.asked)
    _frames(seam, 300)
    assert len(seam.eng.asked) == n


def test_an_atlas_is_asked_with_the_pages_names_soon_after_they_change(seam, ctx):
    names = {"shape.1": "scene"}

    def page():
        seam.pics.ask("node", dict(names))

    page()
    _frames(seam, 1, pages=page)
    assert seam.eng.asked[-1] == ("node", "", {"shape.1": "scene"})
    names["fx.1.slot.1"] = "picture"
    _frames(seam, int(R.CHANGED_S / PERIOD) + 1, pages=page)
    assert seam.eng.asked[-1] == ("node", "", {"shape.1": "scene", "fx.1.slot.1": "picture"})
    n = len(seam.eng.asked)
    _frames(seam, 3, pages=page)                # no cell yet: asked again every `CELLS_S`
    assert len(seam.eng.asked) == n
    _frames(seam, int(R.CELLS_S / PERIOD), pages=page)
    assert len(seam.eng.asked) == n + 1


def test_a_node_cell_is_answered_in_the_in_process_words(seam, ctx):
    atlas = ctx.texture(S.ATLAS, 4)
    seam.loop.out("hyperspace nodes 1", ctx).publish(atlas, 1.0)
    seam.eng.cells["shape.1"] = S.cell_answer(9, (192, 108), 0.5)

    def page():
        seam.pics.ask("node", {"shape.1": "scene"})

    page()
    _frames(seam, 2, pages=page)
    got = seam.pics.picture("node", "shape.1")
    assert got["glo"] == atlas.glo
    cell = S.cell_answer(9, (192, 108), 0.5)
    assert (got["uv0"], got["uv1"]) == (list(cell["uv0"]), list(cell["uv1"]))
    assert got["size"] == got["made_from"] == [192, 108] and got["shade"] == 0.5
    assert seam.pics.picture("node", "text.1") is None


def test_kinds_with_nothing_published_draw_nothing_and_a_refusal_is_asked_again_only_after_a_hold(seam):
    assert seam.pics.picture("swatch", "pattern.1:0") is None
    assert seam.pics.picture("glyph", "3") is None

    def page():
        seam.pics.ask("thumb", ["clip.mov"])

    page()
    _frames(seam, 30, pages=page)
    assert [a[0] for a in seam.eng.asked] == ["thumb"]
    assert seam.pics.picture("thumb", "clip.mov") is None


def test_the_stand_in_draws_a_test_pattern_for_a_picture_published_in_another_process(ctx):
    clock = Clock(100.0)
    elsewhere = R.Loopback(clock)
    eng = Engine(elsewhere, clock)
    elsewhere.out("hyperspace onair", ctx).publish(ctx.texture((1920, 1080), 4), 1.0)
    pics = R.Pictures(R.Loopback(clock).source, ctx=ctx, pattern=True, clock=clock)
    pics.attach(eng)
    pics.ask("canvas", ["on_air"])
    clock.t += PERIOD
    pics.frame()
    got = pics.picture("canvas", "on_air")
    assert got is not None and got["size"] == [1920, 1080]
    assert got["glo"] != 0 and got["glo"] == pics._patterns["canvas"].glo
    pics.close()


# ---- the engine's side: the atlases and the canvas's want


class Thumbs:
    def __init__(self, ctx):
        self.ctx, self.tex, self.made, self.wants = ctx, {}, {}, []

    def paint(self, name, rgb, size=(192, 108), at=1.0):
        self.tex[name] = self.ctx.texture(size, 4, bytes([*rgb, 255]) * (size[0] * size[1]))
        self.made[name] = at

    def get(self, name):
        return self.tex.get(name)

    def shade(self, name):
        return 1.0

    def want(self, how):
        self.wants.append(dict(how))


class Previews:
    """An `EffectPreviews` stand-in: one atlas per file, the still red in the
    bottom-left cell, a loop frame blue beside it."""

    def __init__(self, ctx):
        self.ctx = ctx
        w, h = 2 * 192, 108
        px = np.zeros((h, w, 4), np.uint8)
        px[:, :192] = (255, 0, 0, 255)
        px[:, 192:] = (0, 0, 255, 255)
        self.tex = ctx.texture((w, h), 4, px.tobytes())
        self.wants = []

    def want(self, stills, loop=None):
        self.wants.append((list(stills), loop))

    def picture(self, name, t=None):
        k = 1 if t is not None else 0
        return self.tex, (k / 2, 1.0), ((k + 1) / 2, 0.0)


def _surface(sh, deck=None):
    deck = deck if deck is not None else SimpleNamespace(renderer=None)
    return SimpleNamespace(shared=sh, deck=deck, meta=None, deck_number=lambda by: 1,
                           deck_of=lambda by: deck)


def _panel(cid="panel"):
    return SimpleNamespace(id=cid, role="panel")


def _cell_px(out, name, cells):
    """The middle texel of cell `name` in the atlas `out` last published, as a person sees it."""
    x, y, w, h = cells[name]["rect"]
    px = np.frombuffer(out.tex.read(), np.uint8).reshape(S.ATLAS[1], S.ATLAS[0], 4)[::-1]
    return tuple(px[y + h // 2, x + w // 2])


def test_an_effect_atlas_holds_each_tiles_still_and_the_played_ones_loop(ctx):
    loop, clock = R.Loopback(), Clock(100.0)
    sh = S.Shared(loop.out, kind="loopback", clock=clock)
    prev = Previews(ctx)
    surface = _surface(sh, SimpleNamespace(renderer=SimpleNamespace(effect_previews=lambda: prev)))
    by = _panel()
    got = P.share(surface, by, "effect", "glow", ["blur", "glow"])
    assert got["server"] == "hyperspace effects 1" and got["cells"] == {}
    sh.frame(ctx)
    got = P.share(surface, by, "effect", "glow", ["blur", "glow"])
    assert set(got["cells"]) == {"blur", "glow"}
    out = loop.servers["hyperspace effects 1"]
    assert _cell_px(out, "blur", got["cells"]) == (255, 0, 0, 255)
    assert _cell_px(out, "glow", got["cells"]) == (0, 0, 255, 255)
    assert prev.wants[-1] == (["blur", "glow"], "glow")
    assert got["cells"]["blur"]["rect"][2:] == (192, 108)


def test_a_media_thumbnail_atlas_is_the_panels_and_its_uploads_stand_upright(ctx, monkeypatch):
    loop, clock = R.Loopback(), Clock(100.0)
    sh = S.Shared(loop.out, kind="loopback", clock=clock)
    px = np.zeros((108, 192, 4), np.uint8)
    px[:54] = (0, 255, 0, 255)                  # rows top first: its top half green
    tex = ctx.texture((192, 108), 4, px.tobytes())
    asked = []
    monkeypatch.setattr(P.media, "thumb_texture", lambda s, by, sid: (tex, (0, 0), (1, 1)))
    monkeypatch.setattr(P.media, "ask_thumbs", lambda s, by, sids: asked.append(list(sids)))
    surface = _surface(sh)
    assert isinstance(P.share(surface, SimpleNamespace(id="t", role="observer"), "thumb", "", ["a"]),
                      Refusal)
    P.share(surface, _panel(), "thumb", "", ["clip.mov"])
    sh.frame(ctx)
    got = P.share(surface, _panel(), "thumb", "", ["clip.mov"])
    x, y, _w, h = got["cells"]["clip.mov"]["rect"]
    out = loop.servers["hyperspace thumbs 1"]
    full = np.frombuffer(out.tex.read(), np.uint8).reshape(S.ATLAS[1], S.ATLAS[0], 4)[::-1]
    assert tuple(full[y + 10, x + 96]) == (0, 255, 0, 255)          # its top at the cell's top
    assert tuple(full[y + h - 10, x + 96]) == (0, 0, 0, 255)
    assert asked and asked[-1] == ["clip.mov"]


def test_a_node_ask_may_name_each_thumbnail_with_how_it_is_found(ctx):
    loop, clock = R.Loopback(), Clock(100.0)
    sh = S.Shared(loop.out, kind="loopback", clock=clock)
    th = Thumbs(ctx)
    th.paint("fx.1.slot.1", (255, 0, 0))
    surface = _surface(sh, SimpleNamespace(renderer=SimpleNamespace(thumbs=th)))
    P.share(surface, _panel(), "node", "", {"fx.1.slot.1": "picture"})
    sh.frame(ctx)
    assert th.wants[-1] == {"fx.1.slot.1": "picture"}
    got = P.share(surface, _panel(), "node", "", {"fx.1.slot.1": "picture"})
    assert _cell_px(loop.servers["hyperspace nodes 1"], "fx.1.slot.1", got["cells"]) == (255, 0, 0, 255)
    bad = P.share(surface, _panel(), "node", "", {"fx.1.slot.1": 3})
    assert isinstance(bad, Refusal)


def test_one_panel_is_the_canvas_and_only_while_the_engine_reads_it(ctx):
    clock = Clock(100.0)
    sh = S.Shared(R.Loopback().out, kind="loopback", clock=clock)
    remote = SimpleNamespace(gl_poll=lambda: None)
    reads = PanelSource(None, remote=remote, clock=clock)
    surface = _surface(sh)
    surface.panel_graph = reads
    first, second = _panel("panel"), _panel("panel-2")
    assert P.share(surface, first, "graph")["wanted"] is False
    reads.gl_poll()                             # a channel reads panel:graph
    assert P.share(surface, first, "graph")["wanted"] is True
    assert P.share(surface, second, "graph")["wanted"] is False
    assert P.share(surface, first, "graph")["server"] == "hyperspace panel graph"
    sh.forget("panel")
    assert P.share(surface, second, "graph")["wanted"] is True
    clock.t += live.HOLD_S
    assert P.share(surface, second, "graph")["wanted"] is False
    assert isinstance(P.share(surface, SimpleNamespace(id="o", role="observer"), "graph"), Refusal)


def test_the_engine_reads_the_remote_canvas_as_a_live_source(ctx):
    clock = Clock(100.0)
    loop = R.Loopback(clock)
    canvas = ctx.texture((128, 72), 4)
    out = loop.out("hyperspace panel graph", ctx)
    reads = PanelSource(None, remote=loop.source("hyperspace panel graph"), clock=clock)
    assert reads.gl_poll() is None and reads.wanted()
    out.publish(canvas, clock.t)
    f = reads.gl_poll()
    assert f.texture == canvas.glo and f.tex_size == (128, 72)
    assert reads.gl_poll() is f                 # no new frame: the same one held


def test_the_panel_publishes_its_canvas_only_while_wanted(seam, ctx):
    tap = SimpleNamespace(wanted=0, frame_no=0, tex=ctx.texture((64, 36), 4), at=0.0)
    tap.want = lambda: setattr(tap, "wanted", tap.wanted + 1)
    seam.pics.graph = R.GraphOut(tap, seam.loop.out)
    _frames(seam, 3)
    assert tap.wanted == 0 and "hyperspace panel graph" not in seam.loop.servers
    seam.eng.wanted = True
    _frames(seam, int(R.ASK_PART * 3.0 / PERIOD) + 1)
    assert tap.wanted >= 1
    tap.frame_no = 1                            # the frame's end grabbed the canvas
    _frames(seam, 1)
    assert seam.loop.servers["hyperspace panel graph"].frames == 1
    _frames(seam, 1)
    assert seam.loop.servers["hyperspace panel graph"].frames == 1      # no new grab, nothing sent
    seam.eng.wanted = False
    _frames(seam, int(R.ASK_PART * 3.0 / PERIOD) + 1)
    assert "hyperspace panel graph" not in seam.loop.servers


def test_a_node_ask_takes_the_test_cards_words_as_the_in_process_ask_does(ctx):
    loop, clock = R.Loopback(), Clock(100.0)
    sh = S.Shared(loop.out, kind="loopback", clock=clock)
    th = Thumbs(ctx)
    surface = _surface(sh, SimpleNamespace(renderer=SimpleNamespace(thumbs=th)))
    got = P.share(surface, _panel(), "node", "", {"fx.1.slot.1": "card", "fx.2.slot.1": "unwired",
                                                   "shape.1": "scene"})
    assert not isinstance(got, Refusal)
    sh.frame(ctx)
    assert th.wants[-1] == {"fx.1.slot.1": "card", "fx.2.slot.1": "unwired", "shape.1": "scene"}


def test_a_page_asking_more_than_an_atlas_holds_asks_the_rest_as_a_second_page(seam):
    names = [f"fx{k}" for k in range(S.CELLS + 12)]
    shown = list(names)

    def page():
        seam.pics.ask("effect", shown)

    page()
    _frames(seam, 1, pages=page)
    first = [a for a in seam.eng.asked if len(a) == 3]
    second = [a for a in seam.eng.asked if len(a) == 4]
    assert first[-1][2] == names[:S.CELLS]
    assert second[-1][2] == names[S.CELLS:] and second[-1][3] == 1
    seam.eng.cells = {n: S.cell_answer(0, None, 1.0) for n in names}
    _frames(seam, int(R.CELLS_S / PERIOD) + 1, pages=page)
    shown[:] = names[S.CELLS:] + names[:S.CELLS]            # the page scrolled: its last tiles first
    _frames(seam, int(R.CHANGED_S / PERIOD) + 1, pages=page)
    first = [a for a in seam.eng.asked if len(a) == 3]
    second = [a for a in seam.eng.asked if len(a) == 4]
    # every name keeps the page it was asked on: nothing moves, nothing is asked again
    assert first[-1][2] == names[:S.CELLS] and second[-1][2] == names[S.CELLS:]
    n = len(seam.eng.asked)
    _frames(seam, int(R.CHANGED_S / PERIOD) + 1, pages=page)
    assert len(seam.eng.asked) == n


def test_the_remote_canvas_is_opened_by_the_channels_first_hold_and_closed_by_its_last():
    held = []
    remote = SimpleNamespace(gl_poll=lambda: None, open=lambda: held.append("open"),
                             close=lambda: held.append("close"))
    reads = PanelSource(None, remote=remote)
    reads.open()
    reads.open()
    reads.close()
    assert held == ["open", "open"]
    reads.close()
    assert held == ["open", "open", "close"]


def test_a_named_syphon_source_is_one_per_server_and_outlives_the_scans():
    from hyperspace.media.syphon import SyphonKind

    kind = SyphonKind("syphon")
    src = kind.named("hyperspace panel graph")
    assert kind.named("hyperspace panel graph") is src
    kind._on = True
    kind.poll(0.0, 0.0)
    assert kind._sources["syphon:hyperspace panel graph"] is src
    src.open()
    assert src.running


# ---- pacing: how the panel's loop meets the display and the engine


class Pics:
    """What `Pacing` reads of the pictures: whether the inset is shown and how long to sleep."""

    def __init__(self, shown: bool = True, wait: float = 0.005):
        self.shown, self._wait, self.late = shown, wait, None

    def wait(self) -> float:
        return self._wait


def _pacing(mode: str):
    set_to: list[int] = []
    slept: list[float] = []
    clock = Clock(10.0)
    pacing = R.Pacing(mode, set_to.append, sleep=slept.append, clock=clock)
    return pacing, set_to, slept, clock


def test_paced_never_waits_on_the_display_sleeps_to_the_pictures_and_keeps_a_floor():
    pacing, set_to, slept, clock = _pacing(R.PACED)
    pics = Pics(wait=0.005)
    for _ in range(3):
        pacing.before(pics)
        clock.t += 0.001
        pacing.after()
    assert set_to == [0]                        # set once, never again
    assert slept == [0.005, pytest.approx(R.FLOOR_S - 0.001)] * 3
    assert pics.late is False


def test_vsync_and_late_swap_on_the_refresh_and_sleep_only_to_the_floor_and_late_reads_before_rendering():
    for mode, late in ((R.VSYNC, False), (R.LATE, True)):
        pacing, set_to, slept, clock = _pacing(mode)
        pics = Pics()
        pacing.before(pics)
        clock.t += 0.0166                       # the swap waited for the refresh
        pacing.after()
        assert set_to == [1] and slept == []
        assert pics.late is late
        pacing.before(pics)
        clock.t += 0.001                        # a driver that does not wait
        pacing.after()
        assert slept == [pytest.approx(R.FLOOR_S - 0.001)]


def test_shown_paces_while_the_inset_is_shown_and_swaps_on_the_refresh_while_not():
    pacing, set_to, slept, _clock = _pacing(R.SHOWN)
    pics = Pics(shown=False)
    for shown in (False, True, True, False):
        pics.shown = shown
        pacing.before(pics)
        pacing.after()
    assert set_to == [1, 0, 1]
    assert slept == [R.FLOOR_S, 0.005, R.FLOOR_S, 0.005, R.FLOOR_S, R.FLOOR_S]


def test_a_pressed_engine_stretches_the_panels_frames_by_the_slowdown():
    from hyperspace import gpu

    pacing, _set_to, slept, clock = _pacing(R.VSYNC)
    pics = Pics()
    pacing.before(pics)
    clock.t += 0.0166
    pacing.after()
    assert slept == []                          # an idle engine: the refresh alone
    pacing.pressure = 5.0
    pacing.before(pics)
    clock.t += 0.0166
    pacing.after()
    assert slept == [pytest.approx(0.0166 * (gpu.slowdown(5.0) - 1.0))]


@pytest.mark.parametrize("took", [0.1, 3.0])
def test_a_long_frame_while_the_engine_is_pressed_is_not_followed_by_a_long_sleep(took):
    from hyperspace import gpu

    pacing, _set_to, slept, clock = _pacing(R.VSYNC)
    pacing.pressure = 5.0
    pacing.before(Pics())
    clock.t += took
    pacing.after()
    assert slept == [pytest.approx(PERIOD * (gpu.slowdown(5.0) - 1.0))]


def test_a_pacing_is_one_of_the_named_and_an_unknown_word_is_the_default():
    with pytest.raises(ValueError):
        R.Pacing("adaptive", lambda n: None)
    assert R.pacing_of("late") == R.LATE
    assert R.pacing_of(None) == R.pacing_of("nonsense") == R.PACED


def test_a_late_panel_reads_its_pictures_before_rendering_not_in_its_frame(seam, ctx):
    tex = ctx.texture((64, 36), 4)
    out = seam.loop.out("hyperspace onair", ctx)
    out.publish(tex, 1.0)
    polls = []
    opened = seam.pics.open_feed

    def counted(server, pace):
        src = opened(server, pace)
        poll = src.gl_poll
        src.gl_poll = lambda: (polls.append(server), poll())[1]
        return src

    seam.pics.open_feed = counted

    def page():
        seam.pics.ask("canvas", ["on_air"])
        seam.pics.picture("canvas", "on_air")

    page()
    _frames(seam, 2, pages=page)
    early = len(polls)
    assert early == 2                           # a frame reads each feed
    seam.pics.late = True
    _frames(seam, 3, pages=page)
    assert len(polls) == early                  # a late frame reads no feed it has read before
    seam.pics.read()
    assert len(polls) == early + 1
    assert seam.pics.picture("canvas", "on_air")["glo"] == tex.glo


class Sized:
    def __init__(self, size):
        self.size = size


def test_a_late_read_of_a_frame_of_another_size_is_left_to_the_next_early_read():
    sizes = [(64, 36)]

    class Source:
        signalled = 0

        def gl_poll(self):
            self.signalled += 1
            return SimpleNamespace(tex_size=sizes[0], pixels=None)

    class Textures:
        def texture(self, name, f):
            return Sized(f.tex_size)

    feed = R.Feed("onair", Source(), Textures())
    first = feed.read()
    assert feed.read(late=True) is not first    # same size: read late
    sizes[0] = (128, 72)
    kept = feed.tex
    assert feed.read(late=True) is kept and feed.resized
    assert feed.read().size == (128, 72) and not feed.resized


def test_the_panel_process_paces_by_its_flag_else_this_macs_setting_else_the_default(tmp_path):
    from hyperspace import machinestore, panelmain

    assert panelmain.pace_of(panelmain._args([]), tmp_path) == R.PACED
    machinestore.write(tmp_path, machinestore.PANEL, {panelmain.PACE_KEY: "late"})
    assert panelmain.pace_of(panelmain._args([]), tmp_path) == R.LATE
    assert panelmain.pace_of(panelmain._args(["--pace", "shown"]), tmp_path) == R.SHOWN
    machinestore.write(tmp_path, machinestore.PANEL, {panelmain.PACE_KEY: "adaptive"})
    assert panelmain.pace_of(panelmain._args([]), tmp_path) == R.PACED
    with pytest.raises(SystemExit):
        panelmain._args(["--pace", "adaptive"])


# ---- the engine's side: the canvas's pictures, wires and pages


def test_a_canvas_picture_is_output_1s_where_it_is_and_the_backdrops_publish_where_it_is_not(ctx):
    loop, clock = R.Loopback(), Clock(100.0)
    sh = S.Shared(loop.out, kind="loopback", clock=clock)
    surface = _surface(sh)
    surface.preview = SimpleNamespace(own=False, tex=ctx.texture((32, 18), 4), want=lambda: None)
    by = _panel()
    for pid in ("backdrop", "output", "on_air"):            # on air, the Canvas node drawing nothing
        assert P.share(surface, by, "canvas", pid)["server"] == "hyperspace onair"
    surface.preview.own = True                              # the Canvas node's own picture behind
    assert P.share(surface, by, "canvas", "backdrop")["server"] == "hyperspace backdrop 1"
    assert P.share(surface, by, "canvas", "output")["server"] == "hyperspace onair"
    assert P.share(surface, by, "canvas", "on_air")["server"] == "hyperspace onair"
    sh.frame(ctx)
    assert loop.servers["hyperspace backdrop 1"].tex is surface.preview.tex
    assert isinstance(P.share(surface, by, "canvas", "floor"), Refusal)
    assert isinstance(P.share(surface, SimpleNamespace(id="o", role="observer"), "canvas", "on_air"), Refusal)


def test_off_air_the_backdrop_is_the_decks_own_and_output_1_is_none_while_the_canvas_node_draws(
        ctx, monkeypatch):
    sh = S.Shared(R.Loopback().out, kind="loopback", clock=Clock(100.0))
    surface = _surface(sh)
    surface.preview = SimpleNamespace(own=False, tex=None, want=lambda: None)
    monkeypatch.setattr(P.onair, "off_air", lambda s, by: True)
    assert P.share(surface, _panel(), "canvas", "backdrop")["server"] == "hyperspace backdrop 1"
    assert P.share(surface, _panel(), "canvas", "output")["server"] == "hyperspace backdrop 1"
    surface.preview.own = True
    assert P.share(surface, _panel(), "canvas", "output")["server"] is None
    assert P.share(surface, _panel(), "canvas", "on_air")["server"] == "hyperspace onair"


def test_a_canvas_picture_the_engine_has_none_of_draws_nothing(seam):
    def nothing(kind, pid, ids, page=0):
        return {"transport": "loopback", "server": None, "size": None, "frame": 0, "hold": 3.0}

    seam.pics.attach(nothing)
    seam.pics.ask("canvas", ["output"])
    _frames(seam, 3)
    assert seam.pics.picture("canvas", "output") is None and seam.pics.feeds == {}


def test_a_wire_is_asked_by_its_size_and_drawn_by_its_node(seam, ctx):
    tex = ctx.texture((96, 96), 4)

    def share(kind, pid, ids, page=0):
        seam.eng.asked.append((kind, pid, ids))
        out = seam.loop.servers.get("hyperspace wire 1")
        return {"transport": "loopback", "server": "hyperspace wire 1", "hold": 3.0,
                "size": [96, 96], "frame": 0 if out is None else out.frames,
                "uv0": [0.0, 1.0], "uv1": [1.0, 0.0]}

    seam.pics.attach(share)
    seam.loop.out("hyperspace wire 1", ctx).publish(tex, 1.0)

    def page():
        seam.pics.ask("wire", ["shape.1:96"])

    page()
    _frames(seam, 2, pages=page)
    assert seam.eng.asked == [("wire", "shape.1:96", None)]
    got = seam.pics.picture("wire", "shape.1")
    assert got["glo"] == tex.glo and got["size"] == [96, 96]


def test_the_engine_refuses_a_page_past_its_last_and_a_wire_with_no_size(ctx):
    sh = S.Shared(R.Loopback().out, kind="loopback", clock=Clock(100.0))
    surface = _surface(sh, SimpleNamespace(renderer=None))
    assert isinstance(P.share(surface, _panel(), "node", "", ["a"], S.PAGES), Refusal)
    assert isinstance(P.share(surface, _panel(), "node", "", ["a"], True), Refusal)
    assert P.share(surface, _panel(), "node", "", ["a"], 1)["server"] == "hyperspace nodes 1 page 2"
    assert isinstance(P.share(surface, _panel(), "wire", "shape.1"), Refusal)
    assert isinstance(P.share(surface, _panel(), "channel", ""), Refusal)


def test_a_frame_with_no_ask_keeps_an_atlass_pages_and_their_readers(seam, ctx):
    names = [f"fx{k}" for k in range(S.CELLS + 10)]
    seam.eng.cells = {n: S.cell_answer(0, None, 1.0) for n in names}
    seam.loop.out("hyperspace effects 1 page 2", ctx).publish(ctx.texture(S.ATLAS, 4), 1.0)

    def page():
        seam.pics.ask("effect", names)

    page()
    _frames(seam, 3, pages=page)
    feed = seam.pics.feeds["hyperspace effects 1 page 2"]
    _frames(seam, 1)                            # the page skipped its draw
    assert seam.pics.feeds["hyperspace effects 1 page 2"] is feed
    assert seam.pics.picture("effect", names[-1]) is not None


def test_drawing_a_picture_no_page_asks_for_asks_the_engine_nothing(seam):
    for _ in range(30):
        seam.pics.picture("canvas", "output")
        seam.pics.picture("channel", "a")
        seam.pics.picture("node", "shape.1")
        _frames(seam, 1)
    assert seam.eng.asked == [] and seam.pics.wishes == {}


def test_a_wire_whose_size_changes_is_asked_again_at_once(seam):
    px = ["shape.1:96"]

    def page():
        seam.pics.ask("wire", px)

    page()
    _frames(seam, 2, pages=page)
    assert seam.eng.asked == [("wire", "shape.1:96", None)]
    px[0] = "shape.1:200"
    _frames(seam, int(R.CHANGED_S / PERIOD) + 1, pages=page)
    assert seam.eng.asked[-1] == ("wire", "shape.1:200", None)


def test_the_wire_drawn_is_the_last_asked_so_going_back_to_a_shape_draws_it(ctx):
    sh = S.Shared(R.Loopback().out, kind="loopback", clock=Clock(100.0))
    asked = []
    tex = ctx.texture((64, 64), 4)
    rend = SimpleNamespace(wire_asked=None, wire_texture=lambda: tex)

    def want_wire(px, name):
        asked.append(name)
        rend.wire_asked = (px, 0.0, name)

    rend.want_wire = want_wire
    surface = _surface(sh, SimpleNamespace(renderer=rend))
    for node in ("shape.1", "shape.2", "shape.1"):
        got = P.share(surface, _panel(), "wire", f"{node}:64")
        sh.frame(ctx)
    assert got["server"] == "hyperspace wire 1" and asked[-1] == "shape.1"
    assert list(sh.pics) == ["wire 1"]


def test_a_whole_pictures_first_answer_gives_its_sources_corners(ctx):
    sh = S.Shared(R.Loopback().out, kind="loopback", clock=Clock(100.0))
    tex = ctx.texture((32, 18), 4)
    rend = SimpleNamespace(media_watch=set(), media_shown=lambda c: (tex, True))
    surface = _surface(sh, SimpleNamespace(renderer=rend))
    got = P.share(surface, _panel(), "channel", "a")
    assert got["frame"] == 0 and (got["uv0"], got["uv1"]) == ([0.0, 0.0], [1.0, 1.0])
