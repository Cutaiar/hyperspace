# ruff: noqa: F811 — the fixture `rig` is `_2`'s, taken as an argument
"""The one table of what a hand, stick, lane or LFO learn lands as
(`row_for`, `land_moved`)."""

import numpy as np
import pytest
from support.analyzer import engine, feed

from hyperspace import gamepad
from hyperspace import library as L
from hyperspace.control import Control
from hyperspace.learn import PUSH_DEPTH, Learn, centred_target, clutch_of, land_moved, row_for
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.params import Kind, build_registry, part_of
from hyperspace.routing import TURN_OP, Binding, Bindings, Router
from hyperspace.view import ViewState

from ._2 import learned, played, rig  # noqa: F401


def test_a_hand_learn_lands_a_position_route_in_the_patch_with_no_file_or_midi(rig, tmp_path):
    """A hand completing a learn: a `position` row at depth 1 through the
    table's referee, into the table and no file (the loaded
    loadable patch's) — no MidiIO exists here. On an owned target it is held
    in `pending`; a new learn forgets it."""
    lrn, t = rig.learn, rig.table
    lrn.arm("instances.1.amplitude")
    assert lrn.learning == "instances.1.amplitude"
    lrn.learn_source("hand:3", when="hand:14")
    assert lrn.learning is None and lrn.pending is None
    b = t.owner("instances.1.amplitude")
    assert (b.source, b.op, b.value, b.when) == ("hand:3", "position", 1.0, "hand:14")
    assert "learned instances.1.amplitude" in lrn.last and not lrn.refused
    assert not (tmp_path / "bindings.json").exists()
    lrn.arm("instances.1.amplitude")
    lrn.learn_source("hand:7")
    assert lrn.pending is not None and lrn.pending[1] is b and "replace?" in lrn.last
    assert t.owner("instances.1.amplitude") is b                       # untouched while it asks
    lrn.arm("no.such.param")
    assert lrn.pending is None                                 # a new learn forgets it
    lrn.learn_source("hand:7")                                 # unknown target: nothing
    assert lrn.learning is None and t.owner("no.such.param") is None
    lrn.learn_source("hand:7")                                 # nothing armed: nothing
    assert lrn.pending is None


def test_centred_target_is_a_declared_symmetric_linear_continuous_range(rig):
    """By declaration only — no taper, not log, lo == −hi; never the id."""
    reg = rig.reg
    yes = [f"shape.1.rate.{pl}" for pl in ("XY", "XZ", "YZ", "XW", "YW", "ZW")]
    yes += ["shape.1.orientation.y", "shape.1.orientation.x", "shape.1.position.x", "shape.1.position.y", "shape.1.frac_dive"]
    for pid in yes:
        assert centred_target(reg[pid]), pid
    for pid in ("shape.1.speed", "shape.1.bright", "shape.1.scale", "shape.1.lines_alpha",
                "shape.1.plane.XY", "shape.1.form", "shape.1.reset"):
        assert not centred_target(reg[pid]), pid
    from hyperspace.params import Param
    assert centred_target(Param("x.a", "a", Kind.CONTINUOUS, lo=-2.0, hi=2.0))
    assert not centred_target(Param("x.b", "b", Kind.CONTINUOUS, lo=-2.0, hi=3.0))
    assert not centred_target(Param("x.c", "c", Kind.CONTINUOUS, lo=0.0, hi=0.0))
    assert not centred_target(Param("x.d", "d", Kind.CONTINUOUS, lo=-2.0, hi=2.0, log=True))
    assert not centred_target(Param("x.e", "e", Kind.TOGGLE, lo=-1.0, hi=1.0))


