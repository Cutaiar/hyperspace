"""The dance lanes and the two grabs: the shaping, the geometry, the layout
after the older lanes, the loadable patch that routes every dance source,
and the grab switch with the rows it gates."""

import math
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from conftest import boot_home
from fake_hands import hand

from hyperspace import hands
from hyperspace.hands import (
    Gate,
    HandSettings,
    HandsIO,
    curls,
    features,
    fist,
    skeleton,
    spread,
)
from hyperspace.hands import core as hc
from hyperspace.hands import signal as hs
from hyperspace.hands import tape as T

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
FIXTURE = FIXTURES / "dance-sources" / "dance-sources.json"
GRAB_FIXTURE = FIXTURES / "grab-follow" / "grab-follow.json"
FPS = 90.0

# the twenty-two lanes every environment had first, in their places
OLD = ([f"{s}.{a}" for s in hands.SIDES for a in hands.DEFAULTS["dofs"]]
       + ["left.present", "right.present"]
       + [f"{s}.pinch.{f}" for s in hands.SIDES for f in hands.PINCHES])
NEW = [f"{s}.{k}" for s in hands.SIDES for k in
       (*(f"curl.{d}" for d in hc.DIGITS), "spread", "energy", "flick")]


class Router:
    def __init__(self):
        self.labels, self.names, self.gates, self.rests, self.fed = {}, {}, {}, {}, {}

    def feed(self, scheme, values):
        self.fed[scheme] = values


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


# ------------------------------------------------- the dance tape and the scratch library

def _frames():
    """Two hands on a tape, frame by frame at 90 fps (k = frame):

      0-29   both open and still, 160 mm apart, level; the right fanned (spread 2)
      30-39  the right hand away
      40-79  the right back as a fist, rolling up to 40 degrees; the left fans
             its fingers out over 40-59 and rises 6 mm a frame
      80-81  the right hand flicks: 30 mm out and back
      82-94  both still, but for the left hand flicking 25 mm down and up at 90
      95-99  the left hand away
      100-109 the left back as a fist, still
      110-   no hands

    A grip that changes in one frame would be a flick, so the fists come
    in from out of view (a returning hand measures no speed on its first
    frame)."""
    out = []
    for k in range(120):
        hs_ = []
        if k < 110:
            ly = 200.0 + 6.0 * (min(max(k, 40), 80) - 40) - (25.0 if k == 90 else 0.0)
            sp = 1.0 + 0.1 * (min(max(k, 40), 60) - 40)
            if not 95 <= k < 100:
                grip = "fist" if k >= 100 else "open"
                hs_.append(hand("left", grip, (-80.0, ly, 0.0), spread=sp))
            if k < 30:
                hs_.append(hand("right", "open", (80.0, 200.0, 0.0), spread=2.0))
            elif k >= 40:
                rx = 110.0 if k == 80 else 80.0
                roll = min(40.0, 2.0 * (k - 40))
                hs_.append(hand("right", "fist", (rx, 200.0, 0.0), roll=roll))
        out.append({"t": k / FPS, "hands": {
            h.type.name.lower(): {"features": features(h), "confidence": 1.0,
                                  "skeleton": skeleton(h)} for h in hs_}})
    return out


@pytest.fixture(scope="module")
def tape_path(tmp_path_factory):
    """The tape through the tape machinery: saved, then loaded by the source."""
    path = tmp_path_factory.mktemp("tape") / "dance.json"
    T.save({"schema": T.TAPE_SCHEMA, "mode": "desktop", "frames": _frames()}, path)
    return path


def _rig(path=None):
    clock = Clock()
    src = T.TapeSource(T.load(path) if path else
                       {"schema": T.TAPE_SCHEMA, "mode": "desktop", "frames": _frames()},
                       clock, loop=False)
    io = HandsIO(HandSettings.from_config({}), {"out": ""}, source=src,
                 out=NS(send=lambda m: None), clock=clock)
    return NS(io=io, clock=clock, k=-1)


