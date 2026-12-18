"""The picker adds nodes on no wire, numbered and switched on; starters land as
one undo step."""

from __future__ import annotations

import pytest
from support.graph_edit import free_rig, panel_edit, wired_wires
from support.graphview import views
from support.ui_shell import _click, answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import devices as D
from hyperspace import (
    framewords,
    graphview,
    learn,
    loadable,
    ui_graph,
    ui_loadable,
    ui_menu,
    ui_routing,
    undo,
)
from hyperspace import graph as G
from hyperspace.library import Marks
from hyperspace.outputs import Switches
from hyperspace.routing import Binding

from ._5 import run_of, wires_of

ALL = "output.all.image"
CHAIN = {("shape.1", "scene.geometry"), ("scene", ALL)}
LOOP = {("composite.1", "delay.1.image"), ("delay.1", "fade.1.slot.1.image"), ("fade.1.slot.1", "composite.1.under")}
FED_BACK = CHAIN - {("scene", ALL)} | {("scene", "composite.1.over"), ("composite.1", ALL)} | LOOP


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


@pytest.fixture()
def page(shell_rig):  # noqa: F811
    return shell_rig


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


def test_the_picker_adds_a_node_unwired_and_faint(rig, tmp_path):
    # the picker's effect is the next instance, in the section and on no wire:
    # it reaches nothing, so the canvas draws it faint with "reaches nothing",
    # never idle; a switch is added the same way, its `select` declared; the
    # run is untouched
    free, e, pushed = free_rig(tmp_path, ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", ALL))
    before = wires_of(free)
    assert ("switch", None, "switch") in graphview.picker(e)
    assert e.add_node("effect", "acid") is None and e.added == "acid.2"
    spec = free.loaded_patch.graph.spec
    assert G.EffectAt("acid", 2) in spec.effects and wires_of(free) == before
    assert "acid.2" not in G.reaches(spec) and run_of(free) == ("acid.1",)
    assert e.add_node("switch") is None and e.added == "switch.1"
    spec = free.loaded_patch.graph.spec
    assert [s.name for s in spec.switches] == ["switch.1"] and "switch.1.select" in free.reg
    assert wires_of(free) == before and pushed == ["add acid.2", "add switch.1"]
    # on the canvas: faint, drawn, saying so
    g = G.build_graph(views(Switches()), spec.wiring(), effects=("acid", "acid.2"))
    view = graphview.build(free.router.table, free.reg, free.router, None, g, spec)
    for nid in ("render:acid.2", "render:switch.1"):
        n = view.node(nid)
        assert n is not None and n.faint and not n.idle, nid
        assert graphview.summary(n)[0] == graphview.REACHES_NOTHING == "reaches nothing"
    assert not view.node("render:acid.1").faint

    # the picker's modifier and macro, a modifier's input by a cable, and a
    # node delete: a modifier and a macro go (a route on the modifier's lane
    # stays, dormant); the meta controller's nodes are refused
    panel, table = rig.panel, rig.router.table
    analyzer = D.make({"role": "analyzer", "kind": "analyzer", "source": "audio"},
                      D.Context(audio=panel.audio))
    analyzer.io = panel.audio.analyzer("analyzer")
    panel.devices = D.DeviceRegistry([], devices=[analyzer])
    frame(panel, "graph")
    m = table.modifier(answered(panel, ui_graph.add_modifier(panel, "combine", at=(300, 40))))
    view = ui_graph.view_of(panel)
    assert "macro.7" in ui_graph.macros_free(panel, view)
    answered(panel, ui_graph.show_macro(panel, "macro.7", at=(600, 40)))
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    assert view.node(m.id).kind == "modifier" and view.node("macro.7").kind == "macro"
    assert table.macros["macro.7"].label == "macro 7"
    assert panel.library.loaded_patch.layout["macro.7"] == [600, 40]
    assert "macro.7" not in ui_graph.macros_free(panel, view)
    e = panel_edit(panel, step=False)
    e.connect("out:lane@analyzer:0", f"in:{m.id}.0")
    e.connect(f"in:{m.id}.1", "out:lane@analyzer:3")
    assert table.modifier(m.id).inputs == ("lane@analyzer:0", "lane@analyzer:3")
    assert e.connect(m.address and f"out:{m.address}", f"in:{m.id}.0") == graphview.SELF_LOOP
    assert e.connect("bus:macro.7", f"in:{m.id}.0") == graphview.MACRO_NO_LANE
    p = _free_param(rig, centred=False)
    route = e.connect(f"out:{m.address}", f"mod:{p.id}")
    assert route.source == m.address
    # a second modifier reading the first, to see it bridged too
    m2 = table.add_modifier("smooth", (m.address,), rig.reg)
    answered(panel, ui_graph.remove_node(panel, m.id))
    # deleting it closes the chain over it: what fed its first input feeds
    # what read it - the route and the other modifier's input
    assert table.modifier(m.id) is None and route in table.bindings
    assert route.source == "lane@analyzer:0" and route.target == p.id
    assert table.modifier(m2.id).inputs[0] == "lane@analyzer:0"
    # with nothing in its first input, a route on its lane is left dormant
    m3 = table.add_modifier("smooth", (), rig.reg)
    q = _free_param(rig, centred=False)
    dormant = table.add(Binding(m3.address, q.id, "position", 0.5))
    answered(panel, ui_graph.remove_node(panel, m3.id))
    assert table.modifier(m3.id) is None and dormant.source == m3.address
    # a loop through it (a -> b -> a): b is never left reading its own lane
    a = table.add_modifier("smooth", (), rig.reg)
    b = table.add_modifier("smooth", (a.address,), rig.reg)
    table.set_modifier_input(a.id, 0, b.address, rig.reg)
    answered(panel, ui_graph.remove_node(panel, a.id))
    assert table.modifier(b.id).inputs[0] == ""
    # a threshold makes a trigger of a value: what read its trigger is not
    # handed the value - its route is left dormant
    t = table.add_modifier("threshold", ("lane@analyzer:0",), rig.reg)
    r = _free_param(rig, centred=False)
    fires = table.add(Binding(t.address, r.id, "position", 0.5))
    answered(panel, ui_graph.remove_node(panel, t.id))
    assert table.modifier(t.id) is None and fires.source == t.address
    answered(panel, ui_graph.remove_node(panel, "macro.7"))
    assert "macro.7" not in table.macros
    assert answered(panel, ui_graph.remove_node(panel, "device:analyzer")) == (
        "device:analyzer is no interface or analyzer the device registry holds")
    # an LFO is the loadable patch's: it goes through its bank,
    # and a rig whose router steps none says so
    assert answered(panel, ui_graph.remove_node(panel, "lfo.1")) == graphview.NO_BANK.format(what="LFO")


def test_an_inserted_effect_takes_the_next_instance_and_is_switched_on(tmp_path):
    # an effect inserted on a cable, or added from the picker, that no wire,
    # node or placement in the section holds is the file itself (instance 1),
    # and it is switched on (`fx.<name>.on`) in the same landing
    rig, e, pushed = free_rig(tmp_path / "first", ("scene", ALL))
    reg = rig.reg
    # neither exists before a gesture names it
    assert "kaleido.1.on" not in reg and "wobble.1.on" not in reg
    assert e.insert_effect(("scene", ALL), "kaleido") is None
    assert e.added == "kaleido.1" and run_of(rig) == ("kaleido.1",)
    assert reg["kaleido.1.on"].value is True
    assert pushed == ["insert kaleido.1 into scene → output.all.image"]
    assert e.add_node("effect", "wobble") is None and e.added == "wobble.1"
    assert reg["wobble.1.on"].value is True
    assert "wobble.1" in {x.name for x in rig.loaded_patch.graph.spec.effects}

    # the run holds kaleido, so the next kaleido inserted is `kaleido.2`, and
    # it is switched on too
    rig, e, _ = free_rig(tmp_path / "second", ("scene", ALL))
    assert e.insert_effect(("scene", ALL), "kaleido") is None
    assert e.added == "kaleido.1"
    assert e.insert_effect(("kaleido.1.slot.1", ALL), "kaleido") is None
    assert e.added == "kaleido.2"
    assert run_of(rig) == ("kaleido.1", "kaleido.2")
    assert rig.reg["kaleido.2.on"].value is True and rig.reg["kaleido.1.on"].value is True


def test_a_starter_lands_left_to_right_as_one_undo_step(page):
    # the strip's new passes `ui_graph.in_view`: the canvas point at the view's
    # corner, in by the margin, less the pan
    panel = page.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    assert isinstance(st["seen"], tuple)
    st["seen"], st["pan"] = (300.0, 200.0), (50.0, -10.0)
    at = ui_graph.in_view(panel)
    assert at == (300 + ui_graph.IN_VIEW_MARGIN[0] - 50, 200 + ui_graph.IN_VIEW_MARGIN[1] + 10)
    frame(panel, "loadable")
    frame(panel)
    at = ui_graph.in_view(panel)            # (GRAPH is always drawn: as it sees it now)
    _click(panel, ui_loadable._state(panel)["rects"]["strip.loadable.new"])
    assert page.lib.current("loadable") == loadable.UNTITLED_PATCH
    assert page.lib.loaded_patch.layout["render:shape.1"] == [round(at[0]), round(at[1])]
    assert page.lib.loaded_patch.layout["render:scene"] == [round(at[0] + graphview.COL_W),
                                                          round(at[1])]
    assert wired_wires(page.lib) == CHAIN

    # from the picker on the panned canvas: the new nodes left to right from the
    # menu's point, in the loadable patch's layout (canvas units less the pan),
    # and one undo takes the wires and the places back
    lib = page.lib
    lib.loaded_patch.new((0.0, 0.0))
    u = undo.Undo(page.reg, page.router.table, marks=Marks(lib))
    undo.install(u)
    try:
        u.tick(1.0)
        u.tick(2.0)
        was = (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout))
        ui_graph._state(page.panel)["pan"] = (100.0, -50.0)
        assert answered(page.panel, ui_graph.add_render(page.panel, "starter", "tracers", (400.0, 300.0))) is None
        lay = lib.loaded_patch.layout
        assert lay["render:delay.1"] == [300, 350]
        assert lay["render:trail.1"] == [300 + graphview.COL_W, 350]
        assert lay["render:composite.1"] == [300 + 2 * graphview.COL_W, 350]
        assert len(lay) == len(was[1]) + 3              # nothing else placed or moved
        assert u.stack[-1].label == "panel: add starter tracers"
        assert [g["name"] for g in lib.loaded_patch.groups] == ["trail"]
        assert u.undo()
    finally:
        undo.install(None)
    assert (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout)) == was
    assert lib.loaded_patch.groups == []


