"""GRAPH's read as JSON, for a client in another process: a client's view
written as JSON and read back equal, its shared parts shared, for every
loadable patch; and the read sent only as far as it moved since what the
client holds (`Surface.graph_json`, `graphmodel.Held`)."""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import graphmodel, library, routing, surface, undo
from hyperspace.surface import Command, Refusal
from hyperspace.surface.refusal import BAD_COMMAND, ROLE
from hyperspace.surface.wire import server as wire_server

ROOT = Path(__file__).resolve().parents[2]
LOADABLE = sorted((ROOT / "loadable").rglob("*.json"))
TUNNEL = ROOT / "loadable" / "kinetic" / "kinetic-tunnel.json"
STEADY_BYTES = 4096             # an answer of a frame whose shape held, at most


def _engine(home: Path, patch: Path):
    r = boot(home)
    folder = home / library.LOADABLE / patch.parent.name
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(patch, folder / patch.name)
    assert r.loaded_patch.load(f"{patch.parent.name}/{patch.stem}") == []
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.me = r.api.hello("panel", role=surface.PANEL)
    return r


def _step(r) -> None:
    """One engine frame: the slot, the modulation, the apply."""
    r.t += DT
    r.clock.tick(r.t)
    r.cd.poll(DT, r.t)
    r.undo.tick(r.t)
    r.router.modulate()
    r.reg.apply()


@pytest.fixture()
def tunnel(tmp_path):
    r = _engine(tmp_path / "home", TUNNEL)
    _step(r)                            # the router's first frame names its voices: a new shape
    yield r
    undo.install(None)


def _crossed(doc):
    return wire_server.decode(wire_server.encode(doc))


def _shared(view: graphmodel.View) -> None:
    """The parts a client's view shares are shared: a group's members and a
    cluster's head and members are the view's nodes, a group's and a
    cluster's rows its cables."""
    nodes = {id(n) for n in view.nodes}
    cables = {id(c) for c in view.cables}
    for g in view.groups:
        assert all(id(m) in nodes for m in g.members if view.node(m.id) is not None)
        assert all(id(c) in cables for cs in g.rows.values() for c in cs
                   if any(c.id == x.id for x in view.cables))
    for c in view.clusters:
        assert view.node(c.head.id) is None or view.node(c.head.id) is c.head


@pytest.mark.parametrize("patch", LOADABLE, ids=[p.stem for p in LOADABLE])
def test_every_loadable_patchs_view_crosses_as_json_and_reads_back_equal(patch, tmp_path):
    r = _engine(tmp_path / "home", patch)
    try:
        shut = r.api.graph(r.me)
        for opened in ((), sorted(n.id for n in shut.nodes)):
            view = r.api.graph(r.me, opened)
            doc = view.to_json()
            assert wire_server.unfit(doc) is None
            crossed = _crossed(doc)
            assert json.dumps(crossed) == json.dumps(json.loads(wire_server.encode_json(doc)))
            back = graphmodel.View.from_json(crossed)
            assert back == view
            assert back.to_json() == doc
            _shared(back)
            assert [type(n.ref) for n in back.nodes] == [type(n.ref) for n in view.nodes]
            assert [c.ref for c in back.cables] == [c.ref for c in view.cables]
    finally:
        undo.install(None)


def test_values_keep_their_types_through_json():
    x = (1, 1.0, math.inf, -math.inf, "a", None, True, frozenset({"b", "a"}), [1, (2, 3)],
         {"k": (1,)}, {1: "one"}, graphmodel.RowRef("a", "b", value=0.5),
         graphmodel.WireRef("scene", "output.all.image"))
    back = graphmodel.json_value(_crossed(graphmodel.value_json(x)))
    assert back == x and [type(v) for v in back] == [type(v) for v in x]
    assert type(back[8][1]) is tuple and type(back[9]["k"]) is tuple
    nan = graphmodel.json_value(_crossed(graphmodel.value_json(math.nan)))
    assert math.isnan(nan)


def test_the_engines_own_view_has_no_json_form(tunnel):
    from hyperspace.surface import graphread
    live = graphread.live(tunnel.api, tunnel.me, tunnel.deck)
    with pytest.raises(TypeError, match="engine's own view"):
        live.to_json()
    with pytest.raises(TypeError, match="no JSON form"):
        graphmodel.value_json(object())


