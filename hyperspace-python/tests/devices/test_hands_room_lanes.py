"""The six room lanes per hand: the palm's angles in the room's frame, the
pole cone, the seam, NaN when no frame; tape-driven hand poses played through
`HandsIO` the way `[hands] tape` plays one."""

from __future__ import annotations

import json
import math
import random

import pytest
from support.hands import _frame, make_app
from support.hands_room import lane, play, pose, write_tape
from support.ui_shell import build_rig

from hyperspace import devices, ghost, graphview
from hyperspace import hands as H
from hyperspace.hands import core as hc
from hyperspace.hands import room as R
from hyperspace.hands.device import HandsDevice
from hyperspace.routing import Binding

UP_AWAY = ((0.0, -1.0, 0.0), (0.0, 0.0, -1.0))        # level: palm down, fingers away


def deg(v):
    return (v - 0.5) * 360.0


def turned(a, b):
    """Shortest difference between two lane values, in degrees."""
    return R.wrap((a - b) * 360.0)


def test_each_room_lane_reads_its_own_turn_with_the_rooms_signs(tmp_path):
    for name, kw in [("yaw", {"yaw": 30.0}), ("pitch", {"pitch": 30.0}),
                     ("roll", {"roll": 30.0})]:
        run = play(write_tape(tmp_path / f"{name}.json", [pose(**kw)] * 3))
        for k in R.ROOM:
            want = 30.0 if k == name else 0.0
            assert deg(lane(run, f"right.room.{k}")[-1]) == pytest.approx(want, abs=0.05)

    # fingers swinging left is +yaw, rising +pitch; the palm's right side
    # rising +roll: spelled in raw vectors, with no helper's convention
    s = math.sqrt(0.5)
    m = R.MODES["desktop"]
    read = lambda n, d: R.angles(R.palm_axes(n, d, m))
    roll, pitch, yaw, _ = read((0.0, -1.0, 0.0), (-s, 0.0, -s))     # fingers front-left
    assert yaw == pytest.approx(45.0) and roll == pytest.approx(0.0, abs=1e-9)
    roll, pitch, yaw, _ = read((0.0, -s, -s), (0.0, s, -s))         # fingers up-front
    assert pitch == pytest.approx(45.0) and yaw == pytest.approx(0.0, abs=1e-9)
    roll, pitch, yaw, _ = read((s, -s, 0.0), (0.0, 0.0, -1.0))      # the normal leans right
    assert roll == pytest.approx(45.0) and pitch == pytest.approx(0.0, abs=1e-9)

    # the anatomical axes mirror: the room lanes read both hands alike
    p = pose(roll=25.0, pitch=-15.0, yaw=40.0)
    left = play(write_tape(tmp_path / "l.json", [p] * 3, side="left"))
    right = play(write_tape(tmp_path / "r.json", [p] * 3, side="right"))
    for k in R.ROOM:
        assert (lane(left, f"left.room.{k}")[-1]
                == pytest.approx(lane(right, f"right.room.{k}")[-1], abs=1e-4))

    rng = random.Random(51)
    for _ in range(300):
        want = (rng.uniform(-179, 179), rng.uniform(-75, 75), rng.uniform(-179, 179))
        n, d = pose(*want)
        assert R.angles(R.palm_axes(n, d, m))[:3] == pytest.approx(want, abs=1e-6)


def test_the_same_room_pose_reads_the_same_from_every_mount(tmp_path):
    """The sensor's frame is taken out: hung, on a table or on a head."""
    for mode in sorted(R.MODES):
        p = pose(roll=25.0, pitch=-15.0, yaw=40.0, sensor=R.MODES[mode])
        run = play(write_tape(tmp_path / f"{mode}.json", [p] * 3, mode=mode), mode=mode)
        got = [deg(lane(run, f"right.room.{k}")[-1]) for k in R.ROOM]
        assert got == pytest.approx([25.0, -15.0, 40.0], abs=0.05), mode
    # a copy, because the instrument imports nothing from the host
    assert R.MODES == ghost.MODES


def test_the_hands_page_names_the_ghost_hands_mirror_by_its_id():
    from hyperspace.hands import panel
    assert panel.MIRROR == ghost.MIRROR


