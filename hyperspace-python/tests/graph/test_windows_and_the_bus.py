"""A window's ports resolve once: its own wire, else the bus cable, else its ground."""

from __future__ import annotations

from types import SimpleNamespace as NS

from support.graph_wires import _fixture
from support.outputs import rig as gl_rig
from support.outputs import run, views
from support.outputs import wired as wired_of
from wiredframe import Shows, graph

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace.outputs import Switches, View
from tools.migration import oldsection as O
from tools.migration.graphmigrate import wired_wiring

S = Switches
FILES = {"warp", "acid", "palette", "kaleido"}
RUN = ("warp", "acid", "acid.2", "palette")


def _views(*sw):
    return [View(s, (10, 10)) for s in sw]


def _wires(*pairs) -> list[dict]:
    return [{"from": a, "to": b} for a, b in pairs]


def test_a_window_port_is_its_own_wire_else_the_bus_cable_else_nothing(monkeypatch):
    """`window_ports`: a loadable patch's wire into the port takes it (the bus
    cable is then not read); with none, All outputs' wire into the same port
    while the bus cable stands; cut, nothing. A cloud's wire is no bus cable,
    and a wire to a window this frame lacks is dormant, in words."""
    wires = [G.Wire("lookback", "output.all.image"), G.Wire("hands.1.layer", "output.all.hands"),
             G.Wire("scene", "output.1.image")]
    assert G.window_ports(wires, 1) == {"image": wires[2], "hands": wires[1], "guide": None,
                                        "depth": None}
    assert G.window_ports(wires, 2) == {"image": wires[0], "hands": wires[1], "guide": None,
                                        "depth": None}
    cut = G.BusCuts().cutting(G.bus_wire(2, "image")).cutting(G.bus_wire(1, "image"))
    assert G.window_ports(wires, 2, cut)["image"] is None
    assert G.window_ports(wires, 1, cut)["image"] == wires[2]   # its own wire stands
    """`output.<n>.image` takes the wired picture whatever the output's
    state (an end of its own, `Shown`; its through hands and their guide
    gone with the picture they were in); `.hands` lays the wired layer
    over (and its guide); an output no wire names is exactly the frame's
    without the wires — the window's mutes, the meta controller's, not the look's."""
    shows = [Shows(), Shows(through=True), Shows(scene=False), Shows()]
    plain = graph(shows, effects=RUN)
    section = {"nodes": [{"kind": "effect", "file": "acid", "instance": 2}],
               "wires": _wires(("history", "acid.2.image"), ("acid.2", "output.2.image"),
                               ("hands", "output.4.hands"))}
    assert O.read(section, effects=FILES).notes == ()
    g = graph(shows, section, effects=RUN)
    o2, o4 = g.nodes["output.2"], g.nodes["output.4"]
    end = o2.inputs["image"]
    assert isinstance(end, G.Shown) and end.inputs["image"] is g.nodes["acid.2"]
    # (the old words' look-back is off — the history is its picture)
    assert g.nodes["acid.2"].inputs["image"] is g.nodes["scene"]
    assert g.nodes["acid.2"].placed == "wire" and "acid.2" in g.placed_names
    assert o2.inputs["hands"] is None and o2.inputs["readout"] is None
    assert "lookback(capture)" not in g.nodes                 # (none drawn)
    assert (o4.inputs["hands"] is g.nodes["hands.1.layer"]
            and o4.inputs["readout"] is g.nodes["hands.1.layer"])
    # output 4 had scene + hands over already: its hands are the layer either way
    assert plain.nodes["output.4"].inputs["hands"] is plain.nodes["hands.1.layer"]
    for name in ("output.1", "output.3"):                    # no wire names them
        assert repr(g.nodes[name]) == repr(plain.nodes[name])
    # acid.2 runs nowhere else: not in the run
    assert "acid.2" not in g.run
    # the hands of hands 2 over output 2 alone, hands 1 in the scene
    spec = G.read_graph(_fixture("hands-glass-only")["graph"])
    g = graph([Shows(), Shows(), Shows(scene=False)], spec)
    assert g.nodes["output.2"].inputs["hands"] is g.nodes["hands.2.layer"]
    assert g.nodes["output.1"].inputs["hands"] is None       # the scene holds hands 1
    assert g.nodes["output.3"].inputs["hands"] is g.nodes["hands.2.layer"]   # its state
    # a wire on a node the built graph lacks is dormant, in words (an output
    # this Mac has not open, in the wired frame's names)
    g = G.build_graph(_views(S()), wired_wiring(O.read(
        {"wires": _wires(("hands", "output.3.hands"))}).wiring()))
    assert g.dormant == {"hands.1.layer → output.3.hands":
                         "wire hands.1.layer → output.3.hands — no output 3 this frame"}
    # a loadable patch load never writes a mute: the windows' switches are as they were
    vs = _views(S(), S(picture=False))
    G.build_graph(vs, wired_wiring(O.read(section, effects=FILES).wiring()), effects=RUN)
    assert [v.switches for v in vs] == [S(), S(picture=False)]
    cuts = NS(has=lambda w: True, cutting=lambda w: None)
    monkeypatch.setattr(graphview, "_bus_cuts", lambda edit: cuts)
    monkeypatch.setattr(graphview, "_doc", lambda edit: {})
    monkeypatch.setattr(graphview, "_land", lambda e, d, label, said, bus_cuts: said)
    cloud = G.Wire("cloud", "scene.geometry")
    assert not G.is_fixture_wire(cloud) and O.is_old_cloud_wire(cloud)
    bus = G.Wire("output.all.image", "output.1.image")
    assert G.is_fixture_wire(bus) and not O.is_old_cloud_wire(bus)
    assert graphview._cut_bus(None, bus) == f"cut the bus cable {bus}"


