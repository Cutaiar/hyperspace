"""The canvas is the whole graph: every node and cable of the patch's section
is drawn; collapsed nodes and bundles."""

from __future__ import annotations

import itertools
import json
import time

import numpy as np
from support.graph_areas import drawn_ids
from support.graphview import stacked, views
from support.modulator_wiring import rig as wiring_rig
from support.node_desk import pick_node
from support.node_desk import rig as desk_rig  # noqa: F401
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401
from wiredframe import Shows

from hyperspace import devices, graphview, kinect, ui_fx, ui_graph
from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.outputs import Switches
from hyperspace.params import Registry
from hyperspace.routing import Binding
from tools.migration.graphmigrate import wired_wiring

from ._2 import build, every_file, node_mode_view, owner_of, pane_words, thru


def test_every_wire_of_the_section_is_a_cable_on_the_canvas():
    """Every wire of the wired frame is one `render` cable of its port's type,
    its `ref` the wire — geometry into the scene, a picture along the chain —
    and an effect on the hands' layer before an output is a node like any
    other, its cables picture cables. Nothing the render graph makes for itself
    (an end, the cover, the capture) is drawn: none is a node of the section."""
    from hyperspace.routing import Bindings
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "effect", "file": "acid",
                                                      "instance": 2}],
                         "wires": [{"from": "shape", "to": "scene.geometry"},
                                   {"from": "hands", "to": "scene.geometry"},
                                   {"from": "scene", "to": "output.all.image"},
                                   {"from": "hands.layer", "to": "acid.2.image"},
                                   {"from": "acid.2", "to": "output.1.hands"}]})
    assert not spec.notes
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()), effects=("acid.2",))
    view = graphview.build(Bindings(), Registry(), None, None, g, spec)
    wires = [c for c in view.cables if c.kind == "render" and not G.is_fixture_wire(c.ref)]
    assert [c.ref for c in wires] == list(spec.wires)
    # and the meta controller's bus cables into the ports the section
    # leaves to All outputs (its own wire takes output.1.hands)
    assert [c.ref for c in view.cables if c.kind == "render" and G.is_bus(c.ref)] == [
        G.bus_wire(1, "image"), G.bus_wire(1, "guide"), G.bus_wire(1, "depth")]
    by = {(c.ref.src, c.ref.node): c for c in wires}
    assert by[("shape", "scene")].type == by[("hands", "scene")].type == graphview.GEOMETRY
    assert by[("hands.layer", "acid.2")].type == graphview.IMAGE
    assert by[("acid.2", "output.1")].type == graphview.IMAGE
    c = by[("acid.2", "output.1")]
    assert c.src_port == "rout:acid.2" and c.dst_port == "rin:output.1/hands"
    assert not [n.id for n in view.nodes if "(" in n.id or n.id == "render:shown"]
    assert view.node("render:acid.2").kind == "render"
    assert view.node("render:output.1").kind == "output"
    # every port wired but the effect's aux, open until a wire
    # puts a second picture on it
    ports = {p.id: p for p in view.node("render:acid.2").ports}
    assert not ports.pop("rin:acid.2/aux").patched
    assert all(p.patched for p in ports.values())


def test_an_unreached_node_is_drawn_faint_never_hidden(shell_rig):  # noqa: F811
    """An effect wired from a channel into nothing (`channel.a → acid.2`) has no
    render node — it never runs — but the canvas draws it from the spec: a faint
    node saying "reaches nothing", its cable in, laid out with the media. A field
    wired only into a knob is not unreached: GRAPH draws it lit and the FX pane
    groups it with Wave, not under "reaches nothing"."""
    rig = shell_rig
    spec = G.read_graph({"frame": "wired",
                         "nodes": [{"kind": "effect", "file": "acid", "instance": 2}],
                         "wires": [{"from": "channel.a", "to": "acid.2.image"}]},
                        effects={"acid", "acid.2"})
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()), effects=("acid", "acid.2"))
    assert "acid.2" not in g.nodes
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    n = view.node("render:acid.2")
    assert n is not None and n.faint and n.area == graphview.MEDIA
    assert graphview.summary(n)[0] == graphview.REACHES_NOTHING
    assert any((c.src_port, c.dst_port) == ("rout:channel.a", "rin:acid.2/image")
               for c in view.cables if c.kind == "render")
    assert not view.node("render:channel.a").idle
    assert view.node("render:channel.a").faint            # (it reaches nothing either)

    # Line into Wave's Amount reaches what Wave reaches
    spec = G.read_graph(
        {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in ("line", "wave")],
         "wires": [{"from": a, "to": b} for a, b in (
             ("shape", "scene.geometry"), ("scene", "wave.image"), ("wave", "output.all.image"),
             ("line", "wave.amount"))]},
        effects=set(FxState().specs))
    assert "line" not in graphview.unreached(spec)
    groups = dict(ui_fx.groups(spec))
    assert "line" in groups.get("Run", []), groups
    assert "reaches nothing" not in groups


