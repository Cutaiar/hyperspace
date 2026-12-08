"""The modulation pass as a dependency-ordered graph: order, loops, delays and when
the plan is rebuilt."""

# ruff: noqa: F811 — the fixtures are taken as arguments

import math
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.analyzer import feed, seat
from support.loadable import boot
from support.node_desk import rig as desk_rig  # noqa: F401
from support.routing import legacy6_routes, rig

from hyperspace import lfo
from hyperspace import modgraph as P
from hyperspace.bands import BANDS, CEIL
from hyperspace.params import DRIVE, ROT_RATE_MAX, Registry
from hyperspace.routing import Binding, Bindings, Macro, Router, Sources, Sub
from hyperspace.view import shape_of


def _ids(nodes):
    return [n.id for n in nodes]


def _loops(graph):
    """The loops of `graph` as sets of nodes: how a loop is listed is not what is asserted."""
    return {frozenset(c) for c in P.cycles(graph)}


def analyzer(band0: float) -> np.ndarray:
    """An analyzer's raw lanes: band 0 at `band0` of the ceiling, the rest at rest."""
    return np.array([band0 * CEIL, 0.0, 0.0])


def house(**kw) -> Bindings:
    """The factory table with the house presets' performer rows."""
    t = Bindings.factory(**kw)
    t.set_routes(legacy6_routes())
    return t


def _pair():
    """Two routers over one `Sources`, each over its own registry and table."""
    src = Sources()
    a = Router(Registry(), Bindings([]), sources=src)
    b = Router(Registry(), Bindings([]), sources=src)
    return src, a, b


def _mod_rig():
    """A bare registry with the params the routes land on, a table, a router."""
    state = {"shape.1.bright": 0.5, "lfo.1.depth": 0.5, "view.gain": 0.5}
    reg = Registry()
    for pid in state:
        reg.continuous(pid, pid, lambda k=pid: state[k],
                       lambda v, k=pid: state.__setitem__(k, v))
    table = Bindings()
    router = Router(reg, table)
    lane = lambda u: np.array([u * CEIL, 0.0])
    return reg, table, router, lane


def test_the_pass_runs_every_dependency_before_what_reads_it():
    g = P.ModGraph()
    for nid, kind in [("shape.1.bright", "param"), ("lane@analyzer:0", "source"), ("lfo:0", "lfo"),
                      ("lfo.1.depth", "param"), ("hand:right.y", "source"),
                      ("shape.1.lines_alpha", "param"), ("macro.1", "macro")]:
        g.add(nid, kind)
    g.link("lfo:0", "shape.1.bright", "mod", ("lfo:0", "shape.1.bright"))
    g.link("lfo.1.depth", "lfo:0", "depth")
    g.link("hand:right.y", "lfo.1.depth", "mod", ("hand:right.y", "lfo.1.depth"))
    g.link("lane@analyzer:0", "shape.1.lines_alpha", "mod", ("lane@analyzer:0", "shape.1.lines_alpha"))
    g.link("macro.1", "shape.1.lines_alpha", "depth", ("lane@analyzer:0", "shape.1.lines_alpha"))
    g.link("macro.1", "shape.1.bright", "base")       # a scene-setter: never orders
    got = _ids(P.order(g))
    assert got == ["hand:right.y", "lfo.1.depth", "lfo:0", "shape.1.bright", "lane@analyzer:0",
                   "macro.1", "shape.1.lines_alpha"]
    for e in g.edges:                                # every ordering edge points forward
        if P.orders(g, e):
            assert got.index(e.src) < got.index(e.dst), e
    # no edges: insertion order exactly, and a node added twice stays put
    h = P.ModGraph()
    for nid in ["c", "a", "b", "a"]:
        h.add(nid, "param")
    assert _ids(P.order(h)) == ["c", "a", "b"]
    # a disabled edge does not order: the tie stays in insertion order
    h.link("b", "c", "mod", ("b", "c"), enabled=False)
    assert _ids(P.order(h)) == ["c", "a", "b"]
    h.link("b", "c", "mod", ("b", "c"))
    assert _ids(P.order(h)) == ["b", "c", "a"]
    # a table's routes: an LFO owning another's depth runs before it, a scale before its push
    reg = Registry()
    for pid in ("shape.1.bright", "shape.1.lines_alpha", "view.gain", "lfo.1.depth", "macro.1", "shape.1.speed"):
        reg.continuous(pid, pid, lambda: 0.5, lambda v: None)
    table = Bindings([
        Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5, scale="view.gain"),
        Binding("hand:right.y", "lfo.1.depth", "position"),
        Binding("lfo:0", "shape.1.lines_alpha", "push", 0.3, when="hand:right.pinch.index"),
        Binding("lane@analyzer:1", "shape.1.speed", "push", 0.2, enabled=False),
    ])
    table.macros = {"macro.1": Macro("m", [Sub(depth=("lfo:0", "shape.1.lines_alpha")),
                                           Sub(base="shape.1.speed", lo=0.5, hi=0.25)])}
    router = Router(reg, table)
    order = _ids(P.order(router.build_modgraph()))
    assert order.index("lfo.1.depth") < order.index("lfo:0") < order.index("shape.1.lines_alpha")
    assert order.index("view.gain") < order.index("shape.1.bright")
    assert order.index("hand:right.pinch.index") < order.index("shape.1.lines_alpha")
    assert order.index("macro.1") < order.index("shape.1.lines_alpha")
    assert router.modgraph is router.modgraph                 # cached, not rebuilt per read


