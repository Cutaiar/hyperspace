"""The panel's client over the real transport in the test's own process
(`support.wire.Inline`): a `PanelClient` built over a `Surface` while
`wire_clients` holds says hello over real sockets, waits for nothing it
cannot be answered (the engine is served whenever it waits), lands its
batches at its own frame through the engine's scene-setter slot and hears
their replies, reads the engine through its mirror, and draws the pictures
the engine publishes for it (`media.shared` over the stand-in transport)."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.undo import boot
from support.wire import InlineSurface, inner, wire_clients

from hyperspace import surface, ui_client, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.lfo import LFOs
from hyperspace.surface import Command

BRIGHT = "shape.1.bright"


@pytest.fixture()
def wired(tmp_path, monkeypatch):
    r = boot(tmp_path / "home")
    meta = MetaController(r.deck, Deck.beside(r.deck, lfos=LFOs(seed=1)))
    api = surface.Surface(meta=meta)
    opened: list = []
    wire_clients(monkeypatch, opened)
    client = ui_client.PanelClient(api, surface.ClientsDevice(api), meta.panel_pointer)
    yield r, api, client, opened
    for inline in opened:
        inline.close()
    undo.install(None)


def test_a_client_built_over_a_surface_reaches_it_over_the_sockets(wired):
    _r, api, client, opened = wired
    assert isinstance(client.api, InlineSurface) and client.remote
    assert len(opened) == 1 and opened[0].server.sessions
    assert inner(client.api) is api
    session = api.clients[client.me.id]
    assert session.role == surface.PANEL and session.pointer is api.meta.panel_pointer


def test_a_first_read_is_not_yet_then_heard_at_the_clients_next_frame_and_a_write_lands_at_its_frame(wired):
    r, _api, client, _opened = wired
    assert client.base(BRIGHT) is None                                   # never waited for
    client.frame()
    assert client.base(BRIGHT) == pytest.approx(r.reg[BRIGHT].base)
    heard = []
    client.send(Command("set", BRIGHT, {"value": 2.0}), label="brighter", heard=heard.append)
    assert r.reg[BRIGHT].base != pytest.approx(2.0)                      # not before the slot
    client.frame()
    client.frame()
    assert r.reg[BRIGHT].base == pytest.approx(2.0)
    assert heard and heard[0].ok


def test_the_mirror_follows_a_change_the_engine_made_within_frames(wired):
    r, _api, client, _opened = wired
    client.base(BRIGHT)
    r.reg[BRIGHT].set(2.5)
    for _ in range(4):
        client.frame()
        if client.base(BRIGHT) == pytest.approx(2.5):
            break
    assert client.base(BRIGHT) == pytest.approx(2.5)


def test_ids_watched_again_read_as_the_engine_stands_the_frame_they_are_watched(wired):
    r, _api, client, _opened = wired
    ids = (BRIGHT, "shape.1.speed")
    for _ in range(3):                  # shown: watched over the feed
        for pid in ids:
            client.base(pid)
        client.frame()
    assert set(ids) <= set(client.watching)
    client.frame()                      # a frame that shows them no more lets them go
    client.frame()
    assert not set(ids) & set(client.watching)
    r.reg[BRIGHT].set(2.5)
    r.reg["shape.1.speed"].set(0.9)
    for pid in ids:                     # shown again
        client.base(pid)
    client.frame()                      # watched again: read as they are now
    assert (client.base(BRIGHT), client.base("shape.1.speed")) == (pytest.approx(2.5), pytest.approx(0.9))


def test_a_picture_the_engine_publishes_reaches_the_panel_through_its_pictures(wired):
    _r, api, client, opened = wired
    gl = opened[0].gl
    if gl is None:
        pytest.skip("no standalone GL context available")
    tex = gl.texture((160, 90), 4, bytes([230, 120, 0, 255]) * (160 * 90))
    api.preview = NS(tex=tex, own=True, want=lambda: None)
    got = None
    for _ in range(30):
        client.ask_pictures("canvas", ["backdrop"])
        got = client.picture("canvas", "backdrop")
        client.frame()
        if got is not None:
            break
    assert got is not None and got["size"] == [160, 90]
    held = next(f.tex for f in client.pictures.feeds.values() if f.tex is not None and f.tex.glo == got["glo"])
    texels = np.frombuffer(held.read(), np.uint8).reshape(held.size[1], held.size[0], 4)
    assert texels[..., 0].max() >= 200                            # the engine's orange
