"""An interface and the analyzers listening to it, as one node on the canvas: folded
by default with the lanes' cables leaving it as outlets, unfolded one node per analyzer."""

from __future__ import annotations

import pytest
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devices as D
from hyperspace import graphview, ui_graph_layout
from hyperspace.audio import AudioEngine, Bus
from hyperspace.routing import Binding

HEAD = "device:scarlett"


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _kit(*, interface=True, analyzers=(("scar-1", "scarlett"), ("scar-2", "scarlett")),
         connected=True):
    """The device list of a rig: an interface of four channels and one analyzer per
    `(role, source)`."""
    eng = AudioEngine()
    ctx = D.Context(audio=eng)
    devs = []
    if interface:
        bus = Bus(4, 48_000.0)
        eng.attach_bus("scarlett", bus)
        dev = D.make({"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"}, ctx)
        if connected:
            dev.bus, dev.io = bus, object()
        devs.append(dev)
    for role, source in analyzers:
        a = D.make({"role": role, "kind": "analyzer", "source": source, "taps": [[1, 1.0]]}, ctx)
        a.open()
        devs.append(a)
    return D.DeviceRegistry([], devices=devs)


def _build(rig, devs, *, open_ids=(), routes=()):
    table = rig.router.table
    for src, dst in routes:
        if not any(b.source == src and b.target == dst for b in table.bindings):
            table.add(Binding(src, dst, "push", 0.2))
    return graphview.build(rig.router.table, rig.reg, rig.router, devs, None, None,
                           open_clusters=open_ids)


ROUTES = (("lane@scar-1:0", "shape.1.bright"), ("lane@scar-1:2", "shape.1.speed"),
          ("lane@scar-2:1", "shape.1.scale"))


def test_the_analyzers_of_an_interface_are_its_cluster_folded_by_default(rig):
    view = _build(rig, _kit(), routes=ROUTES)
    (c,) = view.clusters
    assert c.id == HEAD and not c.open
    assert [m.id for m in c.members] == ["device:scar-1", "device:scar-2"]
    assert view.node(HEAD).children == 2
    assert set(graphview.folded_clusters(view)) == {"device:scar-1", "device:scar-2"}


def test_an_analyzer_of_an_internal_source_or_an_unlisted_interface_stays_a_node_of_its_own(rig):
    kit = _kit(analyzers=(("room", "mic"), ("pa", "mix"), ("gone", "elsewhere"),
                          ("scar-1", "scarlett")))
    view = _build(rig, kit)
    (c,) = view.clusters
    assert [m.id for m in c.members] == ["device:scar-1"]
    assert not graphview.folded_clusters(view).keys() & {"device:room", "device:pa", "device:gone"}
    assert _build(rig, _kit(interface=False)).clusters == []
    lone = _build(rig, _kit(analyzers=()))
    assert lone.clusters == [] and lone.node(HEAD) is not None


def test_a_folded_interface_has_an_outlet_per_lane_a_cable_leaves_and_the_cables_end_there(rig):
    view = _build(rig, _kit(), routes=ROUTES)
    head = view.node(HEAD)
    (c,) = view.clusters
    assert [p.id for p in head.ports] == [p.id for p in c.ports]
    assert len(head.ports) == 3 and all(p.direction == graphview.OUT for p in head.ports)
    assert [p.name.split()[0] for p in head.ports] == ["scar-1", "scar-1", "scar-2"]
    singles, _ = graphview.wiring(view, lambda nid: False,
                                  folded={**graphview.folded(view),
                                          **graphview.folded_clusters(view)})
    drawn = {c.id: (a, b) for c, a, b in singles if c.addr and c.addr.startswith("lane@scar-")}
    assert len(drawn) == 3
    ends = {a for a, _ in drawn.values()}
    assert ends == {p.id for p in head.ports}
    for cid, (a, _b) in drawn.items():
        assert c.ends[cid][0] == a and c.real[a].startswith("out:lane@scar-")
    assert [c.real[p.id] for p in head.ports] == [
        "out:lane@scar-1:0", "out:lane@scar-1:2", "out:lane@scar-2:1"]


def test_a_drag_from_an_outlet_starts_at_the_lane_behind_it(rig):
    view = _build(rig, _kit(), routes=ROUTES)
    port = view.node(HEAD).ports[0]
    real = graphview.real_pin(view, port.id)
    hit = view.owner(real)
    assert hit is not None and hit[0].id == "device:scar-1"
    assert graphview.view_group_of_pin(view, port.id) is view.cluster(HEAD)


