"""A wire the build cannot honour is dropped with a note naming it, and the
rest of the section stands."""

from __future__ import annotations

import pytest
from support.graph_json import Stub, _bare, _old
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
            "wires": [{"from": "shape", "to": "scene.geometry"},
                      *(w if isinstance(w, dict) else {"from": w[0], "to": w[1]} for w in wires)]}


def _touches(wire, name):
    """`wire` leaves node `name` (or one of its pins) or goes into one of its ports."""
    return (wire.src == name or wire.src.startswith(name + ".")
            or wire.dst.startswith(name + "."))


MATTE = {"kind": "matte"}
SEGMENT = {"kind": "segment"}


BACKDROP2_HINT = '(add one: {"kind": "backdrop", "instance": 2})'


@pytest.mark.parametrize(("section_of", "name", "hint"), [
    (lambda: section(RUN, ("scene", "delay.2.image"), nodes=[{"kind": "delay"}]), "delay.2",
     None),
    (lambda: section(RUN, ("media.a", "resize.image")), "resize", None),
    (lambda: section(RUN, ("echo.3", "output.2.image")), "echo.3", None),
    (lambda: wired(("pattern", "shape.faces"), ("shape", "scene.geometry"),
                   ("scene", "backdrop.2.scene"), ("pattern", "backdrop.2.image"),
                   ("backdrop.2", "output.all.image")), "backdrop.2", BACKDROP2_HINT),
    (lambda: wired(("channel.a", "matte.image"), ("matte", "output.2.image"), *FACTORY_FRAME),
     "matte", 'add one: {"kind": "matte"}'),
    (lambda: wired(("channel.a", "cut.image"), ("cut", "output.2.image"), *FACTORY_FRAME),
     "cut", None),
    (lambda: wired(("channel.a", "segment.image"), ("segment.fg", "output.2.image"),
                   *FACTORY_FRAME), "segment", 'add one: {"kind": "segment"}'),
    (lambda: wired(("channel.a", "segment.2.image"), ("segment.2.bg", "output.2.image"),
                   *FACTORY_FRAME, nodes=[SEGMENT]), "segment.2", 'add one: {"kind": "segment"}'),
], ids=["delay.2", "resize", "echo.3", "backdrop.2", "matte", "cut", "segment", "segment.2"])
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
    for pair, name in ((("scene", "fx.image"), "fx"), (("frame", "acid.image"), "frame")):
        spec = G.read_graph(wired(pair))
        assert spec.notes == (note(pair, G.GONE_IN_A_WIRED_FRAME.format(name=name)),)
        assert spec.wires == ()
    for pair, old, new in ((("history", "output.all.image"), "history", "lookback"),
                           (("ghost", "scene.geometry"), "ghost", "hands"),
                           (("media.a", "output.all.image"), "media.a", "channel.a"),
                           (("hands.layer", "output.2.readout"), "output.2.readout",
                            "output.2.guide")):
        spec = G.read_graph(wired(pair))
        assert spec.notes == (note(pair, G.OLD_ID_IN_A_WIRED_FRAME.format(old=old, new=new)),)
        assert spec.wires == ()
    with pytest.raises(G.GraphError) as err:
        G.read_graph(wired(nodes=[{"kind": "history"}]))
    assert str(err.value) == G.OLD_ID_IN_A_WIRED_FRAME.format(old="history", new="lookback")
    # `frame` feeds the run only
    for dst in ("delay.image", "acid.aux", "output.2.image"):
        spec = G.read_graph(section(RUN, ("frame", dst), nodes=[{"kind": "delay"}]))
        assert spec.notes == (f"wire frame → {dst} — {G.FRAME_SOURCE_REFUSAL}",)
        assert G.Wire("frame", dst) not in spec.wires
    assert G.read_graph(section(("frame", "acid.image"), ("acid", "fx.image"))).notes == ()
    # fx.image takes a branch from frame only
    spec = G.read_graph(section(("media.a", "acid.2.image"), ("acid.2", "fx.image")))
    assert spec.notes and G.Wire("acid.2", "fx.image") not in spec.wires
    assert "fx.image" in spec.notes[-1]


