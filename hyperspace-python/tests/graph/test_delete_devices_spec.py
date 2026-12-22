"""Deleting an interface or an analyzer node on GRAPH takes it out of the meta controller's
analyzers (an interface goes with the analyzers that tap it),
after a question that says what goes and how many routes rest; the routes stay in the patch."""

from __future__ import annotations

import pytest
from devices._13 import analyzer_set
from support.audio import fake_sd  # noqa: F401
from support.ui_shell import answered, landed
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devices, graphview, ui_graph, ui_routing
from hyperspace.audio import AudioEngine
from hyperspace.routing import Binding

SCARLETT = {"name": "Focusrite Scarlett 18i20", "max_input_channels": 18}
UMC = {"name": "Behringer UMC1820", "max_input_channels": 18}
BOARD = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20", "channels": 0}
OTHER_BOARD = {"role": "umc", "kind": "audio-in", "device": "UMC1820", "channels": 0}


def analyzer(role, source):
    return {"role": role, "kind": "analyzer", "source": source, "taps": [[1, 1.0]], "name": ""}


KICK, SNARE = analyzer("kick", "scarlett"), analyzer("snare", "scarlett")
ROOM, HAT = analyzer("room", "mic"), analyzer("hat", "umc")
FULL = [BOARD, KICK, SNARE, OTHER_BOARD, HAT, ROOM]
ROUTES = (("lane@kick:0", "shape.1.bright"), ("lane@kick:2", "shape.1.speed"),
          ("lane@snare:1", "shape.1.scale"), ("lane@room:0", "shape.1.hue"),
          ("lane@hat:0", "shape.1.spin"))


@pytest.fixture()
def world(shell_rig, tmp_path, fake_sd):  # noqa: F811
    """The panel with the meta controller's analyzers, a registry over them, and the routes
    on the analyzers."""
    fake_sd.devices.append(dict(SCARLETT))
    fake_sd.devices.append(dict(UMC))
    eng = AudioEngine()
    store = analyzer_set(tmp_path, FULL)
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(audio=eng), store=store)
    reg.open_all()
    shell_rig.panel.devices = shell_rig.api.devices = reg
    for src, dst in ROUTES:
        shell_rig.router.table.add(Binding(src, dst, "push", 0.2))
    shell_rig.eng, shell_rig.store, shell_rig.dev_reg = eng, store, reg
    return shell_rig


def roles(raw) -> list[str]:
    return [e["role"] for e in raw]


def held(w) -> set[str]:
    return {d.role for d in w.dev_reg}


def listed(w) -> list[str]:
    return roles(w.store.raw)


def press_delete(w, role):
    """The Delete key on the node `device:<role>`, as the node editor's delete query hands it
    to the page."""
    view = graphview.build(w.router.table, w.reg, w.router, w.panel.devices, None, None)
    node = view.node(f"device:{role}")
    assert node is not None
    st = ui_graph._state(w.panel)
    ui_graph.DELETE_NODE.get(node.kind, ui_graph._fixture_node_cut)(w.panel, st, view, node)
    landed(w.panel)
    return st


@pytest.fixture(autouse=True)
def editor_accepts(monkeypatch):
    monkeypatch.setattr(ui_graph.ed, "accept_deleted_item", lambda *a, **k: True)
    monkeypatch.setattr(ui_graph.ed, "reject_deleted_item", lambda *a, **k: None)


def answer(w, go: bool):
    answered(w.panel, ui_routing.settle_removal(w.panel, go))
    w.dev_reg.watch()


def delete(w, role):
    press_delete(w, role)
    answer(w, True)


def rows(w) -> list[tuple[str, str]]:
    return [(b.source, b.target) for b in w.router.table.bindings]


def rests(w, role) -> bool:
    """A lane's source rests while no analyzer of that role is open on the engine."""
    return w.eng.analyzer(role) is None


# ---- what goes ----

def test_deleting_an_interface_removes_it_and_its_analyzers_from_the_list_and_registry(world):
    delete(world, "scarlett")
    assert listed(world) == ["umc", "hat", "room"]
    assert held(world) == {"umc", "hat", "room"}