def test_a_centred_axis_lands_a_push_about_the_base_at_the_learn_depth(rig):
    """The rule's first column: a centred axis (roll) on a continuous param
    lands a push at the depth the adapter names, with no rest of its own,
    so it is centred where the axis rests. A level hand leaves the base;
    the ends move it ±depth/2 of the throw. And the meta controller's complaint in
    its own numbers: on `shape.1.rate.XY` from 1× a level hand reads 1× (the
    position row read 0×: the plane stopped) and the ends are −15.64× and
    +17.64× (they were ±66.56×)."""
    reg = rig.reg
    b = learned(rig, "shape.1.speed", centred=True, depth=0.25)
    assert (b.op, b.value, b.rest, b.when, b.scale) == ("push", 0.25, None, None, None)
    assert b == Binding("hand:3", "shape.1.speed", "push", 0.25)
    p = reg["shape.1.speed"]
    base = p.norm
    played(rig, 0.5, 0.5)
    assert p.eff_norm == pytest.approx(base) and p.norm == pytest.approx(base)
    played(rig, 1.0, 0.5)
    assert p.eff_norm == pytest.approx(base + 0.125) and p.norm == pytest.approx(base)
    played(rig, 0.0, 0.5)
    assert p.eff_norm == pytest.approx(base - 0.125)
    # the rest is the axis's, read every frame: move it and the push follows
    played(rig, 0.3, 0.3)
    assert p.eff_norm == pytest.approx(base)
    # rotation, from the loadable patch's 1×
    rig.table.remove(b)
    rate = reg["shape.1.rate.XY"]
    rate.set(1.0)
    b = learned(rig, "shape.1.rate.XY", centred=True, depth=0.25)
    assert (b.op, b.value, b.rest) == ("push", 0.25, None)
    for u, want in ((0.5, 1.0), (1.0, 17.64), (0.0, -15.64), (0.6, 4.328)):
        played(rig, u, 0.5)
        assert rate.value == pytest.approx(want, abs=1e-3), u
        assert rate.base == pytest.approx(1.0)
    # the position row on the same readings, for comparison
    rig.table.remove(b)
    rig.table.add(Binding("hand:3", "shape.1.rate.XY", "position", 1.0))
    for u, want in ((0.5, 0.0), (1.0, 66.56), (0.0, -66.56)):
        played(rig, u, 0.5)
        assert rate.value == pytest.approx(want, abs=1e-3), u


def test_a_pad_pair_source_is_treated_as_centred(rig):
    b = row_for("pair:hat.N/hat.S", rig.reg["shape.1.speed"])
    assert b.op == "push" and b.motion == DEFAULT_ROUTE_FEEL


def test_a_one_sided_axis_on_a_one_sided_param_is_the_fader_at_one(rig):
    """Height on brightness: today's row, field for field — whatever depth
    the adapter named, and when it named nothing at all."""
    today = Binding("hand:7", "shape.1.bright", "position", 1.0, when="hand:14")
    b = learned(rig, "shape.1.bright", "hand:7", when="hand:14", centred=False, depth=0.25)
    assert b == today and b.rest is None
    rig.table.remove(b)
    assert learned(rig, "shape.1.bright", "hand:7", when="hand:14") == today
    p = rig.reg["shape.1.bright"]
    played(rig, 1.0, 0.0, lane=7)                # no gate lane fed: shut, the base shows
    assert not p.modulated
    rig.table.owner("shape.1.bright").when = None
    for u in (0.0, 0.4, 1.0):                    # the hand is the fader, end to end
        played(rig, u, 0.0, lane=7)
        assert p.eff_norm == pytest.approx(u)
    for pid in ("shape.1.speed", "instances.1.amplitude", "shape.1.scale", "shape.1.lines_alpha"):
        b = learned(rig, pid, "hand:2")          # neither keyword: today's row
        assert b == Binding("hand:2", pid, "position", 1.0), pid


def test_a_one_sided_axis_on_a_zero_centred_param_pushes_up_from_the_base(rig):
    """Height on a rate, an angle or a pan: a push from the axis's rest (the
    bottom), so a low hand adds nothing and a high one adds up to the
    depth — where the position row started at the bottom of the range
    (−66.56× on `shape.1.rate.XY`). With no keyword at all it is the same row
    at `PUSH_DEPTH`."""
    reg = rig.reg
    for pid in ("shape.1.rate.XY", "shape.1.orientation.y", "shape.1.position.x"):
        b = learned(rig, pid, "hand:7", centred=False, depth=0.25)
        assert (b.op, b.value, b.rest) == ("push", 0.25, None), pid
        p = reg[pid]
        base = p.norm
        played(rig, 0.0, 0.0, lane=7)
        assert p.eff_norm == pytest.approx(base), pid       # a reading of 0 adds nothing
        played(rig, 1.0, 0.0, lane=7)
        assert p.eff_norm == pytest.approx(base + 0.25), pid
        rig.table.remove(b)
    rate = reg["shape.1.rate.XY"]
    rate.set(1.0)
    b = learned(rig, "shape.1.rate.XY", "hand:7")
    assert b == Binding("hand:7", "shape.1.rate.XY", "push", PUSH_DEPTH)
    for u, want in ((0.0, 1.0), (0.1, 4.328), (1.0, 34.28)):
        played(rig, u, 0.0, lane=7)
        assert rate.value == pytest.approx(want, abs=1e-3), u