def test_the_media_area_has_one_node_per_channel_and_draws_only_what_is_wired_or_picked(
        shell_rig, monkeypatch):  # noqa: F811
    """The eight channels are eight source nodes in the media area
    (`render:channel.<c>`, kind `channel`, a picture out each, the channel's
    `media.<c>.*` params on it); a channel no cable leaves is idle, whatever its bin
    holds: not on the canvas until the picker brings it on, and Delete takes
    it off again. The backdrop is drawn only when the section wires or declares it. A
    wire from `channel.a` — into an effect's `aux` port, or under the scene as
    the backdrop — is drawn from the one `channel.a` node."""
    from hyperspace.media.channels import CHANNELS
    rig = shell_rig

    view = build(rig)
    media = [n for n in view.nodes if n.area == graphview.MEDIA]
    chans = [n for n in media if n.id.startswith("render:channel.")]
    assert [n.id for n in chans] == [f"render:channel.{c}" for c in CHANNELS]
    assert all(n.kind == "channel" and n.ports[0].id == f"rout:channel.{n.id[-1]}"
               for n in chans)
    assert owner_of(view, "media.c.jog") == "render:channel.c"
    assert view.node("render:backdrop") is None
    assert owner_of(view, "backdrop.alpha") == "group:backdrop"
    assert all(n.idle for n in chans)                       # nothing in a bin, no cable
    # a channel is outside the patch (its title is marked); a modifier or an LFO is not
    assert all(graphview.outside(n) for n in chans)
    assert not [n.id for n in view.nodes if n.kind in ("lfo", "modifier") and graphview.outside(n)]
    assert graphview.AREAS.index(graphview.MEDIA) < graphview.AREAS.index(graphview.SCENE_AREA)
    lay = graphview.layout(view, collapsed=lambda nid: True)
    assert not [n.id for n in chans if n.id in lay.nodes]
    # one brought on has a place; every area's line of idle nodes is gone
    lay = graphview.layout(view, collapsed=lambda nid: True, revealed={"render:channel.c"})
    assert [n.id for n in chans if n.id in lay.nodes] == ["render:channel.c"]
    assert not hasattr(lay, "lines")
    st = {"revealed": {"render:channel.c"}}
    c = view.node("render:channel.c")
    assert ui_graph.drawn_node(st, c) and not ui_graph.drawn_node(st, view.node("render:channel.d"))
    # Delete on it: off the canvas, nothing refused, nothing of the patch changed
    assert ui_graph.take_off(st, c) == ui_graph.OFF_CANVAS.format(label=c.label)
    assert not ui_graph.drawn_node(st, c) and ui_graph.take_off(st, c) is None
    # a bin with something in it is still idle: a channel is drawn once wired or picked
    rig.reg.media.assign("b", 0, "shared:loops/tunnel.mp4")
    assert build(rig).node("render:channel.b").idle
    # a wire from channel.a into an effect's aux, with the backdrop on a as well
    spec = G.read_graph({"frame": "wired", "wires": [
        {"from": "channel.a", "to": "backdrop.image"}, {"from": "shape", "to": "scene.geometry"},
        {"from": "scene", "to": "backdrop.scene"}, {"from": "backdrop", "to": "acid.image"},
        {"from": "channel.a", "to": "acid.aux"}, {"from": "acid", "to": "output.all.image"}]})
    assert not spec.notes
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()), effects=("acid",))
    assert {"channel.a", "channel.a(wire)"} <= set(g.nodes)
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    assert view.node("render:channel.a(wire)") is None       # one node per channel
    froms = [c for c in view.cables if c.src_port == "rout:channel.a"]
    assert {c.dst_port for c in froms} == {"rin:acid/aux", "rin:backdrop/image"}
    assert all(c.type == graphview.IMAGE for c in froms)
    assert not view.node("render:channel.a").idle
    assert view.node("render:backdrop").area == graphview.SCENE_AREA
    assert owner_of(view, "backdrop.alpha") == "render:backdrop"
    wired = next(c for c in froms if c.dst_port == "rin:acid/aux")
    assert graphview.spec_name(wired.src_port, g) == ("channel.a", None)
    assert graphview.spec_name("rout:channel.e", g) == ("channel.e", None)  # not in the graph

    # the page draws a channel's node once the picker brings it on, a filled bin or not
    rig.reg.media.assign("a", 0, "shared:x.png")
    ui_graph.pick_channel(rig.panel, "c")
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    assert "render:channel.c" in drawn_ids(rig, monkeypatch)
    assert "render:channel.a" not in drawn_ids(rig, monkeypatch)


