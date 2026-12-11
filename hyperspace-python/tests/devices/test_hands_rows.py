"""Hand rows: released when the hand leaves, caught on its return, gated by
pinches, addressed by name — fake hands, no SDK."""

import itertools
import math

import numpy as np
import pytest
from support.hands import _frame, hand, make_app, rig, run

from devices._8 import ax, boxed, fresh_app, tilt
from hyperspace.hands import signal as hs
from hyperspace.routing import Binding, Bindings, Router

ROLL45 = (-math.sin(math.radians(45)), -math.cos(math.radians(45)), 0.0)   # right palm


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


def _roll(r, app, normal=ROLL45, **kw):
    run(r, 2, hand(pos=(0.0, 200.0, 0.0), normal=normal, **kw), router=app.router)
    _frame(app)


def test_a_hand_that_leaves_releases_its_rows_and_the_base_returns(app, tmp_path):
    # past a box face, still tracked: a position row and a push row both call
    # nothing and apply() writes the bases back
    r = boxed()
    ky, kx = ax(r, "right.y"), ax(r, "right.x")
    app.table.add(Binding(f"hand:{ky}", "instances.1.amplitude", "position"))
    app.table.add(Binding(f"hand:{kx}", "shape.1.speed", "push", 0.5))
    p, q = app.reg["instances.1.amplitude"], app.reg["shape.1.speed"]
    bases = p.norm, q.norm
    run(r, 1, hand(pos=(180.0, 300.0, 0.0)), router=app.router)
    _frame(app)
    assert p.modulated and p.eff_norm == pytest.approx(0.8, abs=1e-4)
    assert q.modulated and q.eff_norm != pytest.approx(bases[1])
    calls = []
    for prm in (p, q):
        real = prm.modulate
        prm.modulate = lambda off, real=real: (calls.append(off), real(off))
    run(r, 1, hand(pos=(260.0, 300.0, 0.0)), router=app.router)    # out through the x face
    assert r.src.on and r.io.outside["right"] is not None
    assert math.isnan(app.router.feeds["hand"][ky]) and math.isnan(app.router.feeds["hand"][kx])
    _frame(app)
    assert calls == [] and not p.modulated and not q.modulated
    assert (p.eff_norm, q.eff_norm) == pytest.approx(bases)
    assert (p.norm, q.norm) == pytest.approx(bases)

    # the tracker still on, the hand gone: the DAW spring runs, the row releases
    app = fresh_app(tmp_path, "gone")
    r = rig()
    k = ax(r, "right.y")
    a = r.s.axes[k]
    a.rest, a.rest_value, a.return_s, a.bounce = "return", 0.0, 0.3, 0.0
    app.table.add(Binding(f"hand:{k}", "instances.1.amplitude", "position"))
    p = app.reg["instances.1.amplitude"]
    base = p.norm
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    _frame(app)
    assert p.modulated and p.eff_norm == pytest.approx(0.8, abs=1e-4)
    calls = []
    p_mod = p.modulate
    p.modulate = lambda off: (calls.append(off), p_mod(off))
    run(r, 1, router=app.router)                    # gone, tracker still on
    assert r.src.on and math.isnan(app.router.feeds["hand"][k])
    _frame(app)
    assert calls == [] and not p.modulated
    assert p.eff_norm == pytest.approx(base) and p.norm == pytest.approx(base)
    # the DAW path still springs home from where the hand was
    st = r.io.state[k]
    assert 0.0 < st.y < 0.8
    run(r, 30, router=app.router)
    _frame(app)
    assert st.y == pytest.approx(0.0, abs=0.01) and st.q == 0
    assert calls == [] and p.eff_norm == pytest.approx(base)

    # the tracker going dark feeds none and releases every row
    app = fresh_app(tmp_path, "dark")
    r = rig()
    k = ax(r, "right.y")
    app.table.add(Binding(f"hand:{k}", "instances.1.amplitude", "position"))
    p = app.reg["instances.1.amplitude"]
    base = p.norm
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    _frame(app)
    assert p.modulated
    r.src.on = False                                 # the camera goes
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    assert app.router.feeds.get("hand") is None
    _frame(app)
    assert not p.modulated and p.eff_norm == pytest.approx(base)

    # a departing hand sends note-offs and zeroes its pinch lanes
    r = rig()
    msgs = run(r, 2, hand(tips=(10.0, 10.0, 60.0, 60.0), palm_w=100.0))
    on = sorted(m.note for m in msgs if m.type == "note_on")
    assert on == [104, 105, 121]          # index, middle, and the presence note
    off = [m for m in run(r, 2) if m.type == "note_off"]   # no hands at all
    assert sorted(m.note for m in off) == [104, 105, 121]  # index, middle, presence
    assert r.io.lanes()[14:22] == [0.0] * 8


