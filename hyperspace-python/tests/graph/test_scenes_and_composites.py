"""A scene draws its solid geometry, then the see-through shape; a composite
lays `over` on `under` by its blend; the hands layer is laid on at an output
by its entry's `laid`."""

from __future__ import annotations

import frame_runs
import numpy as np
import pytest
from support.black_is_clear import Still, _media, _renderer, _section
from support.graph_faces import Still as FacesStill
from support.graph_faces import _draw as faces_draw
from support.graph_faces import _empty, _faces, _rgba
from support.graph_faces import _media as faces_media
from support.graph_wired import wired
from support.media_render import Switches, View, _fbo
from support.media_render import _draw as media_draw
from support.media_render import _rgba as media_rgba
from support.outputs import H, W, rig, run, views

from hyperspace import graph as G
from hyperspace import view
from hyperspace.view import SHAPE, CompositeState, ShapeState

from ._4 import NEAR_Z, cloud_draw, cloud_view, clouded, project, registry, wired_renderer

S = Switches
RED, BLUE = (255, 0, 0), (0, 0, 255)
HUE = {"hueturn": 2}
HUE_ON = {"hueturn.2": {"on": True, "mix": 1.0}}
BASE = (("shape.1", "scene.geometry"), ("scene", "output.all.image"))


def _instance(file: str, n: int) -> dict:
    return {"kind": "effect", "file": file, "instance": n}


def _wires(*pairs) -> list[dict]:
    return [{"from": a, "to": b} for a, b in pairs]


