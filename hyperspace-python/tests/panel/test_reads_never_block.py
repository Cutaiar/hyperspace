"""A panel in its own process never waits for the engine while it draws: a
read its mirror lacks is answered "not yet" at once and asked with the
frame's other first asks, and the page draws a placeholder until the answer
comes. Only a read the page asks with `read_now` (a form copying values into
fields the user edits) may wait. Measured over the real transport, from the
panel's first frame, on the first open of every side-pane section and of
GRAPH, and of the selection on each kind of node the rig's frame holds."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from support.ui_shell import (
    INSTANCES_BODY,
    PATTERN_BODY,
    SHAPE_BODY,
    SHAPE_NODE,
    build_rig,
    frame,
    shape_frame,
    with_instances,
)
from support.wire import WIRE_ENV, heard, inner, wire_clients

from hyperspace import ui, ui_client, ui_graph, ui_pane
from hyperspace.surface.wire import remote

FRAMES = 6          # frames each view is drawn: its first open, and its answers coming in
# GRAPH first, then every section of the pane by the chip row's order, then the
# selection on each node kind with a panel of its own
VIEWS = ("graph", *(k for k in ui_pane.KEYS if k != ui_pane.SELECTION), SHAPE_BODY, PATTERN_BODY,
         INSTANCES_BODY)


@pytest.fixture()
def wired(monkeypatch):
    """The panel's client over the real transport, as under ``HYPERSPACE_WIRE=1``."""
    if os.environ.get(WIRE_ENV) == "1":
        yield
        return
    opened: list = []
    wire_clients(monkeypatch, opened)
    yield
    for inline in opened:
        inline.close()


@pytest.fixture()
def waits(monkeypatch):
    """Every wait for the engine's answer the panel's side makes, by the view
    drawn then: (view, what was asked). The views are only drawn, never
    acted on, so not even a read asked at once (`read_now`) may wait."""
    seen: list[tuple[str, str]] = []
    now = {"view": ""}
    ask = remote.Connection.ask

    def counted(self, msg, timeout=None):
        if msg.get("op") not in ("hello", "bye"):
            what = msg.get("op")
            if what == "read":
                what = ",".join(sorted({r[0] for r in msg.get("reads", ())}))
            seen.append((now["view"], what))
        return ask(self, msg, timeout)

    monkeypatch.setattr(remote.Connection, "ask", counted)
    return seen, now


def test_no_view_waits_for_a_read_on_its_first_open(tmp_path, wired, waits):
    seen, now = waits
    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        client = ui_client.of(r.panel)
        assert isinstance(client.api, remote.RemoteSurface)
        seen.clear()                    # the hello and the feed's place: the connection's, not a frame's
        for view in VIEWS:
            now["view"] = view
            for _ in range(FRAMES):
                frame(r.panel, view)
    by: dict[str, list[str]] = {}
    for view, what in seen:
        by.setdefault(view, []).append(what)
    assert not by, by


def test_a_placeholder_control_is_drawn_empty_and_writes_nothing():
    sent: list = []
    panel = ui.Panel.__new__(ui.Panel)
    panel.client = SimpleNamespace(send=lambda *a, **k: sent.append(a), drag=lambda *a, **k: sent.append(a))
    v = ui_client.ParamView(ui_client.placeholder("shape.1.bright"), ui_client.EMPTY)
    assert v.placeholder and v.label == "" and v.norm == 0.0 and v.text() == ""
    panel._set(v, {"norm": 0.5})
    panel._set(v, {"norm": 0.5}, drag="k")
    panel._press(v)
    assert sent == []


# ---- an act decides by the engine's answer, never by "not yet" ----

LANE = "out:lane@analyzer:1"


@pytest.fixture()
def cold(tmp_path, wired):
    """A rig whose panel has drawn GRAPH once, over the real transport: the
    reads an act makes below are cold in its mirror."""
    with build_rig(tmp_path) as r:
        frame(r.panel, "graph")
        yield r


def _engine(r):
    """The `Surface` behind the panel's client, and the panel's session there."""
    client = ui_client.of(r.panel)
    api = inner(client.api)
    return api, api.clients[client.me.id]


def test_a_cable_let_go_on_a_stub_offers_the_engines_ports_not_an_empty_list(cold):
    api, me = _engine(cold)
    want = [tuple(c) for c in api.land_choices(me, LANE, "render:shape.1")]
    assert want
    st = ui_graph._state(cold.panel)
    got = ui_graph.open_land(cold.panel, st, st["view"], LANE, "render:shape.1")
    assert got == want and st["land"]["choices"] == want


