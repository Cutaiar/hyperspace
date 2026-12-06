"""The graph is keyed on the window count and the Wiring alone; mutes are read each frame."""

from __future__ import annotations

import frame_runs
import numpy as np
from support.graph_faces import Still, _faces, _fbo, _media, _px, _rgba
from support.graph_frame import views as frame_views
from support.graph_frame import wired as frame_wired
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired
from support.loadable import boot
from support.outputs import rig, run, views
from wiredframe import Shows, Thru, graph, wire_switches

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace.outputs import Switches, View
from hyperspace.view import ResizeState

from ._2 import _end, _names, _run_of, _view

S = Switches
RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
RESIZE = {"kind": "resize"}
CHANNEL_OUT = [("channel.a", "resize.1.image"), ("resize.1", "output.2.image")]


def test_the_graph_key_is_the_window_count_and_nothing_else():
    """A window's mutes, size and look are read when
    its nodes run — the key is how many windows there are."""
    a = View(S(), (10, 10))
    b = View(S(picture=False, hands=False), (999, 5), viewport=(1, 2, 3, 4), bg_alpha=0.0,
             presenter=object())
    assert G.graph_key([a]) == G.graph_key([b]) == (1,)
    assert G.graph_key([a, b]) == (2,)
    assert G.graph_key([View(S(dim=0.2, flip_x=True, flip_y=True), (1, 1))]) == G.graph_key([a])
    assert G.graph_key([]) == (0,)


