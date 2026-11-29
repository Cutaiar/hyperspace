"""The GRAPH page (plan 28 N2): the model (graphview.py) and the page
(ui_graph.py), headless.

The model is built from the shell's rig (tests/test_ui_shell.py: the full
registry, the factory table, a scratch library on tmp_path), a render
graph built by `graph.default_graph`
(or by hand, for an effect placed off the default chain) and a device
registry of fakes. The page is drawn under the same headless imgui
context the other pages are, with the node editor's own context on it:
`imgui_node_editor` runs headless (it lays out and answers its queries
without a renderer), so the page is drawn for real, not stubbed."""

import ast
import importlib
from pathlib import Path

import pytest
from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed
from test_ui_shell import frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from wiredframe import Shows
from wiredframe import wiring as wired_for

from hyperspace import devices, graphview, ui_graph, ui_routing
from hyperspace import graph as G
from hyperspace.graphmigrate import wired_wiring
from hyperspace.outputs import Switches, View
from hyperspace.ui import PAGE_KEYS

PKG = Path(__file__).resolve().parents[1] / "hyperspace"


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _every_file(rig) -> None:
    """Every effect file's params, as before a graph landed (plan 36 T3:
    `FxState.hold(None)`) — a canvas these tests build from a render graph
    no loadable patch's section says."""
    from hyperspace.fx import declare

    st = rig.reg.fx_state
    declare(rig.reg, st, st.hold(None))


def build(rig, render_graph=None, devs=None):
    return graphview.build(rig.router.table, rig.reg, rig.router, devs, render_graph, None)


def views(*sw):
    return [View(s, (640, 360)) for s in sw]


def thru(w, effects, *shows, look: str = "off") -> G.Graph:
    """Plan 35 T4: the frame `w` draws on one window per state of `shows`
    (the retired switches as each output's wiring, `tests/wiredframe.py`:
    `Shows(through=True)` where `Switches(through=True)` was); plan 36 T4:
    its look-back as `look` says the old words had it."""
    return G.build_graph(views(*(Switches() for _ in shows)),
                         wired_wiring(wired_for(w, *shows, look=look)), effects=effects)


def stacked(effects, wiring=None) -> G.Wiring:
    """`wiring` (None: the default) with `effects` its run — those no wire
    or placement of it takes, in the order given: what the order-built
    stack ran for a wiring that said no run, and what a load lands for an
    old loadable patch with them on (plan 33 R23: a graph fixture says its run)."""
    from dataclasses import replace

    wiring = wiring if wiring is not None else G.Wiring()
    if wiring.run is not None:
        return wiring
    taken = {e.name for e in wiring.placed}
    taken |= {n for w in wiring.wires if not G.is_aux(w) for n in (w.src, w.node)
              if G.wire_node_kind(n) == "effect"}
    return replace(wiring, run=tuple(e for e in effects if e not in taken))


def owner_of(view, pid):
    hit = view.owner(f"mod:{pid}")
    return None if hit is None else hit[0].id


# ---------------------------------------------------------------- the model


