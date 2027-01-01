"""Where GRAPH's nodes sit: saved positions, the auto layout, Turbo Tidy and the fit; and the
keys the canvas owns."""

from __future__ import annotations

import itertools

import pytest
from imgui_bundle import imgui
from support.graph_edit import panel_edit
from support.graph_segment import FIXTURE  # noqa: F401
from support.ui_pane import WIDE, _st
from support.ui_shell import build_rig, frame
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.undo import boot, settle
from ui_driver import Driver

from hyperspace import graphmodel, graphview, metastore, ui_client, ui_graph, ui_graph_layout, undo
from hyperspace.library import LOADABLE, Marks, layout_map
from hyperspace.routing import Binding

from ._3 import list_analyzer, segment_page


def apart(boxes) -> bool:
    """Do no two boxes (id, x, y, height) of `boxes` overlap? Boxes in different columns never
    do; in one column they sit one above the other."""
    for i, (_a, ax, ay, ah) in enumerate(boxes):
        for _b, bx, by, bh in boxes[i + 1:]:
            if not (abs(ax - bx) >= ui_graph.NODE_W or ay + ah <= by or by + bh <= ay):
                return False
    return True


def test_saved_positions_are_kept_and_the_auto_layout_overlaps_nothing(shell_rig):  # noqa: F811
    # a node with a saved position is never the layout's to place: the page reads it first
    view = segment_page(shell_rig)["view"]
    n = view.node("render:segment.1")
    # a collapsed picture node is its title block — its title line and the air
    # under its band — and its picture, nothing else
    assert (ui_graph_layout.height(n, collapsed=True)
            == graphview.HEAD_H + graphview.BAND_AIR + ui_graph_layout.THUMB_H)
    assert "render:segment.1" not in ui_graph_layout.layout(view, {"render:segment.1": (123.0, 456.0)}).nodes
    # a patch with no saved layout takes the auto layout, which counts the thumbnail's height
    laid = ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes
    boxes = [(nid, *xy, ui_graph_layout.height(v, collapsed=True))
             for nid, xy in laid.items() if (v := view.node(nid)) is not None and not v.idle]
    assert any(ui_graph_layout.height(view.node(b[0]), collapsed=True) >= ui_graph_layout.THUMB_H
               for b in boxes)
    assert apart(boxes)

    # an expanded node is as tall as it is drawn, and the node under it clears it
    ports = [graphview.VPort(f"p{i}", "p", "in", param=f"x{i}", group="ab"[i % 2])
             for i in range(10)]
    tall = graphview.View(nodes=[graphview.VNode("a", "lfo", "a", ports=ports),
                                 graphview.VNode("b", "lfo", "b")])
    a, b = tall.node("a"), tall.node("b")
    opened = frozenset({("a", "a")})
    folded = ui_graph_layout.auto_layout(tall)
    unfolded = ui_graph_layout.auto_layout(tall, unfolded=opened)
    assert ui_graph_layout.height(a, opened) > ui_graph_layout.height(a)
    for lay, sections in ((folded, frozenset()), (unfolded, opened)):
        assert apart([("a", *lay["a"], ui_graph_layout.height(a, sections)),
                      ("b", *lay["b"], ui_graph_layout.height(b))])
    assert unfolded["b"][1] > folded["b"][1]                 # pushed down by the unfolded section


@pytest.mark.slow
def test_undoing_a_load_puts_the_earlier_layout_back(tmp_path):
    """The marks carry the GRAPH page's positions: undoing a loadable patch load
    over a plain loadable patch leaves no positions and no dirt. The meta
    controller's map is its own: a load and its undo leave it, and it comes back
    at the next launch with no save."""
    r = boot(tmp_path / "home")
    settle(r)
    r.undo.clear()
    lib, loaded_patch, pr = r.lib, r.loaded_patch, r.lib.meta_state
    loaded_patch.save_as("plain")
    loaded_patch.layout["render:shape.1"] = [40, 80]
    loaded_patch.save_as("laid")
    lib.load(LOADABLE, "plain")
    settle(r)
    pr.layout["lfo.1"] = [0, 10]
    lib.load(LOADABLE, "laid")
    settle(r)
    assert loaded_patch.layout == {"render:shape.1": [40, 80]}
    assert r.undo.undo()
    assert lib.current(LOADABLE) == "plain"
    assert loaded_patch.layout == {} and not lib.is_dirty(LOADABLE)
    # the meta controller's
    assert pr.layout == {"lfo.1": [0, 10]}
    lib.close_meta()
    assert boot(tmp_path / "home").lib.meta_state.layout == {"lfo.1": [0, 10]}


