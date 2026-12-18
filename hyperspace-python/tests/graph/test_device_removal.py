"""Deleting an interface or an analyzer on GRAPH: what a delete takes out of the meta
controller's analyzers, the sheet that asks first, and the routes that rest while a device is gone."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from devices._13 import analyzer_set
from support.ui_shell import answered, frame, landed
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devices as D
from hyperspace import graphview, ui_graph, ui_routing
from hyperspace.audio import AudioEngine
from hyperspace.routing import Binding

BOARD = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"}
KIT = [BOARD,
       {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]]},
       {"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]},
       {"role": "vox", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]]}]


def _dev(role, kind, source=""):
    return SimpleNamespace(role=role, kind=kind, source=source)


LISTED = [_dev("scarlett", "audio-in"), _dev("scar-1", "analyzer", "scarlett"),
          _dev("scar-2", "analyzer", "scarlett"), _dev("vox", "analyzer", "mic"),
          _dev("pad", "midi")]
ROWS = [SimpleNamespace(source=s) for s in
        ("lane@scar-1:0", "lane@scar-1:*", "lane@scar-2:3", "lane@vox:1", "hand:left.y",
         "lane@scar-10:0", "lfo:0")]


def test_an_interface_takes_its_analyzers_and_the_routes_that_read_them():
    r = graphview.device_removal(LISTED, "device:scarlett", ROWS)
    assert r == graphview.Removal(("scarlett", "scar-1", "scar-2"), 3)


def test_an_analyzer_goes_alone():
    r = graphview.device_removal(LISTED, "device:scar-1", ROWS)
    assert r == graphview.Removal(("scar-1",), 2)


def test_an_analyzer_of_an_internal_source_is_removable_and_a_role_is_not_a_prefix():
    assert graphview.device_removal(LISTED, "device:vox", ROWS) == graphview.Removal(("vox",), 1)
    assert graphview.device_removal(
        LISTED, "device:scar-1", ROWS[:1] + ROWS[5:]) == graphview.Removal(("scar-1",), 1)


def test_an_interface_with_no_analyzer_goes_alone_with_no_route_resting():
    r = graphview.device_removal([_dev("scarlett", "audio-in")], "device:scarlett", ROWS)
    assert r == graphview.Removal(("scarlett",), 0)


@pytest.mark.parametrize("nid", ["device:pad", "device:ghost", "render:shape.1", "device:scar-1/x",
                                 "lfo:1", ""])
def test_any_other_node_has_no_removal(nid):
    assert graphview.device_removal(LISTED, nid, ROWS) is None


def test_a_route_gated_by_a_removed_lane_counts_and_a_resting_one_does_not():
    rows = [SimpleNamespace(source="hand:left.y", when="lane@scar-1:2"),
            SimpleNamespace(source="lane@scar-1:0", enabled=False),
            SimpleNamespace(source="lane@scar-2:0", enabled=True),
            SimpleNamespace(source="lane@scar-1:1")]
    assert graphview.device_removal(LISTED, "device:scar-1", rows).dormant == 2
    assert graphview.device_removal(LISTED, "device:scarlett", rows, resting=["scar-2"]).dormant == 2
    assert graphview.device_removal(LISTED, "device:scarlett", rows, resting=["scar-1"]).dormant == 1


def test_several_nodes_are_one_removal_in_the_lists_order():
    r = graphview.device_removal(LISTED, ["device:vox", "device:scarlett", "device:pad", "device:vox"],
                                 ROWS)
    assert r == graphview.Removal(("scarlett", "scar-1", "scar-2", "vox"), 4)


def test_asking_changes_nothing():
    before = [d.role for d in LISTED]
    graphview.device_removal(LISTED, "device:scarlett", ROWS)
    assert [d.role for d in LISTED] == before and len(ROWS) == 7


# ---- over a real list, registry and table ----

@pytest.fixture()
def rig(shell_rig, tmp_path):  # noqa: F811
    store = analyzer_set(tmp_path, KIT)
    eng = AudioEngine()
    reg = D.DeviceRegistry(store.checked()[0], D.Context(audio=eng), store=store)
    reg.open_all()
    shell_rig.panel.devices = shell_rig.api.devices = reg
    shell_rig.eng = eng
    table = shell_rig.router.table
    for src in ("lane@scar-1:0", "lane@scar-2:1", "lane@vox:0"):
        table.add(Binding(src, "shape.1.bright" if src.endswith(":0") and "scar" in src
                          else "shape.1.speed" if "scar" in src else "shape.1.scale",
                          "push", 0.2))
    return shell_rig


def _roles(rig):
    return [d.role for d in rig.panel.devices]


# the interfaces first, each listed by the analyzers that tap it
ALL = ["scarlett", "scar-1", "scar-2", "vox"]


def _asked(rig):
    """The removal and the words of the sheet up."""
    sheet = ui_routing.removal_sheet(rig.panel)
    assert sheet is not None
    return sheet


def _sources(rig):
    return sorted(b.source for b in rig.router.table.bindings)


def test_the_sheet_names_the_devices_and_counts_the_routes_then_cancel_changes_nothing(rig):
    assert answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scarlett")) == ""
    removal, names = _asked(rig)
    assert removal.roles == ("scarlett", "scar-1", "scar-2") and removal.dormant == 2
    assert names["scarlett"] == "scarlett (interface)" and names["scar-1"] == "scar-1 (analyzer)"
    assert _roles(rig) == ALL    # nothing yet
    answered(rig.panel, ui_routing.settle_removal(rig.panel, False))
    assert ui_routing.removal_sheet(rig.panel) is None
    assert _roles(rig) == ALL
    assert [e["role"] for e in rig.panel.devices.store.raw] == ALL


def test_remove_takes_the_interface_and_its_analyzers_out_of_the_list_for_good(rig):
    store = rig.panel.devices.store
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scarlett"))
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    assert _roles(rig) == ["vox"]
    assert [e["role"] for e in store.raw] == ["vox"]
    assert "scarlett, scar-1, scar-2" in ui_graph._state(rig.panel)["said"]


def test_remove_on_an_analyzer_takes_just_that_one(rig):
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scar-2"))
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    assert _roles(rig) == ["scarlett", "scar-1", "vox"]


def _lanes_fed(rig):
    """The lane schemes the engine names to the router's sources this frame."""
    rig.eng.publish(rig.router)
    return {k for k in rig.router.labels if k.startswith("lane@")}


