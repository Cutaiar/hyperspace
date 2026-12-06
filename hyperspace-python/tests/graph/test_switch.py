"""A switch passes only the input its select picks, makes only that branch, and never rebuilds on a move."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from built import patch
from support.faces_view import faces_view
from support.graph_faces import _draw, _faces, _fbo, _px
from support.graph_faces import _renderer as faces_renderer
from support.graph_switch import BLUE, Still, _centre, _empty, _media, _rgba

from hyperspace import graph as G
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ShapeState, SwitchState

RED, GREEN = (255, 0, 0), (0, 255, 0)
SWITCH = {"kind": "switch"}
HANDS = {"kind": "hands", "laid": "over"}
HUE = {"hueturn": 2}
HUE_ON = {"hueturn.2": {"on": True, "mix": 1.0}}

moderngl = pytest.importorskip("moderngl")


def section(*pairs, nodes=()):
    """A wired frame of `pairs` and `nodes`: the wires it says and no others."""
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def _renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    spec = G.read_graph(section(*pairs, nodes=nodes), effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def _views(ctx, size=(96, 64)):
    return [View(Switches(), size, target=_fbo(ctx, *size))]


def _frame(ctx, r, s, vs, k=0):
    size = vs[0].size
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return _px(vs[0].target)


def _eight(ctx):
    """Eight playing channels, each through its own acid (`acid.1`, `acid.2`
    … `acid.8`, all on) into `in1` … `in8`, the switch on output 1."""
    stills = {c: Still(_rgba(16, 9, (30 * i, 255 - 30 * i, 90)))
              for i, c in enumerate("abcdefgh")}
    names = [f"acid.{n}" for n in range(1, 9)]
    pairs = [(f"channel.{c}", f"{n}.image") for c, n in zip("abcdefgh", names)]
    pairs += [(n, f"switch.1.in{i}") for i, n in enumerate(names, 1)]
    pairs.append(("switch.1", "output.1.image"))
    nodes = [SWITCH, *({"kind": "effect", "file": "acid", "instance": n} for n in range(2, 9))]
    r = _renderer(ctx, _media(**stills), pairs, nodes, {"acid": 8},
                  {n: {"on": True, "mix": 1.0} for n in names})
    return r, names


def _app(media=None, view=None):
    """A registry over `view` (and `media`), the LFOs and a router, the
    library and the loadable patches, with the view state kept for the renderer."""
    import tempfile
    from pathlib import Path

    from hyperspace import lfo, loadable, routing, tempo
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.fx import FxState
    from hyperspace.library import Library
    from hyperspace.params import build_registry

    home = Path(tempfile.mkdtemp(prefix="hyperspace-switch-"))
    chain = Analyzer(Analyser())
    lib = Library(home, period=0.0)
    reg = build_registry(view, Control(chain), SimpleNamespace(chain=chain), lib.install,
                         fx=FxState(), media=media)
    clock = tempo.Clock(now=lambda: 0.0)
    lfos = lfo.LFOs(seed=1)
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    table = routing.Bindings.load(routing.bindings_path(home))
    routing.register_desk(reg, table)
    lib.attach(reg)
    router = routing.Router(reg, table)
    router.use_lfos(lfos, clock)
    loaded_patch = loadable.LoadedPatch(lib, reg, router)
    return SimpleNamespace(lib=lib, reg=reg, router=router, loaded_patch=loaded_patch, lfos=lfos,
                           clock=clock)


def _on_renderer(ctx, app, media):
    from hyperspace.render import Renderer

    r = Renderer(ctx, fx=app.reg.fx_state)
    r.ghost_of("hands.1").state.on = False
    app.loaded_patch.graph.attach(r)
    r.media = media
    return r


def test_the_switch_shows_its_selected_input_and_its_ground_when_off(ctx):
    """A switch's wires are the wiring's: the switch is one node, each wired
    input on its port, its picture on what the switch feeds; an unwired input
    is None. A red still on a, a blue on b, into `switch.1.in1` / `in2`, the
    switch into output 1's picture: the centre is red at `select` 1, blue at
    2, the black ground at off."""
    spec = G.read_graph(section(("channel.a", "switch.1.in1"), ("channel.c", "switch.1.in3"),
                                ("switch.1", "pattern.1.media"), ("pattern.1", "shape.1.faces"),
                                ("shape.1", "scene.geometry"), ("scene", "output.all.image"),
                                nodes=[SWITCH]))
    assert not spec.notes
    w = spec.wiring()
    assert G.Wire("channel.a", "switch.1.in1") in w.wires and G.Wire("switch.1", "pattern.1.media") \
        in w.wires
    g = G.build_graph([View(Switches(), (64, 48))], w)
    sw = g.nodes["switch.1"]
    assert isinstance(sw, G.SwitchNode)
    assert sw.inputs["in1"] is g.nodes["channel.a"] and sw.inputs["in3"] is g.nodes["channel.c"]
    assert sw.inputs["in2"] is None
    assert g.nodes["pattern.1"].inputs["media"] is sw

    m = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(16, 9, BLUE)))
    r = _renderer(ctx, m, [("channel.a", "switch.1.in1"), ("channel.b", "switch.1.in2"),
                           ("switch.1", "output.1.image")], [SWITCH])
    vs = _views(ctx)
    s = _empty()
    got = {}
    for k in (1, 2, 0):
        s.nodes["switch.1"] = SwitchState(k)
        got[k] = _centre(_frame(ctx, r, s, vs, k))
    assert got[1][0] > 200 and got[1][2] < 30, got[1]
    assert got[2][2] > 200 and got[2][0] < 30, got[2]
    assert got[0].max() < 5, got[0]


def test_only_the_picked_branch_is_made_and_a_move_is_no_rebuild(ctx):
    """At `select` 3 the frame runs acid.3's pass alone — the other seven
    effects run none — and only channel c is read and uploaded; `select`
    stepped 1 → 8 over eight frames is the same graph every frame, each
    frame the one effect selected running. A cut by the cover on an input
    not picked is not run, so its cover is not drawn."""
    r, names = _eight(ctx)
    vs = _views(ctx)
    s = _empty({"switch.1": 3})
    _frame(ctx, r, s, vs)
    assert r.stats["effects"] == ["acid.3"]
    assert {k for k in r._media_now if k[0] == "raw"} == {("raw", "c")}
    assert r.media_tex.uploads == 1
    _frame(ctx, r, s, vs, 1)
    assert r.stats["effects"] == ["acid.3"] and r.media_tex.uploads == 1

    r, names = _eight(ctx)
    vs = _views(ctx)
    s = _empty({"switch.1": 1})
    graphs, ran = [], []
    for k in range(1, 9):
        s.nodes["switch.1"] = SwitchState(k)
        _frame(ctx, r, s, vs, k)
        graphs.append(r._graph_for(vs))
        ran.append(list(r.stats["effects"]))
    assert all(g is graphs[0] for g in graphs)
    assert ran == [[n] for n in names]

    # a cut by the cover on input 1, a still on input 2, input 2 picked on a
    # fresh renderer: the scene behind input 1 is not run, so the cover is not
    # drawn (at the scene's 0 × 0) — input 2 shows
    r = _renderer(ctx, _media(b=Still(_rgba(16, 9, BLUE))),
                  [("shape.1", "scene.geometry"), ("pattern.1", "shape.1.faces"),
                   ("scene", "cut.1.image"), ("scene.cover", "cut.1.mask"),
                   ("cut.1", "switch.1.in1"), ("channel.b", "switch.1.in2"),
                   ("switch.1", "output.1.image")],
                  [SWITCH, {"kind": "cut"}])
    got = _centre(_frame(ctx, r, _empty({"switch.1": 2}), _views(ctx)))
    assert got[2] > 200 and got[0] < 30, got


def test_a_route_drives_select_and_goes_dormant_when_the_switch_goes(ctx):
    """An LFO's square wave routed onto `switch.1.select` (base 2, depth ¼):
    the select steps 1, 3, 1, 3 … and the output alternates between the
    red on `in1` and the blue on `in3` (the green on `in2`, the base, is
    never shown). A loadable patch with `switch.2` and an LFO route on
    `switch.2.select`; a GRAPH edit deletes `switch.2` and frames are
    drawn — nothing raises, the param is gone and the route stays in the
    table, dormant (on no param), as a route on a removed modifier does."""
    from hyperspace import graphview
    from hyperspace.lfo import SHAPES
    from hyperspace.routing import Binding

    m = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(16, 9, GREEN)),
               c=Still(_rgba(16, 9, BLUE)))
    view = faces_view(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})
    app = _app(m, view)
    doc = patch("lfo-switch", values={"switch.1.select": 2},
                graph=section(("channel.a", "switch.1.in1"),
                              ("channel.b", "switch.1.in2"), ("channel.c", "switch.1.in3"),
                              ("switch.1", "output.1.image"), nodes=[HANDS, SWITCH]))
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/5", "name": "lfo-switch", "values": {"switch.1.select": 2}, "graph": section(("channel.a", "switch.1.in1"), ("channel.b", "switch.1.in2"), ("channel.c", "switch.1.in3"), ("switch.1", "output.1.image"), nodes=[SWITCH])}, doc)  # TEMP-EQ
    app.loaded_patch.load_doc(doc)
    assert app.reg["switch.1.select"].value == 2
    one = app.lfos[0]
    one.shape, one.rate, one.depth = SHAPES.index("square"), 1.0, 1.0
    app.router.table.bindings.append(Binding("lfo:0", "switch.1.select", "push", 0.25))
    for c in "abc":                                        # the bins the load emptied
        m.assign(c, 0, f"file:/fake/{c}.png")
    m.poll(0.0, 0.0)
    r = _on_renderer(ctx, app, m)
    vs = _views(ctx)
    seen, colours = [], []
    for k in range(1, 9):
        t = k * 0.25
        app.clock.tick(t)
        app.router.modulate(None, 0.25, now=t)
        app.reg.apply()
        seen.append(app.reg["switch.1.select"].value)
        c = _centre(_frame(ctx, r, view, vs, k))
        colours.append("red" if c[0] > 200 else "blue" if c[2] > 200 else
                       "green" if c[1] > 200 else "?")
    assert set(seen) == {1, 3}, seen
    assert colours == ["red" if v == 1 else "blue" for v in seen], (seen, colours)

    m = _media(a=Still(_rgba(16, 9, RED)))
    view = faces_view(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})
    app = _app(m, view)
    doc = patch("two", values={"switch.2.select": 1},
                graph=section(("channel.a", "switch.2.in1"), ("switch.2", "output.1.image"),
                              nodes=[HANDS, {"kind": "switch", "instance": 2}]))
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/5", "name": "two", "values": {"switch.2.select": 1}, "graph": section(("channel.a", "switch.2.in1"), ("switch.2", "output.1.image"), nodes=[{"kind": "switch", "instance": 2}])}, doc)  # TEMP-EQ
    assert app.loaded_patch.load_doc(doc) == []
    route = Binding("lfo:0", "switch.2.select", "push", 0.25)
    app.router.table.bindings.append(route)
    m.assign("a", 0, "file:/fake/a.png")
    m.poll(0.0, 0.0)
    r = _on_renderer(ctx, app, m)
    vs = _views(ctx)
    _frame(ctx, r, view, vs, 0)
    e = graphview.Edit(graph=app.loaded_patch.graph)
    assert e.drop_node("switch.2") is None
    assert "switch.2.select" not in app.reg
    for k in range(1, 5):
        t = k * 0.25
        app.clock.tick(t)
        app.router.modulate(None, 0.25, now=t)
        app.reg.apply()
        _frame(ctx, r, view, vs, k)
    assert route in app.router.table.routes() and "switch.2.select" not in app.reg


def _instance(file: str, n: int) -> dict:
    return {"kind": "effect", "file": file, "instance": n}


def test_a_branch_reading_nothing_leaves_the_faces_the_pattern(ctx):
    """The channel feeding the faces has nothing (an empty
    slot), or loses its feed mid-show: the faces show the pattern that
    frame — the faces-unwired frame — never black."""
    s = _faces(mode=2)
    unwired = _draw(ctx, faces_renderer(ctx, _media()), s)[0]
    assert unwired[..., :3].max() > 40
    pairs = [("channel.a", "hueturn.2.image"), ("hueturn.2", "shape.1.faces")]
    r = faces_renderer(ctx, _media(), pairs, [_instance("hueturn", 2)], HUE, HUE_ON)
    (got,) = _draw(ctx, r, s)
    assert np.array_equal(got, unwired) and r.face_error == "" and r._pic is None
    still = Still(_rgba(16, 9))
    r = faces_renderer(ctx, _media(a=still), pairs, [_instance("hueturn", 2)], HUE, HUE_ON)
    (shown,) = _draw(ctx, r, s)
    assert not np.array_equal(shown, unwired)
    still.gone = True                                         # the feed lost
    (lost,) = _draw(ctx, r, s)
    assert np.array_equal(lost, unwired)