def _centre(px, d=4):
    h, w = px.shape[:2]
    return px[h // 2 - d: h // 2 + d, w // 2 - d: w // 2 + d, :3].reshape(-1, 3)


def _wiring(*pairs, nodes=()):
    """The wiring of a wired section of `pairs`, written and read back equal."""
    spec = G.read_graph(wired(*pairs, nodes=nodes))
    assert not spec.notes, spec.notes
    assert G.read_graph(spec.to_json()) == spec
    return spec.wiring()


def test_the_faces_read_only_what_is_wired_into_them(ctx):
    vs = [View(S(), (64, 48))]
    bare = G.build_graph(vs, _wiring(*BASE), effects=("acid.1",))
    assert "pattern.1" not in bare.nodes and bare.nodes["shape.1"].inputs["faces"] is None
    flat = G.build_graph(vs, _wiring(*BASE, ("pattern.1", "shape.1.faces")), effects=("acid.1",))
    assert flat.nodes["shape.1"].inputs["faces"] is flat.nodes["pattern.1"]
    assert G.Shape.INPUTS == {"faces": G.IMAGE}
    assert G.PatternNode.KIND == "pattern" and G.PatternNode.INPUTS == {"media": G.IMAGE}
    assert G.PatternNode.OUTPUT == G.IMAGE and G.PatternNode.MAKES
    acid = [{"kind": "effect", "file": "acid"}]
    g = G.build_graph(vs, _wiring(("shape.1", "scene.geometry"), ("pattern.1", "acid.1.image"),
                                  ("acid.1", "shape.1.faces"), ("scene", "output.all.image"),
                                  nodes=acid), effects=("acid.1",))
    pat, acid = g.nodes["pattern.1"], g.nodes["acid.1"]
    assert isinstance(pat, G.PatternNode) and acid.inputs["image"] is pat
    assert g.nodes["shape.1"].inputs["faces"] is acid and "acid.1" not in g.run
    order = [n.name for n in g.order]
    assert order.index("pattern.1") < order.index("acid.1") < order.index("shape.1")
    # a channel straight into the pattern's layer: no fitted node of its own
    g = G.build_graph(vs, _wiring(*BASE, ("channel.a", "pattern.1.media"),
                                  ("pattern.1", "shape.1.faces")))
    assert g.nodes["pattern.1"].channel == "a"
    assert not [n for n in g.nodes if n.startswith(("media", "channel"))]
    assert g.timed == flat.timed
    # a branch under the scene, at the composite's own under alpha
    g = G.build_graph(vs, _wiring(("shape.1", "scene.geometry"), ("scene", "composite.1.over"),
                                  ("channel.b", "kaleido.2.image"),
                                  ("kaleido.2", "composite.1.under"),
                                  ("composite.1", "output.all.image"),
                                  nodes=[_instance("kaleido", 2), {"kind": "composite"}]),
                      effects=("kaleido", "kaleido.2"))
    under = g.nodes["composite.1"].inputs["under"]
    assert isinstance(under, G.Effect) and under.effect == "kaleido.2"
    assert g.nodes["composite.1"].under_alpha_of == "composite.1"
    assert g.nodes["scene"].ground == 0.0

    # a red still on a, `channel.a -> hueturn.2 -> shape.faces` at mix 1: the
    # faces show the still through the effect (its clock a third of a turn on:
    # red turned to green), neither red nor the pattern. The wire to the faces
    # removed, hueturn.2 reaches nothing and the frame is the frame with no media
    plain = faces_draw(ctx, wired_renderer(ctx, pairs=BASE), _faces())[0]
    pairs = [*BASE, ("channel.a", "hueturn.2.image"), ("hueturn.2", "shape.1.faces")]
    nodes = [_instance("hueturn", 2)]
    r = wired_renderer(ctx, faces_media(a=FacesStill(_rgba(16, 9))), pairs, nodes, HUE, HUE_ON)
    r.fx.state.phase["hueturn.2"] = 1 / 3
    (got,) = faces_draw(ctx, r, _faces())
    assert r.face_error == "" and "hueturn.2" in r.stats["effects"]
    c, base = _centre(got), _centre(plain)
    assert not (c[:, 0] > 2 * c[:, 1] + 20).any(), c[:4]               # not red
    assert (c[:, 1] > c[:, 0] + 20).mean() > 0.9, c[:4]                # turned: green
    assert not np.array_equal(c, base)                                 # and not the pattern
    r = wired_renderer(ctx, faces_media(a=FacesStill(_rgba(16, 9))), pairs[:3], nodes, HUE,
                       HUE_ON)
    (cut,) = faces_draw(ctx, r, _faces())
    assert np.array_equal(cut, plain) and "hueturn.2" not in r.stats["effects"]


def test_a_point_in_front_of_the_shape_hides_it_and_one_behind_is_hidden(ctx, tmp_path):
    """Solid, with a real depth: the cloud (bigger dots) scaled round the shape, the
    points in front of the shape's surface are drawn over its strokes,
    and the shape's bright strokes are laid over the points behind it."""
    reg = registry(tmp_path)
    s = cloud_view({"scale": 0.6, "size": 6.0}, {"form": 10, "bright": 1.6}, drawn=True)
    alone = cloud_draw(ctx, rig(ctx, effects=(), hands=False), views(ctx, S()), s)
    r = clouded(ctx, reg)
    both = cloud_draw(ctx, r, views(ctx, S()), s, reg)
    cloud = reg.clouds["cloud:scan"]
    look = s.nodes["cloud.1"]
    xy, _ = project(cloud.points, look.scale)
    cols = np.rint(np.clip(cloud.colors, 0, 1) * 255).astype(int)
    front = back = 0
    for k in range(cloud.n):
        x, y = int(xy[k, 0]), int(xy[k, 1])
        if not (0 <= x < W and 0 <= y < H) or alone[y, x, :3].sum() < 30:
            continue                     # only where the shape drew something
        near = np.linalg.norm(xy - (x + 0.5, y + 0.5), axis=1) < look.size + 0.75
        is_point = np.abs(cols[near] - both[y, x, :3]).max(axis=1).min() <= 2
        # the eye at z = +distance: a point with a larger z is nearer
        if cloud.points[k, 2] * look.scale > NEAR_Z:
            front += 1
            assert is_point, k
        elif cloud.points[k, 2] * look.scale < -NEAR_Z:
            back += not is_point
    assert front > 0 and back > 0


def test_a_second_hands_node_is_its_own_layer_and_draws_lines_or_solid(ctx):
    """`hands` in the scene on one output, `hands.2` laid over the glass of
    another: two Ghosts, the second over its own state following the first's
    tracker, its layer at its own opacity; each has a time on the SYSTEM page;
    the second Ghost goes with a graph that no longer holds it. A hands node
    drawn as lines is its meshes' edges, in the scene and as a layer: another
    picture than the solid hands, in the same place, and the wireframe is
    off again after."""
    from hyperspace.ghost import GhostState
    from hyperspace.render import PassTimer

    r = rig(ctx, effects=())
    st2 = GhostState(on=True, alpha=0.25)
    r.ghost_states["hands.2"] = st2
    in_scene = (("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                ("scene", "output.1.image"))
    r.wiring = _wiring(*in_scene, ("hands.2", "hands.2.layer.hands"),
                       ("hands.2.layer", "output.2.hands"),
                       nodes=[{"kind": "hands", "instance": 2}])
    vs = views(ctx, S(), S())
    pics = run(ctx, r, vs, frames=PassTimer.LAG + 3)
    g2 = r.ghost_of("hands.2")
    assert g2 is not r.ghost_of("hands.1") and g2.state is st2 and g2.source is r.hands_source
    assert r.stats["in_scene"] and r.stats["layer"]
    # the glass: the second Ghost's layer at its own 0.25, not the first's 1.0
    ref = rig(ctx, effects=(), alpha=0.25)
    ref.wiring = _wiring(("shape.1", "scene.geometry"), ("hands.1", "hands.1.layer.hands"),
                         ("hands.1.layer", "output.2.hands"))
    want = run(ctx, ref, views(ctx, S(), S()))[1]
    assert pics[1].any() and np.array_equal(pics[1], want)
    if r.timer.on:
        assert {"hands.1", "scene", "hands.2.layer"} <= set(r.stats["gpu_ms"])
    assert "hands.2" not in r._graph.timed            # its time is its layer's line
    # back to one hands node: the second Ghost is released with its graph
    r.wiring = _wiring(*in_scene)
    run(ctx, r, vs, frames=1)
    assert "hands.2" not in r._ghosts

    def pic(pairs, draw):
        rr = rig(ctx, effects=())
        rr.wiring = _wiring(*pairs, nodes=[{"kind": "hands", "draw": draw}])
        return run(ctx, rr, views(ctx, S()))[0], rr

    layer_only = (("hands.1", "hands.1.layer.hands"), ("hands.1.layer", "output.1.hands"))
    hands_only = (("hands.1", "scene.geometry"), ("scene", "output.1.image"))
    for pairs, flag in ((layer_only, "layer"), (hands_only, "in_scene")):
        solid, _ = pic(pairs, "solid")
        lines, rr = pic(pairs, "lines")
        assert rr.stats[flag] and not np.array_equal(solid, lines)
        drawn = lambda p: p[..., :3].sum(axis=2) > 30          
        both = (drawn(solid) & drawn(lines)).sum()
        assert both > 0.5 * drawn(solid).sum()                 # where the hands are
        # the edges: inside a solid hand some pixels are the ground now
        assert (drawn(solid) & ~drawn(lines)).sum() > 0
    assert ctx.wireframe is False


def test_a_composite_lays_over_under_or_adds_by_its_blend(ctx):
    """By pixels, over a blue still with the shape drawn: `over` covers the
    under only where the shape draws; a scene that is the `under` (or `add`,
    `screen`) keeps the window's opaque ground; `screen` is a blend a
    composite saves and reads back. A kaleido branch into a composite's
    `under` at under alpha 0.5 is the pass run by hand, at half."""
    assert G.BLENDS == ("over", "add", "depth", "screen")
    c = G.CompositeAt(2, "screen")
    assert c.to_json() == {"kind": "composite", "instance": 2, "blend": "screen"}
    assert G.NODE_KINDS["composite"](c.to_json()) == c
    assert G.blend_words("screen") == "screened" and G.blend_words("add") == "added"
    assert G.blend_words("depth") == "depth-aware" and G.blend_words("over") == ""

    # a scene into the over, straight or through effects, clears see-through
    # and the effects between keep that ground; a scene that is the under, an
    # effect laid over nothing, or an add keeps the window's opaque ground
    from support.graph_frame import views as frame_views

    comp, kal = {"kind": "composite"}, {"kind": "effect", "file": "kaleido"}

    def built(*pairs, nodes=(comp,)):
        return G.build_graph(frame_views(1), _wiring(*pairs, nodes=list(nodes)),
                             effects=frozenset({"kaleido.1"}))

    g = built(("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
              ("scene", "composite.1.over"), ("composite.1", "output.all.image"))
    assert g.nodes["scene"].ground == 0.0
    g = built(("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
              ("scene", "kaleido.1.image"), ("kaleido.1", "composite.1.over"),
              ("composite.1", "output.all.image"), nodes=(comp, kal))
    assert g.nodes["scene"].ground == 0.0
    assert g.nodes["kaleido.1"].laid_over and g.nodes["kaleido.1"].see_through
    g = built(("shape.1", "scene.geometry"), ("channel.a", "composite.1.over"),
              ("scene", "composite.1.under"), ("composite.1", "output.all.image"))
    assert g.nodes["scene"].ground is None
    g = built(("shape.1", "scene.geometry"), ("scene", "kaleido.1.image"),
              ("kaleido.1", "output.all.image"), nodes=(kal,))
    assert g.nodes["scene"].ground is None
    assert not g.nodes["kaleido.1"].laid_over and not g.nodes["kaleido.1"].see_through
    g = built(("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
              ("scene", "composite.1.over"), ("composite.1", "output.all.image"),
              nodes=({"kind": "composite", "blend": "add"},))
    assert g.nodes["scene"].ground is None

    size = (96, 64)
    clear = np.zeros((9, 16, 4), np.uint8)

    def draw(blend, pairs, under=BLUE):
        m = faces_media(a=FacesStill(_rgba(16, 9, under)), b=FacesStill(clear))
        r = wired_renderer(ctx, m, [("shape.1", "scene.geometry"),
                                    ("composite.1", "output.all.image"), *pairs],
                           [{"kind": "composite", "blend": blend}])
        for ch in "ab":
            r.media.channels[ch].fit = 2
        return faces_draw(ctx, r, _faces(), size=size)[0]

    alone = faces_draw(ctx, wired_renderer(ctx, faces_media(a=FacesStill(_rgba(16, 9))),
                                           pairs=BASE), _faces(), size=size)[0]
    drawn = alone[..., :3].sum(axis=2) > 0
    strong = alone[..., :3].sum(axis=2) > 200
    assert strong.sum() > 100 and (~drawn).sum() > 100
    over = draw("over", [("channel.a", "composite.1.under"), ("scene", "composite.1.over")])
    blue = np.array(BLUE)
    shows_shape = (over[..., :3] != blue).any(axis=2)
    assert (over[~drawn][:, :3] == blue).all()             # the under, where nothing draws
    assert shows_shape[strong].all()                       # the shape, where it draws
    under = draw("over", [("channel.b", "composite.1.over"), ("scene", "composite.1.under")])
    assert np.array_equal(under, alone) and (under[..., 3] == 255).all()   # the opaque ground
    # add and screen keep the opaque ground too: black adds nothing
    grey = (128, 128, 128)
    pairs = [("channel.a", "composite.1.under"), ("scene", "composite.1.over")]
    for blend in ("add", "screen"):
        got = draw(blend, pairs, BLUE)
        assert (got[..., 3] == 255).all() and (got[..., 2] == 255).all(), blend
        assert np.abs(got[..., :2] - alone[..., :2]).max() <= 2, blend
    added, screened = draw("add", pairs, grey), draw("screen", pairs, grey)
    assert (screened[..., :3] <= added[..., :3]).all()
    assert (screened[..., :3] < added[..., :3])[strong].any()
    assert (screened[..., :3] >= 127).all()

    # `media.b -> kaleido.2.image`, `kaleido.2 -> composite.under`: an empty
    # shape's frame is the still, folded by the kaleidoscope at the frame's
    # size, at the composite's under alpha over the black ground
    m = faces_media(b=FacesStill(_rgba(16, 9, RED, right=BLUE)))
    m.channels["b"].fit = 2                                   # stretch: fills
    half = {"composite.1": CompositeState(under_alpha=0.5)}
    pairs = [*BASE[:1], ("scene", "composite.1.over"), ("channel.b", "kaleido.2.image"),
             ("kaleido.2", "composite.1.under"), ("composite.1", "output.all.image")]
    r = wired_renderer(ctx, m, pairs, [_instance("kaleido", 2), {"kind": "composite"}],
                       {"kaleido": 2}, {"kaleido.2": {"on": True, "mix": 1.0}})
    (got,) = faces_draw(ctx, r, _empty(nodes=half), size=size)
    assert "kaleido.2" in r.stats["effects"] and "composite.1" in r._graph.nodes
    # the reference: the same pass over the fitted still, by hand
    src = r._media_fit("b", size)
    out = ctx.texture(size, 4)
    fbo = ctx.framebuffer(color_attachments=[out])
    r.fx.run_one("kaleido.2", src, fbo, 2.0)
    ref = np.frombuffer(out.read(), np.uint8).reshape(size[1], size[0], 4)[::-1].astype(int)
    want = np.round(ref[..., :3] * 0.5)
    assert np.abs(got[..., :3] - want).max() <= 2
    straight = wired_renderer(ctx, m, [*pairs[:2], ("channel.b", "composite.1.under"),
                                       pairs[-1]], [{"kind": "composite"}])
    (plain,) = faces_draw(ctx, straight, _empty(nodes=half), size=size)
    assert np.abs(got[..., :3] - plain[..., :3]).max() > 40     # the fold shows


def test_laid_on_a_second_hands_entry_builds_its_blend_and_laid_twice_is_refused():
    """In a wired frame any hands node may have a layer, so `laid` sits on the
    entry whose layer is laid: hands 2's here (hands 1 in the scene, hands 2 the
    layer laid depth-aware), read with no note, said back on the same entry and
    built depth-aware."""
    from support.graph_frame import views as frame_views

    frame = (("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
             ("scene", "output.all.image"))
    nodes = [{"kind": "hands", "instance": 2, "laid": "depth"}]
    spec = G.read_graph(wired(*frame, nodes=nodes))
    assert spec.notes == () and spec.wired
    assert (spec.laid, spec.laid_on) == ("depth", 2)
    assert {"kind": "hands", "instance": 2, "laid": "depth"} in spec.to_json()["nodes"]
    again = G.read_graph(spec.to_json())
    assert (again.laid, again.laid_on) == ("depth", 2) and again.to_json() == spec.to_json()
    # (`laid` is hands 2's layer's own: how an output lays that layer; this
    # frame lays none, the hands are in the scene)
    g = G.build_graph(frame_views(1), spec.wiring())
    assert g.outputs[0].inputs["hands"] is None and g.outputs[0].blend == "over"
    laid = G.read_graph(wired(*frame, ("hands.2", "hands.2.layer.hands"),
                              ("hands.2.layer", "output.all.hands"), nodes=nodes))
    assert laid.notes == ()
    assert G.read_graph(laid.to_json()) == laid
    g = G.build_graph(frame_views(1), laid.wiring())
    assert g.outputs[0].inputs["hands"].name == "hands.2.layer"
    assert g.outputs[0].blend == "depth"
    with pytest.raises(G.GraphError, match="laid twice"):
        G.read_graph(wired(nodes=[{"kind": "hands", "laid": "add"},
                                  {"kind": "hands", "instance": 2, "laid": "depth"}]))


def test_a_hands_composite_wired_into_an_output_is_laid_as_its_picture(ctx):
    """A wire into `output.<n>.hands` from a node that is not a hands' layer
    (a composite: the scene with the hands laid on) is laid through the
    node, its own picture, not hands 1's Ghost, onto the output's ground;
    a presenter's hand-off carries that picture. The hands layer wired into
    two outputs' hands, one showing the run's picture and one ground, is
    laid on each once over that picture: the hands are never drawn twice."""

    sec = frame_runs.over(frame_runs.section(), ("scene", "composite.1.under"),
                          ("hands.1.layer", "composite.1.over"),
                          ("composite.1", "output.2.hands"), ("ground", "output.2.image"),
                          ("ground", "output.2.guide"), nodes=[{"kind": "composite"}])
    import _eq  # TEMP-EQ
    import old_wiredframe as OW  # TEMP-EQ

    from tools.migration import oldsection as O  # TEMP-EQ
    from tools.migration.graphmigrate import Shows as MS  # TEMP-EQ
    _eq.same(OW.wiring(O.read({"nodes": [{"kind": "composite"}], "wires": _wires(("scene", "composite.1.under"), ("hands", "composite.1.over"), ("composite.1", "output.2.hands"))}), MS(), MS(scene=False, hands=False)), sec)  # TEMP-EQ
    r = rig(ctx, effects=())
    r.wiring = G.read_graph(sec).wiring()
    a, b = run(ctx, r, views(ctx, S(), S()), frames=2)
    comp = r._graph.nodes["composite.1"]
    assert r._graph.nodes["output.2"].inputs["hands"] is comp
    assert r.stats["routes"][1] == (None, True)
    # the scene with the hands, laid opaque onto the ground: output 1's picture
    assert b.any() and np.abs(a - b).max() <= 2
    # a presenter gets the composite's picture, not hands 1's layer
    pv = View(S(), (W, H), presenter=object())
    run(ctx, r, [views(ctx, S())[0], pv], frames=1)
    assert pv.handoff.hands is not None and pv.handoff.hands is not r.ghost_of("hands.1").tex
    assert pv.handoff.hands is r._frames["composite.1"][0]

    r = rig(ctx, effects=("warp.1",))
    sec = frame_runs.over(frame_runs.section("warp.1"), ("hands.1.layer", "output.2.hands"),
                          ("hands.1.layer", "output.3.hands"), ("ground", "output.3.image"))
    r.wiring = G.read_graph(sec).wiring()
    vs = views(ctx, S(), S(), S())
    import _eq  # TEMP-EQ
    import old_wiredframe as OW  # TEMP-EQ
    from old_outputs import wired as wired_over  # TEMP-EQ
    _rr = rig(ctx, effects=("warp.1",)); _rr.wiring = _eq._wiring(wired_over(_rr, {"wires": _wires(("hands", "output.2.hands"), ("hands", "output.3.hands"))})); OW.wire_switches(_rr, S(), OW.Thru(), OW.Thru(scene=False)); _eq.same(_rr.wiring, r.wiring)  # TEMP-EQ
    g = G.build_graph([View(s, (10, 10)) for s in (S(), S(), S())], r.wiring,
                      effects=("warp.1",))
    o2, o3 = g.nodes["output.2"], g.nodes["output.3"]
    assert (o2.inputs["image"] is g.nodes["shown(warp.1)"]
            and o2.inputs["hands"] is g.nodes["hands.1.layer"])
    assert o3.inputs["image"] is None and o3.inputs["hands"] is g.nodes["hands.1.layer"]
    a, b, _ = run(ctx, r, vs, frames=2)
    assert np.array_equal(a, b)                    # the scene, the hands over: once
    assert r.stats["routes"][1:] == [("shown(warp.1)", True), (None, True)]
    assert r.stats["chain_runs"] == 1              # no copy runs


def test_the_layer_behind_a_picture_is_found_through_every_pass():
    """One walk (`graph.layers_behind`) for how a layer is laid on at an
    output and for which layer a depth composite lays: through an effect, a
    resize, a switch's inputs and a delay's write, so a layer behind a resize
    laid depth-aware is marked in the world too."""
    from hyperspace import graph as gr
    layer = gr.HandsLayer("hands.1.layer")
    layer.laid = "depth"
    resized = gr.ResizeNode("resize.1", image=layer)
    assert gr.layers_behind(resized) == [layer]
    assert gr._laid_of(resized) == "depth"
    warped = gr.Effect("warp.1", image=resized)
    assert gr.layers_behind(warped) == [layer]
    other = gr.HandsLayer("hands.2.layer")
    switch = gr.SwitchNode("switch.1", in1=warped, in3=other)
    assert gr.layers_behind(switch) == [layer, other]
    write = gr.DelayWrite("delay.1#write", "delay.1", image=switch)
    read = gr.Delay("delay.1")
    assert gr.layers_behind(read) == []                        # (no write map: unknown)
    assert gr.layers_behind(read, {"delay.1": write}) == [layer, other]
    assert gr.layers_behind(gr.ResizeNode("r2", image=None)) == []
    loop = gr.ResizeNode("loop")                                 # a cycle ends
    loop.inputs["image"] = loop
    assert gr.layers_behind(loop) == []


def test_each_composite_lays_its_under_at_its_own_alpha(ctx):
    """One channel under two composites at different partial under alphas,
    laid one over the other: each keeps its own fit (a target per
    composite), so the frame is the one with the second composite reading an
    identical copy of the channel instead."""
    pics = []
    for second in ("channel.a", "channel.b"):
        m = _media(a=Still(media_rgba(16, 9, (255, 255, 255))),
                   b=Still(media_rgba(16, 9, (255, 255, 255))))
        for c in "ab":
            m.channels[c].fit = 2
        r = _renderer(ctx, m)
        nodes = [{"kind": "composite"}, {"kind": "composite", "instance": 2},
                 {"kind": "composite", "instance": 3}]
        # (the order: composite.3 alone on All outputs, fitted first; then
        # output 2 fits composite.2's and repaints composite.3 over it)
        wires = (("channel.a", "composite.2.under"), (second, "composite.3.under"),
                 ("composite.3", "output.all.image"),
                 ("composite.2", "composite.1.under"), ("composite.3", "composite.1.over"),
                 ("composite.1", "output.2.image"))
        r.wiring = G.read_graph(_section(None, wires, nodes)).wiring()
        s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                                  "composite.2": CompositeState(under_alpha=0.75),
                                       "composite.3": CompositeState(under_alpha=0.25)})
        vs = [View(Switches(), (96, 64), target=_fbo(ctx, 96, 64)) for _ in range(2)]
        pics.append(media_draw(ctx, r, s, size=(96, 64), views=vs, frames=2))
    for one, two in zip(*pics, strict=True):
        assert np.array_equal(one, two)
    # composite.3 at its own 0.25 on output 2 (it lies opaque over its ground):
    # white x 0.25, never composite.2's 0.75 (191, the shared fit)
    assert abs(int(pics[0][1][..., 0].mean()) - 64) <= 1


def test_two_scenes_of_one_shape_pose_it_once_a_frame(ctx):
    nodes = [{"kind": "scene", "instance": 2}]
    pairs = (("shape.1", "scene.geometry"), ("shape.1", "scene.2.geometry"),
             ("scene", "output.1.image"), ("scene.2", "output.2.image"))
    r = wired_renderer(ctx, pairs=pairs, nodes=nodes)
    posed = []
    real = r.pose_shape
    r.pose_shape = lambda *a, **k: posed.append(1) or real(*a, **k)
    faced = []
    real_face = r._face_picture
    r._face_picture = lambda s, t, paint=None: faced.append(paint) or real_face(s, t, paint)
    vs = [View(Switches(), (96, 64), target=_fbo(ctx, 96, 64)) for _ in range(2)]
    for k in range(3):
        before = len(posed)
        r.draw_outputs(_faces(), 96, 64, 1.0, vs, t_now=2.0 + k / 60)
        assert len(posed) == before + 1 and r.stats["posed"] == 1
    assert ctx.error == "GL_NO_ERROR"
    a, b = (np.frombuffer(v.target.read(components=4), np.uint8) for v in vs)
    assert a.any() and np.array_equal(a, b)           # one pose, both scenes alike
    assert faced and all(p is None for p in faced)    # the plain pattern: no face pass

    wired_faces = (*pairs, ("channel.a", "kaleido.1.image"), ("kaleido.1", "shape.1.faces"))
    r = wired_renderer(ctx, faces_media(a=FacesStill(_rgba(16, 9))), wired_faces,
                       [*nodes, {"kind": "effect", "file": "kaleido"}])
    faced = []
    real_face = r._face_picture
    r._face_picture = lambda s, t, paint=None: faced.append(paint) or real_face(s, t, paint)
    r.draw_outputs(_faces(), 96, 64, 1.0, vs, t_now=2.0)
    assert faced and all(p is not None for p in faced)
