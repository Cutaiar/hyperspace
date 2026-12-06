"""Numbered instances: a second effect or hands node is its own params, clock
and place, and a name that reads as an instance is refused."""

from __future__ import annotations

from types import SimpleNamespace as NS

import frame_runs
import pytest
from support.graph_json import Stub
from support.loadable import boot, put

from hyperspace import graph as G
from hyperspace import view
from hyperspace.fx import FxState, SpecError, instance_of_name, parse
from hyperspace.library import LOADABLE

ACID_2 = {"kind": "effect", "file": "acid", "instance": 2}


def _registry(fx):
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.params import build_registry
    from hyperspace.view import ViewState

    chain = Analyzer(Analyser())
    return build_registry(ViewState(), Control(chain), NS(chain=chain), None, fx=fx)


def test_a_second_instance_carries_its_own_values_through_load_and_save(tmp_path):
    from hyperspace.fx import declare
    from hyperspace.params import part_of

    fx = FxState()
    reg = _registry(fx)
    assert reg.fx_state is fx
    first = [p.id for p in reg if p.id.startswith("acid.1.")]
    changed = fx.set_instances({"acid": 2})
    assert changed == {"acid.2"}
    declare(reg, fx, changed)
    second = [p.id for p in reg if p.id.startswith("acid.2.")]
    assert sorted(second) == sorted(pid.replace("acid.1.", "acid.2.") for pid in first)
    assert all(view.node_owner(pid) == "acid.2" for pid in second)
    assert reg["acid.2.mix"].label == "Acid 2 mix" and part_of(reg["acid.2.mix"]) == \
        "patch"
    assert fx.specs["acid.2"].name == "acid" and fx.file_of("acid.2") == "acid"
    # its own values and clock
    reg["acid.2.twist"].set(1.7)
    assert fx.values["acid.2"]["twist"] == 1.7 and fx.values["acid.1"]["twist"] != 1.7
    fx.values["acid.1"]["on"] = fx.values["acid.2"]["on"] = True
    fx.values["acid.1"]["speed"], fx.values["acid.2"]["speed"] = 1.0, 2.0
    fx.phase["acid.1"] = fx.phase["acid.2"] = 0.0
    fx.advance(0.5)
    assert fx.phase["acid.2"] == 2 * fx.phase["acid.1"] > 0
    # no order of its own: where it runs is its wires
    assert "acid.2.order" not in reg
    # a hot edit re-declares the acid file: the second keeps its ids
    declare(reg, fx, {"acid"})
    assert "acid.2.twist" in reg and reg["acid.2.twist"].value == 1.7
    # the file reloaded from disk keeps the instance (FxState.load)
    fx.load()
    assert "acid.2" in fx.specs and fx.values["acid.2"]["twist"] == 1.7
    # back to one: its params go, the first's stay
    changed = fx.set_instances({})
    declare(reg, fx, changed)
    assert changed == {"acid.2"} and not [p for p in reg if p.id.startswith("acid.2.")]
    assert all(pid in reg for pid in first) and "acid.2" not in fx.values

    # a loadable patch whose graph holds the acid twice carries fx.acid.2.* in
    # its values, which land once the graph has; a save round-trips both
    rig = boot(tmp_path)
    graph = frame_runs.as_saved(frame_runs.section("acid.1", "acid.2"))
    graph["nodes"].append(ACID_2)
    put(rig.home, "Twice", graph=graph, values={
        "fx.on": True, "acid.1.on": True, "acid.1.twist": 0.3,
        "acid.2.on": True, "acid.2.twist": 1.9})
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/5", "name": "Twice", "graph": {"nodes": [{"kind": "effect", "file": "acid", "instance": 2}]}, "values": {"fx.on": True, "acid.1.on": True, "acid.1.twist": 0.3, "acid.2.on": True, "acid.2.twist": 1.9, "acid.2.order": 70}}, {"schema": "x", "name": "Twice", "graph": graph, "values": {"fx.on": True, "acid.1.on": True, "acid.1.twist": 0.3, "acid.2.on": True, "acid.2.twist": 1.9}})  # TEMP-EQ
    missing = rig.lib.load(LOADABLE, "Twice")
    reg = rig.reg
    assert missing == [] and rig.loaded_patch.notes == []
    assert reg["acid.1.twist"].value == 0.3 and reg["acid.2.twist"].value == 1.9
    assert G.run_back(rig.loaded_patch.graph.spec, "output.all.image") == ("acid.1", "acid.2")
    assert not rig.lib.is_dirty(LOADABLE)
    doc = rig.loaded_patch.document("Twice")
    assert doc["graph"] == rig.loaded_patch.graph.free_doc()          # the frame
    assert {"kind": "effect", "file": "acid", "instance": 2} in doc["graph"]["nodes"]
    assert doc["values"]["acid.2.twist"] == 1.9
    # an id of an instance the graph does not hold is unknown, as ever
    put(rig.home, "Stray", graph=None, values={"acid.3.twist": 1.0})
    assert rig.lib.load(LOADABLE, "Stray") == ["acid.3.twist"]
    assert "acid.2.twist" not in reg and G.run_back(
        rig.loaded_patch.graph.spec, "output.all.image") == ()
    rig.lib.load(LOADABLE, "Twice")
    assert reg["acid.2.twist"].value == 1.9