def test_a_meta_nodes_position_kept_by_the_meta_controller_lands_where_it_was(shell_rig):  # noqa: F811
    rig = shell_rig
    dev = list_analyzer(rig.panel)                    # an analyzer: a device of the meta controller
    view = graphview.build(rig.router.table, rig.reg, rig.router, rig.panel.devices, None, None)
    node = view.node(f"device:{dev.role}")
    assert graphview.home(node) == graphview.META_SECTION
    pre, show = graphview.split(view, {node.id: (123, 456)})
    assert pre == {} and show == {node.id: [123, 456]}

    meta = rig.lib.meta_state
    meta.layout.update(show)
    stored = meta.to_meta()
    assert stored["layout"][node.id] == [123, 456]
    rig.lib.close_meta()

    meta.layout.clear()
    meta._take_meta(metastore.read(rig.lib.machine))
    assert meta.layout[node.id] == [123, 456]
    # the section's word is in no key
    assert not {graphview.META_SECTION, graphview.PATCH_SECTION} & set(stored)
    assert graphview.META_SECTION not in set(stored["layout"])


def test_saved_positions_are_read_in_the_scale_they_were_written_in():
    """Saved positions are in canvas units behind SCALE: a display's zoom
    must never get there by changing it."""
    assert graphview.SCALE == 1.25


@pytest.fixture()
def canvas(tmp_path, monkeypatch):
    """The panel the whole window at `WIDE` with GRAPH's canvas drawn, a recording driver over
    it, and the screen box of every drawn node, read while the editor draws."""
    from imgui_bundle import imgui_node_editor as ed

    seen: dict[str, tuple[float, float, float, float]] = {}
    real = ui_graph._moved

    def moved(panel, st, view):
        for n in view.nodes:
            if ui_graph.drawn_node(st, n):
                k = ed.NodeId(ui_graph._id(st, "n:" + n.id))
                at, size = ed.canvas_to_screen(ed.get_node_position(k)), ed.get_node_size(k)
                to = ed.canvas_to_screen(imgui.ImVec2(*(
                    ed.get_node_position(k).x + size.x, ed.get_node_position(k).y + size.y)))
                seen[n.id] = (at.x, at.y, to.x, to.y)
        return real(panel, st, view)
    monkeypatch.setattr(ui_graph, "_moved", moved)
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        frame(r.panel, "graph")
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        yield r, d, seen


def test_turbo_tidy_lays_out_by_flow_and_keeps_zoom_and_place(canvas):
    r, d, seen = canvas
    st, pre = _st(r), r.lib.loaded_patch
    e = panel_edit(r.panel, step=False)
    for f in ("acid", "wobble"):
        assert e.add_node("effect", f) is None
    assert e.wire("scene", "acid.1.slot.1.image") is None
    assert e.wire("rout:acid.1.slot.1", "rin:wobble.1.slot.1/image") is None
    d.run(d.wait(3))
    view = st["view"]
    ids = [n.id for n in view.nodes if ui_graph.drawn_node(st, n)]
    assert len(ids) > 6
    pre.layout.update({nid: [7 * k, 13 * k] for k, nid in enumerate(ids)})    # a muddle, saved
    st["open"] = set(ids[:3])                                                # some expanded
    d.run(d.wait(3))
    zoom, pan, rect = st["zoom"], st["pan"], st["seen_rect"]

    d.run(d.key(imgui.Key.t), d.wait(4))
    assert st["open"] == set(ids[:3])                                 # the expanded stay expanded
    placed = ui_graph.own_layout(r.panel).placed(layout_map(pre))
    assert not [k for k in placed if k in set(ids)]                   # every position forgotten
    assert st["said"].startswith("laid out") and "collapsed" not in st["said"]
    assert (st["zoom"], st["pan"], st["seen_rect"]) == (zoom, pan, rect)   # zoom and place stay

    # left to right by signal flow: no cable runs back, and no picture cable is laid over a node
    view = st["view"]
    lay = ui_graph.laid_out(st, view)                                 # each node at the size it has

    def tall(n):
        return ui_graph_layout.height(n, st["unfolded"], collapsed=ui_graph.collapsed(st, n.id))
    assert all(st["applied"][nid] == xy for nid, xy in lay.nodes.items() if nid in st["applied"])
    cables = 0
    for c in view.cables:
        a, b = view.owner(c.src_port), view.owner(c.dst_port)
        if a is None or b is None or a[0].id == b[0].id:
            continue
        src, dst = a[0], b[0]
        if src.id not in lay.cols or dst.id not in lay.cols:
            continue
        cables += 1
        assert lay.cols[src.id] < lay.cols[dst.id], (src.id, dst.id)
        if c.kind != "render":
            continue
        if src.id == "render:hands.1.guide":
            continue                                    # DEBT: tidy-guide-cable-crosses
        (x0, y0), (x1, y1) = lay.nodes[src.id], lay.nodes[dst.id]
        line = ui_graph_layout.bezier((x0 + ui_graph.NODE_W, y0 + ui_graph_layout.PIN_DY),
                                (x1, y1 + ui_graph_layout.PIN_DY))
        for n in view.nodes:
            if n.id in (src.id, dst.id) or n.id not in lay.nodes or n.idle:
                continue
            nx, ny = lay.nodes[n.id]
            h = tall(n)
            assert not any(nx <= px <= nx + ui_graph.NODE_W and ny <= py <= ny + h
                           for px, py in line), (src.id, dst.id, n.id)
    assert cables > 50
    boxes = [(nid, *xy, tall(view.node(nid)))
             for nid, xy in lay.nodes.items() if view.node(nid) is not None
             and not view.node(nid).idle]
    assert apart(boxes)

    # ` frames every node, never closer than the start zoom
    d.run(d.key(imgui.Key.grave_accent), d.wait(8))
    assert "fit" not in st
    x0, y0, x1, y1 = st["seen_rect"][0][0], st["seen_rect"][0][1], *st["seen_rect"][1]
    shown = [b for nid, b in seen.items() if nid in set(ids)]
    assert shown and all(x0 - 1 <= b[0] and b[2] <= x1 + 1 and y0 - 1 <= b[1] and b[3] <= y1 + 1
                         for b in shown)
    assert st["zoom"] >= 1.0 / r.panel.graph_start_zoom - 1e-6



