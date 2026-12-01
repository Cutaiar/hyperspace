"""hands.json keeps the box's calibration as hyperspace.hands/3, with a backup of an older file."""

import json
import math
import re

import pytest
from support.hands import hand, rig, run
from support.hands_room import FPS, _rx, _ry, lane, play, pose, write_tape

from hyperspace import hands
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands import core as hc
from hyperspace.hands import room as R

CAL3 = "hyperspace.hands/3"
UP_AWAY = ((0.0, -1.0, 0.0), (0.0, 0.0, -1.0))        # level: palm down, fingers away
# a calibration file as an earlier build wrote it, not in this build's own formatting
OLD_FILE = ('{"schema": "hyperspace.hands/1",\n'
            '   "axes": {"right.y": {"lo": 150.0, "hi": 250.0},'
            ' "left.x": {"lo": -214.2, "hi": 18.5}}}\n')


def ax(r, name):
    return r.io.axis(name)


def tri(j, n):
    return (j % n) / (n - 1)


def wide(j, side="right"):
    """A hand sweeping x 20…200, y 120…320, z −90…90 mm, out of step."""
    return hand(side, pos=(20.0 + 180.0 * tri(j, 20), 120.0 + 200.0 * tri(j, 15),
                           -90.0 + 180.0 * tri(j, 12)))


def sweep(r, path, seconds=1.0):
    """A whole calibration sweep of `path(j)` → hands; the palms it saw."""
    r.io.start_calibration(seconds)
    seen, j = [], 0
    while r.io._cal is not None:
        assert j < 1000
        hs_ = path(j)
        hs_ = hs_ if isinstance(hs_, tuple) else (hs_,)
        seen += [(h.palm.position.x, h.palm.position.y, h.palm.position.z) for h in hs_]
        run(r, 1, *hs_)
        j += 1
    return seen


def deg(v):
    return (v - 0.5) * 360.0


def _tilted():
    """A Leap on a wedge, 20° up and 15° round: Leap → room."""
    return _ry(math.radians(15.0)) @ _rx(math.radians(20.0))


def _level(tmp_path, sensor, seconds=0.5):
    """Level on a flat palm seen through `sensor`, then read a turned one."""
    flat = pose(sensor=sensor)
    turned_palm = pose(roll=25.0, pitch=-15.0, yaw=40.0, sensor=sensor)
    n = int(FPS * seconds) + 8
    path = write_tape(tmp_path / "t.json", [flat] * n + [turned_palm] * 3)
    cal = tmp_path / "hands.json"

    def start(io, k):
        if k == 0:
            io.start_level(seconds)

    return play(path, cal=cal, each=start, live=True), cal


def _start(io, k):
    if k == 0:
        io.start_level()


def _levelled(tmp_path, mode="desktop"):
    cal = tmp_path / "hands.json"
    level = R.level_of(*pose(sensor=_tilted()), mode)
    hc.save_calibration(cal, {}, room={"mode": mode, "level": level})
    return cal


