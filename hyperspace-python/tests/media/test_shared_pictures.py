"""Pictures shared with clients in other processes (`media.shared`), with a
stand-in publisher in place of Syphon: which pictures are published, under
which names, at what rate, the node atlas's cells and what is drawn in them,
one publisher whatever the number of clients, and nothing published once no
client holds a picture."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from hyperspace.media import shared
from hyperspace.media.shared import (
    ATLAS,
    CELLS,
    HOLD_S,
    NODES_HZ,
    ONAIR,
    Shared,
    cell_answer,
    cell_rect,
    nodes_key,
)


class Clock:
    def __init__(self, t: float = 100.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class StandIn:
    """A publisher that keeps what it is handed."""

    kind = "stand-in"

    def __init__(self, name, ctx):
        self.name, self.ctx = name, ctx
        self.status = "waiting"
        self.got: list[tuple[int, int]] = []
        self.pixels = None
        self.closed = False
        self.failed: list[str] = []

    def publish(self, tex, t):
        self.got.append(tuple(tex.size))
        self.status = "sending"
        if hasattr(tex, "read"):
            w, h = tex.size
            self.pixels = np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)

    def fail(self, why):
        self.failed.append(why)
        self.status = f"error: {why}"

    def close(self):
        self.closed = True


class Made:
    """The factory: every publisher it made, in order."""

    def __init__(self):
        self.made: list[StandIn] = []

    def __call__(self, name, ctx):
        p = StandIn(name, ctx)
        self.made.append(p)
        return p


class Tap:
    def __init__(self, ctx):
        self.released = False

    def release(self):
        self.released = True


class Thumbs:
    """A `PreviewTextures` stand-in: a texture per node, when it was copied,
    and what was wanted of it."""

    def __init__(self, ctx=None):
        self.ctx = ctx
        self.tex: dict = {}
        self.made: dict = {}
        self.wants: list[dict] = []

    def paint(self, name, rgb, size=(192, 108), at=1.0):
        tex = self.tex.get(name)
        if tex is None or tuple(tex.size) != size:
            tex = self.tex[name] = self.ctx.texture(size, 4)
        tex.write(bytes([*rgb, 255]) * (size[0] * size[1]))
        self.made[name] = at

    def get(self, name):
        return self.tex.get(name)

    def shade(self, name):
        return 1.0 if name in self.made else 0.0

    def want(self, how):
        self.wants.append(dict(how))


def _w(how):
    """Node names as a client names them, each kept under its own name."""
    return {name: (name, h) for name, h in how.items()}


def _deck(thumbs):
    return SimpleNamespace(renderer=SimpleNamespace(thumbs=thumbs))


@pytest.fixture
def made():
    return Made()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def sh(made, clock):
    return Shared(made, kind="stand-in", clock=clock)


# ---- the cells ----


def test_the_cells_run_row_by_row_from_the_top_left_each_thumbnail_centred_in_its_cell():
    assert ATLAS == (1536, 540) and CELLS == 40
    assert cell_rect(0) == (0, 0, 192, 108)
    assert cell_rect(9) == (192, 108, 192, 108)
    assert cell_rect(39) == (7 * 192, 4 * 108, 192, 108)
    assert cell_rect(0, (192, 108)) == (0, 0, 192, 108)
    assert cell_rect(1, (108, 192)) == (192 + (192 - 61) // 2, 0, 61, 108)   # portrait, fitted
    assert cell_rect(2, (40, 30)) == (384 + 76, 39, 40, 30)                 # never scaled up


def test_a_cells_corners_are_in_texture_coordinates_gl_rows_bottom_first():
    got = cell_answer(9, (192, 108), 0.45)
    assert got["rect"] == (192, 108, 192, 108) and got["shade"] == 0.45
    assert got["uv0"] == pytest.approx((192 / 1536, 1 - 108 / 540))
    assert got["uv1"] == pytest.approx((384 / 1536, 1 - 216 / 540))


# ---- nothing asked, nothing published ----


def test_an_engine_nobody_asks_makes_no_publisher_and_rides_nothing_on_output_1(sh, made):
    assert sh.onair(None, Tap) is None
    sh.frame(None)
    assert made.made == [] and sh.pics == {}


# ---- output 1's picture ----


def test_an_ask_names_the_server_and_the_next_frame_makes_it_riding_output_1(sh, made):
    got = sh.ask_onair("telephone")
    assert got == {"transport": "stand-in", "server": "hyperspace onair", "size": None,
                   "frame": 0, "hold": HOLD_S}
    assert made.made == []                      # made on the frame thread, not at the ask
    rider = sh.onair("ctx", Tap)
    assert rider is not None and isinstance(rider.tap, Tap)
    assert [p.name for p in made.made] == ["hyperspace onair"] and made.made[0].ctx == "ctx"
    tex = SimpleNamespace(size=(1920, 1080))
    for k in range(3):
        rider.publish(tex, float(k))
    assert made.made[0].got == [(1920, 1080)] * 3
    assert sh.ask_onair("telephone") == {"transport": "stand-in", "server": "hyperspace onair",
                                         "size": (1920, 1080), "frame": 3, "hold": HOLD_S}


def test_a_second_client_asking_for_the_same_picture_adds_no_second_server(sh, made):
    sh.ask_onair("telephone")
    first = sh.onair(None, Tap)
    sh.ask_onair("plugin")
    assert sh.onair(None, Tap) is first
    sh.frame(None)
    assert len(made.made) == 1


def test_a_failed_server_is_said_in_the_answer(sh, made):
    sh.ask_onair("telephone")
    rider = sh.onair(None, Tap)
    rider.fail("no Syphon")
    assert made.made[0].failed == ["no Syphon"]
    assert sh.ask_onair("telephone")["error"] == "error: no Syphon"


def test_publishing_stops_once_no_client_has_asked_for_the_hold(sh, made, clock):
    sh.ask_onair("telephone")
    rider = sh.onair(None, Tap)
    clock.t += HOLD_S - 0.1
    sh.frame(None)
    assert sh.onair(None, Tap) is rider and not made.made[0].closed
    clock.t += 0.2
    sh.frame(None)
    assert made.made[0].closed and rider.tap is None and sh.pics == {}
    assert sh.onair(None, Tap) is None


def test_a_client_asking_again_keeps_it_published_and_another_still_asking_holds_it(sh, made, clock):
    sh.ask_onair("telephone")
    sh.onair(None, Tap)
    for _ in range(5):
        clock.t += HOLD_S / 2
        sh.ask_onair("telephone")
        sh.frame(None)
    assert not made.made[0].closed
    sh.ask_onair("plugin")
    clock.t += HOLD_S * 0.75
    sh.ask_onair("plugin")
    clock.t += HOLD_S * 0.5                  # the telephone's ask is past its hold, the plugin's not
    sh.frame(None)
    assert not made.made[0].closed and set(sh.asked[ONAIR]) == {"plugin"}


def test_a_client_that_has_gone_holds_nothing(sh, made):
    sh.ask_onair("telephone")
    sh.onair(None, Tap)
    sh.forget("telephone")
    sh.frame(None)
    assert made.made[0].closed and sh.onair(None, Tap) is None


def test_close_lets_every_picture_go(sh, made):
    sh.ask_onair("telephone")
    rider = sh.onair(None, Tap)
    tap = rider.tap
    sh.close()
    assert made.made[0].closed and tap.released and sh.asked == {}


# ---- the node atlas ----


def test_node_names_are_asked_of_the_decks_thumbnails_and_hold_their_cells_once_made(sh, made, ctx):
    th = Thumbs(ctx)
    deck = _deck(th)
    key = nodes_key(1)
    got = sh.ask_nodes("telephone", key, deck, _w({"shape.1": "scene", "kaleido.1": "picture"}))
    assert got["server"] == "hyperspace nodes 1" and got["rate"] == NODES_HZ and got["cells"] == {}
    sh.frame(ctx)
    assert th.wants[-1] == {"shape.1": "scene", "kaleido.1": "picture"}
    assert sh.pics[key].cells == {}             # no thumbnail copied yet: no cell
    th.paint("kaleido.1", (0, 255, 0))
    th.paint("shape.1", (255, 0, 0))
    sh.frame(ctx)
    got = sh.ask_nodes("telephone", key, deck, _w({"shape.1": "scene", "kaleido.1": "picture"}))
    assert got["cells"]["shape.1"]["rect"] == (0, 0, 192, 108)
    assert got["cells"]["kaleido.1"]["rect"] == (192, 0, 192, 108)
    assert got["cells"]["shape.1"]["shade"] == 1.0
    # another client's names join the atlas; the first keep their cells
    th.paint("pattern.1", (0, 0, 255))
    sh.ask_nodes("plugin", key, deck, _w({"pattern.1": "picture", "shape.1": "scene"}))
    sh.frame(ctx)
    assert sh.pics[key].cells == {"shape.1": 0, "kaleido.1": 1, "pattern.1": 2}
    assert th.wants[-1] == {"shape.1": "scene", "kaleido.1": "picture", "pattern.1": "picture"}
    assert len(made.made) == 1


def test_a_name_the_deck_makes_no_picture_for_never_holds_a_cell(sh, made, ctx):
    th = Thumbs(ctx)
    th.paint("shape.1", (255, 0, 0))
    for _ in range(3):
        got = sh.ask_nodes("t", nodes_key(1), _deck(th), _w({"effect.42": "picture", "shape.1": "scene"}))
        sh.frame(ctx)
    assert sh.pics[nodes_key(1)].cells == {"shape.1": 0} and set(got["cells"]) == {"shape.1"}


def test_a_node_is_answered_by_the_clients_name_for_it(sh, made, ctx):
    th = Thumbs(ctx)
    th.paint("kaleido.1.slot.1", (0, 255, 0))
    wants = {"kaleido.1": ("kaleido.1.slot.1", "picture")}
    sh.ask_nodes("t", nodes_key(1), _deck(th), wants)
    sh.frame(ctx)
    assert th.wants[-1] == {"kaleido.1.slot.1": "picture"}
    got = sh.ask_nodes("t", nodes_key(1), _deck(th), wants)
    assert got["cells"]["kaleido.1"]["rect"] == (0, 0, 192, 108)


def test_the_atlas_holds_each_thumbnail_in_its_cell_and_leaves_the_frame_as_it_was(sh, made, ctx):
    import moderngl

    th = Thumbs(ctx)
    th.paint("shape.1", (255, 0, 0))
    th.paint("kaleido.1", (0, 255, 0), size=(108, 192))
    target = ctx.texture((8, 8), 4)
    fbo = ctx.framebuffer(color_attachments=[target])
    fbo.use()
    ctx.viewport = (0, 0, 8, 8)
    ctx.enable(moderngl.BLEND)
    sh.ask_nodes("telephone", nodes_key(1), _deck(th), _w({"shape.1": "scene", "kaleido.1": "picture"}))
    sh.frame(ctx)
    assert ctx.fbo == fbo and ctx.viewport == (0, 0, 8, 8)
    pub = made.made[0]
    assert pub.got == [ATLAS]
    px = pub.pixels[::-1]                       # top row first, as a person sees it
    assert tuple(px[54, 96]) == (255, 0, 0, 255)
    x, y, w, h = cell_rect(1, (108, 192))
    assert tuple(px[y + h // 2, x + w // 2]) == (0, 255, 0, 255)
    assert tuple(px[54, 192 + 5]) == (0, 0, 0, 255)       # beside a portrait thumbnail: black
    assert tuple(px[300, 700]) == (0, 0, 0, 255)          # a cell nobody holds
    got = sh.ask_nodes("telephone", nodes_key(1), _deck(th), _w({"shape.1": "scene", "kaleido.1": "picture"}))
    assert got["cells"]["kaleido.1"]["rect"] == (x, y, w, h)
    assert got["cells"]["kaleido.1"]["shade"] == 1.0
    assert got["size"] == ATLAS and got["frame"] == 1


def test_the_atlas_is_published_at_most_fifteen_times_a_second(sh, made, clock, ctx):
    th = Thumbs(ctx)
    th.paint("shape.1", (255, 0, 0))
    sh.ask_nodes("telephone", nodes_key(1), _deck(th), _w({"shape.1": "scene"}))
    for _ in range(120):                        # two seconds at 60 Hz
        clock.t += 1 / 60
        th.paint("shape.1", (255, 0, 0), at=clock.t)
        sh.ask_nodes("telephone", nodes_key(1), _deck(th), _w({"shape.1": "scene"}))
        sh.frame(ctx)
    assert len(made.made[0].got) == pytest.approx(2 * NODES_HZ, abs=1)


def test_only_the_cells_copied_since_the_last_publish_are_drawn_again(sh, made, clock, ctx, monkeypatch):
    th = Thumbs(ctx)
    for k, name in enumerate(("a.1", "b.1", "c.1")):
        th.paint(name, (k * 80, 0, 0))
    drawn = []
    real = Shared._copy
    monkeypatch.setattr(Shared, "_copy", lambda self, *a: (drawn.append(a[3]), real(self, *a)))
    how = {"a.1": "picture", "b.1": "picture", "c.1": "picture"}
    sh.ask_nodes("t", nodes_key(1), _deck(th), _w(how))
    sh.frame(ctx)
    assert len(drawn) == 3
    drawn.clear()
    clock.t += 1 / NODES_HZ
    sh.frame(ctx)
    assert drawn == []                          # nothing copied since: nothing drawn or published
    assert len(made.made[0].got) == 1
    th.paint("b.1", (0, 0, 255), at=2.0)
    clock.t += 1 / NODES_HZ
    sh.frame(ctx)
    assert drawn == [shared._gl_rect(1, (192, 108))]
    assert tuple(made.made[0].pixels[::-1][54, 192 + 96]) == (0, 0, 255, 255)


def test_a_name_no_client_holds_gives_up_its_cell_and_the_cell_is_cleared(sh, made, clock, ctx):
    th = Thumbs(ctx)
    th.paint("a.1", (255, 0, 0))
    th.paint("b.1", (0, 255, 0))
    sh.ask_nodes("t", nodes_key(1), _deck(th), _w({"a.1": "picture", "b.1": "picture"}))
    sh.frame(ctx)
    sh.ask_nodes("t", nodes_key(1), _deck(th), _w({"b.1": "picture"}))
    clock.t += 1 / NODES_HZ
    sh.frame(ctx)
    assert sh.pics[nodes_key(1)].cells == {"b.1": 1}
    px = made.made[0].pixels[::-1]
    assert tuple(px[54, 96]) == (0, 0, 0, 255) and tuple(px[54, 192 + 96]) == (0, 255, 0, 255)
    th.paint("c.1", (0, 0, 255))
    sh.ask_nodes("t", nodes_key(1), _deck(th), _w({"b.1": "picture", "c.1": "picture"}))
    sh.frame(ctx)
    assert sh.pics[nodes_key(1)].cells == {"b.1": 1, "c.1": 0}      # the first free cell


def test_past_forty_names_the_rest_get_no_cell_and_are_not_asked_of_the_thumbnails(sh, made, ctx):
    th = Thumbs(ctx)
    how = {f"n.{k}": "picture" for k in range(CELLS + 3)}
    for name in how:
        th.paint(name, (9, 9, 9))
    sh.ask_nodes("t", nodes_key(1), _deck(th), _w(how))
    sh.frame(ctx)
    got = sh.ask_nodes("t", nodes_key(1), _deck(th), _w(how))
    assert len(got["cells"]) == CELLS and "n.40" not in got["cells"]
    assert len(th.wants[-1]) == CELLS
    # a name that held a cell is asked first, whatever order the names come in
    sh.ask_nodes("t", nodes_key(1), _deck(th), _w(dict(reversed(how.items()))))
    sh.frame(ctx)
    assert set(th.wants[-1]) == {f"n.{k}" for k in range(CELLS)}


def test_each_deck_has_its_own_atlas(sh, made, ctx):
    sh.ask_nodes("t", nodes_key(1), _deck(Thumbs(ctx)), _w({"a.1": "picture"}))
    sh.ask_nodes("u", nodes_key(2), _deck(Thumbs(ctx)), _w({"a.1": "picture"}))
    sh.frame(ctx)
    assert sorted(p.name for p in made.made) == ["hyperspace nodes 1", "hyperspace nodes 2"]


def test_a_failing_atlas_is_said_on_its_publisher_and_costs_the_frame_nothing(sh, made):
    sh.ask_nodes("t", nodes_key(1), _deck(None), _w({"a.1": "picture"}))
    sh.frame(None)                              # no context: the atlas cannot be made
    assert made.made[0].failed and made.made[0].failed[0].startswith("AttributeError")


# ---- whole pictures and pages


class Whole:
    """A whole picture's source: a texture, its corners, and a mark."""

    def __init__(self, tex, corners=((0.0, 0.0), (1.0, 1.0)), mark=None):
        self.tex, self.corners, self.marked = tex, corners, mark
        self.wants = 0

    def want(self):
        self.wants += 1

    def get(self):
        return None if self.tex is None else (self.tex, *self.corners)

    def mark(self):
        return self.marked