def test_params_group_under_the_render_node_that_owns_them(rig):
    """The one table (`graphview.OWNERS`): the shape's params on `shape`,
    an effect's on its node (plan 90 H2: the look-back's trail's, `fx.trail.*`,
    on `trail`, where `dream.*` was on the retired `lookback`), the
    camera's on `camera`, an output's on its output node, the hands'
    (`ghost.*`) on their hands node — plan 35 V2: the nodes in the new ids,
    the params in theirs; an LFO's knobs on that LFO; a group no render
    node owns on a node of its own."""
    from hyperspace.routing import Binding
    out1 = next(p.id for p in rig.reg if p.id.startswith("output.1."))
    rig.router.table.bindings.append(Binding("key:F9", out1, "toggle"))   # a setter onto it
    g = thru(stacked(("acid", "palette")), ("acid", "palette", "fade", "trail"), Shows(),
             Shows(scene=False, through=True), look="trail")
    _every_file(rig)
    view = build(rig, g)
    names = {n.id for n in view.nodes}
    # (plan 35 T4: output 2's hands through are a slot of each effect over a
    # composite, plan 89 — on the effect's own node; plan 35 G: no end nor
    # `fx` is drawn — none is a node)
    assert {"render:shape", "render:acid", "render:trail", "render:delay",
            "render:output.1", "render:output.2", "render:output.all"} <= names
    assert "render:camera" not in names      # (2026-11-23: no node of its own: see below)
    assert not {n for n in names if n.startswith(("render:shown", "render:history"))}
    assert owner_of(view, "view.bright") == "render:shape"
    rot = next(p.id for p in rig.reg if p.group == "rot" and p.modulatable)
    assert owner_of(view, rot) == "render:shape"
    assert owner_of(view, "fx.acid.mix") == "render:acid"
    assert owner_of(view, "fx.palette.mix") == "render:palette"
    assert owner_of(view, "fx.mix") == "group:fx"            # (no pipeline end to own it)
    assert owner_of(view, "fx.trail.fade") == "render:trail"
    assert owner_of(view, "dream.mix") is None             # (plan 90 H3: no dream.* now)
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
    # every param port has a base and a mod stub
    port = view.owner("mod:view.bright")[1]
    assert port.pins[:2] == ("base:view.bright", "mod:view.bright")
    # where each node's position lives
    assert graphview.home(view.node("render:shape")) == graphview.PATCH_SECTION
    assert graphview.home(view.node("render:output.1")) == graphview.META_SECTION
    # plan 31 G1: an LFO is the loadable patch's (a bank's membership is loadable patch content)
    assert graphview.home(view.node("lfo.1")) == graphview.PATCH_SECTION
    assert graphview.home(view.node(graphview.ANALYZER)) == graphview.META_SECTION
    assert graphview.home(view.node("group:tempo")) == graphview.META_SECTION


class FakeDevice(devices.Base):
    def __init__(self, role, kind, schemes, ports, *, connected=True):
        super().__init__(role, io=object() if connected else None)
        self.kind = kind
        self.schemes = self.feeds = schemes
        self._ports = ports

    @property
    def sources(self):
        return self._ports if self.io is not None else ()


def test_the_render_graphs_edges_are_image_cables_including_a_placed_effect():
    """Plan 35 G: every wire of the wired frame is one `render` cable of its
    port's type, its `ref` the wire — geometry into the scene, a picture
    along the chain — and an effect on the hands' layer before an output
    (as plan 30's placements were) is a node like any other, its cables
    picture cables. Nothing the render graph makes for itself (an end, the
    cover, the capture) is drawn: none is a node of the section."""
    from hyperspace.params import Registry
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
    wires = [c for c in view.cables if c.kind == "render" and not G.is_bus(c.ref)]
    assert [c.ref for c in wires] == list(spec.wires)
    # plan 36 T1: and the meta controller's bus cables into the ports the section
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
    # plan 32 T7: every port wired but the effect's aux, open until a wire
    # puts a second picture on it
    ports = {p.id: p for p in view.node("render:acid.2").ports}
    assert not ports.pop("rin:acid.2/aux").patched
    assert all(p.patched for p in ports.values())


