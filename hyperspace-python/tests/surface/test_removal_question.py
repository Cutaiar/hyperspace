"""Removing a listed device is a question the engine holds: ``drop`` on an
interface or an analyzer asks it, names the devices and the routes that will
rest, and removes nothing; any panel answers, the first answer wins, an answer
to a question asked again is refused; a client that asked to be refused is
refused, and a performer may not ask."""

from __future__ import annotations

import pytest
from devices._13 import Clock, homes, lands
from support.undo import DT, SETTLE, boot

from hyperspace import devices as D
from hyperspace import graphview, surface, undo
from hyperspace.audio import AudioEngine
from hyperspace.devicelist import DeviceList
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command

KIT = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"},
       {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]]},
       {"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]},
       {"role": "vox", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]]}]


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([Binding("lane@scar-1:0", "shape.1.bright", "push", 0.2),
                        Binding("lane@vox:0", "shape.1.scale", "push", 0.2)])
    undo.install(r.undo)
    root, home, _ = homes(tmp_path)
    lands(root, KIT)
    r.store = DeviceList(root, home, seed=[], clock=Clock())
    r.store.sync()
    r.devices = D.DeviceRegistry(r.store.checked()[0], D.Context(audio=AudioEngine()),
                                 store=r.store)
    r.devices.open_all()
    r.api = surface.Surface(deck=r.deck)
    r.api.devices = r.devices
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *commands, dry=False):
    got = []
    r.cd.send(c, Batch(c.id, tuple(commands), dry=dry), got.append)
    _frame(r)
    return got[0]


def _drop(r, c, role, dry=False):
    return _send(r, c, Command("drop", f"device:{role}"), dry=dry)


def _answer(r, c, qid, choice):
    return _send(r, c, Command("answer", qid, {"choice": choice}))


def _roles(r):
    return [d.role for d in r.devices.devices]


def test_a_drop_asks_and_removes_nothing_until_it_is_answered(rig):
    seq, depth = rig.api.watched.seq, len(rig.undo.stack)
    got = _drop(rig, rig.panel, "scarlett")
    assert got.ok
    (q,) = rig.api.asked.open.values()
    assert got.results[0]["question"] == q.id
    assert (q.kind, q.choices, q.default, q.destructive, q.asker) == (
        "removal", ("remove", "cancel"), "cancel", "remove", rig.panel.id)
    assert q.detail["roles"] == ["scarlett", "scar-1", "scar-2"] and q.detail["dormant"] == 1
    assert q.words[:4] == [graphview.REMOVE_LOSES, "scarlett (interface)", "scar-1 (analyzer)",
                           "scar-2 (analyzer)"]
    assert q.words[-1] == graphview.resting_words(1)
    events = rig.api.events(seq)["events"]
    assert [e["id"] for e in events if e["kind"] == "question"] == [q.id]
    assert not [e for e in events if e["kind"] == "written"]
    _frame(rig, SETTLE)
    assert _roles(rig) == ["scarlett", "scar-1", "scar-2", "vox"]
    assert len(rig.undo.stack) == depth
    assert rig.api.snapshot(rig.panel)["questions"][0]["detail"]["roles"] == q.detail["roles"]


def test_remove_takes_them_out_of_the_list_once_and_a_second_answer_is_told(rig):
    seq = rig.api.watched.seq
    qid = _drop(rig, rig.panel, "scarlett").results[0]["question"]
    other = rig.api.hello("panel", role=surface.PANEL)
    got = _answer(rig, other, qid, "remove")
    assert got.ok and got.results[0]["said"] == "removed from the device list: scarlett, scar-1, scar-2"
    assert _roles(rig) == ["vox"] and [e["role"] for e in rig.store.raw] == ["vox"]
    late = _answer(rig, rig.panel, qid, "cancel")
    assert not late.ok and late.refusal.code == "answered"
    assert late.refusal.words == f"already answered: remove, by {other.id}"
    answered = [e for e in rig.api.events(seq)["events"] if e["kind"] == "answered"]
    assert [(e["id"], e["choice"], e["by"]) for e in answered] == [(qid, "remove", other.id)]
    assert not rig.api.asked.open


def test_cancel_changes_nothing(rig):
    qid = _drop(rig, rig.panel, "scar-2").results[0]["question"]
    got = _answer(rig, rig.panel, qid, "cancel")
    assert got.ok and got.results[0]["said"] == graphview.REMOVE_CANCELLED
    assert _roles(rig) == ["scarlett", "scar-1", "scar-2", "vox"]
    assert not rig.api.asked.open


def test_a_second_drop_asks_again_for_both_and_the_first_answer_is_refused(rig):
    first = _drop(rig, rig.panel, "scar-1").results[0]["question"]
    second = _drop(rig, rig.panel, "vox").results[0]["question"]
    assert second != first and list(rig.api.asked.open) == [second]
    assert rig.api.asked.open[second].detail["roles"] == ["scar-1", "vox"]
    stale = _answer(rig, rig.panel, first, "remove")
    assert not stale.ok and stale.refusal.code == "no-question"
    assert _roles(rig) == ["scarlett", "scar-1", "scar-2", "vox"]
    assert _answer(rig, rig.panel, second, "remove").ok
    assert _roles(rig) == ["scarlett", "scar-2"]


def test_a_dry_drop_asks_nothing(rig):
    got = _drop(rig, rig.panel, "scarlett", dry=True)
    assert got.ok and got.dry and not rig.api.asked.open


def test_who_may_not_ask_is_refused_in_words(rig):
    perf = rig.api.hello("telephone", role=surface.PERFORMER)
    got = _drop(rig, perf, "scar-1")
    assert not got.ok and got.refusal.code == "meta"
    shy = rig.api.hello("script", role=surface.PANEL, refuse_questions=True)
    got = _drop(rig, shy, "scar-1")
    assert not got.ok and got.refusal.code == "would-ask"
    assert "asks a person first" in got.refusal.words
    assert not rig.api.asked.open


def test_a_device_the_list_cannot_remove_and_no_list_are_refused(rig):
    got = _drop(rig, rig.panel, "nothing")
    assert not got.ok and got.refusal.code == "no-node"
    rig.devices.store = None
    got = _drop(rig, rig.panel, "scar-1")
    assert not got.ok and got.refusal.words == graphview.NO_REMOVE
    assert not rig.api.asked.open
