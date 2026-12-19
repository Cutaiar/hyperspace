"""ROUTING and GRAPH are one table: a cable into a mod pin lands the row Learn
would make, Route from lists what may drive a param, and a canvas route is a
row of the patch's table."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.modulator_wiring import frame as step
from support.modulator_wiring import one_shot
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import graphview, learn, ui_client, ui_graph, ui_menu, ui_routing, undo
from hyperspace.graphmodel import row_key
from hyperspace.learn import Learn
from hyperspace.library import LOADABLE
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding, Macro, Sub, is_meta_row

from ._6 import (  # noqa: F401
    MACROS,
    VOICES,
    banks,
    cables,
    drawn_route_from,
    edit,
    free_param,
    glimmer_mix,
    leap,
)


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def test_a_cable_into_a_mod_pin_lands_the_row_learn_would(rig):
    reg, table = rig.reg, rig.router.table
    reg["hands.learn_depth"].set(0.4)
    a, b = free_param(rig, centred=False), free_param(rig, centred=True)
    e, view = edit(rig, leap())
    row = e.connect("out:hand:right.y", f"mod:{a.id}")
    assert isinstance(row, Binding) and row in table.bindings
    assert (row.source, row.target, row.op, row.value) == ("hand:right.y", a.id, "position", 1.0)
    c = free_param(rig, centred=False)
    roll = e.connect(f"mod:{c.id}", "out:hand:right.roll")     # dragged from the input end
    assert roll.op == "push" and roll.value == pytest.approx(0.4)
    lane = e.connect("out:lane@analyzer:2", f"mod:{b.id}")
    assert lane.op == "push" and lane.value == learn.LANE_DEPTH   # a lane: a calm push
    # whatever row the table picks, the cable lands the smooth spring
    rows = [row, roll, lane]
    assert [r.op for r in rows] == ["position", "push", "push"]
    assert all(r.motion == DEFAULT_ROUTE_FEEL for r in rows)
    assert all(r.to_json()["motion"] == {"mode": "spring", "dur": 0.5, "bounce": 0.0}
               for r in rows)
    # the hand's own learn of the first pair lands the same row
    table.remove(row)
    lrn = Learn(reg, table)
    lrn.arm(a.id, "hand:right")
    lrn.learn_source("hand:right.y", depth=0.4)
    learned = table.owner(a.id)
    assert (learned.op, learned.value) == (row.op, row.value)
    # one cable per route, next build
    _, view = edit(rig, leap())
    for r in (learned, roll, lane):
        c = next(c for c in cables(view) if c.ref is r)
        assert c.dst_port == f"mod:{r.target}" and c.src_port == f"out:{r.source}"
    # refusals, in words, the table untouched
    n = len(table.bindings)
    assert e.connect("out:cc:0:52", f"mod:{a.id}") == (
        "a desk knob sets a base, not a performer; aim at base")
    assert e.connect("out:lane@analyzer:2", f"mod:{b.id}") == graphview.ALREADY
    assert e.connect("out:lane@analyzer:1", "out:lane@analyzer:2") == graphview.SAME_SIDE
    assert len(table.bindings) == n
    # a base stub is the setters': a hand is refused in words
    e, view = edit(rig, leap())
    assert e.connect("out:hand:right.y", "base:shape.1.bright") == "a hand sets no base; aim at mod"
    assert e.connect("out:lane@analyzer:0", "base:shape.1.bright") == "an analyzer sets no base; aim at mod"
    assert len(table.bindings) == n
    # a desk knob and a pad button are setter rows
    knob = e.connect("out:cc:0:52", "base:shape.1.scale")
    assert (knob.op, knob.layer, knob.target) == ("abs", "preset", "shape.1.scale")
    assert not is_meta_row(knob)
    pad = e.connect("out:pad:BACK", "base:shape.1.points")
    assert (pad.source, pad.target, pad.op) == ("pad:BACK", "shape.1.points", "toggle")
    assert is_meta_row(pad) and pad in table.bindings
    _, view = edit(rig, leap())
    refs = [c.ref for c in cables(view, "setter")]
    assert any(x is knob for x in refs) and any(x is pad for x in refs)
    # a macro: a base subscriber (from where the param sits to the top of
    # its fader — the land itself moves nothing; the next
    # `follow_macros` does) and a depth one
    route = e.connect("out:lane@analyzer:3", f"mod:{free_param(rig).id}")
    e, view = edit(rig, leap())
    was = reg["shape.1.bright"].base
    s = e.connect("bus:macro.2", "base:shape.1.bright")
    assert s.base == "shape.1.bright" and s in table.macros["macro.2"].subs
    assert reg["shape.1.bright"].base == was
    assert (s.lo, s.hi) == (pytest.approx(reg["shape.1.bright"].norm), 1.0) and s.lo < s.hi
    d = e.connect(f"depth:{route.target}", "bus:macro.2")      # either end first
    assert d.depth == (route.source, route.target)
    assert e.connect("out:lane@analyzer:1", f"depth:{route.target}") == graphview.ONLY_MACRO_DEPTH
    assert e.connect("bus:macro.2", f"mod:{route.target}") == graphview.MACRO_NO_MOD


def test_each_source_routes_with_its_own_feel(banks, monkeypatch):  # noqa: F811
    r, panel, table = banks.r, banks.panel, banks.r.router.table
    p, box = glimmer_mix(r)
    # an LFO: a push about the base at PUSH_DEPTH, the smooth spring
    drawn_route_from(panel, p, pick="LFO 1")
    made = next(b for b in table.bindings if b.target == p.id)
    assert made.source.startswith("lfo:")
    assert (made.op, made.value, made.rest) == ("push", learn.PUSH_DEPTH, None)
    assert made.motion == DEFAULT_ROUTE_FEEL          # a new route is the smooth spring
    assert learn.row_for("lfo:0", p) == Binding("lfo:0", p.id, "push", learn.PUSH_DEPTH,
                                                motion=DEFAULT_ROUTE_FEEL)
    assert learn.row_for("lfo:0", p, centred=True) == Binding(
        "lfo:0", p.id, "push", learn.PUSH_DEPTH, motion=DEFAULT_ROUTE_FEEL)
    table.remove(made)
    # an envelope: a push resting at the base, auto feel
    row = learn.row_for("env:0", p)
    assert (row.op, row.rest) == ("push", None) and row.value == pytest.approx(0.6)
    # the push's depth never drops below PUSH_DEPTH, however high the base
    p.set(0.9)
    assert learn.row_for("env:0", p).value == pytest.approx(learn.PUSH_DEPTH)
    p.set(0.4)
    # Route from ▸ env 1 makes that row (`connect_value` → `route_for`)
    drawn_route_from(panel, p, pick="env 1")
    made = table.owner(p.id) or next(b for b in table.bindings if b.target == p.id)
    assert made.source.startswith("env:") and made.op == "push"
    assert made.value == pytest.approx(0.6) and made.rest is None
    assert made.motion is None and "motion" not in made.to_json()
    # between fires the base, at the peak the top of the range
    one_shot(r, 1)
    step(r, 0.5)
    assert box.v == pytest.approx(0.4)
    r.envs.fire(1, at=1.0)
    step(r, 1.1)                                     # the peak of a 100 ms attack
    assert r.envs.outputs[0] == pytest.approx(1.0) and box.v == pytest.approx(1.0)
    for t in (1.3, 1.6, 1.9, 2.2):
        step(r, t)
    assert r.envs.outputs[0] == 0.0 and box.v == pytest.approx(0.4)
    # an envelope on a toggle or an integer stays the position row
    flag = SimpleNamespace(on=False, n=1)
    t = r.reg.toggle("glimmer.1.on", "on", lambda: flag.on,
                     lambda v: setattr(flag, "on", bool(v)), group="fx")
    n = r.reg.continuous("zoomblur.1.taps", "taps", lambda: flag.n,
                         lambda v: setattr(flag, "n", int(v)), lo=1, hi=16, integer=True,
                         group="fx")
    for q in (t, n):
        row = learn.row_for("env:0", q)
        assert (row.op, row.value) == ("position", 1.0), q.id


def test_route_from_lists_what_may_drive_the_param(banks, rig, monkeypatch):  # noqa: F811
    panel, reg = banks.panel, banks.r.reg
    opened, items = drawn_route_from(panel, reg["t.x"])
    assert opened == [ui_graph.ROUTE_FROM, "LFO", "envelope"]
    assert [i[0] for i in items] == VOICES[:4] + ["new LFO"] + VOICES[4:] + ["new envelope"]
    assert all(enabled and not checked for _, checked, enabled in items)
    assert list(ui_graph.route_from_items(panel, reg["t.x"])) == ["lfo", "env"]
    assert ui_graph.route_from_items(panel, reg["t.hit"]) is None          # a trigger
    reg.continuous("t.fixed", "fixed", lambda: 0.0, lambda v: None, group="view",
                   modulatable=False)
    assert ui_graph.route_from_items(panel, reg["t.fixed"]) is None
    assert drawn_route_from(panel, reg["t.fixed"]) == ([], [])
    # the shared menu: the panel's own Learn items draw it, on the FX page's glimmer
    p = rig.panel
    rig.deck.learn = Learn(rig.reg, rig.router.table, lane=rig.router.lane)
    rig.router.use_lfos(rig.lfos, p.clock)
    seen = []
    real = ui_graph.route_from_menu
    monkeypatch.setattr(ui_graph, "route_from_menu",
                        lambda pan, q, m: (seen.append(q.id), real(pan, q, m)))
    # an effect's params exist where the graph names it
    gs = rig.panel.library.loaded_patch.graph
    spec = G.read_graph({**gs.spec.to_json(), "nodes": [
        *gs.spec.to_json()["nodes"], {"kind": "effect", "file": "glimmer"}]})
    gs.land(spec, spec.to_json())
    g = rig.reg["glimmer.1.mix"]
    p._ctx_learn(g, g, ui_menu.Menu("t.1"))
    p._ctx_learn(rig.reg["band.sel.thr"], rig.reg["band.sel.thr"], ui_menu.Menu("t.2"))
    monkeypatch.undo()
    assert seen == ["glimmer.1.mix", "band.sel.thr"]
    assert ui_graph.route_from_items(p, rig.reg["band.sel.thr"]) is None   # an alias
    sections = ui_graph.route_from_items(p, g)
    assert list(sections) == ["lfo", "env", "macro"]
    assert [i[0] for i in sections["lfo"]][:4] == VOICES[:4]
    assert [i[0] for i in sections["macro"]] == MACROS
    # macro ▸: the eight knobs by label, one already setting the param checked — on a
    # persisted patch param, modulatable or not, never on a macro or a meta param
    panel, reg, table = rig.panel, rig.reg, rig.router.table
    table.macros["macro.3"] = Macro("Test", [Sub(base="shape.1.bright", lo=0.2, hi=1.0)])
    opened, items = drawn_route_from(panel, reg["shape.1.bright"])
    assert opened == [ui_graph.ROUTE_FROM, "LFO", "envelope", "macro"]
    macros = items[-8:]
    assert [m[0] for m in macros] == MACROS[:2] + ["Test"] + MACROS[3:]
    assert [m[0] for m in macros if m[1]] == ["Test"]                     # checked
    # a param no lane may drive still takes a macro: only macro ▸
    fixed = reg.continuous("view.t_fixed", "fixed", lambda: 0.0, lambda v: None,
                           group="view", modulatable=False)
    assert list(ui_graph.route_from_items(panel, fixed)) == ["macro"]
    assert drawn_route_from(panel, fixed)[0] == [ui_graph.ROUTE_FROM, "macro"]
    # never on a macro, nor on a shared meta param (the BPM)
    assert "macro" not in (ui_graph.route_from_items(panel, reg["macro.1"]) or {})
    assert "macro" not in (ui_graph.route_from_items(panel, reg["tempo.bpm"]) or {})
    # the LFO whose route lands on the param is checked; a click on it does nothing
    r, panel, table = banks.r, banks.panel, banks.r.router.table
    table.add(Binding(r.router.address("lfo", 2), "t.x", "position", 1.0))
    before = list(table.bindings)
    _, items = drawn_route_from(panel, r.reg["t.x"], pick="LFO 3")
    assert [label for label, checked, _ in items if checked] == ["LFO 3"]
    assert list(table.bindings) == before and ui_routing.prompt(panel) is None


def test_route_from_makes_the_row_a_cable_makes_in_one_undo_step(banks, rig):  # noqa: F811
    r, panel, table = banks.r, banks.panel, banks.r.router.table
    before = list(table.bindings)
    drawn_route_from(panel, r.reg["t.x"], pick="LFO 1")
    new = [b for b in table.bindings if b not in before]
    assert len(new) == 1 and new[0].source.startswith("lfo:") and new[0].target == "t.x"
    # the same pins through the GRAPH page's edit, on a twin table
    from hyperspace.routing import Bindings, Router
    twin = Router(r.reg, Bindings(before))
    twin.use_lfos(r.lfos, r.clock)
    e = graphview.Edit(twin.table, r.reg, twin, graphview.build(twin.table, r.reg, twin))
    src = f"out:{r.router.address('lfo', 0)}"
    made = e.connect_value(src, "mod:t.x")
    assert (new[0].source, new[0].target, new[0].op, new[0].value) == (
        made.source, made.target, made.op, made.value)
    banks.settle()
    assert banks.u.undo() and list(table.bindings) == before     # one step takes it back
    assert banks.u.status.endswith(f"connect {src.partition(':')[2]} → t.x")   # GRAPH's label
    # "new LFO": the bank grows by one and the new LFO drives the param, one undo step
    ids = r.lfos.ids()
    drawn_route_from(panel, r.reg["t.x"], pick="new LFO")
    assert r.lfos.ids() == ids + [5]
    owner = table.owner("t.x")
    assert owner is not None and r.router.lane(owner.source) == ("lfo", 4)
    banks.settle()
    assert banks.u.undo() and banks.u.status.endswith("add LFO")
    assert r.lfos.ids() == ids and list(table.bindings) == before
    # full: greyed, in the bank's words, and a click does nothing
    while r.lfos.can_add():
        r.lfos.add()
    _, items = drawn_route_from(panel, r.reg["t.x"])
    full = graphview.BANK_FULL.format(k=r.lfos.MAX, what="LFOs")
    assert (full, False, False) in items
    # a macro picked: the cable from its bus into the param's base stub, a base subscriber
    # from where the param sits to the top of its fader, one undo step
    panel, reg, table, router = rig.panel, rig.reg, rig.router.table, rig.router
    u = undo.Undo(reg, table)
    undo.install(u)
    try:
        p = reg["shape.1.bright"]
        p.set_norm(0.4)
        assert "macro.2" not in table.macros
        drawn_route_from(panel, p, pick="macro 2")
        m = table.macros["macro.2"]
        assert m.label == "macro 2" and len(m.subs) == 1
        s = m.subs[0]
        assert (s.base, s.lo, s.hi) == ("shape.1.bright", pytest.approx(0.4), 1.0)
        # one step takes the label and the subscriber back
        t = 1.0
        for _ in range(3):
            u.tick(t)
            t += 1.0
        assert u.undo() and u.status.endswith("connect macro.2 → shape.1.bright")
        assert table.macros.get("macro.2") is None or table.macros["macro.2"].empty
        assert u.redo() and table.macros["macro.2"].label == "macro 2"
        # the knob has a throw from the day it lands
        knob = reg["macro.2"]
        for v, at in ((0.0, 0.4), (0.5, 0.7), (1.0, 1.0)):
            knob.set_norm(v)
            router.follow_macros()
            reg.apply()
            assert p.norm == pytest.approx(at), v
        # checked now: a click does nothing
        _, items = drawn_route_from(panel, p, pick="macro 2")
        assert ("macro 2", True, True) in items and len(table.macros["macro.2"].subs) == 1
    finally:
        undo.install(None)


def test_moving_a_cables_end_moves_the_performers_route_and_its_depth_subs(rig):
    table = rig.router.table
    p = free_param(rig, centred=False)
    sleeper = Binding("lane@analyzer:1", p.id, "position", 1.0, enabled=False)
    table.bindings.append(sleeper)
    performer = table.add(Binding("lane@analyzer:2", p.id, "position", 1.0))
    table.macros["macro.2"] = Macro("m", [Sub(depth=(performer.source, p.id), lo=0.2, hi=1.0)])
    to = free_param(rig, centred=False)
    e, _ = edit(rig)
    assert e.connect(f"mod:{p.id}", f"mod:{to.id}") is None
    assert performer.target == to.id and sleeper.target == p.id
    assert table.macros["macro.2"].subs[0].depth == (performer.source, to.id)
    # a target another performer holds asks; nothing moves until Replace
    other = free_param(rig, centred=False)
    holder = table.add(Binding("lane@analyzer:3", other.id, "position", 1.0))
    e, _ = edit(rig)
    ask = e.connect(f"mod:{to.id}", f"mod:{other.id}")
    assert isinstance(ask, graphview.Ask) and (ask.old, ask.new) == (holder, performer)
    assert performer.target == to.id and table.owner(other.id) is holder
    ask.commit()
    assert performer.target == other.id and table.owner(other.id) is performer
    assert holder not in table.bindings and sleeper.target == p.id
    assert table.macros["macro.2"].subs[0].depth == (performer.source, other.id)


def test_a_cable_onto_a_taken_param_asks_replace_or_keep(rig):
    panel, table = rig.panel, rig.router.table
    old = next(b for b in table.routes() if b.enabled and b.target in rig.reg)
    frame(panel, "graph")
    res = answered(panel, ui_graph.connect(panel, "out:lane@analyzer:5", f"mod:{old.target}"))
    q = ui_routing.prompt(panel)                           # the engine's question
    assert q is not None and q["id"] == res["question"] and q["detail"]["target"] == old.target
    assert q["detail"]["asks"].startswith("lane 5 ")
    assert table.owner(old.target) is old                  # nothing moved yet
    answered(panel, ui_routing.answer(panel, False))                        # Keep
    assert ui_routing.prompt(panel) is None and table.owner(old.target) is old
    answered(panel, ui_graph.connect(panel, "out:lane@analyzer:5", f"mod:{old.target}"))
    answered(panel, ui_routing.answer(panel, True))                         # Replace
    new = table.owner(old.target)
    assert new.source == "lane@analyzer:5" and old not in table.bindings
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    into = [c for c in cables(view) if c.dst_port == f"mod:{old.target}"]
    assert [c.ref.key for c in into] == [row_key(new)] and into[0].src_port == "out:lane@analyzer:5"


def test_a_canvas_route_is_a_row_of_the_patch_table_and_not_of_the_meta_controllers(rig, monkeypatch):
    from imgui_bundle import imgui
    panel, table = rig.panel, rig.router.table
    rig.lib.loaded_patch.save_as("Base")
    assert not rig.lib.is_dirty(LOADABLE)
    stored = table.path.read_bytes() if table.path.exists() else None
    p = free_param(rig, centred=False)
    frame(panel, "graph")
    assert "said" in answered(panel, ui_graph.connect(panel, "out:lane@analyzer:6", f"mod:{p.id}"))
    b = table.owner(p.id)
    # a performer row of the loaded patch: the patch is dirty, the desk's stored rows as they were
    assert not is_meta_row(b) and table.owner(p.id) is b and any(x is b for x in table.routes())
    assert rig.lib.is_dirty(LOADABLE)
    assert (table.path.read_bytes() if table.path.exists() else None) == stored
    assert any(r["target"] == p.id for r in rig.lib.loaded_patch.document("Base")["routes"])
    m = table.modifier(answered(panel, ui_graph.add_modifier(panel, "threshold")))
    drawn, strip = [], []
    real_row, real_mods = ui_routing._row, ui_routing.modifiers
    monkeypatch.setattr(ui_routing, "_row", lambda pn, key, k: drawn.append(key)
                        or real_row(pn, key, k))
    monkeypatch.setattr(ui_routing, "modifiers", lambda pn, r: strip.extend(
        r.table.modifiers) or real_mods(pn, r))
    frame(panel, "routing")
    assert not drawn and not strip                    # ROUTING draws neither
    assert any(x is b for x in table.routes()) and m in table.modifiers
    # the cable selected on GRAPH: its ROUTING row in the side pane
    frame(panel, "graph")
    st = ui_graph._state(panel)
    cable = next(c for c in st["view"].cables if c.kind == "route" and c.ref.key == row_key(b))
    imgui.new_frame()
    imgui.begin("side")
    ui_graph._side(panel, st, st["view"], ("cable", cable))
    imgui.end()
    imgui.end_frame()
    assert row_key(b) in drawn
    table.remove(b)                                   # ROUTING's ×
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    assert not any(c.kind == "route" and c.ref.key == row_key(b) for c in view.cables)
    assert view.node(m.id) is not None


def test_learn_from_a_port_lands_as_a_cable(rig, monkeypatch):
    panel, table = rig.panel, rig.router.table
    rig.deck.learn = Learn(rig.reg, table, lane=rig.router.lane)
    p = free_param(rig, centred=False)
    frame(panel, "graph")
    st = ui_graph._state(panel)
    seen = []
    real = type(panel)._ctx_learn
    monkeypatch.setattr(type(panel), "_ctx_learn",
                        lambda self, a, q, m: (seen.append((a.id, q.id)), real(self, a, q, m)))
    # the menu's one click: "Learn hand ▸ right"
    st["menu"] = ("pin", f"mod:{p.id}")
    m = ui_menu.Menu("t.pin")
    ui_graph.menu(panel, st, st["view"], m)
    assert m.choose("Learn hand", "right"), m.labels()
    ui_client.frame(panel)                                # the arm lands in the next frame's slot
    monkeypatch.undo()
    assert seen == [(p.id, p.id)]
    assert (rig.deck.learn.learning, rig.deck.learn.want) == (p.id, "hand:right")
    rig.deck.learn.learn_source("hand:right.y")              # the hand moves
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    c = next(c for c in cables(view) if c.dst_port == f"mod:{p.id}")
    assert c.ref.key == row_key(table.owner(p.id)) and c.ref.source == "hand:right.y"
    # the pin's menu with the learn armed draws Cancel; another pin just says what it is
    rig.deck.learn.arm(p.id, "hand:right")
    armed = ui_menu.Menu("t.armed")
    ui_graph._pin_menu(panel, view, f"mod:{p.id}", armed)
    assert armed.labels() == ["Cancel learn"], armed.labels()
    other = ui_menu.Menu("t.other")
    ui_graph._pin_menu(panel, view, "out:lane@analyzer:0", other)
    assert other.empty() and other.rows
    assert ui_graph.port_param(f"mod:{p.id}") == p.id and ui_graph.port_param("base:x") is None