def test_delete_on_a_device_node_asks_its_menu_before_it_decides(cold, monkeypatch):
    api, _me = _engine(cold)
    nid = "device:mic"
    real = api.node_menu
    api.node_menu = lambda by, n: {**real(by, n), "removable": True} if n == nid else real(by, n)
    took: list[str] = []
    monkeypatch.setattr(ui_graph, "remove_devices", lambda panel, n: took.append(f"remove {n}"))
    monkeypatch.setattr(ui_graph, "_fixture_node_cut", lambda *a: took.append("fixture"))
    monkeypatch.setattr(ui_graph.ed, "reject_deleted_item", lambda: True)
    st = ui_graph._state(cold.panel)
    ui_graph._device_node_cut(cold.panel, st, st["view"], SimpleNamespace(id=nid, kind="device"))
    assert took == [f"remove {nid}"]


def test_a_voice_nodes_delete_asks_why_it_is_kept_before_it_decides(cold):
    api, me = _engine(cold)
    n = SimpleNamespace(id="env.1")
    assert api.node_menu(me, "env.1")["kept"]
    assert ui_graph.voice_refusal(cold.panel, n, act=True) == api.node_menu(me, "env.1")["kept"]


def test_a_graph_edit_keeps_the_selection_until_the_engine_says_whether_it_is_held(cold):
    panel = cold.panel
    shape_frame(panel)
    assert panel.graph_selected == SHAPE_NODE
    client = ui_client.of(panel)
    st = ui_graph._state(panel)
    st["spec_seen"] = None                          # the epoch moved: settle looks again
    client.api.kept.clear()                         # …and the mirror holds nothing of it
    ui_graph.settle(panel)
    assert panel.graph_selected == SHAPE_NODE and st["spec_seen"] is None   # not heard: nothing decided
    for _ in range(4):
        client.frame()
        ui_graph.settle(panel)
    assert panel.graph_selected == SHAPE_NODE and st["spec_seen"] == client.graph_epoch()


def test_mirroring_a_hands_axis_waits_once_for_every_setting_it_copies(cold, monkeypatch):
    from hyperspace.hands import panel as hands_panel

    client = ui_client.of(cold.panel)
    h = heard(client, lambda: client.hands())
    a = next(x for x in h["axes"] if x["twin"] is not None)
    src = [f"{hands_panel.GROUP}.{a['name']}.{k}" for k in hands_panel.SHAPE_PARAMS]
    client.described.clear()                        # the client's own descriptions…
    for key in [k for k, r in client.api.kept.items() if r.spec[1] and r.spec[1][0] in [[p] for p in src]]:
        del client.api.kept[key]                    # …and the mirror's: cold
    asks: list[int] = []
    ask = remote.Connection.ask
    monkeypatch.setattr(remote.Connection, "ask", lambda self, msg, timeout=None: (
        asks.append(len(msg.get("reads", ()))), ask(self, msg, timeout))[1])
    sent: list = []
    monkeypatch.setattr(client, "send", lambda *cmds, **k: sent.extend(cmds))
    hands_panel._mirror(client, a)
    assert len(asks) == 1 and asks[0] == 2 * len(src)
    assert len(sent) == len(src)


def test_mirroring_an_axis_whose_settings_the_page_shows_waits_for_nothing(cold, monkeypatch):
    from hyperspace.hands import panel as hands_panel

    client = ui_client.of(cold.panel)
    h = heard(client, lambda: client.hands())
    a = next(x for x in h["axes"] if x["twin"] is not None)
    src = [f"{hands_panel.GROUP}.{a['name']}.{k}" for k in hands_panel.SHAPE_PARAMS]
    for _ in range(4):                              # shown: described, and watched over the feed
        for pid in src:
            client.view(pid)
        client.frame()
    assert set(src) <= set(client.watching) and set(src) <= set(client.mirror)
    client.api.kept.clear()                         # the mirror's own reads of them gone
    asks: list = []
    ask = remote.Connection.ask
    monkeypatch.setattr(remote.Connection, "ask", lambda self, msg, timeout=None: (
        asks.append(msg), ask(self, msg, timeout))[1])
    sent: list = []
    monkeypatch.setattr(client, "send", lambda *cmds, **k: sent.extend(cmds))
    hands_panel._mirror(client, a)
    assert asks == [] and len(sent) == len(src)
