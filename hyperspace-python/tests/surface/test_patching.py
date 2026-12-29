"""GRAPH's picker and the library's patches through the control API: the
picker's items and the browser's patches read as values, and a group saved
as a patch by the verb ``save_patch``: it lands writing that one file with
the saving client's layout, refuses in the edit layer's words writing
nothing, writes nothing dry, is one undo step that undoes its naming of the
group, is refused under a stale epoch, and is the panel's alone."""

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
    r.home = getattr(lib, "home", None) or lib.base.home
    (r.home / PATCHES).mkdir(exist_ok=True)
    shutil.copy(ACID_WASH, r.home / PATCHES / "acid-wash.json")
    (r.home / PATCHES / "breath.json").write_text(json.dumps(BREATH))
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


def _send(r, c, *commands, dry=False, epoch=None, label=""):
    got = []
    r.cd.send(c, Batch(c.id, tuple(commands), label, epoch=epoch, dry=dry), got.append)
    _frame(r)
    return got[0]


def _group(r) -> str:
    """A spawned group's id: breath, which collides with nothing."""
    got = _send(r, r.panel, Command("spawn", "breath", {"at": [0.0, 0.0]}))
    assert got.ok and "question" not in got.results[0]
    _frame(r, SETTLE)
    return r.deck.loaded_patch.groups[-1]["id"]


def _files(r) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted((r.home / PATCHES).glob("*.json"))}


def _save(r, gid, name, *, c=None, dry=False, epoch=None, **args):
    return _send(r, c or r.panel, Command("save_patch", gid, {"name": name, **args}),
                 dry=dry, epoch=epoch, label=f"save {gid}")


def test_the_picker_reads_its_items_in_their_groups_order(rig):
    rows = rig.api.picker(rig.panel)
    groups = list(dict.fromkeys(r["group"] for r in rows))
    assert groups == [g for g in graphview.PICKER_GROUPS if g in groups]
    assert {"kind": "switch", "file": None, "label": "switch", "group": "pictures"} in rows
    assert all(r["group"] == graphview.PICKER_GROUP[r["kind"]] for r in rows)
    effects = [r for r in rows if r["kind"] == "effect"]
    assert effects and all(r["group"] == "effects" and r["file"] for r in effects)
    perf = rig.api.hello("telephone", role=surface.PERFORMER)
    assert rig.api.picker(perf).code == "role"


def test_the_patches_read_lists_each_patch_as_values_and_keeps_its_reading(rig):
    rows = rig.api.patches(rig.panel)
    by = {r["slug"]: r for r in rows}
    assert set(by) == {"acid-wash", "breath"}
    acid = by["acid-wash"]
    doc = json.loads(ACID_WASH.read_text())
    assert (acid["title"], acid["note"]) == (doc["name"], doc.get("note") or "")
    assert acid["words"].startswith("in: picture") and isinstance(acid["ports"], list)
    assert all(isinstance(p, dict) for p in acid["ports"])
    assert rig.api.patches(rig.panel) is rows               # nothing moved: no file read again
    (rig.home / PATCHES / "broken.json").write_text("{")
    again = rig.api.patches(rig.panel)
    assert again is not rows and {r["slug"] for r in again} == {"acid-wash", "breath"}
    perf = rig.api.hello("telephone", role=surface.PERFORMER)
    assert rig.api.patches(perf).code == "role"


def test_save_patch_writes_its_file_with_the_clients_layout_as_one_undo_step(rig):
    gid = _group(rig)
    lp = rig.deck.loaded_patch
    nodes = list(next(g for g in lp.groups if g["id"] == gid)["nodes"])
    depth, before = len(rig.undo.stack), _files(rig)
    laid = {n: [500.0 + 40 * k, 300.0] for k, n in enumerate(nodes)}
    got = _save(rig, gid, "my breath", note="slow", layout=laid,
                epoch=rig.api.epoch_of(rig.deck))
    assert got.ok and got.results[0]["said"]
    after = _files(rig)
    assert set(after) - set(before) == {"my-breath.json"}
    assert {k: v for k, v in after.items() if k in before} == before
    doc = json.loads(after["my-breath.json"])
    assert (doc["name"], doc["note"]) == ("my breath", "slow")
    xs = sorted(xy[0] for xy in doc["layout"].values())
    assert xs[0] == 0 and xs[-1] == 40 * (len(nodes) - 1)   # the client's, rebased
    assert lp.layout.get(nodes[0]) != laid[nodes[0]]        # the engine's map untouched
    group = next(g for g in lp.groups if g["id"] == gid)
    assert group["patch"] == "my-breath"
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == depth + 1 and labels(rig)[-1] == f"{rig.panel.id}: save {gid}"
    rig.undo.undo()
    assert next(g for g in lp.groups if g["id"] == gid)["patch"] == "breath"
    assert _files(rig) == after                             # a file stays: the trash is its net


def test_an_update_of_the_patch_it_names_leaves_no_step(rig):
    gid = _group(rig)
    assert _save(rig, gid, "my breath").ok
    _frame(rig, SETTLE)
    depth = len(rig.undo.stack)
    got = _save(rig, gid, "my breath")
    assert got.ok
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == depth


def test_save_patch_refuses_in_the_edit_layers_words_and_dry_writes_nothing(rig):
    gid = _group(rig)
    before, groups = _files(rig), [dict(g) for g in rig.deck.loaded_patch.groups]
    got = _save(rig, gid, "acid wash")
    assert not got.ok and got.refusal.code == "refused"
    assert got.refusal.words == graphview.PATCH_EXISTS.format(name="acid wash")
    got = _save(rig, "group.99", "lost")
    assert not got.ok and got.refusal.code == "no-node"
    assert got.refusal.words == graphview.NO_GROUP.format(gid="group.99")
    assert _save(rig, gid, "  ").refusal.words == graphview.PATCH_NEEDS_NAME
    assert _save(rig, gid, "fine", layout=["x"]).refusal.code == "bad-value"
    assert _save(rig, gid, "fine", layout={"render:x": [1, "y"]}).refusal.code == "bad-value"
    assert _save(rig, gid, "fine", note=3).refusal.code == "bad-value"
    got = _save(rig, gid, "fine", dry=True)
    assert got.ok and got.dry
    assert _files(rig) == before and [dict(g) for g in rig.deck.loaded_patch.groups] == groups


def test_save_patch_is_refused_under_a_stale_epoch_and_to_a_performer(rig):
    gid = _group(rig)
    before = _files(rig)
    got = _save(rig, gid, "late", epoch=rig.api.epoch_of(rig.deck) - 1)
    assert not got.ok and got.refusal.code == "stale-epoch"
    perf = rig.api.hello("telephone", role=surface.PERFORMER)
    assert _save(rig, gid, "theirs", c=perf).refusal.code == "role"
    assert _files(rig) == before