def test_a_tidy_is_the_panels_own_and_leaves_no_undo_step(canvas):
    """A tidy forgets the positions on this panel alone: the engine's map keeps
    the file's, no undo step is pushed, and the expanded nodes stay expanded."""
    r, d, _seen = canvas
    st, pre = _st(r), r.lib.loaded_patch
    u = undo.Undo(r.reg, r.router.table, marks=Marks(r.lib))
    undo.install(u)
    try:
        u.tick(1.0)
        u.tick(2.0)
        ids = [n.id for n in st["view"].nodes if ui_graph.drawn_node(st, n)]
        muddle = {nid: [7 * k, 13 * k] for k, nid in enumerate(ids)}
        pre.layout.update(muddle)
        st["open"] = set(ids[:3])
        d.run(d.wait(3))

        d.run(d.key(imgui.Key.t), d.wait(4))
        u.tick(3.0)
        u.tick(3.0 + undo.SETTLE_S + 0.1)
        placed = ui_graph.own_layout(r.panel).placed(layout_map(pre))
        assert not [k for k in placed if k in muddle]
        assert {k: pre.layout[k] for k in muddle} == muddle
        assert st["open"] == set(ids[:3])
        assert u.stack == []
    finally:
        undo.install(None)


def test_graphs_keys_fire_only_bare_and_stand_down_for_a_table_row(canvas, monkeypatch):
    r, d, _ = canvas
    calls: list[str] = []
    monkeypatch.setattr(ui_graph, "tidy", lambda p, s, v: (calls.append("tidy"), "x")[1])
    monkeypatch.setattr(ui_graph, "ask_fit", lambda s, instant=False: calls.append("fit"))

    def press(*mods):
        """T then `, each tapped with `mods` held: what fired."""
        calls.clear()
        d.run(d.key(imgui.Key.t, *mods), d.wait(2))
        d.run(d.key(imgui.Key.grave_accent, *mods), d.wait(2))
        return list(calls)

    assert press() == ["tidy", "fit"]                                 # bare: both fire
    for mod in (imgui.Key.mod_shift, imgui.Key.mod_ctrl, imgui.Key.mod_alt,
                imgui.Key.mod_super):
        assert press(mod) == [], mod

    io = imgui.get_io()

    class Typing:
        """The io of a text field being typed in."""

        want_text_input = True

        def __getattr__(self, name):
            return getattr(io, name)

    for name, stand_in in (("is_any_item_active", lambda *a: True),   # a control held
                           ("is_popup_open", lambda *a: True),        # a popup open
                           ("get_io", lambda: Typing())):             # typing
        with monkeypatch.context() as m:
            m.setattr(imgui, name, stand_in)
            assert press() == [], name
    assert press() == ["tidy", "fit"]

    for key, name in ((imgui.Key.t, "T"), (imgui.Key.grave_accent, "GRAVE_ACCENT")):       # a row learned onto the key
        _learn_onto(r, d, name)
        calls.clear()
        d.run(d.key(key), d.wait(2))
        assert calls == [], name
    assert press() == []

    # Delete or Backspace takes the selection only with the canvas focused
    e = panel_edit(r.panel, step=False)
    assert e.add_node("effect", "acid") is None
    d.run(d.wait(3))
    r.panel.select_graph_node("render:acid.1")
    d.run(d.wait(3))
    took: list[object] = []
    monkeypatch.setattr(ui_graph.ed, "delete_node", lambda k: took.append(k))
    focus = [False]
    monkeypatch.setattr(imgui, "is_window_focused", lambda *a: focus[0])
    for key in (imgui.Key.delete, imgui.Key.backspace):
        for focus[0], want in ((False, 0), (True, 1)):
            took.clear()
            d.run(d.key(key), d.wait(2))
            assert len(took) == want, (key, focus[0])


