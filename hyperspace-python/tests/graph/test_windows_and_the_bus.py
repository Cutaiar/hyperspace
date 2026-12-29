"""A window's ports resolve once: its own wire, else the bus cable, else its ground."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS

import frame_runs
from support.graph_wires import _fixture
from support.outputs import frame_of, run, views
from support.outputs import rig as gl_rig
from wiredframe import Shows, graph

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace.outputs import OutputDraw, Switches

S = Switches
FILES = {"warp", "acid", "palette", "kaleido"}
RUN = ("warp", "acid", "acid.2", "palette")


def _views(*sw):
    return [OutputDraw(s, (10, 10)) for s in sw]


def _wires(*pairs) -> list[dict]:
    return [{"from": a, "to": b} for a, b in pairs]


def _hands_picture(node: G.Node | None) -> bool:
    """Whether `node` is a guide or a scene drawing hands nodes alone."""
    if isinstance(node, G.HandsGuide):
        return True
    return isinstance(node, G.Scene) and bool(node.geometries()) and all(
        isinstance(x, G.Hands) for x in node.geometries())


def _laid(g: G.Graph, n: int) -> tuple[list[str], str | None]:
    """(the hands' own scenes and guides composites lay over output `n`'s
    picture, the last laid first; the picture under them, by name)."""
    node = g.nodes[f"output.{n}"].inputs["image"].inputs["image"]
    over: list[str] = []
    while isinstance(node, G.Composite) and _hands_picture(node.inputs["over"]):
        over.append(node.inputs["over"].name)
        node = node.inputs["under"]
    return over, node.name if node is not None else None


def _glass() -> G.Wiring:
    """`hands-glass-only`'s wiring, seen through its hands overlay groups."""
    doc = _fixture("hands-glass-only")
    return replace(G.read_graph(doc["graph"]).wiring(),
                   overlays=G.overlay_composites(doc["groups"]))


def test_a_window_port_is_its_own_wire_else_the_bus_cable_else_nothing(monkeypatch):
    """`window_ports`: a loadable patch's wire into the port takes it (the bus
    cable is then not read); with none, All outputs' wire into the same port
    while the bus cable stands; cut, nothing. A cloud's wire is no bus cable,
    and a wire to a window this frame lacks is dormant, in words."""
    wires = [G.Wire("composite.1", "output.all.image"), G.Wire("scene", "output.1.image")]
    assert G.window_ports(wires, 1) == {"image": wires[1]}
    assert G.window_ports(wires, 2) == {"image": wires[0]}
    cut = G.BusCuts().cutting(G.bus_wire(2, "image")).cutting(G.bus_wire(1, "image"))
    assert G.window_ports(wires, 2, cut)["image"] is None
    assert G.window_ports(wires, 1, cut)["image"] == wires[1]   # its own wire stands
    # `output.<n>.image` takes the wired picture (an end of its own,
    # `Shown`) and nothing is laid over it; an output no wire names is
    # exactly the frame's without the wires — the window's mutes, the meta
    # controller's, not the look's
    shows = [Shows(), Shows(through=True), Shows(picture=False, hands=False), Shows()]
    plain = graph(shows, effects=RUN)
    acid_2 = [{"kind": "effect", "file": "acid", "instance": 2}]
    section = frame_runs.over(frame_runs.section(), ("scene", "acid.2.slot.1.image"),
                              ("acid.2.slot.1", "output.2.image"), nodes=acid_2)
    assert G.read_graph(section, effects=FILES).notes == ()
    shown = frame_runs.over(section, ("ground", "output.3.image"))
    g = graph([Shows()] * 4, shown, effects=RUN)

    o2 = g.nodes["output.2"]
    end = o2.inputs["image"]
    assert isinstance(end, G.Shown) and end.inputs["image"] is g.nodes["acid.2.slot.1"]
    assert g.nodes["acid.2.slot.1"].inputs["image"] is g.nodes["scene"]
    assert g.nodes["acid.2.slot.1"].placed == "wire" and "acid.2" in g.placed_names
    assert o2.inputs == {"image": end}
    # output 4 shows All outputs' picture, the hands laid over it
    assert _laid(plain, 4) == (["hands.1.guide", frame_runs.HANDS_SCENE], "scene")
    for name in ("output.1", "output.3", "output.4"):        # no picture wire names them
        assert repr(g.nodes[name]) == repr(plain.nodes[name])
    assert g.nodes["output.3"].inputs == {"image": None}
    # acid.2 runs nowhere else: not in the run
    assert "acid.2" not in g.run
    # the hands of hands 2 over output 2 alone, hands 1 in the scene
    spec = G.read_graph(_fixture("hands-glass-only")["graph"])
    g = graph([Shows(), Shows(), Shows(picture=False)], spec, effects=("acid.1",))
    assert _laid(g, 2) == (["hands.1.guide", "scene.2"], "acid.1.slot.1")
    assert _laid(g, 1) == (["hands.1.guide"], "acid.1.slot.1")   # the scene holds hands 1
    # the hands over nothing: hands 2 in a scene of the window's own
    assert _laid(g, 3) == (["hands.1.guide", "scene.3"], None)
    assert g.nodes["scene.3"].geometries() == [g.nodes["hands.2"]]
    # a wire on a node the built graph lacks is dormant, in words (an output
    # this Mac has not open, in the wired frame's names)
    hands = frame_runs.HANDS_SCENE
    g = G.build_graph(_views(S()), frame_runs.wiring_of(G.read_graph(frame_runs.over(
        frame_runs.section(), (hands, "output.3.image")))))
    assert g.dormant == {f"{hands} → output.3.image":
                         f"wire {hands} → output.3.image — no output 3 this frame"}
    # a loadable patch load never writes a mute: the windows' switches are as they were
    vs = _views(S(), S(picture=False))
    G.build_graph(vs, G.read_graph(section, effects=FILES).wiring(), effects=RUN)
    assert [v.switches for v in vs] == [S(), S(picture=False)]
    cuts = NS(has=lambda w: True, cutting=lambda w: None)
    monkeypatch.setattr(graphview, "_bus_cuts", lambda edit: cuts)
    monkeypatch.setattr(graphview, "_doc", lambda edit: {})
    monkeypatch.setattr(graphview, "_land", lambda e, d, label, said, bus_cuts: said)
    cloud = G.Wire("cloud", "scene.geometry")
    assert not G.is_fixture_wire(cloud)
    bus = G.Wire("output.all.image", "output.1.image")
    assert G.is_fixture_wire(bus)
    assert graphview._cut_bus(None, bus) == f"cut the bus cable {bus}"