def test_the_wire_server_writes_a_view_as_its_json(tunnel):
    view = tunnel.api.graph(tunnel.me)
    assert wire_server.unfit({"answer": view}) is None
    assert wire_server.encode({"answer": view}) == wire_server.encode({"answer": view.to_json()})


@pytest.mark.parametrize("opened", ["none", "all"])
def test_a_held_view_follows_the_engines_sent_only_what_moved(tunnel, opened):
    r, held = tunnel, graphmodel.Held()
    ids = sorted(n.id for n in r.api.graph(r.me).nodes) if opened == "all" else []
    first = _crossed(r.api.graph_json(r.me, ids, held.since()))
    assert "view" in first
    view = held.take(first)
    sizes, moved = [], 0
    for _ in range(90):
        _step(r)
        got = r.api.graph_json(r.me, ids, held.since())
        data = wire_server.encode(got)
        sizes.append(len(data))
        moved += "readings" in got
        assert "view" not in got and got["shape"] == first["shape"]
        assert held.take(wire_server.decode(data)) is view          # the same view, moved in place
        assert view == r.api.graph(r.me, ids)
    assert moved > 60                   # the LFOs run: most frames move a reading
    assert max(sizes) <= STEADY_BYTES
    assert len(wire_server.encode(first)) > 20 * STEADY_BYTES


def test_nothing_moved_is_answered_with_the_shape_and_serial_alone(tunnel):
    r, held = tunnel, graphmodel.Held()
    held.take(_crossed(r.api.graph_json(r.me, [], None)))
    got = r.api.graph_json(r.me, [], held.since())
    assert got == {"shape": held.shape, "serial": held.serial}


def test_a_client_behind_by_more_than_a_read_is_sent_every_reading(tunnel):
    r, a, b = tunnel, graphmodel.Held(), graphmodel.Held()
    a.take(_crossed(r.api.graph_json(r.me, [], None)))
    b.take(_crossed(r.api.graph_json(r.me, [], None)))
    for _ in range(3):                  # reads `b` never saw
        _step(r)
        a.take(_crossed(r.api.graph_json(r.me, [], a.since())))
    got = _crossed(r.api.graph_json(r.me, [], b.since()))
    assert "view" not in got
    b.take(got)
    assert b.view == r.api.graph(r.me)


def test_a_new_shape_sends_the_whole_view_again(tunnel):
    r, held = tunnel, graphmodel.Held()
    before = held.take(_crossed(r.api.graph_json(r.me, [], None)))
    r.table.add(routing.Binding("lfo:0", "shape.1.speed", "push", 0.25))
    got = _crossed(r.api.graph_json(r.me, [], held.since()))
    assert "view" in got and got["shape"] != before and held.take(got) is not before
    assert held.view == r.api.graph(r.me)
    assert any(c.dst_port == "mod:shape.1.speed" for c in held.view.cables)


def test_a_landing_by_command_is_read_as_a_new_shape(tunnel):
    r, held = tunnel, graphmodel.Held()
    held.take(_crossed(r.api.graph_json(r.me, [], None)))
    shape = held.shape
    r.cd.send(r.me, surface.Batch(r.me.id, (Command("add_node", "modifier", {"of": "smooth"}),)))
    _step(r)
    got = _crossed(r.api.graph_json(r.me, [], held.since()))
    assert got["shape"] != shape and "view" in got
    assert held.take(got) == r.api.graph(r.me)


def test_an_answer_for_a_shape_not_held_lets_the_view_go(tunnel):
    held = graphmodel.Held()
    held.take(_crossed(tunnel.api.graph_json(tunnel.me, [], None)))
    assert held.take({"shape": held.shape + 1, "serial": 0}) is None
    assert held.since() is None
    assert held.take(None) is None