def _learn_onto(r, d, name: str) -> None:
    """A row on key `name` added to the live table, and the panel frames that
    hear of it: the panel reads the table's key rows every frame
    (`ui_keys.frame` in a panel process), so a row is a frame or two old
    there when the key is pressed."""
    r.router.table.add(Binding(source=f"key:{name}", target="shape.1.points", op="toggle"))
    ui_client.of(r.panel).key_chords()
    d.run(d.wait(2))


def _tap_a(d):
    """A as a keyboard really sends it: the key event and its character in
    the one frame."""
    imgui.get_io().add_input_character(ord("a"))
    yield from d.key(imgui.Key.a)


def test_c_collapses_every_node_and_shift_c_expands_every_node(canvas):
    r, d, _seen = canvas
    st = _st(r)
    drawn = {n.id for n in st["view"].nodes if ui_graph.drawn_node(st, n)}
    some = set(sorted(drawn)[:3])

    st["open"] = set(some)
    d.run(d.key(imgui.Key.c), d.wait(2))
    assert st["open"] == set() and st["said"] == ui_graph.COLLAPSED_ALL
    d.run(d.key(imgui.Key.c), d.wait(2))                      # a second press opens nothing
    assert st["open"] == set()
    d.run(d.key(imgui.Key.c, imgui.Key.mod_shift), d.wait(2))
    assert st["open"] == drawn and st["said"] == ui_graph.EXPANDED_ALL

    # any other modifier is not the canvas's: ⌘C is its copy
    st["open"] = set(some)
    for mods in ((imgui.Key.mod_ctrl,), (imgui.Key.mod_alt,), (imgui.Key.mod_super,),
                 (imgui.Key.mod_shift, imgui.Key.mod_super)):
        d.run(d.key(imgui.Key.c, *mods), d.wait(2))
        assert st["open"] == some, mods

    # a row learned onto C takes the key back
    assert not [b for b in r.router.table.of("key") if b.key_name == ui_graph.ALL_KEY]
    _learn_onto(r, d, ui_graph.ALL_KEY)
    for mods in ((), (imgui.Key.mod_shift,)):
        d.run(d.key(imgui.Key.c, *mods), d.wait(2))
        assert st["open"] == some, mods


def test_x_runs_the_crossfade_the_fade_chip_sends(canvas, monkeypatch):
    r, d, _seen = canvas
    sent: list = []
    send = r.panel.client.send
    monkeypatch.setattr(r.panel.client, "send",
                        lambda cmd, **kw: (sent.append(cmd.verb), send(cmd, **kw))[1])
    d.run(d.key(imgui.Key.x), d.wait(2))
    assert sent == ["crossfade"]

    # any modifier is not the canvas's
    sent.clear()
    for mods in ((imgui.Key.mod_shift,), (imgui.Key.mod_ctrl,), (imgui.Key.mod_super,)):
        d.run(d.key(imgui.Key.x, *mods), d.wait(2))
    assert sent == []

    # a row learned onto X takes the key back
    assert not [b for b in r.router.table.of("key") if b.key_name == ui_graph.FADE_KEY]
    _learn_onto(r, d, ui_graph.FADE_KEY)
    d.run(d.key(imgui.Key.x), d.wait(2))
    assert sent == []


