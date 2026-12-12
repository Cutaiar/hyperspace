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


def _ramp(pid, **args):
    return Command("ramp", pid, args)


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


def test_the_undos_line_names_the_step_and_stands_until_the_history_moves(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    p = rig.reg["shape.1.bright"]
    was = p.norm
    assert _send(rig, panel, _set("shape.1.bright", norm=0.9 if was < 0.5 else 0.1), label="mine").ok
    _frame(rig, SETTLE)
    assert _send(rig, panel, Command("undo")).ok
    said = rig.api.undo_said(panel)
    assert said["status"] == "undid panel: mine" and said["standing"]
    _frame(rig, SETTLE)
    assert rig.api.undo_said(panel)["standing"]
    assert _send(rig, panel, Command("redo")).ok
    said = rig.api.undo_said(panel)
    assert said["status"] == "redid panel: mine" and said["standing"]
    assert _send(rig, panel, _set("shape.1.bright", norm=0.5), label="next").ok
    _frame(rig, SETTLE)
    assert not rig.api.undo_said(panel)["standing"]


def test_a_performer_may_not_read_the_undos_line(rig):
    got = rig.api.undo_said(rig.api.hello("telephone"))
    assert got.code == "role"


def test_a_client_that_comes_back_under_the_same_name_may_not_undo_the_gone_sessions_step(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    assert _send(rig, t, _set("shape.1.bright", norm=0.9 if p.norm < 0.5 else 0.1), label="mine").ok
    _frame(rig, SETTLE)
    rig.api.bye(t.id)
    again = rig.api.hello("telephone")
    assert again.id != t.id
    refused = _send(rig, again, Command("undo"))
    assert not refused.ok and refused.refusal.code == "not-yours"


def test_a_name_with_a_colon_is_refused_so_no_label_reads_as_anothers(rig):
    got = rig.api.hello("telephone: x")
    assert isinstance(got, surface.Refusal) and got.code == "bad-command"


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
    t = rig.api.hello("panel", role=surface.PANEL)
    before = _doc(rig)
    epoch = rig.api.epoch_of(rig.deck)
    got = _send(rig, t, Command("wire", "output.1.image", {"from": "scene"}), label="show it")
    assert got.ok, got.refusal
    assert {"from": "scene", "to": "output.1.image"} in _doc(rig)["wires"]
    assert got.results[0]["epoch"] == rig.api.epoch_of(rig.deck) > epoch
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: show it"
    rig.undo.undo()
    assert _doc(rig) == before


def test_a_wire_the_graph_refuses_is_said_in_the_edit_layers_words_and_lands_nothing(rig):
    t = rig.api.hello("telephone")
    before = _doc(rig)
    got = _send(rig, t, Command("wire", "acid.1.image", {"from": "scene"}))
    assert not got.ok and got.refusal.at == 0 and got.refusal.code == "refused"
    assert got.refusal.words.startswith("wire scene → acid.1.image — acid.1 has no port 'image'")
    assert _doc(rig) == before


def test_unwire_and_drop_land_and_a_missing_node_is_refused(rig):
    t = rig.api.hello("telephone")
    assert _send(rig, t, Command("unwire", "scene.camera")).ok
    assert all(w["to"] != "scene.camera" for w in _doc(rig)["wires"])
    gone = _send(rig, t, Command("drop", "nope.3"))
    assert not gone.ok and gone.refusal.code == "no-node"
    assert gone.refusal.words == "nope 3 is not in the patch's graph"
    assert _send(rig, t, Command("drop", "camera.1")).ok
    assert all(w["from"] != "camera.1" for w in _doc(rig)["wires"])


def test_the_plugin_has_no_graph_verbs(rig):
    plug = rig.api.hello("plugin", role=surface.PLUGIN)
    got = _send(rig, plug, Command("drop", "camera.1"))
    assert not got.ok and got.refusal.code == "role"


def test_a_performer_never_wires_unwires_or_deletes_an_output(rig):
    t = rig.api.hello("telephone")
    before = _doc(rig)
    for cmd in (Command("wire", "output.1.image", {"from": "scene"}), Command("drop", "output.all"),
                Command("unwire", "output.all.image"),
                Command("wire", "rin:output.1/image", {"from": "scene"}),
                Command("wire", "output.1.image", {"from": "rout:canvas"}),
                Command("drop", "render:output.all"), Command("drop", "render:canvas"),
                Command("unwire", "rin:output.all/image")):
        got = _send(rig, t, cmd)
        assert not got.ok and got.refusal.code == "meta", cmd
    assert _doc(rig) == before


def test_a_graph_verb_is_a_batch_of_its_own_and_waits_while_a_step_is_held(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    mixed = _send(rig, panel, _set("shape.1.bright", norm=0.2), Command("unwire", "scene.camera"))
    assert not mixed.ok and mixed.refusal.code == "bad-command"
    undo.keep_open("a dial held", rig.undo)
    held = _send(rig, panel, Command("unwire", "scene.camera"))
    assert not held.ok and held.refusal.code == "busy"


def test_a_refused_end_still_ends_the_gesture_and_an_end_may_hold_nothing(rig):
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.2), gesture="g", phase="begin")
    refused = _send(rig, t, _set("nope.1.x", norm=0.3), gesture="g", phase="end")
    assert not refused.ok and not rig.undo.keeping
    _send(rig, t, _set("shape.1.bright", norm=0.2), gesture="h", phase="begin")
    empty = Batch.from_json({"client": t.id, "gesture": "h", "phase": "end", "commands": []})
    got = []
    rig.cd.send(t, empty, got.append)
    _frame(rig)
    assert got[0].ok and not rig.undo.keeping


def test_a_perform_replaces_only_the_last_batch_waiting_and_only_its_like(rig):
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.1), gesture="g", phase="begin")
    perform = Batch(t.id, (_set("shape.1.bright", norm=0.3),), gesture="g", phase="perform")
    end = Batch(t.id, (_set("shape.1.bright", norm=0.5),), gesture="g", phase="end")
    rig.cd.send(t, perform)
    rig.cd.send(t, end)
    rig.cd.send(t, Batch(t.id, (_set("shape.1.bright", norm=0.9),), gesture="g", phase="perform"))
    assert len(rig.cd.waiting) == 3
    dry = Batch(t.id, (_set("shape.1.bright", norm=0.7),), gesture="g", phase="perform", dry=True)
    rig.cd.send(t, dry)
    assert len(rig.cd.waiting) == 4