def test_inside_the_pole_cone_yaw_holds_and_roll_carries_the_twist(tmp_path):
    # fingers straight up, the hand twisting about them
    poses = [pose(yaw=10.0, pitch=2.0 * k) for k in range(45)]        # up to vertical
    poses += [pose(yaw=10.0, pitch=90.0, roll=2.0 * k) for k in range(30)]
    seen = []
    run = play(write_tape(tmp_path / "up.json", poses),
               each=lambda io, k: seen.append(io.room["right"].pole))
    yaw, roll = lane(run, "right.room.yaw"), lane(run, "right.room.roll")
    assert seen[-1] and not seen[0]
    assert all(deg(v) == pytest.approx(10.0, abs=0.1) for v in yaw)
    assert deg(roll[-1]) == pytest.approx(58.0, abs=0.2)

    # a hand hovering about POLE_DEG off vertical, its yaw noisy as a short
    # vector's: once in, it stays in until POLE_EXIT_DEG
    poses = [pose(yaw=10.0, pitch=70.0 + k) for k in range(14)]             # in, at 83
    poses += [pose(yaw=10.0 + (60.0 if k % 2 else -60.0), pitch=81.0 if k % 2 else 83.0)
              for k in range(30)]
    seen = []
    run = play(write_tape(tmp_path / "edge.json", poses),
               each=lambda io, k: seen.append(io.room["right"].pole))
    assert all(seen[14:])
    assert all(deg(v) == pytest.approx(10.0, abs=0.2) for v in lane(run, "right.room.yaw"))

    # fingers up from the first frame: nothing to read yaw from, so no lane
    # reads until the hand leaves the margin; then it reads plainly
    poses = [pose(yaw=30.0, pitch=88.0)] * 4 + [pose(yaw=30.0, pitch=60.0)] * 2
    run = play(write_tape(tmp_path / "first.json", poses))
    y = lane(run, "right.room.yaw")
    assert all(math.isnan(v) for v in y[:4])
    assert deg(y[4]) == pytest.approx(30.0, abs=0.1)
    assert deg(lane(run, "right.room.pitch")[4]) == pytest.approx(60.0, abs=0.1)

    # fingers up and past vertical: the plain reading flips yaw and roll by
    # 180 degrees; here pitch runs on past 90 and they stay
    poses = [pose(yaw=20.0, pitch=2.0 * k) for k in range(70)]         # to 138
    run = play(write_tape(tmp_path / "over.json", poses))
    yaw, pitch, roll = (lane(run, f"right.room.{k}") for k in ("yaw", "pitch", "roll"))
    assert all(deg(v) == pytest.approx(20.0, abs=0.1) for v in yaw)
    assert all(deg(v) == pytest.approx(0.0, abs=0.1) for v in roll)
    assert deg(pitch[-1]) == pytest.approx(138.0, abs=0.1)
    assert all(turned(pitch[k], pitch[k - 1]) == pytest.approx(2.0, abs=0.1)
               for k in range(1, len(pitch)))


def test_the_seam_is_crossed_in_one_frame_and_never_swept(tmp_path):
    # two whole turns, past +-180 twice, with the filter on
    poses = [pose(yaw=90.0 + 4.0 * k) for k in range(180)]
    run = play(write_tape(tmp_path / "turn.json", poses), smooth=1.0, response=4.0)
    y = lane(run, "right.room.yaw")
    assert all(0.0 <= v < 1.0 for v in y)
    jumps = [k for k in range(1, len(y)) if abs(y[k] - y[k - 1]) > 0.5]
    assert len(jumps) == 2                                  # a seam a turn, each one frame
    for k in range(1, len(y)):
        assert 0.0 <= turned(y[k], y[k - 1]) < 8.0          # always onward, no sweep back
    assert turned(y[-1], 0.5 + R.wrap(90.0 + 4.0 * 179) / 360.0) == pytest.approx(0.0, abs=10.0)

    # roll held at the seam: a palm turned up, shaking across +-180 on a real
    # hand's jitter; filtered wrapped, it would read the middle of the lane
    poses = [pose(roll=180.0 + (1.0 if k % 2 else -1.0)) for k in range(60)]
    run = play(write_tape(tmp_path / "jitter.json", poses), smooth=1.0, response=4.0)
    y = lane(run, "right.room.roll")
    assert all(v < 0.02 or v > 0.98 for v in y)


def test_room_lanes_read_nan_when_there_is_no_frame(tmp_path):
    m = R.MODES["desktop"]
    assert R.palm_axes((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), m) is None
    assert R.palm_axes((0.0, -1.0, 0.0), (0.0, 0.0, 0.0), m) is None
    assert R.palm_axes((0.0, 0.0, -1.0), (0.0, 0.0, -1.0), m) is None       # parallel
    assert R.palm_axes((math.nan, -1.0, 0.0), (0.0, 0.0, -1.0), m) is None
    assert R.palm_axes((0.0, -1.0, 0.0), (math.inf, 0.0, -1.0), m) is None
    run = play(write_tape(tmp_path / "v.json", [((0.0, 0.0, -1.0), (0.0, 0.0, -1.0))] * 2))
    assert all(math.isnan(v) for v in lane(run, "right.room.yaw"))

    # a source with no skeleton: the features hold only the anatomical angles
    path = write_tape(tmp_path / "t.json", [UP_AWAY] * 3)
    tape = json.loads(path.read_text())
    for f in tape["frames"]:
        f["hands"]["right"]["skeleton"] = None
    path.write_text(json.dumps(tape))
    run = play(path)
    assert all(math.isnan(v) for v in lane(run, "right.room.roll"))
    assert lane(run, "right.roll")[-1] == pytest.approx(0.5, abs=1e-3)

    # a hand the box keeps out is lost too
    cal = tmp_path / "hands.json"
    cal.write_text(json.dumps({"schema": hc.CAL_SCHEMA, "axes": {},
                               "box": {"x": [-500.0, 0.0], "y": None, "z": None}}))
    run = play(write_tape(tmp_path / "box.json", [UP_AWAY] * 3), cal=cal)
    assert run.io.box is not None
    assert all(math.isnan(v) for v in lane(run, "right.room.yaw"))

    # a lost hand reads NaN that frame and returns with no glide
    poses = [pose(yaw=-120.0)] * 20 + [None] * 3 + [pose(yaw=150.0)] * 3
    run = play(write_tape(tmp_path / "lost.json", poses), smooth=1.0, response=4.0)
    y = lane(run, "right.room.yaw")
    assert deg(y[19]) == pytest.approx(-120.0, abs=0.1)
    assert all(math.isnan(v) for v in y[20:23])
    assert deg(y[23]) == pytest.approx(150.0, abs=0.1)      # at once: no way round the circle


