"""A load replaces what the patch owns and nothing else, and is one undo step."""

from __future__ import annotations

import json

import pytest
from support.loadable import boot as boot_loadable
from support.loadable import put
from support.undo import boot, frames

from hyperspace import graphview, loadable, patches, routing
from hyperspace.params import (
    CHASE_PARAM,
    PATCH_GROUPS,
    is_shared_meta_id,
    part_of,
)
from hyperspace.routing import Binding, is_meta_row
from hyperspace.undo import SETTLE_S
from library._1 import ONE_HAND, TWO_HANDS, Two

DESK = [{"source": "cc:*:16", "target": "view.speed", "op": "abs", "feedback": "ring"},
        {"source": "note:0:86", "target": "view.points", "op": "toggle", "feedback": "led"}]
MACROS = {"macro.1": {"label": "Heat", "subs": [
    {"base": "view.depth4", "from": 0.2, "to": 0.8},
    {"depth": {"source": "hand:7", "target": "view.bright"}, "from": 0.0, "to": 1.0}]}}

BOTH_WAYS = [("a", "b"), ("b", "a")]


@pytest.fixture()
def rig(tmp_path):
    return boot_loadable(tmp_path)


def expected(lib, values):
    """Every patch param: the file's value, else the value its object
    was built with (`_fresh_of`, never a `default.json`)."""
    out = {}
    for g in PATCH_GROUPS:
        out.update({k: v for k, v in lib._fresh_of(g).items()
                    if part_of(lib.reg[k]) == "patch"})
    out.update(values)
    return {k: out[k] for k in lib.reg.snapshot(part="patch") if k in out}


def test_a_load_sets_every_patch_param_to_the_file_or_its_build_value(rig):
    lib, reg, table = rig.lib, rig.reg, rig.router.table
    reg["view.bright"].set(3.3)                         # a view base off default
    reg["view.lines"].set(not reg["view.lines"].value)  # a toggle
    reg["ghost.alpha"].set(0.2)                         # a hands value
    table.add(Binding("hand:7", "view.speed", "push", 0.3))    # a hand route
    keys = [b.to_json() for b in table.bindings
            if b.op not in routing.MOD_OPS and b.layer != "preset"]
    values = {"view.shape": 4, "fx.on": True, "lfo.1.depth": 0.25}
    routes = [{"source": "lfo:0", "target": "camera.zoom", "op": "push", "value": 0.1},
              {"source": "lane:2", "target": "view.bright", "op": "push", "value": 0.2,
               "enabled": False}]
    put(rig.home, "PARTIAL", values=values, routes=routes)
    assert rig.loaded_patch.load("PARTIAL") == []
    assert reg.snapshot(part="patch") == expected(lib, values)
    assert rig.view.shape == 4 and reg["lfo.1.depth"].value == 0.25
    assert reg["view.bright"].value == lib.defaults("view")["view.bright"]
    assert reg["ghost.alpha"].value == lib.defaults("ghost")["ghost.alpha"]
    assert [b.to_json() for b in table.routes()] == routes   # exactly the file's, disabled too
    assert [b.to_json() for b in table.bindings
            if b.op not in routing.MOD_OPS and b.layer != "preset"] == keys
    assert table.desk() == []                               # the file's `desk: []`
    assert rig.loaded_patch.current == "PARTIAL" and not lib.is_dirty("loadable")

    # an old file's module labels name nothing, and a missing id is the build value
    fresh = lib._fresh_of("camera")
    other = {pid: (v + 0.5 if isinstance(v, float) else v) for pid, v in fresh.items()}
    folder = rig.home / "patches" / "camera"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "default.json").write_text(json.dumps(
        {"schema": "hyperspace.patch/2", "name": "default", "values": other}))
    lib._sync()
    assert lib.default_name("camera") == "default"
    lib.label("camera", "stale")                          # a label from before
    put(rig.home, "LABELS", schema="hyperspace.preset/9", values={"camera.zoom": 1.25},
        modules={"camera": "default", "fx": "trip"})
    rig.loaded_patch.load("LABELS")
    assert lib.current("camera") is None
    assert lib.current("fx") is None and not lib.is_dirty("camera")
    assert reg["camera.zoom"].base == pytest.approx(1.25)
    left = next(pid for pid, v in fresh.items() if pid != "camera.zoom"
                and isinstance(v, float) and pid in reg)
    assert reg[left].base == fresh[left]
    assert reg[left].base != other[left]                  # no default.json
    doc = rig.loaded_patch.document("LABELS")
    assert "modules" not in doc and doc["schema"] == "hyperspace.loadable/16"
    reg["camera.zoom"].set(1.5)
    assert lib.is_dirty("camera")                           # the dot is live against the load


# --- a load under a live route: the chase rig

