"""The case the meta controller's groups are for, end to end: a group of
analyzers on an 18-input interface spawned into the meta controller, a
patch's rows on their lanes moving; another patch loaded and the analyzers
untouched; the group deleted and spawned again with the same ids and its own
tuning, the rows live with no edit; the analyzers waiting with no
interface and running when it is plugged in; and on GRAPH, the group drawn
whatever patch is loaded, deleted there and spawned again, a delete of its
look and its analyzers one undo step."""

from __future__ import annotations

import json

import numpy as np
import pytest
from support.audio import FakeStream, fake_sd  # noqa: F401
from support.graph_groups import spawned
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.undo import SETTLE, boot, frames

from hyperspace import devicecatalog as cat
from hyperspace import devices, graphmodel, graphview, groupmeta, patches, ui_graph
from hyperspace.audio import AudioEngine
from hyperspace.control import Control
from hyperspace.detected import Detector, DeviceSet
from hyperspace.library import PATCHES, Library
from hyperspace.params import build_registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.routing_sources import Sources
from hyperspace.view import ViewState

RATE = 48_000.0
DT = 1 / 60
EIGHTEEN = cat.Model("test-18", "an 18-input interface", "audio-in", cat.AUDIO,
                     cat.port_has("Test 18in"), "test-18", inputs=18)
INTERFACE = {"name": "Test 18in USB", "max_input_channels": 18}
BAND = {"kick": {"source": "test-18", "taps": [[1, 1.0]], "name": "kick", "tuning": {"gain": 0.9}},
        "snare": {"source": "test-18", "taps": [[2, 1.0]]},
        "bass": {"source": "test-18", "taps": [[5, 0.5], [6, 0.5]]},
        "gtr": {"source": "test-18", "taps": [[7, 0.5], [8, 0.5]]},
        "vox": {"source": "test-18", "taps": [[9, 0.5], [10, 0.5]], "name": "vocals"}}
ROW = Binding("lane@kick:0", "shape.1.bright", "push", 0.5)


class _Rest:
    def look(self):
        return False

    def checked(self):
        return [], [], []

    def take_renames(self):
        return []

    def close(self):
        pass


@pytest.fixture()
def catalog(monkeypatch):
    monkeypatch.setattr(cat, "MODELS", (*cat.MODELS, EIGHTEEN))
    monkeypatch.setattr(cat, "ROLES", cat.ROLES | {EIGHTEEN.role})


class Night:
    """A Mac: its library, its registry and engine, the device registry over the
    meta controller's analyzers, and a deck's router with `ROW`."""

    def __init__(self, home):
        self.eng = AudioEngine()
        self.lib = Library(home, period=0.0)
        self.reg = build_registry(ViewState(), Control(self.eng), self.eng, self.lib.meta_state)
        self.lib.attach(self.reg)
        self.sources = Sources()
        self.store = DeviceSet(_Rest(), Detector(None, usb=None, start=False),
                               analyzers=lambda: self.lib.meta_state.analyzers)
        self.devices = devices.DeviceRegistry(self.store.checked()[0],
                                              devices.Context(audio=self.eng), store=self.store)
        self.devices.open_all()
        self.router = self.patch()

    def patch(self) -> Router:
        """A patch loaded: a router of its own whose row names the kick's lane."""
        router = Router(self.reg, Bindings(), sources=self.sources)
        router.table.add(ROW)
        return router

    def spawn(self) -> list[str]:
        replaced = groupmeta.land(self.lib, "full-band", BAND)
        self.devices.watch()
        return replaced

    def play(self, frames: int = 30, hz: float = 50.0) -> None:
        stream = next(s for s in reversed(FakeStream.opened) if s.channels == 18)
        block = np.zeros((4800, 18))
        block[:, 0] = 0.5 * np.sin(2 * np.pi * hz * np.arange(4800) / RATE)
        for k in range(frames):
            stream.callback(block, len(block), None, None)
            self.devices.poll(DT, k * DT)
            self.eng.step(DT)
            self.eng.publish(self.sources)
            self.router.modulate(DT)
            self.reg.apply()


def test_a_group_of_five_analyzers_drives_a_patchs_rows_all_night(catalog, fake_sd, tmp_path):  # noqa: F811
    fake_sd.devices.append(dict(INTERFACE))
    n = Night(tmp_path)
    assert n.spawn() == []
    roles = {d.role: d for d in n.devices}
    assert set(roles) == {"test-18", *BAND} and roles["test-18"].status == "connected"
    base = n.reg["shape.1.bright"].value
    n.play()
    assert n.reg["shape.1.bright"].value != pytest.approx(base), "the rows move"
    assert n.reg["band.kick.gain"].value == pytest.approx(0.9), "the group's tuning"

    # another patch: the analyzers keep running, untouched
    kick = n.devices.get("kick")
    n.router = n.patch()
    n.play()
    assert n.devices.get("kick") is kick and n.reg["shape.1.bright"].value != pytest.approx(base)

    # tuned during the night, deleted, spawned again: same ids, the group's tuning
    n.reg["band.kick.gain"].set_value(0.3)
    assert groupmeta.remove(n.lib, "full-band") == list(BAND)
    n.devices.watch()
    assert n.devices.get("kick") is None
    n.spawn()
    assert {d.role for d in n.devices} == {"test-18", *BAND}
    assert n.reg["band.kick.gain"].value == pytest.approx(0.9)
    n.router = n.patch()
    n.play()
    assert n.reg["shape.1.bright"].value != pytest.approx(base), "the rows live with no edit"


