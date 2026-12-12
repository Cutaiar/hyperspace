"""A wire the build cannot honour is dropped with a note naming it, and the
rest of the section stands."""

from __future__ import annotations

import frame_runs
import pytest
from support.graph_json import Stub
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired
from support.loadable import boot, put

from hyperspace import graph as G
from hyperspace import loadable
from hyperspace.fx import FxState
from hyperspace.library import LOADABLE

FILES = {"warp", "acid", "palette", "kaleido"}
RUN = ("frame", "fx.image")


def note(pair, words):
    return f"wire {G.Wire(*pair)} — {words}"


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _wires(*pairs) -> list[dict]:
    return [{"from": a, "to": b} for a, b in pairs]


def _knob_section(*wires, nodes=("line", "wave")):
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in nodes],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *(w if isinstance(w, dict) else {"from": w[0], "to": w[1]} for w in wires)]}


def _touches(wire, name):
    """`wire` leaves node `name` (or one of its pins) or goes into one of its ports."""
    return (wire.src == name or wire.src.startswith(name + ".")
            or wire.dst.startswith(name + "."))


MATTE = {"kind": "matte"}
SEGMENT = {"kind": "segment"}


@pytest.mark.parametrize(("section_of", "name", "hint"), [
    (lambda: wired(("channel.a", "matte.1.image"), ("matte.1", "output.2.image"), *FACTORY_FRAME),
     "matte.1", 'add one: {"kind": "matte"}'),
    (lambda: wired(("channel.a", "cut.1.image"), ("cut.1", "output.2.image"), *FACTORY_FRAME),
     "cut.1", None),
    (lambda: wired(("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image"),
                   *FACTORY_FRAME), "segment.1", 'add one: {"kind": "segment"}'),
    (lambda: wired(("channel.a", "segment.2.image"), ("segment.2.bg", "output.2.image"),
                   *FACTORY_FRAME, nodes=[SEGMENT]), "segment.2", 'add one: {"kind": "segment"}'),
], ids=["matte.1", "cut.1", "segment.1", "segment.2"])
def test_a_wire_to_an_undeclared_node_is_dropped_with_a_note_naming_it(section_of, name, hint):
    sec = section_of()
    refused = [G.Wire(w["from"], w["to"]) for w in sec["wires"]
               if _touches(G.Wire(w["from"], w["to"]), name)]
    spec = G.read_graph(sec)
    # one note for each wire to or from the missing node, naming it and the wire
    assert len(spec.notes) == len(refused), spec.notes
    for w, n in zip(refused, spec.notes, strict=True):
        assert n.startswith(f"wire {w} — ") and name in n.removeprefix(f"wire {w} — "), n
        assert hint is None or hint in n, n
    assert not any(_touches(w, name) for w in spec.wires)
    assert spec.wires == tuple(G.Wire(w["from"], w["to"]) for w in sec["wires"]
                               if G.Wire(w["from"], w["to"]) not in refused)


def test_a_wire_from_frame_or_to_fx_or_by_an_old_id_is_dropped_with_a_note():
    for pair, name in ((("scene", "fx.image"), "fx"), (("frame", "acid.1.slot.1.image"), "frame")):
        spec = G.read_graph(wired(pair))
        assert spec.notes == (note(pair, G.GONE_IN_A_WIRED_FRAME.format(name=name)),)
        assert spec.wires == ()
    # an old id names no node of a wired frame (`ghost` is no effect file)
    for pair in (("media.a", "output.all.image"), ("hands.1.layer", "output.2.readout"),
                 ("ghost", "scene.geometry")):
        spec = G.read_graph(wired(pair), effects=FILES)
        assert len(spec.notes) == 1 and spec.notes[0].startswith(f"wire {G.Wire(*pair)} — ")
        assert spec.wires == ()
    with pytest.raises(G.GraphError, match="unknown node kind 'history'"):
        G.read_graph(wired(nodes=[{"kind": "history"}]))


def test_geometry_and_ground_go_only_where_they_belong():
    spec = G.read_graph(wired(("shape.1", "output.all.image")))
    assert spec.notes == (note(("shape.1", "output.all.image"),
                               "shape.1 makes geometry, output.all.image takes a picture"),)
    spec = G.read_graph(wired(("hands.1", "acid.1.slot.1.image")))
    assert spec.notes == (note(("hands.1", "acid.1.slot.1.image"),
                               G.GEOMETRY_INTO_SCENE.format(src="hands.1")),)
    spec = G.read_graph(wired(("shape.1", "scene.geometry")))
    assert spec.notes == () and spec.wires == (G.Wire("shape.1", "scene.geometry"),)
    # the scene takes geometry only
    spec = G.read_graph(wired(("channel.a", "scene.geometry")))
    assert spec.notes == (note(("channel.a", "scene.geometry"),
                               "channel.a makes a picture, scene.geometry takes geometry"),)
    # an output takes its picture and nothing else: a wire into any other
    # port of one is refused naming the port it has
    for src, dst in (("hands.1.guide", "output.1.guide"), ("channel.a", "output.all.hands"),
                     ("scene", "output.all.guide"), ("scene.depth", "output.2.depth")):
        node, _, port = dst.rpartition(".")
        spec = G.read_graph(wired((src, dst)))
        assert spec.notes == (note((src, dst), f"{node} has no port '{port}' (it takes image)"),)
        assert spec.wires == ()
    # the hands' own scene and their guide go where a picture goes
    assert G.read_graph(wired(("hands.1", "scene.2.geometry"), ("scene.2", "composite.1.over"),
                              ("hands.1.guide", "output.1.image"),
                              nodes=[{"kind": "scene", "instance": 2}])).notes == ()
    # a hands layer is no node: a wire naming one is refused, saying so
    spec = G.read_graph(wired(("hands.1.layer", "composite.1.over")))
    assert spec.notes == (note(("hands.1.layer", "composite.1.over"),
                               G.LAYER_GONE.format(name="hands.1.layer")),)
    assert spec.wires == ()
    # ground reads clean into an output and is dropped into an effect
    spec = G.read_graph(wired(("ground", "output.2.image"),
                              ("shape.1", "scene.geometry"), ("scene", "output.all.image")))
    assert spec.notes == ()
    assert "ground" not in G.reaches(spec)
    spec = G.read_graph(wired(("ground", "acid.1.slot.1.image")))
    assert spec.notes == (note(("ground", "acid.1.slot.1.image"), G.GROUND_ONLY_INTO_OUTPUTS),)
    assert G.GROUND == "ground"