def _routed(r, pid):
    """A hand axis pushing `pid` as the real router drives it; `out_value` is its
    reading (rests at 0.5), which the frame loop feeds."""
    for row in r.table.routes_to(pid):
        r.table.remove(row)
    r.table.add(Binding("hand:0", pid, "push", 1.0, rest=0.5))
    r.out_value = [0.5]
    _settle(r)
    r.undo.clear()
    return r.reg[pid]


def _go(r, n=1):
    frames(r, n, hand=lambda _t: [r.out_value[0]] * 16)


def _settle(r):
    _go(r, int(SETTLE_S * 60) + 5)


def test_a_file_naming_the_retired_effects_bypass_and_mix_loads_without_a_word(rig):
    """`fx.on` and `fx.mix` name nothing any more: a file's value, route, desk row or macro
    subscriber (by base or by a route's depth) on either is dropped without a note, the rest
    of the file lands, and a save writes neither back."""
    lib, reg, table = rig.lib, rig.reg, rig.router.table
    assert "fx.on" not in reg and "fx.mix" not in reg
    put(rig.home, "OLD FX",
        values={"fx.on": False, "fx.mix": 0.25, "view.bright": 1.5},
        routes=[{"source": "lfo:0", "target": "fx.mix", "op": "push", "value": 0.3},
                {"source": "lane:2", "target": "view.speed", "op": "push", "value": 0.2}],
        desk=[{"source": "note:0:86", "target": "fx.on", "op": "toggle"},
              {"source": "cc:*:16", "target": "view.speed", "op": "abs"}],
        macros={"macro.1": {"label": "INT", "subs": [
            {"base": "fx.mix", "from": 0.0, "to": 0.8},
            {"depth": {"source": "lfo:0", "target": "fx.mix"}, "from": 0.0, "to": 1.0},
            {"base": "view.speed", "from": 0.5, "to": 1.5}]}})
    lib.warning = ""
    assert rig.loaded_patch.load("OLD FX") == []
    assert rig.loaded_patch.notes == [] and lib.warning == ""
    assert reg["view.bright"].base == pytest.approx(1.5)
    assert [b.target for b in table.routes()] == ["view.speed"]
    assert [b.target for b in table.desk()] == ["view.speed"]
    assert table.macros_doc()["macro.1"] == {
        "label": "INT", "subs": [{"base": "view.speed", "from": 0.5, "to": 1.5}]}
    saved = json.loads(rig.loaded_patch.save_as("OLD FX AGAIN").read_text())
    assert not {"fx.on", "fx.mix"} & set(saved["values"])
    assert all(r["target"] not in ("fx.on", "fx.mix")
               for r in (*saved["routes"], *saved["desk"]))
    assert "fx." not in json.dumps(saved["macros"])


@pytest.mark.parametrize("pid, saved_after_commit, undoes", [
    ("view.bright", False, "base and shown"),
    ("view.bright", True, "base"),
    ("rot.phase.XY", False, None),
])
def test_a_load_under_a_live_route_lands_the_saved_base_plus_the_route(
        tmp_path, pid, saved_after_commit, undoes):
    r = boot(tmp_path / "home")
    p = _routed(r, pid)
    if not saved_after_commit:
        r.loaded_patch.save_as("LOOK")
    saved = p.norm
    r.out_value[0] = 0.6
    _go(r, 2)
    offset = p.eff_norm - p.norm
    assert offset > 0
    r.reg[CHASE_PARAM].set(True)
    _go(r, 2)
    r.reg[CHASE_PARAM].set(False)
    _settle(r)
    committed, shown = p.norm, p.eff_norm
    assert committed == pytest.approx(saved + offset) and shown == pytest.approx(committed)
    if saved_after_commit:
        r.loaded_patch.save_as("LOOK")                  # the committed value, in a file
        saved = committed
    r.loaded_patch.load("LOOK")
    _go(r, 2)
    p = r.reg[pid]
    assert p.norm == pytest.approx(saved)
    assert p.eff_norm == pytest.approx(saved + offset), "base plus the route, in full"
    assert r.undo.undo()
    _go(r, 2)
    if undoes:
        assert p.norm == pytest.approx(committed)
    if undoes == "base and shown":
        assert p.eff_norm == pytest.approx(shown)