def test_every_param_is_a_port_on_exactly_one_node(shell_rig):  # noqa: F811
    """The one table (`graphview.OWNERS`): the shape's params on `shape`, an
    effect's on its node, an output's on its output node, the hands' on their
    hands node; an LFO's knobs on that LFO; a group no render node owns on a node
    of its own. Every param port has a base and a mod pin and sits on one node
    only, its owner's. `pattern.mod.k` sit on the pattern node, a numbered
    backdrop's alpha on its own node, the new nodes in their areas."""
    from hyperspace import patterns
    from hyperspace.params import declare_switches
    from hyperspace.routing import Binding
    rig = shell_rig
    out1 = next(p.id for p in rig.reg if p.id.startswith("output.1."))
    rig.router.table.bindings.append(Binding("key:F9", out1, "toggle"))   # a setter onto it
    g = thru(stacked(("acid", "palette")), ("acid", "palette", "fade", "trail"), Shows(),
             Shows(scene=False, through=True), look="trail")
    every_file(rig)
    view = build(rig, g)
    names = {n.id for n in view.nodes}
    # (output 2's hands through are a slot of each effect over a composite,
    # on the effect's own node; no end nor `fx` is drawn — none is a node)
    assert {"render:shape", "render:acid", "render:trail", "render:delay",
            "render:output.1", "render:output.2", "render:output.all"} <= names
    assert "render:camera" not in names      # (no node of its own)
    assert not {n for n in names if n.startswith(("render:shown", "render:history"))}
    assert owner_of(view, "view.bright") == "render:shape"
    rot = next(p.id for p in rig.reg if p.group == "rot" and p.modulatable)
    assert owner_of(view, rot) == "render:shape"
    assert owner_of(view, "fx.acid.mix") == "render:acid"
    assert owner_of(view, "fx.palette.mix") == "render:palette"
    assert owner_of(view, "fx.mix") == "group:fx"            # (no pipeline end to own it)
    assert owner_of(view, "fx.trail.fade") == "render:trail"
    assert owner_of(view, "dream.mix") is None             # (no dream.* param)
    assert owner_of(view, "camera.zoom") == "render:shape"   # (its world pose: not a camera)
    assert owner_of(view, "eye.fov") == "render:scene"       # (the eye its geometries are seen through)
    assert owner_of(view, "eye.distance") == "render:scene"
    assert owner_of(view, "ghost.alpha") == "render:hands"
    assert owner_of(view, out1) == "render:output.1"
    assert owner_of(view, "lfo.1.depth") == "lfo.1"
    assert owner_of(view, "tempo.bpm") == "group:tempo"
    assert owner_of(view, "master.dyn") == "group:master"
    # no render graph: the same params fall to their groups' nodes
    bare = build(rig)
    assert owner_of(bare, "view.bright") == "group:view"
    assert owner_of(bare, "camera.zoom") == "group:camera"
    assert owner_of(bare, "eye.fov") == "group:eye"
    # every param port has a base and a mod stub, on one node only
    port = view.owner("mod:view.bright")[1]
    assert port.pins[:2] == ("base:view.bright", "mod:view.bright")
    sites: dict[str, set[str]] = {}
    for n in view.nodes:
        for p in n.ports:
            if p.param is not None:
                sites.setdefault(p.param, set()).add(n.id)
    assert sites and all(len(at) == 1 for at in sites.values()), {
        k: v for k, v in sites.items() if len(v) != 1}
    for pid, at in sites.items():
        hit = view.owner(f"mod:{pid}")
        if hit is not None:
            assert {hit[0].id} == at, pid
    # where each node's position lives
    assert graphview.home(view.node("render:shape")) == graphview.PATCH_SECTION
    assert graphview.home(view.node("render:output.1")) == graphview.META_SECTION
    # an LFO is the loadable patch's (a bank's membership is loadable patch content)
    assert graphview.home(view.node("lfo.1")) == graphview.PATCH_SECTION
    assert graphview.home(view.node(graphview.ANALYZER)) == graphview.META_SECTION
    assert graphview.home(view.node("group:tempo")) == graphview.META_SECTION

    # the face shader's inputs belong on the pattern node: every `pattern.mod.k`
    # is a param port on it, named `patterns.label(k)`, and none on the shape; a
    # route onto `pattern.mod.3` is a cable into the pattern node
    assert graphview.OWNERS["pattern"] == "pattern"
    spec = G.read_graph({"frame": "wired", "nodes": [],
                         "wires": [{"from": "shape", "to": "scene.geometry"},
                                   {"from": "pattern", "to": "shape.faces"},
                                   {"from": "scene", "to": "output.all.image"}]})
    assert not spec.notes
    if not any(b.target == "pattern.mod.3" for b in rig.router.table.bindings):
        rig.router.table.add(Binding("lane:3", "pattern.mod.3", "push", 0.5))
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()))
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    mods = [p.id for p in rig.reg if p.group == "pattern"]
    assert mods == [f"pattern.mod.{k}" for k in range(8)]
    for k, pid in enumerate(mods):
        assert owner_of(view, pid) == "render:pattern", pid
        assert view.owner(f"mod:{pid}")[1].name == patterns.label(k)
    shape = view.node("render:shape")
    assert not any(p.param in mods for p in shape.ports)
    assert owner_of(view, "view.bright") == "render:shape"
    assert owner_of(view, "view.pattern") == "render:pattern"
    cable = next(c for c in view.cables
                 if c.kind == "route" and c.ref.target == "pattern.mod.3")
    assert cable.dst_port == "mod:pattern.mod.3" and not cable.off
    assert view.owner(cable.dst_port)[0].id == "render:pattern"
    assert owner_of(build(rig), "pattern.mod.3") == "group:pattern"   # no render graph

    # a numbered backdrop's alpha is on its own node
    rule = graphview.OWNERS["backdrop"]
    assert rule("backdrop.alpha", None) == "backdrop"
    assert rule("backdrop.2.alpha", None) == "backdrop.2"

    # the new nodes sit in their areas: the pattern, a switch and the channels in
    # the media, an effect the effects', All outputs the outputs'
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "switch"}],
                         "wires": [{"from": "shape", "to": "scene.geometry"},
                                   {"from": "scene", "to": "acid.image"},
                                   {"from": "acid", "to": "output.all.image"},
                                   {"from": "channel.a", "to": "switch.in1"},
                                   {"from": "switch", "to": "pattern.media"}]},
                        effects={"acid"})
    assert not spec.notes
    declare_switches(rig.reg, ["switch"])
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()), effects=("acid",))
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    area = {n.id: n.area for n in view.nodes}
    for nid in ("render:pattern", "render:switch", "render:channel.a"):
        assert area[nid] == graphview.MEDIA, nid
    assert area["render:scene"] == graphview.SCENE_AREA
    assert area["render:acid"] == graphview.EFFECTS_AREA
    assert area["render:output.all"] == graphview.OUTPUTS_AREA
    assert "render:backdrop" not in area and "render:frame" not in area
    assert owner_of(view, "view.pattern_mix") == "render:pattern"
    assert owner_of(view, "view.media_alpha") == "render:pattern"
    assert owner_of(view, "switch.select") == "render:switch"
    assert owner_of(view, "fx.face_map") == "render:shape"
    assert owner_of(view, "view.bright") == "render:shape"
    assert view.node("render:shape").port("rin:shape/faces").type == graphview.IMAGE
    renders = {(c.src_port, c.dst_port) for c in view.cables if c.kind == "render"}
    assert ("rout:scene", "rin:acid/image") in renders
    assert ("rout:acid", "rin:output.all/image") in renders
    assert ("rout:switch", "rin:pattern/media") in renders
    assert all(c.kind != "feeds" for c in view.cables)
    # with no render graph and no section: neither the pattern nor the backdrop
    bare = build(rig)
    assert bare.node("render:pattern") is None and bare.node("render:backdrop") is None
    # names a wire uses, from the canvas's pins (the shape too)
    assert graphview.spec_name("rout:scene", g) == ("scene", None)
    assert graphview.spec_name("rin:output.all/image", g) == ("output.all.image", None)
    assert graphview.spec_name("rin:shape/faces", g) == ("shape.faces", None)
    assert graphview.spec_name("rin:backdrop/image", g) == ("backdrop.image", None)
    assert graphview.spec_name("rout:shape", g) == ("shape", None)
    assert graphview.spec_name("render:camera", g)[0] is None