def test_a_whole_picture_is_published_each_frame_with_its_corners_in_the_answer(sh, made, ctx):
    src = Whole(ctx.texture((32, 18), 4))
    got = sh.ask_whole("a", shared.whole_key(shared.CHANNEL, 1, "a"), src)
    assert got["server"] == "hyperspace channel 1 a" and got["frame"] == 0
    for _ in range(3):
        sh.frame(ctx)
    assert src.wants == 3 and made.made[0].got == [(32, 18)] * 3
    got = sh.ask_whole("a", shared.whole_key(shared.CHANNEL, 1, "a"), src)
    assert got["size"] == (32, 18) and (got["uv0"], got["uv1"]) == ([0.0, 0.0], [1.0, 1.0])


def test_a_whole_picture_with_a_mark_is_published_only_when_it_changed(sh, made, ctx):
    src = Whole(ctx.texture((8, 8), 4), mark=1)
    sh.ask_whole("a", "wire 1", src)
    sh.frame(ctx)
    sh.frame(ctx)
    assert len(made.made[0].got) == 1
    src.marked = 2
    sh.frame(ctx)
    assert len(made.made[0].got) == 2


def test_a_whole_picture_with_none_yet_makes_no_publisher(sh, made, ctx):
    src = Whole(None)
    got = sh.ask_whole("a", "backdrop 1", src)
    sh.frame(ctx)
    assert src.wants == 1 and made.made == [] and got["frame"] == 0
    assert sh.nothing()["server"] is None