def test_a_param_the_pass_lands_is_applied_once_a_frame():
    state = {"gain": 0.5, "on": False, "bright": 0.5}

    def put(k):
        return lambda v: state.__setitem__(k, v)

    reg = Registry()
    gain = reg.continuous("view.gain", "gain", lambda: state["gain"], put("gain"))
    on = reg.toggle("shape.1.faces", "faces", lambda: state["on"], put("on"))
    bright = reg.continuous("shape.1.bright", "bright", lambda: state["bright"], put("bright"))
    table = Bindings([Binding("hand:0", "view.gain", "position"),
                      Binding("hand:1", "shape.1.faces", "position"),
                      Binding("lfo:0", "shape.1.bright", "push", 1.0, scale="view.gain")])
    router = Router(reg, table)
    router.modgraph                                       # noqa: B018 — builds the plan
    landed = [s[1] for s in router.__dict__["_plan"] if s[0] == "param" and s[3]]
    assert landed == ["view.gain"]                   # read by the push: lands in the pass
    router.feed("hand", [0.8, 1.0])
    router.feed("lfo", [0.75])
    router.rests["lfo"] = [0.5]
    calls: list[str] = []
    for p in (gain, on, bright):
        def spy(mark=None, orig=p.apply, pid=p.id):
            calls.append(pid)
            orig(mark)
        p.apply = spy
    router.modulate()
    assert state["gain"] == pytest.approx(0.8) and gain.modulated   # before the push read it
    assert calls == ["view.gain"]
    reg.apply()
    assert gain.modulated and state["gain"] == pytest.approx(0.8)   # not let go a second time
    assert state["on"] is True and on.modulated
    assert state["bright"] == pytest.approx(0.5 + 0.8 * 0.25)       # x this frame's gain, once
    assert calls.count("view.gain") == 2 and calls.count("shape.1.faces") == 1
    reg.apply()                                        # no pass before it: lands everything
    assert not gain.modulated and state["gain"] == pytest.approx(0.5)