def _play(r, upto, router=None, after=None):
    """Render frames on the tape's own clock, one tracking frame each,
    up to and including frame `upto`; `after` runs after each."""
    while r.k < upto:
        r.k += 1
        r.clock.t = r.k / FPS + 1e-3       # past the saved (1e-4-rounded) frame time
        r.io.poll(1 / FPS, None, router)
        if after is not None:
            after(r.k)


ROUTES = {                    # the fixture's rows: source -> the param it positions
    "hand:left.curl.thumb": "shape.1.rate.XY", "hand:left.curl.index": "shape.1.rate.XZ",
    "hand:left.curl.middle": "shape.1.rate.YZ", "hand:left.curl.ring": "shape.1.rate.XW",
    "hand:left.curl.pinky": "shape.1.rate.YW", "hand:right.curl.thumb": "shape.1.rate.ZW",
    "hand:right.curl.index": "pattern.1.mod.0", "hand:right.curl.middle": "pattern.1.mod.1",
    "hand:right.curl.ring": "pattern.1.mod.2", "hand:right.curl.pinky": "pattern.1.mod.3",
    "hand:left.spread": "pattern.1.mod.4", "hand:right.spread": "pattern.1.mod.5",
    "hand:left.energy": "shape.1.points_alpha", "hand:right.energy": "shape.1.speed",
    "hand:left.flick": "shape.1.bright", "hand:right.flick": "shape.1.lines_alpha",
    "hands:gap": "shape.1.scale", "hands:twist": "shape.1.orientation.y",
}


@pytest.fixture()
def show(tmp_path, tape_path):
    """The fixture loadable patch in a scratch library (never the owner's), loaded
    the way a pad or the strip loads a loadable patch, the hands on the tape."""
    home = tmp_path / "home"
    (home / "loadable").mkdir(parents=True)
    shutil.copyfile(FIXTURE, home / "loadable" / FIXTURE.name)
    app = boot_home(home)
    assert app.loaded_patch.load(FIXTURE.stem) == []
    assert app.loaded_patch.notes == [] and app.router.table.dropped == []
    return NS(app=app, r=_rig(tape_path))


# ---------------------------------------------------------------- the dance

def test_the_older_lanes_keep_their_places_and_the_new_ones_follow(tape_path):
    """`hand:<i>` from an older loadable patch still reads the lane it did: the
    twenty-two come first, unchanged, then each hand's eight dance lanes, the
    grabs, and the six room lanes last."""
    names = hands.default_addresses()
    assert names[:22] == OLD and names[22:38] == NEW
    lay = hands.Layout(HandSettings.from_config({}).axes)
    assert lay.n == 46 == len(lay.names) and lay.addresses == names
    assert lay.names[22:30] == ["L curl thu", "L curl ind", "L curl mid", "L curl rin",
                                "L curl pin", "L spread", "L energy", "L flick"]
    assert all(lay.dance[(s, k)] == names.index(f"{s}.{k}")
               for s in hands.SIDES for k in hands.DANCE)
    assert lay.pair_addresses == hands.pair_addresses() == ["gap", "twist"]
    assert lay.pair_index == {"gap": 0, "twist": 1} and lay.pair_names == ["gap", "twist"]

    # the axes, presence and switches of a frame, in the places and with the values
    # they always had
    r = _rig(tape_path)
    _play(r, 50)
    lanes, lay = r.io.lanes(), r.io.layout
    assert lanes[:12] == [st.y for st in r.io.state]       # both hands in: every axis live
    assert (lay.presence["left"], lay.presence["right"]) == (12, 13)
    assert lanes[12:14] == [1.0, 1.0]
    assert [lay.gate[(s, f)] for s in hands.SIDES for f in hands.PINCHES] == list(range(14, 22))
    assert lanes[14:22] == [1.0 if r.io.gates[s][f].on else 0.0
                            for s in hands.SIDES for f in hands.PINCHES]

    # the first forty names keep their order, the room lanes come last
    assert names[:40] == [
        *(f"{s}.{a}" for s in hands.SIDES for a in hands.DEFAULTS["dofs"]),
        *(f"{s}.present" for s in hands.SIDES),
        *(f"{s}.pinch.{f}" for s in hands.SIDES for f in hands.PINCHES),
        *(f"{s}.{k}" for s in hands.SIDES for k in hands.DANCE),
        *(f"{s}.grab" for s in hands.SIDES)]
    assert names[40:] == [f"{s}.room.{k}" for s in hands.SIDES for k in hands.ROOM]
    assert lay.n == 46 == len(lay.names) and lay.names[40] == "L room roll"


