"""The interaction box: a hand outside it reads absent with a BOX_EDGE
margin; a sweep sets it — fake hands, no SDK."""

import json
import math

import pytest
from support.hands import DT, hand, rig, run

from devices._8 import BOX, SkelSource, ax, boxed, pct, same, sweep, tilt, tri, wide
from hyperspace import hands
from hyperspace.hands.leapwire import features


def test_a_hand_outside_the_box_reads_absent_everywhere():
    r = boxed()
    r.src = r.io.source = SkelSource(r.clock)
    pinched = {"tips": (10.0, 80.0, 80.0, 80.0), "palm_w": 85.0}
    msgs = run(r, 2, hand(pos=(100.0, 200.0, 0.0), **pinched))
    assert r.io.present["right"] and r.io.gates["right"]["index"].on
    assert "right" in r.io.skeleton and r.io.outside["right"] is None
    assert {(m.type, m.note) for m in msgs if m.type == "note_on"} == {
        ("note_on", 121), ("note_on", 104)}
    k = ax(r, "right.y")
    assert r.io.lanes()[k] == pytest.approx(0.4)
    msgs = run(r, 1, hand(pos=(300.0, 200.0, 0.0), **pinched))     # tracked, 100 mm past a face
    lanes = r.io.lanes()
    assert all(math.isnan(u) for u in lanes[:12])                   # every axis lets go
    assert lanes[r.io.layout.presence["right"]] == 0.0
    assert lanes[r.io.gate_lane("right", "index")] == 0.0
    assert not r.io.present["right"] and not r.io.gates["right"]["index"].on
    assert {(m.type, m.note) for m in msgs} == {("note_off", 121), ("note_off", 104)}
    assert r.io.skeleton == {} and r.io.frame["right"] is None
    assert r.io.outside["right"]["x"] == 300.0 and r.io.outside["left"] is None
    run(r, 1)                                                        # and gone altogether
    assert r.io.outside == {"left": None, "right": None}

    # no box (the default): a palm far outside every range is present and reads 1.0
    r = rig()
    assert r.io.box is None and r.io.outside == {"left": None, "right": None}
    run(r, 2, hand(pos=(600.0, 900.0, 500.0)))
    assert r.io.present == {"left": False, "right": True}
    lanes = r.io.lanes()
    assert [lanes[ax(r, f"right.{c}")] for c in "xyz"] == [1.0, 1.0, 1.0]
    assert r.io.outside["right"] is None and r.io.frame["right"]["x"] == 600.0
    # a box that holds everything changes no lane and no message, to the float
    a, b = rig(), boxed(box={c: (-1e6, 1e6) for c in "xyz"})
    for q in (a, b):
        q.s.smooth, q.s.response, q.s.catch_s = 1.0, 4.0, 0.15     # the real filter and catch
    for j in range(90):
        hs_ = [] if 30 <= j < 40 else [                      # ten frames away, then back
            hand("left", pos=(-300.0 + 9.0 * j, 60.0 + 5.0 * j, 200.0 - 4.0 * j),
                 tips=(10.0 + j, 80.0, 80.0, 80.0), palm_w=85.0),
            hand("right", pos=(700.0 - 11.0 * j, 950.0 - 9.0 * j, -400.0 + 7.0 * j),
                 direction=tilt(0.01 * j))]
        assert run(a, 1, *hs_) == run(b, 1, *hs_)
        assert same(a.io.lanes(), b.io.lanes()) and a.io.present == b.io.present
        assert a.io.frame == b.io.frame and b.io.outside == {"left": None, "right": None}