def test_a_modifier_reads_its_inputs_the_same_frame_whatever_its_id(tmp_path):
    # a route on a modifier's param lands before the modifier steps
    reg, table, router, lane = _mod_rig()
    table.add_modifier("scale", ["lane@analyzer:0"], reg)
    table.add(Binding("hand:right.y", "mod.1.mul", "position"))
    table.add(Binding("mod:1", "shape.1.bright", "push", 0.5))
    router.names["hand"] = {"right.y": 0}
    router.feed("hand", [0.75])                         # mul = -4 + 8 * 0.75 = 2
    g = router.modgraph
    assert g.nodes["mod:1"].kind == "modifier"
    edges = {(e.src, e.dst, e.port) for e in g.edges}
    assert {("lane@analyzer:0", "mod:1", "in"), ("mod.1.mul", "mod:1", "mul"),
            ("mod:1", "shape.1.bright", "mod")} <= edges
    order = _ids(P.order(g))
    assert order.index("mod.1.mul") < order.index("mod:1") < order.index("shape.1.bright")
    feed(router, lane(0.4))
    router.modulate()
    reg.apply()
    assert router.feeds["mod"][1] == pytest.approx(0.8)  # x the hand's 2, this frame
    # a second modifier re-declares every mod.* param: still this frame's mul
    table.add_modifier("delay", ["mod:1"], reg)
    feed(router, lane(0.3))
    router.modulate()
    assert router.feeds["mod"][1] == pytest.approx(0.6)
    assert router.feeds["mod"][2] == pytest.approx(0.0)  # a plain delay: its rest first
    reg.apply()
    feed(router, lane(0.1))
    router.modulate()
    assert router.feeds["mod"][2] == pytest.approx(0.6)  # then its input, one frame on
    # a modifier reading another, a lower id or a higher one, reads its output this frame
    deck = boot(tmp_path)
    reg, table = deck.reg, deck.router.table
    table.add_modifier("scale", ["lane@analyzer:0"], reg)              # mod.1 = band 0
    table.add_modifier("scale", ["mod:1"], reg, mul=0.5)      # mod.2 = mod.1 / 2
    table.add_modifier("scale", ["mod:4"], reg)               # mod.3 = mod.4, now
    table.add_modifier("scale", ["lane@analyzer:0"], reg)              # mod.4 = band 0
    feed(deck.router, analyzer(0.4))
    deck.router.modulate()
    vec = deck.router.feeds["mod"]
    assert vec[1] == pytest.approx(0.4) and vec[2] == pytest.approx(0.2)
    assert vec[3] == pytest.approx(0.4)                       # mod.4 stepped first
    feed(deck.router, analyzer(0.8))
    deck.router.modulate()
    assert deck.router.feeds["mod"][3] == pytest.approx(0.8)


def test_loops_are_found_as_node_sets_and_none_runs_through_a_delay():
    g = P.ModGraph()
    for nid, kind in [("lfo:0", "lfo"), ("lfo.1.depth", "param"), ("lfo:1", "lfo"),
                      ("lfo.2.rate", "param"), ("shape.1.bright", "param")]:
        g.add(nid, kind)
    # LFO 1 drives its own depth: a loop of two
    g.link("lfo:0", "lfo.1.depth", "mod", ("lfo:0", "lfo.1.depth"))
    g.link("lfo.1.depth", "lfo:0", "depth")
    # LFO 1 -> LFO 2's rate -> LFO 2 -> LFO 1's depth: a loop of four through lfo:0
    g.link("lfo.2.rate", "lfo:1", "rate")
    g.link("lfo:0", "lfo.2.rate", "mod", ("lfo:0", "lfo.2.rate"))
    g.link("lfo:1", "lfo.1.depth", "when", ("lfo:0", "lfo.1.depth"))
    g.link("lfo:1", "shape.1.bright", "mod", ("lfo:1", "shape.1.bright"))   # a leaf: no loop
    assert len(P.cycles(g)) == 2
    assert _loops(g) == {frozenset({"lfo:0", "lfo.1.depth"}),
                         frozenset({"lfo:0", "lfo.2.rate", "lfo:1", "lfo.1.depth"})}
    # a base subscriber never closes a loop
    g.add("macro.1", "macro")
    g.link("lfo:1", "macro.1", "mod", ("lfo:1", "macro.1"))
    g.link("macro.1", "lfo.2.rate", "base")
    assert len(P.cycles(g)) == 2
    # through a delay modifier: no loop at all
    d = P.ModGraph()
    d.add("hand:right.x", "source")
    d.add("mod:1", "modifier")
    d.add("mod:2", "modifier", delay=True)
    d.add("mod.1.mul", "param")
    d.link("hand:right.x", "mod:1", "in")
    d.link("mod:1", "mod.1.mul", "mod", ("mod:1", "mod.1.mul"))
    d.link("mod.1.mul", "mod:1", "mul")
    assert len(P.cycles(d)) == 1 and _loops(d) == {frozenset({"mod:1", "mod.1.mul"})}
    m2 = P.ModGraph()                                      # two modifiers, no cable: still a loop
    m2.add("mod:1", "modifier")
    m2.add("mod:2", "modifier")
    m2.link("mod:2", "mod:1", "in")
    m2.link("mod:1", "mod:2", "in")
    assert len(P.cycles(m2)) == 1 and _loops(m2) == {frozenset({"mod:1", "mod:2"})}
    d2 = P.ModGraph()
    d2.add("mod:1", "modifier")
    d2.add("mod:2", "modifier", delay=True)
    d2.add("mod.1.mul", "param")
    d2.link("mod:1", "mod:2", "in")                     # mod 1 -> delay -> mul -> mod 1
    d2.link("mod:2", "mod.1.mul", "mod", ("mod:2", "mod.1.mul"))
    d2.link("mod.1.mul", "mod:1", "mul")
    assert P.cycles(d2) == []
    assert _ids(P.order(d2)) == ["mod:2", "mod.1.mul", "mod:1"]   # the delay emits first
    # a delay closing no loop runs after its input, like any node
    d3 = P.ModGraph()
    d3.add("mod:2", "modifier", delay=True)
    d3.add("shape.1.bright", "param")
    d3.add("hand:right.x", "source")
    d3.link("hand:right.x", "mod:2", "in")
    d3.link("mod:2", "shape.1.bright", "mod", ("mod:2", "shape.1.bright"))
    assert _ids(P.order(d3)) == ["hand:right.x", "mod:2", "shape.1.bright"]
    assert P.cycles(d3) == []
    # a cut cable (disabled) breaks its loop
    e = P.ModGraph()
    e.add("lfo:0", "lfo")
    e.add("lfo.1.depth", "param")
    e.link("lfo:0", "lfo.1.depth", "mod", ("lfo:0", "lfo.1.depth"), enabled=False)
    e.link("lfo.1.depth", "lfo:0", "depth")
    assert P.cycles(e) == []
    assert _ids(P.order(e)) == ["lfo.1.depth", "lfo:0"]


