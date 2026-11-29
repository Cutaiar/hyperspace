"""Plan 36 T5 (W5): a new loadable patch that starts somewhere, and the picker's
starters.

**new** on the PRESET strip makes the scene chain — `shape →
scene.geometry`, `scene → output.all.image`, plain faces — laid left to
right in the loadable patch's layout map where the GRAPH page is looking
(`ui_graph.in_view`). The picker's **starters ▸** each add a pre-wired
group (`graphview.STARTERS`) in one undo step, its new nodes laid left to
right from where the menu opened; a picture cable's menu has the tracers
and dream ones, on its picture. A starter whose picture is not one thing
wires what it can and says what is left unwired."""

from __future__ import annotations

import pytest
from test_graph_edit import wired_wires
from test_ui_shell import _click, frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graphview, loadable, ui_graph, ui_loadable, ui_menu, undo
from hyperspace.library import Marks

ALL = "output.all.image"
CHAIN = {("shape", "scene.geometry"), ("scene", ALL)}
SCENE = {"frame": "wired", "wires": [{"from": "shape", "to": "scene.geometry"},
                                     {"from": "scene", "to": ALL}]}


@pytest.fixture()
def page(shell_rig):  # noqa: F811
    return shell_rig


def _entries(rig) -> list[dict]:
    """The section's node entries, less the hands entry every frame writes."""
    return [e for e in rig.loaded_patch.graph.spec.to_json().get("nodes", [])
            if e.get("kind") != "hands"]


# ---------------------------------------------------------------- new


def test_new_from_the_strip_lays_out_at_the_page_s_view(page):
    """The strip's new passes `ui_graph.in_view`: the canvas point at the
    view's corner (`st["seen"]`, which the page records as it draws), in
    by the margin, less the pan."""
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
    assert page.lib.loaded_patch.layout["render:shape"] == list(at)
    assert wired_wires(page.lib) == CHAIN


# ---------------------------------------------------------------- the starters

def test_the_starters_are_their_own_submenu_first():
    assert graphview.PICKER_GROUP["starter"] == "starters"
    assert graphview.PICKER_GROUPS[0] == "starters"
    assert [w for _, w in graphview.STARTERS] == [
        "scene chain", "tracers", "tracers + dream", "dream on a picture",
        "feedback",                                     # (wave 0 E1: the delay loop)
        "channel to backdrop", "cut-out"]               # (plan 39 T5: the cut-out)


# plan 90 (H2, Q28): a delay keeping 8 pictures at 30 Hz, a Trail laying them
# added, a composite adding the trail under the picture — public parts alone


# ---------------------------------------------------------------- the page

def test_a_starter_lands_at_the_point_as_one_undo_step(page):
    """From the picker on the panned canvas: the new nodes left to right
    from the menu's point, in the loadable patch's layout (canvas units less the
    pan), and one ⌘Z takes the wires and the places back."""
    lib = page.lib
    lib.loaded_patch.new((0.0, 0.0))
    u = undo.Undo(page.reg, page.router.table, marks=Marks(lib))
    undo.install(u)
    try:
        u.tick(1.0)
        u.tick(2.0)
        was = (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout))
        ui_graph._state(page.panel)["pan"] = (100.0, -50.0)
        e = ui_graph.render_edit(page.panel)
        assert ui_graph.add_render(page.panel, e, "starter", "tracers", (400.0, 300.0)) is None
        lay = lib.loaded_patch.layout
        assert lay["render:delay"] == [300, 350]
        assert lay["render:trail"] == [300 + graphview.COL_W, 350]
        assert lay["render:composite"] == [300 + 2 * graphview.COL_W, 350]
        assert len(lay) == len(was[1]) + 3              # nothing else placed or moved
        assert u.stack[-1].label == "starter: tracers"
        assert [g["name"] for g in lib.loaded_patch.groups] == ["trail"]
        assert u.undo()
    finally:
        undo.install(None)
    assert (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout)) == was
    assert lib.loaded_patch.groups == []


# ---------------------------------------------------------------- feedback (wave 0 E1, 2026-11-02)
#
# A delay loop with a blend, spliced onto a picture cable by the insert
# table: `picture → composite.over`, `composite → dst`, `composite →
# delay.image`, `delay → fade.image`, `fade → composite.under`, the fade's
# level `FEEDBACK_LEVEL` the decay (colour and alpha alike). Many allowed.

