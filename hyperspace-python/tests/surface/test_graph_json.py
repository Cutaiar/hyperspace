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
from support import graph_edits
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


def _name(patch: Path) -> str:
    return f"{patch.parent.name}/{patch.stem}"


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


OTHER = ROOT / "loadable" / "flow" / "flow-obstacle.json"


@pytest.mark.parametrize("seed", [*range(2), *(pytest.param(k, marks=pytest.mark.slow) for k in range(2, 8))])
def test_a_held_view_equals_a_whole_read_through_random_edits_undos_and_lost_answers(tmp_path, seed):
    """After each random edit (`graph_edits.edit`) the client reads as a panel in another
    process does; one answer in about six is lost, and one in about eight is
    held back and taken after a newer one. Every answer taken in order
    leaves the client's view equal to a whole read of the engine's, and the
    engine's view, built again from what the client's last build kept, equals
    one a client that never read builds whole (`graph_edits.as_cold`)."""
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
            opened = graph_edits.edit(r, rng, opened, lambda: _step(r), [_name(TUNNEL), _name(OTHER)],
                                      SETTLE)
            graph_edits.as_cold(r, opened)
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
# the standard library takes to encode the same answer just after it: in C
# (`wire.server.encode_json`) for the wire's own encoding
# (`encode`, orjson: 0.18 times it on Linux) and the writing
# (`graphmodel.view_json`: 1.7), in Python (`iterencode`) for the build
# (`graphread.read`, again from what the client's last build kept: 1.0 to
# 1.2). Python is measured by Python because a machine that is loaded or
# clocked down slows it and C by different amounts. Each is in the thread's
# own CPU time (`time.thread_time`), and the ratio is taken change by change:
# the machine's speed moves between changes, so the least of each stage may
# come from different speeds
ENCODE_BUDGET = 0.4
JSON_BUDGET = 3.0
BUILD_BUDGET = 1.5
# the build's calls of Python functions, the same on every machine: again
# after a change, at most this share of a build from nothing (0.79), and from
# nothing at most this many a node and cable (179)
AGAIN_CALLS = 0.85
CALLS_EACH = 220


def test_a_shape_change_on_the_largest_patch_costs_the_frame_within_its_budget():
    import statistics
    import time

    from tools.graph_json_cost import engine, shape_change
    with engine(LARGEST) as r:
        runs = [shape_change(r, [], clock=time.thread_time) for _ in range(15)]

    def times(stage: str, yardstick: str) -> float:
        return statistics.median(x[stage] / x[yardstick] for x in runs)

    assert times("encode", "stdlib") <= ENCODE_BUDGET, runs
    assert times("json", "stdlib") <= JSON_BUDGET, runs
    assert times("build", "python") <= BUILD_BUDGET, runs


def _calls(fn, *args) -> tuple[int, object]:
    """How many Python functions `fn(*args)` calls, itself one, and what it returns."""
    import sys
    calls = 0

    def heard(frame, event, arg):
        nonlocal calls
        calls += event == "call"

    before = sys.getprofile()
    sys.setprofile(heard)
    try:
        got = fn(*args)
    finally:
        sys.setprofile(before)
    return calls, got


def test_a_build_after_a_shape_change_makes_fewer_calls_than_one_from_nothing():
    from hyperspace.surface import graphread
    from tools.graph_json_cost import engine
    with engine(LARGEST) as r:
        def read() -> tuple[int, object]:
            return _calls(graphread.read, r.api, r.me, r.deck, [])

        read()
        r.table.add(r.route)
        r.step()
        again, view = read()
        r.api.graph_reads.clear()
        whole, _ = read()
    assert again <= AGAIN_CALLS * whole, (again, whole)
    assert whole <= CALLS_EACH * (len(view.nodes) + len(view.cables)), whole


def test_a_layered_row_is_shadowed_once_an_invariant_row_takes_its_control_and_freed_after(tunnel):
    r = tunnel
    b = next(x for x in r.table.bindings if x.is_midi and x.layer is not None)
    cid = f"set:{b.source}>{b.target}"

    def shadowed() -> bool:
        c = next(c for c in r.api.graph(r.me).cables if c.id == cid)
        graph_edits.as_cold(r, [])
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