def test_nothing_of_the_camera_reaches_the_lanes(tmp_path):
    """An orbit, written to the camera between frames, moves no lane."""
    app = make_app(tmp_path)
    path = write_tape(tmp_path / "t.json", [pose(roll=20.0, yaw=30.0)] * 6)
    still = play(path, router=app.router)

    def orbit(io, k):
        app.reg["shape.1.orientation.y"].set(0.5 * k)
        app.reg["shape.1.orientation.x"].set(-0.3 * k)
        app.reg["shape.1.scale"].set(1.0 + k)
        _frame(app)

    orbiting = play(path, router=app.router, each=orbit)
    assert app.reg["shape.1.orientation.y"].value != 0.0
    assert orbiting.lanes == still.lanes


def test_room_lanes_are_offered_as_bipolar_ports_resting_level(tmp_path):
    run = play(write_tape(tmp_path / "t.json", [UP_AWAY]))
    rests, lay = run.io.rests(), run.io.layout
    assert [rests[i] for i in lay.room.values()] == [0.5] * 6
    assert rests[lay.grab["right"]] == 0.0

    dev = HandsDevice("hands", {}, None, io=run.io)
    room = [p for p in dev.sources if p.group == "room"]
    assert [p.name for p in room] == [f"{s}.room.{k}" for s in H.SIDES for k in H.ROOM]
    assert all(p.bipolar and p.rest == 0.5 and p.scheme == "hand" for p in room)


def test_a_room_route_moves_the_camera_one_for_one_across_the_seam(tmp_path):
    want = [170.0 + k for k in range(21)]                  # 170 ... 190 degrees, through the seam
    path = write_tape(tmp_path / "t.json", [pose(yaw=a) for a in want])

    # a position row from the room yaw to the wrapping camera yaw, depth 1
    app = make_app(tmp_path)
    app.table.add(Binding("hand:right.room.yaw", "shape.1.orientation.y", "position"))
    yaw = app.reg["shape.1.orientation.y"]
    yaw.set(0.0)
    seen = []

    def each(io, k):
        _frame(app)
        seen.append(math.degrees(yaw.value))

    play(path, router=app.router, each=each)
    for got, a in zip(seen, want):
        assert R.wrap(got - a) == pytest.approx(0.0, abs=0.2)
    assert yaw.base == pytest.approx(0.0)                   # the row never wrote the base

    # a wire dropped on the graph, through `Edit.connect` as a drag makes it
    with build_rig(tmp_path) as rig:
        table, reg = rig.router.table, rig.reg
        for b in list(table.bindings):
            if b.target in ("shape.1.orientation.y", "shape.1.bright"):
                table.remove(b)
        io_run = play(path)
        devs = devices.DeviceRegistry(devices=[HandsDevice("hands", {}, None, io=io_run.io)])
        view = graphview.build(table, reg, rig.router, devs, None, None)
        e = graphview.Edit(table, reg, rig.router, view)
        assert e.refusal("out:hand:right.room.yaw", "mod:shape.1.orientation.y") is None
        row = e.connect("out:hand:right.room.yaw", "mod:shape.1.orientation.y")
        assert (row.value, row.motion) == (1.0, None)       # depth 1, no feel
        row.op, row.when = "position", None
        plain = e.connect("out:hand:right.room.pitch", "mod:shape.1.bright")
        assert (plain.value, plain.motion) == (1.0, None)   # a plain target: depth 1, no feel
        table.remove(plain)

        yaw = reg["shape.1.orientation.y"]
        yaw.set(0.0)
        seen = []

        def each(io, k):
            rig.router.modulate()
            reg.apply()
            seen.append(math.degrees(yaw.value))

        play(path, router=rig.router, each=each)
        assert yaw.base == pytest.approx(0.0)
    for got, a in zip(seen, want):
        assert R.wrap(got - a) == pytest.approx(0.0, abs=0.2)
