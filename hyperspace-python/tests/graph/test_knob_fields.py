"""A field wired into a knob is taken with its depth; knobs that cannot take one say why."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from support.field_wire import _views
from support.graph_faces import _faces, _px
from support.graphview import views
from wavepatch import ALONG, nodes, wave_patch, wires

from hyperspace import fx
from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.outputs import Switches

DISTORT = Path(__file__).resolve().parents[2] / "loadable" / "distort"
SAVED = sorted(p for p in DISTORT.glob("*.json")
               if any(k.startswith("wave.1.") for k in json.loads(p.read_text())["values"])
               and "shake" not in p.stem and "blocks" not in p.stem and "all-three" not in p.stem)


def _wired(*wires, nodes=("line", "wave")):
    """A wired frame: shape into the scene, `nodes` declared, `wires` (pairs,
    or dicts with a depth)."""
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in nodes],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *(w if isinstance(w, dict) else {"from": w[0], "to": w[1]} for w in wires)]}


def _spec(section):
    return G.read_graph(section, effects=set(FxState().specs))


def _section(wires, nodes=()):
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      {"from": "pattern.1", "to": "shape.1.faces"}, *wires]}


def test_a_field_into_a_knob_stands_and_keeps_its_depth():
    sec = _wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"),
                 {"from": "line.1.slot.1", "to": "wave.1.amount", "depth": 0.25})
    spec = _spec(sec)
    assert not spec.notes, spec.notes
    w = next(w for w in spec.wires if w.dst == "wave.1.amount")
    assert w.depth == 0.25
    assert w.to_json() == {"from": "line.1.slot.1", "to": "wave.1.amount", "depth": 0.25}
    # a depth of 1 is not written: every other wire is saved as it was
    assert G.Wire("line.1.slot.1", "wave.1.amount").to_json() == {"from": "line.1.slot.1", "to": "wave.1.amount"}
    # the depth is not part of what the wire is
    assert G.Wire("line.1.slot.1", "wave.1.amount", 0.5) == G.Wire("line.1.slot.1", "wave.1.amount")
    # read back as written
    again = _spec({**sec, "wires": [x.to_json() for x in spec.wires]})
    assert next(w for w in again.wires if w.dst == "wave.1.amount").depth == 0.25
    from hyperspace import patches
    assert patches.wire_type(w, patches.INTO) == G.FIELD     # the one lookup


@pytest.mark.parametrize("port,said", [
    ("along", "Wave's Along is a choice: a choice takes no field"),
    ("steps", "Wave's Steps is a whole number (it counts): a count takes no field"),
    ("drift", "Wave's Drift is a rate: its clock turns once for the whole frame"),
])
def test_a_knob_that_takes_no_field_says_why(port, said):
    spec = _spec(_wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"),
                        ("line.1.slot.1", f"wave.1.{port}")))
    assert any(said in n for n in spec.notes), spec.notes


def test_graph_draws_a_knobs_field_port_once_wired():
    from hyperspace import graphview
    from hyperspace.params import Registry
    from hyperspace.routing import Bindings

    def ports(section):
        spec = _spec(section)
        g = G.build_graph(views(Switches()), spec.wiring(), effects=("line.1", "wave.1"))
        view = graphview.build(Bindings(), Registry(), None, None, g, spec)
        return {p.id for n in view.nodes for p in n.ports}
    plain = ports(_wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image")))
    assert "rin:wave.1.slot.1/image" in plain and "rin:wave.1/amount" not in plain
    wired = ports(_wired(("scene", "wave.1.slot.1.image"), ("wave.1.slot.1", "output.all.image"),
                         ("line.1.slot.1", "wave.1.amount")))
    assert "rin:wave.1/amount" in wired and "rin:wave.1/waves" not in wired


def test_a_slot_inherits_its_effects_field_only_when_unfed_and_never_through_a_loop():

    def build(wires, nodes):
        section = _section(wires, nodes)
        spec = G.read_graph(section, effects=set(FxState().specs))
        assert not spec.notes, spec.notes
        return G.build_graph(views(Switches()), spec.wiring(),
                             effects=tuple(sorted({f"{n['file']}.1" for n in nodes})))

    def slot(g):
        return next(n for n in g.nodes.values() if isinstance(n, G.Effect)
                    and n.name.startswith("wave.1.slot.2"))
    # Wave itself unfed: its slot still reads the field on Amount
    g = build([{"from": "scene", "to": "wave.1.slot.2.image"},
               {"from": "wave.1.slot.2", "to": "output.all.image"},
               {"from": "line.1.slot.1", "to": "wave.1.amount", "depth": 0.5}],
              [{"kind": "effect", "file": "wave", "slots": 2}, {"kind": "effect", "file": "line"}])
    assert slot(g).depths.get("amount") == 0.5
    # the slot feeds the field: no inheritance, said
    g = build([{"from": "scene", "to": "wave.1.slot.1.image"}, {"from": "scene", "to": "wave.1.slot.2.image"},
               {"from": "wave.1.slot.2", "to": "tofield.1.slot.1.image"},
               {"from": "tofield.1.slot.1", "to": "wave.1.amount"},
               {"from": "wave.1.slot.1", "to": "output.all.image"},
               {"from": "wave.1.slot.2", "to": "output.1.image"}],
              [{"kind": "effect", "file": "wave", "slots": 2}, {"kind": "effect", "file": "tofield"}])
    assert "amount" not in slot(g).depths
    assert any("makes a loop" in v for v in g.dormant.values())


@pytest.mark.slow
@pytest.mark.parametrize("path", SAVED, ids=lambda p: p.stem)
def test_a_saved_wave_look_draws_the_same_as_its_patch_of_fields(ctx, path):
    """The look's Wave values through the real renderer: `scene → wave →
    output 1`, and the patch in its place, three frames each."""

    from hyperspace.render import Renderer

    saved = {k[len("wave.1."):]: v for k, v in json.loads(path.read_text())["values"].items()
             if k.startswith("wave.1.")}

    def frames(nodes, wires, values, instances=None):
        r = Renderer(ctx)
        r.ghost_of("hands.1").state.on = False
        section = {"frame": "wired", "nodes": nodes,
                   "wires": [{"from": "shape.1", "to": "scene.geometry"},
                             {"from": "pattern.1", "to": "shape.1.faces"}, *wires]}
        spec = G.read_graph(section, effects=set(r.fx.state.specs))
        assert not spec.notes, spec.notes
        if instances:
            r.fx.state.set_node_counts(instances)
        r.wiring = spec.wiring()
        for name, v in values.items():
            r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
        vs = _views(ctx, 1)
        out = []
        for k in range(3):
            r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0 + k * 0.37)
            out.append(_px(vs[0].target))
        return out

    wave = FxState()
    wave.values["wave.1"].update({**saved, "on": True})
    v = dict(wave.values["wave.1"])
    file = frames([{"kind": "effect", "file": "wave"}],
                  [{"from": "scene", "to": "wave.1.slot.1.image"}, {"from": "wave.1.slot.1", "to": "output.1.image"}],
                  {"wave": v})
    patch = frames(nodes(v), [*wires(v), {"from": "scene", "to": "displace.1.slot.1.image"},
                           {"from": "displace.1.slot.1", "to": "output.1.image"}],
                   wave_patch(v), instances={ALONG[v["along"]]: 2})
    for k, (a, b) in enumerate(zip(file, patch, strict=True)):
        d = np.abs(a.astype(int) - b).max(axis=2)
        hard = v["shape"] in (2, 3) or v["steps"] > 0
        if hard:
            assert (d > 0).sum() <= d.size // 100, (path.stem, k, int(d.max()), int((d > 0).sum()))
        else:
            assert np.array_equal(a, b), (path.stem, k, int(d.max()), int((d > 0).sum()))


def test_a_thirteenth_field_knob_on_one_effect_is_refused():
    """Palette takes a field on every one of its knobs; the first twelve
    (by key) stand and the thirteenth is dropped with a note naming the
    limit."""
    knobs = sorted(fx.field_knobs(FxState().specs["palette.1"]))
    assert len(knobs) > fx.KNOB_UNITS
    spec = _spec(_wired(("scene", "palette.1.slot.1.image"), ("palette.1.slot.1", "output.all.image"),
                        *(("line.1.slot.1", f"palette.1.{k}") for k in knobs[:fx.KNOB_UNITS + 1]),
                        nodes=("line", "palette")))
    said = G.KNOB_FIELDS_MOST.format(node="palette.1", most=fx.KNOB_UNITS)
    assert spec.notes == (f"wire line.1.slot.1 → palette.1.{knobs[fx.KNOB_UNITS]} — {said}",)
    standing = {w.port for w in spec.wires if w.node == "palette.1" and w.port in knobs}
    assert standing == set(knobs[:fx.KNOB_UNITS])
