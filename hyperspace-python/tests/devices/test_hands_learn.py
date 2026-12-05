"""A hand Learn completes from that hand's axis moving LEARN_MOVE — fake
hands, no SDK."""

import math
from types import SimpleNamespace as NS

import pytest
from support.hands import _frame, hand, make_app, rig, run

from devices._8 import fresh_app, hand_learn, play, rising, rolled, rolling, tilt, wrong_hand_cases
from hyperspace import hands
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.learn import Learn
from hyperspace.library import Library
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.view import ViewState


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def test_a_hand_learn_lands_a_push_on_the_axis_that_moved(app, tmp_path):
    # the moved pitch, a centred axis, lands a push at the learn depth, not a
    # position route
    r = rig()
    run(r, 1, hand(), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude")
    for k in range(1, 8):                    # x jitters a little, pitch moves a lot
        run(r, 1, hand(pos=(2.0 * k, 200.0, 0.0), direction=tilt(0.12 * k)),
            learn=app.learn, router=app.router)
    assert app.learn.learning is None and app.learn.pending is None
    rows = [b for b in app.table.of("hand") if b.target == "instances.1.amplitude"]
    assert [(b.source, b.op, b.value, b.when) for b in rows] == [
        ("hand:right.pitch", "push", 0.25, None)]
    assert rows[0].rest is None                       # the axis's own rest, each frame
    assert rows[0].motion == DEFAULT_ROUTE_FEEL       # a new route is the smooth spring
    rows[0].motion = None                             # off here: the arithmetic is under test
    assert app.table.owner("instances.1.amplitude") is rows[0]
    assert app.learn.last == ("learned instances.1.amplitude ← hand right.pitch pushes +0.25 "
                              "(into the patch)")
    # the hand pushes about the base, in floats off its 100 detents, through
    # the Router like every route; the base is what the panel set
    run(r, 1, hand(direction=tilt(math.radians(13.0))), learn=app.learn, router=app.router)
    _frame(app)
    p = app.reg["instances.1.amplitude"]
    u = (13.0 + 60) / 120
    assert p.eff_norm == pytest.approx(0.25 + 0.25 * (u - 0.5), abs=1e-4)
    assert abs(p.eff_norm * p.steps - round(p.eff_norm * p.steps)) > 1e-3
    assert p.norm == pytest.approx(0.25) and p.modulated
    run(r, 1, hand(), learn=app.learn, router=app.router)      # level: the base shows
    _frame(app)
    assert p.eff_norm == pytest.approx(0.25, abs=1e-4)
    # into the loaded preset: the table has it, bindings.json does not
    on_disk = Bindings.load(app.table.path)
    assert on_disk.owner("instances.1.amplitude") is None

    # written by name, so the row is the same whatever lane the axis sits on
    app = fresh_app(tmp_path, "named")
    r = rig(dofs=["yaw", "pitch"])                  # right pitch is lane 3 here, not 10
    shut = {"tips": (10.0, 60.0, 60.0, 60.0), "palm_w": 100.0}
    run(r, 1, hand(**shut), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude")
    for k in range(1, 8):
        run(r, 1, hand(direction=tilt(0.12 * k), **shut), learn=app.learn, router=app.router)
    b = app.table.owner("instances.1.amplitude")
    assert (b.source, b.when) == ("hand:right.pitch", "hand:right.pinch.index")
    assert app.router.lane(b.source) == ("hand", r.io.axis("right.pitch")) == ("hand", 3)
    assert app.router.describe(b) == "R pitch pushes +0.25 while R ind"   # a push

    # with no MidiIO anywhere, the row still lands
    chain = Analyzer(Analyser())
    reg = build_registry(ViewState(), Control(chain), NS(chain=chain),
                         Library(tmp_path / "bare").install)
    declare_nodes(reg, "instances", ["instances.1"])     # the shape's copies' node
    table = Bindings.load(tmp_path / "bare" / "bindings.json")
    learn, router = Learn(reg, table), Router(reg, table)
    r = rig()
    run(r, 1, hand(), learn=learn, router=router)
    learn.arm("instances.1.amplitude")
    for k in range(1, 8):
        run(r, 1, hand(pos=(2.0 * k, 200.0, 0.0), direction=tilt(0.12 * k)),
            learn=learn, router=router)
    b = table.owner("instances.1.amplitude")
    assert (b.source, b.op, b.value) == ("hand:right.pitch", "push", 0.25)
    assert b.motion == DEFAULT_ROUTE_FEEL
    b.motion = None                                   # the push's arithmetic, not its travel
    assert learn.learning is None and "learned instances.1.amplitude" in learn.last
    assert Bindings.load(table.path).owner("instances.1.amplitude") is None
    run(r, 1, hand(direction=tilt(math.radians(13.0))), learn=learn, router=router)
    router.modulate()
    reg.apply()
    assert reg["instances.1.amplitude"].eff_norm == pytest.approx(
        0.25 + 0.25 * ((13.0 + 60) / 120 - 0.5), abs=1e-4)


def test_a_hand_learn_listens_to_one_hand_and_its_own_thumb(app, tmp_path):
    # a learn armed for one hand takes only its axes
    for n, (name, frames) in enumerate(wrong_hand_cases().items()):
        won = {}
        for want in (None, "hand:left", "hand:right"):
            wild, r = fresh_app(tmp_path, f"{n}{want}".replace(":", "_")), rig()
            run(r, 1, frames[0][0], learn=wild.learn, router=wild.router)
            wild.learn.arm("instances.1.amplitude", want)
            at = play(r, wild, frames)
            assert at is not None, (name, want)
            (row,) = wild.table.routes_to("instances.1.amplitude")
            won[want] = (row.source, at)
            assert wild.learn.want is None and f"learned instances.1.amplitude ← {row.describe()}" \
                in wild.learn.last
        assert won[None][0].startswith("hand:right."), (name, won)       # the wrong hand
        assert won["hand:left"][0] == "hand:left.roll", (name, won)
        assert won["hand:right"][0] == won[None][0], (name, won)
        assert won["hand:left"][1] > won[None][1]            # ...which got there first

    # learning while pinched gates the row on that pinch
    r = rig()
    shut = {"tips": (10.0, 60.0, 60.0, 60.0), "palm_w": 100.0}
    run(r, 1, hand(**shut), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude")
    for k in range(1, 8):
        run(r, 1, hand(pos=(2.0 * k, 200.0, 0.0), direction=tilt(0.12 * k), **shut),
            learn=app.learn, router=app.router)
    rows = [b for b in app.table.of("hand") if b.target == "instances.1.amplitude"]
    assert len(rows) == 1
    assert rows[0].when == "hand:right.pinch.index"

    # with an open hand the row is left ungated
    app = fresh_app(tmp_path, "open")
    r = rig()
    wide = {"tips": (60.0, 60.0, 60.0, 60.0), "palm_w": 100.0}
    run(r, 1, hand(**wide), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude")
    for k in range(1, 8):
        run(r, 1, hand(pos=(2.0 * k, 200.0, 0.0), direction=tilt(0.12 * k), **wide),
            learn=app.learn, router=app.router)
    rows = [b for b in app.table.of("hand") if b.target == "instances.1.amplitude"]
    assert len(rows) == 1 and rows[0].when is None

    # both hands pinching: the gate comes from the hand that moved
    app = fresh_app(tmp_path, "both")
    r = rig()
    both = lambda k=0: (hand("left", pos=(-110.0, 200.0, 0.0), **shut),
                        hand("right", pos=(2.0 * k, 200.0, 0.0),
                             direction=tilt(0.12 * k), **shut))
    run(r, 1, *both(), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude")
    for k in range(1, 8):
        run(r, 1, *both(k), learn=app.learn, router=app.router)
    rows = [b for b in app.table.of("hand") if b.target == "instances.1.amplitude"]
    assert rows[0].when == "hand:right.pinch.index"


def test_the_landed_row_carries_the_axiss_centredness_and_the_learn_depth(tmp_path):
    # roll, a centred axis, lands a push at 0.25
    app, r = fresh_app(tmp_path, "roll"), rig()
    b = hand_learn(r, app, "instances.1.amplitude", rolling)
    assert (b.source, b.op, b.value, b.rest) == ("hand:right.roll", "push", 0.25, None)

    # height on a one-sided param is still the fader
    app, r = fresh_app(tmp_path, "height"), rig()
    b = hand_learn(r, app, "instances.1.amplitude", rising)
    assert b == Binding("hand:right.y", "instances.1.amplitude", "position", 1.0,
                        motion=DEFAULT_ROUTE_FEEL)

    # a roll whose "Centred" was switched off is one-sided too
    app, r = fresh_app(tmp_path, "uncentred"), rig()
    hands.register(app.reg, r.s)
    app.reg["hands.right.roll.bipolar"].set(False)
    b = hand_learn(r, app, "instances.1.amplitude", rolling)
    assert (b.source, b.op, b.value) == ("hand:right.roll", "position", 1.0)

    # at 0.5 a push lands 0.5, a one-sided axis on a zero-centred range included
    app, r = fresh_app(tmp_path, "deeper"), rig()
    hands.register(app.reg, r.s)
    app.reg["hands.learn_depth"].set_value(0.5)
    b = hand_learn(r, app, "instances.1.amplitude", rolling)
    up = hand_learn(r, app, "shape.1.rate.XW", rising)
    assert (b.op, b.value) == ("push", 0.5)
    assert (up.source, up.op, up.value, up.rest) == ("hand:right.y", "push", 0.5, None)

    # changing the learn depth applies only to the next learn
    app, r = fresh_app(tmp_path, "next"), rig()
    hands.register(app.reg, r.s)
    first = hand_learn(r, app, "instances.1.amplitude", rolling)
    assert first.value == 0.25
    app.reg["hands.learn_depth"].set_value(0.6)
    run(r, 5, hand(), learn=app.learn, router=app.router)
    _frame(app)
    assert first.value == 0.25 and app.table.owner("instances.1.amplitude") is first
    second = hand_learn(r, app, "shape.1.speed", lambda k: hand(direction=tilt(0.12 * k)))
    assert (second.source, second.op, second.value) == ("hand:right.pitch", "push", 0.6)
    assert first.value == 0.25 and (first.op, first.source) == ("push", "hand:right.roll")


def test_nothing_but_the_armed_hand_learn_completes(app, tmp_path):
    # a held prompt learns nothing more; arming a new learn forgets the held one
    r = rig()
    t, m = app.table, app.learn
    old = t.add(Binding("hand:3", "instances.1.amplitude", "position"))
    run(r, 1, hand(), learn=m, router=app.router)
    m.arm("instances.1.amplitude")
    for k in range(1, 8):                                            # R pitch wins the learn
        run(r, 1, hand(pos=(2.0 * k, 200.0, 0.0), direction=tilt(0.12 * k)),
            learn=m, router=app.router)
    assert m.learning is None and m.pending is not None
    held = m.pending
    for k in range(8, 20):                                           # keeps moving: nothing
        run(r, 1, hand(pos=(2.0 * k, 200.0, 0.0), direction=tilt(0.12 * k)),
            learn=m, router=app.router)
    assert m.pending is held and t.owner("instances.1.amplitude") is old
    assert [b.target for b in t.of("hand")] == ["instances.1.amplitude"]
    m.arm("shape.1.speed")                                            # a new learn: forgotten
    assert m.pending is None and m.learning == "shape.1.speed"

    # the return spring never completes a learn: pulling the hand out moves
    # the DAW output a long way, but a learn measures the hand
    app = fresh_app(tmp_path, "spring")
    r = rig()
    k = r.io.axis("right.y")
    a = r.s.axes[k]
    a.rest, a.rest_value, a.return_s = "return", 0.0, 0.1
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude")
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), learn=app.learn, router=app.router)
    run(r, 30, learn=app.learn, router=app.router)     # gone; y springs 0.8 -> 0
    assert r.io.state[k].y == pytest.approx(0.0, abs=0.01)
    assert app.learn.learning == "instances.1.amplitude" and app.table.owner("instances.1.amplitude") is None

    # a re-arm starts a fresh baseline
    app = fresh_app(tmp_path, "rearm")
    r = rig()
    k = r.io.axis("right.y")
    lo, hi = r.io.state[k].lo, r.io.state[k].hi
    y = lambda u: (0.0, lo + u * (hi - lo), 0.0)
    run(r, 1, hand(pos=y(0.3)), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude", "hand:right")
    run(r, 2, hand(pos=y(0.3)), learn=app.learn, router=app.router)
    run(r, 1, hand(pos=y(0.5)), learn=app.learn, router=app.router)   # 0.2: not enough
    assert app.learn.learning == "instances.1.amplitude"
    app.learn.arm("shape.1.speed", "hand:right")
    run(r, 1, hand(pos=y(0.6)), learn=app.learn, router=app.router)   # the new baseline
    run(r, 1, hand(pos=y(0.6)), learn=app.learn, router=app.router)   # 0.1 since B: no
    assert app.learn.learning == "shape.1.speed" and not app.table.of("hand")
    app.learn.arm(None)                                      # cancelled and armed again, the
    app.learn.arm("shape.1.speed", "hand:right")                # same, between two polls: fresh
    run(r, 1, hand(pos=y(0.7)), learn=app.learn, router=app.router)   # its baseline
    assert app.learn.learning == "shape.1.speed" and not app.table.of("hand")
    run(r, 1, hand(pos=y(0.6)), learn=app.learn, router=app.router)
    app.learn.arm("shape.1.speed")                              # the same param, another want
    run(r, 1, hand(pos=y(0.8)), learn=app.learn, router=app.router)   # its baseline
    assert app.learn.learning == "shape.1.speed" and not app.table.of("hand")
    run(r, 1, hand(pos=y(0.5)), learn=app.learn, router=app.router)   # 0.3 from it: learned
    assert app.learn.learning is None
    assert [b.source for b in app.table.routes_to("shape.1.speed")] == ["hand:right.y"]

    # hands sweeping every axis never complete a desk learn
    app = fresh_app(tmp_path, "desk")
    r = rig()
    run(r, 1, hand(), learn=app.learn, router=app.router)
    app.learn.arm("instances.1.amplitude", "desk")
    for k in range(40):
        s = math.sin(k / 6.0)
        for side in ("left", "right"):
            run(r, 1, hand(side, pos=(200.0 * s, 250.0 + 150.0 * s, 150.0 * s),
                           normal=rolled(50.0 * s), direction=tilt(0.8 * s), grab=abs(s)),
                learn=app.learn, router=app.router)
    assert app.learn.learning == "instances.1.amplitude" and app.learn.want == "desk"
    assert app.learn.pending is None and not app.table.of("hand")
    assert r.io._learn_base is None