def test_curl_spread_gap_and_twist_read_the_hand():
    for side in hands.SIDES:
        assert curls(skeleton(hand(side, "open"))) == {d: 0.0 for d in hc.DIGITS}
        assert curls(skeleton(hand(side, "fist"))) == {d: 1.0 for d in hc.DIGITS}
        assert curls({"digits": []}) == {} and curls(None) == {}

        assert spread(skeleton(hand(side))) == 0.0                     # fingers together
        half = spread(skeleton(hand(side, spread=2.0)))
        assert 0.3 < half < 0.6
        assert spread(skeleton(hand(side, spread=3.0))) == 1.0
        assert spread(skeleton(hand(side, "fist", spread=3.0))) == 0.0
        assert spread({"digits": []}) is None

    a = features(hand("left", at=(-80.0, 200.0, 0.0)))
    b = features(hand("right", at=(80.0, 200.0, 0.0)))
    assert hc.gap(a, b) == pytest.approx((160 - 60) / 540)
    assert hc.gap(a, {"x": 1.0}) is None

    left, right = features(hand("left")), features(hand("right"))
    assert hc.twist(left, right) == 0.5
    # a clap: both thumbs up, palms facing: still mirror images
    assert hc.twist(features(hand("left", roll=90)), features(hand("right", roll=90))) == 0.5
    # a wheel turned clockwise as the performer sees it: the right thumb
    # rises, the left thumb drops, 45 degrees each, 90 apart: the top of the range
    wheel = hc.twist(features(hand("left", roll=-45)), features(hand("right", roll=45)))
    assert wheel == pytest.approx(1.0)
    assert hc.twist(features(hand("left", roll=20)), features(hand("right", roll=-20))) == \
        pytest.approx(0.5 - 40 / 180)
    assert hc.twist({"roll": 0.0}, {}) is None

    # no skeleton (a palm-only tracker): the curls and the spread read NaN, no
    # reading and not a fake 0, while energy and flick watch the palm and the
    # pair still reads
    clock = Clock()

    class Palms:
        status, on = "fake", True
        seq = 0

        def latest(self):
            self.seq += 1
            x = 3.0 * self.seq
            return self.seq, clock(), {
                "left": ({**features(hand("left", at=(-80.0 + x, 200.0, 0.0)))}, 1.0),
                "right": ({**features(hand("right", at=(80.0, 200.0, 0.0)))}, 1.0)}

    io = HandsIO(HandSettings.from_config({}), {"out": ""}, source=Palms(),
                 out=NS(send=lambda m: None), clock=clock)
    for k in range(20):
        clock.t = k / FPS
        io.poll(1 / FPS)
    lanes, lay = io.lanes(), io.layout
    assert all(math.isnan(lanes[lay.dance[("left", f"curl.{d}")]]) for d in hc.DIGITS)
    assert math.isnan(lanes[lay.dance[("left", "spread")]])
    assert lanes[lay.dance[("left", "energy")]] == pytest.approx((270 - 60) / 940, abs=0.01)
    assert lanes[lay.dance[("right", "energy")]] == pytest.approx(0.0)
    assert lanes[lay.dance[("left", "flick")]] == 0.0
    assert not any(math.isnan(v) for v in io.pair_lanes())


