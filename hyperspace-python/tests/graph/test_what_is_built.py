"""WYSIWYG: only the nodes a drawn wire reaches are built; the empty frame
is the outputs, black; generators run unfed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.graph_faces import Still, _draw, _empty, _media, _renderer, _rgba
from support.graph_frame import views
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.outputs import Switches, View
from tools.migration import oldsection as O
from tools.migration.graphmigrate import wired_wiring

RUN = ("frame", "fx.image")
ACID2 = {"kind": "effect", "file": "acid", "instance": 2}


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def test_the_empty_frame_builds_only_the_outputs_and_an_unwired_wiring_is_refused():
    g = G.build_graph(views(), None)
    assert g.order and all(isinstance(n, G.Output) for n in g.order)
    g = G.build_graph(views(), G.EMPTY)
    assert g.order and all(isinstance(n, G.Output) for n in g.order)
    g = G.build_graph(views(), G.read_graph(G.read_graph({"frame": "wired"}).to_json()).wiring())
    assert g.order and all(isinstance(n, G.Output) for n in g.order)
    g = G.build_graph(views(), G.read_graph(wired(("shape.1", "scene.geometry"))).wiring())
    assert all(isinstance(n, G.Output) for n in g.order)
    assert g.run == ()
    with pytest.raises(ValueError):
        G.build_graph(views(), G.Wiring())


def test_reach_runs_back_from_the_outputs_and_a_delay_only_once_read():
    assert G.reaches(G.read_graph(wired(("shape.1", "scene.geometry")))) == frozenset()
    assert G.reaches(G.read_graph(wired(("shape.1", "scene.geometry"),
                                        ("scene", "output.all.image")))) == {"shape.1", "scene"}
    # (the delay keeps the pictures; a delay nothing reads records nothing)
    d = [{"kind": "delay"}]
    assert G.reaches(G.read_graph(wired(("shape.1", "scene.geometry"),
                                        ("scene", "delay.1.image"), nodes=d))) == frozenset()
    assert G.reaches(G.read_graph(wired(("shape.1", "scene.geometry"),
                                        ("scene", "delay.1.image"),
                                        ("delay.1", "output.all.image"), nodes=d))) == {
        "shape.1", "scene", "delay.1"}
    faces = [("channel.a", "pattern.1.media"), ("shape.1", "scene.geometry"),
             ("scene", "output.1.image")]
    # (the faces read the pattern by a wire, never by name)
    assert {"pattern.1", "channel.a"}.isdisjoint(G.reaches(G.read_graph(wired(*faces))))
    got = G.reaches(G.read_graph(wired(*faces, ("pattern.1", "shape.1.faces"))))
    assert {"pattern.1", "channel.a", "shape.1", "scene"} <= got
    got = G.reaches(G.read_graph(wired(*faces, ("channel.b", "shape.1.faces"))))
    assert "pattern.1" not in got and "channel.a" not in got and "channel.b" in got
    # a delay's input is reached only once the delay is
    assert "channel.a" not in G.reaches(G.read_graph(wired(("channel.a", "delay.1.image"),
                                                            nodes=d)))
    assert {"delay.1", "channel.a"} <= G.reaches(G.read_graph(wired(
        ("channel.a", "delay.1.image"), ("delay.1", "output.all.image"), nodes=d)))
    # the same through the unwired words
    spec = O.read(section(RUN, ("scene", "delay.1.image"), nodes=d))
    assert "delay.1" not in O.reaches(spec)
    assert G.Wire("scene", "delay.1.image") not in spec.wiring().wires
    spec = O.read(section(RUN, ("scene", "delay.1.image"), ("delay.1", "output.2.image"),
                          nodes=d))
    assert {"delay.1", "scene"} <= O.reaches(spec)
    assert {G.Wire("scene", "delay.1.image"), G.Wire("delay.1", "output.2.image")} <= set(
        spec.wiring().wires)
    # a branch to the faces reaches
    spec = O.read(section(("media.a", "acid.2.image"), ("acid.2", "tripcolour.2.image"),
                          ("tripcolour.2", "shape.faces")))
    assert not spec.notes
    assert O.reaches(spec) >= {"media.a", "acid.2", "tripcolour.2"}


def _built(g, name):
    return name in g.nodes or any(getattr(n, "effect", None) == name for n in g.nodes.values())


@pytest.mark.parametrize("node, name, port, pin, kind, dormant", [
    (ACID2, "acid.2", "acid.2.image", "acid.2", G.Effect, "wire its input"),
    ({"kind": "switch"}, "switch.1", "switch.1.in1", "switch.1", G.SwitchNode, None),
    ({"kind": "resize"}, "resize.1", "resize.1.image", "resize.1", G.ResizeNode, "wire its input"),
    ({"kind": "matte"}, "matte.1", "matte.1.image", "matte.1", G.MatteNode, "wire its input"),
    ({"kind": "segment"}, "segment.1", "segment.1.image", "segment.1.fg", G.SegmentNode,
     "wire its image"),
    ({"kind": "cut"}, "cut.1", "cut.1.image", "cut.1", G.CutNode, "wire its image"),
])
def test_an_unreached_node_is_never_built_or_run(node, name, port, pin, kind, dormant, request):
    vs = [View(Switches(), (64, 48)) for _ in range(2)]
    fed = port.removeprefix(name + ".")

    def graph_of(*pairs):
        spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=[node]))
        assert not spec.notes, spec.notes
        return spec, G.build_graph(vs, spec.wiring(), ("acid.2",))

    def none_built(g):
        # no node of the kind, nor its promoted picture or its pins
        return not _built(g, name) and not [n for n in g.nodes.values() if isinstance(n, kind)] \
            and not [n for n in g.nodes if n.startswith((name + "(", name + "."))]

    # unreached: the wire is kept, with no note, and there is no node
    spec, g = graph_of(("channel.a", port))
    assert name not in G.reaches(spec)
    assert G.Wire("channel.a", port) in spec.wires
    assert none_built(g) and not [n for n in g.nodes if n.startswith("channel.")]
    # reached and fed: built, reading the channel
    spec, g = graph_of(("channel.a", port), (pin, "output.2.image"))
    assert _built(g, name)
    assert isinstance(g.nodes[name], kind)
    assert g.nodes[name].inputs[fed] is g.nodes["channel.a"]
    if name == "cut.1":
        assert g.nodes["cut.1"].inputs["mask"] is None        # a cut with no mask is built
    # reached but fed by nothing: not built, dormant in words
    spec, g = graph_of((pin, "output.2.image"))
    if dormant is not None:
        assert none_built(g)
        assert g.dormant[name] == f"{name} is fed by nothing here: {dormant}"
    else:
        assert name not in g.dormant

    if name == "acid.2":
        # nothing runs for it, and no channel is read for it, while acid beside it runs
        ctx = request.getfixturevalue("ctx")
        r = _renderer(ctx, _media(a=Still(_rgba(16, 9))),
                      [("channel.a", "acid.2.image"), ("scene", "acid.1.image"),
                       ("acid.1", "output.1.image")],
                      [node, {"kind": "effect", "file": "acid"}], {"acid": 2},
                      {"acid.2": {"on": True, "mix": 1.0}, "acid.1": {"on": True}})
        _draw(ctx, r, _empty(), frames=2)
        assert "acid.2" not in r.stats["effects"] and "acid.1" in r.stats["effects"]
        assert "acid.2" not in {getattr(n, "effect", None) for n in r._graph.nodes.values()}
        assert not [n for n in r._graph.nodes if n.startswith("channel.")]


def test_a_generator_placed_alone_draws_and_every_reader_agrees_it_runs_unfed(ctx):
    specs = FxState().specs
    # colour has no input port; mandel has one and says GENERATOR; acid is neither
    assert "image" not in G.effect_ports("colour")[1] and "image" in G.effect_ports("mandel")[1]
    generators, plain = ("colour.1", "mandel.1"), "acid.1"
    for name in generators:
        assert G.runs_unfed(name) and G.Effect.generates(SimpleNamespace(effect=name), None)
        assert G.runs_unfed(f"{name[:-2]}.2")
    assert not G.runs_unfed(plain)
    assert not G.Effect.generates(SimpleNamespace(effect=plain), None)
    assert G.generators_of(FxState()) >= set(generators) and plain not in G.generators_of(
        FxState())

    for name in (*generators, plain):
        spec = G.read_graph(wired(*FACTORY_FRAME, (name, "output.2.image"),
                                  nodes=[{"kind": "effect", "file": name[:-2]}]),
                            effects=set(specs))
        assert spec.notes == ()
        g = G.build_graph([View(Switches(), (64, 48)) for _ in range(2)],
                          wired_wiring(spec.wiring()), (name,))
        if name in generators:
            assert _built(g, name) and name not in G.unfed(spec) | G.hungry(spec)
        else:
            assert not _built(g, name)
            assert name in G.unfed(spec) and name in G.hungry(spec)
            assert "fed by nothing" in g.dormant[name]

    # drawn: a generator alone paints, a plain effect does not
    for name, draws in (("colour.1", True), (plain, False)):
        r = _renderer(ctx, None, [(name, "output.1.image")],
                      [{"kind": "effect", "file": name[:-2]}], None,
                      {name: {"on": True, "mix": 1.0}})
        px = _draw(ctx, r, _empty())[0]
        assert name in r.stats["effects"] if draws else name not in r.stats["effects"]
        assert bool(px[..., :3].max() > 0) == draws