def test_a_superseded_perform_is_told_in_the_next_slot_stamped(rig):
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.1), gesture="g", phase="begin")
    got = []
    for n in (0.2, 0.3):
        rig.cd.send(t, Batch(t.id, (_set("shape.1.bright", norm=n),), gesture="g", phase="perform"),
                    got.append)
    assert got == []
    _frame(rig)
    assert got[0].results == [{"superseded": True}] and got[0].deck == "the deck" and got[0].serial


def test_a_from_that_is_not_words_is_refused(rig):
    got = Batch.from_json({"client": "t", "commands": [{"verb": "unwire", "id": "a.b", "from": 3}]})
    assert isinstance(got, surface.Refusal) and got.words == "unwire a.b takes from as words, not 3"


def test_an_undo_in_the_frame_after_a_batch_takes_it_back(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    was = p.norm
    assert _send(rig, t, _set("shape.1.bright", norm=0.9 if was < 0.5 else 0.1), label="brighter").ok
    assert rig.undo._open is None and labels(rig)[-1] == "telephone: brighter"
    back = _send(rig, t, Command("undo"))
    assert back.ok and back.results[0]["step"] == "telephone: brighter" and p.norm == pytest.approx(was)
    again = _send(rig, t, Command("redo"))
    assert again.ok and p.norm != pytest.approx(was)


def test_a_performer_may_not_undo_over_a_persons_change_still_being_made(rig):
    t = rig.api.hello("telephone")
    assert _send(rig, t, _set("shape.1.bright", norm=0.2), label="mine").ok
    rig.reg["shape.1.speed"].set_norm(0.9)          # a knob turned, its tick not yet run
    got = _send(rig, t, Command("undo"))
    assert not got.ok and got.refusal.code == "not-yours"
    assert got.refusal.words.startswith("the last step on the deck is a change still being made")
    assert rig.reg["shape.1.speed"].norm == pytest.approx(0.9)


def test_a_knob_turned_just_after_a_clients_batch_is_a_step_of_its_own(rig):
    t = rig.api.hello("telephone")
    bright, speed = rig.reg["shape.1.bright"], rig.reg["shape.1.speed"]
    speed_was = speed.norm
    assert _send(rig, t, _set("shape.1.bright", norm=0.2), label="dim").ok
    for i in range(5):                              # turned through the frames that follow
        speed.set_norm(0.6 + i / 20)
        _frame(rig)
    _frame(rig, SETTLE)
    assert labels(rig)[-2] == "telephone: dim" and labels(rig)[-1].startswith(speed.label)
    rig.undo.undo()
    assert speed.norm == pytest.approx(speed_was) and bright.norm == pytest.approx(0.2)
    assert _send(rig, t, Command("undo")).ok


def test_an_undo_mid_ramp_cancels_every_ramp_of_its_batch_and_puts_the_before_back(rig):
    t = rig.api.hello("telephone")
    bright, speed = rig.reg["shape.1.bright"], rig.reg["shape.1.speed"]
    bright.set_norm(0.0)
    speed.set_norm(0.0)
    _frame(rig, SETTLE)
    assert _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=8.0),
                 _ramp("shape.1.speed", norm=1.0, over=8.0), label="up").ok
    _frame(rig, 60)
    assert 0.0 < bright.norm < 1.0 and labels(rig)[-1] == "telephone: up"
    back = _send(rig, t, Command("undo"))
    assert back.ok and back.results[0]["step"] == "telephone: up"
    assert rig.api.glides == []
    assert (bright.norm, speed.norm) == pytest.approx((0.0, 0.0), abs=1e-6)
    _frame(rig, 60 + SETTLE)
    assert (bright.norm, speed.norm) == pytest.approx((0.0, 0.0), abs=1e-6)
    assert labels(rig)[-1] != "telephone: up"


