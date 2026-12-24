"""Any picture node dropped on a picture cable is spliced in; several inlets
ask; a source takes the cable over."""

from __future__ import annotations

from types import SimpleNamespace as NS

import frame_runs
import pytest
from support.graph_edit import _section, free_rig, panel_edit
from support.graphview import views
from support.loadable import put
from support.local_client import with_client
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.undo import boot as undo_boot
from support.undo import settle

from hyperspace import graph as G
from hyperspace import graphview, learn, ui_client, ui_graph, ui_graph_layout, ui_routing
from hyperspace.graphmodel import row_key
from hyperspace.library import Marks
from hyperspace.outputs import Switches
from hyperspace.routing import Binding

from ._5 import (
    FRAME0,
    PLACES,
    RUN,
    cable_mid,
    centre_on,
    drag_rig,
    drag_to,
    free_node_rig,
    node_box,
    run_of,
    two_cable_rig,
    wires_of,
    zoom_out,
)


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _edit(rig, devs=None):
    table = rig.router.table
    view = graphview.build(table, rig.reg, rig.router, devs, None, None)
    return graphview.Edit(table, rig.reg, rig.router, view), view


def _free_param(rig, *, centred=None):
    """A modulatable continuous param nothing performs (centred on zero
    or not, as `learn.centred_target` says)."""
    from hyperspace.params import Kind
    table = rig.router.table
    for p in rig.reg:
        if (ui_routing.route_target(p) and not p.alias and p.kind is Kind.CONTINUOUS
                and not p.integer
                and table.owner(p.id) is None and not table.routes_to(p.id)
                and (centred is None or learn.centred_target(p) == centred)):
            return p
    raise AssertionError("no free param")


def _cables(view, kind="route"):
    return [c for c in view.cables if c.kind == kind]


def test_cable_nearness_follows_the_drawn_curve_nearest_first():
    # the drop test is the widget's curve: a point on the bezier between two
    # pins is near, one on the straight chord where the curve is not is not,
    # and a cable into the dropped node itself is passed over
    view = graphview.View(cables=[graphview.VCable("c", "out:a", "mod:x", kind="route")],
                          pins={"out:a": ("n1", "a"), "mod:x": ("n2", "x")})
    pins = {"out:a": (0.0, 0.0), "mod:x": (300.0, 200.0)}
    mid = ui_graph_layout.bezier(pins["out:a"], pins["mod:x"])[8]
    assert ui_graph_layout.cable_near(view, pins, mid) is view.cables[0]
    assert ui_graph_layout.cable_near(view, pins, (40.0, 80.0)) is None
    assert ui_graph_layout.cable_near(view, pins, mid, skip=("n2",)) is None

    # a wire drawn to a collapsed node's stub is found where it is drawn: by
    # the ends the page drew it between, its own pin not being on the canvas
    stubbed = {"out:a": pins["out:a"], graphview.stub_in("n2"): pins["mod:x"]}
    assert ui_graph_layout.cable_near(view, stubbed, mid) is None
    drawn = {"c": ("out:a", graphview.stub_in("n2"))}
    assert [c.id for _, c in ui_graph_layout.cables_near(view, stubbed, mid, ends=drawn)] == ["c"]

    # a dragged node over cables: each within `NEAR` of its centre - or, given
    # its size, through its box - with its distance from the centre, nearest
    # first; one outside the box is not under it
    view = graphview.View(cables=[graphview.VCable("low", "out:a", "mod:x", kind="route"),
                                  graphview.VCable("high", "out:b", "mod:y", kind="route"),
                                  graphview.VCable("far", "out:c", "mod:z", kind="route")],
                          pins={"out:a": ("n1", "a"), "mod:x": ("n2", "x"),
                                "out:b": ("n1", "b"), "mod:y": ("n2", "y"),
                                "out:c": ("n1", "c"), "mod:z": ("n2", "z")})
    pins = {"out:a": (0.0, 8.0), "mod:x": (400.0, 8.0),
            "out:b": (0.0, -3.0), "mod:y": (400.0, -3.0),
            "out:c": (0.0, 300.0), "mod:z": (400.0, 300.0)}
    under = ui_graph_layout.cables_near(view, pins, (200.0, 0.0))
    assert [c.id for _, c in under] == ["high", "low"]
    assert [round(d) for d, _ in under] == [3, 8]
    pins["out:a"], pins["mod:x"] = (0.0, 40.0), (400.0, 40.0)    # out of reach of the centre
    assert [c.id for _, c in ui_graph_layout.cables_near(view, pins, (200.0, 0.0))] == ["high"]
    boxed = ui_graph_layout.cables_near(view, pins, (200.0, 0.0), size=(100.0, 60.0))
    assert [c.id for _, c in boxed] == ["high", "low"]          # the box reaches it