def test_ranges_box_units_and_room_level_round_trip_as_hands_3(tmp_path, capsys):
    r = rig(tmp_path)
    r.io.start_calibration(1.0)
    for j in range(70):
        run(r, 1, hand(pos=(0.0, 150 + 100 * (j % 35) / 34, 0.0)))
    assert not r.io.calibrating and "calibrated" in r.io.cal_note
    st = r.io.state[ax(r, "right.y")]
    assert st.lo == pytest.approx(150, abs=8) and st.hi == pytest.approx(250, abs=8)
    saved = json.loads((tmp_path / "hands.json").read_text())["axes"]
    assert saved["right.y"]["hi"] == pytest.approx(st.hi, abs=1e-3)
    assert saved["left.y"] == {"lo": 100.0, "hi": 350.0}     # never reached: default
    again = rig(tmp_path)
    assert again.io.state[ax(again, "right.y")].hi == pytest.approx(st.hi, abs=1e-3)
    again.io.reset_ranges()
    assert again.io.state[ax(again, "right.y")].hi == 350.0

    box_dir = tmp_path / "box"
    r = rig(box_dir)
    sweep(r, wide)
    again = rig(box_dir)
    assert again.io.box == {c: tuple(round(n, 3) for n in r.io.box[c]) for c in "xyz"}
    r.io.box = {"x": (-262.0, 262.0), "y": None, "z": (-148.1234567, 131.0)}
    r.io.save_ranges()
    assert rig(box_dir).io.box == {"x": (-262.0, 262.0), "y": None, "z": (-148.123, 131.0)}
    saved = json.loads((box_dir / "hands.json").read_text())
    assert saved["box"] == {"x": [-262.0, 262.0], "y": None, "z": [-148.123, 131.0]}
    assert saved["axes"]["right.y"]["hi"] == pytest.approx(r.io.state[ax(r, "right.y")].hi,
                                                           abs=1e-3)
    assert hands.core.load_box(None) is None and hands.core.load_box(box_dir / "no") is None

    path = tmp_path / "units.json"
    capsys.readouterr()
    hc.save_calibration(path, {}, None, hc.Units(mm=120.0, origin=(0.0, 210.0, -5.0), tilt=20))
    doc = json.loads(path.read_text())
    assert doc["schema"] == "hyperspace.hands/3"
    assert doc["units"] == {"mm": 120.0, "origin": [0.0, 210.0, -5.0], "tilt": 20}
    assert hc.load_units(path) == hc.Units(120.0, (0.0, 210.0, -5.0), 20.0)
    hc.save_calibration(path, {}, None)
    assert json.loads(path.read_text())["units"] == {"mm": None, "origin": None,
                                                     "tilt": hc.UNITS_TILT}
    assert hc.load_units(path) == hc.Units()
    assert capsys.readouterr().err == ""

    _, cal = _level(tmp_path / "level", _tilted())
    raw = json.loads(cal.read_text())
    assert raw["schema"] == hc.CAL_SCHEMA == "hyperspace.hands/3"       # no schema move
    assert raw["room"]["mode"] == "desktop" and len(raw["room"]["level"]) == 3
    again = play(write_tape(tmp_path / "again.json",
                            [pose(roll=25.0, pitch=-15.0, yaw=40.0, sensor=_tilted())] * 3),
                 cal=cal, live=True)
    got = [deg(lane(again, f"right.room.{k}")[-1]) for k in R.ROOM]
    assert got == pytest.approx([25.0, -15.0, 40.0], abs=0.1)
    again.io.clear_level()
    assert again.io.level is None and "room" not in json.loads(cal.read_text())


def test_reset_ranges_opens_the_box_and_saves_that(tmp_path):
    r = rig(tmp_path)
    sweep(r, wide)
    assert r.io.box is not None and json.loads((tmp_path / "hands.json").read_text())["box"]
    r.io.reset_ranges()
    assert r.io.box is None and r.io.cal_note == "ranges back to the defaults, box open"
    saved = json.loads((tmp_path / "hands.json").read_text())
    assert "box" in saved and saved["box"] is None
    run(r, 1, hand(pos=(600.0, 900.0, 500.0)))
    assert r.io.present["right"]
    assert rig(tmp_path).io.box is None


def test_an_unlevelled_file_is_written_as_it_was(tmp_path):
    cal = tmp_path / "hands.json"
    r = play(write_tape(tmp_path / "t.json", [UP_AWAY] * 2), cal=cal)
    r.io.save_ranges()
    assert set(json.loads(cal.read_text())) == {"schema", "axes", "box", "units"}


