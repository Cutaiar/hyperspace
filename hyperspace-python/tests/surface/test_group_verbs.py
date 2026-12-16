"""The loaded patch's groups through the control API: group, ungroup, rename,
open, leave, wire as saved and take over each land as one undo step named in
the edit layer's words, refuse in the edit layer's words writing nothing, ask
`dry` writing nothing, and are refused under a stale epoch; a group and its
take-over chip are read by value."""

from __future__ import annotations

import json
import shutil

import pytest
from support.graph_groups import BREATH
from support.patches import ACID_WASH
from support.undo import DT, SETTLE, boot, labels

from hyperspace import graphview, surface, undo
from hyperspace.library import PATCHES
from hyperspace.surface import Batch, ClientsDevice, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    lib = r.deck.loaded_patch.lib
    home = getattr(lib, "home", None) or lib.base.home
    (home / PATCHES).mkdir(exist_ok=True)
    shutil.copy(ACID_WASH, home / PATCHES / "acid-wash.json")
    (home / PATCHES / "breath.json").write_text(json.dumps(BREATH))
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *commands, **kw):
    got = []
    r.cd.send(c, Batch(c.id, tuple(commands), **kw), got.append)
    _frame(r)
    return got[0]


def _groups(r) -> list[dict]:
    return [dict(g) for g in r.deck.loaded_patch.groups]


def _wires(r) -> list[tuple[str, str]]:
    return [(w.src, w.dst) for w in r.deck.loaded_patch.graph.spec.all_wires()]


@pytest.fixture()
def held(rig):
    """The rig with breath spawned: a group of its own, its acid inside."""
    got = _send(rig, rig.panel, Command("spawn", "breath", {"at": [0.0, 0.0]}))
    assert got.ok, got.refusal
    _frame(rig, SETTLE)
    (entry,) = rig.deck.loaded_patch.groups
    rig.gid, rig.acid = entry["id"], next(n for n in entry["nodes"] if n.startswith("render:acid."))
    return rig


def _one_step(r, c, cmd, label):
    """`cmd` lands as one undo step named `label`, and an undo of it puts the groups back."""
    before, steps = _groups(r), len(r.undo.stack)
    got = _send(r, c, cmd)
    assert got.ok, got.refusal
    _frame(r, SETTLE)
    assert len(r.undo.stack) == steps + 1 and labels(r)[-1] == f"panel: {label}"
    after = _groups(r)
    assert after != before
    r.undo.undo()
    assert _groups(r) == before
    r.undo.redo()
    assert _groups(r) == after
    return got.results[0]


def test_each_group_verb_is_one_step_named_in_the_edit_layers_words(held):
    r, gid = held, held.gid
    name = _groups(r)[0]["name"]
    _one_step(r, r.panel, Command("rename_group", gid, {"name": "duo"}), f"rename {name} to duo")
    _one_step(r, r.panel, Command("open_group", gid, {"on": True}), "open duo")
    got = _one_step(r, r.panel, Command("leave", "", {"moves": [[gid, r.acid]]}),
                    f"{r.acid} leaves duo")
    assert r.acid not in _groups(r)[0]["nodes"] and got["said"]
    got = _one_step(r, r.panel, Command("group", "", {"nodes": [r.acid, "render:output.all"]}),
                    "group 1 nodes")
    made = got["group"]
    assert made != gid and [g["nodes"] for g in _groups(r) if g["id"] == made] == [[r.acid]]
    assert "left out" in got["refused"]                     # what a group may not hold, said
    _one_step(r, r.panel, Command("ungroup", made), f"ungroup {_groups(r)[-1]['name']}")
    assert [g["id"] for g in _groups(r)] == [gid]


def test_a_verb_that_changes_nothing_takes_no_step(held):
    r = held
    name = _groups(r)[0]["name"]
    steps = len(r.undo.stack)
    assert _send(r, r.panel, Command("rename_group", r.gid, {"name": name})).ok
    assert _send(r, r.panel, Command("open_group", r.gid, {"on": False})).ok
    _frame(r, SETTLE)
    assert len(r.undo.stack) == steps


