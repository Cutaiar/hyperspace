"""Undo is the command's: a batch is its own step, `undo` and `redo` name
their stack, a performer takes back only its own steps, and a gesture's many
writes are one step; the graph's verbs land through the edit layer as one
step that holds the section, asked dry first."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        try:
            r.cd.poll(DT, r.t)
        except RuntimeError:
            pass
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *cmds, answer=None, **kw):
    got = []
    r.cd.send(c, Batch(c.id, tuple(cmds), **kw), answer or got.append)
    _frame(r)
    return got[0] if got else None


def _set(pid, **args):
    return Command("set", pid, args)


# ---- undo and redo

def test_a_performer_undoes_and_redoes_its_own_batch(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    was = p.norm
    assert _send(rig, t, _set("shape.1.bright", norm=0.9 if was < 0.5 else 0.1), label="brighter").ok
    _frame(rig, SETTLE)
    back = _send(rig, t, Command("undo"))
    assert back.ok and back.results[0]["step"] == "telephone: brighter" and p.norm == pytest.approx(was)
    _frame(rig, SETTLE)
    again = _send(rig, t, Command("redo"))
    assert again.ok and p.norm != pytest.approx(was)


def test_a_performer_may_not_undo_anothers_step_and_the_panel_may(rig):
    t, panel = rig.api.hello("telephone"), rig.api.hello("panel", role=surface.PANEL)
    p = rig.reg["shape.1.bright"]
    was = p.norm
    assert _send(rig, panel, _set("shape.1.bright", norm=0.9 if was < 0.5 else 0.1), label="mine").ok
    _frame(rig, SETTLE)
    refused = _send(rig, t, Command("undo"))
    assert not refused.ok and refused.refusal.code == "not-yours"
    assert "'panel: mine', not one of telephone's" in refused.refusal.words
    assert _send(rig, panel, Command("undo")).ok and p.norm == pytest.approx(was)


def test_an_undo_with_nothing_to_undo_is_refused_in_words(rig):
    t = rig.api.hello("telephone")
    while rig.undo.stack:
        rig.undo.stack.pop()
    got = _send(rig, t, Command("redo"))
    assert not got.ok and got.refusal.code == "nothing" and got.refusal.words == "nothing to redo on the deck"


def test_an_undo_is_a_batch_of_its_own_and_names_a_stack(rig):
    t = rig.api.hello("telephone")
    mixed = _send(rig, t, Command("undo"), _set("shape.1.bright", norm=0.5))
    assert not mixed.ok and mixed.refusal.code == "bad-command"
    bad = _send(rig, t, Command("undo", "", {"stack": "devices"}))
    assert not bad.ok and bad.refusal.code == "bad-value"


def test_the_panel_undoes_the_meta_controllers_stack_by_name(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    smooth = rig.reg["hands.smooth"]
    was = smooth.norm
    assert _send(rig, panel, _set("hands.smooth", norm=0.0 if was > 0.5 else 1.0)).ok
    _frame(rig, SETTLE)
    assert _send(rig, panel, Command("undo", "", {"stack": "meta"})).ok
    assert smooth.norm == pytest.approx(was)


# ---- gestures

def test_a_gesture_is_one_undo_step_however_many_frames_it_writes(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    was = p.norm
    assert _send(rig, t, _set("shape.1.bright", norm=0.1), label="drag", gesture="g", phase="begin").ok
    for i in range(1, 60):
        assert _send(rig, t, _set("shape.1.bright", norm=0.1 + i / 80), gesture="g", phase="perform").ok
    assert _send(rig, t, _set("shape.1.bright", norm=0.9), gesture="g", phase="end").ok
    _frame(rig, SETTLE)
    assert labels(rig).count("telephone: drag") == 1 and labels(rig)[-1] == "telephone: drag"
    rig.undo.undo()
    assert p.norm == pytest.approx(was)


def test_a_newer_perform_takes_the_place_of_one_still_waiting(rig):
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.1), gesture="g", phase="begin")
    got = []
    for n in (0.2, 0.3, 0.4):
        rig.cd.send(t, Batch(t.id, (_set("shape.1.bright", norm=n),), gesture="g", phase="perform"),
                    got.append)
    assert len(rig.cd.waiting) == 1
    _frame(rig)
    assert [r.results for r in got[:2]] == [[{"superseded": True}]] * 2
    assert got[2].ok and rig.reg["shape.1.bright"].norm == pytest.approx(0.4)


def test_a_perform_of_a_gesture_never_begun_is_refused(rig):
    t = rig.api.hello("telephone")
    got = _send(rig, t, _set("shape.1.bright", norm=0.5), gesture="g", phase="perform")
    assert not got.ok and got.refusal.code == "no-gesture"
    assert Batch.from_json({"client": "t", "gesture": "g", "commands": [
        {"verb": "press", "id": "a"}]}).code == "bad-command"


def test_a_client_that_goes_mid_gesture_closes_its_step(rig):
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.2), label="drag", gesture="g", phase="begin")
    assert rig.undo.keeping
    rig.api.bye(t.id)
    assert not rig.undo.keeping


# ---- the graph's verbs

def _doc(r):
    return r.loaded_patch.graph.doc


def test_a_wire_lands_the_section_as_one_step_that_undoes_whole(rig):
    t = rig.api.hello("telephone")
    before = _doc(rig)
    epoch = rig.api.epoch_of(rig.deck)
    got = _send(rig, t, Command("wire", "output.1.image", {"from": "scene"}), label="show it")
    assert got.ok, got.refusal
    assert {"from": "scene", "to": "output.1.image"} in _doc(rig)["wires"]
    assert got.results[0]["epoch"] == rig.api.epoch_of(rig.deck) > epoch
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "telephone: show it"
    rig.undo.undo()
    assert _doc(rig) == before


def test_a_wire_the_graph_refuses_is_said_in_the_edit_layers_words_and_lands_nothing(rig):
    t = rig.api.hello("telephone")
    before = _doc(rig)
    got = _send(rig, t, _set("shape.1.bright", norm=0.2),
                Command("wire", "acid.1.image", {"from": "scene"}))
    assert not got.ok and got.refusal.at == 1 and got.refusal.code == "refused"
    assert got.refusal.words.startswith("wire scene → acid.1.image — acid.1 has no port 'image'")
    assert _doc(rig) == before


def test_unwire_and_drop_land_and_a_missing_node_is_refused(rig):
    t = rig.api.hello("telephone")
    assert _send(rig, t, Command("unwire", "scene.camera")).ok
    assert all(w["to"] != "scene.camera" for w in _doc(rig)["wires"])
    gone = _send(rig, t, Command("drop", "nope.3"))
    assert not gone.ok and gone.refusal.words == "nope 3 is not in the patch's graph"
    assert _send(rig, t, Command("drop", "camera.1")).ok
    assert all(w["from"] != "camera.1" for w in _doc(rig)["wires"])


def test_the_plugin_has_no_graph_verbs(rig):
    plug = rig.api.hello("plugin", role=surface.PLUGIN)
    got = _send(rig, plug, Command("drop", "camera.1"))
    assert not got.ok and got.refusal.code == "role"
