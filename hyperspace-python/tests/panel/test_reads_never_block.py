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
    build_rig,
    frame,
    with_instances,
)
from support.wire import WIRE_ENV, wire_clients

from hyperspace import ui, ui_client, ui_pane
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
    drawn then: (view, what was asked). A wait `read_now` asks is not one."""
    seen: list[tuple[str, str]] = []
    now = {"view": "", "asked": 0}
    ask = remote.Connection.ask
    read_now = remote.RemoteSurface.read_now

    def counted(self, msg, timeout=None):
        if not now["asked"] and msg.get("op") not in ("hello", "bye"):
            what = msg.get("op")
            if what == "read":
                what = ",".join(sorted({r[0] for r in msg.get("reads", ())}))
            seen.append((now["view"], what))
        return ask(self, msg, timeout)

    def asked(self, *a, **k):
        now["asked"] += 1
        try:
            return read_now(self, *a, **k)
        finally:
            now["asked"] -= 1

    monkeypatch.setattr(remote.Connection, "ask", counted)
    monkeypatch.setattr(remote.RemoteSurface, "read_now", asked)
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