def _route_loop(tmp_path):
    """LFO 1 pushes LFO 2's rate and LFO 2 pushes LFO 1's depth, beside an unrelated row."""
    r = rig(tmp_path=tmp_path, full=True)
    first = Binding("lfo:0", "lfo.2.rate", "push", 0.5)
    second = Binding("lfo:1", "lfo.1.depth", "push", 0.5)
    other = Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5)
    table = Bindings([first, other, second])
    router = Router(r.reg, table)
    router.use_lfos(r.lfos, r.clock)
    assert router.modgraph_cut == {("lfo:1", "lfo.1.depth")}
    (note,) = router.modgraph_notes
    assert note == ("loop: lfo:0 → lfo.2.rate → lfo:1 → lfo.1.depth → lfo:0 needs a delay"
                    " — lfo:1 → lfo.1.depth is off until it has one")
    assert second in table.routes() and second.enabled          # nothing removed
    assert [d["target"] for d in (b.to_json() for b in table.routes())] == [
        "lfo.2.rate", "shape.1.bright", "lfo.1.depth"]
    depth, rate, bright = r.reg["lfo.1.depth"], r.reg["lfo.2.rate"], r.reg["shape.1.bright"]
    r.lfos[0].shape = r.lfos[1].shape = lfo.SHAPES.index("square")
    r.chain.out[:] = 0
    r.chain.out[0] = CEIL * 0.5
    feed(router, r.chain)
    router.modulate(1 / 60, now=1.0)
    r.reg.apply()
    assert rate.modulated and not depth.modulated               # the cut cable never ran
    assert bright.modulated                                     # the rest of the patch did
    # in the file as written: a loadable patch saved now carries the row
    assert any(d == second.to_json() for d in (b.to_json() for b in table.routes()))

    def broken():
        table.remove(first)
        feed(router, r.chain)
        router.modulate(1 / 60, now=1.0 + 1 / 60)
        r.reg.apply()
        assert depth.modulated                                  # no loop: it runs
    return router, table, {("lfo:1", "lfo.1.depth")}, broken


def _modifier_loop(tmp_path):
    """Two modifiers reading each other, and LFO 1 on its own depth."""
    reg, table, router, lane = _mod_rig()
    table.add_modifier("scale", ["mod:2"], reg)
    table.add_modifier("scale", ["mod:1"], reg)
    table.add(Binding("lfo:0", "lfo.1.depth", "push", 0.5))          # LFO 1 on its own depth
    notes = router.modgraph_notes
    assert notes == [
        "loop: mod:1 → mod:2 → mod:1 needs a delay — mod.2's input mod:1 is off until it has one",
        ("loop: lfo:0 → lfo.1.depth → lfo:0 needs a delay — lfo:0 → lfo.1.depth is off "
         "until it has one")]
    assert router.modgraph_cut == {("mod:1", "mod:2"), ("lfo:0", "lfo.1.depth")}
    assert P.cycles(router.modgraph) == []
    router.feed("lfo", [0.9])
    router.rests["lfo"] = [0.5]
    feed(router, lane(0.4))
    router.modulate()
    reg.apply()
    vec = router.feeds["mod"]
    assert math.isnan(vec[2]) and math.isnan(vec[1])     # dormant, both
    assert not reg["lfo.1.depth"].modulated

    def broken():
        table.remove(table.routes()[0])
        table.remove_modifier("mod.2", reg)
    return router, table, {("mod:1", "mod:2"), ("lfo:0", "lfo.1.depth")}, broken


