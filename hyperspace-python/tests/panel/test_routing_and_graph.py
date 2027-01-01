"""ROUTING and GRAPH are two views of one table: an edit through either lands
through the table's own calls, so either page shows it next frame."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.paired_axes import ScriptedPad, clear_pad_rows
from support.paired_axes import rig as pad_rig  # noqa: F401
from support.ui_shell import answered, deck_of, frame, landed, rig  # noqa: F401
from support.wire import heard
from ui_driver import Driver

from hyperspace import (
    devices,
    graphmodel,
    graphview,
    routing,
    ui_client,
    ui_graph,
    ui_macro,
    ui_routing,
)
from hyperspace.learn import TAKE_OVER, Learn
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.surface import Command
from hyperspace.surface.rows import glyph

from ._2 import TARGET, UP_DOWN, rows, with_router


def test_a_route_added_on_routing_is_a_cable_on_graph_within_two_frames(rig):  # noqa: F811
    """One table, two views: a route added on ROUTING is a cable on the
    canvas once the page has read the graph again (the frame after it is
    asked, in a panel process), and gone when ROUTING deletes it."""
    frame(rig.panel, "graph")
    n0 = sum(1 for c in ui_graph._state(rig.panel)["view"].cables if c.kind == "route")
    answered(rig.panel, ui_routing.add_route(rig.panel, "shape.1.bright", "lane@analyzer:2", 0.4))
    b = rig.router.table.owner("shape.1.bright")
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    view = ui_graph._state(rig.panel)["view"]
    assert sum(1 for c in view.cables if c.kind == "route") == n0 + 1
    assert any(c.kind == "route" and c.ref.key == graphmodel.row_key(b) for c in view.cables)
    rig.router.table.remove(b)
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    assert not any(c.kind == "route" and c.ref.key == graphmodel.row_key(b)
                   for c in ui_graph._state(rig.panel)["view"].cables)


def test_a_cable_from_a_pad_pair_lands_the_row_learn_would(pad_rig):  # noqa: F811
    rig = pad_rig  # noqa: F811
    clear_pad_rows(rig.table)
    devs = devices.DeviceRegistry(devices=[devices.PadDevice("pad", io=ScriptedPad())])
    # onto an integer param: a step row, never a position row
    view = graphview.build(rig.table, rig.reg, rig.router, devs, None, None)
    e = graphview.Edit(rig.table, rig.reg, rig.router, view)
    p = next(q for q in rig.reg if q.modulatable and q.integer and q.kind.name == "CONTINUOUS")
    got = e.connect("out:pair:hat.N/hat.S", f"mod:{p.id}")
    assert isinstance(got, Binding) and (got.source, got.op, got.value) == (
        "pair:hat.N/hat.S", "step", 1.0)
    assert not any(b.source == "pair:hat.N/hat.S" and b.op == "position" for b in rig.table.bindings)
    # the device node draws the pairs; a step row and a free pair's route are
    # each a cable from the pad's node
    clear_pad_rows(rig.table)
    rig.table.add(Binding("pair:hat.E/hat.W", "shape.1.speed", "step", 1.0))
    rig.table.add(Binding("pair:S/hat.N", "shape.1.bright", "push", 0.5))
    view = graphview.build(rig.table, rig.reg, rig.router, devs, None, None)
    node = view.node("device:pad")
    assert "out:pair:hat.N/hat.S" in [pin for p in node.ports if p.group == "pairs" for pin in p.pins]
    for addr in ("pair:hat.E/hat.W", "pair:S/hat.N"):
        cable = next(c for c in view.cables if c.addr == addr)
        assert view.owner(cable.src_port)[0] is node
    # onto mod: a push with the default feel
    e = graphview.Edit(rig.table, rig.reg, rig.router, view)
    got = e.connect("out:pair:RB/LB", "mod:shape.1.scale")
    assert isinstance(got, Binding) and (got.source, got.op) == ("pair:RB/LB", "push")
    assert got.motion == DEFAULT_ROUTE_FEEL


def test_each_routing_edit_is_one_undo_step(rig, tmp_path, monkeypatch):  # noqa: F811
    """The page's replacing actions each push one undo step before they
    change the table: a route's × (its depth subscribers go with it, and
    come back with it), a desk row's ×, a macro subscriber's ×, and
    Replace in the Replace / Keep prompt — once, also when it lands a held
    learn. Keep is no step."""
    from hyperspace import ui, undo

    panel, reg = rig.panel, rig.reg
    router = with_router(rig, tmp_path)
    table = router.table
    victim = table.routes()[0]
    table.set_macros({"macro.1": {"label": "amt", "subs": [
        {"depth": {"source": victim.source, "target": victim.target}, "from": 0.0, "to": 1.0},
        {"base": "shape.1.bright", "from": 0.2, "to": 0.8}]}}, reg)
    router.follow_macros()
    u = undo.Undo(reg, table, on_restore=router.sync_macros)
    undo.install(u)
    clock = [0.0]

    def quiet():                                        # a tick, then a second of nothing
        for _ in range(2):
            clock[0] += 1.0
            u.tick(clock[0])

    def state():
        return ([b.to_json() for b in table.routes()], [b.to_json() for b in table.desk()],
                table.macros_doc())

    def click(what):
        """One frame of the page with the first × of `what` pressed."""
        go = [what]
        row, sub, cell, chip = (ui_routing._row, ui_macro._sub, ui_routing._control_cell,
                                ui.chip)
        in_desk = []
        with monkeypatch.context() as m:
            m.setattr(ui_routing, "_row", lambda *a: bool(
                row(*a) or (go == ["route"] and a[1] == graphmodel.row_key(victim)
                                     and not go.clear())))
            if what == "sub":                # a subscriber's × is on its macro's panel
                m.setattr(ui_routing, "page", lambda p, dt: ui_macro.draw(p, "macro.1"))
            m.setattr(ui_macro, "_sub", lambda *a: bool(
                sub(*a) or (go == ["sub"] and not go.clear())))
            m.setattr(ui_routing, "_control_cell",
                      lambda *a, **k: (in_desk.append(1), cell(*a, **k))[1])
            m.setattr(ui, "chip", lambda label, *a, **k: bool(
                chip(label, *a, **k) or (label == "×" and in_desk and go == ["desk"]
                                         and not go.clear())))
            for _ in range(4):
                if go:                      # a route's × is on GRAPH's side pane
                    rows(panel) if what == "route" else frame(panel, "routing")
        assert not go, f"the page never drew a {what} ×"
        landed(panel)
        quiet()

    quiet()
    u.clear()
    was = state()
    click("route")
    assert victim not in table.routes() and state()[2] != was[2]    # its subscriber went too
    assert [s.label for s in u.stack] == [f"panel: delete route {victim.source} → {victim.target}"]
    assert u.undo() and state() == was
    quiet()
    first = table.desk()[0]
    click("desk")
    assert len(table.desk()) == len(was[1]) - 1
    assert [s.label for s in u.stack] == [f"panel: unmap {glyph(table, first)}"]
    assert u.undo() and state() == was
    quiet()
    click("sub")
    assert len(table.macros["macro.1"].subs) == 1
    assert [s.label for s in u.stack] == ["panel: delete subscriber of amt"]
    assert u.undo() and state() == was
    quiet()
    # Replace: one step; the owner comes back with an undo. Keep: none.
    owner = table.routes()[1]
    assert ui_routing.asked(answered(panel, ui_routing.add_route(panel, owner.target, source="lfo:0", depth=0.5)))
    answered(panel, ui_routing.answer(panel, False))
    quiet()
    assert u.stack == [] and state() == was
    assert ui_routing.asked(answered(panel, ui_routing.add_route(panel, owner.target, source="lfo:0", depth=0.5)))
    answered(panel, ui_routing.answer(panel, True))
    quiet()
    assert [s.label for s in u.stack] == [f"panel: replace {owner.target}"]
    assert table.owner(owner.target).source == "lfo:0"
    assert u.undo() and state() == was
    quiet()
    # a held hand learn answered by the prompt: Replace's step, not two
    lrn = deck_of(panel).learn = Learn(reg, table)
    lrn.arm(owner.target)
    lrn.learn_source("hand:1")
    assert lrn.pending is not None
    frame(panel)                                    # the engine reads the held learn's question
    frame(panel)                                    # …and the page reads it (a frame later in a panel process)
    answered(panel, ui_routing.answer(panel, True))
    quiet()
    assert [s.label for s in u.stack] == [f"panel: replace {owner.target}"]
    assert table.owner(owner.target).source == "hand:1"
    assert u.undo() and state() == was


def test_routing_offers_every_source_and_only_patch_params_as_bases(rig):  # noqa: F811
    """The ROUTING page's source combo lists whatever the router has labels
    for — lanes, then lfo, then the rest in the order they spoke — so LFO 1–4
    can be routed; a macro's "+ base" picker offers persisted, non-alias
    patch params — never a meta controller one, an alias or a macro."""
    from hyperspace.params import part_of

    panel, reg = rig.panel, rig.reg
    lfos = rig.lfos
    router = Router(reg, Bindings([]))
    deck_of(panel).router = router
    panel.audio.publish(router.sources)        # the analyzer's lanes and their names
    before = heard(ui_client.of(panel), lambda: ui_routing._sources(panel))
    assert before and all(s.startswith("lane@analyzer:") for s, _ in before)
    lfos.publish(router)
    router.labels["hand"] = ["L x", "R x"]
    router.feed("ext", [0.0] * 3)
    ui_client.of(panel).frame()                     # the next frame's read
    ui_routing._sources(panel)
    ui_client.of(panel).frame()                     # …refreshed before the frame after, in a panel process
    srcs = ui_routing._sources(panel)
    order = [s.split(":")[0].partition("@")[0] for s, _ in srcs]
    assert order == sorted(order, key=("lane", "lfo", "hand", "ext").index)
    assert [(s, lb) for s, lb in srcs if s.startswith("lfo:")] == [
        (f"lfo:{i}", f"lfo LFO {i + 1}") for i in range(4)]
    assert ("hand:1", "hand R x") in srcs and ("ext:2", "ext 2") in srcs
    # a row naming a scheme nobody feeds still shows it — up to the lane its
    # rows name
    r2 = Router(reg, Bindings([Binding("ext:5", "shape.1.bright", "push", 0.1)]))
    deck_of(panel).router = r2
    ui_client.of(panel).frame()
    offered = ui_routing._sources(panel)
    assert ("ext:5", "ext 5") in offered and not any(s == "ext:6" for s, _ in offered)
    frame(panel)

    offered = [reg[q["id"]] for q in heard(ui_client.of(panel), lambda: ui_routing.base_targets(panel))]
    ids = {q.id for q in offered}
    assert "shape.1.bright" in ids and "shape.1.lines_alpha" in ids
    assert not ids & {"tempo.bpm", "band.analyzer.gain", "band.analyzer.0.trim", "band.sel.trim",
                      "band.ctl.0.trim"}
    assert all(part_of(q) == "patch" and q.persist and not q.alias for q in offered)
    assert not any(q.group == "macro" for q in offered)
    assert all(routing.base_refusal(q.id, reg) is None for q in offered)


@pytest.fixture()
def shell(rig, tmp_path):  # noqa: F811
    """The headless panel over a fresh table, with a Learn on it."""
    table = Bindings.factory(path=routing.bindings_path(tmp_path))
    rig.router = rig.deck.router = Router(rig.reg, table)
    rig.deck.learn = Learn(rig.reg, table)
    return NS(panel=rig.panel, reg=rig.reg, table=table, learn=rig.deck.learn)


@pytest.mark.parametrize("taken", [True, False])
def test_a_routes_source_moved_onto_a_pair_asks_only_when_taken(shell, taken):
    panel, table = shell.panel, shell.table
    if not taken:
        for x in table.of("hat"):
            table.remove(x)
    b = table.add(Binding("lfo:0", TARGET, "push", 0.5))
    ui_client.of(panel).frame()
    r = heard(ui_client.of(panel), lambda: ui_routing._route_of(panel, graphmodel.row_key(b)))
    got = answered(panel, ui_routing._move_source(panel, r, UP_DOWN))
    if not taken:
        assert b.source == UP_DOWN and not ui_routing.asked(got)
        assert heard(ui_client.of(panel), lambda: ui_routing.route_asked(panel)) is None
        return
    assert b.source == "lfo:0"
    asked = heard(ui_client.of(panel), lambda: ui_routing.route_asked(panel))
    assert asked is not None and asked["id"] == got["question"] and asked["type"] == "pair"
    assert answered(panel, ui_routing.answer_question(panel, asked, TAKE_OVER)).ok
    assert b.source == UP_DOWN and table.owner(TARGET) is b
    assert not any(x.source in ("hat:N", "hat:S") for x in table.bindings)


def test_routings_head_says_the_learn_the_loads_notes_and_saves_by_the_librarys_verb(
        rig, monkeypatch):  # noqa: F811
    """The head reads the Learn, the library and the table through the panel's
    client: the last learn's refusal, the desk rows the last load dropped,
    what the referee refused and the table's notes, the layer up; its save
    chip saves by the library's ``save``."""
    panel, table = rig.panel, rig.router.table
    deck_of(panel).learn = Learn(rig.reg, table)
    deck_of(panel).learn.last, deck_of(panel).learn.refused = "that control is invariant", True
    rig.loaded_patch.desk_notes = ["cc:0:14 → shape.1.bright: invariant", "cc:0:15 → x: invariant"]
    table.dropped = [(Binding("hand:9", "shape.1.bright", "push", 0.1), "taken")]
    table.notes = ["moved a row"]
    said = []
    for name in ("text_colored", "text_disabled", "text_wrapped"):
        real = getattr(ui_routing.imgui, name)
        monkeypatch.setattr(ui_routing.imgui, name,
                            lambda *a, _real=real, **k: (said.append(a[-1]), _real(*a, **k))[1])
    frame(panel, "routing")
    assert "learn: that control is invariant" in said
    assert "desk: cc:0:14 → shape.1.bright: invariant  (+1 more)" in said
    assert "dropped hand:9 → shape.1.bright: taken" in said and "moved a row" in said
    assert ui_routing.desk_lines(panel)["layer"] == "preset"
    sent = []
    monkeypatch.setattr(ui_routing.ui_loadable, "save_chip", lambda *a, **k: True)
    monkeypatch.setattr(ui_routing.ui_loadable, "_send",
                        lambda panel, cmd, label, keys=(), heard=None: sent.append(cmd) or True)
    frame(panel, "routing")
    assert not rig.lib.unsaved("loadable")          # opened from a file: save writes over it
    assert [(c.verb, c.id) for c in sent] == [("save", "loadable")]
    sent.clear()
    rig.loaded_patch.new((0.0, 0.0))                # never opened from a file: save names it
    assert rig.lib.unsaved("loadable")
    frame(panel, "routing")
    assert sent == [] and ui_routing.ui_loadable._state(panel)["naming"] == ui_routing.NAMING


