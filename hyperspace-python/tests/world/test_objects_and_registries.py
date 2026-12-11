"""What the world holds: the default objects, the registries' rules, the hot-reload
targets and the import boundary."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from hyperspace import grip as R
from hyperspace import world as W
from world._2 import placed


def test_the_default_world_is_two_puppeted_palms_with_no_bodies():
    w = W.World.default()
    assert list(w.objects) == ["hand.left", "hand.right"]
    assert [w[o].kind for o in w.objects] == ["hand", "hand"]
    assert {o: p.side for o, p in w.puppets.items()} == {"hand.left": "left",
                                                         "hand.right": "right"}
    assert w.bodies == w.joints == w.clip == {}
    assert all(o.offset.is_identity() for o in w.objects.values())


def test_sync_places_every_node_by_its_id_and_its_kind_off_the_id():
    w = W.World.default()
    at = W.Pose((1.0, 2.0, 0.0), scale=0.5)
    w.sync({"shape.1": at, "cloud.2": W.Pose(), "camera.1": W.Pose(), "hands.1": W.Pose()})
    assert [w[o].kind for o in ("shape.1", "cloud.2", "camera.1", "hands.1")] == [
        "shape", "cloud", "camera", "hands"]
    assert w["shape.1"].home is at and w["shape.1"].offset.is_identity()
    w.body("cloud.2")
    w.sync({"shape.1": at})                       # cloud.2 left the deck: out of every registry
    assert "cloud.2" not in w and "cloud.2" not in w.bodies
    assert "hand.left" in w and "hand.right" in w    # the palms are the tracker's: they stay


def test_the_world_places_a_node_at_its_pose_and_its_offset_on_it():
    w = W.World.default()
    home = W.Pose((0.5, 0.0, 0.0), W.qexp([0.0, 0.4, 0.0]), W.qexp([0.0, 0.4, 0.0]), 2.0)
    w.sync({"shape.1": home})
    assert w.placed("shape.1", home) is home          # no offset: the pose itself
    w["shape.1"].offset = W.Pose((0.0, 0.1, 0.0))
    got = w.placed("shape.1", home)
    assert np.allclose(got.position, home.apply(np.array([0.0, 0.1, 0.0, 0.0])))
    assert w.placed("cloud.9", home) is home          # not in the world: the pose itself


def test_a_registry_refuses_an_unknown_object_or_a_duplicate_id():
    w = placed()
    with pytest.raises(KeyError):
        w.body("poi")
    with pytest.raises(KeyError):
        w.puppet("poi", W.Palm("left"))
    with pytest.raises(ValueError):
        w.add("shape.1", "shape")


def test_removing_an_object_clears_every_registry_and_a_bodyless_object_stays_still():
    w = placed()
    w.body("shape.1", W.Body(velocity=np.array([1.0, 0, 0, 0])))
    w.joint("hand.left", W.Joint("hand.right", "shape"))   # no body, never moves
    w.clip["hand.left"] = object()
    w.step(0.1)
    assert w["shape.1"].offset.position[0] > 0.09     # the body moved its offset
    assert w["hand.left"].offset.is_identity()      # no body: never moved
    # out of bodies: still drawn, and still
    w.bodies.pop("shape.1")
    was = w["shape.1"].offset.position.copy()
    w.step(0.1)
    assert "shape.1" in w and np.array_equal(w["shape.1"].offset.position, was)
    # out of the world: out of every registry
    w.remove("hand.left")
    assert "hand.left" not in w
    assert all("hand.left" not in r for r in w.registries())


RELOAD_SCRIPT = """
import numpy as np
from hyperspace import world as W
from hyperspace.hotreload import HotReloader
from hyperspace.params import MetaRegistry

w = W.World.default()
w.sync({"shape.1": W.Pose()})
w.body("shape.1", W.Body(velocity=np.array([1.0, 0, 0, 0])))
w.frame(1 / 60, {"left": ((0.1, 0.2, 0.3), np.eye(3))})
w.frame(1 / 60, {"left": ((0.1, 0.2, 0.3), np.eye(3))})
meta = MetaRegistry()
W.register(meta, w)
old = W.World
r = HotReloader(w.targets, modules=("world",), period=0.0)
r._mtimes["world"] = 0.0                     # as if world.py had just been saved
assert r.poll(now=1.0), r.error
import hyperspace.world as N
assert N.World is not old, "the reload should make a new class"
assert type(w) is N.World
assert all(type(o) is N.WorldObject and type(o.home) is N.Pose and type(o.offset) is N.Pose
           for o in w.objects.values())
assert type(w.bodies["shape.1"]) is N.Body and type(w.puppets["hand.left"]) is N.Palm
assert type(w.puppets["hand.left"].last) is N.Pose
N.World.reset = lambda self: setattr(self, "reset_by", "new")
meta["world.reset"].fire()
assert getattr(w, "reset_by", None) == "new", "the trigger still runs the old reset"
print("ok")
"""


def test_a_hot_reload_reclasses_the_live_world():
    out = subprocess.run([sys.executable, "-c", RELOAD_SCRIPT], capture_output=True, text=True,
                         check=False, cwd=str(Path(__file__).parents[2]), timeout=120)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stderr


@pytest.mark.parametrize(("module", "relative"), [(W, set()), (R, {"world", "writes"})])
def test_the_world_and_the_grip_import_only_what_they_may(module, relative):
    tree = ast.parse(Path(module.__file__).read_text())
    got = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.level:
            got.update(f"{n.module or ''}.{a.name}".strip(".") for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            assert not (n.module or "").startswith("hyperspace"), n.module
        elif isinstance(n, ast.Import):
            assert not any(a.name.startswith("hyperspace") for a in n.names)
    assert got == relative