def test_with_no_interface_the_analyzers_wait_and_run_when_it_is_plugged_in(catalog, fake_sd,  # noqa: F811
                                                                            tmp_path):
    n = Night(tmp_path)
    n.spawn()
    assert n.devices.get("test-18").status == "lost"
    assert n.devices.get("test-18").last == "waiting for test-18"
    fake_sd.devices.append(dict(INTERFACE))
    for k in range(400):                     # the registry's retry schedule
        n.devices.poll(DT, k * DT)
        if n.devices.get("test-18").status == "connected":
            break
    assert n.devices.get("test-18").status == "connected"


def test_two_macs_on_one_library_spawn_the_same_analyzers(catalog, tmp_path):
    one, two = Night(tmp_path / "one"), Night(tmp_path / "two")
    one.spawn()
    two.spawn()
    assert one.lib.meta_state.analyzers == two.lib.meta_state.analyzers
    assert {d.role for d in one.devices} == {d.role for d in two.devices}
    one.lib.close_meta()
    held = json.loads((tmp_path / "one" / "machine.json").read_text())["meta"]["analyzers"]
    assert set(held) == set(BAND)


# ---------------------------------------------------------------- the night on GRAPH

LOOK = {"kind": "effect", "file": "acid"}


def _group_doc(look: bool) -> dict:
    return {"schema": patches.SCHEMA, "name": "full band", "note": "the band",
            "nodes": [LOOK] if look else [], "wires": [], "values": {}, "modifiers": [],
            "routes": [], "desk": [], "macros": {}, "lfos": [], "envs": [], "ports": [],
            "layout": {}, patches.ANALYZERS: {k: dict(v) for k, v in BAND.items()}}


@pytest.fixture()
def graph_rig(shell_rig, catalog):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    return shell_rig


def _nodes(rig) -> dict:
    frame(rig.panel, "graph")
    return {n.id: n for n in ui_graph.view_of(rig.panel).nodes}


def _write(rig, look: bool) -> None:
    (rig.lib.home / PATCHES / "full-band.json").write_text(json.dumps(_group_doc(look)))


def test_the_group_is_on_graph_after_any_patch_and_deleted_and_spawned_again_there(graph_rig):
    rig = graph_rig
    _write(rig, look=False)
    rig.loaded_patch.save_as("plain")                   # a patch that never holds the group
    assert spawned(rig, "full-band") is None
    meta = rig.lib.meta_state
    assert set(meta.analyzers) == set(BAND)
    gid = graphmodel.meta_group_id("full-band")
    for _ in range(3):                                  # patch changes, the group never in them
        assert rig.loaded_patch.load("plain") == []
        node = _nodes(rig).get(gid)
        assert node is not None and node.label == "full band"
        assert graphview.home(node) == graphmodel.META_SECTION
        assert ui_graph.drawn_node(ui_graph._state(rig.panel), node)
    assert ui_graph.delete_group(rig.panel, gid) is None
    assert meta.analyzers == {} and meta.meta_groups == {}
    assert gid not in _nodes(rig)
    assert spawned(rig, "full-band") is None
    assert set(meta.analyzers) == set(BAND) and gid in _nodes(rig)
    assert rig.lib.read_patch("full-band")["note"] == "the band"


def _edit(r) -> graphview.Edit:
    e = graphview.Edit(r.table, r.reg, r.router, graph=r.loaded_patch.graph,
                       push=lambda label: r.undo.push(label, load=True))
    e.loaded_patch = r.loaded_patch
    return e


def test_deleting_a_group_with_look_and_meta_members_is_one_step_on_both_stacks(catalog,
                                                                                  tmp_path):
    r = boot(tmp_path / "home")
    (r.lib.home / PATCHES).mkdir(exist_ok=True)
    (r.lib.home / PATCHES / "full-band.json").write_text(json.dumps(_group_doc(look=True)))
    frames(r, SETTLE)
    plan = graphview.spawn_plan(_edit(r), "full-band", (0.0, 0.0))
    assert graphview.land_spawn(_edit(r), None, plan, {}) is None
    frames(r, SETTLE)
    lp = r.loaded_patch
    (g,) = [x for x in lp.groups if x.get("patch") == "full-band"]
    look = list(g["nodes"])
    assert look and set(r.lib.meta_state.analyzers) == set(BAND)
    assert _edit(r).delete_group(graphmodel.meta_group_id("full-band")) is None
    frames(r, SETTLE)
    assert r.lib.meta_state.analyzers == {}
    assert not any(x.get("patch") == "full-band" for x in lp.groups)
    assert r.meta_undo.stack[-1].link is r.undo.stack[-1].link is not None
    assert r.meta_undo.undo()                          # either stack: both come back
    frames(r, SETTLE)
    assert set(r.lib.meta_state.analyzers) == set(BAND)
    (back,) = [x for x in lp.groups if x.get("patch") == "full-band"]
    assert back["nodes"] == look
    assert r.undo.redo()                               # and both go again
    frames(r, SETTLE)
    assert r.lib.meta_state.analyzers == {}
    assert not any(x.get("patch") == "full-band" for x in lp.groups)


def test_update_patch_on_the_meta_controllers_group_writes_its_analyzers_alone(graph_rig):
    rig = graph_rig
    _write(rig, look=False)
    rig.loaded_patch.save_as("plain")
    assert spawned(rig, "full-band") is None
    assert rig.loaded_patch.load("plain") == []
    rig.lib.meta_state.analyzers["vox"]["taps"] = [[11, 1.0]]
    gid = graphmodel.meta_group_id("full-band")
    assert ui_graph.save_patch(rig.panel, gid, "full band")
    for _ in range(2):                                  # sent, then landed in a frame's slot
        frame(rig.panel, "graph")
    back = rig.lib.read_patch("full-band")
    assert back[patches.ANALYZERS]["vox"]["taps"] == [[11, 1.0]]
    assert {k: back[k] for k in ("name", "note", "nodes")} == {
        "name": "full band", "note": "the band", "nodes": []}