def test_a_connected_kinect_is_drawn_with_no_cable(shell_rig, monkeypatch):  # noqa: F811
    """A plugged-in Kinect shows its node: its cloud is no lane, so nothing wires
    it to the loadable patch, and the default "patch only" view drew only what
    reaches the patch. Its control panel is its node's pane, so it is drawn."""
    rig = shell_rig

    class Stand:
        focal = 575.0

        def __init__(self, o):
            pass

        def open(self):
            pass

        def read(self):
            time.sleep(0.01)
            return np.full((480, 640), 2000, np.uint16), None

        def close(self):
            pass

    monkeypatch.setattr(kinect.KinectDevice.__init__, "__kwdefaults__", {"io": None, "sensor": Stand})
    reg = devices.DeviceRegistry([{"role": "room", "kind": "kinect"}], devices.Context())
    reg.open_all()
    try:
        end = time.monotonic() + 3
        while reg.get("room").status != "connected" and time.monotonic() < end:
            time.sleep(0.01)
        rig.panel.devices = reg
        for _ in range(6):
            frame(rig.panel, "graph")
        st = ui_graph._state(rig.panel)
        st["patch_only"] = True                     # the app's default (the tests' fixtures turn it off)
        for _ in range(4):
            frame(rig.panel, "graph")
        assert st["view"].spec is not None, "a loadable patch is open"
        assert "device:room" in graphview.patch_only(st["view"])
        assert "n:device:room" in st["names"].values()                   # on the canvas
    finally:
        reg.close()