def test_a_redo_of_a_ramps_step_lands_its_target_at_once(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _frame(rig, SETTLE)
    assert _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=8.0), label="up").ok
    _frame(rig, 30)
    assert _send(rig, t, Command("undo")).ok and p.norm == pytest.approx(0.0, abs=1e-6)
    again = _send(rig, t, Command("redo"))
    assert again.ok and again.results[0]["step"] == "telephone: up"
    assert p.norm == pytest.approx(1.0) and rig.api.glides == []
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "telephone: up"


def test_an_undo_after_a_ramp_landed_puts_the_before_back(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _frame(rig, SETTLE)
    assert _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=0.5), label="up").ok
    _frame(rig, 40)
    assert p.norm == pytest.approx(1.0) and rig.api.glides == [] and labels(rig)[-1] == "telephone: up"
    assert _send(rig, t, Command("undo")).ok and p.norm == pytest.approx(0.0, abs=1e-6)


def test_a_batch_during_a_ramp_then_undo_takes_back_that_batch_and_the_ramp_runs_on(rig):
    t = rig.api.hello("telephone")
    bright, alpha = rig.reg["shape.1.bright"], rig.reg["shape.1.lines_alpha"]
    bright.set_norm(0.0)
    alpha_was = alpha.norm
    _frame(rig, SETTLE)
    assert _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=2.0), label="up").ok
    _frame(rig, 20)
    assert _send(rig, t, _set("shape.1.lines_alpha", norm=0.2 if alpha_was > 0.5 else 0.8),
                 label="lines").ok
    back = _send(rig, t, Command("undo"))
    assert back.ok and back.results[0]["step"] == "telephone: lines"
    assert alpha.norm == pytest.approx(alpha_was)
    mid = bright.norm
    assert 0.0 < mid < 1.0 and len(rig.api.glides) == 1
    _frame(rig, 10)
    assert bright.norm > mid
    _frame(rig, 120)
    assert bright.norm == pytest.approx(1.0) and labels(rig)[-1] == "telephone: up"


def test_a_ramp_that_raises_mid_way_leaves_no_step_of_its_own(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _frame(rig, SETTLE)
    assert _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=2.0), label="up").ok
    _frame(rig, 20)
    put = p.put
    p.put = lambda v: 1 / 0
    _frame(rig)
    p.put = put
    assert rig.api.glides == [] and 0.0 < p.norm < 1.0
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "telephone: up"
    assert _send(rig, t, Command("undo")).ok and p.norm == pytest.approx(0.0, abs=1e-6)


def test_a_dry_undo_leaves_a_restores_follow_up_frames_alone(rig):
    t = rig.api.hello("telephone")
    assert _send(rig, t, _set("shape.1.bright", norm=0.2), label="dim").ok
    assert _send(rig, t, _set("shape.1.speed", norm=0.7), label="faster").ok
    rig.undo.undo()
    absorbing = rig.undo._absorb
    assert absorbing > 0
    assert rig.api.land(Batch(t.id, (Command("undo"),), dry=True), t).ok
    assert rig.undo._absorb == absorbing


def test_the_panels_undo_key_mid_ramp_cancels_it_too(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _frame(rig, SETTLE)
    assert _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=4.0), label="up").ok
    _frame(rig, 30)
    rig.undo.undo()
    _frame(rig, 30)
    assert p.norm == pytest.approx(0.0, abs=1e-6) and rig.api.glides == []


def test_a_performers_undo_waits_for_nothing_but_its_own_held_gesture(rig):
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.2), label="drag", gesture="g", phase="begin")
    held = _send(rig, t, Command("undo"))
    assert not held.ok and held.refusal.code == "refused"
    assert held.refusal.words == "'telephone: drag' is a gesture still held; end it, then undo"
    _send(rig, t, _set("shape.1.bright", norm=0.3), gesture="g", phase="end")
    assert _send(rig, t, Command("undo")).ok


def test_a_newer_drag_update_lands_after_what_another_client_sent_before_it(rig):
    t, other = rig.api.hello("telephone"), rig.api.hello("tablet")
    p = rig.reg["shape.1.bright"]
    assert _send(rig, t, _set("shape.1.bright", norm=0.1), gesture="g", phase="begin").ok
    rig.cd.send(t, Batch(t.id, (_set("shape.1.bright", norm=0.2),), gesture="g", phase="perform"))
    rig.cd.send(other, Batch(other.id, (_set("shape.1.bright", norm=0.5),)))
    rig.cd.send(t, Batch(t.id, (_set("shape.1.bright", norm=0.8),), gesture="g", phase="perform"))
    _frame(rig)
    assert p.norm == pytest.approx(0.8)
