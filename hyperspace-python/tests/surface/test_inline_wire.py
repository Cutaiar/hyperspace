"""The panel's client over the real transport in the test's own process
(`support.wire.Inline`): a `PanelClient` built over a `Surface` while
`wire_clients` holds says hello over real sockets, waits for nothing it
cannot be answered (the engine is served whenever it waits), lands its
batches at its own frame through the engine's scene-setter slot and hears
their replies, and reads the engine through its mirror."""

from __future__ import annotations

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


def test_a_first_read_is_answered_at_once_and_a_write_lands_at_the_clients_frame(wired):
    r, _api, client, _opened = wired
    assert client.base(BRIGHT) == pytest.approx(r.reg[BRIGHT].base)     # served while it waited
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
