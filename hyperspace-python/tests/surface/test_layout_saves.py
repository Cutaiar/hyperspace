"""Every save of the loadable patches writes the GRAPH layout its batch
carries (``save``, ``save_as``, ``save_new`` with a name and without), a
bad ``layout`` is refused with nothing written, and a client with none
writes the engine's map. ``keep_layout`` keeps a panel's positions over
its deck's maps for the saves no client asks for (a key's, the desk's, the
meta controller's own), and keeps nothing over a map another load moved."""

from __future__ import annotations

import json

import pytest
from support.loadable import put
from support.undo import DT, SETTLE, boot

from hyperspace import surface, undo
from hyperspace.library import LOADABLE, layout_map, layout_token
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_VALUE

FILE = {"render:scene": [0, 0], "render:shape.1": [-800, 0], "render:camera.1": [-800, -400]}
MOVED = {"render:scene": [120, -31], "render:camera.1": None}
WRITTEN = {"render:scene": [120, -31], "render:shape.1": [-800, 0]}


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    put(r.lib.home, "Laid", layout=FILE)
    r.lib.load(LOADABLE, "Laid")
    undo.install(r.undo)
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
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds):
    got = []
    r.cd.send(r.panel, Batch(r.panel.id, tuple(cmds)), got.append)
    _frame(r)
    return got[0]


def _layout(r, name: str) -> dict:
    return json.loads(r.lib.path_of(LOADABLE, name).read_text())["layout"]


def _keep(r, owner, layout, serial=None):
    m = layout_map(owner)
    return _send(r, Command("keep_layout", "", {
        "token": m.token, "serial": m.serial if serial is None else serial, "layout": layout}))


SAVES = {
    "save": lambda: Command("save", LOADABLE, {"layout": MOVED}),
    "save_as": lambda: Command("save_as", LOADABLE, {"name": "Laid", "layout": MOVED}),
    "save_new named": lambda: Command("save_new", LOADABLE, {"name": "Laid 7", "layout": MOVED}),
    "save_new unnamed": lambda: Command("save_new", LOADABLE, {"layout": MOVED}),
}


@pytest.mark.parametrize("verb", sorted(SAVES))
def test_a_save_writes_the_layout_its_batch_carries_and_the_map_stays_the_engines(rig, verb):
    got = _send(rig, SAVES[verb]())
    assert got.ok, got.refusal
    saved = rig.lib.current(LOADABLE)
    assert saved != "Laid" or verb in ("save", "save_as")
    assert _layout(rig, saved) == WRITTEN
    assert rig.loaded_patch.layout == FILE           # no client's positions reach the map


@pytest.mark.parametrize("verb", sorted(SAVES))
def test_a_save_carrying_a_bad_layout_is_refused_and_writes_nothing(rig, verb):
    before = sorted(p.name for p in (rig.lib.home / LOADABLE).rglob("*.json"))
    text = rig.lib.path_of(LOADABLE, "Laid").read_text()
    cmd = SAVES[verb]()
    for bad in (["render:scene"], {"render:scene": [1, "y"]}, {"render:scene": [1, float("nan")]},
                {"render:scene": [1, 2, 3]}):
        got = _send(rig, Command(cmd.verb, cmd.id, {**cmd.args, "layout": bad}))
        assert not got.ok and got.refusal.code == BAD_VALUE
        assert f"{cmd.verb} takes layout" in got.refusal.words
    assert sorted(p.name for p in (rig.lib.home / LOADABLE).rglob("*.json")) == before
    assert rig.lib.path_of(LOADABLE, "Laid").read_text() == text


def test_a_save_from_a_client_with_no_layout_writes_the_engines_map(rig):
    assert _keep(rig, rig.loaded_patch, MOVED).ok
    assert _send(rig, Command("save_as", LOADABLE, {"name": "Plain"})).ok
    assert _layout(rig, "Plain") == FILE


def test_a_kept_layout_is_what_a_save_no_client_asks_for_writes(rig):
    got = _keep(rig, rig.loaded_patch, MOVED)
    assert got.ok and got.results[0]["kept"] is True
    rig.lib.meta_state.save_slot(0)                  # ⇧F1: no client asked
    assert _layout(rig, rig.lib.meta_state.bank[0]) == WRITTEN
    rig.lib.meta_state.save_new()                    # a press of preset.save_new
    assert _layout(rig, rig.lib.current(LOADABLE)) == WRITTEN
    assert rig.loaded_patch.layout == FILE


def test_a_kept_layout_moves_the_loaded_patchs_edited_dot(rig):
    assert not rig.api.library(rig.panel, LOADABLE)["dirty"]
    assert _keep(rig, rig.loaded_patch, MOVED).ok
    assert rig.api.library(rig.panel, LOADABLE)["dirty"]


