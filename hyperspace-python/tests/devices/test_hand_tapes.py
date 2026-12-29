"""Hand tapes (hands/tape.py): record real frames once, replay them anywhere.

Recorded here from the fake ``leap``, so the round trip runs on every
machine. The tapes under tests/fixtures/hands/ are replayed through
`HandsIO` and the ghost hands, the way the app plays one under
`[hands] tape`.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from fake_hands import hand
from support.hands_leap import Clock, FakeLeap, source
from support.hands_room import _rx, _ry, lane, play, pose, write_tape

from hyperspace import ghost as G
from hyperspace import hands as H
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands import core as hc
from hyperspace.hands import room as R
from hyperspace.hands import tape as T


@pytest.fixture()
def leap(monkeypatch):
    fake = FakeLeap()
    monkeypatch.setitem(sys.modules, "leap", fake)
    return fake


TAPES = sorted((Path(__file__).parent.parent / "fixtures" / "hands").glob("*.json"))


def _recorded(leap, tmp_path, n=12):
    """A tape of n frames from the fake camera: both hands, the right
    closing to a fist, the left leaving for the last three."""
    clock = Clock()
    src, conn = source(leap, "screentop", clock=clock)
    k = [0]

    def sleep(dt):                 # each poll: the next camera frame, 1/90 s on
        clock.t += 1 / 90
        if k[0] < n:
            hs = [hand("right", "fist" if k[0] > n // 2 else "open", (80.0, 200.0, 0.0))]
            if k[0] < n - 3:
                hs.append(hand("left", "open", (-80.0, 210.0 + k[0], 0.0)))
            conn.fire("on_tracking_event", NS(hands=hs))
            k[0] += 1

    sleep(0)
    t = T.record(src, n / 90 + 0.05, mode="screentop", clock=clock, sleep=sleep)
    path = tmp_path / "rig.json"
    T.save(t, path)
    return t, path, src


def deg(v):
    return (v - 0.5) * 360.0


def _tilted():
    """A Leap on a wedge, 20 degrees up and 15 round: Leap to room."""
    return _ry(math.radians(15.0)) @ _rx(math.radians(20.0))


def _levelled(tmp_path, mode="desktop"):
    cal = tmp_path / "calibration.json"
    level = R.level_of(*pose(sensor=_tilted()), mode)
    hc.save_calibration(cal, {}, room={"mode": mode, "level": level})
    return cal


def test_a_recorded_tape_keeps_every_frame_and_skeleton(leap, tmp_path):
    t, path, _ = _recorded(leap, tmp_path)
    assert len(t["frames"]) == 12 and t["mode"] == "screentop"
    assert [sorted(f["hands"]) for f in t["frames"]][-1] == ["right"]   # leaving is data
    back = T.load(path)
    f0 = back["frames"][0]["hands"]["left"]
    assert f0["confidence"] == 1.0 and "roll" in f0["features"]
    sk = f0["skeleton"]
    assert len(sk["digits"]) == 5 and all(len(d) == 4 for d in sk["digits"])
    assert isinstance(sk["palm"], tuple) and sk["palm"] == (-80.0, 210.0, 0.0)
    assert back["frames"][1]["t"] == pytest.approx(1 / 90, abs=1e-4)
    # a document of another schema is refused
    p = tmp_path / "x.json"
    p.write_text('{"schema": "hyperspace.hands/1", "axes": {}}')
    with pytest.raises(ValueError, match="not a hand tape"):
        T.load(p)


@pytest.mark.slow
def test_handsio_plays_a_tape_instead_of_the_camera(leap, tmp_path):
    """`[hands] tape`: HandsIO plays it (its mode, its frames, looping) and
    the ghost hands draw it like the camera."""
    _, path, _ = _recorded(leap, tmp_path)
    n_conn = len(leap.connections)
    clock = Clock()
    io = HandsIO(HandSettings.from_config({}), {"out": "", "tape": str(path)}, clock=clock)
    assert isinstance(io.source, T.TapeSource) and len(leap.connections) == n_conn
    assert io.cfg["mode"] == "screentop" and io.source.on
    io.poll(1 / 60)
    assert set(io.skeleton) == {"left", "right"} and io.present["left"]
    clock.t = 11 / 90                                  # the last frames: the left hand gone
    io.poll(1 / 60)
    assert set(io.skeleton) == {"right"} and not io.present["left"]
    clock.t = io.source.length + 0.001                 # and round again
    seq = io.source.latest()[0]
    io.poll(1 / 60)
    assert seq > 12 and set(io.skeleton) == {"left", "right"}
    gh = G.Ghost(ctx=None, state=G.GhostState(on=True))
    gh.source = io
    poses, _, _ = gh.poses(0.0, 1.6)
    assert [p.side for p in poses] == ["left", "right"]
    # screentop: the stage is the camera turned over (hands.room.MODES)
    assert np.allclose(poses[1].palm, (-80.0, -200.0, 0.0))

    # every fixture tape replays through HandsIO and the ghost
    for tape_path in TAPES:
        tape = T.load(tape_path)
        assert tape["frames"], f"{tape_path.name} is empty"
        clock = Clock()
        io = HandsIO(HandSettings.from_config({}),
                     {"out": "", "tape": str(tape_path)}, clock=clock)
        gh = G.Ghost(ctx=None, state=G.GhostState(on=True))
        gh.source = io
        seen = set()
        for k in range(int(io.source.length * 60)):
            clock.t = k / 60
            io.poll(1 / 60)
            got = gh.poses(clock.t, 16 / 9)
            for p in got[0] if got else ():
                seen.add(p.side)
                assert np.isfinite(p.joints).all() and p.joints.shape[1:] == (5, 3)
        assert seen, f"{tape_path.name}: no hand ever showed"


def test_a_tape_that_does_not_loop_goes_quiet_stale_s_after_its_end(leap, tmp_path):
    _, path, _ = _recorded(leap, tmp_path)
    clock = Clock()
    src = T.TapeSource(path, clock, loop=False)
    assert set(src.skeletons()[2]) == {"left", "right"}
    clock.t = src.length                               # the last frame holds briefly...
    assert set(src.latest()[2]) == {"right"}
    clock.t = src.length + T.STALE_S + 0.01            # ...then the hands are gone
    assert src.latest()[2] == {} and src.skeletons()[2] == {}


def test_a_tape_reads_in_its_own_frame_and_never_gets_the_rooms_levelling(tmp_path):
    """A screentop tape in an environment whose desktop hands have a levelling: the tape's
    mode, no levelling, and no way to make or clear one from it."""
    cal = _levelled(tmp_path, "desktop")
    before = cal.read_text()
    p = pose(roll=25.0, pitch=-15.0, yaw=40.0, sensor=R.MODES["screentop"])
    run = play(write_tape(tmp_path / "t.json", [p] * 3, mode="screentop"), cal=cal)
    assert run.io.on_tape and run.io.level is None
    got = [deg(lane(run, f"right.room.{k}")[-1]) for k in R.ROOM]
    assert got == pytest.approx([25.0, -15.0, 40.0], abs=0.05)
    run.io.start_level()
    assert run.io.levelling == 0.0 and "tape" in run.io.cal_note
    run.io.clear_level()
    assert cal.read_text() == before

    # every fixture tape: room lanes on the circle, or NaN with a hand away
    for path in TAPES:
        run = play(path)
        for s in H.SIDES:
            for k in H.ROOM:
                assert all(math.isnan(v) or 0.0 <= v < 1.0
                           for v in lane(run, f"{s}.room.{k}"))