LOOP = {("composite", "delay.image"), ("delay", "fade.image"), ("fade", "composite.under")}
FED_BACK = CHAIN - {("scene", ALL)} | {("scene", "composite.over"), ("composite", ALL)} | LOOP


def test_feedback_is_a_starter_a_picture_cable_offers():
    """Its key names no node kind: the starter is "feedback", its decay the
    `fade` effect."""
    from hyperspace import graph as G
    assert ("feedback", "feedback") in graphview.STARTERS
    assert "feedback" in graphview.CABLE_STARTERS
    assert "feedback" not in G.NODE_KINDS
    assert graphview.FEEDBACK_FILE == "fade" and graphview.FEEDBACK_LEVEL == 0.75


# ---------------------------------------------------------------- feedback on the page

def test_add_feedback_after_lays_the_loop_below_the_node_s_box(page):
    """`ui_graph.add_feedback_after` (the node menu's item): the starter on
    the cable out of the node, its three nodes laid left to right under
    the node's real box as the editor draws it (review 6), one undo step;
    with no box drawn, from where the menu opened."""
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
        assert ui_graph.add_feedback_after(page.panel, "scene", ALL) is None
        assert wired_wires(lib) == FED_BACK
        lay, (x, y) = lib.loaded_patch.layout, below
        assert lay["render:delay"] == [round(x), round(y)]
        assert lay["render:fade"] == [round(x + graphview.COL_W), round(y)]
        assert lay["render:composite"] == [round(x + 2 * graphview.COL_W), round(y)]
        assert len(lay) == len(was[1]) + 3
        assert st["said"].startswith("feedback: scene → composite over → output.all.image")
        assert u.stack[-1].label == "starter: feedback"
        assert u.undo()
    finally:
        undo.install(None)
    assert (lib.loaded_patch.graph.spec.to_json(), dict(lib.loaded_patch.layout)) == was
    assert ui_graph.node_below(st, "render:nowhere") is None  # no box: the menu's point


def test_the_menus_offer_feedback(page, monkeypatch):
    """The node menu: "add feedback after" on a picture node that feeds one
    port, a submenu per port on one that feeds several, disabled with why
    on one that feeds nothing, absent on a geometry; the cable menu's
    starters ▸ has feedback."""
    panel = page.panel
    page.lib.loaded_patch.new((0.0, 0.0))
    e = ui_graph.render_edit(panel)
    assert e.add_node("composite") is None                  # feeds nothing
    assert e.add_node("resize") is None
    assert e.wire("scene", "resize.image") is None          # the scene feeds two
    assert e.wire("resize", "composite.over") is None       # the resize feeds one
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
    assert ("→ output.all.image", True) in items and ("→ resize.image", True) in items
    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:resize"), m))
    assert (ui_graph.FEEDBACK_AFTER, True) in items and menus == []
    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:composite"), m))
    assert (f"{ui_graph.FEEDBACK_AFTER}: {graphview.FEEDBACK_FEEDS_NOTHING}", False) in items
    drawn(lambda m: ui_graph.render_node_menu(panel, view.node("render:shape"), m))
    assert not [label for label, _ in items if label.startswith(ui_graph.FEEDBACK_AFTER)]
    cable = next(c for c in view.cables if c.dst_port == "rin:output.all/image")
    drawn(lambda m: ui_graph._cable_menu(panel, view, cable, (0.0, 0.0), m))
    assert "starters" in menus and ("feedback", True) in items


# ---------------------------------------------------------------- feedback draws

FB_PAIRS = [("scene", "composite.over"), ("composite", "output.1.image"), *LOOP]
FB_NODES = [{"kind": "composite"}, {"kind": "delay"}]
FB_VALUES = {"fade": {"on": True, "mix": 1.0, "level": graphview.FEEDBACK_LEVEL}}