def test_an_open_interface_has_no_outlets_and_each_analyzer_draws_its_own_cables(rig):
    view = _build(rig, _kit(), open_ids={HEAD}, routes=ROUTES)
    (c,) = view.clusters
    assert c.open and view.node(HEAD).ports == [] and c.ends == {}
    assert graphview.folded_clusters(view) == {}
    singles, _ = graphview.wiring(view, lambda nid: False, folded=graphview.folded_clusters(view))
    assert {a for c, a, _b in singles if (c.addr or "").startswith("lane@scar-")} == {
        "out:lane@scar-1:0", "out:lane@scar-1:2", "out:lane@scar-2:1"}
    assert view.node("device:scar-1").ports, "a port per band lane"


def test_an_interface_with_no_cable_is_drawn_even_while_it_is_lost(rig):
    for connected in (True, False):
        view = _build(rig, _kit(connected=connected))
        head = view.node(HEAD)
        assert not head.idle and head.grey is (not connected)
        assert not view.node("device:scar-1").idle
    view = _build(rig, _kit(connected=False, analyzers=()))
    assert not view.node(HEAD).idle


def test_the_preset_only_view_draws_the_interface_wired_or_not(rig):
    view = _build(rig, _kit())
    assert HEAD in graphview.patch_only(view)


def test_the_interface_node_says_its_channels_and_its_analyzers(rig):
    view = _build(rig, _kit())
    lines = graphview.summary(view.node(HEAD))
    assert lines[0] == "4 channels" and lines[1] == "2 analyzers"
    assert graphview.channel_names(view.node(HEAD)) == [f"scarlett:{i}" for i in range(1, 5)]
    lost = graphview.summary(_build(rig, _kit(connected=False)).node(HEAD))
    assert lost[0] == "2 analyzers" and len(lost) == 2


def test_a_folded_cluster_is_one_node_to_the_layout_and_an_open_one_lays_its_analyzers_after_it(rig):
    folded = _build(rig, _kit(), routes=ROUTES)
    at = ui_graph_layout.layout(folded).nodes
    assert HEAD in at and "device:scar-1" not in at and "device:scar-2" not in at
    opened = _build(rig, _kit(), open_ids={HEAD}, routes=ROUTES)
    lay = ui_graph_layout.layout(opened)
    assert lay.cols[HEAD] < lay.cols["device:scar-1"] and lay.cols[HEAD] < lay.cols["device:scar-2"]
    kept = ui_graph_layout.layout(opened, {"device:scar-1": (500.0, 40.0)})
    assert "device:scar-1" not in kept.nodes and "device:scar-2" in kept.nodes


def test_the_interface_node_is_as_tall_as_its_lines_and_outlets(rig):
    bare = _build(rig, _kit())
    wired = _build(rig, _kit(), routes=ROUTES)
    one, three = bare.node(HEAD), wired.node(HEAD)
    assert ui_graph_layout.height(three) - ui_graph_layout.height(one) == 3 * graphview.ROW_H


def test_a_source_changed_on_an_analyzer_rebuilds_the_view(rig):
    a, b = _kit(), _kit(analyzers=(("scar-1", "scarlett"), ("scar-2", "mic")))
    args = (rig.router.table, rig.reg, rig.router)
    assert graphview.key(*args, a, None, None) != graphview.key(*args, b, None, None)


def test_cables_from_a_folded_interface_to_a_collapsed_node_are_a_bundle_per_outlet(rig):
    view = _build(rig, _kit(), routes=ROUTES)
    ports = {p.id for p in view.node(HEAD).ports}
    _singles, bundles = graphview.wiring(view, lambda nid: True,
                                         folded={**graphview.folded(view),
                                                 **graphview.folded_clusters(view)})
    mine = [b for b in bundles if b.src == HEAD]
    assert {b.out_pin for b in mine} == ports
    assert all(b.in_pin == "" and b.count == 1 for b in mine)


def test_the_key_asks_only_an_analyzer_for_its_source(rig):
    class Camera(D.Base):
        kind = "camera"

        @property
        def source(self):
            raise AssertionError("a camera's source is a method")

    devs = D.DeviceRegistry([], devices=[Camera("cam", io=object()), *_kit().devices])
    graphview.key(rig.router.table, rig.reg, rig.router, devs, None, None)


def test_unfolded_analyzers_land_in_a_column_beside_a_placed_interface_without_overlapping(rig):
    view = _build(rig, _kit(), open_ids={HEAD}, routes=ROUTES)
    lay = ui_graph_layout.layout(view, {HEAD: (1000.0, 500.0)}, collapsed=lambda nid: True)
    a, b = (lay.nodes[f"device:scar-{i}"] for i in (1, 2))
    assert a[0] == b[0] == 1000.0 + graphview.COL_W and a[1] == 500.0
    assert b[1] >= a[1] + ui_graph_layout.height(view.node("device:scar-1"), collapsed=True)