def test_a_returning_hand_is_caught_and_glided_not_jumped(app, tmp_path):
    # out through a box face and back: the Follower catches the hand as it
    # catches one the tracker lost, live on the first frame back, gliding
    r = boxed()
    r.s.catch_s = 0.2
    k = ax(r, "right.y")
    a = r.s.axes[k]
    a.rest, a.rest_value, a.return_s = "return", 0.0, 0.1
    app.table.add(Binding(f"hand:{k}", "instances.1.amplitude", "position"))
    p = app.reg["instances.1.amplitude"]
    base = p.norm
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    run(r, 20, hand(pos=(300.0, 300.0, 0.0)), router=app.router)   # tracked, outside: home at 0
    _frame(app)
    st = r.io.state[k]
    assert st.y == pytest.approx(0.0, abs=0.01) and not st.follow.live
    assert not p.modulated and p.eff_norm == pytest.approx(base)
    run(r, 1, hand(pos=(150.0, 300.0, 0.0)), router=app.router)    # back inside
    _frame(app)
    assert st.follow.mode == st.follow.CATCH and st.follow.live and 0.0 < st.y < 0.8
    assert app.router.feeds["hand"][k] == pytest.approx(st.y) and p.modulated
    assert p.eff_norm == pytest.approx(st.y, abs=1e-4)
    ys = [st.y]
    for _ in range(20):
        run(r, 1, hand(pos=(150.0, 300.0, 0.0)), router=app.router)
        ys.append(st.y)
    _frame(app)
    assert ys == sorted(ys) and max(b - a for a, b in itertools.pairwise(ys)) < 0.2
    assert st.follow.mode == st.follow.FOLLOW and p.eff_norm == pytest.approx(0.8, abs=1e-3)

    # away (the spring is DAW-only), then back: the catch is live and glides
    # the param from where the spring left it onto the hand
    app = fresh_app(tmp_path, "away")
    r = rig()
    r.s.catch_s = 0.2
    k = ax(r, "right.y")
    a = r.s.axes[k]
    a.rest, a.rest_value, a.return_s = "return", 0.0, 0.1
    app.table.add(Binding(f"hand:{k}", "instances.1.amplitude", "position"))
    p = app.reg["instances.1.amplitude"]
    base = p.norm
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    run(r, 20, router=app.router)                   # away: home at 0
    _frame(app)
    st = r.io.state[k]
    assert st.y == pytest.approx(0.0, abs=0.01) and not p.modulated
    assert p.eff_norm == pytest.approx(base)
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)   # back, far away
    _frame(app)
    # the row takes the param back at once and glides it onto the hand, so a
    # one-frame tracking dropout costs one frame
    assert 0.0 < st.y < 0.8 and st.follow.mode == st.follow.CATCH and st.follow.live
    assert app.router.feeds["hand"][k] == pytest.approx(st.y) and p.modulated
    assert p.eff_norm == pytest.approx(st.y, abs=1e-4)
    run(r, 20, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    _frame(app)
    assert st.follow.mode == st.follow.FOLLOW and p.eff_norm == pytest.approx(0.8, abs=1e-3)

    # the follower alone
    dt = 1 / 60
    f = hs.Follower()
    kw = {"attack": 0, "decay": 0, "catch_s": 0.2, "rest": "hold", "rest_value": 0.5,
          "return_s": 0.5, "bounce": 0}
    assert f.step(dt, 0.2, **kw) == 0.2                 # first sight: where the hand is
    f.step(dt, None, **kw)                               # gone: hold
    assert f.y == 0.2
    y = f.step(dt, 0.9, **kw)                            # back, far away
    assert 0.2 < y < 0.5
    for _ in range(20):
        y = f.step(dt, 0.9, **kw)
    assert y == pytest.approx(0.9, abs=0.01) and f.mode == f.FOLLOW


def test_hold_keeps_the_daw_value_but_a_row_still_returns_to_its_base(app):
    r = rig()
    k = ax(r, "right.pitch")
    a = r.s.axes[k]
    a.rest, a.rest_value, a.return_s, a.bounce = "return", 0.5, 0.3, 0.0
    run(r, 1, hand(direction=tilt(0.9)))             # pitched well up
    y0 = r.io.state[k].y
    msgs = run(r, 3)                                  # hand gone
    assert ("note_off", 121) in [(m.type, getattr(m, "note", None)) for m in msgs]
    assert 0.5 < r.io.state[k].y < y0                 # on its way home, not jumped
    run(r, 30)
    assert r.io.state[k].y == pytest.approx(0.5, abs=0.01)
    assert r.io.state[k].q == 64                      # and the DAW heard it land
    held = r.io.state[ax(r, "right.y")]
    assert held.y == pytest.approx((200 - 100) / 250)  # a hold axis didn't move

    # `rest = hold` keeps the last value on the DAW port; the routing row
    # still lets go, so the param returns to its base
    r = rig()                                        # every axis rests on hold
    k = ax(r, "right.y")
    app.table.add(Binding(f"hand:{k}", "instances.1.amplitude", "position"))
    p = app.reg["instances.1.amplitude"]
    base = p.norm
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    _frame(app)
    assert p.eff_norm == pytest.approx(0.8, abs=1e-4)
    st = r.io.state[k]
    q = st.q
    run(r, 5, router=app.router)
    _frame(app)
    assert st.y == pytest.approx(0.8, abs=1e-4) and st.q == q     # held for the DAW
    assert not st.follow.live and not p.modulated
    assert p.eff_norm == pytest.approx(base)


def test_a_panel_edit_moves_the_return_value_under_a_hand(app):
    """The panel (or a knob) sets the base; the hand positions on top of
    it; the base is what shows when the hand leaves."""
    r = rig()
    app.table.add(Binding("hand:7", "instances.1.amplitude", "position"))   # right.y
    run(r, 1, hand(), router=app.router)
    _frame(app)
    p = app.reg["instances.1.amplitude"]
    assert p.eff_norm == pytest.approx(0.4, abs=1e-4)                # y 200 of 100–350
    p.set_norm(0.9)
    run(r, 3, hand(), router=app.router)
    _frame(app)
    assert p.norm == pytest.approx(0.9) and p.eff_norm == pytest.approx(0.4, abs=1e-4)
    run(r, 1, hand(pos=(0.0, 300.0, 0.0)), router=app.router)
    _frame(app)
    assert p.eff_norm == pytest.approx(0.8, abs=1e-4) and p.norm == pytest.approx(0.9)
    run(r, 1, router=app.router)                    # the hand leaves; the camera stays on
    _frame(app)
    assert r.src.on and not p.modulated and p.norm == pytest.approx(0.9)
    assert p.eff_norm == pytest.approx(0.9)


def test_hand_lanes_push_from_their_rest(app):
    r = rig()
    p = app.reg["instances.1.amplitude"]
    base = p.norm
    row = app.table.add(Binding("hand:6", "instances.1.amplitude", "push", 0.5))   # right.x
    run(r, 1, hand(pos=(220.0, 200.0, 0.0)), router=app.router)
    assert app.router.labels["hand"][6] == "R x"
    app.router.modulate()
    app.reg.apply()
    # x is centred: the axis rests at 0.5, so a hand at the far right pushes
    # half the depth; a row with a rest of its own pushes from there instead
    assert p.eff_norm == pytest.approx(min(base + 0.25, 1.0), abs=1e-9)
    row.rest = 0.0
    app.router.modulate()
    app.reg.apply()
    assert p.eff_norm == pytest.approx(min(base + 0.5, 1.0), abs=1e-9)


def test_a_pinch_gate_opens_only_on_its_own_pinch(app, tmp_path):
    # pinched hand-up-down positions the param, an open hand leaves it alone,
    # and letting go returns it to the base
    r = rig()
    gate = 14 + 4                                   # R index, after 12 axes + 2 presence
    app.table.add(Binding("hand:7", "instances.1.amplitude", "position",     # right.y
                          when=f"hand:{gate}"))
    p = app.reg["instances.1.amplitude"]
    p.set_norm(0.5)
    wide = {"tips": (60.0, 60.0, 60.0, 60.0), "palm_w": 100.0}
    shut = {"tips": (10.0, 60.0, 60.0, 60.0), "palm_w": 100.0}

    run(r, 2, hand(pos=(0.0, 300.0, 0.0), **wide), router=app.router)   # open, moving
    _frame(app)
    assert p.norm == pytest.approx(0.5) and not p.modulated

    run(r, 2, hand(pos=(0.0, 300.0, 0.0), **shut), router=app.router)   # pinched: it follows
    _frame(app)
    assert p.eff_norm == pytest.approx(0.8, abs=1e-4) and p.norm == pytest.approx(0.5)

    run(r, 2, hand(pos=(0.0, 200.0, 0.0), **shut), router=app.router)   # still pinched, moving
    _frame(app)
    assert p.eff_norm == pytest.approx(0.4, abs=1e-4)

    run(r, 2, hand(pos=(0.0, 350.0, 0.0), **wide), router=app.router)   # let go: back to the panel
    _frame(app)
    assert not p.modulated and p.norm == pytest.approx(0.5)

    # an ungated row is untouched by the switches
    app = fresh_app(tmp_path, "ungated")
    r = rig()
    app.table.add(Binding("hand:7", "instances.1.amplitude", "position"))
    run(r, 2, hand(pos=(0.0, 300.0, 0.0), tips=(60.0,) * 4, palm_w=100.0),
        router=app.router)
    _frame(app)
    assert app.reg["instances.1.amplitude"].eff_norm == pytest.approx(0.8, abs=1e-4)

    # a gate whose source is dark (no hands at all) holds the row shut
    app = fresh_app(tmp_path, "dark")
    r = rig()
    app.table.add(Binding("hand:7", "instances.1.amplitude", "position", when="hand:18"))
    p = app.reg["instances.1.amplitude"]
    p.set_norm(0.5)
    run(r, 2, router=app.router)                 # nothing in view
    _frame(app)
    assert p.norm == pytest.approx(0.5) and not p.modulated

    # a named gate opens on its pinch and on nothing else; a name the environment
    # lacks holds the row shut
    app = fresh_app(tmp_path, "named")
    r = rig()
    app.table.add(Binding("hand:right.y", "instances.1.amplitude", "position",
                          when="hand:right.pinch.index"))
    app.table.add(Binding("hand:right.roll", "shape.1.bright", "position",
                          when="hand:left.pinch.index"))                   # the other hand's
    app.table.add(Binding("hand:right.pitch", "shape.1.speed", "position",
                          when="hand:right.pinch.thumb"))                  # no such switch
    inst, bright, speed = (app.reg[k] for k in ("instances.1.amplitude", "shape.1.bright", "shape.1.speed"))
    inst.set_norm(0.5)
    run(r, 2, hand(pos=(0.0, 300.0, 0.0), **wide), router=app.router)
    _frame(app)
    assert not inst.modulated
    run(r, 2, hand(pos=(0.0, 300.0, 0.0), **shut), router=app.router)
    _frame(app)
    assert inst.eff_norm == pytest.approx(0.8, abs=1e-4) and inst.norm == pytest.approx(0.5)
    assert not bright.modulated and not speed.modulated
    row = app.table.owner("instances.1.amplitude")
    assert app.router.describe(row) == "R y positions while R ind"
    assert app.router.describe(app.table.owner("shape.1.speed")) == (
        "R pitch positions while hand:right.pinch.thumb")
    assert app.router.address("hand", r.io.gate_lane("right", "index")) == (
        "hand:right.pinch.index")


def test_a_named_hand_address_resolves_only_through_the_published_map(app, tmp_path):
    # one patch row, two environments: the default six dofs (right roll is lane 9) and
    # a trimmed, reordered list (right roll is lane 5); through the same
    # router, so a republished layout re-resolves the cached address
    app.table.add(Binding("hand:right.roll", "instances.1.amplitude", "position"))
    p = app.reg["instances.1.amplitude"]
    p.set_norm(0.2)
    seen = []
    for dofs in (["x", "y", "z", "roll", "pitch", "yaw"], ["yaw", "y", "roll"]):
        r = rig(dofs=dofs)
        _roll(r, app, normal=(0.0, -1.0, 0.0))                      # level: roll reads 0.5
        assert p.eff_norm == pytest.approx(0.5, abs=1e-4)
        _roll(r, app)                                               # right roll 45°
        k = r.io.axis("right.roll")
        seen.append(k)
        assert app.router.names["hand"]["right.roll"] == k
        assert app.router.lane("hand:right.roll") == ("hand", k)
        assert p.eff_norm == pytest.approx(0.75, abs=1e-3)          # (45 + 90) / 180
        assert p.norm == pytest.approx(0.2)                         # the base never moves
        run(r, 2, router=app.router)                                # the hand leaves
        _frame(app)
        assert not p.modulated and p.norm == pytest.approx(0.2)
    assert seen == [9, 5]                                           # two different lanes

    # an environment without roll: the row does nothing, not the lane where the default
    # layout's roll would sit
    app = fresh_app(tmp_path, "dormant")
    r = rig(dofs=["x", "y", "z"])
    app.table.add(Binding("hand:right.roll", "instances.1.amplitude", "position"))
    app.table.add(Binding("hand:right.nosuch", "shape.1.bright", "push", 0.5))
    inst, bright = app.reg["instances.1.amplitude"], app.reg["shape.1.bright"]
    _roll(r, app, tips=(10.0, 60.0, 60.0, 60.0), palm_w=100.0)
    assert "right.roll" not in app.router.names["hand"]
    assert app.router.lane("hand:right.roll") == ("hand", -1)
    assert len(r.io.lanes()) > 9                           # lane 9 exists: a switch here
    assert not inst.modulated and not bright.modulated
    # no hands adapter: a fed vector but no names, so named rows stay dormant
    router = Router(app.reg, Bindings([Binding("hand:left.y", "instances.1.amplitude", "position")]))
    router.feed("hand", np.full(22, 0.9))
    router.modulate()
    app.reg.apply()
    assert not inst.modulated
    assert router.lane("hand:left.y") == ("hand", -1) and router.rest_of("hand:left.y") == 0.0

    # `hand:<i>` is the lane at index i, with or without the adapter's map
    app = fresh_app(tmp_path, "numeric")
    r = rig()
    app.table.add(Binding("hand:9", "instances.1.amplitude", "position"))          # right.roll
    p = app.reg["instances.1.amplitude"]
    _roll(r, app)
    assert p.eff_norm == pytest.approx(0.75, abs=1e-3)
    assert app.router.describe(app.table.owner("instances.1.amplitude")) == "R roll positions"
    assert app.router.rest_of("hand:9") == app.router.rest_of("hand:right.roll") == 0.5
    router = Router(app.reg, Bindings([Binding("hand:1", "shape.1.bright", "position")]))
    router.feed("hand", np.full(22, 0.25))                                 # no names published
    router.modulate()
    app.reg.apply()
    assert app.reg["shape.1.bright"].eff_norm == pytest.approx(0.25)