def test_a_load_replaces_the_desk_layer_and_the_macros(rig):
    lib, reg, table = rig.lib, rig.reg, rig.router.table
    meta_rows = [b.to_json() for b in table.midi() if b.layer != "preset"]
    table.set_layer("global")
    put(rig.home, "DESKED", values={"macro.1": 0.5, "view.depth4": 1.0},
        routes=[{"source": "hand:7", "target": "view.bright", "op": "position"}],
        # MASTER: invariant (the track faders are layered)
        desk=[*DESK, {"source": "cc:0:14", "target": "view.bright", "op": "abs"}],
        macros=MACROS)
    rig.loaded_patch.load("DESKED")
    assert loadable.desk_json(table.desk()) == DESK and table.layer == "preset"
    assert any("cc:0:14 → view.bright" in n and "invariant" in n for n in rig.loaded_patch.notes)
    assert rig.loaded_patch.desk_notes and "cc:0:14" in rig.loaded_patch.desk_notes[0]
    assert [b.to_json() for b in table.midi() if b.layer != "preset"] == meta_rows
    assert table.macros_doc() == MACROS
    depth4 = reg["view.depth4"]
    assert depth4.norm == pytest.approx(0.5, abs=1e-6)        # 0.2 + 0.5 * (0.8 - 0.2)
    assert not lib.is_dirty("loadable")                        # landed before the clean reference
    assert rig.router.follow_macros() == []                   # nothing left to land next frame
    put(rig.home, "DARK", desk=[], macros={})
    rig.loaded_patch.load("DARK")
    assert table.desk() == [] and table.macros_doc() == {}
    assert [b.to_json() for b in table.midi() if b.layer != "preset"] == meta_rows


def test_a_load_never_touches_a_shared_meta_param(rig, tmp_path):
    from hyperspace.params import in_group

    lib, reg = rig.lib, rig.reg
    table = rig.router.table
    m = reg["ghost.mirror"]
    assert m in reg.group("ghost") and not in_group(m, "ghost")
    assert "ghost.mirror" not in reg.snapshot("ghost") and "ghost.mirror" not in lib._fresh_of("ghost")
    lib.label("ghost", None)
    m.set(True)
    assert not lib.is_dirty("ghost")             # the mirror moved: no ghost dot
    reg["ghost.alpha"].set(0.2)
    assert lib.is_dirty("ghost")
    lib.reset("ghost")
    assert m.value is True and reg["ghost.alpha"].value == pytest.approx(0.6)
    (rig.home / "patches" / "ghost").mkdir(parents=True, exist_ok=True)
    (rig.home / "patches" / "ghost" / "dim.json").write_text(json.dumps(
        {"schema": patches.SCHEMA, "group": "ghost", "name": "dim",
         "values": {"ghost.alpha": 0.3, "ghost.mirror": False}}))
    lib._sync()
    lib.load("ghost", "dim")
    assert m.value is True and reg["ghost.alpha"].value == pytest.approx(0.3)

    # tempo and the desk's slew keep their values through patch and install loads
    shared = {pid: reg[pid].value for pid in ("tempo.bpm", "desk.slew")}
    put(rig.home, "SHARED", values={"view.shape": 2})
    rig.loaded_patch.load("SHARED")
    lib.install.load_slot(0)
    assert {pid: reg[pid].value for pid in shared} == shared

    # the meta controller's own master row stays through a load that drops a patch's
    master = [b for b in table.bindings if b.target == "output.dim" and is_meta_row(b)]
    assert master
    put(rig.home, "LEANS", routes=[
        {"source": "hand:left.y", "target": "output.dim", "op": "push", "value": 0.375}])
    rig.loaded_patch.load("LEANS")
    assert all(any(x is b for x in table.bindings) for b in master)
    assert not table.routes_to("output.dim")


def test_tempo_is_one_clock_no_patch_load_or_deck_switch_moves(tmp_path):
    """The tempo, the downbeat and the nudge are the meta controller's: both decks step
    on one clock, and a patch saying another tempo, a new patch, the default patch and the
    panel moving to the other deck leave it where the performer put it."""
    from support.meta_controller import _pointed

    m = _pointed(boot(tmp_path / "home"))
    one, two, meta = m.one, m.two, m.meta
    clock = one.clock
    assert two.clock is clock and one.router.sources.clock is clock is two.router.sources.clock
    assert one.reg["tempo.bpm"] is two.reg["tempo.bpm"]           # one param, shared
    one.reg["tempo.bpm"].set(128.0)
    one.reg["tempo.nudge"].set(0.1)
    one.reg["lfo.trigger"].fire()
    held = (clock.bpm, clock.t0, clock.nudge, clock.epoch)
    assert held[0] == pytest.approx(128.0)
    put(m.r.home, "SLOW", values={"tempo.bpm": 90.0, "view.shape": 2}, lfos=[1, 2])
    m.r.lib.poll()
    for deck in (one, two):
        deck.loaded_patch.load("SLOW")
        assert deck.lfos.ids() == [1, 2]
        assert (clock.bpm, clock.t0, clock.nudge, clock.epoch) == held
        deck.loaded_patch.new()
        deck.loaded_patch.default()
        assert (clock.bpm, clock.t0, clock.nudge, clock.epoch) == held
    meta.point_panel(two)
    meta.point_panel(one)
    assert (clock.bpm, clock.t0, clock.nudge, clock.epoch) == held


