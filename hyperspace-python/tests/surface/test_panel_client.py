"""The panel as a client of the control API: its mirror watches only what a
frame read and holds what the feed sent, its commands land in the slot after
its frame, and a drag is one gesture, one undo step, ended when let go."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import surface, ui_client, undo
from hyperspace.surface import Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.down = False
    r.pc = ui_client.PanelClient(r.api, r.cd, held=lambda: r.down)
    yield r
    undo.install(None)


def _frame(r, n: int = 1, *, read=()) -> None:
    """`n` frames in the app's order: the slot (step 2), undo, the apply, then
    the panel's frame (step 15) reading `read`."""
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()
        r.pc.frame()
        for pid in read:
            r.pc.entry(pid)


def test_the_panel_is_a_client_in_the_panels_role(rig):
    assert rig.pc.me.role == surface.PANEL and rig.api.clients["panel"] is rig.pc.me


def test_a_first_read_is_at_once_and_later_ones_come_by_the_feed(rig):
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.25)
    assert rig.pc.base("shape.1.bright") == pytest.approx(p.base)
    _frame(rig, 2, read=["shape.1.bright"])
    assert rig.pc.watching == ("shape.1.bright",)
    p.set_norm(0.75)
    _frame(rig, 1, read=["shape.1.bright"])
    assert rig.pc.entry("shape.1.bright")["norm"] == pytest.approx(0.75)


def test_the_mirror_lets_go_of_what_no_frame_reads(rig):
    _frame(rig, 2, read=["shape.1.bright", "shape.1.speed"])
    _frame(rig, 2, read=["shape.1.speed"])
    assert rig.pc.watching == ("shape.1.speed",) and "shape.1.bright" not in rig.pc.mirror


def test_a_command_lands_in_the_slot_after_the_panels_frame(rig):
    rig.pc.send(Command("set", "shape.1.bright", {"norm": 0.4}), label="dim it")
    assert rig.reg["shape.1.bright"].norm != pytest.approx(0.4)
    _frame(rig)
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.4)


def test_a_drag_is_one_gesture_and_one_undo_step_ended_when_let_go(rig):
    _frame(rig, SETTLE)
    p = rig.reg["shape.1.bright"]
    was = p.norm
    rig.down = True
    for i in range(30):
        rig.pc.drag("knob", Command("set", "shape.1.bright", {"norm": i / 40}), label="bright")
        _frame(rig)
    _frame(rig, 5)                                  # held still: the gesture stays
    assert rig.pc.drags and rig.undo.keeping
    rig.down = False
    _frame(rig, 2)
    assert not rig.pc.drags and not rig.undo.keeping
    _frame(rig, SETTLE)
    assert labels(rig).count("panel: bright") == 1
    rig.undo.undo()
    assert p.norm == pytest.approx(was)


def test_a_refusal_is_kept_for_the_panel_to_say(rig):
    rig.pc.send(Command("set", "nope.1.x", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said == "there is no param nope.1.x on the deck"


def test_what_a_frame_wrote_is_read_back_until_it_lands(rig):
    rig.pc.drag("knob", Command("set", "shape.1.speed", {"value": 0.5}))
    assert rig.pc.base("shape.1.speed") == 0.5
    _frame(rig, read=["shape.1.speed"])
    got = rig.pc.base("shape.1.speed")
    assert rig.pc.pending == {} and got == pytest.approx(rig.reg["shape.1.speed"].base)


def test_a_drag_that_lingers_rides_over_gaps_shorter_than_its_linger(rig):
    now = [0.0]
    rig.pc.seconds = lambda: now[0]
    for t in (0.0, 0.1, 0.3, 0.45):                 # a swipe: writes with gaps, no button
        now[0] = t
        rig.pc.drag("swipe", Command("set", "shape.1.speed", {"value": t + 0.2}), linger=0.25)
        _frame(rig)
    assert rig.pc.drags
    now[0] = 0.8
    _frame(rig)
    assert not rig.pc.drags


def test_a_panel_setting_takes_no_undo_step(rig):
    _frame(rig, SETTLE)
    steps = len(rig.meta_undo.stack) + len(rig.undo.stack)
    said = []
    rig.pc._heard = lambda reply: said.append(reply)
    rig.pc.send(Command("set", "ui.knob_lab", {"on": True}), label="show it")
    _frame(rig, SETTLE)
    assert said and said[0].ok
    assert len(rig.meta_undo.stack) + len(rig.undo.stack) == steps


def test_a_panel_its_host_gave_no_client_makes_one_over_its_registry(rig):
    from types import SimpleNamespace
    panel = SimpleNamespace(reg=rig.reg)
    c = ui_client.of(panel)
    assert c is not None and ui_client.of(panel) is c and c.lands
    c.send(Command("set", "shape.1.bright", {"norm": 0.35}))
    ui_client.frame(panel)
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.35)


def test_a_reply_that_lands_clears_the_last_refusal_and_a_read_is_a_list(rig):
    rig.pc.send(Command("set", "nope.1.x", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said
    rig.pc.send(Command("set", "shape.1.bright", {"norm": 0.4}))
    _frame(rig)
    assert rig.pc.said == ""
    assert rig.api.values(rig.pc.me, "shape.1.bright").code == "bad-command"


def test_a_drag_on_a_latched_stack_opens_it_so_the_undo_key_takes_the_drag_back(rig):
    _frame(rig, SETTLE)
    p = rig.reg["shape.1.bright"]
    was = p.norm
    rig.undo.latched = True
    undo.by_hand(True)
    try:
        rig.down = True
        for i in range(10):
            rig.pc.drag("knob", Command("set", "shape.1.bright", {"norm": i / 20}), label="bright")
            _frame(rig)
        rig.down = False
        _frame(rig, 2 + SETTLE)
        assert not rig.undo.latched
        undo.undo()
        assert p.norm == pytest.approx(was)
    finally:
        undo.by_hand(False)