def _scale_loop(tmp_path):
    """A push onto view.gain, which scales a push onto LFO 1's depth."""
    reg = Registry()
    for pid in ("view.gain", "lfo.1.depth", "macro.1"):
        reg.continuous(pid, pid, lambda: 0.5, lambda v: None)
    a = Binding("lfo:0", "view.gain", "push", 0.5)
    b = Binding("lane@analyzer:0", "lfo.1.depth", "push", 0.5, scale="view.gain")
    table = Bindings([a, b])
    router = Router(reg, table)
    graph = router.build_modgraph()
    assert len(P.cycles(graph)) == 1
    assert _loops(graph) == {frozenset({"lfo:0", "view.gain", "lfo.1.depth"})}
    assert router.modgraph_cut == {("lane@analyzer:0", "lfo.1.depth")}
    return router, table, {("lane@analyzer:0", "lfo.1.depth")}, lambda: table.remove(a)


def _macro_loop(tmp_path):
    """A push onto a macro, which holds a depth subscriber of a push onto LFO 1's depth."""
    reg = Registry()
    for pid in ("view.gain", "lfo.1.depth", "macro.1"):
        reg.continuous(pid, pid, lambda: 0.5, lambda v: None)
    c = Binding("lfo:0", "macro.1", "push", 0.5)
    d = Binding("lane@analyzer:0", "lfo.1.depth", "push", 0.5)
    table = Bindings([c, d])
    table.macros = {"macro.1": Macro("", [Sub(depth=("lane@analyzer:0", "lfo.1.depth"))])}
    router = Router(reg, table)
    graph = router.build_modgraph()
    assert len(P.cycles(graph)) == 1
    assert _loops(graph) == {frozenset({"lfo:0", "macro.1", "lfo.1.depth"})}
    assert router.modgraph_cut == {("lane@analyzer:0", "lfo.1.depth")}
    return router, table, {("lane@analyzer:0", "lfo.1.depth")}, lambda: table.remove(c)


@pytest.mark.parametrize("loop", [_route_loop, _modifier_loop, _scale_loop, _macro_loop],
                         ids=["route", "modifier", "scale", "macro_depth_sub"])
def test_a_loop_with_no_delay_keeps_its_last_cable_off_with_a_note(loop, tmp_path):
    router, table, cut, broken = loop(tmp_path)
    assert router.modgraph_cut == cut
    notes = router.modgraph_notes
    assert len(notes) == len(cut)
    for source, _target in cut:
        assert any(source in n for n in notes)
    assert all(b.enabled for b in table.routes())                # nothing removed or switched off
    broken()
    assert router.modgraph_cut == set() and router.modgraph_notes == []


def test_a_loop_through_a_delay_runs_exactly_one_frame_late():
    reg, table, router, lane = _mod_rig()
    table.add_modifier("combine", ["lane@analyzer:0", "mod:2"], reg)          # add
    table.add_modifier("delay", ["mod:1"], reg)
    assert P.cycles(router.modgraph) == [] and router.modgraph_notes == []
    assert _ids(P.order(router.modgraph)).index("mod:2") < _ids(P.order(router.modgraph)).index("mod:1")
    seen = []
    for _ in range(4):
        feed(router, lane(0.1))
        router.modulate()
        reg.apply()
        seen += [float(router.feeds["mod"][1]), float(router.feeds["mod"][2])]
    assert seen == pytest.approx([0.1, 0.0, 0.2, 0.1, 0.3, 0.2, 0.4, 0.3])


