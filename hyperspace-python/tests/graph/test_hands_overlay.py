"""The hands over a finished picture, as wiring: a layer into one composite's
`over`, its guide into a second's."""

from __future__ import annotations

import numpy as np
import pytest
from support import outputs as S

from hyperspace import graph as G
from hyperspace import outputs as O

moderngl = pytest.importorskip("moderngl")


def overlay(*effects: str, after: tuple[str, ...] = (), guide: bool = True) -> dict:
    """The scene through `effects`, hands 1's layer laid over by
    `composite.1`, its guide by `composite.2`, then `after`, into All
    outputs."""
    pairs = [("camera.1", "scene.camera"), ("shape.1", "scene.geometry"),
             ("pattern.1", "shape.1.faces"), ("hands.1", "hands.1.layer.hands")]
    head = "scene"
    for e in effects:
        pairs.append((head, f"{e}.slot.1.image"))
        head = f"{e}.slot.1"
    pairs += [(head, "composite.1.under"), ("hands.1.layer", "composite.1.over")]
    head = "composite.1"
    if guide:
        pairs += [(head, "composite.2.under"), ("hands.1.guide", "composite.2.over"),
                  ("hands.1", "hands.1.guide.hands")]
        head = "composite.2"
    for e in after:
        pairs.append((head, f"{e}.slot.1.image"))
        head = f"{e}.slot.1"
    pairs.append((head, "output.all.image"))
    nodes = [{"kind": "hands"}, {"kind": "camera"}, {"kind": "composite"},
             {"kind": "composite", "instance": 2}]
    nodes += [{"kind": "effect", "file": e.partition(".")[0]} for e in (*effects, *after)]
    return {G.FRAME_KEY: G.WIRED_FRAME, "nodes": nodes,
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def drawn(ctx, sec: dict, *, guide: int, effects: tuple[str, ...] = ()):
    r = S.rig(ctx, effects=effects, guide=guide)
    r.wiring = G.read_graph(sec).wiring()
    vs = S.views(ctx, O.Switches())
    return S.run(ctx, r, vs)[0], r


def test_a_guide_is_its_own_node_whatever_is_beside_it():
    g = G.build_graph([None], G.read_graph(overlay()).wiring())
    guide, layer = g.nodes["hands.1.guide"], g.nodes["hands.1.layer"]
    assert isinstance(guide, G.HandsGuide) and isinstance(layer, G.HandsLayer)
    assert guide.camera is None and layer not in guide.deps()
    assert g.nodes["composite.2"].inputs["over"] is guide
    assert g.nodes["composite.1"].inputs["over"] is layer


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
    g = G.build_graph([None], G.read_graph(overlay("warp.1", after=("acid.1",))).wiring(),
                      effects=("warp.1", "acid.1"))
    assert g.run == ("warp.1", "acid.1")


def test_the_run_and_the_pages_read_the_picture_behind_the_hands():
    spec = G.read_graph(overlay("warp.1"), effects={"warp"})
    assert G.run_back(spec, "output.all.image") == ("warp.1.slot.1",)
    assert G.overlays(spec.wires, "composite.2") == ("warp.1.slot.1",
                                                     ("composite.2", "composite.1"))
    assert G.picture_behind(spec.wires, "scene") == "scene"
    assert G.hands_words(spec.wiring()) == "hands: over"
    from hyperspace import graphview
    assert graphview.picture_port(spec, "output.all.image") == "composite.1.under"
    assert graphview.picture_now(spec, "output.all.image") == "warp.1.slot.1"


def test_a_keyed_layer_still_draws_the_hands(ctx):
    keyed = {**overlay(), G.KEYS_KEY: ["hands.1.layer"]}
    bare = overlay()
    bare["wires"] = [w for w in bare["wires"] if "hands.1.layer" not in (w["from"], w["to"])
                     and w["to"] != "hands.1.layer.hands"]
    none, _ = drawn(ctx, bare, guide=0)
    hands, _ = drawn(ctx, keyed, guide=0)
    assert (np.abs(hands - none).max(axis=2) > 0).sum() > 1000


def test_only_a_hands_overlay_is_seen_through_for_the_run():
    sec = overlay("warp.1")
    sec["wires"] = [w for w in sec["wires"] if w["to"] != "composite.1.over"]
    sec["wires"].append({"from": "channel.a", "to": "composite.1.over"})
    g = G.build_graph([None], G.read_graph(sec).wiring(), effects=("warp.1",))
    assert g.run == ()