def test_the_first_save_over_an_older_file_copies_it_beside_itself(tmp_path, monkeypatch):
    path, bak = tmp_path / "hands.json", tmp_path / "hands.json.bak-v1"
    path.write_text(OLD_FILE)
    r = rig(tmp_path)
    sweep(r, wide)                                    # the first save of this build
    assert bak.read_text() == OLD_FILE
    assert json.loads(path.read_text())["schema"] == "hyperspace.hands/3"
    assert "the old file kept as hands.json.bak-v1" in r.io.cal_note
    sweep(r, wide)                                    # a /3 file now: no second copy
    r.io.reset_ranges()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["hands.json", "hands.json.bak-v1"]
    assert bak.read_text() == OLD_FILE and "kept" not in r.io.cal_note
    # a name already taken — an older backup, the owner's own copy — is never overwritten
    path.write_text(OLD_FILE.replace("150.0", "151.0"))
    rig(tmp_path).io.reset_ranges()
    assert bak.read_text() == OLD_FILE
    more = [p for p in tmp_path.iterdir() if p.name.startswith("hands.json.bak-v1-")]
    assert len(more) == 1 and more[0].read_text() == OLD_FILE.replace("150.0", "151.0")
    assert re.fullmatch(r"hands\.json\.bak-v1-\d{8}-\d{6}", more[0].name)
    path.write_text("not json at all")                # a third in the same second: still kept
    rig(tmp_path).io.reset_ranges()
    baks = {p.name: p.read_text() for p in tmp_path.iterdir() if ".bak-" in p.name}
    assert len(baks) == 3 and "not json at all" in baks.values()
    assert json.loads(path.read_text())["box"] is None
    # no file yet: nothing to keep
    fresh = tmp_path / "fresh"
    rig(fresh).io.reset_ranges()
    assert [p.name for p in fresh.iterdir()] == ["hands.json"]

    # a /2 file is kept as .bak-v2 by the first save, then rewritten /3
    two = tmp_path / "two"
    two.mkdir()
    old = json.dumps({"schema": "hyperspace.hands/2", "axes": {}, "box": None})
    (two / "hands.json").write_text(old)
    io = HandsIO(HandSettings.from_config(), source=object(), out=object(),
                 cal_path=two / "hands.json")
    io.reset_ranges()
    assert (two / "hands.json.bak-v2").read_text() == old
    assert json.loads((two / "hands.json").read_text())["schema"] == CAL3
    assert "kept as hands.json.bak-v2" in io.cal_note

    # a backup that cannot be made never stops the save
    nobak = tmp_path / "nobak"
    nobak.mkdir()
    (nobak / "hands.json").write_text(OLD_FILE)
    r = rig(nobak)

    def refuse(*a, **k):
        raise PermissionError("read-only folder")

    with monkeypatch.context() as m:
        m.setattr(hands.core, "_keep", refuse)
        sweep(r, wide)
    saved = json.loads((nobak / "hands.json").read_text())
    assert saved["schema"] == "hyperspace.hands/3" and saved["box"] is not None
    assert "no backup of the old file: read-only folder" in r.io.cal_note
    assert "calibrated" in r.io.cal_note
    assert [p.name for p in nobak.iterdir()] == ["hands.json"]

    # a save that fails does not copy the old file again
    failing = tmp_path / "failing"
    failing.mkdir()
    (failing / "hands.json").write_text(OLD_FILE)
    r = rig(failing)

    def refuse_save(*a, **k):
        raise PermissionError("read-only file")

    monkeypatch.setattr(hands.core, "save_calibration", refuse_save)
    for _ in range(3):
        r.io.reset_ranges()
        assert r.io.cal_note == "save: read-only file"
    assert sorted(p.name for p in failing.iterdir()) == ["hands.json", "hands.json.bak-v1"]
    assert (failing / "hands.json").read_text() == OLD_FILE == (
        failing / "hands.json.bak-v1").read_text()


_BAD_LEVELS = ["yes", [1, 2, 3], [[1, 0, 0], [0, 1, 0]],
               [[2, 0, 0], [0, 1, 0], [0, 0, 1]],
               [[1, 0, 0], [0, 1, 0], [0, 0, -1]],     # a mirror
               [[1, 0, 0], [0, 1, 0], [0, 0, "x"]]]


def test_a_bad_entry_in_hands_json_is_ignored_and_said(tmp_path, capsys):
    path = tmp_path / "hands.json"

    def load(box):
        path.write_text(json.dumps({"schema": "hyperspace.hands/2", "axes": {}, "box": box}))
        capsys.readouterr()
        r = rig(tmp_path)
        return r, capsys.readouterr().err.splitlines()

    r, said = load({"x": [5, 1], "y": "tall", "z": [-150, 150]})
    assert r.io.box == {"x": None, "y": None, "z": (-150.0, 150.0)}
    assert len(said) == 2 and said[0].startswith("hands: hands.json: box.x:")
    assert said[1].startswith("hands: hands.json: box.y:")
    run(r, 1, hand(pos=(900.0, 900.0, 0.0)))
    assert r.io.present["right"]                      # the bad coordinates bound nothing
    run(r, 1, hand(pos=(900.0, 900.0, 300.0)))
    assert not r.io.present["right"]                  # the good one still does
    r, said = load({"x": [-200, 200], "y": [80, 400]})              # a missing pair
    assert r.io.box == {"x": (-200.0, 200.0), "y": (80.0, 400.0), "z": None}
    assert len(said) == 1 and said[0].startswith("hands: hands.json: box.z:")
    for bad in ([1, 2, 3], [1], [True, 5], [None, 5], ["1", "2"], [3, 3], {"lo": 1, "hi": 2},
                [float("nan"), 5], [0, float("inf")]):
        r, said = load({"x": bad, "y": None, "z": None})
        assert r.io.box is None and len(said) == 1, bad
        run(r, 1, hand(pos=(900.0, 900.0, 900.0)))
        assert r.io.present["right"], bad
    for bad in ("shut", [1, 2], 7):                   # no object at all: no box
        r, said = load(bad)
        assert r.io.box is None and len(said) == 1 and "box:" in said[0], bad
    r, said = load(None)
    assert r.io.box is None and said == []
    r, said = load({"x": None, "y": None, "z": None})
    assert r.io.box is None and said == []

    path.write_text(json.dumps({"schema": CAL3, "axes": {},
                                "units": {"mm": -3, "origin": [1, 2], "tilt": "steep"}}))
    capsys.readouterr()
    assert hc.load_units(path) == hc.Units()
    err = capsys.readouterr().err
    assert "units.mm" in err and "units.origin" in err and "units.tilt" in err

    for mode in ("desktop", "nosuch"):
        for bad in _BAD_LEVELS:
            path.write_text(json.dumps({"schema": hc.CAL_SCHEMA, "axes": {},
                                        "room": {"mode": mode, "level": bad}}))
            capsys.readouterr()
            assert hc.load_room(path) is None, (mode, bad)
            assert "room" in capsys.readouterr().err, (mode, bad)

    for mode in (["desktop"], {"a": 1}, None, 3):
        room = {"mode": mode, "level": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}
        path.write_text(json.dumps({"schema": hc.CAL_SCHEMA, "axes": {}, "room": room}))
        capsys.readouterr()
        played = play(write_tape(tmp_path / "t.json", [UP_AWAY] * 2), cal=path, live=True)
        assert played.io.level is None and "room" in capsys.readouterr().err, mode

    cal = _levelled(tmp_path / "other", "desktop")
    capsys.readouterr()
    played = play(write_tape(tmp_path / "t.json", [UP_AWAY] * 3), cal=cal, live=True,
                  mode="screentop")
    assert played.io.level is None and "levelled in desktop" in capsys.readouterr().err
    played.io.save_ranges()
    assert json.loads(cal.read_text())["room"]["mode"] == "desktop"