def test_a_free_effect_let_go_on_a_cable_is_inserted_and_a_wired_one_moves_with_the_lift_key(
        rig, monkeypatch, tmp_path):
    # a free effect (`wobble.2`: in the section, no cable in or out) let go on
    # the canvas over the cable `scene -> output.all.image` is inserted into
    # it; one let go over nothing stays where it is
    put(rig.lib.home, "Free", graph=frame_runs.as_saved(_section(
        *FRAME0, ("scene", "output.all.image"),
        nodes=[{"kind": "effect", "file": "wobble", "instance": 2}])))
    rig.lib.load("loadable", "Free")
    gs = rig.lib.loaded_patch.graph
    rig.deck.renderer = NS(_graph=G.build_graph(views(Switches()), gs.spec.wiring(),
                                                   effects=("wobble", "wobble.2")))
    frame(rig.panel, "graph")
    st = ui_graph._state(rig.panel)
    view = st["view"]
    assert view.node("render:wobble.2").faint and view.node("render:frame") is None
    cable = next(c for c in view.cables
                 if (c.src_port, c.dst_port) == ("rout:scene", "rin:output.all/image"))
    st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
    st["pin_xy"].update({graphview.stub_out("render:scene"): (0.0, 0.0),
                         graphview.stub_in("render:output.all"): (400.0, 0.0)})
    assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:wobble.2", (900.0, 900.0))) is None
    assert G.run_back(gs.spec, "output.all.image") == ()
    assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:wobble.2", (200.0, 0.0))) is cable
    assert G.run_back(gs.spec, "output.all.image") == ("wobble.2.slot.1",)

    # `scene -> acid -> wobble -> output.all`: acid placed onto the cable
    # `wobble -> output.all.image` is one landing, one undo step: the run is
    # wobble, acid
    r2, e, pushed = free_rig(tmp_path, ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "wobble.1.slot.1.image"),
                             ("wobble.1.slot.1", "output.all.image"))
    assert e.place_effect(("wobble.1.slot.1", "output.all.image"), "acid.1") is None
    assert run_of(r2) == ("wobble.1", "acid.1")
    assert pushed == ["move acid.1 onto wobble.1.slot.1 → output.all.image"]
    assert e.place_effect(("wobble.1.slot.1", "acid.1.slot.1.image"), "acid.1") == "acid.1 is on that cable already"

    # an effect already wired (`acid` in `scene -> acid -> wobble -> output.all`)
    # let go on another picture cable is moved there in one undo step with the
    # lift key; let go on its own cables, or on nothing, it stays where it is
    from hyperspace import undo as undo_mod
    put(rig.lib.home, "Run", graph=frame_runs.as_saved(_section(
        ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "wobble.1.slot.1.image"), ("wobble.1.slot.1", "output.all.image"))))
    rig.lib.load("loadable", "Run")
    gs = rig.lib.loaded_patch.graph
    rig.deck.renderer = NS(_graph=G.build_graph(views(Switches()), gs.spec.wiring(),
                                                   effects=("acid.1", "wobble.1")))
    frame(rig.panel, "graph")
    st = ui_graph._state(rig.panel)
    view = st["view"]
    u = undo_mod.Undo(rig.reg, rig.router.table, marks=Marks(rig.lib))
    undo_mod.install(u)
    try:
        xy = {"render:scene": 0.0, "render:acid.1": 300.0, "render:wobble.1": 600.0,
              "render:output.all": 900.0}
        st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
        for nid, x in xy.items():
            st["pin_xy"][graphview.stub_out(nid)] = (x + 100.0, 0.0)
            st["pin_xy"][graphview.stub_in(nid)] = (x, 0.0)
        # on its own cables (scene -> acid, acid -> wobble), and on nothing: no change
        for at in ((200.0, 0.0), (500.0, 900.0)):
            assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:acid.1", at, lift=True)) is None
        # on another cable without the lift key: only moved on the canvas
        assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:acid.1", (800.0, 0.0))) is None
        assert G.run_back(gs.spec, "output.all.image") == ("acid.1.slot.1", "wobble.1.slot.1")
        assert u.stack == []
        cable = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
        assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:acid.1", (800.0, 0.0), lift=True)) is cable
        assert G.run_back(gs.spec, "output.all.image") == ("wobble.1.slot.1", "acid.1.slot.1")
        me = ui_client.of(rig.panel).me.id         # the command's own step, named by its client
        assert [x.label for x in u.stack] == [f"{me}: move acid.1 onto wobble.1.slot.1 → output.all.image"]
    finally:
        undo_mod.install(None)

    # the lift key on a wired pattern (wired `channel.b -> pattern.1.media`,
    # `pattern.1 -> shape.1.faces`) dragged onto `scene -> output.all.image`: out
    # of its place - its source bridged to its consumer - and spliced; without
    # the key the drag only moves it and says to hold it
    more = (("channel.b", "pattern.1.media"), ("pattern.1", "shape.1.faces"))
    _, probe = drag_rig(rig, monkeypatch, *RUN, *more,
                        layout={**PLACES, "render:pattern.1": [250, 400],
                                "render:channel.b": [-200, 400]})
    c, mid = cable_mid(rig, "rin:output.all/image")
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    c, mid = cable_mid(rig, "rin:output.all/image")
    st = ui_graph._state(rig.panel)
    pressed, lit = drag_to(rig, probe, "render:pattern.1", mid)
    assert pressed[0] == "render:pattern.1" and lit["hint"] == "over" and not lit["hot"]
    assert probe["words"].startswith("hold ⌘")
    assert wires_of(rig.lib) == {*RUN, *more}
    drag_to(rig, probe, "render:pattern.1", (mid[0], mid[1] + 260))     # off the cable again
    assert wires_of(rig.lib) == {*RUN, *more}
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    c, mid = cable_mid(rig, "rin:output.all/image")
    pressed, lit = drag_to(rig, probe, "render:pattern.1", mid, cmd=True)
    assert lit["lift"] and lit["hot"] and lit["best"] == c.id
    assert wires_of(rig.lib) == {*FRAME0, ("channel.b", "shape.1.faces"),
                                 ("scene", "pattern.1.media"), ("pattern.1", "output.all.image")}
    assert st["said"] == "pattern.1 moved: scene → pattern.1 → output.all.image"