def test_the_json_read_is_the_panels_and_says_what_it_holds_as_two_numbers(tunnel):
    r = tunnel
    other = r.api.hello("desk", role=surface.PERFORMER)
    assert r.api.graph_json(other, [], None).code == ROLE
    for since in ("1,2", [1], [1, "2"], [True, 0], {"shape": 1}):
        got = r.api.graph_json(r.me, [], since)
        assert isinstance(got, Refusal) and got.code == BAD_COMMAND
    assert r.api.graph_json(r.me, "x", None).code == BAD_COMMAND


# a randomized client's edits: a route on and off, a modifier added, a node
# dropped, a group made and let go, the other patch loaded (a new layout
# serial), undo and redo, other nodes opened, and frames with nothing edited
EDITS = ("route", "unroute", "add_node", "drop", "group", "ungroup", "load", "undo", "undo",
         "redo", "open", "frames")
OTHER = ROOT / "loadable" / "flow" / "flow-obstacle.json"


def _edit(r, rng, opened: list[str]) -> list[str]:
    """One random edit of `EDITS` on engine `r`, landed and settled; the
    nodes the client has opened after it."""
    view = r.api.graph(r.me, opened)
    kind = rng.choice(EDITS)
    cmd = None
    if kind == "route":
        taken = {b.target for b in r.table.bindings}
        free = sorted(p.id for p in r.reg if p.modulatable and p.id not in taken)
        cmd = Command("route", rng.choice(free), {"source": f"lfo:{rng.randrange(4)}", "depth": 0.3})
    elif kind == "unroute":
        rows = [c.ref for c in view.cables if c.kind == "route"]
        if rows:
            row = rng.choice(rows)
            cmd = Command("unroute", row.target, {"source": row.source})
    elif kind == "add_node":
        cmd = Command("add_node", "modifier", {"of": rng.choice(("smooth", "scale"))})
    elif kind == "drop":
        ids = [n.id for n in view.nodes if n.id.startswith("render:") or n.kind == "modifier"]
        if ids:
            cmd = Command("drop", rng.choice(ids))
    elif kind == "group":
        frame = [n.id for n in view.nodes if n.id.startswith("render:")]
        if frame:
            cmd = Command("group", "", {"nodes": rng.sample(frame, min(len(frame), rng.randint(1, 2)))})
    elif kind == "ungroup":
        if view.groups:
            cmd = Command("ungroup", rng.choice(view.groups).id)
    elif kind == "load":
        here = (r.loaded_patch.landing or (None,))[0]
        name = next(f"{p.parent.name}/{p.stem}" for p in (TUNNEL, OTHER)
                    if f"{p.parent.name}/{p.stem}" != here)
        cmd = Command("load", library.LOADABLE, {"name": name, "air": True})
    elif kind in ("undo", "redo"):
        cmd = Command(kind)
    elif kind == "open":
        ids = sorted(n.id for n in view.nodes)
        opened = sorted(rng.sample(ids, rng.randint(0, min(len(ids), 6))))
    if cmd is not None:
        r.cd.send(r.me, surface.Batch(r.me.id, (cmd,)))
    for _ in range(SETTLE):
        _step(r)
    return opened


def _structure(view: graphmodel.View) -> dict:
    """`view` as JSON less its ports' readings, which a read refreshes only
    as far as a collapsed node shows (`graphread.read`)."""
    doc = view.to_json()
    for p in doc["ports"]:
        p.pop("live", None)
    return doc


def _as_cold(r, opened: list[str]) -> None:
    """The view `r`'s client reads, built again from what it was, equals one
    a client that never read builds whole: the same JSON, but for the readings
    of ports a collapsed node does not show."""
    cold = r.api.hello("cold", role=surface.PANEL)
    try:
        warm, whole = r.api.graph(r.me, opened), r.api.graph(cold, opened)
        assert _structure(warm) == _structure(whole)
    finally:
        r.api.bye(cold.id)


