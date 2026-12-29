"""What a mover may target: the deck's geometry nodes, never a camera; the
mouse's and the sticks' targets are the world's controls."""

from __future__ import annotations

from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace import world as worlds
from hyperspace.params import Registry


def test_the_grip_offers_the_hands_too_and_no_mover_a_camera():
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("shape.2", "scene.geometry"),
                              ("cloud.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                              ("camera.1", "scene.camera"), ("scene", "output.all.image"),
                              nodes=[{"kind": "shape", "instance": 2}, {"kind": "cloud"},
                                     {"kind": "camera"}]))
    assert not spec.notes, spec.notes
    # the grip moves any geometry node; a pose mover only one with pose params
    assert set(graphview.mover_targets(spec, graphview.GRIP_KINDS)) == {
        "shape.1", "shape.2", "cloud.1", "hands.1"}
    assert set(graphview.mover_targets(spec)) == {"shape.1", "shape.2", "cloud.1"}
    assert graphview.mover_targets(None) == []


def test_the_mouse_and_the_sticks_targets_are_the_worlds_controls():
    world = worlds.World.default()
    reg = Registry()
    worlds.register(reg, world)
    for pid, key in (("world.mouse_target", "mouse_target"),
                     ("world.sticks_target", "sticks_target")):
        assert reg[pid].value == worlds.MOVER_TARGET
        reg[pid].set("cloud.1")
        assert getattr(world, key) == "cloud.1"
        reg[pid].set("  ")                         # an empty pick is the first shape
        assert getattr(world, key) == worlds.MOVER_TARGET
    # a world from before the controls (a hot reload) reads the first shape
    del world.mouse_target
    assert reg["world.mouse_target"].value == worlds.MOVER_TARGET


def test_the_mouse_writes_the_params_its_target_has_now():
    """A node deleted and brought back by an undo declares new param objects
    under the same ids: the mouse reads them by id each frame."""
    from hyperspace.app import Mouse
    from hyperspace.view import ViewState

    def declare(reg):
        for key in ("scale", "position.x", "position.y", "yaw", "pitch"):
            reg.continuous(f"shape.2.{key}", key, lambda: 0.0, lambda v: None, lo=-9, hi=9)

    reg = Registry()
    declare(reg)
    view = ViewState()
    m = Mouse(None, reg, view, target="shape.2")
    first = m.zoom
    assert first is reg["shape.2.scale"]
    for key in ("scale", "position.x", "position.y", "yaw", "pitch"):
        reg.remove(f"shape.2.{key}")
    declare(reg)
    m.poll(False)
    assert m.zoom is reg["shape.2.scale"] and m.zoom is not first


def test_a_scroll_with_no_target_never_moves_the_next_one():
    """The wheel is taken every poll: one turned while the target has no
    pose params is spent, never handed to the next target."""
    from hyperspace.app import Mouse
    from hyperspace.view import ViewState

    reg = Registry()
    m = Mouse(None, reg, ViewState(), target="shape.2")
    assert m.zoom is None
    m._on_scroll(None, 0.0, 3.0)
    m.poll(False)
    assert m._wheel == 0.0