def test_energy_and_flicks_rise_and_fall():
    sm = hs.Smooth()
    assert sm.step(0.01, 0.8, 0.05, 0.05) == 0.8          # first sight: no glide in
    y = sm.step(0.05, 0.0, 0.05, 0.05)
    assert y == pytest.approx(0.8 * math.exp(-1.0))       # one time constant down
    assert sm.step(0.01, None, 0.05, 0.05) is None        # the hand left
    assert sm.step(0.01, 0.3, 0.05, 0.05) == 0.3          # and comes back afresh

    fl = hs.Flick()
    kw = {"on": 1500.0, "off": 700.0, "full": 3000.0, "decay_s": 0.15, "ceiling": 10000.0}
    assert fl.step(0.01, 1400.0, **kw) == 0.0             # under the threshold
    assert fl.step(0.01, 2400.0, **kw) == pytest.approx(0.8)
    assert fl.step(0.01, 2700.0, **kw) == pytest.approx(0.9)   # the same move, faster
    peak = fl.y
    assert fl.step(0.15, None, **kw) == pytest.approx(peak * math.exp(-1.0))  # tau = 0.15 s
    # still above `off`: the same hit, nothing new fires however fast
    y = fl.step(0.01, 1000.0, **kw)
    assert y < peak and fl.hit
    fl.step(0.01, 500.0, **kw)                            # under `off`: re-armed
    assert not fl.hit
    assert fl.step(0.01, 1600.0, **kw) == pytest.approx(1600 / 3000)  # a second hit
    fl.reset()
    assert (fl.y, fl.hit) == (0.0, False)
    assert hs.Flick().step(0.01, 50000.0, **kw) == 0.0    # a tracking jump, not a hand

    # a fresh frame too far after the last (`SPEED_GAP_S`) measures no speed:
    # the energy decays rather than holding the last move's level
    d = hc.Dance()
    at = lambda x: features(hand("right", at=(x, 200.0, 0.0)))
    d.step(1 / FPS, 0.0, True, at(0.0), None)
    d.step(1 / FPS, 1 / FPS, True, at(10.0), None)          # 900 mm/s
    high = d.energy.y
    assert high > 0.0
    t = 1 / FPS + 2 * hc.SPEED_GAP_S                        # a gap: no speed measured
    d.step(1 / FPS, t, True, at(10.0), None)
    assert d.energy.y < high


