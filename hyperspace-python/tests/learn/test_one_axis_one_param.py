# ruff: noqa: F811 — the fixture `rig` is `_2`'s, taken as an argument
"""One learned axis drives one param, and a performer's target is asked for
(Replace / Keep)."""

import pytest
from support.hands import hand, make_app, run
from support.hands import rig as hands_rig

from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding

from ._2 import learned, rig  # noqa: F401


def test_a_learned_axis_drives_one_param(rig):
    """Learning an axis onto another param moves it — its other performer
    rows go, push or position, and the status line names
    the params they were on; another axis's rows stay. A row of this axis
    that is switched off goes too (as a switched-off position row always
    did), so a learn never leaves the route in the table twice. Learning
    it again onto the same param is no move and no prompt, only the gate
    refreshed."""
    lrn, t = rig.learn, rig.table
    t.add(Binding("hand:3", "shape.1.bright", "push", 0.5))       # a hand-written push, same axis
    other = t.add(Binding("hand:7", "shape.1.depth4", "push", 0.5))   # another axis
    lfo = t.add(Binding("lfo:3", "shape.1.lines_alpha", "push", 0.2))       # the same number, another scheme
    off = t.add(Binding("hand:3", "shape.1.scale", "push", 0.3, enabled=False))
    lrn.arm("instances.1.amplitude")
    lrn.learn_source("hand:3")                                 # a position row (today's)
    assert lrn.last == ("learned instances.1.amplitude ← hand 3 positions "
                        "(into the patch; moved from shape.1.bright, shape.1.scale)")
    assert not t.routes_to("shape.1.bright")                      # the push row went with it
    assert off not in t.bindings                               # and the one switched off
    twin = t.add(Binding("hand:3", "shape.1.speed", "position", enabled=False))
    lrn.arm("shape.1.speed")
    lrn.learn_source("hand:3", when="hand:14", centred=True)   # moves: inst_amp lets go
    assert t.owner("instances.1.amplitude") is None and lrn.pending is None
    speed = t.owner("shape.1.speed")
    assert (speed.source, speed.op, speed.value, speed.when) == ("hand:3", "push", 0.25, "hand:14")
    assert lrn.last == ("learned shape.1.speed ← hand 3 pushes +0.25 while hand:14 "
                        "(into the patch; moved from instances.1.amplitude)")
    assert twin not in t.bindings and t.routes_to("shape.1.speed") == [speed]   # not held twice
    lrn.arm("shape.1.orientation.y")
    lrn.learn_source("hand:3", centred=True)                   # a push row moves too
    assert t.owner("shape.1.speed") is None and t.owner("shape.1.orientation.y").source == "hand:3"
    assert lrn.last.endswith("(into the patch; moved from shape.1.speed)")
    assert [b for b in t.of("hand", "lfo") if b.source != "hand:3"] == [other, lfo]
    yaw = t.owner("shape.1.orientation.y")
    lrn.arm("shape.1.orientation.y")
    lrn.learn_source("hand:3", when="hand:14")                 # same axis, same param
    assert lrn.pending is None and t.owner("shape.1.orientation.y") is yaw and yaw.when == "hand:14"
    assert len(t.routes_to("shape.1.orientation.y")) == 1
    assert lrn.last == "learned shape.1.orientation.y ← hand 3 pushes +0.25 while hand:14 (into the patch)"