def test_a_wired_window_shows_its_picture_and_no_other_window_moves(ctx):
    """With warp on: the history wired into output 2's picture shows the
    frame with no effect (byte for byte the chain-less rig's), output 1 is
    byte for byte the default graph's; the chain ran once (for output 1),
    and output 2's route is its own end. Hands 2's layer wired to output 2's
    hands alone lays on output 2 only, output 1 showing no layer."""
    import numpy as np

    from hyperspace.ghost import GhostState

    def frame(effects, section):
        r = gl_rig(ctx, effects=effects, hands=False)
        if section is not None:          # (the rig's run kept)
            r.wiring = wired_wiring(wired_of(r, section))
        return r, run(ctx, r, views(ctx, S(), S()), frames=2)

    r, (a1, a2) = frame(("warp.1",), {"wires": _wires(("history", "output.2.image"))})
    _, (b1, _) = frame(("warp.1",), None)
    _, (c1, _) = frame((), None)
    assert np.array_equal(a1, b1) and np.array_equal(a2, c1) and not np.array_equal(a1, a2)
    assert r.stats["chain_runs"] == 1 and r.stats["routes"][1] == ("shown(scene)", False)
    assert r.stats["routes"][0] == ("shown(warp.1)", False)

    # `hands-glass-only`: ghost in the scene, ghost.2 the layer, wired to
    # output 2's hands only — output 2 is output 1 plus hands 2 laid over
    # where its layer covers; output 1 shows no layer.
    r = gl_rig(ctx, effects=())
    r.ghost_states["hands.2"] = GhostState(on=True)
    r.wiring = wired_wiring(G.read_graph(_fixture("hands-glass-only")["graph"]).wiring())
    a, b = run(ctx, r, views(ctx, S(), S()), frames=2)
    g2 = r.ghost_of("hands.2")
    assert r._graph.nodes["output.2"].inputs["hands"] is r._graph.nodes["hands.2.layer"]
    differ = (a != b).any(axis=2)
    assert differ.any()
    (shown1, over1), (shown2, over2) = r.stats["routes"]
    assert shown1 == shown2 and (over1, over2) == (False, True)
    assert g2.tex is not None


def test_the_windows_a_section_wires_are_asked_for():
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "output.4.image"}]})
    assert graphview.wanted_windows(spec, G.BusCuts().cutting(G.bus_wire(6, "hands"))) == [4, 6]
    assert graphview.wanted_windows(spec) == [4]
    assert "Output 4" in graphview.WINDOW_WANTED.format(n=4)