def test_a_source_dropped_on_a_cable_takes_it_over(rig, monkeypatch, tmp_path):
    # channel a dragged onto `scene -> output.all.image` feeds the port instead,
    # the old wire gone, the scene kept, and the line says it feeds nothing now
    gs, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    assert answered(rig.panel, ui_graph.add_render(rig.panel, "channel",
                               None, (250.0, 400.0))) is None      # media > channel: channel.a
    for _ in range(60):                 # (the editor's glide to the selection, run out)
        frame(rig.panel)
    c, mid = cable_mid(rig, "rin:output.all/image")
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    c, mid = cable_mid(rig, "rin:output.all/image")
    pressed, lit = drag_to(rig, probe, "render:channel.a", mid)
    assert pressed[0] == "render:channel.a" and lit["source"] and lit["best"] == c.id
    assert probe["words"] == "let go: Channel A feeds All outputs instead of Scene"
    assert wires_of(rig.lib) == {*FRAME0, ("channel.a", "output.all.image")}
    assert st["said"] == ("channel.a feeds output.all.image instead of scene; "
                          "scene feeds nothing now")
    assert G.run_back(gs.spec, "output.all.image") == ()

    # a generator (a picture generator, no input port) takes a cable over as a
    # channel does: it feeds the port instead of what fed it, said so; its
    # inlets are its file's
    rig2, e, _pushed = free_rig(tmp_path, ("scene", "output.all.image"),
                                ("channel.a", "shape.1.faces"))
    assert graphview.insert_ports("colour.1") == ((), "colour.1.slot.1") and graphview.is_source("colour.1.slot.1")
    assert graphview.insert_ports("acid.1") == (("acid.1.slot.1.image",), "acid.1.slot.1")
    assert not graphview.is_source("acid")
    # the insert picker's path
    assert e.insert_effect(("scene", "output.all.image"), "colour") is None
    got = wires_of(rig2)
    assert ("colour.1.slot.1", "output.all.image") in got and ("scene", "output.all.image") not in got
    assert not [w for w in got if w[1].startswith("colour.")]
    assert e.said.startswith("colour.1 feeds output.all.image instead of scene")
    # the scene, its last wire out gone, stays on the canvas unwired, kept by
    # its entry
    spec = rig2.loaded_patch.graph.spec
    assert "scene" in graphview.frame_names(spec)
    assert not [w for w in got if w[0] == "scene"]
    # a drop of the one already there onto another cable
    assert e.place_node(("channel.a", "shape.1.faces"), "colour.1") is None
    got = wires_of(rig2)
    assert ("colour.1.slot.1", "shape.1.faces") in got and ("channel.a", "shape.1.faces") not in got
    assert not [w for w in got if w[1].startswith("colour.")]