@pytest.mark.parametrize("seed", [*range(2), *(pytest.param(k, marks=pytest.mark.slow) for k in range(2, 8))])
def test_a_held_view_equals_a_whole_read_through_random_edits_undos_and_lost_answers(tmp_path, seed):
    """After each random edit (`_edit`) the client reads as a panel in another
    process does; one answer in about six is lost, and one in about eight is
    held back and taken after a newer one. Every answer taken in order
    leaves the client's view equal to a whole read of the engine's, and the
    engine's view, built again from what the client's last build kept, equals
    one a client that never read builds whole (`_as_cold`)."""
    import random
    rng = random.Random(seed)
    r = _engine(tmp_path / "home", TUNNEL)
    folder = tmp_path / "home" / library.LOADABLE / OTHER.parent.name
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(OTHER, folder / OTHER.name)
    try:
        _step(r)
        held, opened, late, shapes = graphmodel.Held(), [], None, set()
        for _ in range(40):
            opened = _edit(r, rng, opened)
            _as_cold(r, opened)
            got = _crossed(r.api.graph_json(r.me, opened, held.since()))
            shapes.add(got["shape"])
            luck = rng.random()
            if luck < 0.16:
                continue                                    # lost
            if luck < 0.28 and late is None:
                late = got                                  # taken after the next
                continue
            held.take(got)
            assert held.view is not None and held.view == r.api.graph(r.me, opened)
            if late is not None:
                held.take(late)                             # an older answer, out of order
                late = None
                _step(r)
                held.take(_crossed(r.api.graph_json(r.me, opened, held.since())))
                assert held.view is not None and held.view == r.api.graph(r.me, opened)
        assert len(shapes) > 8                              # the edits moved the shape
    finally:
        undo.install(None)


# the loadable patch whose whole view is the largest (`tools/graph_json_cost.py`'s first row)
LARGEST = "kinect/kinect-mirror"
# a shape change's frame-thread stages, each at most this many times what
# the standard library's `json` takes to encode the same answer
# (`wire.server.encode_json`), on the same machine at the same time, so the
# budget scales with the machine; each in the thread's own CPU time
# (`time.thread_time`), so a runner whose other processes hold the CPU moves
# none: on Linux that encoding is about 1.3 ms, the wire's own (`encode`,
# orjson) 0.18 times it, the writing (`graphmodel.view_json`) 1.7 times it
# and the build (`graphread.read`, again from what the client's last build
# kept) 5.2 times it
ENCODE_BUDGET = 0.4
JSON_BUDGET = 3.0
BUILD_BUDGET = 6.5


def test_a_shape_change_on_the_largest_patch_costs_the_frame_within_its_budget():
    import time

    from tools.graph_json_cost import engine, shape_change
    with engine(LARGEST) as r:
        runs = [shape_change(r, [], clock=time.thread_time) for _ in range(15)]
    least = {k: min(x[k] for x in runs) for k in ("build", "json", "encode", "stdlib")}
    assert least["encode"] <= ENCODE_BUDGET * least["stdlib"], least
    assert least["json"] <= JSON_BUDGET * least["stdlib"], least
    assert least["build"] <= BUILD_BUDGET * least["stdlib"], least


def test_a_layered_row_is_shadowed_once_an_invariant_row_takes_its_control_and_freed_after(tunnel):
    r = tunnel
    b = next(x for x in r.table.bindings if x.is_midi and x.layer is not None)
    cid = f"set:{b.source}>{b.target}"

    def shadowed() -> bool:
        c = next(c for c in r.api.graph(r.me).cables if c.id == cid)
        _as_cold(r, [])
        return "under an invariant control" in c.label and c.off
    assert not shadowed()
    taken = {x.target for x in r.table.bindings}
    free = next(p.id for p in sorted(r.reg, key=lambda p: p.id) if p.id not in taken and not p.alias)
    inv = routing.Binding(b.source, free, "abs")
    r.table.add(inv)
    _step(r)
    assert shadowed()
    r.table.remove(inv)
    _step(r)
    assert not shadowed()


def test_what_a_client_kept_is_let_go_when_the_functions_that_read_it_are_new(tunnel, monkeypatch):
    from hyperspace import graphview
    r = tunnel
    r.api.graph(r.me)
    monkeypatch.setattr(graphview, "_sub_group", lambda pid, p: "reloaded")   # a reload's new function
    r.table.add(routing.Binding("lfo:0", "shape.1.speed", "push", 0.25))
    view = r.api.graph(r.me)
    groups = {p.group for n in view.nodes for p in n.ports
              if p.id.startswith("param:") and r.reg.get(p.param) is not None}
    assert groups == {"reloaded"}