@pytest.mark.parametrize("pid", ["shape.1.plane.XY", "shape.1.form", "shape.1.reset", "dream.1.steps"])
def test_a_discrete_or_whole_number_target_keeps_the_position_row(rig, pid):
    """A toggle, an enum, a trigger and a whole-number param keep the fader
    from any axis: a push about their base never crosses `MOD_ON` or reaches
    the next step, so that learn would land and do nothing."""
    from hyperspace.params import MOD_ON

    kinds = {"shape.1.plane.XY": Kind.TOGGLE, "shape.1.form": Kind.ENUM, "shape.1.reset": Kind.TRIGGER}
    if pid in kinds:
        assert rig.reg[pid].kind is kinds[pid]
        for centred in (True, False):
            b = learned(rig, pid, centred=centred, depth=0.25)
            assert b == Binding("hand:3", pid, "position", 1.0), (pid, centred)
            rig.table.remove(b)
        assert PUSH_DEPTH * 0.5 < MOD_ON         # half a throw of the push from "off"
        return
    p = rig.reg[pid]
    assert p.integer and (p.lo, p.hi) == (1, 3)
    p.set(2)
    rig.table.add(Binding("hand:3", pid, "push", 0.25))
    seen = set()
    for u in (0.0, 0.25, 0.5, 0.75, 1.0):
        played(rig, u, 0.5)
        seen.add(int(p.value))
    assert seen == {2}                           # the push that is not learned: stuck
    rig.table.remove(rig.table.owner(pid))
    for other in ("instances.1.count", pid):        # the axis ends on fx.dream.steps
        b = learned(rig, other, centred=True, depth=0.25)
        assert b == Binding("hand:3", other, "position", 1.0), other
    seen = set()
    for u in (0.0, 0.5, 1.0):
        played(rig, u, 0.5)
        seen.add(int(p.value))
    assert seen == {1, 2, 3}


def squeezed(rig, u: float, lane: int = 5) -> None:
    """One frame of the pass with the pad's right trigger (``axis:RT``, lane 5,
    resting at 0) reading `u`."""
    router = Router(rig.reg, rig.table)
    gamepad.publish(router)
    vec = list(gamepad.AXIS_RESTS)
    vec[lane] = u
    router.feed("axis", vec)
    router.modulate()
    rig.reg.apply()


@pytest.mark.parametrize("source", ["axis:RT", "axis:LT", "axis@p2:RT"])
def test_a_pad_trigger_is_a_push_about_the_base_on_every_continuous_param(rig, source):
    """One-sided or centred on zero, whole-number or not, and whatever depth
    the caller names: the headroom above the base, never under `PUSH_DEPTH`,
    no rest of its own, the default feel."""
    for b in list(rig.table.routes()):
        rig.table.remove(b)
    ps = [p for p in rig.reg if p.kind is Kind.CONTINUOUS and p.modulatable
          and part_of(p) != "shared_meta"]
    assert any(p.integer for p in ps) and any(centred_target(p) for p in ps) and len(ps) > 150
    for p in ps:
        for depth in (None, 0.3):
            want = row_for(source, p, depth=depth)
            assert (want.op, want.rest, want.when, want.motion) == (
                "push", None, None, DEFAULT_ROUTE_FEEL), p.id
            assert want.value == pytest.approx(max(1.0 - p.norm, PUSH_DEPTH)), p.id
    b = learned(rig, "shape.1.bright", source=source)
    assert (b.source, b.op) == (source, "push")


@pytest.mark.parametrize("pid", ["shape.1.plane.XY", "shape.1.form", "shape.1.reset"])
def test_a_pad_trigger_on_a_toggle_an_enum_or_a_trigger_keeps_the_position_row(rig, pid):
    assert rig.reg[pid].kind is not Kind.CONTINUOUS
    assert learned(rig, pid, source="axis:RT") == Binding("axis:RT", pid, "position", 1.0)