def test_an_atlass_pages_past_the_first_are_named_after_it():
    assert shared.atlas_key(shared.NODES, 2) == "nodes 2"
    assert shared.atlas_key(shared.NODES, 2, 1) == "nodes 2 page 2"
    assert shared.whole_key(shared.BACKDROP, 1) == "backdrop 1"


def test_two_pages_of_an_atlas_publish_in_different_frames(sh, made, clock, ctx):
    th = Thumbs(ctx)
    names = [f"n{k}" for k in range(CELLS + 5)]
    for n in names:
        th.paint(n, (10, 20, 30))
    deck = _deck(th)
    frames = []
    for _ in range(60):
        clock.t += 1 / 60
        for n in names:
            th.paint(n, (10, 20, 30), at=clock.t)
        for p in range(2):
            page = names[p * CELLS:(p + 1) * CELLS]
            sh.ask_nodes("a", shared.atlas_key(shared.NODES, 1, p), deck, _w(dict.fromkeys(page, "picture")))
        before = [len(m.got) for m in made.made]
        sh.frame(ctx)
        frames.append([len(m.got) - b for m, b in zip(made.made, before, strict=False)])
    assert len(made.made) == 2 and all(len(m.got) >= 13 for m in made.made)
    assert not any(f == [1, 1] for f in frames)


def test_a_name_taking_a_freed_cell_is_drawn_there_whatever_the_last_names_mark(sh, made, clock, ctx):
    th = Thumbs(ctx)
    th.paint("a", (255, 0, 0))
    th.paint("b", (0, 255, 0))
    th.made = {"a": 1.0, "b": 1.0}             # both copied at the same time: one texture name apart
    deck = _deck(th)
    sh.ask_nodes("c", nodes_key(1), deck, _w({"a": "picture"}))
    sh.frame(ctx)
    th.tex["b"] = th.tex["a"]                  # b's texture took the name a's had
    th.paint("b", (0, 255, 0))
    clock.t += 1.0
    sh.ask_nodes("c", nodes_key(1), deck, _w({"b": "picture"}))
    sh.frame(ctx)                               # a's cell freed, b given it
    clock.t += 1.0
    sh.frame(ctx)
    out = made.made[0]
    x, y, w, h = cell_rect(0, (192, 108))
    assert tuple(out.pixels[::-1][y + h // 2, x + w // 2][:3]) == (0, 255, 0)