def test_a_drop_with_several_choices_asks_and_wires_only_the_pick(rig, monkeypatch):
    # an effect let go with its centre equally near two picture cables is put on
    # neither: a chooser opens naming both, and the one picked takes it
    st, view, gs = two_cable_rig(rig)
    # the two cables drawn over each other: a tie under the centre
    st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
    st["pin_xy"][graphview.stub_out("render:acid.1")] = (0.0, 0.0)
    st["pin_xy"][graphview.stub_in("render:output.all")] = (300.0, 0.0)
    assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:wobble.2", (150.0, 0.0))) is None
    assert G.run_back(gs.spec, "output.all.image") == ("acid.1.slot.1",)
    held = st["onto"]
    assert held["node"] == "render:wobble.2" and len(held["cables"]) == 2
    words = {graphview.onto_words(view, c) for c in view.cables if c.id in held["cables"]}
    assert len(words) == 2 and all(" → " in w for w in words)
    after = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    assert answered(rig.panel, ui_graph.put_onto(rig.panel, view, "render:wobble.2", after)) is after
    assert G.run_back(gs.spec, "output.all.image") == ("acid.1.slot.1", "wobble.2.slot.1")
    assert st["onto"] is None

    # a free composite dragged onto `scene -> output.all.image`: the drag says
    # "then pick under or over", the drop opens the chooser for its inlets and
    # changes nothing; "over" picked wires it in one step
    _, probe = free_node_rig(rig, monkeypatch, {"kind": "composite"}, "render:composite.1")
    st = ui_graph._state(rig.panel)
    c, mid = cable_mid(rig, "rin:output.all/image")
    pressed, lit = drag_to(rig, probe, "render:composite.1", mid)
    assert pressed and pressed[0] == "render:composite.1"
    assert lit and lit["best"] == c.id and lit["ask"] == ("under", "over")
    assert probe["words"] == (
        "let go: Composite 1 onto Scene → All outputs, then pick under or over")
    held = st["onto"]
    assert held["node"] == "render:composite.1" and held["inlets"] == ("under", "over")
    assert held["cables"] == [c.id]
    assert wires_of(rig.lib) == set(RUN)        # nothing until the pick
    view = st["view"]
    assert answered(rig.panel, ui_graph.put_onto(rig.panel, view, "render:composite.1", c, "over")) is c
    assert wires_of(rig.lib) == {*FRAME0, ("scene", "composite.1.over"),
                                 ("composite.1", "output.all.image")}
    assert st["said"] == ("composite.1 moved: scene → composite.1 over → output.all.image; "
                          "composite.1 under is open")
    assert st["onto"] is None

    # the other inlet: "under" picked wires the composite's under
    _, probe = free_node_rig(rig, monkeypatch, {"kind": "composite"}, "render:composite.1")
    st = ui_graph._state(rig.panel)
    c, mid = cable_mid(rig, "rin:output.all/image")
    drag_to(rig, probe, "render:composite.1", mid)
    assert st["onto"] and st["onto"]["inlets"] == ("under", "over")
    assert answered(rig.panel, ui_graph.put_onto(rig.panel, st["view"], "render:composite.1", c, "under")) is c
    assert wires_of(rig.lib) == {*FRAME0, ("scene", "composite.1.under"),
                                 ("composite.1", "output.all.image")}
    assert st["said"].endswith("; composite.1 over is open")
    # a free switch asks between in1 ... in8, and the one picked takes the
    # picture; the line says the rest are open
    _, probe = free_node_rig(rig, monkeypatch, {"kind": "switch"}, "render:switch.1")
    st = ui_graph._state(rig.panel)
    c, mid = cable_mid(rig, "rin:output.all/image")
    _, lit = drag_to(rig, probe, "render:switch.1", mid)
    assert lit["ask"] == G.SWITCH_PORTS
    assert probe["words"].endswith(", then pick in1 … in8")
    assert st["onto"]["inlets"] == G.SWITCH_PORTS
    assert answered(rig.panel, ui_graph.put_onto(rig.panel, st["view"], "render:switch.1", c, "in3")) is c
    assert wires_of(rig.lib) == {*FRAME0, ("scene", "switch.1.in3"),
                                 ("switch.1", "output.all.image")}
    assert st["said"] == ("switch.1 moved: scene → switch.1 in3 → output.all.image; "
                          "switch.1 in1 … in8 are open")