def test_levelling_makes_a_tilted_mount_read_level(tmp_path):
    played, _ = _level(tmp_path, _tilted())
    got = [deg(lane(played, f"right.room.{k}")[-1]) for k in R.ROOM]
    assert got == pytest.approx([25.0, -15.0, 40.0], abs=0.1)
    assert "levelled" in played.io.cal_note
    assert played.io.levelling == 0.0

    cal = tmp_path / "slow.json"
    poses = [pose(sensor=_tilted())] * int(FPS * 2.0)
    seen = []
    slow = play(write_tape(tmp_path / "t.json", poses), cal=cal, each=lambda io, k: (
        _start(io, k), seen.append(io.level)), live=True, dt=1.0 / 20.0)
    assert slow.io.level is not None and "levelled on 3" in slow.io.cal_note
    assert seen[20] is None         # past the second, still short


def _too_few(tmp_path):
    poses = [UP_AWAY] * 10 + [None] * int(FPS * (hc.LEVEL_S + hc.LEVEL_WAIT_S + 0.2))
    return write_tape(tmp_path / "t.json", poses), "too few"


def _two_hands(tmp_path):
    path = write_tape(tmp_path / "t.json", [UP_AWAY] * 120)
    tape = json.loads(path.read_text())
    other = hand("left", pos=(-40.0, 200.0, 0.0), normal=pose(roll=70.0)[0], direction=UP_AWAY[1])
    for f in tape["frames"][40:60]:
        f["hands"]["left"] = {"features": hc.features(other), "confidence": 1.0,
                              "skeleton": hc.skeleton(other)}
    path.write_text(json.dumps(tape))
    return path, "two hands"


def _moving(tmp_path):
    return write_tape(tmp_path / "t.json", [pose(yaw=-40.0 + k) for k in range(120)]), "moved"


def _facing_up(tmp_path):
    return write_tape(tmp_path / "t.json", [pose(roll=90.0)] * 120), "facing down"


def _a_sweep(tmp_path):
    return write_tape(tmp_path / "t.json", [UP_AWAY] * 2), None


@pytest.mark.parametrize("make", [_too_few, _two_hands, _moving, _facing_up, _a_sweep])
def test_a_bad_levelling_capture_is_refused_and_saves_nothing(tmp_path, make):
    path, why = make(tmp_path)
    cal = tmp_path / "hands.json"
    if make is _a_sweep:
        played = play(path, cal=cal, live=True)
        played.io.start_calibration(5.0)
        note = played.io.cal_note
        played.io.start_level()
        assert played.io.levelling == 0.0 and played.io.cal_note == note
        assert played.io.level is None and not cal.exists()
        played.io.cancel_calibration()
        played.io.start_level()
        assert played.io.levelling > 0.0
        played.io.start_calibration(5.0)
        assert played.io.levelling == 0.0
        return
    played = play(path, cal=cal, each=_start, live=True)
    assert played.io.level is None and why in played.io.cal_note and not cal.exists()
    assert played.io.levelling == 0.0