def test_collapsed_ends_bundle_their_cables_and_expanding_shows_each(
        desk_rig, shell_rig, monkeypatch):  # noqa: F811
    """With an end collapsed the value cables between two nodes are one bundle,
    node-mode cables in their own bundle and never mixed with a saved row's; with
    the ends expanded each cable is drawn, and a saved bundle in the pane says to
    expand."""
    from hyperspace.routing import Binding
    rig = desk_rig
    NM = graphview.NODE_MODE
    node, params = pick_node(rig.one)
    # expanded ends: each cable drawn, no node-mode bundle
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    view = node_mode_view(rig.one, rig.devs)
    singles, bundles = graphview.wiring(view, lambda _nid: False)
    assert not [b for b in bundles if b.id.endswith("|node")]
    assert sum(1 for c, _a, _b in singles if c.kind == NM) == len(rig.nd1.rows())
    # collapsed: a mixed bundle on a collapsed node reads white, so node mode
    # never bundles with saved rows
    rig.one.table.bind(Binding("cc:*:20", params[0], "abs", layer="preset"), write=False)
    view = node_mode_view(rig.one, rig.devs)
    _, bundles = graphview.wiring(view, lambda _nid: True)
    mine = [b for b in bundles if any(c.kind == NM for c in b.cables)]
    assert mine and all(all(c.kind == NM for c in b.cables) for b in mine)
    assert all(b.id.endswith("|node") for b in mine)
    saved = [b for b in bundles if b.src == mine[0].src and b.dst == mine[0].dst
             and not b.id.endswith("|node")]
    assert saved and not any(c.kind == NM for b in saved for c in b.cables)
    assert len({b.id for b in bundles}) == len(bundles)
    assert ui_graph._bundle_colour(mine[0]) is ui_graph.KIND_COLOURS[NM]
    assert ui_graph._bundle_colour(saved[0]) is not ui_graph.KIND_COLOURS[NM]
    # a saved bundle in the pane still says expand
    other = next(b for b in bundles if not ui_graph._node_mode_roles(b))
    said = pane_words(shell_rig.panel, view, ("bundle", other), monkeypatch, rig.nd1)
    assert any(graphview.EXPAND_TO_EDIT in s for s in said)
    assert graphview.LEAVE_WORDS not in said