def test_with_nothing_held_what_stays_cut_is_what_is_cut(desk_rig):
    t, router = desk_rig.one.table, desk_rig.one.router
    t.set_routes([*t.routes(), Binding("lfo:0", "lfo.1.rate", "push", 0.5)])
    assert router.modgraph_stays_cut == router.modgraph_cut != set()


def test_editing_a_row_changes_the_next_pass():
    r = rig()
    seat(r.reg, r.audio)
    router = Router(r.reg, house())
    r.chain.out[:] = 1.0
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    plane, pid = BANDS[0].plane, f"shape.1.rate.{BANDS[0].pl}"
    assert shape_of(r.view).rate[plane] == pytest.approx(1.0 + BANDS[0].dir * DRIVE, rel=1e-12)  # on 1
    row = router.table.routes_to(pid)[0]
    row.value = 0.0                                    # push nothing: held at the base
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert shape_of(r.view).rate[plane] == 1.0 and r.reg[pid].modulated
    row.op, row.value, row.scale = "position", 1.0, None   # the lane is the fader
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert shape_of(r.view).rate[plane] == pytest.approx(-ROT_RATE_MAX + 2 * ROT_RATE_MAX / CEIL)
    router.table.remove(row)
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert not r.reg[pid].modulated and shape_of(r.view).rate[plane] == 1.0
    added = router.table.add(Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5))
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert r.reg["shape.1.bright"].modulated
    assert added in router.table.mods()


def test_the_mod_vector_is_rebuilt_when_modifiers_change_and_never_per_frame():
    _src, a, b = _pair()
    a.table.add_modifier("scale", ["lane@analyzer:0"], a.reg, mul=2.0)
    b.table.add_modifier("scale", ["lane@analyzer:1"], b.reg)
    b.table.add_modifier("scale", ["mod:1"], b.reg, mul=0.5)
    chain = np.array([0.2 * CEIL, 0.6 * CEIL])
    feed(a, chain)
    a.modulate()
    feed(b, chain)
    b.modulate()
    built = {r: (r.feeds["mod"], r.labels["mod"]) for r in (a, b)}
    for _ in range(5):
        for r in (a, b):
            feed(r, chain)
            r.modulate()
            assert r.feeds["mod"] is built[r][0] and r.labels["mod"] is built[r][1]
    assert built[a][0][1] == pytest.approx(0.4)
    assert built[b][0][1] == pytest.approx(0.6) and built[b][0][2] == pytest.approx(0.3)


def _change_a_row(r, router, held):
    router.table.add(Binding("lane@analyzer:0", "shape.1.speed", "push", 0.5))


def _change_a_macro(r, router, held):
    router.table.set_macros({"macro.1": {"subs": [{"base": "shape.1.speed", "from": 0.0, "to": 1.0}]}})


def _change_a_modifier(r, router, held):
    router.table.add_modifier("scale", ["lane@analyzer:0"], r.reg)


def _change_a_banks_voices(r, router, held):
    r.lfos.add()


def _change_node_mode_holds(r, router, held):
    held.add("shape.1.bright")


def _change_the_registrys_params(r, router, held):
    r.reg.continuous("view.extra", "extra", lambda: 0.5, lambda v: None)


@pytest.mark.parametrize("change", [
    _change_a_row, _change_a_macro, _change_a_modifier, _change_a_banks_voices,
    _change_node_mode_holds, _change_the_registrys_params,
], ids=["rows", "macros", "modifiers", "voice_ids", "node_mode_holds", "registry_params"])
def test_the_plan_is_rebuilt_on_each_change_it_depends_on_and_only_then(change, tmp_path):
    r = rig(tmp_path=tmp_path, full=True)
    router = Router(r.reg, Bindings([Binding("lfo:0", "shape.1.bright", "push", 0.5)]))
    router.use_lfos(r.lfos, r.clock)
    held: set[str] = set()
    router.table.node_desk = NS(holding=lambda: frozenset(held), routed=list, pressed=list)
    now = [1.0]

    def frame():
        now[0] += 1 / 60
        feed(router, r.chain)
        router.modulate(1 / 60, now=now[0])
        r.reg.apply()
        return router.modgraph

    plan = frame()
    for _ in range(3):
        assert frame() is plan                      # an idle frame keeps the plan
    change(r, router, held)
    rebuilt = frame()
    assert rebuilt is not plan                      # the change made a new one
    for _ in range(3):
        assert frame() is rebuilt                   # and only the change did