def test_the_hands_scheme_is_published_and_every_dance_source_moves_its_param(show):
    # the hands scheme is published like the hand one
    r0 = _rig()
    router0 = Router()
    _play(r0, 1, router0)
    lay = r0.io.layout
    assert router0.labels["hands"] is lay.pair_names and router0.names["hands"] is lay.pair_index
    assert router0.gates["hands"] == []                   # no switches among them
    assert router0.rests["hands"] == [0.0, 0.5]           # gap closed, twist level
    assert router0.rests["hand"][22:38] == [0.0] * 16     # the dance lanes rest at 0
    assert len(router0.fed["hand"]) == 46 and len(router0.fed["hands"]) == 2
    # a source that is not live: both schemes let go
    r0.io.source = NS(on=False, status="lost", latest=lambda: (0, 0.0, {}))
    _play(r0, 2, router0)
    assert router0.fed["hand"] is None and router0.fed["hands"] is None

    # each row is a `position` at depth 1: the param's effective value is the
    # source's reading. Every one moves, the bases never do, and when the hands
    # leave every row lets go.
    app, r = show.app, show.r
    reg, router = app.reg, app.router
    assert len(router.table.routes()) == len(ROUTES)
    assert all(router.table.owner(t).source == s for s, t in ROUTES.items())
    base = {t: reg[t].norm for t in ROUTES.values()}
    seen: dict[str, list[float | None]] = {s: [] for s in ROUTES}

    def frame(k):
        router.modulate(dt=1 / FPS)
        reg.apply()
        for s, t in ROUTES.items():
            p = reg[t]
            seen[s].append(p.eff_norm if p.modulated else None)

    _play(r, 119, router, frame)
    eff = lambda s, k: seen[s][k]
    # 0-29: open, still, level, 160 mm apart; the right fanned
    for s in ROUTES:
        if s.startswith("hand:") and s != "hand:right.spread":
            assert eff(s, 29) == pytest.approx(0.0, abs=0.01), s
    assert eff("hand:right.spread", 29) == pytest.approx(spread(skeleton(
        hand("right", spread=2.0))), abs=1e-3)
    assert eff("hands:gap", 29) == pytest.approx((160 - 60) / 540, abs=1e-3)
    assert eff("hands:twist", 29) == pytest.approx(0.5, abs=1e-3)
    # 30-39: the right away, its rows and the pair's let go, the left's hold on
    for s in ROUTES:
        if s.startswith(("hand:right.", "hands:")):
            assert eff(s, 35) is None, s
        else:
            assert eff(s, 35) is not None, s
    # 79: the right a fist, rolled 40 degrees; the left fanned and rising
    for d in hc.DIGITS:
        assert eff(f"hand:right.curl.{d}", 79) == pytest.approx(1.0, abs=1e-3)
        assert eff(f"hand:left.curl.{d}", 79) < 0.2
    assert eff("hand:left.spread", 79) == pytest.approx(1.0, abs=0.01)    # still settling
    assert eff("hand:right.spread", 79) == pytest.approx(0.0, abs=1e-3)   # a fist
    # 540 mm/s, the energy still falling (decay 0.5 s) from the fan's faster tips
    assert eff("hand:left.energy", 79) == pytest.approx((540 - 60) / 940, abs=0.05)
    assert eff("hand:right.energy", 79) < 0.3
    assert eff("hand:left.flick", 79) == eff("hand:right.flick", 79) == 0.0
    assert eff("hands:twist", 79) == pytest.approx(0.5 + 40 / 180, abs=1e-3)
    # the gap grows ~5 mm a frame: its smoothing (tau 0.05 s) runs ~20 mm behind
    gap = (math.dist((-80.0, 200.0 + 6 * 39), (80.0, 200.0)) - 60) / 540
    assert eff("hands:gap", 79) == pytest.approx(gap, abs=0.05)
    assert eff("hands:gap", 79) > eff("hands:gap", 29) + 0.15
    # 80-81: the right flicks (2700 mm/s), a hit; then it decays at tau = 0.15 s
    hit = eff("hand:right.flick", 81)
    assert hit == pytest.approx(2700 / 3000, abs=0.02)
    later = eff("hand:right.flick", 81 + 27)                       # 0.3 s on
    assert later == pytest.approx(hit * math.exp(-0.3 / 0.15), rel=0.02)
    assert eff("hand:left.flick", 81) == 0.0
    # 81-89: the left still (its last step up was frame 80), its energy
    # falls at the decay, 0.5 s
    assert eff("hand:left.energy", 89) == pytest.approx(
        eff("hand:left.energy", 80) * math.exp(-9 / FPS / 0.5), rel=0.02)
    # 90-91: the left flicks (25 mm in a frame: 2250 mm/s), one hit, not two
    assert eff("hand:left.flick", 89) == 0.0
    assert eff("hand:left.flick", 91) == pytest.approx(2250 / 3000, abs=0.02)
    assert eff("hand:left.flick", 92) < eff("hand:left.flick", 91)
    # 100-109: the left back as a fist, and no flick for its return
    for d in hc.DIGITS:
        assert eff(f"hand:left.curl.{d}", 109) == pytest.approx(1.0, abs=1e-3)
    assert eff("hand:left.flick", 109) == 0.0 and eff("hand:left.energy", 109) == 0.0
    # every row moved its param at some point ...
    for s, ys in seen.items():
        vals = [y for y in ys if y is not None]
        assert max(vals) - min(vals) > 0.1, s
    # ... and none is left holding one once the hands are gone; no base moved
    for s, t in ROUTES.items():
        assert seen[s][-1] is None and not reg[t].modulated, s
        assert reg[t].norm == pytest.approx(base[t]), t


# ---------------------------------------------------------------- the grab

GRAB_ROUTES = {"hand:right.yaw": "shape.1.orientation.y", "hand:right.pitch": "shape.1.orientation.x",
               "hand:right.roll": "shape.1.phase.XY"}