@pytest.mark.parametrize("cmd, code, words", [
    (Command("ungroup", "group.9"), "no-node", graphview.NO_GROUP.format(gid="group.9")),
    (Command("open_group", "group.9", {"on": True}), "no-node",
     graphview.NO_GROUP.format(gid="group.9")),
    (Command("rename_group", "group.1", {"name": "  "}), "refused", graphview.GROUP_NEEDS_NAME),
    (Command("group", "", {"nodes": ["render:output.all"]}), "refused", graphview.NOTHING_TO_GROUP),
    (Command("leave", "", {"moves": [["group.9", "render:acid.1"]]}), "no-node",
     graphview.NO_GROUP.format(gid="group.9")),
    (Command("wire_saved", "group.1"), "refused", "no pin of"),
], ids=lambda x: getattr(x, "verb", None) or "")
def test_a_refused_group_verb_is_said_in_the_edit_layers_words_and_writes_nothing(
        held, cmd, code, words):
    r = held
    before, steps = _groups(r), len(r.undo.stack)
    got = _send(r, r.panel, cmd)
    assert not got.ok and got.refusal.code == code
    assert words in got.refusal.words
    _frame(r, SETTLE)
    assert _groups(r) == before and len(r.undo.stack) == steps


def test_dry_asks_and_writes_nothing(held):
    r = held
    lp = r.deck.loaded_patch
    before, high, steps = _groups(r), lp.group_high, len(r.undo.stack)
    for cmd in (Command("group", "", {"nodes": [r.acid]}), Command("ungroup", r.gid),
                Command("rename_group", r.gid, {"name": "x"}),
                Command("open_group", r.gid, {"on": True}),
                Command("leave", "", {"moves": [[r.gid, r.acid]]})):
        got = _send(r, r.panel, cmd, dry=True)
        assert got.ok and got.dry, cmd
    no = _send(r, r.panel, Command("ungroup", "group.9"), dry=True)
    assert not no.ok and no.refusal.code == "no-node"
    _frame(r, SETTLE)
    assert _groups(r) == before and lp.group_high == high and len(r.undo.stack) == steps


def test_a_stale_epoch_is_refused(held):
    r = held
    epoch = r.api.epoch_of(r.deck)
    assert _send(r, r.panel, Command("unwire", "scene.camera")).ok
    got = _send(r, r.panel, Command("ungroup", r.gid), epoch=epoch)
    assert not got.ok and got.refusal.code == "stale-epoch"
    assert [g["id"] for g in _groups(r)] == [r.gid]
    assert _send(r, r.panel, Command("ungroup", r.gid), epoch=r.api.epoch_of(r.deck)).ok


def test_a_group_verb_is_the_panels_and_a_batch_of_its_own(held):
    r = held
    t = r.api.hello("telephone")
    got = _send(r, t, Command("ungroup", r.gid))
    assert not got.ok and got.refusal.code == "role"
    mixed = _send(r, r.panel, Command("ungroup", r.gid), Command("set", "shape.1.bright", {"norm": 0.2}))
    assert not mixed.ok and mixed.refusal.code == "bad-command"
    undo.keep_open("a dial held", r.undo)
    busy = _send(r, r.panel, Command("ungroup", r.gid))
    assert not busy.ok and busy.refusal.code == "busy"


@pytest.mark.parametrize("doc", [
    {"verb": "open_group", "id": "group.1", "on": "yes"},
    {"verb": "leave", "moves": [["group.1"]]},
    {"verb": "group", "nodes": "render:acid.1"},
    {"verb": "group"},
    {"verb": "take_over", "id": "group.1", "cuts": [], "wires": [3]},
], ids=lambda d: d["verb"])
def test_a_group_verbs_arguments_are_checked(doc):
    got = Command.from_json(doc)
    assert isinstance(got, surface.Refusal) and got.code == "bad-command"


def _taken(r):
    """breath's acid given an open outlet that once fed output.1, which the scene feeds now."""
    assert _send(r, r.panel, Command("wire", "output.1.image", {"from": "scene"})).ok
    node = r.acid.removeprefix("render:")
    r.deck.loaded_patch.groups[0]["ports"] = [
        {"id": "out", "type": "image", "from": f"{node}.slot.1", "was": "output.1.image"}]
    return node