def test_an_expanded_nodes_cables_leave_its_own_ports_for_a_collapsed_neighbour():
    """Two collapsed nodes share one wire from stub to stub. An expanded node
    keeps each cable on its own port, ending on a collapsed neighbour's stub:
    a wire of its own, or one bundle on that port where several cables join
    the port to the same node — so an unpatched port has no wire."""
    r = wiring_rig([Binding("lfo:1", "lfo.3.rate", "position", 1.0),
                    Binding("lfo:1", "lfo.3.depth", "position", 1.0),
                    Binding("lfo:1", "lfo.4.rate", "position", 1.0)])
    view = graphview.build(r.router.table, r.reg, r.router)
    out, to3, to4 = "out:lfo:1", graphview.stub_in("lfo.3"), graphview.stub_in("lfo.4")

    def wires(*opened):
        singles, bundles = graphview.wiring(view, lambda nid: nid not in opened)
        return ({(a, b) for _c, a, b in singles},
                {(b.src_port, b.dst_port): b.count for b in bundles})

    stub = graphview.stub_out("lfo.2")
    assert wires() == (set(), {(stub, to3): 2, (stub, to4): 1})
    # the source expanded: its port's cables, merged only where they share both ends
    assert wires("lfo.2") == ({(out, to4)}, {(out, to3): 2})
    # the target expanded: each param's own wire from the collapsed source's stub
    singles, bundles = wires("lfo.3")
    assert singles == {(stub, "mod:lfo.3.rate"), (stub, "mod:lfo.3.depth")}
    assert bundles == {(stub, to4): 1}
    assert wires("lfo.2", "lfo.3", "lfo.4")[1] == {}


def test_an_expanded_node_folds_its_unpatched_ports_into_sections():
    """An expanded node draws a header for each named port group and, under a
    folded one, only its patched ports; a port in no group is always drawn.
    Unfolding a section draws the rest of it. A node whose ports are all in
    one group has no header and draws them all."""
    P = graphview.VPort
    n = graphview.VNode("n", "device", "n", ports=[
        P("out", "out", "out"),
        P("a1", "a1", "in", param="a1", group="a", patched=True), P("a2", "a2", "in", param="a2", group="a"),
        P("b1", "b1", "in", param="b1", group="b")])
    assert graphview.sections(n) == ["a", "b"]
    assert [p.id for p in graphview.visible(n)] == ["out", "a1"]
    assert [p.id for p in graphview.visible(n, {("n", "a")})] == ["out", "a1", "a2"]
    assert graphview.height(n) == (graphview.HEAD_H + graphview.BAND_AIR
                                   + graphview.ROW_H * (2 + 2))
    # a section's ports scattered among the others are drawn together, under one header
    n.ports.append(P("a3", "a3", "in", param="a3", group="a", patched=True))
    assert graphview.sections(n) == ["a", "b"]
    assert [p.id for p in graphview.visible(n)] == ["out", "a1", "a3"]
    one = graphview.VNode("m", "device", "m", ports=[P("x", "x", "in", param="x", group="a"),
                                                     P("y", "y", "in", param="y", group="a")])
    assert graphview.sections(one) == [] and len(graphview.visible(one)) == 2


def test_a_slung_wires_riser_runs_outside_its_node_and_takes_a_drop():
    """A riser leaves the pin on the pin's side of the node, clear of its edge,
    and ends on the corner pin; a point on it is on the wire for a drop."""
    out = ui_graph.riser((190.0, 40.0), (180.0, 120.0), 0.0, 200.0)
    assert out[0] == (190.0, 40.0) and out[-1] == (180.0, 120.0)
    assert {x for x, _y in out[1:3]} == {200.0 + ui_graph.RISER_OUT}
    into = ui_graph.riser((10.0, 40.0), (12.0, 120.0), 0.0, 200.0)
    assert {x for x, _y in into[1:3]} == {-ui_graph.RISER_OUT}
    view = graphview.View(cables=[graphview.VCable("c", "out:a", "mod:x", kind="route")],
                          pins={"out:a": ("n1", "a"), "mod:x": ("n2", "x")})
    pins = {"out:a": out[0], "mod:x": (-300.0, 40.0)}
    on_riser = (200.0 + ui_graph.RISER_OUT, 80.0)
    assert graphview.cable_near(view, pins, on_riser, curves={"c": out}) is view.cables[0]