def _grab_frames():
    """The right hand on a tape at 90 fps (k = frame); the left away:

      0-29    open, level
      30-59   open, rolling up to 30 degrees      the grab stays open
      60-64   most of the way closed (0.6)        under GRAB_CLOSE: still open
      65-99   a fist, rolling 30 -> 60 degrees    closes after the hold (k 70)
      100-109 loosened to 0.5                     between the thresholds: held
      110     open for one frame                  the debounce: held
      111-114 a fist again
      115-129 open, rolling back to 0 degrees     lets go after the hold (k 120)
      130-139 a fist                              closes again (k 135)
      140-    no hands                            drops at once
    """
    out = []
    for k in range(150):
        hs_ = []
        if k < 140:
            roll = (0.0 if k < 30 else min(30.0, k - 30) if k < 65
                    else 30.0 + min(30.0, k - 65) if k < 115 else max(0.0, 60.0 - 4 * (k - 115)))
            close = (0.0 if k < 60 else 0.6 if k < 65 else 1.0 if k < 100
                     else 0.5 if k < 110 else 0.0 if k == 110 else 1.0 if k < 115
                     else 0.0 if k < 130 else 1.0)
            hs_.append(hand("right", "fist" if close == 1.0 else "open", (80.0, 200.0, 0.0),
                            roll=roll, close=close))
        out.append({"t": k / FPS, "hands": {
            h.type.name.lower(): {"features": features(h), "confidence": 1.0,
                                  "skeleton": skeleton(h)} for h in hs_}})
    return out


@pytest.fixture(scope="module")
def grab_tape_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("tape") / "grab.json"
    T.save({"schema": T.TAPE_SCHEMA, "mode": "desktop", "frames": _grab_frames()}, path)
    return path


def _grab_rig(path, cfg=None):
    clock = Clock()
    src = T.TapeSource(T.load(path), clock, loop=False)
    io = HandsIO(HandSettings.from_config(cfg or {}), {"out": ""}, source=src,
                 out=NS(send=lambda m: None), clock=clock)
    return NS(io=io, clock=clock, k=-1)


def _grab_play(r, upto, router=None, after=None):
    while r.k < upto:
        r.k += 1
        r.clock.t = r.k / FPS + 1e-3
        r.io.poll(1 / FPS, None, router)
        if after is not None:
            after(r.k)


@pytest.fixture()
def grab_show(tmp_path, grab_tape_path):
    """The fixture loadable patch in a scratch library (never the owner's), loaded
    the way a pad or the strip loads a loadable patch, the hand on the tape."""
    home = tmp_path / "home"
    (home / "loadable").mkdir(parents=True)
    shutil.copyfile(GRAB_FIXTURE, home / "loadable" / GRAB_FIXTURE.name)
    app = boot_home(home)
    assert app.loaded_patch.load(GRAB_FIXTURE.stem) == []
    assert app.loaded_patch.notes == [] and app.router.table.dropped == []
    return NS(app=app, r=_grab_rig(grab_tape_path))


def _step(gate, level, t):
    return hc.step_grab(gate, {f: level for f in hc.GRAB_FINGERS}, t)