def test_add_feedback_after_lays_the_loop_under_the_node_and_the_menus_offer_it(
        page):
    from imgui_bundle import imgui_node_editor as ed
    lib = page.lib
    lib.loaded_patch.new((0.0, 0.0))
    frame(page.panel, "graph")
    frame(page.panel, "graph")
    st = ui_graph._state(page.panel)
    ed.set_current_editor(st["editor"])
    nid = ed.NodeId(ui_graph._id(st, "n:render:scene"))
    pos, size = ed.get_node_position(nid), ed.get_node_size(nid)
    assert size.y > 0
    below = ui_graph.node_below(st, "render:scene")
    assert below == (pos.x, pos.y + size.y + graphview.GAP)
    u = undo.Undo(page.reg, page.router.table, marks=Marks(lib))
    undo.install(u)
    try:
        u.tick(1.0)
        u.tick(2.0)
        was = (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout))
        st["pan"], st["menu_at"] = (0.0, 0.0), (400.0, 300.0)
        assert answered(page.panel, ui_graph.add_feedback_after(page.panel, "render:scene", ("scene", ALL))) is None
        assert wired_wires(lib) == FED_BACK
        lay, (x, y) = lib.loaded_patch.layout, below
        assert lay["render:delay.1"] == [round(x), round(y)]
        assert lay["render:fade.1"] == [round(x + graphview.COL_W), round(y)]
        assert lay["render:composite.1"] == [round(x + 2 * graphview.COL_W), round(y)]
        assert len(lay) == len(was[1]) + 3
        assert st["said"].startswith("feedback: scene → composite.1 over → output.all.image")
        assert u.stack[-1].label == "panel: add starter feedback"
        assert u.undo()
    finally:
        undo.install(None)
    assert (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout)) == was
    assert ui_graph.node_below(st, "render:nowhere") is None  # no box: the menu's point

    # the node menu: "add feedback after" on a picture node that feeds one port,
    # a submenu per port on one that feeds several, disabled with why on one
    # that feeds nothing, absent on a geometry; the cable menu's starters has it
    panel = page.panel
    page.lib.loaded_patch.new((0.0, 0.0))
    e = panel_edit(panel)
    assert e.add_node("composite") is None                  # feeds nothing
    assert e.add_node("resize") is None
    assert e.wire("scene", "resize.1.image") is None          # the scene feeds two
    assert e.wire("resize.1", "composite.1.over") is None       # the resize feeds one
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    items: list[tuple[str, bool]] = []
    menus: list[str] = []

    def drawn(fn):
        """One menu described (`ui_menu`): its items as (label, enabled),
        and the labels of its submenus."""
        m = ui_menu.Menu("t.menu")
        fn(m)
        items[:] = [(r.label, r.enabled) for r in m.walk() if r.kind == ui_menu.ITEM]
        menus[:] = [r.label for r in m.walk() if r.kind == ui_menu.SUB]

    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:scene"), m))
    assert menus == [ui_graph.FEEDBACK_AFTER]
    assert ("→ output.all.image", True) in items and ("→ resize.1.image", True) in items
    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:resize.1"), m))
    assert (ui_graph.FEEDBACK_AFTER, True) in items and menus == []
    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:composite.1"), m))
    assert (f"{ui_graph.FEEDBACK_AFTER}: {graphview.FEEDBACK_FEEDS_NOTHING}", False) in items
    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:shape.1"), m))
    assert not [label for label, _ in items if label.startswith(ui_graph.FEEDBACK_AFTER)]
    cable = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    drawn(lambda m: ui_graph._cable_menu(panel, view, cable, (0.0, 0.0), m))
    assert "starters" in menus and ("feedback", True) in items


