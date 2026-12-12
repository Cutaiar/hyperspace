"""The hands tracker through the control API: the panel reads the setup and
what the tracker sees as data, and tells the tracker to solo an axis, sweep,
reset its ranges and level the room by the verb ``hands``, each a batch of
its own and no undo step, refused in the tracker's words; a performer may do
neither."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import pytest
from support.ui_shell import FakeLeap
from support.undo import boot, labels

from hyperspace import hands, surface, undo
from hyperspace.hands.signal import shape
from hyperspace.surface import Batch, Command
from hyperspace.surface.hands import CAL_SECONDS, TRANSFER_STEPS


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.now = 0.0
    r.settings = hands.HandSettings.from_config({})
    r.io = hands.HandsIO(r.settings, {"out": ""}, source=FakeLeap(), clock=lambda: r.now)
    r.api = surface.Surface(deck=r.deck)
    r.api.control = r.control
    r.api.devices = NS(devices=[NS(kind="hands", role="leap", io=r.io)],
                       ctx=NS(hand_settings=r.settings))
    r.panel = r.api.hello("panel", role=surface.PANEL)
    yield r
    undo.install(None)


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "hands", dry=dry), by)


def _tell(r, do, **args):
    return _land(r, Command("hands", "leap", {"do": do, **args}))


# ---- the read ----


def test_the_read_is_the_setups_axes_and_the_trackers_state(rig):
    got = rig.api.hands(rig.panel)
    assert got["role"] == "leap"
    assert [a["name"] for a in got["axes"]] == [a.name for a in rig.settings.axes]
    first = got["axes"][0]
    assert first["side"] == "left" and first["conflict"] == ""
    assert first["twin"] == hands.core.twin(rig.settings, first["name"]).name
    t = got["tracker"]
    assert t["status"] == "tracking" and t["mode"] == "desktop"
    assert t["present"] == {"left": False, "right": False}
    assert t["frame"] == {"left": None, "right": None} and t["box"] is None
    assert len(t["axes"]) == len(rig.settings.axes) and t["solo"] is None
    assert set(t["pinches"]["right"]) == set(hands.PINCHES)
    assert "transfer" not in got


def test_the_dance_lanes_are_named_by_their_addresses_and_read_none_while_away(rig):
    d = rig.api.hands(rig.panel)["tracker"]["dance"]
    want = [f"hand:{s}.{k}" for s in hands.SIDES for k in hands.core.DANCE]
    want += [f"hand:{s}.grab" for s in hands.SIDES]
    want += [f"hand:{s}.room.{k}" for s in hands.SIDES for k in hands.room.ROOM]
    assert sorted(d["lanes"]) == sorted(want)
    assert d["lanes"]["hand:left.curl.index"] is None and d["lanes"]["hand:left.grab"] == 0.0
    assert [(p["name"], p["address"], p["value"]) for p in d["pair"]] == [
        ("gap", "hands:gap", None), ("twist", "hands:twist", None)]
    assert d["fist"] == {"left": None, "right": None}


def test_an_axis_asked_for_brings_its_transfer(rig):
    a = rig.settings.axes[2]
    a.deadzone, a.curve = 0.1, 0.5
    got = rig.api.hands(rig.panel, 2)["transfer"]
    assert len(got) == TRANSFER_STEPS + 1
    assert got[TRANSFER_STEPS // 2] == pytest.approx(
        shape(0.5, bipolar=a.bipolar, deadzone=0.1, c=0.5))
    assert "transfer" not in rig.api.hands(rig.panel, len(rig.settings.axes))


def test_with_no_tracker_the_setup_reads_and_with_no_setup_nothing_does(rig):
    rig.api.devices = NS(devices=[], ctx=NS(hand_settings=rig.settings))
    got = rig.api.hands(rig.panel)
    assert got["role"] is None and got["tracker"] is None and got["axes"]
    rig.api.devices = NS(devices=[], ctx=NS(hand_settings=None))
    assert rig.api.hands(rig.panel) is None


def test_a_performer_may_not_read_the_hands(rig):
    assert rig.api.hands(rig.api.hello("telephone")).code == "role"


# ---- the verb ----


def test_solo_sends_one_axis_and_no_axis_every_one(rig):
    assert _tell(rig, "solo", axis=3).ok and rig.io.solo == 3
    assert rig.api.hands(rig.panel)["tracker"]["solo"] == 3
    assert _tell(rig, "solo").ok and rig.io.solo is None
    for bad in (-1, len(rig.settings.axes), True, "3"):
        assert _tell(rig, "solo", axis=bad).refusal.code == "bad-value", bad


def test_a_sweep_runs_for_its_seconds_and_one_at_a_time(rig):
    assert _tell(rig, "cancel").refusal.code == "refused"
    assert _tell(rig, "calibrate").ok
    assert rig.io.calibrating == pytest.approx(CAL_SECONDS)
    assert _tell(rig, "calibrate", seconds=5).refusal.code == "refused"
    assert _tell(rig, "level").refusal.code == "refused"        # a sweep's palms move
    assert _tell(rig, "cancel").ok and rig.io.calibrating == 0
    assert _tell(rig, "calibrate", seconds=5).ok and rig.io.calibrating == pytest.approx(5)
    for bad in (0, -1, math.inf, "5"):
        assert _tell(rig, "calibrate", seconds=bad).refusal.code in ("bad-value", "refused")


def test_reset_ranges_opens_the_box_and_levelling_clears_only_a_levelled_room(rig):
    rig.io.box = {"x": (-100.0, 100.0), "y": None, "z": None}
    assert rig.api.hands(rig.panel)["tracker"]["box"] == {"x": (-100.0, 100.0), "y": None,
                                                          "z": None}
    assert _tell(rig, "reset_ranges").ok and rig.io.box is None
    assert _tell(rig, "clear_level").refusal.code == "refused"
    assert _tell(rig, "level").ok and rig.io.levelling > 0
    rig.io.level = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    assert rig.api.hands(rig.panel)["tracker"]["levelled"]
    assert _tell(rig, "clear_level").ok and rig.io.level is None


def test_the_verb_is_refused_for_a_tracker_not_open_and_a_do_it_lacks(rig):
    assert _land(rig, Command("hands", "nope", {"do": "solo"})).refusal.code == "no-node"
    assert _tell(rig, "dance").refusal.code == "bad-command"
    assert Command.from_json({"verb": "hands", "id": "leap"}).code == "bad-command"
    rig.api.devices = NS(devices=[], ctx=NS(hand_settings=rig.settings))
    assert _tell(rig, "solo").refusal.code == "no-node"


def test_the_verb_is_a_batch_of_its_own_no_undo_step_and_dry_changes_nothing(rig):
    before = labels(rig)
    assert _land(rig, Command("hands", "leap", {"do": "solo", "axis": 1}), dry=True).ok
    assert rig.io.solo is None
    assert _tell(rig, "solo", axis=1).ok and labels(rig) == before
    both = _land(rig, Command("hands", "leap", {"do": "solo"}),
                 Command("set", "hands.smooth", {"value": 2.0}))
    assert both.refusal.code == "bad-command"


def test_a_performer_may_not_tell_the_tracker(rig):
    t = rig.api.hello("telephone")
    assert _land(rig, Command("hands", "leap", {"do": "solo", "axis": 1}), by=t).refusal.code \
        == "role"
    assert rig.io.solo is None