def test_the_box_edge_has_hysteresis_and_a_confidence_dip_evicts_nothing():
    r = boxed()
    at = lambda x: run(r, 1, hand(pos=(x, 200.0, 0.0)))
    at(190.0)
    assert r.io.present["right"]
    flips = []
    for j in range(40):                              # ±5 mm about the face at 200
        flips += at(195.0 if j % 2 else 205.0)
        assert r.io.present["right"] and r.io.outside["right"] is None
    assert [m for m in flips if m.type in ("note_on", "note_off")] == []
    at(200.0 + hands.core.BOX_EDGE - 0.5)
    assert r.io.present["right"]                     # still in, just short of the edge
    at(200.0 + hands.core.BOX_EDGE + 0.5)
    assert not r.io.present["right"] and r.io.outside["right"] is not None
    for j in range(40):                              # out: hovering past the face stays out
        at(200.5 if j % 2 else 210.0)
        assert not r.io.present["right"]
    at(199.5)                                        # in only inside the face
    assert r.io.present["right"] and r.io.outside["right"] is None
    # every face, and both directions of each
    for c, (lo, hi) in BOX.items():
        for face, sign in ((lo, -1.0), (hi, 1.0)):
            pos = {"x": 0.0, "y": 200.0, "z": 0.0}
            f = lambda d, c=c, face=face, sign=sign, pos=pos: {**pos, c: face + sign * d}
            assert hands.core.inside(BOX, f(0.0)) and not hands.core.inside(BOX, f(0.1))
            assert hands.core.inside(BOX, f(hands.core.BOX_EDGE), hands.core.BOX_EDGE)
            assert not hands.core.inside(BOX, f(hands.core.BOX_EDGE + 0.1), hands.core.BOX_EDGE)

    # a dip in confidence in the edge band: the Schmitt state is the palm's,
    # not presence's, so the hand is in again the next frame without moving
    r = boxed(min_confidence=0.1)
    at = lambda x, conf=1.0: run(r, 1, hand(pos=(x, 200.0, 0.0), conf=conf))
    at(190.0)
    at(210.0)
    assert r.io.present["right"]
    at(210.0, conf=0.05)
    assert not r.io.present["right"] and r.io.outside["right"] is None   # the floor's, not the box's
    at(210.0)
    assert r.io.present["right"]
    run(r, 1)                                         # no hand at all: the state is forgotten
    at(210.0)
    assert not r.io.present["right"] and r.io.outside["right"] is not None


def test_low_confidence_counts_as_absent():
    r = rig(min_confidence=0.5)
    assert run(r, 1, hand(conf=0.2)) == [] and not r.io.present["right"]