def test_a_drop_that_cannot_splice_is_refused_in_words_and_dims_nothing(rig, monkeypatch):
    # a picture node over a value cable, a modifier over a picture cable, a free
    # effect over the meta controller's bus cable: each refused in its words,
    # each cable cold while the node is dragged
    st, view, _ = two_cable_rig(rig)
    out = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    # a value cable under wobble.2
    val = next(c for c in view.cables if c.type == graphview.VALUE)
    st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
    st["pin_xy"][val.src_port] = (0.0, 500.0)
    st["pin_xy"][val.dst_port] = (400.0, 500.0)
    plan = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (200.0, 500.0))
    assert plan["best"] is None and plan["refused"][val.id] == ui_graph.PICTURE_ON_VALUE.format(
        node="wobble 2")
    assert val.id in plan["cold"] and out.id not in plan["cold"]
    # the bus cable All outputs -> output 1
    bus = next(c for c in view.cables if c.dst_port == "rin:output.1/image")
    st["pin_xy"][graphview.stub_in("render:output.1")] = (1000.0, 0.0)
    plan = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (850.0, 0.0))
    assert plan["best"] is None and bus.id in plan["cold"]
    assert plan["refused"][bus.id] == graphview.BUS_NO_EFFECT.format(
        wire="output.all.image → output.1.image")
    # a modifier over the picture cable
    answered(rig.panel, ui_graph.add_modifier(rig.panel, "smooth", (0.0, 0.0)))
    frame(rig.panel, "graph")
    st = ui_graph._state(rig.panel)
    view = st["view"]
    st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
    st["pin_xy"] = {graphview.stub_out("render:acid.1"): (0.0, 0.0),
                    graphview.stub_in("render:output.all"): (300.0, 0.0)}
    mod = next(n for n in view.nodes if n.kind == "modifier")
    out = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    plan = ui_graph.onto_plan(rig.panel, view, mod.id, (150.0, 0.0))
    assert plan["best"] is None and plan["refused"][out.id] == ui_graph.MOD_ON_PICTURE
    assert out.id in plan["cold"]

    # the shape dragged over the picture cable: not hot (nothing dims, every
    # cable cold), the words say it makes geometry, and nothing changes; a
    # matte says it makes a mask
    _, probe = drag_rig(rig, monkeypatch, *RUN, nodes=[{"kind": "matte"}],
                        layout={**PLACES, "render:shape.1": [250, 400], "render:matte.1": [650, 400]})
    c, mid = cable_mid(rig, "rin:output.all/image")
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    c, mid = cable_mid(rig, "rin:output.all/image")
    st = ui_graph._state(rig.panel)
    pressed, lit = drag_to(rig, probe, "render:shape.1", mid)
    assert pressed[0] == "render:shape.1" and not lit["hot"] and lit["best"] is None
    assert lit["refused"][c.id] == graphview.GEOMETRY_NODE.format(label="Shape 1")
    assert probe["words"] == lit["refused"][c.id]
    assert {x.id for x in st["view"].cables} <= lit["cold"]
    assert wires_of(rig.lib) == set(RUN)
    c, mid = cable_mid(rig, "rin:output.all/image")
    pressed, lit = drag_to(rig, probe, "render:matte.1", mid)
    assert lit["refused"][c.id] == graphview.MASK_NODE.format(label="Matte 1")
    assert wires_of(rig.lib) == set(RUN)

    # acid switched off: its node stays on the canvas, quiet, on its own two
    # cables — nothing is drawn in its place
    gs, probe = drag_rig(rig, monkeypatch, *FRAME0, ("scene", "acid.1.slot.1.image"),
                         ("acid.1.slot.1", "output.all.image"),
                         nodes=[{"kind": "effect", "file": "wobble", "instance": 2}],
                         on=(), layout={**PLACES, "render:wobble.2": [250, 400],
                                        "render:acid.1": [300, -300]})
    st = ui_graph._state(rig.panel)
    acid = st["view"].node("render:acid.1")
    assert acid.off and not acid.idle and ui_graph.drawn_node(st, acid)
    assert "throughs" not in st
    assert {(c.src_port, c.dst_port) for c in st["view"].cables if c.kind == "render"} >= {
        ("rout:scene", "rin:acid.1.slot.1/image"), ("rout:acid.1.slot.1", "rin:output.all/image")}
    assert G.run_back(gs.spec, "output.all.image") == ("acid.1.slot.1",)

    # every inlet `INSERT_PORTS` names is a picture port of its kind, and every
    # outlet makes a picture; every picture-making kind the canvas draws is
    # either in the table or refused in words by `drop_refusal`
    for kind, (ins, out) in graphview.INSERT_PORTS.items():
        k = "slot" if kind == "effect" else kind     # (an effect splices by its slot 1)
        assert all(G.WIRED_TAKES[k][p] == G.IMAGE for p in ins), kind
        assert (G.WIRED_MAKES[k] if not out else G.SEGMENT_PINS[out]) == G.IMAGE, kind
    pins = (*G.SEGMENT_PINS, "cover", G.DEPTH_PORT, "relief", "echo")    # a pin is its node's
    for kind in G.WIRED_MAKES:
        if kind in graphview.INSERT_PORTS or kind in pins:
            continue
        name = {"output": "output.1", "layer": "hands.1.layer", "guide": "hands.1.guide"}.get(
            kind, f"{kind}.1" if kind in (*G.ID_RULE_KINDS, "hands") else kind)
        assert graphview.kind_of(name) == kind and graphview.drop_refusal(name), kind