def test_learning_the_same_axis_again_only_refreshes_the_gate_under_either_name(rig, tmp_path):
    """Learning an axis onto the param that already holds it refreshes `when`
    and changes nothing else, whatever the row's op or whether the row is
    named by its axis (`hand:right.y`) or its number (`hand:7`); the axis
    moves when learned elsewhere. No prompt either way."""
    lrn, t = rig.learn, rig.table
    tuned = t.add(Binding("hand:3", "shape.1.speed", "push", 0.6, rest=0.4, scale="band.analyzer.gain"))
    lrn.arm("shape.1.speed")
    lrn.learn_source("hand:3", when="hand:14", centred=True, depth=0.25)
    assert lrn.pending is None and t.routes_to("shape.1.speed") == [tuned]
    assert tuned == Binding("hand:3", "shape.1.speed", "push", 0.6, rest=0.4, scale="band.analyzer.gain",
                            when="hand:14")
    assert "learned shape.1.speed ← hand 3 pushes +0.6" in lrn.last
    fader = t.add(Binding("hand:7", "shape.1.rate.XY", "position", 0.8))
    lrn.arm("shape.1.rate.XY")
    lrn.learn_source("hand:7", when="hand:15", centred=True, depth=0.25)
    assert t.routes_to("shape.1.rate.XY") == [fader]
    assert fader == Binding("hand:7", "shape.1.rate.XY", "position", 0.8, when="hand:15")
    lrn.arm("shape.1.rate.XY")
    lrn.learn_source("hand:7")                                 # and the gate comes off again
    assert fader.when is None and (fader.op, fader.value) == ("position", 0.8)
    # the same, with the row addressed by number and the learn by name, on
    # the host's half the hands meet (a Learn that reads the router's lanes)
    (tmp_path / "app").mkdir()
    app = make_app(tmp_path / "app")
    lrn, t = app.learn, app.table
    r = hands_rig()
    run(r, 1, hand(), router=app.router)                          # the map published
    old = t.add(Binding("hand:7", "shape.1.lines_alpha", "position"))  # right.y, by number
    lrn.arm("shape.1.lines_alpha")
    lrn.learn_source("hand:right.y", when="hand:right.pinch.index")
    assert lrn.pending is None and t.owner("shape.1.lines_alpha") is old
    assert old.when == "hand:right.pinch.index"                   # refreshed, not asked
    lrn.arm("shape.1.bright")
    lrn.learn_source("hand:right.y")
    assert old not in t.bindings                          # moved: one axis, one param
    assert t.owner("shape.1.bright").source == "hand:right.y"
    assert lrn.last.endswith("(into the patch; moved from shape.1.lines_alpha)")
    # the same holds whatever the numbered row's op — a
    # numbered push keeps its op and depth through a learn by name, and
    # moves like any other row of the axis
    push = t.add(Binding("hand:3", "shape.1.speed", "push", 0.4))   # left.roll, by number
    lrn.arm("shape.1.speed")
    lrn.learn_source("hand:left.roll", when="hand:left.pinch.index", centred=True)
    assert lrn.pending is None and t.owner("shape.1.speed") is push
    assert (push.op, push.value, push.when) == ("push", 0.4, "hand:left.pinch.index")
    lrn.arm("shape.1.orientation.y")
    lrn.learn_source("hand:left.roll", centred=True, depth=0.25)
    assert push not in t.bindings
    yaw = t.owner("shape.1.orientation.y")
    assert (yaw.source, yaw.op, yaw.value) == ("hand:left.roll", "push", 0.25)
    assert lrn.last.endswith("(into the patch; moved from shape.1.speed)")
    assert lrn.same_source("hand:7", "hand:right.y")
    assert not lrn.same_source("hand:right.nosuch", "hand:-1")


def test_rows_already_in_the_table_are_never_rewritten_by_a_learn(rig):
    """This is what a *new* learn lands with: rows already in the table —
    a loadable patch's, the owner's — keep their op and depth through learns on
    other params, and a table read back from its own JSON is unchanged."""
    t = rig.table
    mine = [Binding("hand:1", "shape.1.speed", "position", 1.0),
            Binding("hand:4", "shape.1.rate.XY", "position", 1.0),
            Binding("hand:5", "shape.1.orientation.y", "push", 0.5, rest=0.5),
            Binding("lfo:0", "shape.1.bright", "push", 0.3)]
    for b in mine:
        t.add(b)
    was = [b.to_json() for b in mine]
    learned(rig, "instances.1.amplitude", "hand:3", centred=True, depth=0.25)
    learned(rig, "shape.1.rate.XW", "hand:7", depth=0.25)
    assert [b.to_json() for b in mine] == was
    assert all(any(b is x for x in t.bindings) for b in mine)
    assert [Binding.from_json(d).to_json() for d in was] == was


@pytest.mark.parametrize("owner, pid, source, kw, other, want", [
    (Binding("hand:3", "instances.1.amplitude", "position"), "instances.1.amplitude", "hand:7", {}, None,
     Binding("hand:7", "instances.1.amplitude", "position", 1.0, motion=DEFAULT_ROUTE_FEEL)),
    (Binding("lfo:0", "shape.1.rate.XY", "push", 0.1), "shape.1.rate.XY", "hand:3",
     {"centred": True, "depth": 0.25}, Binding("hand:3", "shape.1.bright", "push", 0.5),
     Binding("hand:3", "shape.1.rate.XY", "push", 0.25, motion=DEFAULT_ROUTE_FEEL)),
], ids=["hand-owner", "lfo-owner"])
def test_a_learn_onto_an_owned_target_is_held_and_replace_or_keep_settles_it(
        rig, owner, pid, source, kw, other, want):
    """One performer per parameter: a learn onto an owned target asks Replace /
    Keep whatever the owner's op, writes nothing while it asks, and the answer
    keeps the owner or lands the new row in its place."""
    lrn, t = rig.learn, rig.table
    old = t.add(owner)
    if other is not None:
        t.add(other)
    lrn.arm(pid)
    lrn.learn_source(source, **kw)
    new, cur = lrn.pending
    assert cur is old and new == want and "replace?" in lrn.last
    assert t.owner(pid) is old                                 # nothing moved while it asks
    assert other is None or t.owner("shape.1.bright") is other
    assert lrn.resolve_pending(False) is None                  # Keep
    assert lrn.pending is None and t.owner(pid) is old and "kept" in lrn.last
    assert other is None or t.owner("shape.1.bright") is other
    lrn.arm(pid)
    lrn.learn_source(source, **kw)
    got = lrn.resolve_pending(True)                            # Replace
    assert got is t.owner(pid) and got == want and old not in t.bindings
    if other is None:
        assert got.source == "hand:7"
    else:
        assert other not in t.bindings
        assert lrn.last == (f"learned {pid} ← hand 3 pushes +0.25 "
                            "(into the patch; moved from shape.1.bright)")
    assert lrn.resolve_pending(True) is None                   # nothing pending