def test_analyzers_on_other_sources_stay_when_an_interface_is_deleted(world):
    delete(world, "scarlett")
    assert {"room", "hat", "umc"} <= held(world)
    assert world.eng.analyzer("room") is not None and world.eng.analyzer("hat") is not None
    assert world.eng.analyzer("kick") is None and world.eng.analyzer("snare") is None


def test_deleting_one_analyzer_removes_only_it(world):
    delete(world, "kick")
    assert listed(world) == ["scarlett", "umc", "snare", "hat", "room"]
    assert held(world) == set(listed(world))


def test_deleting_an_analyzer_on_an_internal_source_removes_only_it(world):
    delete(world, "room")
    assert "room" not in listed(world) and "room" not in held(world)
    assert {"scarlett", "kick", "snare", "umc", "hat"} <= held(world)


# ---- the question ----

def test_the_question_names_the_devices_and_counts_the_routes_that_will_rest(world):
    press_delete(world, "scarlett")
    removal, names = ui_routing.removal_sheet(world.panel)
    assert tuple(removal.roles) == ("scarlett", "kick", "snare")
    assert removal.dormant == 3        # kick:0, kick:2 and snare:1; room and hat are not removed
    said = " ".join(map(str, names)) if not isinstance(names, str) else names
    for role in ("scarlett", "kick", "snare"):
        assert role in said
    for role in ("room", "hat", "umc"):
        assert role not in said


def test_the_question_for_one_analyzer_counts_only_its_own_lanes(world):
    press_delete(world, "kick")
    removal, _ = ui_routing.removal_sheet(world.panel)
    assert tuple(removal.roles) == ("kick",) and removal.dormant == 2


def test_nothing_changes_before_the_question_is_answered(world):
    before = (list(world.store.raw), held(world), rows(world))
    press_delete(world, "scarlett")
    assert (list(world.store.raw), held(world), rows(world)) == before


def test_cancelling_changes_nothing(world):
    before = (list(world.store.raw), held(world), rows(world))
    press_delete(world, "scarlett")
    answer(world, False)
    assert ui_routing.removal_sheet(world.panel) is None
    assert (list(world.store.raw), held(world), rows(world)) == before
    assert world.eng.analyzer("kick") is not None


def test_the_question_is_gone_once_answered(world):
    press_delete(world, "kick")
    answer(world, True)
    assert ui_routing.removal_sheet(world.panel) is None


# ---- the routes ----

def test_the_routes_stay_in_the_patch_and_rest_while_the_analyzer_is_gone(world):
    before = rows(world)
    delete(world, "scarlett")
    assert rows(world) == before
    assert rests(world, "kick") and rests(world, "snare")
    assert not rests(world, "room") and not rests(world, "hat")


def test_no_patch_file_changes(world):
    saved = world.loaded_patch.save_as("Before")
    text = saved.read_text()
    assert "lane@kick:0" in text
    delete(world, "scarlett")
    assert saved.read_text() == text
    again = world.loaded_patch.save_as("After")
    assert "lane@kick:0" in again.read_text() and "lane@snare:1" in again.read_text()


def test_the_routes_are_live_again_when_an_entry_of_the_role_is_added_back(world):
    before = rows(world)
    delete(world, "scarlett")
    assert rests(world, "kick")
    for entry in (KICK, SNARE):
        world.store.hold(dict(entry))
    world.dev_reg.relist()
    assert held(world) >= {"scarlett", "kick", "snare"}
    assert not rests(world, "kick") and not rests(world, "snare")
    assert rows(world) == before


# ---- rig-wide ----

def test_a_fresh_registry_over_the_meta_controller_lacks_the_removed_devices(world):
    delete(world, "scarlett")
    fresh = devices.DeviceRegistry(world.store.checked()[0], devices.Context(audio=AudioEngine()),
                                   store=world.store)
    fresh.open_all()
    assert {d.role for d in fresh} == {"umc", "hat", "room"}


def test_a_patch_loaded_afterwards_does_not_bring_the_removed_devices_back(world):
    delete(world, "scarlett")
    for _ in range(3):
        world.dev_reg.watch()
    assert "scarlett" not in held(world) and "kick" not in held(world)
    assert "scarlett" not in listed(world)