def test_a_drop_where_two_wires_share_a_line_chooses_neither():
    """A patch dropped where two wires run together is for neither; where one
    runs alone, or is clearly the nearer, it is for that one."""
    a, b = graphview.VCable("a", "x", "y"), graphview.VCable("b", "x", "z")
    assert ui_graph.shared_drop([(0.0, a), (0.0, b)]) is None
    assert ui_graph.shared_drop([(0.0, a), (ui_graph.ONTO_TIE + 3.0, b)]) is a
    assert ui_graph.shared_drop([(2.0, b)]) is b


def test_a_bundles_stripes_sit_inside_its_wire_at_even_steps():
    """A bundle's stripes sit one step apart along its wire, and each has two
    sides on the wire's two edges, so none of it shows past the wire."""
    wide = 6.0
    quads = ui_graph.stripes([(0.0, 0.0), (300.0, 0.0)], wide)
    step = wide * ui_graph.STRIPE_EVERY
    assert len(quads) == round(300.0 / step)
    assert all({abs(y) for _x, y in q} == {wide / 2} for q in quads)        # on the two edges
    mids = [sum(x for x, _y in q) / 4 for q in quads]
    assert all(abs(b - a - step) < 1e-6 for a, b in itertools.pairwise(mids))
    top = sorted(x for x, y in quads[0] if y > 0)
    assert abs(top[1] - top[0] - step * ui_graph.STRIPE_PART) < 1e-6        # how much is dark


def test_a_pin_is_lit_only_while_a_drawn_wire_ends_on_it():
    """The lit pins are the ends of this frame's wires: an expanded node's
    patched ports and a collapsed node's stub, never an expanded node's stub,
    and not a port whose cable is not drawn because its other node is not."""
    r = wiring_rig([Binding("lfo:1", "lfo.3.rate", "position", 1.0),
                    Binding("lfo:1", "lfo.4.rate", "position", 1.0)])
    view = graphview.build(r.router.table, r.reg, r.router)

    def lit(opened, hidden=()):
        return set(ui_graph.lit_pins(*graphview.wiring(
            view, lambda nid: nid not in opened, shown=lambda nid: nid not in hidden)))

    assert lit({"lfo.2"}) == {"out:lfo:1", graphview.stub_in("lfo.3"), graphview.stub_in("lfo.4")}
    assert lit({"lfo.2", "lfo.3"}, hidden={"lfo.4"}) == {"out:lfo:1", "mod:lfo.3.rate"}
    assert lit({"lfo.2"}, hidden={"lfo.3", "lfo.4"}) == set()
    # a lit pin wears its wire's colour
    tints = ui_graph.lit_pins(*graphview.wiring(view, lambda nid: nid != "lfo.2"))
    assert tints["out:lfo:1"] is ui_graph.COLOURS[graphview.VALUE]


def test_every_node_starts_collapsed_and_the_state_is_saved_nowhere(shell_rig):  # noqa: F811
    """A freshly loaded patch draws every node collapsed to its title and at most
    five lines; expand all shows the real ports; saving writes no collapse
    state."""
    panel = shell_rig.panel
    panel.library.loaded_patch.new((0.0, 0.0))
    for _ in range(3):
        frame(panel, "graph")
    st = ui_graph._state(panel)
    view = st["view"]
    assert view.nodes
    assert all(ui_graph.collapsed(st, n.id) and not ui_graph.shown(st, n) for n in view.nodes)
    assert all(len(graphview.summary(n)) <= graphview.SUMMARY_LINES for n in view.nodes)
    saved = json.dumps(panel.library.loaded_patch.document("keep"), sort_keys=True, default=str)
    ui_graph.expand_all(st, view, True)
    opened = [n for n in view.nodes if ui_graph.drawn_node(st, n)]
    assert opened and all(not ui_graph.collapsed(st, n.id) for n in opened)
    assert any(ui_graph.shown(st, n) for n in opened)
    assert json.dumps(panel.library.loaded_patch.document("keep"), sort_keys=True,
                      default=str) == saved
    ui_graph.expand_all(st, view, False)
    assert all(ui_graph.collapsed(st, n.id) for n in view.nodes)