def test_the_grab_is_a_debounced_schmitt_trigger_on_the_fingers_curl(grab_tape_path):
    for side in hands.SIDES:
        assert fist(curls(skeleton(hand(side, "open")))) == 0.0
        assert fist(curls(skeleton(hand(side, "fist")))) == 1.0
        half = fist(curls(skeleton(hand(side, close=0.5))))
        assert 0.45 < half < 0.65                     # between the two thresholds
        c = curls(skeleton(hand(side, "fist")))
        assert fist({**c, "thumb": 0.0}) == 1.0       # thumb out: still a fist
        assert fist({**c, "pinky": 0.0}) == 0.75      # the four fingers' mean
        assert fist({}) is None and fist(None) is None
        assert fist({**c, "ring": math.nan}) is None

    # a palm-only source has no skeleton, no curls: the grab holds open, never guessed
    clock = Clock()

    class Palms:
        status, on, seq = "fake", True, 0

        def latest(self):
            self.seq += 1
            return self.seq, clock(), {"right": (features(hand("right", "fist")), 1.0)}

    io = HandsIO(HandSettings.from_config({}), {"out": ""}, source=Palms(),
                 out=NS(send=lambda m: None), clock=clock)
    for k in range(30):
        clock.t = k / FPS
        io.poll(1 / FPS)
    assert io.present["right"] and io.lanes()[io.layout.grab["right"]] == 0.0

    g, hold = Gate(), hc.GRAB_HOLD_S
    assert not _step(g, hc.GRAB_CLOSE - 0.01, 0.0)          # nearly a fist: open
    assert not _step(g, hc.GRAB_CLOSE + 0.01, 0.1)          # closes ... after the hold
    assert not _step(g, 1.0, 0.1 + hold / 2)
    assert _step(g, 1.0, 0.1 + hold)
    # in the gap between the two thresholds it stays closed: no chatter
    assert _step(g, (hc.GRAB_CLOSE + hc.GRAB_OPEN) / 2, 0.2)
    assert _step(g, hc.GRAB_OPEN, 0.3)
    # one frame open is not a release; a held one is
    assert _step(g, 0.0, 0.4) and _step(g, 1.0, 0.41) and _step(g, 1.0, 0.5)
    assert _step(g, 0.0, 0.6) and not _step(g, 0.0, 0.6 + hold)
    # no reading (no skeleton): the switch holds where it is
    assert not hc.step_grab(g, {}, 0.7) and not hc.step_grab(g, None, 0.8)
    assert hc.GRAB_OPEN < hc.GRAB_CLOSE

    r = _grab_rig(grab_tape_path)
    seen = []
    _grab_play(r, 149, after=lambda k: seen.append(
        (r.io.lanes()[r.io.layout.grab["right"]], r.io.lanes()[r.io.layout.grab["left"]])))
    right = [v for v, _ in seen]
    on = [k for k in range(1, len(right)) if right[k] == 1.0 and right[k - 1] == 0.0]
    off = [k for k in range(1, len(right)) if right[k] == 0.0 and right[k - 1] == 1.0]
    assert on == [70, 135]                # each after the debounce, nowhere else
    assert off == [120, 140]              # opened (after the hold); the hand left (at once)
    assert all(v == 0.0 for _, v in seen)     # the left hand never came
    # the grab is a switch, not a pinch: the pinches never moved
    assert r.io.lanes()[14:22] == [0.0] * 8


def test_a_grab_gated_row_follows_only_while_closed(grab_show):
    """Open, the rows are shut and the params sit on their bases; a fist
    and the camera and the XY plane follow the hand's pose, the plane
    turning with the roll; open it and they let go to their bases."""
    app, r = grab_show.app, grab_show.r
    reg, router = app.reg, app.router
    assert all(router.table.owner(t).source == s for s, t in GRAB_ROUTES.items())
    base = {t: reg[t].norm for t in GRAB_ROUTES.values()}
    seen: dict[str, list[float | None]] = {t: [] for t in GRAB_ROUTES.values()}

    def frame(k):
        router.modulate(dt=1 / FPS)
        reg.apply()
        for t in GRAB_ROUTES.values():
            p = reg[t]
            seen[t].append(p.eff_norm if p.modulated else None)

    _grab_play(r, 149, router, frame)
    roll = seen["shape.1.phase.XY"]
    # 0-69: open (and nearly closed): rolling the hand moves nothing
    for t in GRAB_ROUTES.values():
        assert all(v is None for v in seen[t][:70]), t
    # 70-119: closed: every row acts; the plane follows the roll up
    for t in GRAB_ROUTES.values():
        assert all(v is not None for v in seen[t][70:120]), t
    assert roll[99] > roll[71] + 0.05                   # rolled 30 -> 60 degrees while held
    # the hand level in yaw and pitch: the camera sits where the hand says
    assert seen["shape.1.orientation.y"][99] == pytest.approx(0.5, abs=0.02)
    assert seen["shape.1.orientation.x"][99] == pytest.approx(0.5, abs=0.02)
    # 120-134: opened: let go, whatever the hand does
    for t in GRAB_ROUTES.values():
        assert all(v is None for v in seen[t][120:135]), t
    # 135-139: closed again; 140-: the hand gone, let go
    assert all(v is not None for v in roll[135:140])
    for t in GRAB_ROUTES.values():
        assert seen[t][-1] is None and not reg[t].modulated, t
        assert reg[t].norm == pytest.approx(base[t]), t      # no base ever moved
