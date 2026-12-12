"""Node mode through the control API: the read of the controllers a patch can
point at a node, and the verbs that point one there and take it off, each one
undo step labelled with the client, refused in the node desk's words."""

# ruff: noqa: F811 — `rig` is the fixture of support.node_desk, taken as each test's argument

from support.meta_controller import DESK
from support.node_desk import pick_node, rig  # noqa: F401

from hyperspace import node_desk, nodemode, undo
from hyperspace.pointer import Pointer
from hyperspace.surface import PANEL, PERFORMER, Batch, Command, Surface
from hyperspace.surface.refusal import BAD_VALUE, BUSY, NO_NODE, REFUSED, ROLE


def _api(rig):
    api = Surface(meta=rig.meta)
    return api, api.hello("panel", role=PANEL, pointer=Pointer(rig.one))


def _land(api, me, *commands, dry=False):
    try:
        return api.land(Batch(me.id, tuple(commands), dry=dry), me)
    finally:
        undo.by_hand(False)


def _enter(node, role=DESK):
    return Command("enter_node_mode", node, {"role": role})


def test_the_read_names_each_controller_where_it_is_and_its_map_on_the_node(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    got = api.node_mode(me, node)
    assert got["node"] == node and got["pointable"]
    (c,) = got["controllers"]
    assert c == {"role": DESK, "kind": node_desk.KIND, "player": 1, "node": None, "on_here": True,
                 "refusal": None, "map": [], "targets": []}
    rig.nd1.enter(DESK, node)
    (c,) = api.node_mode(me, node)["controllers"]
    h = next(x for x in rig.nd1.held() if x.role == DESK)
    assert c["node"] == node and c["targets"] == [b.target for b in h.rows]
    assert c["map"][:len(h.rows)] == [f"{rig.nd1.control_word(DESK, b)} → {b.words}" for b in h.rows]
    assert c["map"][0].startswith("K1 → ")
    # on another node it says where it is, and no map
    other = next(n for n in sorted(rig.one.loaded_patch._pointable()) if n != node)
    (c,) = api.node_mode(me, other)["controllers"]
    assert c["node"] == node and c["map"] == [] and c["targets"] == []


def test_the_read_says_why_a_controller_may_not_enter(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    rig.desk.entry = {"profile": "generic"}
    (c,) = api.node_mode(me, node)["controllers"]
    assert c["refusal"] == node_desk.NO_SHAPE.format(role=DESK)
    rig.desk.entry = {"profile": "apc40"}


def test_the_read_of_a_node_node_mode_cannot_point_at_holds_no_controller(rig):
    api, me = _api(rig)
    assert api.node_mode(me, "render:nothing") == {"node": "render:nothing", "pointable": False,
                                                   "controllers": []}


def test_a_deck_with_no_node_desk_reads_none_and_refuses_the_verbs(rig):
    api, me = _api(rig)
    rig.one.table.node_desk = None
    assert api.node_mode(me, "lfo.1") is None
    got = _land(api, me, Command("leave_node_mode", DESK))
    assert not got.ok and got.refusal.code == REFUSED


def test_enter_lands_on_the_loaded_patch_and_brings_the_controller_here(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    rig.meta.point(DESK, rig.two)
    got = _land(api, me, _enter(node))
    assert got.ok, got.refusal
    assert got.results == [{"verb": "enter_node_mode", "id": node, "role": DESK}]
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) == node
    assert rig.meta.pointer(DESK).deck is rig.one and rig.nd1.rows()


def test_leave_takes_the_controller_off_its_node(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    rig.nd1.enter(DESK, node)
    got = _land(api, me, Command("leave_node_mode", DESK))
    assert got.ok and got.results == [{"verb": "leave_node_mode", "id": DESK}]
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) is None and not rig.nd1.rows()


def test_each_verb_is_one_undo_step_labelled_with_the_client_that_undoes_it(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    stack = rig.one.undo
    before = len(stack.stack)
    assert _land(api, me, _enter(node)).ok
    assert len(stack.stack) == before + 1 and stack.stack[-1].label.startswith(f"{me.id}: ")
    assert _land(api, me, Command("undo")).ok
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) is None and not rig.nd1.rows()
    assert _land(api, me, Command("redo")).ok
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) == node
    n = len(stack.stack)
    assert _land(api, me, Command("leave_node_mode", DESK)).ok
    assert len(stack.stack) == n + 1 and stack.stack[-1].label.startswith(f"{me.id}: ")
    assert _land(api, me, Command("undo")).ok
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) == node


def test_dry_says_it_would_land_and_writes_nothing(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    stack = rig.one.undo
    before = len(stack.stack)
    got = _land(api, me, _enter(node), dry=True)
    assert got.ok and got.dry
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) is None
    assert len(stack.stack) == before


def test_refusals_are_the_node_desks_words(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    got = _land(api, me, _enter(node, "nobody"))
    assert not got.ok and got.refusal.code == BAD_VALUE and "nobody" in got.refusal.words
    got = _land(api, me, _enter("render:nothing"))
    assert not got.ok and got.refusal.code == NO_NODE
    assert got.refusal.words == nodemode.NODE_GONE.format(node="nothing")
    rig.desk.entry = {"profile": "generic"}
    got = _land(api, me, _enter(node))
    assert not got.ok and got.refusal.code == REFUSED
    assert got.refusal.words == node_desk.NO_SHAPE.format(role=DESK)
    rig.desk.entry = {"profile": "apc40"}
    got = _land(api, me, Command("leave_node_mode", DESK))
    assert not got.ok and got.refusal.code == REFUSED and "no node" in got.refusal.words
    assert rig.one.loaded_patch.node_mode.of(1, node_desk.KIND) is None


def test_a_step_held_on_the_deck_makes_node_mode_wait(rig, monkeypatch):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    monkeypatch.setattr(type(rig.one.undo), "keeping", property(lambda _s: True))
    got = _land(api, me, _enter(node))
    assert not got.ok and got.refusal.code == BUSY


def test_node_mode_is_the_panels_alone_and_a_batch_of_its_own(rig):
    api, me = _api(rig)
    node, _ = pick_node(rig.one)
    them = api.hello("telephone", role=PERFORMER, pointer=Pointer(rig.one))
    assert api.node_mode(them, node).code == ROLE
    got = _land(api, them, _enter(node))
    assert not got.ok and got.refusal.code == ROLE
    got = _land(api, me, _enter(node), Command("leave_node_mode", DESK))
    assert not got.ok and "batch of its own" in got.refusal.words