def test_a_opens_the_add_menu_where_the_pointer_is(canvas, monkeypatch):
    r, d, _seen = canvas
    st = ui_graph._state(r.panel)
    (ox, oy), (w, h) = r.panel.canvas_px[0], r.panel.canvas_px[1]
    on = (ox + w * 0.3, oy + h * 0.25)              # canvas, clear of the side pane

    d.run(d.move(on, 3), _tap_a(d), d.wait(2))
    assert st["menu"] == ("picker", "")             # the background right-click's menu
    assert st["menu_screen"] == pytest.approx(on, abs=1.0)
    # the key that opened it is not typed into its search field
    from hyperspace import ui_kit
    from hyperspace.dkit import menu as M
    if ui_kit.ready():
        assert M.query(r.panel.__dict__[ui_kit.STATE]["ui"], ui_graph.MENU) == ""

    def closed_then_tap(where):
        """The menu shut, the pointer at `where`, A tapped: what opened."""
        st["menu"] = None
        d.run(d.key(imgui.Key.escape), d.wait(3))
        d.run(d.move(where, 3), _tap_a(d), d.wait(2))
        return st["menu"]

    assert closed_then_tap(on) == ("picker", "")
    # over the side pane the key is not the canvas's: the menu opens at the
    # pointer, and the pointer is not on the canvas
    (px, py), (pw, ph) = st["details_rect"]
    assert closed_then_tap((px + pw * 0.5, py + ph * 0.5)) is None
    # nor past the canvas's own rect
    assert closed_then_tap((ox + w + 20.0, oy + 10.0)) is None

    st["menu"] = None
    for mod in (imgui.Key.mod_shift, imgui.Key.mod_ctrl, imgui.Key.mod_alt,
                imgui.Key.mod_super):
        d.run(d.move(on, 3), d.key(imgui.Key.a, mod), d.wait(2))
        assert st["menu"] is None, mod

    # a row the owner learns onto A is the owner's: the canvas stands down
    _learn_onto(r, d, ui_graph.ADD_KEY)
    d.run(d.move(on, 3), _tap_a(d), d.wait(2))
    assert st["menu"] is None


def test_a_nodes_column_comes_from_its_cables_alone():
    """Whatever its kind, a node sits one column past the deepest node feeding it; one fed
    by nothing sits just left of what it feeds, and one with no cable in the first column."""
    kinds = {"chan": "channel", "fx": "render", "out": "output", "lfo": "lfo", "dev": "device",
             "idle": "macro"}
    nodes = [graphview.VNode(nid, kind, nid) for nid, kind in kinds.items()]
    links = {("chan", "fx"): 1.0, ("fx", "out"): 1.0, ("lfo", "out"): 1.0, ("dev", "lfo"): 1.0}
    cols, _tops = ui_graph_layout.flow(nodes, links, lambda n: graphview.HEAD_H)
    assert cols == {"chan": 0, "fx": 1, "out": 2, "lfo": 1, "dev": 0, "idle": 0}


def test_a_folded_group_is_laid_out_as_one_node():
    """A folded group takes one place in the layout, past what feeds it; its members sit
    from that corner, so its node (drawn at their top-left) lies over no other node."""
    nodes = [graphview.VNode(nid, "render", nid) for nid in ("src", "low", "m1", "m2", "out")]
    cables = [graphview.VCable(f"c{i}", f"rout:{a}", f"rin:{b}/image", kind="render")
              for i, (a, b) in enumerate((("src", "m1"), ("m1", "m2"), ("m2", "out"),
                                          ("low", "out")))]
    for n in nodes:
        n.ports = [graphview.VPort(f"rin:{n.id}/image", "image", "in"),
                   graphview.VPort(f"rout:{n.id}", "out", "out")]
    view = graphview.View(nodes=nodes, cables=cables)
    view.pins = {p.id: (n.id, p.id) for n in nodes for p in n.ports}
    by = {n.id: n for n in nodes}
    view.groups = [graphview.VGroup("group.1", "g", members=[by["m1"], by["m2"]])]
    lay = ui_graph_layout.layout(view, collapsed=lambda nid: True)
    corner = (min(lay.nodes[m][0] for m in ("m1", "m2")), min(lay.nodes[m][1] for m in ("m1", "m2")))
    assert corner == lay.nodes["m1"] and corner[0] == graphview.COL_W     # one past `src`
    assert lay.cols["out"] == 2                                           # the group is one column
    box = (*corner, ui_graph_layout.folded_height(view.groups[0]))
    others = [(nid, *lay.nodes[nid], ui_graph_layout.height(by[nid], collapsed=True))
              for nid in ("src", "low", "out")]
    assert apart([("group.1", *box), *others])