def test_a_sweep_sets_the_box_from_each_hands_own_palm_travel(tmp_path):
    r = rig(tmp_path)
    seen = sweep(r, wide)                             # the right hand only
    xs, ys, zs = (pct([p[k] for p in seen]) for k in range(3))
    m = hands.core.BOX_MARGIN
    assert r.io.box == {"x": (-(xs[1] + m), xs[1] + m),          # symmetric about the camera
                        "y": (ys[0] - m, ys[1] + m), "z": (zs[0] - m, zs[1] + m)}
    assert xs[1] > 190 and ys[0] < 130 and zs[1] > 80            # the sweep was the wide one
    bx, by, bz = (r.io.box[c] for c in "xyz")
    assert r.io.cal_note.startswith("calibrated 3 axes, 9 not reached · box "
                                    f"{bx[1] - bx[0]:.0f} × {by[1] - by[0]:.0f} × "
                                    f"{bz[1] - bz[0]:.0f} mm")
    saved = json.loads((tmp_path / "calibration.json").read_text())
    assert saved["schema"] == "hyperspace.hands/3"
    assert saved["box"]["x"] == [round(-(xs[1] + m), 3), round(xs[1] + m, 3)]
    # the other hand, never swept, is inside on its own side
    run(r, 1, hand("left", pos=(-xs[1], 200.0, 0.0)), hand("right", pos=(xs[1], ys[1], zs[0])))
    assert r.io.present == {"left": True, "right": True}
    # and a hand at an axis's end stop is still in: the box ends a margin past it
    st = r.io.state[ax(r, "right.x")]
    assert st.hi == pytest.approx(xs[1]) and r.io.lanes()[ax(r, "right.x")] == pytest.approx(1.0)

    # the palm is sampled whatever the dofs
    r = rig(tmp_path / "dofs", dofs=["roll", "pitch"])
    assert not {a.feature for a in r.io.axes} & {"x", "y", "z"}
    seen = sweep(r, wide)
    assert r.io.box is not None and all(r.io.box[c] is not None for c in "xyz")
    assert r.io.box["y"] == (pct([p[1] for p in seen])[0] - hands.core.BOX_MARGIN,
                             pct([p[1] for p in seen])[1] + hands.core.BOX_MARGIN)
    run(r, 1, hand(pos=(0.0, 900.0, 0.0)))
    assert not r.io.present["right"]

    # each hand's own travel makes a coordinate swept: two hands 200 mm apart
    # that never move sideways leave x open, not a slot
    r = rig(tmp_path / "still")
    sweep(r, lambda j: (hand("left", pos=(-100.0, 120.0 + 200.0 * tri(j, 15), 0.0)),
                        hand("right", pos=(100.0, 320.0 - 200.0 * tri(j, 15), 60.0))))
    assert r.io.box["x"] is None and r.io.box["z"] is None and r.io.box["y"] is not None
    run(r, 1, hand("left", pos=(-190.0, 200.0, 0.0)), hand("right", pos=(190.0, 200.0, 60.0)))
    assert r.io.present == {"left": True, "right": True}

    # a frame without a whole palm (a missing z, a NaN y, an infinite x) is
    # no sample: the sweep ends with the box still unset
    r = rig(dofs=["roll"])
    r.io.start_calibration(1.0)
    f = features(hand())
    bad = {"right": ({k: v for k, v in f.items() if k != "z"} | {"y": math.nan}, 1.0),
           "left": ({**features(hand("left")), "x": math.inf}, 1.0)}
    for _ in range(90):
        r.clock.t += DT
        r.src.seq += 1
        r.src.hands = bad
        r.io.poll(DT)
    assert r.io.calibrating == 0 and r.io.box is None

    # a coordinate not swept is left open
    r = rig(tmp_path / "open")
    sweep(r, lambda j: hand(pos=(60.0 + 40.0 * tri(j, 9), 120.0 + 200.0 * tri(j, 15),
                                 -90.0 + 180.0 * tri(j, 12))))    # 40 mm sideways: a slot
    assert r.io.box["x"] is None and r.io.box["y"] is not None and r.io.box["z"] is not None
    assert r.io.cal_note.endswith("box: x open (not swept)")
    run(r, 1, hand(pos=(900.0, 200.0, 0.0)))
    assert r.io.present["right"]                      # x bounds nothing
    sweep(r, lambda j: hand(pos=(0.0, 150.0 + 100.0 * tri(j, 35), 0.0)))   # nothing wide enough
    assert r.io.box is None and r.io.cal_note.endswith("box: open (not swept)")
    assert json.loads((tmp_path / "open" / "calibration.json").read_text())["box"] is None
    # a sweep that saw no hand leaves the box as it was
    r.io.box = dict(BOX)
    sweep(r, lambda j: ())
    assert r.io.box == BOX and "box left as it was" in r.io.cal_note

    # the box is not applied during a sweep
    tight = {"x": (-50.0, 50.0), "y": (150.0, 250.0), "z": (-50.0, 50.0)}
    r = boxed(tmp_path / "tight", tight)
    run(r, 1, wide(19))
    assert not r.io.present["right"]                  # x 200: well outside the tight box
    r.io.start_calibration(1.0)
    j = 0
    while r.io._cal is not None:
        run(r, 1, wide(j))
        if r.io._cal is not None:
            assert r.io.present["right"] and r.io.outside["right"] is None, j
        j += 1
    for c in "xyz":
        assert r.io.box[c][0] < tight[c][0] and r.io.box[c][1] > tight[c][1]
    run(r, 1, wide(19))
    assert r.io.present["right"]


def test_an_open_coordinate_bounds_nothing(tmp_path):
    (tmp_path / "calibration.json").write_text(json.dumps({
        "schema": "hyperspace.hands/3", "axes": {},
        "box": {"x": [-200, 200], "y": None, "z": [-150, 150]}}))
    r = rig(tmp_path)
    assert r.io.box == {"x": (-200.0, 200.0), "y": None, "z": (-150.0, 150.0)}
    for y in (-50.0, 5.0, 900.0, 5000.0):
        run(r, 1, hand(pos=(0.0, y, 0.0)))
        assert r.io.present["right"], y
    run(r, 1, hand(pos=(0.0, 900.0, 200.0)))         # the bounded ones still bound
    assert not r.io.present["right"] and r.io.outside["right"]["z"] == 200.0
