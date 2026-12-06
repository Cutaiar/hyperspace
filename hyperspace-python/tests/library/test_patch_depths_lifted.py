"""A patch from before the tapers (no `units` marker) lifted by the tool: its
depths onto a retapered effect param are measured along the taper, and a
marked one is left as it is."""

import json

import pytest

from hyperspace import fx, headless, patches
from hyperspace.fx import FxState
from hyperspace.params import DEPTH_TAPER, DEPTH_UNIT, UNITS_KEY, Kind, Param
from hyperspace.routing import Bindings
from tools.migration import fragments

# a patch from before the tapers: no `units` marker
OLD_PATCH = {
    "schema": "hyperspace.patch/1", "name": "acid wash", "note": "",
    "nodes": [{"kind": "effect", "file": "acid"}, {"kind": "effect", "file": "wobble"}],
    "wires": [{"from": "acid", "to": "wobble.image"}],
    "values": {"fx.acid.on": True, "fx.wobble.on": True, "fx.wobble.amount": 0.3},
    "modifiers": [{"id": "mod.1", "kind": "smooth", "in": ["hand:right.y"], "attack": 0.05}],
    "routes": [{"source": "mod:1", "target": "fx.wobble.amount", "op": "push", "value": 0.3}],
    "desk": [], "macros": {}, "lfos": [], "envs": [],
    "ports": [{"id": "in", "type": "image", "to": "acid.image", "was": "scene"},
              {"id": "out", "type": "image", "from": "wobble", "was": "output.all.image"}],
    "layout": {}}


@pytest.fixture(scope="module")
def files():
    return FxState().files


def _linear(lo: float, hi: float, value: float) -> Param:
    box = {"v": value}
    return Param("old", "", Kind.CONTINUOUS, lambda: box["v"], lambda x: box.__setitem__("v", x),
                 lo=lo, hi=hi)


def _tapered(taper, lo: float, hi: float, value: float) -> Param:
    box = {"v": value}
    return Param("new", "", Kind.CONTINUOUS, lambda: box["v"], lambda x: box.__setitem__("v", x),
                 taper=taper, lo=lo, hi=hi)


def _reach(p: Param, offset: float) -> float:
    """What a performer's offset lands on `p`: modulate, apply, read."""
    p.modulate(offset)
    p.apply()
    v = float(p.value)
    p.apply()           # let go: the base comes back
    return v


def test_a_lifted_patch_carries_the_units_marker(tmp_path, files):
    assert (patches.UNITS_KEY, patches.UNITS) == (UNITS_KEY, {DEPTH_UNIT: DEPTH_TAPER})
    old = json.loads(json.dumps(OLD_PATCH))             # from before: no marker
    assert UNITS_KEY not in old
    row = next(r for r in old["routes"] if r["target"] == "fx.wobble.amount")
    assert row == {"source": "mod:1", "target": "fx.wobble.amount", "op": "push", "value": 0.3}
    home = tmp_path / "home"
    (home / "patches").mkdir(parents=True)
    (home / "patches" / "acid-wash.json").write_text(json.dumps(fragments.forward(old, files)))
    marked = {**old, UNITS_KEY: dict(patches.UNITS)}
    (home / "patches" / "marked.json").write_text(json.dumps(fragments.forward(marked, files)))
    app = headless.make_app(home)
    doc = app.lib.read_patch("acid-wash")
    got = next(r for r in doc["routes"] if r["target"] == "wobble.1.amount")
    lo, hi, _, taper = fx.retaper_of("wobble.1.amount", files)
    base = old["values"]["fx.wobble.amount"]
    assert _reach(_tapered(taper, lo, hi, base), got["value"]) == pytest.approx(
        _reach(_linear(lo, hi, base), 0.3))
    assert got["value"] != 0.3 and doc[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert next(r for r in app.lib.read_patch("marked")["routes"]
                if r["target"] == "wobble.1.amount")["value"] == 0.3
    # the pure reader reads what it is given; a spawn of the door's document
    # lands the converted rows
    assert next(r for r in patches.read(old).routes
                if r["target"] == "fx.wobble.amount")["value"] == 0.3
    landing = patches.spawn(doc, patches.Host.of(None, Bindings([]), {}))
    assert next(r for r in landing.routes if r["target"].endswith("wobble.1.amount")
                )["value"] == got["value"]
    # the writer: a lift of nothing still says its units
    lifted, _refused = patches.lift(None, Bindings([]), {}, None, [])
    assert lifted[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER} and list(lifted) == list(patches.KEYS)
    assert patches.check({**lifted, "name": "x"}) == []