def grouped_view(open_: bool = False):
    """src → m1 → m2 → out, low → out, with m1 and m2 one group."""
    nodes = [graphview.VNode(nid, "render", nid) for nid in ("src", "low", "m1", "m2", "out")]
    cables = [graphview.VCable(f"c{i}", f"rout:{a}", f"rin:{b}/image", kind="render")
              for i, (a, b) in enumerate((("src", "m1"), ("m1", "m2"), ("m2", "out"),
                                          ("low", "out")))]
    for n in nodes:
        n.ports = [graphview.VPort(f"rin:{n.id}/image", "image", "in"),
                   graphview.VPort(f"rout:{n.id}", "out", "out")]
    view = graphview.View(nodes=nodes, cables=cables)
    view.pins = {p.id: (n.id, p.id) for n in nodes for p in n.ports}
    by = {n.id: n for n in nodes}
    view.groups = [graphview.VGroup("group.1", "g", members=[by["m1"], by["m2"]], open=open_)]
    return view


def tall(view):
    return lambda nid: ui_graph_layout.height(view.node(nid), collapsed=True)


def lay_of(view):
    return lambda on: ui_graph_layout.layout(view, collapsed=lambda nid: True,
                                             open_groups=on).nodes


def region_of(view, at):
    """An open group's region over its members at `at`, title bar and all."""
    x0, y0, x1, y1 = graphview.region(view.groups[0].rect(
        at, lambda nid: (ui_graph_layout.FLOW_NODE_W, tall(view)(nid))))
    return (x0, y0 - graphmodel.GROUP_BAR, x1, y1)


def test_an_open_group_is_laid_out_as_one_block():
    """An open group's region holds its members and nothing else, and the column after it
    starts past its right edge."""
    view = grouped_view(open_=True)
    at = ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes
    x0, y0, x1, y1 = region_of(view, at)
    assert at["m2"][0] == at["m1"][0] + graphview.COL_W          # its members by their own flow
    assert x0 == graphview.COL_W                                 # the region, one past `src`
    for nid in ("src", "low", "out"):
        ax, ay = at[nid]
        outside = (ax + ui_graph_layout.FLOW_NODE_W <= x0 or ax >= x1
                   or ay + tall(view)(nid) <= y0 or ay >= y1)
        assert outside, (nid, at[nid], (x0, y0, x1, y1))
    assert at["out"][0] > x1


def test_opening_a_group_makes_room_and_folding_gives_it_back():
    """A group that opens moves every node by what the layout moves it, its region's corner
    where its folded node was; folding it puts everything back. A node placed by hand keeps
    its offset."""
    view = grouped_view()
    folded = dict(ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes)
    folded["low"] = (folded["low"][0] + 40.0, folded["low"][1] + 300.0)      # placed by hand
    corner = folded["m1"]
    view.groups[0].open = True
    moved = ui_graph_layout.regrouped(view, "group.1", folded, lay_of(view), tall(view))
    opened = {**folded, **moved}
    assert region_of(view, opened)[:2] == corner
    assert opened["m1"] == (corner[0] + graphview.GAP,
                            corner[1] + graphmodel.GROUP_BAR + graphview.GAP)
    assert opened["out"][0] > region_of(view, opened)[2]
    assert opened["src"] == folded["src"]
    flow = lay_of(view)
    was, now = flow(frozenset()), flow(frozenset({"group.1"}))
    assert opened["low"] == (folded["low"][0] + now["low"][0] - was["low"][0],
                             folded["low"][1] + now["low"][1] - was["low"][1])
    view.groups[0].open = False
    back = {**opened, **ui_graph_layout.regrouped(view, "group.1", opened, lay_of(view),
                                                  tall(view))}
    assert back == folded


def test_a_group_whose_members_sit_loose_opens_laid_by_its_flow():
    """Members strewn over the canvas are laid by their own flow, from the folded node's
    corner, as the group opens; members a hand placed close keep their places."""
    view = grouped_view()
    folded = dict(ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes)
    strewn = {**folded, "m2": (folded["m2"][0] + 4 * graphview.COL_W, folded["m2"][1] + 900.0)}
    view.groups[0].open = True
    opened = {**strewn, **ui_graph_layout.regrouped(view, "group.1", strewn, lay_of(view),
                                                    tall(view))}
    inset = (graphview.GAP, graphmodel.GROUP_BAR + graphview.GAP)
    assert opened["m1"] == (strewn["m1"][0] + inset[0], strewn["m1"][1] + inset[1])
    assert opened["m2"][0] == opened["m1"][0] + graphview.COL_W
    assert abs(opened["m2"][1] - opened["m1"][1]) < graphview.COL_W
    near = {**folded, "m2": (folded["m2"][0] + 20.0, folded["m2"][1] + 120.0)}
    kept = {**near, **ui_graph_layout.regrouped(view, "group.1", near, lay_of(view), tall(view))}
    assert (kept["m2"][0] - kept["m1"][0], kept["m2"][1] - kept["m1"][1]) == (
        near["m2"][0] - near["m1"][0], near["m2"][1] - near["m1"][1])