def test_wire_as_saved_refuses_a_taken_port_and_the_take_over_read_offers_to_cut_it(held):
    r = held
    node = _taken(r)
    info = r.api.group(r.panel, r.gid)
    assert [p["id"] for p in info["open"]] == ["out"] and isinstance(info["waits"], str)
    refused = _send(r, r.panel, Command("wire_saved", r.gid))
    assert not refused.ok and refused.refusal.words == "output.1.image is taken"
    plan = r.api.take_over(r.panel, r.gid)
    assert plan["gid"] == r.gid and plan["cuts"] == [["scene", "output.1.image"]]
    assert plan["lines"][0] == graphview.TAKE_OVER_CHIP and plan["tip"]
    json.dumps(plan)                                          # values, no live object
    assert r.api.take_over(r.panel, r.gid) is plan            # read again only when it moved

    steps = len(r.undo.stack)
    args = {"cuts": plan["cuts"], "wires": plan["wires"]}
    assert _send(r, r.panel, Command("take_over", r.gid, args), dry=True).ok
    assert ("scene", "output.1.image") in _wires(r)
    got = _send(r, r.panel, Command("take_over", r.gid, args))
    assert got.ok, got.refusal
    assert (f"{node}.slot.1", "output.1.image") in _wires(r)
    assert ("scene", "output.1.image") not in _wires(r)
    _frame(r, SETTLE)
    assert len(r.undo.stack) == steps + 1 and labels(r)[-1].startswith(f"panel: wire {_groups(r)[0]['name']}")
    r.undo.undo()
    assert ("scene", "output.1.image") in _wires(r)
    assert r.api.take_over(r.panel, r.gid)["cuts"] == plan["cuts"]


def test_a_take_over_whose_plan_moved_is_refused_and_cuts_nothing(held):
    r = held
    _taken(r)
    plan = r.api.take_over(r.panel, r.gid)
    assert _send(r, r.panel, Command("unwire", "output.1.image")).ok
    assert r.api.take_over(r.panel, r.gid) is None              # the port came free: no chip
    got = _send(r, r.panel, Command("take_over", r.gid, {"cuts": plan["cuts"], "wires": plan["wires"]}))
    assert not got.ok and got.refusal.words == plan["stale"]
    assert plan["stale"] == graphview.TAKE_OVER_STALE.format(name=_groups(r)[0]["name"])
    landed = _send(r, r.panel, Command("wire_saved", r.gid))
    assert landed.ok and landed.results[0]["refused"] == ""


def test_a_group_read_is_the_panels(held):
    r = held
    t = r.api.hello("telephone")
    assert r.api.group(t, r.gid).code == "role" and r.api.take_over(t, r.gid).code == "role"
    assert r.api.group(r.panel, "group.9") is None and r.api.take_over(r.panel, "group.9") is None
    info = r.api.group(r.panel, r.gid)
    assert set(info) == {"waits", "words", "kept", "renames", "open"}
    json.dumps(info)


def test_delete_group_takes_its_nodes_with_it_as_one_undo_step(held):
    r = held
    name = _groups(r)[0]["name"]
    nodes = list(_groups(r)[0]["nodes"])
    assert nodes == ["render:acid.1", "lfo.5", "macro.3"]       # a picture node, a voice, a macro
    table, bank = r.deck.router.table, graphview.bank_of(r.deck.router, "lfo")
    assert "macro.3" in table.macros and 5 in bank.ids()
    got = _one_step(r, r.panel, Command("delete_group", r.gid), f"delete {name}")
    assert got["said"] == graphview.GROUP_DELETED.format(name=name, n=3, s="s")
    assert _groups(r) == []
    assert "macro.3" not in table.macros and 5 not in bank.ids()
    assert not [e for e in r.deck.loaded_patch.graph.spec.effects if e.file == "acid"]
    r.undo.undo()
    assert "macro.3" in table.macros and 5 in bank.ids()
    assert [e for e in r.deck.loaded_patch.graph.spec.effects if e.file == "acid"]


def test_delete_group_refuses_a_group_that_is_not_there(held):
    got = _send(held, held.panel, Command("delete_group", "group.9"), dry=True)
    assert not got.ok and got.refusal.words == graphview.NO_GROUP.format(gid="group.9")