def test_a_switch_takes_eight_pictures_and_a_ninth_is_dropped():
    nodes = [{"kind": "switch"}]
    spec = G.read_graph(wired(("channel.a", "switch.1.in1"), ("channel.h", "switch.1.in8"),
                              ("switch.1", "pattern.1.media"), ("pattern.1", "output.all.image"),
                              nodes=nodes))
    assert not spec.notes
    assert G.reaches(spec) >= {"channel.a", "channel.h", "switch.1"}
    spec = G.read_graph(wired(("channel.a", "switch.1.in9"), nodes=nodes))
    assert len(spec.notes) == 1 and "in9" in spec.notes[0]
    assert spec.wires == ()


def test_a_depth_on_a_picture_wire_is_dropped():
    spec = G.read_graph(
        _knob_section(("wave.1.slot.1", "output.all.image"),
                      {"from": "scene", "to": "wave.1.slot.1.image", "depth": 2.0}),
        effects=set(FxState().specs))
    assert any("only a field into a knob takes one" in n for n in spec.notes), spec.notes


def test_a_refused_wire_takes_nothing_and_the_save_writes_what_runs(tmp_path):
    # unreadable wires are a GraphError
    for bad in ("x", [1], [{"from": "a"}], [{"from": "scene", "to": "history"}],
                [{"from": "scene", "to": "history.image", "how": 1}]):
        with pytest.raises(G.GraphError):
            G.read_graph({G.FRAME_KEY: G.WIRED_FRAME, "wires": bad})
    # through a loadable patch load
    rig = boot(tmp_path)
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    # the hands drawn in the scene and in a scene of their own, output 2's
    # picture; the hands geometry wired into output 1's picture is refused
    stands = frame_runs.over(frame_runs.section(scene_hands=(1,)),
                             ("scene.2", "output.2.image"),
                             ("hands.1", "scene.2.geometry"), ("camera.1", "scene.camera"),
                             nodes=[{"kind": "camera"}, {"kind": "scene", "instance": 2}])
    section_ = frame_runs.over(stands, ("hands.1", "output.1.image"))
    put(rig.home, "Odd", values={"shape.1.bright": 3.0}, graph=section_)
    rig.lib.load(LOADABLE, "Odd")
    assert rig.loaded_patch.notes == [
        ("graph: wire hands.1 → output.1.image — hands.1 makes geometry, output.1.image takes a "
         "picture; dropped")]                   # (no default stands in)
    assert stub.wiring == G.read_graph(stands).wiring()
    # (the save is the frame the load landed)
    assert rig.loaded_patch.document("Odd")[loadable.GRAPH_KEY] == rig.loaded_patch.graph.free_doc()
    assert not rig.lib.is_dirty(LOADABLE)


def test_the_scene_takes_several_geometry_wires_in_order_and_other_ports_refuse_two():
    spec = G.read_graph(wired(("hands.1", "scene.geometry"), ("hands.2", "scene.geometry"),
                              ("shape.1", "scene.geometry"),
                              nodes=[{"kind": "hands", "instance": 2}]))
    assert spec.notes == ()
    assert [w.src for w in spec.wires if w.dst == "scene.geometry"] == ["hands.1", "hands.2",
                                                                         "shape.1"]
    assert "scene.geometry" in G.MANY_PORTS
    # any other port still takes one wire
    spec = G.read_graph(wired(("scene", "output.all.image"),
                              ("channel.a", "output.all.image")))
    assert len(spec.notes) == 2 and spec.wires == ()


def test_a_live_frame_refuses_look_backs_and_placements():
    base = (("shape.1", "scene.geometry"), ("scene", "output.all.image"))
    # a look-back entry, its `holds`, the hands' `into`, a placement: refused in words
    for entry, words in (({"kind": "lookback"}, "unknown node kind 'lookback'"),
                         ({"kind": "lookback", "holds": "scene+hands"},
                          "unknown node kind 'lookback'"),
                         ({"kind": "hands", "instance": 2, "into": "scene"},
                          "hands node: no key 'into'"),
                         ({"kind": "effect", "file": "palette", "after": "hands"},
                          "effect node: no key 'after'"),
                         ({"kind": "effect", "file": "palette", "into": "output.1"},
                          "effect node: no key 'into'")):
        with pytest.raises(G.GraphError, match=words):
            G.read_graph(wired(*base, nodes=[entry]), effects={"palette"})
    # wires to and from a look-back name no node
    spec = G.read_graph(wired(*base, ("lookback", "output.2.image"),
                              ("scene", "lookback.scene")))
    assert len(spec.notes) == 2 and all("lookback" in n for n in spec.notes)
    assert spec.wires == tuple(G.Wire(*p) for p in base)