def _ids(reg) -> list[str]:
    return list(reg._p)


@pytest.mark.parametrize("dropper,holder", BOTH_WAYS)
def test_a_deck_load_never_reaches_the_shared_table_or_the_other_deck(tmp_path, dropper, holder):
    two = Two(tmp_path / "home")
    # a hands node taken with the mirror on starts flipped, on either deck
    two.a.reg["ghost.mirror"].set(True)
    two.land(two.a, "Glass", TWO_HANDS)
    two.land(two.b, "Glass", TWO_HANDS)
    assert two.a.graph.states["ghost.2"].mirror and two.b.graph.states["ghost.2"].mirror
    assert two.a.graph.states["ghost.2"] is not two.b.graph.states["ghost.2"]
    two.a.reg["ghost.mirror"].set(False)
    assert not two.a.graph.states["ghost.2"].mirror and not two.b.graph.states["ghost.2"].mirror

    drops, holds = two.decks[dropper], two.decks[holder]
    held, shared, serial = _ids(holds.reg), _ids(two.meta), holds.reg.serial
    state = holds.graph.states["ghost.2"]
    assert "ghost.2.alpha" in holds.reg

    two.land(drops, "Plain", ONE_HAND)

    assert "ghost.2.alpha" not in drops.reg           # (it did drop it)
    assert _ids(holds.reg) == held and holds.reg.serial == serial
    assert _ids(two.meta) == shared
    # the one mirror still reaches the node the other deck holds
    two.a.reg["ghost.mirror"].set(True)
    assert state.mirror is True and holds.graph.states["ghost.2"] is state
    two.b.reg["ghost.mirror"].set(False)
    assert state.mirror is False

    # sections filled, emptied and swept on one deck leave the other as it was
    shared = {p.id: p for p in two.meta}
    other = {p.id: p for p in holds.reg}
    rows = [b for b in holds.table.bindings if is_meta_row(b)]
    many = {"nodes": [{"kind": "hands", "into": "scene"}, {"kind": "hands", "instance": 2},
                      {"kind": "hands", "instance": 3}]}
    two.land(drops, "Many", many)
    drops.lfos.add()
    drops.envs.add()
    two.land(drops, "Plain", ONE_HAND)
    for bank in (drops.lfos, drops.envs):
        bank.remove(bank.ids()[-1])

    def sweep():
        for prefix in ("fx.", "ghost.", "lfo.", "env.", "seq.", "switch", "mod."):
            drops.reg.remove_prefix(prefix)
    with pytest.warns(UserWarning, match="is shared"):
        sweep()

    assert {p.id: p for p in two.meta} == shared
    assert {p.id: p for p in holds.reg} == other
    assert all(x is y for x, y in zip(rows, [b for b in holds.table.bindings if is_meta_row(b)],
                                      strict=True))
    assert is_shared_meta_id("ghost.mirror")


def test_a_load_undo_restores_the_previous_groups_and_group_floor(tmp_path):
    r = boot(tmp_path / "home")
    lp = r.loaded_patch
    put(r.home, "BASE", groups=[{"id": "group.5", "name": "old", "nodes": ["macro.1", "macro.2"]}])
    put(r.home, "OTHER", groups=[{"id": "group.2", "name": "new", "nodes": ["macro.3"]}])
    assert lp.load("BASE") == []

    def edit():
        e = graphview.Edit(table=r.table, reg=r.reg, router=r.router, graph=lp.graph)
        e.loaded_patch = lp
        return e

    # a number handed out and given back stays used: the floor is above every group held
    entry, _ = edit().group(["macro.4", "macro.5"])
    assert entry["id"] == "group.6"
    assert edit().ungroup("group.6") is None
    r.undo.clear()
    before, high = [dict(g) for g in lp.groups], lp.group_high
    assert [g["id"] for g in before] == ["group.5"] and high == 6

    assert lp.load("OTHER") == []
    assert [g["id"] for g in lp.groups] == ["group.2"] and lp.current == "OTHER"
    assert r.undo.undo()
    assert [dict(g) for g in lp.groups] == before
    assert lp.group_high == high and lp.current == "BASE"

    # a new group never reuses a number
    again, _ = edit().group(["macro.4", "macro.5"])
    assert again["id"] == "group.7"

    # a member deleted by any road leaves its group in the same operation
    n = r.deck.lfos.add()
    lfo_id = f"lfo.{n}"
    lp.groups.append({"id": "group.8", "name": "mix", "nodes": [lfo_id, "macro.6"], "open": False})
    r.deck.lfos.remove(n)
    group = next(g for g in lp.groups if g["id"] == "group.8")
    assert group["nodes"] == ["macro.6"]
    assert lfo_id not in {c for g in lp.document("x")["groups"] for c in g["nodes"]}