def test_a_name_that_would_read_as_an_instance_is_refused(tmp_path):
    from hyperspace.fx import FX_DIR

    # `acid.2.glsl` (or any stem with a dot, or `2.glsl`) would read as an
    # instance of the naming rule: refused before parsing, with the reason,
    # never taken for an instance and never dropped by `set_instances`
    (tmp_path / "acid.glsl").write_text((FX_DIR / "acid.glsl").read_text())
    (tmp_path / "acid.2.glsl").write_text((FX_DIR / "acid.glsl").read_text())
    (tmp_path / "2.glsl").write_text((FX_DIR / "acid.glsl").read_text())
    fx = FxState(tmp_path)
    assert set(fx.specs) == {"acid.1"}
    assert "node" in fx.errors["acid.2"] and "node" in fx.errors["2"]
    assert fx.set_instances({"acid": 2}) == {"acid.2"}
    assert fx.specs["acid.2"].label.endswith(" 2") and fx.specs["acid.2"].name == "acid"
    assert fx.specs["acid.1"].label.endswith(" 1")
    fx.load()                                  # a re-scan: the node stays the node
    assert set(fx.specs) == {"acid.1", "acid.2"} and "node" in fx.errors["acid.2"]

    # a file named by a word the graph keeps (`lfo`, `scene`) is refused in
    # words, as the graph refuses its node: never listed, never declared
    for word in ("lfo", "scene"):
        (tmp_path / f"{word}.glsl").write_text((FX_DIR / "acid.glsl").read_text())
    fx = FxState(tmp_path)
    for word in ("lfo", "scene"):
        assert word in G.RESERVED and "graph keeps" in fx.errors[word], fx.errors
        assert word not in fx.files and f"{word}.1" not in fx.specs
        with pytest.raises(ValueError, match="graph's wires keep"):
            G.EffectAt(word, 1)
    assert set(fx.files) == {"acid"}

    # `u_2` would make `<file>.<n>.2`, a key that reads as a node's number:
    # the file does not load
    src = "uniform float u_2; // @param 0 1 0.5 \"Two\"\nvec4 effect(vec2 uv) { return vec4(0); }"
    with pytest.raises(SpecError, match="node's number"):
        parse("bad", src)
    assert instance_of_name("acid.2") == 2 and instance_of_name("acid") is None
    assert instance_of_name("acid.1") == 1 and instance_of_name("acid.x") is None


def test_a_load_lands_the_graph_whole_or_not_at_all_and_undo_puts_it_back(tmp_path):
    from hyperspace.library import LibraryError

    rig = boot(tmp_path)
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    reg = rig.reg
    twice = frame_runs.as_saved(frame_runs.section())
    twice["nodes"].append(ACID_2)
    put(rig.home, "Twice", graph=twice, values={"acid.2.twist": 1.9})
    import _eq  # TEMP-EQ
    _eq.same_doc({"schema": "hyperspace.preset/5", "name": "Twice", "graph": {"nodes": [{"kind": "effect", "file": "acid", "instance": 2}]}, "values": {"acid.2.twist": 1.9}}, {"schema": "x", "name": "Twice", "graph": twice, "values": {"acid.2.twist": 1.9}})  # TEMP-EQ
    # a patch with no graph, and one whose graph does not read: their
    # values of an instance neither holds are unknown ids
    put(rig.home, "Plain", graph=None, values={"acid.2.twist": 0.5, "shape.1.bright": 3.0})
    put(rig.home, "Newer", graph={"frame": "wired", "nodes": [{"kind": "cloud", "role": "kinect"}]},
        values={"acid.2.twist": 0.5})
    for other in ("Plain", "Newer"):
        rig.lib.load(LOADABLE, "Twice")
        assert reg["acid.2.twist"].value == 1.9
        missing = rig.lib.load(LOADABLE, other)
        assert missing == ["acid.2.twist"] and rig.lib.current(LOADABLE) == other
        gs = rig.loaded_patch.graph            # Plain's spec is its bare run
        assert "acid.2.twist" not in reg and (gs.spec is None or not gs.spec.effect_counts())
        assert any("unknown id(s): acid.2.twist" in n for n in rig.loaded_patch.notes)
    # a raise after the graph landed (not a value error): the graph that
    # was there comes back, with its instances' values, and the load stops
    rig.lib.load(LOADABLE, "Twice")
    real = rig.lib._fresh_of

    def boom(group):
        raise KeyError("boom")
    rig.lib._fresh_of = boom                # what a load fills from
    try:
        with pytest.raises((KeyError, LibraryError)):
            rig.lib.load(LOADABLE, "Plain")
    finally:
        rig.lib._fresh_of = real
    assert reg["acid.2.twist"].value == 1.9 and rig.loaded_patch.graph.spec is not None
    assert "acid.2" in rig.reg.fx_state.specs and rig.lib.current(LOADABLE) == "Twice"