def test_graphview_imports_no_imgui():
    tree = ast.parse((PKG / "graphview.py").read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any("imgui" in m for m in names)


def test_no_plumbing_words_remain():
    """Plan 35 T5: the frame is ordinary nodes and wires, so the canvas's
    words for the old frame's own plumbing are gone, and so are the T3/T4
    bridges that drew a wired frame in plan 33's words."""
    from hyperspace import loadable, ui_graph
    for name in ("PLUMBING", "RUN_KEPT", "FEEDS", "FEEDS_NO_DELETE", "FrameNode",
                 "canvas_name", "run_end", "_with_run", "_framed", "_is_plumbing"):
        assert not hasattr(graphview, name), name
    assert not hasattr(ui_graph, "_feeds_cut")
    assert not hasattr(loadable.GraphSection, "said")
    src = (PKG / "graphview.py").read_text()
    assert "is the default graph's" not in src and "FX_NAMES" not in src


def test_the_routing_page_and_the_graph_page_show_one_table(rig):
    """One table, two views: a route added on ROUTING is a cable on the
    canvas the next frame, and gone when ROUTING deletes it."""
    frame(rig.panel, "graph")
    n0 = sum(1 for c in ui_graph._state(rig.panel)["view"].cables if c.kind == "route")
    b = ui_routing.add_route(rig.panel, "view.bright", "lane:2", 0.4)
    frame(rig.panel, "graph")
    view = ui_graph._state(rig.panel)["view"]
    assert sum(1 for c in view.cables if c.kind == "route") == n0 + 1
    assert any(c.ref is b for c in view.cables)
    rig.router.table.remove(b)
    frame(rig.panel, "graph")
    assert not any(c.ref is b for c in ui_graph._state(rig.panel)["view"].cables)


# ---------------------------------------------------------------- the page

def test_the_graph_page_sits_after_routing():
    assert PAGE_KEYS.index("graph") == PAGE_KEYS.index("routing") + 1


def _in_editor(rig, fn):
    """Run `fn` on the panel's editor context inside a frame (what a
    click on the canvas would do)."""
    st = ui_graph._state(rig.panel)
    imgui.new_frame()
    imgui.begin("probe")
    ed.set_current_editor(st["editor"])
    ed.begin("##graph", imgui.ImVec2(400, 400))
    fn()
    ed.end()
    imgui.end()
    imgui.end_frame()


def test_the_editor_context_is_made_once_kept_across_a_reload_and_destroyed_on_close(rig,
                                                                                     monkeypatch):
    """One context per panel: made on the page's first draw, kept in the
    panel's state so a hot reload of ui_graph draws on the same one (no
    second context, no leak), destroyed by `Panel.close` (quit, ⌘R) —
    twice is harmless — and made afresh if the page draws again."""
    made, gone = [], []
    real_create, real_destroy = ed.create_editor, ed.destroy_editor
    monkeypatch.setattr(ed, "create_editor", lambda cfg: made.append(cfg.settings_file)
                        or real_create(cfg))
    monkeypatch.setattr(ed, "destroy_editor", lambda c: gone.append(c) or real_destroy(c))
    assert made == []                                # no context before the panel draws
    frame(rig.panel, "view")                         # plan 49 stage 3: GRAPH is always drawn
    frame(rig.panel, "graph")
    assert made == [""]                              # the widget's settings file is off
    first = ui_graph._state(rig.panel)["editor"]
    mod = importlib.reload(ui_graph)                 # what the hot reloader does
    frame(rig.panel, "graph")
    assert made == [""] and mod._state(rig.panel)["editor"] is first
    rig.panel.close()
    rig.panel.close()
    assert gone == [first] and mod._state(rig.panel)["editor"] is None
    frame(rig.panel, "graph")
    assert len(made) == 2
    rig.panel.close()


# ---------------------------------------------------------------- review round 1


def test_an_expanded_node_pushes_its_column_down():
    """auto_layout counts a node's own expand: the node under it moves down
    by the extra port lines, never overlapping it."""
    view = graphview.View(nodes=[
        graphview.VNode("a", "lfo", "a", ports=[graphview.VPort(f"p{i}", "p", "in",
                                                                param=f"x{i}")
                                                for i in range(10)]),
        graphview.VNode("b", "lfo", "b")])
    flat = graphview.auto_layout(view)
    full = graphview.auto_layout(view, expanded=lambda nid: nid == "a")
    assert full["b"][1] - flat["b"][1] == pytest.approx(10 * graphview.ROW_H)


def _undo_rig(tmp_path):
    from test_undo import boot, settle
    r = boot(tmp_path / "home")
    settle(r)
    r.undo.clear()
    return r, settle


def test_undoing_a_load_puts_the_earlier_layout_back(tmp_path):
    """The marks carry the GRAPH page's positions: undoing a loadable patch load
    over a plain loadable patch leaves no positions and no dirt; undoing a show
    load gives the earlier show's map back, clean."""
    from hyperspace.library import LOADABLE
    r, settle = _undo_rig(tmp_path)
    lib, loaded_patch, pr = r.lib, r.loaded_patch, r.lib.install
    loaded_patch.save_as("plain")
    loaded_patch.layout["render:shape"] = [40, 80]
    loaded_patch.save_as("laid")
    lib.load(LOADABLE, "plain")
    settle(r)
    lib.load(LOADABLE, "laid")
    settle(r)
    assert loaded_patch.layout == {"render:shape": [40, 80]}
    assert r.undo.undo()
    assert lib.current(LOADABLE) == "plain"
    assert loaded_patch.layout == {} and not lib.is_dirty(LOADABLE)
    # the show
    pr.save("show-plain")
    pr.layout["lfo.1"] = [0, 10]
    pr.save("show-laid")
    pr.load("show-plain")
    settle(r)
    assert pr.layout == {} and not pr.is_dirty()
    r.meta_undo.clear()
    pr.load("show-laid")
    settle(r)
    assert pr.layout == {"lfo.1": [0, 10]}
    assert r.meta_undo.undo()                         # a show: the meta controller's (plan 44 D5b)
    assert pr.name == "show-plain" and pr.layout == {} and not pr.is_dirty()


# ---------------------------------------------------------------- plan 32 T10: the media area

def test_graph_has_media_area(rig):
    """The eight channels are eight source nodes in a titled media area
    (plan 35 V2: `render:channel.<c>`, kind `channel`, a picture out each,
    the channel's `media.<c>.*` params on it), whatever the render graph
    holds; a channel no cable leaves and whose bin is empty is idle (its
    area's line). Plan 35 G: the backdrop is drawn only when the section
    wires or declares it (its params else on their group's node). A wire
    from `channel.a` — into an effect's `aux` port, or under the scene as
    the backdrop — is drawn from the one `channel.a` node, and it names
    `channel.a` again when unwired or rewired."""
    from hyperspace.media.channels import CHANNELS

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
    assert graphview.TITLES[graphview.MEDIA] == "media"
    assert graphview.AREAS.index(graphview.MEDIA) < graphview.AREAS.index(graphview.SCENE_AREA)
    lay = graphview.layout(view, collapsed=lambda nid: True)
    assert graphview.MEDIA in lay.titles and lay.idle[graphview.MEDIA]
    assert "8 empty channels" in graphview.idle_words(view.node(i) for i in
                                                       lay.idle[graphview.MEDIA])
    # a bin with something in it: drawn, though nothing is wired
    rig.reg.media.assign("b", 0, "shared:loops/tunnel.mp4")
    assert not build(rig).node("render:channel.b").idle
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


def test_the_faces_patterns_eight_inputs_are_the_pattern_nodes(rig):
    """2026-10-27 (the owner: the face shader's inputs were missing from the
    pattern node's side pane): `OWNERS["pattern"]` is the pattern node, so
    every `pattern.mod.k` is a param port on it, named `patterns.label(k)`,
    and none on the shape; a route onto `pattern.mod.3` is a cable into the
    pattern node. With no pattern node drawn they fall to their group's
    node, as every param whose node the section does not name."""
    from hyperspace import patterns
    from hyperspace.routing import Binding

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
    # no render graph: their group's node, never the shape's
    assert owner_of(build(rig), "pattern.mod.3") == "group:pattern"


def test_the_media_area_draws_on_the_page(rig, monkeypatch):
    """The page draws the media area's title and, a bin filled, its node."""
    from test_graph_areas import drawn_ids

    rig.reg.media.assign("a", 0, "shared:x.png")
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    assert "render:channel.a" in drawn_ids(rig, monkeypatch)
    assert "render:channel.b" not in drawn_ids(rig, monkeypatch)


# ---------------------------------------------------------------- plan 33 T6: the free graph

def test_the_new_nodes_sit_in_their_areas(rig):
    """Plan 33 U, in plan 35's areas: the pattern and a switch are render
    nodes with the channels in the media, an effect the effects', All
    outputs the outputs' — and the params go to
    the node that owns them: `view.pattern*` and `view.media_*` to the
    pattern, `switch.select` to its switch, `fx.face_map` to the shape
    (whose `faces` port is a picture input). Plan 35 G: no `frame`, no
    `fx`, no feeds — the scene's picture goes straight into the first
    effect by its wire (plan 90 H2: the look-back that stood between is
    retired); the pattern and the backdrop are drawn only when the section
    names them."""
    from hyperspace.params import declare_switches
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
    # names a wire uses, from the canvas's pins (plan 35 G: the shape too)
    assert graphview.spec_name("rout:scene", g) == ("scene", None)
    assert graphview.spec_name("rin:output.all/image", g) == ("output.all.image", None)
    assert graphview.spec_name("rin:shape/faces", g) == ("shape.faces", None)
    assert graphview.spec_name("rin:backdrop/image", g) == ("backdrop.image", None)
    assert graphview.spec_name("rout:shape", g) == ("shape", None)
    assert graphview.spec_name("render:camera", g)[0] is None      # the rig's


def test_an_unreached_branch_is_drawn_faint_from_the_spec(rig):
    """An effect wired from a channel into nothing (`channel.a → acid.2`)
    has no render node — it never runs — but the canvas draws it from the
    spec: a faint node saying "reaches nothing", its cable in, laid out
    with the media (a picture made of the media alone)."""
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


def test_a_render_nodes_said_is_its_first_line():
    """Plan 34 T5: a render node's `said` (`Node.said`) is the first line of
    its summary — after a switch's pick, after the faint word — and a node
    with none gives the lines it always did."""
    said = "last frame's · 64×64 half-float"
    d = G.Delay("delay")
    d.said = said
    n = graphview.VNode("render:delay", "render", "delay", ref=d)
    assert graphview.summary(n)[0] == said
    n.faint = True
    assert graphview.summary(n)[:2] == [graphview.REACHES_NOTHING, said]
    c = G.Composite("composite")
    assert getattr(c, "said", "") == ""
    assert graphview.summary(graphview.VNode("render:composite", "render", "composite",
                                             ref=c)) == ["0 params · 0 patched"]


def test_a_drops_reach_is_never_under_near_screen_px():
    """2026-10-31: how near a dropped node must come to a cable (`NEAR`
    canvas units) grows with the canvas zoomed out, so it is never under
    `NEAR` screen px; zoomed in it stays `NEAR`."""
    assert graphview.drop_reach() == graphview.NEAR
    assert graphview.drop_reach(0.5) == graphview.NEAR
    assert graphview.drop_reach(4.0) == 4 * graphview.NEAR


# ---- GRAPH's start zoom (plan 58 SM2) ----

def _start(rig, zoom: float, frames: int = 3) -> dict:
    from test_graph_legible import party
    rig.panel.graph_start_zoom = zoom       # (before the editor's first draw: it reads it once)
    party(rig)
    for _ in range(frames):
        frame(rig.panel, "graph")
    return ui_graph._state(rig.panel)


def test_scale_is_what_saved_layouts_are_in():
    """Saved positions are in canvas units behind SCALE: a display's zoom
    must never get there by changing it."""
    assert graphview.SCALE == 1.25


def test_the_page_has_no_scrollbar_and_the_canvas_keeps_its_width(rig, monkeypatch):
    """The canvas's size is one from its first frame: the footer counted whole,
    CONTROLS doesn't overflow into a scrollbar on its second."""
    sizes = []
    real = ui_graph._canvas

    def spy(panel, st, view, size, through=0.0):
        sizes.append((size.x, size.y, imgui.internal.get_current_window().parent_window.scrollbar_y))
        real(panel, st, view, size, through)
    monkeypatch.setattr(ui_graph, "_canvas", spy)
    for _ in range(4):
        frame(rig.panel, "graph")
    assert len(set(sizes)) == 1 and sizes[0][2] is False


def test_a_begin_that_raises_leaves_the_editor_holding_no_file(rig, monkeypatch, tmp_path):
    """Or the next frame's editor would save its nodes into that file: it only
    reads the view on the frame it's made."""
    spare = tmp_path / "spare"
    spare.mkdir()
    monkeypatch.setattr(ui_graph.tempfile, "tempdir", str(spare))

    def fails(*_a):
        raise RuntimeError("no")
    monkeypatch.setattr(ui_graph.ed, "begin", fails)
    rig.panel.graph_start_zoom = 1.6
    with pytest.raises(RuntimeError):
        frame(rig.panel, "graph")
    st = ui_graph._state(rig.panel)
    assert ed.get_config(st["editor"]).settings_file == ""
    assert list(spare.iterdir()) == []


@pytest.mark.parametrize(("base", "zoom", "density"), [
    (1.0, 1.0, 1.0),        # 1:1, as before
    (1.0, 1.3, 1.3),        # the show's display: baked at the size it lands
    (2.0, 1.3, 2.6),
    (1.0, 1.376, 1.4),      # up to the next step: never stretched
    (1.0, 0.5, 1.0),        # zoomed out, as before
    (2.0, 4.0, 4.0),        # capped
])
def test_the_canvas_bakes_its_words_for_the_zoom(base, zoom, density):
    assert ui_graph.canvas_density(base, 1 / zoom) == pytest.approx(density)


def test_a_zoom_bakes_once_at_its_end():
    st = {}
    assert ui_graph.held_density(st, 1.3, now=0.0) == 1.3      # the start: at once
    assert ui_graph.held_density(st, 1.3, now=1.0) == 1.3
    assert ui_graph.held_density(st, 1.4, now=2.0) == 1.3      # a sweep: each step restarts the wait
    assert ui_graph.held_density(st, 1.5, now=2.2) == 1.3
    assert ui_graph.held_density(st, 1.6, now=2.4) == 1.3
    assert ui_graph.held_density(st, 1.6, now=2.6) == 1.3
    assert ui_graph.held_density(st, 1.6, now=2.8) == 1.6      # held: baked once
    assert ui_graph.held_density(st, 1.6, now=2.9) == 1.6
    assert ui_graph.held_density(st, 1.4, now=3.0) == 1.6      # and back, the same
    assert ui_graph.held_density(st, 1.6, now=3.1) == 1.6      # changed its mind: no bake
    assert ui_graph.held_density(st, 1.4, now=3.2) == 1.6      # the wait starts over


def test_a_failed_write_leaves_no_file(monkeypatch, tmp_path):
    monkeypatch.setattr(ui_graph.tempfile, "tempdir", str(tmp_path))

    def full(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(ui_graph.json, "dump", full)
    assert ui_graph.start_view(1.6) == ""
    assert list(tmp_path.iterdir()) == []


def test_a_failed_open_closes_the_file_and_leaves_none(monkeypatch, tmp_path):
    monkeypatch.setattr(ui_graph.tempfile, "tempdir", str(tmp_path))
    closed = []
    real_close = ui_graph.os.close

    def full(fd, *_a, **_k):
        closed.append(fd)
        raise OSError("no")
    monkeypatch.setattr(ui_graph.os, "fdopen", full)
    monkeypatch.setattr(ui_graph.os, "close", lambda fd: (closed.append(-fd), real_close(fd)))
    assert ui_graph.start_view(1.6) == ""
    assert closed[1] == -closed[0]
    assert list(tmp_path.iterdir()) == []


def test_no_file_means_the_editors_own_start(monkeypatch):
    def refused(**_k):
        raise OSError("disk full")
    monkeypatch.setattr(ui_graph.tempfile, "mkstemp", refused)
    assert ui_graph.start_view(1.6) == ""


def test_the_eye_is_pointable_on_the_scene_as_it_was_on_the_camera_node(rig):
    """Node mode asks `param_ids`: the camera node's `eye.*` moved to the scene with
    the node's removal, so a controller can still be pointed at the fov and the distance."""
    ids = graphview.param_ids(rig.reg, "render:scene")
    assert {"eye.fov", "eye.distance"} <= set(ids)
    assert not any(i.startswith("eye.") for i in graphview.param_ids(rig.reg, "render:shape"))
    from hyperspace import nodemode
    assert nodemode.fillable(rig.reg, ids)