def test_the_routes_rest_while_the_device_is_gone_and_wake_when_its_role_returns(rig):
    store, rows = rig.panel.devices.store, _sources(rig)
    assert _lanes_fed(rig) == {"lane@scar-1", "lane@scar-2", "lane@vox"}
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scar-1"))
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    assert _lanes_fed(rig) == {"lane@scar-2", "lane@vox"}
    assert _sources(rig) == rows and all(b.enabled for b in rig.router.table.bindings)
    store.hold(dict(KIT[1]))
    rig.panel.devices.relist()
    assert _lanes_fed(rig) == {"lane@scar-1", "lane@scar-2", "lane@vox"}
    assert _sources(rig) == rows


def test_delete_on_an_interface_node_keeps_it_and_asks(rig, monkeypatch):
    rejected = []
    monkeypatch.setattr(ui_graph.ed, "reject_deleted_item", lambda: rejected.append(1))
    st, view = ui_graph._state(rig.panel), ui_graph.view_of(rig.panel)
    assert view is not None
    node = view.node("device:scarlett")
    assert node is not None
    ui_graph._device_node_cut(rig.panel, st, view, node)
    assert ui_graph.DELETE_NODE["device"] is ui_graph._device_node_cut
    assert rejected == [1]
    landed(rig.panel)
    assert _asked(rig)[0].roles == ("scarlett", "scar-1", "scar-2")
    assert _roles(rig) == ALL


def test_the_sheet_is_drawn_until_it_is_answered(rig):
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scarlett"))
    for _ in range(3):
        frame(rig.panel)
    assert ui_routing._state(rig.panel)["removal"] is True
    answered(rig.panel, ui_routing.settle_removal(rig.panel, False))
    frame(rig.panel)
    assert ui_routing._state(rig.panel)["removal"] is False


def test_the_words_count_the_routes_that_rest():
    assert graphview.resting_words(0) == ""
    assert "1 route in this patch will rest" in graphview.resting_words(1)
    assert "2 routes in this patch will rest" in graphview.resting_words(2)


def test_with_no_device_list_there_is_no_sheet_only_a_note(rig):
    rig.panel.devices.store = None
    assert answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scar-1")) == ui_graph.NO_REMOVE
    assert ui_routing.removal_sheet(rig.panel) is None
    assert _roles(rig) == ALL
    assert ui_graph._state(rig.panel)["note"] == ui_graph.NO_REMOVE


def test_two_nodes_deleted_together_are_one_sheet_with_one_count(rig):
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scar-1"))
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:vox", "device:scar-1"))
    removal, names = _asked(rig)
    assert removal.roles == ("scar-1", "vox") and removal.dormant == 2
    assert set(names) == {"scar-1", "vox"}
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    assert _roles(rig) == ["scarlett", "scar-2"]
    assert ui_routing.removal_sheet(rig.panel) is None


def test_an_interface_and_one_of_its_analyzers_asked_for_are_named_once(rig):
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scar-1", "device:scarlett"))
    removal, _ = _asked(rig)
    assert removal.roles == ("scarlett", "scar-1", "scar-2") and removal.dormant == 2


def test_an_analyzer_that_arrived_since_the_sheet_went_up_goes_with_its_interface(rig):
    store = rig.panel.devices.store
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scarlett"))
    store.hold({"role": "late", "kind": "analyzer", "source": "scarlett", "taps": [[3, 1.0]]})
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    assert _roles(rig) == ["vox"]
    assert [e["role"] for e in store.raw] == ["vox"]


def test_the_removal_is_one_edit_of_the_list(rig, monkeypatch):
    store = rig.panel.devices.store
    calls = []
    real = store.remove_many
    monkeypatch.setattr(store, "remove_many", lambda roles: calls.append(list(roles)) or real(roles))
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scarlett"))
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    assert len(calls) == 1 and set(calls[0]) == {"scarlett", "scar-1", "scar-2"}


def test_a_stack_of_a_removed_analyzer_is_dropped_so_a_returning_role_starts_clean(rig):
    from hyperspace import deck, undo
    stacks = deck.DeviceStacks(rig.reg, rig.eng)
    stacks.tick(0.0)
    assert undo.device_stack("scar-1") is not None
    first = undo.device_stack("scar-1")
    answered(rig.panel, ui_graph.remove_devices(rig.panel, "device:scar-1"))
    answered(rig.panel, ui_routing.settle_removal(rig.panel, True))
    stacks.tick(1.0)
    assert undo.device_stack("scar-1") is None
    rig.panel.devices.store.hold(dict(KIT[1]))
    rig.panel.devices.relist()
    stacks.tick(2.0)
    assert undo.device_stack("scar-1") not in (None, first)
