"""What a mover may target: the deck's geometry nodes, never a camera; the
mouse's and the sticks' targets are the world's controls."""

from __future__ import annotations

from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace import world as worlds
from hyperspace.params import Registry


def test_a_mover_offers_each_shape_cloud_and_hands_node_and_no_camera():
    spec = G.read_graph(wired(("shape.1", "scene.geometry"), ("shape.2", "scene.geometry"),
                              ("cloud.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                              ("camera.1", "scene.camera"), ("scene", "output.all.image"),
                              nodes=[{"kind": "shape", "instance": 2}, {"kind": "cloud"},
                                     {"kind": "camera"}]))
    assert not spec.notes, spec.notes
    got = graphview.mover_targets(spec)
    assert set(got) == {"shape.1", "shape.2", "cloud.1", "hands.1"}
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