def test_a_learned_pad_trigger_rests_at_the_base_and_a_full_squeeze_reaches_the_top(rig):
    amp = rig.reg["instances.1.amplitude"]
    amp.set_norm(0.4)
    base = amp.value
    b = learned(rig, "instances.1.amplitude", source="axis:RT")
    assert b.value == pytest.approx(0.6)
    squeezed(rig, 0.0)
    assert amp.get() == pytest.approx(base), "let go, the base shows"
    squeezed(rig, 0.5)
    assert amp.norm == pytest.approx(0.4), "the base stays"
    assert amp.get() == pytest.approx(amp._value_of_norm(0.7))
    squeezed(rig, 1.0)
    assert amp.get() == pytest.approx(amp.hi)
    squeezed(rig, 0.0)
    assert amp.get() == pytest.approx(base)
    rig.table.remove(b)
    rig.reg.apply()

    # a whole-number param: every step from its base to the last
    steps = rig.reg["dream.1.steps"]
    assert steps.integer and (steps.lo, steps.hi) == (1, 3)
    steps.set(1)
    learned(rig, "dream.1.steps", source="axis:RT")
    seen = []
    for u in (0.0, 0.5, 1.0, 0.0):
        squeezed(rig, u)
        seen.append(int(steps.get()))
    assert seen == [1, 2, 3, 1]


def test_learning_a_trigger_again_onto_the_param_it_faders_makes_the_row_a_push(rig):
    amp = rig.reg["instances.1.amplitude"]
    old = rig.table.add(Binding("axis:RT", amp.id, "position", 1.0))
    rig.learn.arm(amp.id)
    rig.learn.learn_source("axis:RT")
    assert rig.table.owner(amp.id) is old and rig.learn.pending is None
    assert (old.op, old.value) == ("push", pytest.approx(max(1.0 - amp.norm, PUSH_DEPTH)))
    # a hand's fader row learned again stays the fader
    bright = rig.reg["shape.1.bright"]
    hand = rig.table.add(Binding("hand:3", bright.id, "position", 1.0))
    rig.learn.arm(bright.id)
    rig.learn.learn_source("hand:3")
    assert (hand.op, hand.value) == ("position", 1.0)


def test_a_band_lane_and_an_lfo_land_as_calm_pushes_about_the_base(rig):
    """A lane reads `band / CEIL` (≈ 0.385 nominal), so a `position` row on a
    one-sided param would park it at ~38 % of its throw and throw the base
    away; an LFO (0 … 1) as the fader would sweep the whole throw. So a
    lane is a push about the base at `LANE_DEPTH` (0.12) and
    an LFO a push at `PUSH_DEPTH` (0.25), on any continuous target —
    centred or not — with no rest of their own; a discrete target keeps
    the fader, as a push never crosses its hysteresis. The two depths: a nominal band adds 0.12 · 0.385 ≈ 0.046 of the
    throw, where a push at 0.5 added 0.19."""
    from hyperspace.bands import CEIL
    from hyperspace.learn import LANE_DEPTH, LANE_SCHEME, row_for

    reg = rig.reg
    assert LANE_DEPTH == 0.12 and LANE_SCHEME == "lane"
    assert LANE_DEPTH * (1.0 / CEIL) == pytest.approx(0.046, abs=0.001)
    for pid in ("shape.1.bright", "shape.1.speed", "shape.1.lines_alpha", "shape.1.scale",        # one-sided
                "shape.1.rate.XY", "shape.1.orientation.y", "shape.1.position.x"):               # centred on zero
        p = reg[pid]
        for centred in (False, True):
            lane = row_for("lane@analyzer:2", p, centred=centred)
            assert (lane.op, lane.value, lane.rest) == ("push", LANE_DEPTH, None), (pid, centred)
            osc = row_for("lfo:0", p, centred=centred)
            assert (osc.op, osc.value, osc.rest) == ("push", PUSH_DEPTH, None), (pid, centred)
        # a depth the caller names still wins, as for a hand
        assert row_for("lane@analyzer:2", p, depth=0.3).value == pytest.approx(0.3)
        assert row_for("lfo:0", p, depth=0.3).value == pytest.approx(0.3)
    for pid in ("shape.1.plane.XY", "shape.1.form", "shape.1.reset", "dream.1.steps"):   # discrete
        for src in ("lane@analyzer:2", "lfo:0"):
            assert (row_for(src, reg[pid]).op, row_for(src, reg[pid]).value) == \
                ("position", 1.0), (pid, src)
    # a lane's push in the loadable patch's own arithmetic: the base shows through
    p = reg["shape.1.bright"]
    p.set(0.5)
    base = p.norm
    row = row_for("lane@analyzer:3", p)
    row.motion = None            # the push's sum, whatever feel a new row is made with
    rig.table.add(row)
    router = Router(reg, rig.table)
    lanes = np.zeros(8)
    feed(router, lanes)
    router.modulate()
    reg.apply()
    assert p.eff_norm == pytest.approx(base)                     # silence: the base
    lanes[3] = 1.0                                               # a nominal band
    feed(router, lanes)
    router.modulate()
    reg.apply()
    assert p.eff_norm == pytest.approx(base + LANE_DEPTH / CEIL, abs=1e-6)