def test_geometry_and_ground_go_only_where_they_belong():
    spec = G.read_graph(wired(("shape", "output.all.image")))
    assert spec.notes == (note(("shape", "output.all.image"),
                               "shape makes geometry, output.all.image takes a picture"),)
    spec = G.read_graph(wired(("hands", "acid.image")))
    assert spec.notes == (note(("hands", "acid.image"),
                               G.GEOMETRY_INTO_SCENE.format(src="hands")),)
    spec = G.read_graph(wired(("shape", "scene.geometry")))
    assert spec.notes == () and spec.wires == (G.Wire("shape", "scene.geometry"),)
    # the scene takes geometry only; a guide takes a layer or a guide
    spec = G.read_graph(wired(("channel.a", "scene.geometry")))
    assert spec.notes == (note(("channel.a", "scene.geometry"),
                               "channel.a makes a picture, scene.geometry takes geometry"),)
    assert G.read_graph(wired(("hands.guide", "output.1.guide"))).notes == ()
    assert G.read_graph(wired(("hands.layer", "output.all.guide"))).notes == ()
    assert G.read_graph(wired(("scene", "output.all.guide"))).notes != ()
    # ground reads clean into an output and is dropped into an effect
    spec = G.read_graph(wired(("ground", "output.2.image"), ("ground", "output.all.hands"),
                              ("shape", "scene.geometry"), ("scene", "output.all.image")))
    assert spec.notes == ()
    assert "ground" not in G.reaches(spec)
    spec = G.read_graph(wired(("ground", "acid.image")))
    assert spec.notes == (note(("ground", "acid.image"), G.GROUND_ONLY_INTO_OUTPUTS),)
    assert G.GROUND == "ground"


def test_a_switch_takes_eight_pictures_and_a_ninth_is_dropped():
    nodes = [{"kind": "switch"}]
    spec = G.read_graph(section(("media.a", "switch.in1"), ("media.h", "switch.in8"),
                                ("switch", "pattern.media"), nodes=nodes))
    assert not spec.notes
    assert G.reaches(spec) >= {"media.a", "media.h", "switch"}
    spec = G.read_graph(section(("media.a", "switch.in9"), nodes=nodes))
    assert len(spec.notes) == 1 and "in9" in spec.notes[0]
    assert spec.wires == ()


def test_a_depth_on_a_picture_wire_is_dropped():
    spec = G.read_graph(
        _knob_section(("wave", "output.all.image"),
                      {"from": "scene", "to": "wave.image", "depth": 2.0}),
        effects=set(FxState().specs))
    assert any("only a field into a knob takes one" in n for n in spec.notes), spec.notes


def test_a_refused_wire_takes_nothing_and_the_save_writes_what_runs(tmp_path):
    cases = [
        (("ghost", "output.1.image"),
         "ghost makes geometry, output.1.image takes a picture"),
        (("history", "scene.geometry"), "history makes a picture, scene.geometry takes geometry"),
        (("cover", "output.1.hands"), "cover makes a mask, output.1.hands takes a picture"),
        (("palette", "output.1.picture"),
         "output.1 has no port 'picture' (it takes image, hands, readout)"),
        (("Teapot", "output.1.image"), "no node 'Teapot': a wire leaves"),
        (("teapot", "output.1.image"), "no teapot effect in this build"),
        (("palette", "teapot.image"), "no teapot effect in this build"),
        # `fx` is the pipeline end, not an effect file
        (("palette", "fx.image"), "fx.image takes the run from frame; to replace"),
        (("output.1", "output.2.image"), "output.1 is an output: it makes nothing"),
        (("hands.2", "output.1.hands"), "no hands.2 layer in this graph (hands makes"),
        (("ghost", "scene.geometry"), "a hands node's place is its into"),
        (("palette", "output.1.readout"), "output.1.readout takes a hands layer's guide"),
        (("palette", "palette.image"), "palette into itself makes a loop"),
        (("scene", "acid.3.image"), "no acid.3 effect in this build"),
    ]
    for (a, b), why in cases:
        spec = G.read_graph({"nodes": [{"kind": "hands", "into": "scene"}],
                             "wires": _wires((a, b))}, effects=FILES)
        assert len(spec.notes) == 1, (a, b, spec.notes)
        assert spec.notes[0].startswith(f"wire {a} → {b} — {why}"), spec.notes
        assert spec.wires == () and spec.wiring().wires == () and spec.wiring().placed == ()
        assert spec.wiring().hands == "scene"                # the rest stands
    # two wires into one port: each refused, the port keeps its default
    spec = G.read_graph({"wires": _wires(("scene", "output.1.image"),
                                         ("history", "output.1.image"),
                                         ("hands", "output.2.hands"))})
    assert spec.notes == tuple(
        f"wire {s} → output.1.image — output.1.image takes one wire, and 2 go into it "
        "(scene and history): it keeps its default" for s in ("scene", "history"))
    assert spec.wires == (G.Wire("hands", "output.2.hands"),)
    # … a short-key placement counts as one: the wire is refused, the placement stands
    spec = G.read_graph({"nodes": [{"kind": "effect", "file": "palette", "into": "output.1"}],
                         "wires": _wires(("history", "output.1.image"))})
    assert spec.notes[0].startswith("wire history → output.1.image — output.1.image takes one")
    assert spec.wiring().placed == (G.EffectAt("palette", 1, into="output.1"),)
    # an effect a short key places is not wired elsewhere
    spec = G.read_graph({"nodes": [{"kind": "effect", "file": "palette", "after": "hands"}],
                         "wires": _wires(("palette", "output.2.hands"))})
    assert spec.notes == (("wire palette → output.2.hands — palette sits after 'hands' already "
                           "(its node says so): one place"),)
    # unreadable wires are a GraphError
    for bad in ("x", [1], [{"from": "a"}], [{"from": "scene", "to": "history"}],
                [{"from": "scene", "to": "history.image", "how": 1}]):
        with pytest.raises(G.GraphError):
            G.read_graph({"wires": bad})
    # through a loadable patch load
    rig = boot(tmp_path)
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    section_ = {"nodes": [{"kind": "hands", "into": "scene"}],
                "wires": _wires(("ghost", "output.1.image"), ("hands", "output.2.hands"))}
    put(rig.home, "Odd", values={"view.bright": 3.0}, graph=section_)
    rig.lib.load(LOADABLE, "Odd")
    assert rig.loaded_patch.notes == [       # (in the new ids — `ghost` is `hands`)
        ("graph: wire hands → output.1.image — hands makes geometry, output.1.image takes a "
         "picture; dropped")]                   # (no default stands in)
    assert _bare(_old(stub.wiring)) == G.Wiring(hands="scene",
                                                wires=(G.Wire("hands", "output.2.hands"),))
    # (the save is the frame the load landed)
    assert rig.loaded_patch.document("Odd")[loadable.GRAPH_KEY] == rig.loaded_patch.graph.free_doc()
    assert not rig.lib.is_dirty(LOADABLE)