def test_a_wired_window_shows_its_picture_and_no_other_window_moves(ctx):
    """With warp on: the scene wired into output 2's picture shows the
    frame with no effect (byte for byte the chain-less rig's), output 1 is
    byte for byte the default graph's; the chain ran once (for output 1),
    and output 2's route is its own end. Hands 2 in a scene of their own laid
    over output 2's own picture alone show on output 2 only."""
    import numpy as np

    from hyperspace.ghost import GhostState

    def frame(effects, section):
        r = gl_rig(ctx, effects=effects, hands=False)
        if section is not None:          # (the rig's run kept)
            r.wiring = frame_runs.wiring_of(G.read_graph(frame_runs.over(frame_of(r), *section)))
        return r, run(ctx, r, views(ctx, S(), S()), frames=2)

    r, (a1, a2) = frame(("warp.1",), [("scene", "output.2.image")])
    _, (b1, _) = frame(("warp.1",), None)
    _, (c1, _) = frame((), None)
    assert np.array_equal(a1, b1) and np.array_equal(a2, c1) and not np.array_equal(a1, a2)
    assert r.stats["chain_runs"] == 1 and r.stats["routes"][1] == "shown(scene)"
    assert r.stats["routes"][0] == f"shown({frame_runs.GUIDE_OVER})"
    end = r._graph.nodes["output.1"].inputs["image"]
    assert [e.name for e in G._run_of(end.inputs["image"], r._graph.wiring.overlays)
            ] == ["warp.1.slot.1"]

    # `hands-glass-only`: hands 1 in the scene, hands 2 in a scene of its
    # own, laid over output 2's own picture only — output 2 is output 1 plus
    # hands 2 laid over where they draw; output 1 shows no hands 2.
    r = gl_rig(ctx, effects=())
    r.ghost_states["hands.2"] = GhostState(on=True)
    r.wiring = _glass()
    a, b = run(ctx, r, views(ctx, S(), S()), frames=2)
    g2 = r.ghost_of("hands.2")
    assert _laid(r._graph, 2) == (["hands.1.guide", "scene.2"], "acid.1.slot.1")
    assert _laid(r._graph, 1) == (["hands.1.guide"], "acid.1.slot.1")
    differ = (a != b).any(axis=2)
    assert differ.any()
    assert r.stats["routes"] == ["shown(composite.2)", "shown(composite.4)"]
    assert g2.now is not None and r.stats["hands"]


def test_the_windows_a_section_wires_are_asked_for():
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "output.4.image"}]})
    assert graphview.wanted_windows(spec, G.BusCuts().cutting(G.bus_wire(6, "image"))) == [4, 6]
    assert graphview.wanted_windows(spec) == [4]
    assert "Output 4" in graphview.WINDOW_WANTED.format(n=4)