def test_every_new_route_has_the_default_feel_but_an_envelopes(rig):
    """Every new route
    is a spring — the named `smooth`, no bounce — whatever its op and
    target: a push (centred or not), the position fader on a one-sided
    param, the fader on a toggle, an enum, a whole-number param. Only an
    envelope's row keeps auto: it has an attack and a release of its own.
    The dataclass default stays None, so a saved row without a feel still
    reads as auto."""
    from hyperspace.motion import SPRINGS, Motion, spring_name

    reg = rig.reg
    assert DEFAULT_ROUTE_FEEL == Motion("spring", dur=0.5, bounce=0.0)
    assert spring_name(DEFAULT_ROUTE_FEEL.dur, DEFAULT_ROUTE_FEEL.bounce) == "smooth"
    assert (DEFAULT_ROUTE_FEEL.dur, DEFAULT_ROUTE_FEEL.bounce) == SPRINGS["smooth"]
    for pid, kw in (("shape.1.speed", {"centred": True}), ("shape.1.rate.XY", {}),
                    ("shape.1.bright", {"centred": False}), ("shape.1.bright", {}),
                    ("shape.1.plane.XY", {}), ("shape.1.form", {}), ("dream.1.steps", {})):
        row = row_for("hand:3", reg[pid], **kw)
        assert row.motion == DEFAULT_ROUTE_FEEL, (pid, kw)
        assert row.to_json()["motion"] == {"mode": "spring", "dur": 0.5, "bounce": 0.0}
    for pid in ("shape.1.bright", "shape.1.speed", "shape.1.rate.XY", "shape.1.plane.XY", "dream.1.steps"):
        assert row_for("env:0", reg[pid]).motion is None, pid       # on any target
    # through a Learn, the row the table keeps carries it
    rig.learn.arm("shape.1.bright")
    rig.learn.learn_source("hand:7")
    assert rig.table.owner("shape.1.bright").motion == DEFAULT_ROUTE_FEEL
    # a row from a file with no feel is still auto, and files no feel
    old = Binding.from_json({"source": "hand:3", "target": "shape.1.speed", "op": "push",
                             "value": 0.25})
    assert old.motion is None and "motion" not in old.to_json()


def test_every_modulatable_param_takes_a_learn_from_each_axis_kind(rig):
    """Rate-type params under a hand are allowed:
    every modulatable continuous param in the registry but the meta
    controller's takes a learn from each kind of axis —
    nothing refused, nothing held, nothing warned about — and lands by the
    one table."""
    lrn, t = rig.learn, rig.table
    for b in list(t.routes()):
        t.remove(b)
    ps = [p for p in rig.reg if p.kind is Kind.CONTINUOUS and p.modulatable
          and part_of(p) != "shared_meta"]
    ids = {p.id for p in ps}
    assert {"shape.1.rate.XY", "shape.1.rate.ZW", "warp.1.drift", "tripcolour.1.pulse",
            "shape.1.speed"} <= ids and len(ps) > 150
    for p in ps:
        for centred in (True, False):
            lrn.arm(p.id)
            lrn.learn_source("hand:3", centred=centred, depth=0.3)
            assert not lrn.refused and lrn.pending is None, p.id
            b = t.owner(p.id)
            assert b is not None and lrn.last.startswith(f"learned {p.id} ← "), p.id
            push = (centred or centred_target(p)) and not p.integer
            assert (b.op, b.value) == (("push", 0.3) if push else ("position", 1.0)), p.id
            t.remove(b)