def test_feedback_draws_and_its_trail_fades_to_clear(ctx):
    """The starter's graph on a renderer over a see-through ground,
    headless: it draws with no GL error; laid over (the default) the
    shape's frames stay calmer than the same loop laid add; after the
    shape goes the trail shows and fades frame on frame — its alpha too
    (review 1: a trail that kept alpha 1 was an opaque black ghost), gone
    within twenty."""
    from itertools import pairwise

    from test_graph_delay import _frame
    from test_graph_faces import _empty, _faces, _fbo, _renderer

    from hyperspace.outputs import Switches, View
    size = (160, 120)
    r = _renderer(ctx, None, FB_PAIRS, FB_NODES, None, FB_VALUES)
    add = _renderer(ctx, None, FB_PAIRS, [{"kind": "composite", "blend": "add"}, FB_NODES[1]],
                    None, FB_VALUES)
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    va = [View(Switches(), size, target=_fbo(ctx, *size))]
    (first,) = _frame(ctx, r, _faces(), vs, size, 0)
    assert int(first[..., :3].max()) > 0 and "fade" in r.stats["effects"]
    for k in range(1, 8):                                   # (on the opaque ground, a window's)
        (over,) = _frame(ctx, r, _faces(), vs, size, k)
        (piled,) = _frame(ctx, add, _faces(), va, size, k)
    assert int(over[..., :3].sum()) < int(piled[..., :3].sum())
    assert (over[..., :3] == 255).mean() < (piled[..., :3] == 255).mean()  # fewer burnt pixels
    r = _renderer(ctx, None, FB_PAIRS, FB_NODES, None, FB_VALUES)
    r.bg_alpha = 0.0                                        # the see-through ground (cut through)
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    for k in range(8):
        _frame(ctx, r, _faces(), vs, size, k)
    rgb, alpha = [], []
    for k in range(8, 30):
        (px,) = _frame(ctx, r, _empty(), vs, size, k)
        rgb.append(int(px[..., :3].sum()))
        alpha.append(int(px[..., 3].sum()))
    assert rgb[0] > 0 and alpha[0] > 0, (rgb, alpha)            # the trail shows, and covers
    assert all(b < a for a, b in pairwise(rgb[:10])), rgb       # and fades, frame on frame
    assert all(b < a for a, b in pairwise(alpha[:10])), alpha   # alpha with it: towards clear
    assert all(b <= a for a, b in pairwise(rgb)) and all(b <= a for a, b in pairwise(alpha))
    assert int(px.max()) <= 2, int(px.max())                    # gone, alpha included


def test_a_fringe_and_an_interior_fade_at_one_rate(ctx):
    """Review 7: a half-covered pixel decays as fast as a covered one. A
    still on channel a — white, opaque on the left, half see-through on
    the right — fed back for four frames, then nothing: each column's
    picture falls by the same fraction a frame (0.75: the palette's
    `rgb *= c.a` made the fringe fall by 0.75·a)."""
    import numpy as np
    from test_graph_delay import _frame
    from test_graph_faces import Still, _fbo, _media, _renderer, _rgba

    from hyperspace.media.frame import MediaFrame
    from hyperspace.outputs import Switches, View
    size = (64, 48)
    px0 = _rgba(16, 8, (255, 255, 255))
    px0[:, 8:, 3] = 128                                      # the right half: a fringe
    still = Still(px0)
    pairs = [("media.a", "composite.over"), ("composite", "output.1.image"), *LOOP]
    r = _renderer(ctx, _media(a=still), pairs, FB_NODES, None, FB_VALUES)
    r.bg_alpha = 0.0
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    for k in range(4):
        _frame(ctx, r, _faces_off(), vs, size, k)
    still.f = MediaFrame(np.zeros((8, 16, 4), np.uint8), 1.0, 4)   # the still gone: clear
    (gone,) = _frame(ctx, r, _faces_off(), vs, size, 4)
    left, right = gone[24, 8], gone[24, 56]                  # one interior, one fringe pixel
    assert left[3] > right[3] > 20, (left, right)
    (later,) = _frame(ctx, r, _faces_off(), vs, size, 5)
    ratios = [later[24, x, 3] / gone[24, x, 3] for x in (8, 56)]
    assert all(abs(q - graphview.FEEDBACK_LEVEL) < 0.06 for q in ratios), ratios
    ratios = [later[24, x, 0] / gone[24, x, 0] for x in (8, 56)]
    assert all(abs(q - graphview.FEEDBACK_LEVEL) < 0.06 for q in ratios), ratios


def _faces_off():
    from test_graph_faces import _empty
    return _empty()