@pytest.mark.slow
@pytest.mark.parametrize("notches", [0, 12, 24])
def test_the_drag_lights_the_cable_the_drop_will_land_on_at_any_zoom(rig, monkeypatch, notches):
    # `onto_plan` is what the drag lights and what the drop does
    st, view, gs = two_cable_rig(rig)
    into = next(c for c in view.cables if c.dst_port == "rin:acid.1.slot.1/image")
    out = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    free = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (500.0, 0.0))
    assert free["best"] == out.id and free["lit"] == [out.id] and not free["lift"]
    # a box across both cables lights both; the one nearest the centre is it
    both = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (420.0, 60.0), (400.0, 160.0))
    assert both["best"] == out.id and set(both["lit"]) == {out.id, into.id}
    assert ui_graph.drag_words(view, free).startswith("let go: ")
    assert free["hot"]                      # a free node: its border says a drop can land
    # over nothing: still hot, nothing lit, nothing said
    away = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (500.0, 900.0))
    assert away["hot"] and away["best"] is None and ui_graph.drag_words(view, away) == ""
    # acid, wired, without the lift key: not hot, and taught it from the drag's
    # start - here over only its own cable
    own = ui_graph.onto_plan(rig.panel, view, "render:acid.1", (200.0, 0.0))
    assert not own["hot"] and own["hint"] == "away" and own["best"] is None
    assert "hold ⌘ to lift" in ui_graph.drag_words(view, own)
    assert ui_graph.onto_plan(rig.panel, view, "render:acid.1", (200.0, 0.0), lift=True)["hot"]
    # wobble.2 wired in after acid; acid over wobble.2's cable to the output
    assert answered(rig.panel, ui_graph.put_onto(rig.panel, view, "render:wobble.2", out)) is out
    frame(rig.panel, "graph")
    view = st["view"]
    st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
    st["pin_xy"][graphview.stub_out("render:wobble.2")] = (800.0, 0.0)
    st["pin_xy"][graphview.stub_in("render:wobble.2")] = (700.0, 0.0)
    st["pin_xy"][graphview.stub_in("render:output.all")] = (1000.0, 0.0)
    last = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    still = ui_graph.onto_plan(rig.panel, view, "render:acid.1", (900.0, 0.0))
    assert still["hint"] == "over" and still["best"] is None and not still["lit"]
    assert "hold ⌘" in ui_graph.drag_words(view, still)
    assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:acid.1", (900.0, 0.0))) is None
    assert G.run_back(gs.spec, "output.all.image") == ("acid.1.slot.1", "wobble.2.slot.1")
    lifted = ui_graph.onto_plan(rig.panel, view, "render:acid.1", (900.0, 0.0), lift=True)
    assert lifted["lift"] and lifted["best"] == last.id
    assert "out of its chain" in ui_graph.drag_words(view, lifted)
    assert answered(rig.panel, ui_graph.dropped(rig.panel, view, "render:acid.1", (900.0, 0.0), lift=True)) is last
    assert G.run_back(gs.spec, "output.all.image") == ("wobble.2.slot.1", "acid.1.slot.1")
    # a geometry cable under a free effect: refused, in words
    frame(rig.panel, "graph")
    view = st["view"]
    geo = next(c for c in view.cables if c.type == graphview.GEOMETRY)
    st["curves"].clear()        # the pins are placed by hand: no stroke of the last frame's
    st["pin_xy"][geo.src_port] = (0.0, 500.0)
    st["pin_xy"][geo.dst_port] = (400.0, 500.0)
    no = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (200.0, 500.0))
    if no is not None:                      # (wobble.2 is wired now: a lift asks)
        assert no["best"] is None
    no = ui_graph.onto_plan(rig.panel, view, "render:wobble.2", (200.0, 500.0), lift=True)
    assert no["best"] is None and geo.id in no["refused"] and ui_graph.drag_words(view, no)

    # acid expanded (its port pins drawn), collapsed again and the canvas
    # panned: `pin_xy` holds only the pins drawn this frame, so the stale port
    # pin never stands in for the drawn stub
    drag_rig(rig, monkeypatch, *FRAME0, ("scene", "acid.1.slot.1.image"),
             ("acid.1.slot.1", "output.all.image"), layout=PLACES)
    st = ui_graph._state(rig.panel)
    assert graphview.stub_out("render:acid.1") in st["pin_xy"] and "rout:acid.1.slot.1" not in st["pin_xy"]
    ui_graph.toggle_open(st, "render:acid.1")
    for _ in range(3):
        frame(rig.panel)
    assert "rout:acid.1.slot.1" in st["pin_xy"]
    ui_graph.toggle_open(st, "render:acid.1")
    px, py = st["pan"]
    st["pan"] = (px + 300, py + 250)
    for _ in range(3):
        frame(rig.panel)
    assert "rout:acid.1.slot.1" not in st["pin_xy"] and graphview.stub_out("render:acid.1") in st["pin_xy"]

    # a free wobble.2 dragged so its box's edge just reaches the cable, at zoom
    # 1 and zoomed out: the cable the drag lit is the one the drop lands in
    gs, probe = free_node_rig(rig, monkeypatch, {"kind": "effect", "file": "wobble",
                                                 "instance": 2}, "render:wobble.2")
    if notches:
        zoom_out(rig, probe, notches)
    c, mid = cable_mid(rig, "rin:output.all/image")
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    c, mid = cable_mid(rig, "rin:output.all/image")
    assert (probe["zoom"] > 2.5) == bool(notches)
    _, (_, sy) = node_box(rig, "render:wobble.2")
    # the box's top edge a hair under the wire: a drop by its box, not its centre
    reach = ui_graph_layout.drop_reach(probe["zoom"])
    pressed, lit = drag_to(rig, probe, "render:wobble.2", (mid[0], mid[1] + sy / 2 + reach * 0.5))
    assert pressed[0] == "render:wobble.2"
    assert lit["best"] == c.id, (lit, probe["zoom"])
    assert G.run_back(gs.spec, "output.all.image") == ("wobble.2.slot.1",)