def overlapping(boxes: dict) -> list:
    """The pairs of screen boxes (id → x0, y0, x1, y1) that overlap."""
    return [(a, b) for (a, p), (b, q) in itertools.combinations(boxes.items(), 2)
            if p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3]]


def test_a_node_that_appears_covers_no_drawn_node_and_moves_none(canvas):
    """A node wired in while others are on the canvas lands clear of them; they stay where they
    are, and a tidy then lays every node out at its automatic place."""
    r, d, seen = canvas
    st = _st(r)
    st["open"].add("render:shape.1")
    d.run(d.wait(3))
    before = dict(st["applied"])
    layouts = []
    real = ui_graph.laid_out
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ui_graph, "laid_out", lambda *a: layouts.append(1) or real(*a))
        r.router.table.bind(Binding("ext:/a/b", "shape.1.position.z", op="position"))
        d.run(d.wait(3))
        assert "device:ext" in st["applied"] and "device:ext" not in before
        layouts.clear()
        d.run(d.wait(3))
        assert not layouts                              # laid out once, not every frame
    assert {k: st["applied"][k] for k in before} == before
    drawn = {n.id: seen[n.id] for n in st["view"].nodes if ui_graph.drawn_node(st, n)}
    assert "device:ext" in drawn and not overlapping(drawn)

    d.run(d.key(imgui.Key.t), d.wait(4))
    auto = st["auto"][1].nodes
    assert all(st["applied"][nid] == auto[nid] for nid in drawn)


def test_a_node_that_appears_at_a_saved_position_takes_it(canvas):
    r, d, _seen = canvas
    st = _st(r)
    taken = st["applied"]["render:shape.1"]
    r.lib.loaded_patch.layout["device:ext"] = [*taken]
    r.router.table.bind(Binding("ext:/a/b", "shape.1.position.z", op="position"))
    d.run(d.wait(3))
    assert st["applied"]["device:ext"] == taken


def settled(view, sat, *, stored=None, was=None, hide=()):
    """`ui_graph._settle` over `view` with the nodes `sat` on the canvas: every place after."""
    st = {"sat": dict(sat), "open": set(), "unfolded": set(), "hide": frozenset(hide),
          "on_canvas": frozenset(sat if was is None else was)}
    stored = stored or {}
    auto = ui_graph_layout.layout(view, stored, collapsed=lambda nid: True).nodes
    ui_graph._settle(st, view, stored, auto, {})
    return st["sat"], auto


@pytest.fixture()
def undrawn(monkeypatch):
    """No editor: a node's size is the one the layout counts."""
    monkeypatch.setattr(ui_graph, "_size", lambda st, nid: (ui_graph.NODE_W, 0.0))


@pytest.mark.parametrize("open_", [False, True])
def test_a_group_that_appears_takes_a_free_spot_as_one_block(undrawn, open_):
    view = grouped_view(open_=open_)
    auto = ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes
    sat = {"src": auto["m1"], "low": (0.0, 2000.0), "out": (3000.0, 0.0)}
    hide = () if open_ else ("m1", "m2")
    at, auto = settled(view, sat, hide=hide)
    assert {k: at[k] for k in sat} == sat
    assert at["m1"] != auto["m1"]
    assert (at["m2"][0] - at["m1"][0], at["m2"][1] - at["m1"][1]) == (
        auto["m2"][0] - auto["m1"][0], auto["m2"][1] - auto["m1"][1])
    if open_:
        x0, y0, x1, y1 = region_of(view, at)
    else:
        (x0, y0), g = at["m1"], view.groups[0]
        x1, y1 = x0 + ui_graph.NODE_W, y0 + ui_graph_layout.folded_height(g)
    ax, ay = at["src"]
    assert overlapping({"group": (x0, y0, x1, y1), "src": (
        ax, ay, ax + ui_graph.NODE_W, ay + tall(view)("src"))}) == []


