"""The hands over a finished picture, as wiring: a scene of their own into
one composite's `over`, their guide into a second's, both composites a
hands overlay group's."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from support import outputs as S

from hyperspace import graph as G
from hyperspace import outputs as O

moderngl = pytest.importorskip("moderngl")


def overlay(*effects: str, after: tuple[str, ...] = (), guide: bool = True) -> dict:
    """The scene through `effects`, hands 1 in `scene.2` laid over by
    `composite.1`, its guide by `composite.2`, then `after`, into All
    outputs."""
    pairs = [("camera.1", "scene.camera"), ("shape.1", "scene.geometry"),
             ("pattern.1", "shape.1.faces"), ("hands.1", "scene.2.geometry")]
    head = "scene"
    for e in effects:
        pairs.append((head, f"{e}.slot.1.image"))
        head = f"{e}.slot.1"
    pairs += [(head, "composite.1.under"), ("scene.2", "composite.1.over")]
    head = "composite.1"
    if guide:
        pairs += [(head, "composite.2.under"), ("hands.1.guide", "composite.2.over"),
                  ("hands.1", "hands.1.guide.hands")]
        head = "composite.2"
    for e in after:
        pairs.append((head, f"{e}.slot.1.image"))
        head = f"{e}.slot.1"
    pairs.append((head, "output.all.image"))
    nodes = [{"kind": "hands"}, {"kind": "camera"}, {"kind": "scene", "instance": 2},
             {"kind": "composite"},
             {"kind": "composite", "instance": 2}]
    nodes += [{"kind": "effect", "file": e.partition(".")[0]} for e in (*effects, *after)]
    return {G.FRAME_KEY: G.WIRED_FRAME, "nodes": nodes,
            "wires": [{"from": a, "to": b} for a, b in pairs]}


# the composites a hands overlay group holds
OVERLAYS = frozenset({"composite.1", "composite.2"})


def wired(sec: dict) -> G.Wiring:
    """Section `sec`'s wiring, `OVERLAYS` its hands overlay."""
    return replace(G.read_graph(sec).wiring(), overlays=OVERLAYS)


def drawn(ctx, sec: dict, *, guide: int, effects: tuple[str, ...] = ()):
    r = S.rig(ctx, effects=effects, guide=guide)
    r.wiring = wired(sec)
    vs = S.views(ctx, O.Switches())
    return S.run(ctx, r, vs)[0], r


def test_a_guide_is_its_own_node_whatever_is_beside_it():
    g = G.build_graph([None], wired(overlay()))
    guide, scene = g.nodes["hands.1.guide"], g.nodes["scene.2"]
    assert isinstance(guide, G.HandsGuide) and isinstance(scene, G.Scene)
    assert guide.camera is None and scene not in guide.deps()
    assert g.nodes["composite.2"].inputs["over"] is guide
    assert g.nodes["composite.1"].inputs["over"] is scene


def test_a_guide_is_seen_through_the_camera_wired_into_it():
    sec = overlay()
    sec["wires"].append({"from": "camera.1", "to": "hands.1.guide.camera"})
    g = G.build_graph([None], G.read_graph(sec).wiring())
    assert g.nodes["hands.1.guide"].camera == "camera.1"
    bad = overlay()
    bad["wires"].append({"from": "scene", "to": "hands.1.guide.camera"})
    assert "takes a camera" in " ".join(G.read_graph(bad).notes)


def test_the_overlay_shows_the_guide_its_own_params_say(ctx):
    plain, _ = drawn(ctx, overlay(), guide=0)
    shown, r = drawn(ctx, overlay(), guide=2)
    assert r.ghost_of("hands.1").guide_tex is not None
    assert not np.array_equal(plain, shown)
    # with no guide composite, the guide is in no picture
    none, _ = drawn(ctx, overlay(guide=False), guide=2)
    assert np.array_equal(none, plain)


def test_the_effects_under_an_overlay_are_all_outputs_run():
    g = G.build_graph([None], wired(overlay("warp.1", after=("acid.1",))),
                      effects=("warp.1", "acid.1"))
    assert g.run == ("warp.1", "acid.1")
    # no hands overlay group: the run is what follows the last composite
    g = G.build_graph([None], G.read_graph(overlay("warp.1", after=("acid.1",))).wiring(),
                      effects=("warp.1", "acid.1"))
    assert g.run == ("acid.1",)


def test_the_run_and_the_pages_read_the_picture_behind_the_hands():
    spec = G.read_graph(overlay("warp.1"), effects={"warp"})
    assert G.run_back(spec, "output.all.image", OVERLAYS) == ("warp.1.slot.1",)
    assert G.run_back(spec, "output.all.image") == ()
    assert G.overlays(spec.wires, "composite.2", OVERLAYS) == (
        "warp.1.slot.1", ("composite.2", "composite.1"))
    assert G.picture_behind(spec.wires, "scene", OVERLAYS) == "scene"
    assert G.hands_words(spec.wiring(), groups=OVERLAYS) == "hands: over"
    assert G.hands_words(spec.wiring()) == "hands: in the scene"   # (scene.2's own)
    from hyperspace import graphview
    assert graphview.picture_port(spec, "output.all.image", OVERLAYS) == "composite.1.under"
    assert graphview.picture_now(spec, "output.all.image", None, OVERLAYS) == "warp.1.slot.1"


def test_a_keyed_hands_scene_still_draws_the_hands(ctx):
    keyed = {**overlay(), G.KEYS_KEY: ["scene.2"]}
    bare = overlay()
    bare["wires"] = [w for w in bare["wires"] if "scene.2" not in (w["from"], w["to"])
                     and w["to"] != "scene.2.geometry"]
    none, _ = drawn(ctx, bare, guide=0)
    hands, _ = drawn(ctx, keyed, guide=0)
    assert (np.abs(hands - none).max(axis=2) > 0).sum() > 1000


def test_only_a_hands_overlay_groups_composites_are_seen_through_for_the_run():
    sec = overlay("warp.1")
    sec["wires"] = [w for w in sec["wires"] if w["to"] != "composite.1.over"]
    sec["wires"].append({"from": "channel.a", "to": "composite.1.over"})
    g = G.build_graph([None], wired(sec), effects=("warp.1",))
    assert g.run == ("warp.1",)
    # the group, not what feeds `over`, says what is seen through
    g = G.build_graph([None], replace(G.read_graph(sec).wiring(),
                                      overlays=frozenset({"composite.2"})), effects=("warp.1",))
    assert g.run == ()