def test_the_scene_takes_several_geometry_wires_in_order_and_other_ports_refuse_two():
    spec = G.read_graph(wired(("hands", "scene.geometry"), ("hands.2", "scene.geometry"),
                              ("shape", "scene.geometry"),
                              nodes=[{"kind": "hands", "instance": 2}]))
    assert spec.notes == ()
    assert [w.src for w in spec.wires if w.dst == "scene.geometry"] == ["hands", "hands.2",
                                                                         "shape"]
    assert "scene.geometry" in G.MANY_PORTS
    # any other port still takes one wire
    spec = G.read_graph(wired(("scene", "output.all.image"),
                              ("channel.a", "output.all.image")))
    assert len(spec.notes) == 2 and spec.wires == ()


def test_a_live_frame_refuses_look_backs_and_placements_and_the_migration_still_reads_them():
    base = (("shape", "scene.geometry"), ("scene", "output.all.image"))
    # a look-back node
    spec = G.read_graph(wired(*base, nodes=[{"kind": "lookback"}]))
    assert len(spec.notes) == 1 and "lookback" in spec.notes[0]
    assert spec.wires == tuple(G.Wire(*p) for p in base)
    # wires to and from a look-back
    spec = G.read_graph(wired(*base, ("lookback", "output.2.image"),
                              ("scene", "lookback.scene")))
    assert len(spec.notes) == 2 and all("lookback" in n for n in spec.notes)
    assert spec.wires == tuple(G.Wire(*p) for p in base)
    # holds and into are wires in a live frame
    with pytest.raises(G.GraphError) as err:
        G.read_graph(wired(nodes=[{"kind": "lookback", "holds": "scene+hands"}]))
    assert str(err.value) == G.HOLDS_IS_A_WIRE
    with pytest.raises(G.GraphError) as err:
        G.read_graph(wired(nodes=[{"kind": "hands", "instance": 2, "into": "scene"}]))
    assert str(err.value) == G.INTO_IS_A_WIRE.format(hands="hands.2")
    with pytest.raises(G.GraphError) as err:
        G.read_graph(wired(nodes=[{"kind": "hands", "into": "layer"}]))
    assert str(err.value) == G.INTO_IS_A_WIRE.format(hands="hands")
    # outside a wired frame both are read as they stand
    spec = G.read_graph({"nodes": [{"kind": "hands", "into": "scene"},
                                   {"kind": "history", "holds": "scene+hands"}]})
    assert spec.hands[0].into == "scene" and spec.history.holds == "scene+hands"
    # an after / into placement is dropped with a note, the effect kept, the other wires stand
    for key, where in (("after", "hands"), ("into", "output.1")):
        entry = {"kind": "effect", "file": "palette", key: where}
        section_ = wired(*base, nodes=[entry])
        spec = G.read_graph(section_, effects={"palette"})
        assert len(spec.notes) == 1 and "palette" in spec.notes[0]
        assert spec.wires == tuple(G.Wire(*p) for p in base)
        assert G.EffectAt("palette", 1) in spec.effects
        assert entry not in spec.to_json()["nodes"]
        # the migration reads the placement
        legacy = G.read_graph(section_, effects={"palette"}, placements=True)
        assert legacy.notes == ()
        assert entry in legacy.to_json()["nodes"]
