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


def test_the_default_world_is_the_shape_and_two_puppeted_hands_with_no_bodies():
    w = W.World.default()
    assert list(w.objects) == ["shape", "hand.left", "hand.right"]
    assert [w[o].kind for o in w.objects] == ["shape", "hand", "hand"]
    assert {o: p.side for o, p in w.puppets.items()} == {"hand.left": "left",
                                                         "hand.right": "right"}
    assert w.bodies == w.joints == w.clip == {}
    assert all(o.offset.is_identity() for o in w.objects.values())


def test_a_registry_refuses_an_unknown_object_a_duplicate_id_or_a_bad_kind():
    w = W.World.default()
    with pytest.raises(KeyError):
        w.body("poi")
    with pytest.raises(KeyError):
        w.puppet("poi", W.Palm("left"))
    with pytest.raises(ValueError):
        w.add("shape", "shape")
    with pytest.raises(ValueError):
        w.add("poi", "string")


def test_removing_an_object_clears_every_registry_and_a_bodyless_object_stays_still():
    w = W.World.default()
    w.body("shape", W.Body(velocity=np.array([1.0, 0, 0, 0])))
    w.joint("hand.left", W.Joint("hand.right", "shape"))   # no body, never moves
    w.clip["hand.left"] = object()
    w.step(0.1)
    assert w["shape"].offset.position[0] > 0.09     # the body moved its offset
    assert w["hand.left"].offset.is_identity()      # no body: never moved
    # out of bodies: still drawn, and still
    w.bodies.pop("shape")
    was = w["shape"].offset.position.copy()
    w.step(0.1)
    assert "shape" in w and np.array_equal(w["shape"].offset.position, was)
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
w.body("shape", W.Body(velocity=np.array([1.0, 0, 0, 0])))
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
assert type(w.bodies["shape"]) is N.Body and type(w.puppets["hand.left"]) is N.Palm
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
