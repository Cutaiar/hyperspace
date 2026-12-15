"""The panel's client over the wire's JSON (`tests/support/encoded.py`), the
mode the panel suite runs in on CI: every call and answer crosses as the
server would send it, and what cannot cross fails the call by name."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support import encoded
from support.undo import DT, SETTLE, boot, labels

from hyperspace import routing, surface, ui_client, undo
from hyperspace.surface import Command, Refusal


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.down = False
    r.traffic = encoded.Traffic()
    r.pc = ui_client.PanelClient(encoded.Encoded(r.api, r.traffic), encoded.EncodedDevice(r.cd, r.traffic),
                                 held=lambda: r.down)
    yield r
    undo.install(None)


def _frame(r, n: int = 1, *, read=()) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()
        r.pc.frame()
        for pid in read:
            r.pc.entry(pid)


def test_reads_feeds_and_a_drag_cross_as_json_and_land_as_one_step(rig):
    p = rig.reg["shape.1.bright"]
    _frame(rig, 2, read=["shape.1.bright"])
    rig.down = True
    for i in range(5):
        rig.pc.drag("knob", Command("set", "shape.1.bright", {"norm": 0.2 + i / 20}), label="bright")
        _frame(rig, read=["shape.1.bright"])
    rig.down = False
    _frame(rig, SETTLE, read=["shape.1.bright"])
    assert p.norm == pytest.approx(0.4)
    assert rig.pc.entry("shape.1.bright")["norm"] == pytest.approx(0.4)
    assert labels(rig).count("panel: bright") == 1
    assert rig.traffic.by["batch"] > 0 and rig.traffic.by["take_feed"] > 0


def test_a_refused_batch_comes_back_as_a_refusal_the_client_says(rig):
    rig.pc.send(Command("set", "nope.1.x", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said == "there is no param nope.1.x on the deck"
    reply = rig.pc.ask(Command("set", "nope.1.x", {"norm": 0.4}))
    assert not reply.ok and isinstance(reply.refusal, Refusal) and reply.refusal.code == "no-param"
    assert reply.refusal.at == 0


def test_a_read_of_what_is_no_call_fails_by_name(rig):
    with pytest.raises(encoded.Unfit, match="Surface.watched is no call"):
        rig.pc.api.watched  # noqa: B018


def test_an_answer_json_cannot_carry_fails_naming_the_call(rig, monkeypatch):
    monkeypatch.setattr(rig.api, "key_chords", lambda by: [("O", frozenset({"SUPER"}))])
    with pytest.raises(encoded.Unfit, match=r"Surface.key_chords's answer: JSON cannot carry \[0\]\[1\]: frozenset"):
        rig.pc.key_chords()


def test_the_key_rows_cross_as_lists_and_the_client_reads_them_as_chords(rig):
    rig.table.add(routing.Binding("key:SUPER+O", "shape.1.points", "toggle"))
    assert ("O", frozenset({"SUPER"})) in rig.pc.key_chords()


def test_descriptions_follow_the_deck_by_its_id_and_go_when_the_panel_moves_deck(rig):
    assert rig.pc.describe("shape.1.bright") is not None
    assert rig.pc._seen[0] == rig.api.deck_id(rig.pc.me) == id(rig.deck)
    _frame(rig)
    assert "shape.1.bright" in rig.pc.described
    rig.pc.me.pointer = SimpleNamespace(deck=SimpleNamespace())     # no meta controller: deck 1 either way
    assert rig.api.deck_number(rig.pc.me) == 1
    _frame(rig)
    assert rig.pc.described == {}