def _wired_renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    """A renderer over `media` whose wiring is the wired frame `pairs` says,
    then the factory frame's six wires."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=nodes), effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def _quadrants(n=64) -> np.ndarray:
    px = _rgba(n, n, RED)
    h = n // 2
    px[:h, h:, :3] = GREEN
    px[h:, :h, :3] = BLUE
    px[h:, h:, :3] = WHITE
    return px


def test_a_mute_toggle_or_value_reuses_the_graph_and_a_new_wiring_rebuilds_it(ctx, tmp_path):
    """Frames with the same windows evaluate one Graph object; a mute, an
    effect switched on and a crop change build nothing (they are read as
    values, and the picture still changes); a wiring edit or another wiring
    builds another, the same spec landing again does not; a hot reload drops
    it; a renderer from before the graph gets one."""

    r = rig(ctx)
    assert r._graph is None
    vs = views(ctx, S(), S(hands=False))
    run(ctx, r, vs, frames=3)
    g1 = r._graph
    assert g1 is not None and g1.key == (2,)
    run(ctx, r, vs, frames=2)
    assert r._graph is g1                                   # reused
    vs[1].switches.picture = False
    run(ctx, r, vs, frames=1)
    assert r._graph is g1                                   # a mute: no rebuild
    wire_switches(r, S(), Thru())
    run(ctx, r, vs, frames=1)
    assert r._graph is not g1 and r._graph.key == (2,)
    r.on_reload()
    assert r._graph is None
    run(ctx, r, vs, frames=1)
    assert r._graph is not None
    del r._graph                                            # a renderer with no graph yet
    run(ctx, r, vs, frames=1)
    assert isinstance(r._graph, G.Graph)
    # a renderer carrying an old timer through a live reload: `end_frame`
    # took no names and the pending frames had another shape. The timer is
    # not a reload target, so the renderer drops it for a fresh one — on
    # `on_reload`, and again if one of another class turns up without it
    from hyperspace.render import PassTimer

    class OldTimer:
        on, note, freed = True, "", False

        def time(self, name):
            raise AssertionError("an old timer must never be asked")

        def end_frame(self):                          # the old signature
            raise AssertionError("an old timer must never end a frame")

        def _off(self, e):
            self.freed = True

    old = r.timer = OldTimer()
    r.on_reload()
    assert r.timer is None and old.freed
    run(ctx, r, vs, frames=2)
    assert type(r.timer) is PassTimer
    old = r.timer = OldTimer()                        # re-classed, no on_reload
    run(ctx, r, vs, frames=2)
    assert type(r.timer) is PassTimer and old.freed

    # an edit that lands a new GraphSpec builds the graph again (the graph key
    # holds the wires: they ride in the wiring), the same spec does not
    r = rig(ctx, effects=())
    run(ctx, r, views(ctx, S(), S()), frames=1)
    first = r._graph
    home = boot(tmp_path)
    home.loaded_patch.graph.attach(r)
    edit = graphview.Edit(graph=home.loaded_patch.graph, render=first)
    assert edit.wire("rout:hands.1.layer", "rin:output.2/hands") is None
    run(ctx, r, views(ctx, S(), S()), frames=1)
    assert r._graph is not first and G.Wire("hands.1.layer", "output.2.hands") in r.wiring.wires
    again = r._graph
    run(ctx, r, views(ctx, S(), S()), frames=1)
    assert r._graph is again

    # a crop change is a value, never a rebuild
    r = _wired_renderer(ctx, _media(a=Still(_quadrants())), CHANNEL_OUT, [RESIZE])
    graphs = []
    real = r._graph_for

    def spy(*a, **k):
        g = real(*a, **k)
        graphs.append(g)
        return g

    r._graph_for = spy
    s = _faces(nodes={"resize.1": ResizeState(size=2)})
    size = (64, 64)
    vs = [View(Switches(), size, target=_fbo(ctx, *size)) for _ in range(2)]
    outs = []
    for k in range(5):
        if k == 4:
            s.nodes["resize.1"].crop_w = 0.5
        r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
        assert ctx.error == "GL_NO_ERROR"
        outs.append([_px(v.target) for v in vs][1])
    assert len({id(g) for g in graphs}) == 1
    assert not np.array_equal(outs[0], outs[4])

    # a wiring that says a run builds it from its wires, in wire order; the
    # graph keys on the effect files present, so switching one on keeps the
    # graph object, and a rewire builds another. A wiring that says no run
    # has the empty one, whatever is switched on
    r = rig(ctx)
    r.wiring = frame_runs.run("acid.1", "warp.1")
    import _eq  # TEMP-EQ

    from tools.migration import oldsection as O  # TEMP-EQ
    _eq.same(O.read({"wires": [{"from": "frame", "to": "acid.1.image"}, {"from": "acid.1", "to": "warp.1.image"}, {"from": "warp.1", "to": "fx.image"}]}).wiring(), r.wiring)  # TEMP-EQ
    vs = views(ctx, S())
    run(ctx, r, vs, frames=1)
    g = r._graph
    assert set(g.effects) == set(r.fx.state.specs) and len(g.effects) >= 12
    assert _run_of(g, _end(g)) == ["acid.1", "warp.1"] == list(g.run)
    r.fx.state.values["acid.1"]["on"] = True
    run(ctx, r, vs, frames=1)
    assert r._graph is g
    r.wiring = frame_runs.run("warp.1")
    run(ctx, r, vs, frames=1)
    assert r._graph is not g and _run_of(r._graph, _end(r._graph)) == ["warp.1"]
    # no run said: the empty run, whatever is on
    r = rig(ctx)
    r.wiring = frame_runs.run()
    run(ctx, r, vs, frames=1)
    g = r._graph
    assert _run_of(g, _end(g)) == [] and g.run == ()
    r.fx.state.values["acid.1"]["on"] = True
    run(ctx, r, vs, frames=1)
    assert r._graph is g and _run_of(g, _end(g)) == [] and not r.stats["fx_on"]


def _section(keys=None, wires=(("scene", "output.all.image"),), nodes=()):
    d = {"frame": "wired", "nodes": list(nodes),
         "wires": [{"from": a, "to": b} for a, b in wires]}
    if keys is not None:
        d["keys"] = keys
    return d


def test_a_hands_mute_strips_only_the_chain_that_window_alone_reads():
    """A hands composite heading one output is told that window (`mute_hands`)
    — keyed (the composite, the layer, both) or not; a composite a delay also
    records (or any reader outside the window's chain) keeps its hands, so
    one window's mute never reaches another's picture."""
    g = graph([Shows(through=True), Shows(picture=False, through=True)],
              frame_runs.section(trail=3), effects=("fade.1", "trail.1"))
    import _eq  # TEMP-EQ
    import old_wiredframe as OW  # TEMP-EQ

    from tools.migration.graphmigrate import Shows as MS  # TEMP-EQ
    _eq.same(OW.wiring(None, MS(through=True), MS(scene=False, through=True), look="trail"), __import__("wiredframe").wiring(frame_runs.section(trail=3), Shows(through=True), Shows(picture=False, through=True)))  # TEMP-EQ
    _eq.same(OW.wiring(None, MS(hands=False)), __import__("wiredframe").wiring(None, Shows(hands=False)))  # TEMP-EQ
    _eq.same(OW.wiring(None, MS(scene=False, hands=False)), __import__("wiredframe").wiring(None, Shows(picture=False, hands=False)))  # TEMP-EQ
    assert _names(g) == ["pattern.1", "shape.1", "hands.1", "scene", "scene(cover)", "hands.1.layer",
                         "delay.1", "trail.1", "matte.1", "cut.1", "cut.2", "composite.3", "composite.1",
                         "shown(composite.1)", "composite.2", "shown(composite.2)", "fade.1",
                         "fade.1(key)", "resize.1", "delay.1(write)", "output.1", "output.2"]
    assert g.nodes["composite.3"].inputs == {"under": g.nodes["scene"],
                                             "over": g.nodes["cut.2"], "depth": None}
    assert g.nodes["composite.1"].inputs == {"under": g.nodes["composite.3"],
                                           "over": g.nodes["hands.1.layer"], "depth": None}
    assert g.nodes["composite.2"].inputs == {"under": None, "over": g.nodes["hands.1.layer"],
                                             "depth": None}
    assert g.nodes["composite.2"].blend == "over"
    assert g.nodes["composite.1"].mute_hands == (0,)
    assert g.nodes["composite.2"].mute_hands == (1,)
    # each output's image port is its end; through, the hands go before the
    # effects, so no layer over
    o1, o2 = g.nodes["output.1"], g.nodes["output.2"]
    assert o1.inputs["image"] is g.nodes["shown(composite.1)"] and o1.inputs["hands"] is None
    assert o2.inputs["image"] is g.nodes["shown(composite.2)"] and o2.inputs["hands"] is None
    assert o1.inputs["readout"] is o2.inputs["readout"] is g.nodes["hands.1.layer"]
    # an output wired to show no hands: nothing wired to its ports (the layer
    # is All outputs' still, and a window wired to nothing shows its ground)
    g = graph([Shows(hands=False)])
    assert g.nodes["output.1"].inputs["hands"] is g.nodes["output.1"].inputs["readout"] is None
    g = graph([Shows(picture=False, hands=False)])
    assert g.nodes["output.1"].inputs == {"image": None, "hands": None, "readout": None,
                                          "depth": None}
    # nothing wired at all: the outputs and nothing else
    g = G.build_graph([_view()], G.read_graph({"frame": "wired"}).wiring())
    assert _names(g) == ["output.1"]

    d = [{"kind": "composite"}, {"kind": "delay"}]
    shared = frame_wired(("shape.1", "scene.geometry"), ("composite.1", "delay.1.image"),
                   ("scene", "composite.1.under"), ("hands.1.layer", "composite.1.over"),
                   ("composite.1", "output.2.image"),
                   ("delay.1", "output.all.image"), nodes=d)
    g = G.build_graph(frame_views(2), G.read_graph(shared).wiring())
    assert g.nodes["composite.1"].mute_hands == ()
    alone = frame_wired(("shape.1", "scene.geometry"), ("scene", "delay.1.image"),
                  ("scene", "composite.1.under"), ("hands.1.layer", "composite.1.over"),
                  ("composite.1", "output.2.image"),
                  ("delay.1", "output.all.image"), nodes=d)
    g = G.build_graph(frame_views(2), G.read_graph(alone).wiring())
    assert g.nodes["composite.1"].mute_hands == (1,)

    # a hands layer laid over the scene into one output, keyed: the mute still reaches
    wires = (("hands.1", "hands.1.layer.hands"), ("shape.1", "scene.geometry"),
             ("scene", "composite.1.under"), ("hands.1.layer", "composite.1.over"),
             ("composite.1", "output.1.image"))
    nodes = [{"kind": "composite"}, {"kind": "layer"}]
    for keys in (None, ["composite.1"], ["hands.1.layer"], ["composite.1", "hands.1.layer"]):
        spec = G.read_graph(_section(keys, wires, nodes))
        g = G.build_graph([View(Switches(), (64, 48))], spec.wiring())
        (comp,) = [n for n in g.order if isinstance(n, G.Composite)]
        assert comp.mute_hands == (0,), keys
