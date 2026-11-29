"""Plan 36 T1 (W1, decision D1): outputs show only their own wires; All
outputs is a drawn bus.

A window's port takes its own wire, else All outputs' by the meta controller's bus
cable `output.all.<port> → output.<n>.<port>` (`graph.window_ports`) —
nothing else reaches it. The bus cuts are the loaded patch's (plan 44 D3:
`loadable.LoadedPatch.bus`, `graph.BusCuts`; plan 36 T1 kept them in the show):
every cable present by default, drawn on GRAPH as ordinary render cables,
cut and joined there, saved in the loadable patch's file under `bus`. A drag changes the one wire it lands (`render_wire`): no placement,
guide or other wire moves with it."""

from __future__ import annotations

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace.outputs import Switches, View
from hyperspace.params import Registry
from hyperspace.routing import Bindings

SIZE = (240, 150)


def _views(n: int = 2) -> list[View]:
    return [View(Switches(), SIZE) for _ in range(n)]


def _build(app, n: int = 2):
    """(the render graph the renderer would build, the canvas over it)."""
    spec = app.loaded_patch.graph.spec
    g = G.build_graph(_views(n), spec.wiring(), tuple(sorted(app.loaded_patch.graph.fx.specs))
                      if app.loaded_patch.graph.fx is not None else (), G.bus_cuts_of(app.loaded_patch))
    return g, graphview.build(Bindings(), Registry(), None, None, g, spec)


def _ports(g, n: int) -> dict[str, str | None]:
    out = g.outputs[n - 1]
    return {p: (v.name if v is not None else None)
            for p, v in (("image", out.inputs["image"]), ("hands", out.inputs["hands"]),
                         ("guide", out.inputs["readout"]))}


# ---------------------------------------------------------------- the install's repro


# ---------------------------------------------------------------- the loadable patch's bus cuts


def test_a_show_with_every_cable_standing_writes_no_meta():
    """The rig as it ships writes nothing (a factory show's file is as it
    was); a hand-edited `rig` that is not wires is left out, never an error."""
    assert G.BusCuts().to_json() == {}
    bus_cuts = G.BusCuts().cutting(G.bus_wire(2, "image")).cutting(G.bus_wire(1, "guide"))
    assert bus_cuts.to_json() == {"cut": [{"from": "output.all.guide", "to": "output.1.guide"},
                                     {"from": "output.all.image", "to": "output.2.image"}]}
    assert G.BusCuts.read(bus_cuts.to_json()) == bus_cuts
    assert G.BusCuts.read({"cut": [{"from": "x"}, 3, {"from": "a", "to": "b"},
                                    {"from": "a", "to": "b.c"}]}).cut == {G.Wire("a", "b.c")}
    assert G.BusCuts.read(None) == G.BusCuts.read([]) == G.BusCuts()


def test_a_window_port_is_its_own_wire_else_the_bus_cable_else_nothing():
    """`window_ports`, the one rule: a loadable patch's wire into the port takes it
    (the bus cable is then not read); with none, All outputs' wire into the
    same port while the bus cable stands; cut, nothing — no other fallback."""
    wires = [G.Wire("lookback", "output.all.image"), G.Wire("hands.layer", "output.all.hands"),
             G.Wire("scene", "output.1.image")]
    # (plan 36 T2: and the depth the hands are laid against, the fourth port)
    assert G.window_ports(wires, 1) == {"image": wires[2], "hands": wires[1], "guide": None,
                                        "depth": None}
    assert G.window_ports(wires, 2) == {"image": wires[0], "hands": wires[1], "guide": None,
                                        "depth": None}
    cut = G.BusCuts().cutting(G.bus_wire(2, "image")).cutting(G.bus_wire(1, "image"))
    assert G.window_ports(wires, 2, cut)["image"] is None
    assert G.window_ports(wires, 1, cut)["image"] == wires[2]   # its own wire stands
    assert G.is_bus(G.bus_wire(3, "guide"))
    assert not G.is_bus(G.Wire("output.all.image", "output.1.hands"))
    assert not G.is_bus(G.Wire("lookback", "output.1.image"))


def test_an_undo_puts_a_cut_bus_cable_back(tmp_path):
    """A cut is one undo step of the app's (`undo.push(…, load=True)`, the
    library's marks: plan 44 D3, the loadable patch's cuts): undone, the cable
    stands again."""
    from test_graph_edit import free_rig
    from test_undo import settle

    rig, e, _ = free_rig(tmp_path, ("lookback", "output.all.image"), undo_rig=True)
    e.loaded_patch = rig.loaded_patch
    assert e.unwire("rout:output.all.image", "rin:output.1/image") is None
    assert rig.loaded_patch.bus.cut == {G.bus_wire(1, "image")}
    settle(rig)
    assert len(rig.undo.stack) == 1 and rig.undo.undo()
    assert rig.loaded_patch.bus == G.BusCuts()


