"""The loadable patch's bus cuts: what is saved, how a window port resolves, and the undo."""

from __future__ import annotations

from hyperspace import graph as G


def test_a_show_with_every_cable_standing_writes_no_meta():
    """The environment as it ships writes nothing (a factory show's file is as it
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
    wires = [G.Wire("composite.1", "output.all.image"), G.Wire("hands.1.layer", "output.all.hands"),
             G.Wire("scene", "output.1.image")]
    # (and the depth the hands are laid against, the fourth port)
    assert G.window_ports(wires, 1) == {"image": wires[2], "hands": wires[1], "guide": None,
                                        "depth": None}
    assert G.window_ports(wires, 2) == {"image": wires[0], "hands": wires[1], "guide": None,
                                        "depth": None}
    cut = G.BusCuts().cutting(G.bus_wire(2, "image")).cutting(G.bus_wire(1, "image"))
    assert G.window_ports(wires, 2, cut)["image"] is None
    assert G.window_ports(wires, 1, cut)["image"] == wires[2]   # its own wire stands
    assert G.is_bus(G.bus_wire(3, "guide"))
    assert not G.is_bus(G.Wire("output.all.image", "output.1.hands"))
    assert not G.is_bus(G.Wire("composite.1", "output.1.image"))


def test_an_undo_puts_a_cut_bus_cable_back(tmp_path):
    """A cut is one undo step of the app's (`undo.push(…, load=True)`, the
    library's marks; the cuts are the loadable patch's): undone, the cable
    stands again."""
    from support.graph_edit import free_rig
    from support.undo import settle

    rig, e, _ = free_rig(tmp_path, ("scene", "output.all.image"), undo_rig=True)
    e.loaded_patch = rig.loaded_patch
    assert e.unwire("rout:output.all.image", "rin:output.1/image") is None
    assert rig.loaded_patch.bus.cut == {G.bus_wire(1, "image")}
    settle(rig)
    assert len(rig.undo.stack) == 1 and rig.undo.undo()
    assert rig.loaded_patch.bus == G.BusCuts()
