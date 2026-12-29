"""GRAPH's view built again after an edit equals one built whole: random
edits (`support.graph_edits`) on five loadable patches, each read built
again from what the client's last build kept and compared with a read by a
client that never read (`graph_edits.as_cold`) after every edit."""

from __future__ import annotations

import random

import pytest
from support import graph_edits
from support.undo import SETTLE

from tools.graph_build_cost import PATCHES
from tools.graph_json_cost import engine

SEEDS = 48             # one in the fast tier, of `FAST_STEPS`; the rest the sweeps', of `STEPS`
STEPS = 80
FAST_STEPS = 20


@pytest.mark.parametrize(("seed", "steps"), [(0, FAST_STEPS), *(
    pytest.param(k, STEPS, marks=pytest.mark.slow) for k in range(1, SEEDS))])
def test_a_view_built_again_equals_one_built_whole_after_every_random_edit(seed, steps):
    rng = random.Random(seed)
    first = PATCHES[seed % len(PATCHES)]
    others = [p for p in PATCHES if p != first]
    with engine(first, also=tuple(others)) as r:
        r.cd = r.slot
        heard: list[tuple[str, bool]] = []
        opened: list[str] = []
        for _ in range(steps):
            opened = graph_edits.edit(r, rng, opened, r.step, [first, *others], SETTLE, heard)
            graph_edits.as_cold(r, opened)
        landed = {kind for kind, ok in heard if ok}
        assert len(landed) >= (10 if steps >= STEPS else 5), sorted(landed)


def _route(r, source: str, target: str):
    from hyperspace import routing
    row = routing.Binding(source, target, "push", 0.25)
    r.table.add(row)
    r.step()
    return row


def _node(view, nid: str):
    return next((n for n in view.nodes if n.id == nid), None)


def test_a_rows_source_no_device_publishes_is_a_port_of_its_placeholder_and_goes_with_it():
    with engine("kinetic/kinetic-tunnel") as r:
        target = graph_edits._free(r)[0]
        assert _node(r.api.graph(r.me), "device:p9") is None
        row = _route(r, "axis@p9:LX", target)
        view = r.api.graph(r.me)
        n = _node(view, "device:p9")
        assert n is not None and n.placeholder and [p.id for p in n.ports] == ["out:axis@p9:LX"]
        assert n.ports[0].patched and n.wires == 1
        graph_edits.as_cold(r, [])
        r.table.remove(row)
        r.step()
        assert _node(r.api.graph(r.me), "device:p9") is None
        graph_edits.as_cold(r, [])


def test_a_route_onto_an_effects_param_puts_a_depth_pin_on_its_render_nodes_port_and_takes_it_away():
    with engine("kinetic/kinetic-tunnel") as r:
        pid = next(p.id for p in sorted(r.reg, key=lambda p: p.id)
                   if p.id.startswith("kaleido.1.") and p.modulatable
                   and p.id not in {b.target for b in r.table.bindings})

        def port():
            return next(q for q in _node(r.api.graph(r.me), "render:kaleido.1").ports
                        if q.id == f"param:{pid}")
        assert f"depth:{pid}" not in port().pins
        row = _route(r, "lfo:1", pid)
        assert f"depth:{pid}" in port().pins and port().patched
        graph_edits.as_cold(r, [])
        r.table.remove(row)
        r.step()
        assert f"depth:{pid}" not in port().pins and not port().patched
        graph_edits.as_cold(r, [])


def test_a_new_cable_counts_on_both_its_nodes_and_marks_both_ports_patched():
    with engine("kinetic/kinetic-tunnel") as r:
        target = next(p for p in graph_edits._free(r) if p.startswith("kaleido.1."))
        before = r.api.graph(r.me)
        lfo, kal = _node(before, "lfo.2").wires, _node(before, "render:kaleido.1").wires
        row = _route(r, "lfo:1", target)
        after = r.api.graph(r.me)
        assert _node(after, "lfo.2").wires == lfo + 1
        assert _node(after, "render:kaleido.1").wires == kal + 1
        assert next(q for q in _node(after, "lfo.2").ports if q.id == "out:lfo:1").patched
        graph_edits.as_cold(r, [])
        r.table.remove(row)
        r.step()
        assert _node(r.api.graph(r.me), "lfo.2").wires == lfo
        graph_edits.as_cold(r, [])


def test_a_clouds_words_are_its_view_nodes_and_its_render_node_is_left_alone():
    from hyperspace import graph as rgraph
    from hyperspace.surface import graphread
    with engine("clouds/cloud-test") as r:
        live = graphread.live(r.api, r.me, r.deck)
        clouds = [n for n in live.nodes if isinstance(n.ref, rgraph.PointCloud)]
        assert clouds
        for n in clouds:
            assert n.said == rgraph.cloud_said(n.ref.role, graphread.device_list(r.api, r.deck)) != ""
            assert getattr(n.ref, "said", "") == ""
            assert r.api.graph(r.me).node(n.id).ref.said == n.said
        graph_edits.as_cold(r, [])


def test_a_clouds_words_are_never_what_its_render_node_was_left_saying():
    from types import SimpleNamespace

    from hyperspace import graph as rgraph
    from hyperspace.graphmodel import VNode, node_said
    cloud = rgraph.PointCloud("cloud.1", "cam")
    cloud.said = "cam: waiting for points"          # left on it by a build before
    assert node_said(VNode("render:cloud.1", "render", "cloud", ref=cloud)) == ""
    assert node_said(VNode("render:cloud.1", "render", "cloud", ref=cloud, said="x")) == "x"
    assert node_said(SimpleNamespace(ref=cloud)) == ""             # a node from before a reload
    other = SimpleNamespace(said="its own")
    assert node_said(VNode("render:x.1", "render", "x", ref=other)) == "its own"