def test_what_is_wrong_with_the_patch_stands_on_the_status_line(rig, tmp_path):  # noqa: F811
    """A loop the patch cannot run is said on every page for as long as it
    stands, and a refused edit is said there when it is refused."""
    panel = rig.panel
    router = with_router(rig, tmp_path)
    frame(panel)
    assert not any("patch warning" in words for words, _, _ in panel._standing())
    router.table.add(Binding("mod:1", "lfo.1.rate", "push", 0.2))
    router.table.add_modifier("combine", ["lfo:0"], rig.reg)
    router.modulate()
    frame(panel)
    frame(panel)
    (got,) = [(w, hover) for w, hover, _ in panel._standing() if "patch warning" in w]
    assert "needs a delay" in got[1]
    answered(panel, ui_routing.edit(panel, Command("remove_sub", "macro.1", {"at": 9})))
    assert ui_client.of(panel).warning


def test_a_value_going_out_is_a_cable_into_its_devices_node(rig, tmp_path):  # noqa: F811
    """A sink row is drawn from its param's own output pin into a port on the
    receiving node, and deleting the cable stops the send."""
    panel = rig.panel
    router = with_router(rig, tmp_path)
    router.table.add(Binding(f"param:{TARGET}", "bridge:2", "send"))
    frame(panel)
    view = graphview.build(router.table, panel.reg, router)
    (c,) = [c for c in view.cables if c.kind == graphmodel.SINK]
    assert graphmodel.node_of(view, c.src_port) == graphmodel.node_of(view, f"base:{TARGET}")
    assert graphmodel.node_of(view, c.dst_port) == "device:bridge"
    answered(panel, ui_routing.edit(panel, Command("unroute", "bridge:2",
                                                   {"source": f"param:{TARGET}"})))
    assert not router.table.sinks(enabled=False)
    view = graphview.build(router.table, panel.reg, router)
    assert not [c for c in view.cables if c.kind == graphmodel.SINK]


def test_the_receiving_nodes_pane_holds_and_stops_a_value_going_out(rig, tmp_path, monkeypatch):  # noqa: F811
    panel = rig.panel
    router = with_router(rig, tmp_path)
    router.table.add(Binding(f"param:{TARGET}", "bridge:2", "send"))

    def draw(p, dt):
        view = graphview.build(router.table, p.reg, router)
        node = next((n for n in view.nodes if n.id == "device:bridge"), None)
        if node is not None:
            ui_graph._sends_block(p, view, node)

    monkeypatch.setattr(ui_routing, "page", draw)
    d = Driver(step=lambda: frame(panel, "routing"))
    d.record(monkeypatch.setattr)
    d.run(d.click(f"graph.side.send.param:{TARGET}>bridge:2"))
    assert router.table.sinks(enabled=False) and not router.table.sinks()
    d.run(d.click(f"graph.side.stop.param:{TARGET}>bridge:2"))
    assert not router.table.sinks(enabled=False)