def test_the_meta_controllers_own_save_writes_the_layout_kept_over_its_map(rig):
    meta = rig.lib.meta_state
    meta.layout.update({"device:pad": [10, 20], "device:desk": [0, 0]})
    assert meta.to_meta()["layout"] == {"device:desk": [0, 0], "device:pad": [10, 20]}
    assert _keep(rig, meta, {"device:pad": [30, 40], "device:desk": None}).ok
    assert meta.to_meta()["layout"] == {"device:pad": [30, 40]}
    assert meta.layout == {"device:pad": [10, 20], "device:desk": [0, 0]}
    # a save of the loaded patch carries nothing of the meta controller's map
    assert _send(rig, Command("save", LOADABLE, {"layout": MOVED})).ok
    assert meta.to_meta()["layout"] == {"device:pad": [30, 40]}


def test_a_kept_layout_lets_a_node_the_engine_places_anew_take_the_engines_place(rig):
    assert _keep(rig, rig.loaded_patch, MOVED).ok
    rig.loaded_patch.layout["render:scene"] = [500, 500]     # a spawn making the id again
    rig.lib.meta_state.save_slot(0)
    assert _layout(rig, rig.lib.meta_state.bank[0])["render:scene"] == [500, 500]


def test_a_layout_kept_over_another_loads_map_keeps_nothing(rig):
    stale = layout_map(rig.loaded_patch).serial
    rig.lib.load(LOADABLE, "Laid")
    _frame(rig)
    got = _keep(rig, rig.loaded_patch, MOVED, serial=stale)
    assert got.ok and got.results[0]["kept"] is False
    rig.lib.meta_state.save_slot(0)
    assert _layout(rig, rig.lib.meta_state.bank[0]) == FILE
    # nor does a layout kept before a load reach the file of the load after it
    assert _keep(rig, rig.loaded_patch, MOVED).ok
    rig.lib.load(LOADABLE, "Laid")
    rig.lib.meta_state.save_slot(1)
    assert _layout(rig, rig.lib.meta_state.bank[1]) == FILE


def test_keep_layout_refuses_what_it_cannot_read(rig):
    token = layout_token(rig.loaded_patch)
    serial = layout_map(rig.loaded_patch).serial
    for args in ({"token": "1", "serial": serial, "layout": {}},
                 {"token": token, "serial": True, "layout": {}},
                 {"token": token, "serial": serial, "layout": {"render:scene": "here"}}):
        got = _send(rig, Command("keep_layout", "", args))
        assert not got.ok and got.refusal.code == BAD_VALUE
    assert "kept_layout" not in rig.loaded_patch.__dict__
    got = _send(rig, Command("keep_layout", "", {"token": -1, "serial": serial, "layout": {}}))
    assert got.ok and got.results[0]["kept"] is False


def test_save_new_takes_a_folder_only_with_a_name(rig):
    got = _send(rig, Command("save_new", LOADABLE, {"folder": "party"}))
    assert not got.ok and got.refusal.code == BAD_VALUE


@pytest.mark.parametrize("verb", sorted(SAVES))
def test_a_layout_laid_over_a_map_another_load_replaced_is_not_written(rig, verb):
    """A save carrying the map it was laid over (``token``, ``serial``)
    that lands after another load writes what a save with no layout
    would: the layout a panel kept over the map now, else the map."""
    over = layout_map(rig.loaded_patch)
    rig.lib.load(LOADABLE, "Laid")
    _frame(rig)
    cmd = SAVES[verb]()
    got = _send(rig, Command(cmd.verb, cmd.id, {**cmd.args, "token": over.token,
                                                "serial": over.serial}))
    assert got.ok, got.refusal
    assert _layout(rig, rig.lib.current(LOADABLE)) == FILE
    kept = {"render:shape.1": [9, 9]}
    assert _keep(rig, rig.loaded_patch, kept).ok
    args = {**cmd.args, "token": over.token, "serial": over.serial}
    if cmd.verb == "save_new" and "name" in args:
        args["name"] = "Laid 8"
    assert _send(rig, Command(cmd.verb, cmd.id, args)).ok
    assert _layout(rig, rig.lib.current(LOADABLE)) == {**FILE, **kept}


@pytest.mark.parametrize("verb", sorted(SAVES))
def test_a_layout_laid_over_the_map_as_it_stands_is_written(rig, verb):
    m = layout_map(rig.loaded_patch)
    cmd = SAVES[verb]()
    got = _send(rig, Command(cmd.verb, cmd.id, {**cmd.args, "token": m.token, "serial": m.serial}))
    assert got.ok, got.refusal
    assert _layout(rig, rig.lib.current(LOADABLE)) == WRITTEN


def test_a_save_refuses_a_map_it_cannot_read(rig):
    for args in ({"token": "1", "serial": 1}, {"token": 1, "serial": True}, {"token": 1}):
        got = _send(rig, Command("save", LOADABLE, {"layout": MOVED, **args}))
        assert not got.ok and got.refusal.code == BAD_VALUE