@pytest.mark.parametrize("open_", [False, True])
def test_a_node_that_appears_in_a_group_on_the_canvas_leaves_the_group_there(undrawn, open_):
    """In an open group it lands clear of the other members, and the group's own region does
    not push it out; in a folded one the group's node, at its members' top-left, stays."""
    view = grouped_view(open_=open_)
    hide = () if open_ else ("m1", "m2")
    auto = ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes
    beside = auto["m1"] if open_ else (auto["m2"][0] + 500.0, auto["m2"][1] + 500.0)
    sat = {"m2": beside, "src": (0.0, 4000.0), "low": (0.0, 5000.0), "out": (0.0, 6000.0)}
    at, auto = settled(view, sat, hide=hide)
    assert {k: at[k] for k in sat} == sat
    assert apart([(k, *at[k], tall(view)(k)) for k in ("m1", "m2")])
    if open_:
        assert at["m1"][0] == auto["m1"][0]                          # just over or under it
        assert abs(at["m1"][1] - auto["m1"][1]) < 2 * tall(view)("m2") + graphview.GAP
    else:
        assert min(at["m1"][0], at["m2"][0]) == sat["m2"][0]
        assert min(at["m1"][1], at["m2"][1]) == sat["m2"][1]


def test_a_folded_group_loaded_with_some_positions_saved_stacks_no_members(undrawn):
    """The saved member keeps its place and the other its own; where another node is there,
    the group's node keeps to the saved one's corner."""
    view = grouped_view()
    auto = ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes
    saved = {"m2": (auto["m1"][0] + 400.0, auto["m1"][1])}
    at, _ = settled(view, {}, stored=saved, hide=("m1", "m2"))
    assert at["m1"] == auto["m1"] and "m2" not in at
    at, _ = settled(view, {}, stored={**saved, "src": auto["m1"]}, hide=("m1", "m2"))
    assert at["m1"][0] >= saved["m2"][0] and at["m1"][1] >= saved["m2"][1]
    assert apart([("m1", *at["m1"], tall(view)("m1")), ("m2", *saved["m2"], tall(view)("m2"))])


def test_a_folded_groups_node_is_clear_once_its_members_are_apart(undrawn):
    """Setting an unsaved member clear of a saved one does not carry the group's node onto a
    saved node above it: it keeps to the saved member's corner."""
    view = grouped_view()
    x, y = ui_graph_layout.layout(view, collapsed=lambda nid: True).nodes["m1"]
    height, by = tall(view), ui_graph.NODE_W
    saved = {"m2": (x, y + 10.0), "src": (x, y - height("src") - graphview.GAP)}
    at, _ = settled(view, {}, stored=saved, hide=("m1", "m2"))
    assert apart([("m1", *at["m1"], height("m1")), ("m2", *saved["m2"], height("m2"))])
    gx, gy = (min(at["m1"][i], saved["m2"][i]) for i in (0, 1))
    assert (gx, gy) == saved["m2"]
    folded = ui_graph_layout.folded_height(view.groups[0])
    assert not overlapping({"group": (gx, gy, gx + by, gy + folded),
                            "src": (x, saved["src"][1], x + by, saved["src"][1] + height("src"))})


def test_an_idle_member_has_no_part_in_where_its_folded_group_sits(undrawn):
    view = grouped_view()
    idle = graphview.VNode("lfo.1", "lfo", "lfo.1", idle=True)
    view.nodes.append(idle)
    view.groups[0].members.append(idle)
    at, auto = settled(view, {}, hide=("m1", "m2", "lfo.1"))
    assert "lfo.1" not in auto and "lfo.1" not in at
    assert at == auto


def test_a_node_drawn_again_does_not_cover_what_took_its_place(undrawn):
    """A node left off the canvas comes back where it sat, or beside it when that is taken."""
    view = grouped_view()
    view.groups = []
    sat = {"src": (0.0, 0.0), "m1": (900.0, 0.0), "m2": (1800.0, 0.0), "out": (2700.0, 0.0),
           "low": (5000.0, 0.0)}
    on = set(sat) - {"low"}
    assert settled(view, sat, was=on)[0] == sat
    sat["low"] = (900.0, 10.0)
    at, _ = settled(view, sat, was=on)
    assert {k: at[k] for k in on} == {k: sat[k] for k in on}
    assert apart([(k, *at[k], tall(view)(k)) for k in at])


def test_the_nearest_free_spot():
    free = ui_graph_layout.nearest_free
    box = (0.0, 0.0, 100.0, 50.0)
    assert free((300.0, 0.0), (100.0, 50.0), [box], 10.0) == (300.0, 0.0)      # clear: kept
    assert free((0.0, 5.0), (100.0, 50.0), [box], 10.0) == (0.0, 60.0)         # just under it
    assert free((0.0, -5.0), (100.0, 50.0), [box], 10.0) == (0.0, -60.0)       # just over it
    assert free((90.0, 0.0), (100.0, 50.0), [box], 10.0) == (110.0, 0.0)       # beside it
    # a gap too small for it is passed over
    column = [box, (0.0, 80.0, 100.0, 130.0)]
    assert free((0.0, 30.0), (100.0, 50.0), column, 10.0) == (0.0, -60.0)