def test_a_hand_axis_learned_onto_a_camera_rides_the_framing_and_lets_go(tmp_path):
    from hyperspace.params import declare_nodes
    audio, _ = engine()
    view = ViewState()
    reg = build_registry(view, Control(audio), audio, L.Library(tmp_path).meta_state)
    declare_nodes(reg, "camera", ["camera.1"])
    table = Bindings.load(tmp_path / "bindings.json")
    lrn = Learn(reg, table)
    for pid, axis in (("camera.1.fov", "hand:right.y"), ("camera.1.distance", "hand:left.y")):
        lrn.arm(pid, axis.partition(".")[0])
        lrn.learn_source(axis)
        assert not lrn.refused and table.owner(pid).source == axis, (pid, lrn.last)
    p = reg["camera.1.fov"]
    cam = view.nodes["camera.1"]
    base = p.base
    p.modulate(0.1)
    p.apply()
    assert cam.fov == pytest.approx(base + 0.1 * (p.hi - p.lo), rel=1e-6)
    assert p.base == pytest.approx(base)
    p.apply()                                                    # let go: the base back
    assert cam.fov == pytest.approx(base)


def test_a_room_lane_onto_a_wrapping_target_is_a_turn_gated_by_the_same_hands_grab(rig):
    reg = rig.reg
    assert reg["shape.1.orientation.y"].wrap and not reg["shape.1.speed"].wrap
    for hand in ("right", "left"):
        src = f"hand:{hand}.room.yaw"
        for centred in (False, True):
            turn = row_for(src, reg["shape.1.orientation.y"], centred=centred)
            assert (turn.op, turn.value, turn.motion) == (TURN_OP, 1.0, None)
            assert turn.when == clutch_of(src) == f"hand:{hand}.grab"
        named = row_for(src, reg["shape.1.orientation.y"], "hand:left.pinch.index")
        assert (named.op, named.value, named.motion) == (TURN_OP, 1.0, None)
        assert named.when == "hand:left.pinch.index"
        for pid in ("shape.1.speed", "shape.1.bright", "shape.1.scale", "shape.1.rate.XY"):
            fader = row_for(src, reg[pid], centred=True, depth=0.3)
            assert (fader.op, fader.value, fader.motion, fader.when) == (
                "position", 1.0, None, None), pid


def test_a_repointed_route_lands_as_row_for_would(rig):
    reg = rig.reg
    yaw, speed = reg["shape.1.orientation.y"], reg["shape.1.speed"]
    # an auto fist clutch follows the hand
    b = row_for("hand:right.room.yaw", yaw)
    b.source = "hand:left.room.yaw"
    land_moved(b, "hand:right.room.yaw", yaw)
    assert (b.op, b.value, b.when, b.motion) == (TURN_OP, 1.0, "hand:left.grab", None)
    # a picked gate stays
    b = row_for("hand:right.room.yaw", yaw, "hand:right.pinch.index")
    b.source = "hand:left.room.yaw"
    land_moved(b, "hand:right.room.yaw", yaw)
    assert (b.op, b.when) == (TURN_OP, "hand:right.pinch.index")
    # a turn that still turns keeps the depth it was tuned to
    b = row_for("hand:right.room.yaw", yaw)
    b.value = 0.5
    b.source = "hand:left.room.yaw"
    land_moved(b, "hand:right.room.yaw", yaw)
    assert (b.op, b.value, b.when) == (TURN_OP, 0.5, "hand:left.grab")
    # a turn on a target that no longer wraps becomes that target's row
    b = row_for("hand:right.room.yaw", yaw)
    b.target = speed.id
    land_moved(b, "hand:right.room.yaw", speed)
    want = row_for("hand:right.room.yaw", speed)
    assert (b.op, b.value, b.when, b.motion, b.rest) == (
        want.op, want.value, want.when, want.motion, want.rest) == ("position", 1.0, None, None, None)
    # a turn whose source is no circle becomes the target's row
    b = row_for("hand:right.room.yaw", yaw)
    b.source = "hand:right.y"
    land_moved(b, "hand:right.room.yaw", yaw)
    want = row_for("hand:right.y", yaw)
    assert (b.op, b.value, b.when, b.motion) == (want.op, want.value, want.when, want.motion)
    assert b.op != TURN_OP
    # any other moved row keeps its op, depth and feel
    other = Binding("hand:3", speed.id, "push", 0.6, rest=0.4, motion=DEFAULT_ROUTE_FEEL)
    was = other.to_json()
    other.source = "hand:7"
    land_moved(other, "hand:3", speed)
    assert other.to_json() == {**was, "source": "hand:7"}


def test_the_default_push_depth_agrees_with_the_hands_adapter():
    from hyperspace.hands import HandSettings

    assert PUSH_DEPTH == HandSettings().learn_depth == 0.25