def test_the_cable_menu_and_place_node_insert_any_kind_by_its_table(rig, tmp_path):
    # a composite asked its inlet, then spliced where the menu opened; a delay
    # in one call; `insert_items` disables a single-instance node the section
    # has (the dream it disabled is an effect, any number of them); the effect
    # wrapper still stands
    st, view, gs = two_cable_rig(rig)
    c = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    assert answered(rig.panel, ui_graph.insert_node(rig.panel, c, "composite", at=(321.0, 654.0))) is None
    held = st["onto"]
    assert held["insert"] == ("composite", None) and held["inlets"] == ("under", "over")
    assert G.run_back(gs.spec, "output.all.image") == ("acid.1.slot.1",)       # nothing yet
    assert answered(rig.panel, ui_graph.insert_node(rig.panel, c, "composite", None, "over", (321.0, 654.0))) is None
    assert wires_of(rig.lib) >= {("acid.1.slot.1", "composite.1.over"), ("composite.1", "output.all.image")}
    assert rig.lib.loaded_patch.layout["render:composite.1"] == [321, 654]
    assert st["said"] == ("composite.1 inserted: acid.1.slot.1 → composite.1 over → output.all.image; "
                          "composite.1 under is open")
    frame(rig.panel, "graph")
    view = st["view"]
    c = next(c for c in view.cables if c.dst_port == "rin:composite.1/over")
    assert answered(rig.panel, ui_graph.insert_node(rig.panel, c, "delay", at=(1.0, 2.0))) is None
    assert wires_of(rig.lib) >= {("acid.1.slot.1", "delay.1.image"), ("delay.1", "composite.1.over")}
    e = panel_edit(rig.panel)
    assert {k: why for k, _, why in graphview.insert_items(e)}["pattern"] is None
    assert e.add_node("pattern") is None
    items = {k: why for k, _, why in graphview.insert_items(e)}
    # (any number of each: a second pattern is `pattern.2`)
    assert items["pattern"] is None and items["composite"] is None and "backdrop" not in items
    assert e.insert_node(c, "channel") == graphview.CHANNEL_INSERT
    assert e.insert_node(c, "composite") == graphview.PICK_INLET.format(
        name="composite", ports="under or over", src="acid.1.slot.1")
    assert e.insert_node(c, "switch", None, "in9") == graphview.NOT_AN_INLET.format(
        name="switch", port="in9", ports="in1 … in8")
    frame(rig.panel, "graph")
    c = next(c for c in st["view"].cables if c.dst_port == "rin:delay.1/image")
    assert answered(rig.panel, ui_graph.insert_effect(rig.panel, c, "kaleido", (5.0, 6.0))) is None
    assert {("acid.1.slot.1", "kaleido.1.slot.1.image"), ("kaleido.1.slot.1", "delay.1.image")} <= wires_of(rig.lib)

    # `Edit.place_node` on the section alone: a composite lifted out of its
    # place bridges its `under` to its consumer and keeps its `over`; a segment
    # goes in by its `fg` pin; a source lifted says what lost its feed; a node
    # on the cable already, a kind that never splices and an inlet it has not
    # are refused in words; the effect wrappers stand
    rig2, e, pushed = free_rig(
        tmp_path, ("scene", "composite.1.under"), ("channel.c", "composite.1.over"),
        ("composite.1", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image"), ("channel.a", "pattern.1.media"),
        nodes=[{"kind": "composite"}])
    assert e.place_node(("acid.1.slot.1", "output.all.image"), "composite.1") == graphview.PICK_INLET.format(
        name="composite.1", ports="under or over", src="acid.1.slot.1")
    assert e.place_node(("acid.1.slot.1", "output.all.image"), "composite.1", "between") == \
        graphview.NOT_AN_INLET.format(name="composite.1", port="between", ports="under, over")
    assert e.place_node(("composite.1", "acid.1.slot.1.image"), "composite.1", "under") == \
        "composite.1 is on that cable already"
    assert e.place_node(("acid.1.slot.1", "output.all.image"), "composite.1", "under") is None
    assert wires_of(rig2) == {("scene", "acid.1.slot.1.image"), ("channel.c", "composite.1.over"),
                              ("acid.1.slot.1", "composite.1.under"), ("composite.1", "output.all.image"),
                              ("channel.a", "pattern.1.media")}
    assert e.said == "composite.1 moved: acid.1.slot.1 → composite.1 under → output.all.image"
    assert pushed[-1] == "move composite.1 onto acid.1.slot.1 → output.all.image"
    # a source lifted: its old consumer loses its feed, said
    assert e.place_node(("composite.1", "output.all.image"), "channel.a") is None
    assert e.said == ("channel.a feeds output.all.image instead of composite.1; "
                      "composite.1 feeds nothing now; pattern.1.media fed by nothing now")
    assert ("channel.a", "pattern.1.media") not in wires_of(rig2)
    # a kind that never splices
    assert e.place_node(("scene", "acid.1.slot.1.image"), "shape.1") == graphview.GEOMETRY_NODE.format(
        label="Shape 1")
    assert e.place_node(("scene", "acid.1.slot.1.image"), "output.all") == \
        graphview.OUTPUT_NODE.format(label="All outputs")
    # a segment: in by image, out by fg
    assert e.add_node("segment") is None
    assert e.place_node(("scene", "acid.1.slot.1.image"), "segment.1") is None
    assert {("scene", "segment.1.image"), ("segment.1.fg", "acid.1.slot.1.image")} <= wires_of(rig2)
    # (a cable from a pin takes no drop yet)
    assert e.place_node(("segment.1.fg", "acid.1.slot.1.image"), "segment.1") == \
        graphview.NO_PICTURE_CABLE.format(wire="segment.1.fg → acid.1.slot.1.image")
    assert e.place_node(("scene", "segment.1.image"), "segment.1") == "segment.1 is on that cable already"
    # the effect wrappers stand: a `Refusal`, or None
    why = e.place_effect(("scene", "segment.1.image"), "teapot.1")
    assert isinstance(why, graphview.Refusal) and "no teapot effect" in why
    assert e.place_effect(("segment.1.fg", "acid.1.slot.1.image"), "acid.1") == \
        graphview.NO_PICTURE_CABLE.format(wire="segment.1.fg → acid.1.slot.1.image")


def test_a_modifier_dropped_on_a_route_cable_goes_in_as_one_undo_step(rig, tmp_path):
    # a modifier dropped onto a route: the route's source becomes the
    # modifier's input and its lane the route's source (the row's op and depth
    # kept, a push keeps its old source's rest)
    table, panel = rig.router.table, rig.panel
    p = _free_param(rig, centred=False)
    route = table.add(Binding("lane@analyzer:0", p.id, "position", 0.8))
    e, view = _edit(rig)
    c = next(c for c in _cables(view) if c.ref is route)
    m = e.insert_modifier(c, "smooth")
    assert m.inputs == ("lane@analyzer:0",) and route.source == m.address
    assert (route.op, route.value, route.target) == ("position", 0.8, p.id)
    _, view = _edit(rig)
    assert any(x.kind == "input" and x.ref[0].id == m.id and x.addr == "lane@analyzer:0"
               for x in view.cables)
    # on the page: a free modifier let go on the cable's curve goes in
    q = _free_param(rig, centred=False)
    push = table.add(Binding("lane@analyzer:4", q.id, "push", 0.3))
    frame(panel, "graph")
    free = rig.router.table.modifier(answered(panel, ui_graph.add_modifier(panel, "curve", at=(10, 10))))
    assert panel.library.loaded_patch.layout[free.id] == [10, 10]
    frame(panel, "graph")
    st = ui_graph._state(panel)
    view = st["view"]
    cab = next(x for x in _cables(view) if x.kind == "route" and x.ref.key == row_key(push))
    st["pin_xy"] = {cab.src_port: (0.0, 0.0), cab.dst_port: (400.0, 0.0)}
    assert answered(panel, ui_graph.dropped(panel, view, free.id, (500.0, 300.0))) is None    # off the curve
    assert push.source == "lane@analyzer:4"
    assert answered(panel, ui_graph.dropped(panel, view, free.id, (200.0, 4.0))) is cab
    assert push.source == free.address and table.modifier(free.id).inputs == ("lane@analyzer:4",)
    assert push.rest == rig.router.rest_of("lane@analyzer:4")
    # a modifier with cables is not inserted by a drop
    frame(panel, "graph")
    view = st["view"]
    assert answered(panel, ui_graph.dropped(panel, view, free.id, (200.0, 4.0))) is None
    # a desk row is no place for a modifier
    setter = next(x for x in _cables(view, "setter"))
    assert e.insert_modifier(setter, "smooth") == graphview.MOD_ONLY_ROUTE

    # one undo takes the modifier away and gives the route back its source, op,
    # value and rest (None: the source's own, every frame)
    r = undo_boot(tmp_path / "home")
    settle(r)
    table = r.table
    pid = next(p.id for p in r.reg if p.modulatable and not p.alias
               and table.owner(p.id) is None and not table.routes_to(p.id)
               and learn.centred_target(p))
    table.add(Binding("lane@analyzer:4", pid, "push", 0.3))
    settle(r)
    r.undo.clear()
    panel = with_client(NS(router=r.router, reg=r.reg, library=r.lib, midi=None))
    view = ui_graph.view_of(panel)
    c = next(c for c in _cables(view) if c.ref.target == pid)
    assert "said" in answered(panel, ui_graph.insert_modifier(panel, c, "smooth"))
    row = table.owner(pid)
    m = next(x for x in table.modifiers if x.address == row.source)
    assert row.rest == r.router.rest_of("lane@analyzer:4")
    settle(r)
    assert len(r.undo.stack) == 1 and r.undo.undo()
    assert table.modifier(m.id) is None and not table.modifiers
    row = table.owner(pid)
    assert (row.source, row.op, row.value, row.rest) == ("lane@analyzer:4", "push", 0.3, None)