def test_an_effects_menu_offers_feedback_after_its_picture_and_it_lands(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", ALL))
    feeds = graphview.picture_feeds(e, "acid.1")
    assert feeds == [("acid.1.slot.1", ALL)]
    assert e.starter("feedback", feeds[0]) is None
    got = wires_of(rig)
    assert ("acid.1.slot.1", "composite.1.over") in got and ("composite.1", ALL) in got


HANDS_OVER = {("hands.1", "scene.2.geometry"), ("hands.1", "hands.1.guide.hands"),
              ("scene.2", "composite.1.over"), ("composite.1", "composite.2.under"),
              ("hands.1.guide", "composite.2.over")}


def test_hands_over_on_a_cable_lays_a_scene_of_the_hands_then_the_guide_in_one_folded_group(
        tmp_path):
    rig, e, pushed = free_rig(tmp_path, ("shape.1", "scene.geometry"), ("scene", ALL))
    e.loaded_patch = rig.loaded_patch
    assert e.starter("hands", ("scene", ALL)) is None
    assert pushed == ["starter: hands over"]
    # the hands in a scene of their own, no camera (the reference eye), laid plain over
    assert wired_wires(rig) == (CHAIN - {("scene", ALL)} | HANDS_OVER | {
        ("scene", "composite.1.under"), ("composite.2", ALL)})
    assert not [w for w in wired_wires(rig) if w[1] in ("scene.2.camera", "composite.1.depth")]
    blends = {c.name: c.blend for k, c in rig.loaded_patch.graph.spec.others if k == "composite"}
    assert blends == {"composite.1": "over", "composite.2": "over"}
    for comp in ("composite.1", "composite.2"):
        assert rig.reg[f"{comp}.over_alpha"].value == framewords.HANDS_ALPHA
    order = ("hands.1", "scene.2", "composite.1", "hands.1.guide", "composite.2")
    assert e.placed == tuple(n for n in order if n != "hands.1" or n in e.placed)
    (group,) = rig.loaded_patch.groups
    assert group["name"] == "hands overlay" and not group.get("open")
    assert group["nodes"] == [f"render:{n}" for n in order]


def test_hands_over_a_picture_with_no_scene_behind_it_is_plain_over(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("channel.a", ALL))
    assert e.starter("hands", ("channel.a", ALL)) is None
    assert ("channel.a", "composite.1.under") in wired_wires(rig)
    assert not [w for w in wired_wires(rig) if w[1].endswith(".depth")]
    blends = {c.name: c.blend for k, c in rig.loaded_patch.graph.spec.others if k == "composite"}
    assert blends["composite.1"] == "over"


def test_hands_over_takes_a_hands_node_drawn_nowhere_else_a_new_one(tmp_path):
    # hands 1 is in the scene: the overlay's are hands 2
    rig, e, _ = free_rig(tmp_path, ("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
                         ("scene", ALL), nodes=({"kind": "hands"},))
    assert e.starter("hands", ("scene", ALL)) is None
    assert {("hands.2", "scene.2.geometry"), ("scene.2", "composite.1.over"),
            ("hands.1", "scene.geometry")} <= wired_wires(rig)
    # a hands node the section holds with nothing wired from it is the one taken
    rig, e, _ = free_rig(tmp_path / "held", ("shape.1", "scene.geometry"), ("scene", ALL),
                         nodes=({"kind": "hands"},))
    assert e.starter("hands", ("scene", ALL)) is None
    assert ("hands.1", "scene.2.geometry") in wired_wires(rig)


def test_hands_over_from_the_picker_goes_on_the_scenes_one_picture_and_refuses_several(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("shape.1", "scene.geometry"), ("scene", ALL))
    assert e.starter("hands") is None
    assert ("composite.2", ALL) in wired_wires(rig)
    rig, e, pushed = free_rig(tmp_path / "two", ("shape.1", "scene.geometry"), ("scene", ALL),
                              ("scene", "output.2.image"))
    assert e.starter("hands") == graphview.HANDS_MANY_FEEDS.format(src="scene", n=2)
    assert pushed == []
    # a bus cable is the meta controller's: no starter goes on it
    why = e.starter("hands", ("output.all.image", "output.1.image"))
    assert why == graphview.BUS_NO_EFFECT.format(wire="output.all.image → output.1.image")


def test_a_picture_pick_and_the_scene_starter_land_under_the_hands_laid_over(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("shape.1", "scene.geometry"), ("scene", ALL))
    e.loaded_patch = rig.loaded_patch
    assert e.starter("hands", ("scene", ALL)) is None
    spec = rig.loaded_patch.graph.spec
    # the picture behind the hands is found by the hands overlay group's under
    groups = graphview.overlay_groups(e)
    assert groups == {"composite.1", "composite.2"}
    assert graphview.picture_now(spec, ALL, None, groups) == "scene"
    assert graphview.picture_now(spec, ALL) == "composite.2"          # (no group: no overlay)
    assert graphview.set_picture(e, ALL, "channel.a") is None
    got = wired_wires(rig)
    assert ("channel.a", "composite.1.under") in got and ("composite.2", ALL) in got
    assert graphview.picture_now(rig.loaded_patch.graph.spec, ALL, None, groups) == "channel.a"
    # "nothing" takes the picture from under the hands: they are over the ground
    assert graphview.set_picture(e, ALL, graphview.NOTHING) is None
    got = wired_wires(rig)
    assert not [w for w in got if w[1] == "composite.1.under"] and ("composite.2", ALL) in got
    # the scene chain goes back in under them
    assert e.starter("scene") is None
    got = wired_wires(rig)
    assert ("scene", "composite.1.under") in got and ("composite.2", ALL) in got
