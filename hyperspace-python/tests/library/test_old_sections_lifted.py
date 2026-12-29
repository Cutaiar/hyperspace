"""The migration's reader of an older graph section (`oldsection.read`):
what it refuses in words and what it reads as it stands, so the tool wires
an old file's frame from what the file said."""

from __future__ import annotations

import pytest

from hyperspace import graph as G
from tools.migration import oldsection as O

FILES = {"warp", "acid", "palette", "kaleido"}
RUN = ("frame", "fx.image")


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _wires(*pairs) -> list[dict]:
    return [{"from": a, "to": b} for a, b in pairs]


def _touches(wire, name):
    """`wire` leaves node `name` (or one of its pins) or goes into one of its ports."""
    return (wire.src == name or wire.src.startswith(name + ".")
            or wire.dst.startswith(name + "."))


@pytest.mark.parametrize(("sec", "name"), [
    (section(RUN, ("scene", "delay.2.image"), nodes=[{"kind": "delay"}]), "delay.2"),
    (section(RUN, ("media.a", "resize.1.image")), "resize.1"),
    (section(RUN, ("echo.3", "output.2.image")), "echo.3"),
], ids=["delay.2", "resize.1", "echo.3"])
def test_a_wire_to_an_undeclared_node_is_dropped_with_a_note_naming_it(sec, name):
    refused = [G.Wire(w["from"], w["to"]) for w in sec["wires"]
               if _touches(G.Wire(w["from"], w["to"]), name)]
    spec = O.read(sec)
    # one note for each wire to or from the missing node, naming it and the wire
    assert len(spec.notes) == len(refused), spec.notes
    for w, n in zip(refused, spec.notes, strict=True):
        assert n.startswith(f"wire {w} — ") and name in n.removeprefix(f"wire {w} — "), n
    assert not any(_touches(w, name) for w in spec.wires)
    assert spec.wires == tuple(G.Wire(w["from"], w["to"]) for w in sec["wires"]
                               if G.Wire(w["from"], w["to"]) not in refused)


def test_frame_feeds_only_the_run_and_fx_takes_only_frames_branch():
    for dst in ("delay.1.image", "acid.1.aux", "output.2.image"):
        spec = O.read(section(RUN, ("frame", dst), nodes=[{"kind": "delay"}]))
        assert spec.notes == (f"wire frame → {dst} — {O.FRAME_SOURCE_REFUSAL}",)
        assert G.Wire("frame", dst) not in spec.wires
    assert O.read(section(("frame", "acid.1.image"), ("acid.1", "fx.image"))).notes == ()
    spec = O.read(section(("media.a", "acid.2.image"), ("acid.2", "fx.image")))
    assert spec.notes and G.Wire("acid.2", "fx.image") not in spec.wires
    assert "fx.image" in spec.notes[-1]


def test_a_refused_wire_takes_nothing_and_the_rest_stands():
    cases = [
        (("ghost", "output.1.image"),
         "ghost makes geometry, output.1.image takes a picture"),
        (("history", "scene.geometry"), "history makes a picture, scene.geometry takes geometry"),
        (("cover", "output.1.hands"), "cover makes a mask, output.1.hands takes a picture"),
        (("palette.1", "output.1.picture"),
         "output.1 has no port 'picture' (it takes image, hands, readout)"),
        (("Teapot", "output.1.image"), "no node 'Teapot': a wire leaves"),
        (("teapot.1", "output.1.image"), "no teapot.1 effect in this build"),
        (("palette.1", "teapot.1.image"), "no teapot.1 effect in this build"),
        # `fx` is the pipeline end, not an effect file
        (("palette.1", "fx.image"), "fx.image takes the run from frame; to replace"),
        (("output.1", "output.2.image"), "output.1 is an output: it makes nothing"),
        (("hands.2", "output.1.hands"), "no hands.2 layer in this graph (hands makes"),
        (("ghost", "scene.geometry"), "a hands node's place is its into"),
        (("palette.1", "output.1.readout"), "output.1.readout takes a hands layer's guide"),
        (("palette.1", "palette.1.image"), "palette.1 into itself makes a loop"),
        (("scene", "acid.3.image"), "no acid.3 effect in this build"),
    ]
    for (a, b), why in cases:
        spec = O.read({"nodes": [{"kind": "hands", "into": "scene"}],
                       "wires": _wires((a, b))}, effects=FILES)
        assert len(spec.notes) == 1, (a, b, spec.notes)
        assert spec.notes[0].startswith(f"wire {a} → {b} — {why}"), spec.notes
        assert spec.wires == () and spec.wiring().wires == () and spec.wiring().placed == ()
        assert spec.wiring().nodes()[0].into == "scene"      # the rest stands
    # two wires into one port: each refused, the port keeps its default
    spec = O.read({"wires": _wires(("scene", "output.1.image"),
                                   ("history", "output.1.image"),
                                   ("hands", "output.2.hands"))})
    assert spec.notes == tuple(
        f"wire {s} → output.1.image — output.1.image takes one wire, and 2 go into it "
        "(scene and history): it keeps its default" for s in ("scene", "history"))
    assert spec.wires == (G.Wire("hands", "output.2.hands"),)
    # … a short-key placement counts as one: the wire is refused, the placement stands
    spec = O.read({"nodes": [{"kind": "effect", "file": "palette", "into": "output.1"}],
                   "wires": _wires(("history", "output.1.image"))})
    assert spec.notes[0].startswith("wire history → output.1.image — output.1.image takes one")
    assert spec.wiring().placed == (O.PlacedAt("palette", 1, into="output.1"),)
    # an effect a short key places is not wired elsewhere
    spec = O.read({"nodes": [{"kind": "effect", "file": "palette", "after": "hands"}],
                   "wires": _wires(("palette.1", "output.2.hands"))})
    assert spec.notes == (("wire palette.1 → output.2.hands — palette.1 sits after 'hands' already "
                           "(its node says so): one place"),)
    # the history paints into what reads it: there is no picture to lay as hands
    assert O.read({"wires": _wires(("history", "output.1.hands"))}).notes[0].endswith(
        "wire it into the output's image, or an effect after it over")


def test_the_reader_reads_into_holds_and_a_placement_as_they_stand():
    spec = O.read({"nodes": [{"kind": "hands", "into": "scene"},
                             {"kind": "history", "holds": "scene+hands"}]})
    assert spec.hands[0].into == "scene" and spec.history.holds == "scene+hands"
    # and, with `placements`, a wired frame's placement
    base = (("shape.1", "scene.geometry"), ("scene", "output.all.image"))
    for key, where in (("after", "hands"), ("into", "output.1")):
        entry = {"kind": "effect", "file": "palette", key: where}
        old_frame = O.read({"frame": "wired", "nodes": [entry], "wires": _wires(*base)},
                        effects={"palette"}, placements=True)
        assert old_frame.notes == ()
        assert entry in old_frame.to_json()["nodes"]


def test_an_old_files_value_of_an_effect_instance_no_section_holds_is_dropped():
    from lifted import lifted

    doc = lifted({"schema": "hyperspace.preset/2", "name": "Stray", "values": {"acid.3.twist": 1.0},
                  "routes": [], "desk": [], "macros": {}})
    assert "acid.3.twist" not in doc["values"]


def test_the_channels_are_wire_sources_and_nothing_wires_into_one():
    """`media.a` … `media.h` leave a wire into any picture port; nothing
    goes into one, and there is no ninth."""
    ok = [G.Wire("media.c", "output.1.image"), G.Wire("media.a", "acid.1.image"),
          G.Wire("media.h", "history.image"), G.Wire("media.b", "output.2.hands")]
    for w in ok:
        assert O.wire_error(w) is None, w
    assert "no node" in O.wire_error(G.Wire("media.i", "output.1.image"))
    assert "nothing is wired into it" in O.wire_error(G.Wire("scene", "media.a.image"))
    assert O.wire_node_kind("media.d") == "media"
    spec = O.read({"wires": [{"from": "media.c", "to": "output.2.image"}]})
    assert spec.notes == () and spec.wiring().wires == (G.Wire("media.c", "output.2.image"),)


def test_a_mask_or_geometry_on_an_aux_is_refused_as_a_note():
    """`aux` takes a picture: a mask (the cover) or geometry wired into it
    is a note, and the graph is the default one; a picture from a channel,
    the scene or the history is a wire."""
    for src, words in (("cover", "a mask"), ("ghost", "geometry")):
        spec = O.read({"wires": [{"from": src, "to": "blend.1.aux"}]})
        assert len(spec.notes) == 1 and words in spec.notes[0], spec.notes
        assert spec.wiring() == O.OldWiring()
    for src in ("media.a", "scene", "history"):
        assert O.wire_error(G.Wire(src, "blend.1.aux")) is None, src
    assert "no port" in O.wire_error(G.Wire("scene", "blend.1.extra"))


def test_an_unwired_section_keys_nothing():
    old = O.read({"nodes": [], "keys": ["scene"]})
    assert old.keys == () and old.notes


DELAY = {"kind": "delay"}


@pytest.mark.parametrize("sec, effects, loop, found, stands, notes, placed", [
    (section(("acid.2", "palette.1.image"), ("palette.1", "acid.2.image"),
             ("hands", "output.1.hands"),
             nodes=[{"kind": "effect", "file": "acid", "instance": 2}]),
     FILES, [("acid.2", "palette.1.image"), ("palette.1", "acid.2.image")], 2,
     [("hands", "output.1.hands")],
     ("wire acid.2 → palette.1.image — that makes a loop (palette.1 → acid.2 → palette.1)",
      "wire palette.1 → acid.2.image — that makes a loop (acid.2 → palette.1 → acid.2)"), ()),
    (section(("acid.2", "tripcolour.2.image"), ("tripcolour.2", "acid.2.aux")),
     None, [("acid.2", "tripcolour.2.image"), ("tripcolour.2", "acid.2.aux")], 2, [], None, ()),
    ({"wires": _wires(("history", "acid.1.image"), ("acid.1", "history.image"))},
     None, [("history", "acid.1.image"), ("acid.1", "history.image")], 2, [], None, ()),
    # a short-key placement takes part in the loop
    ({"nodes": [{"kind": "effect", "file": "palette", "after": "acid.1"}],
      "wires": _wires(("palette.1", "acid.1.image"))},
     None, [("palette.1", "acid.1.image")], 0, [],
     ("wire palette.1 → acid.1.image — that makes a loop (acid.1 → palette.1 → acid.1)",),
     (O.PlacedAt("palette", 1, after="acid.1"),)),
    (section(RUN, ("delay.1", "delay.1.image"), nodes=[DELAY]), None, [("delay.1", "delay.1.image")], 0,
     [RUN], None, ()),
], ids=["two-nodes", "through-aux", "through-the-history", "through-a-placement",
        "delay-into-itself"])
def test_a_wire_closing_a_loop_is_refused_and_the_rest_stand(
        sec, effects, loop, found, stands, notes, placed):
    spec = O.read(sec, effects=effects)
    assert len(spec.notes) == len(loop), spec.notes
    assert all("makes a loop" in n for n in spec.notes), spec.notes
    for src, dst in loop:
        assert any(f"wire {src} → {dst}" in n for n in spec.notes), spec.notes
    if notes is not None:
        assert spec.notes == notes
    assert spec.wires == tuple(G.Wire(*p) for p in stands)
    assert spec.wiring().placed == placed
    assert len(O.wire_loops([G.Wire(*p) for p in loop])) == found
    assert O.wire_loops([G.Wire("scene", "acid.1.image")]) == {}


def test_a_loop_through_a_delay_is_legal():
    spec = O.read(section(RUN, ("scene", "delay.1.image"), ("delay.1", "shape.faces"),
                          nodes=[DELAY]))
    assert spec.notes == ()
    pairs = [("delay.1", "zoomblur.2.image"), ("zoomblur.2", "composite.1.under"),
             ("scene", "composite.1.over"), ("composite.1", "delay.1.image"),
             ("composite.1", "output.1.image")]
    spec = O.read(section(*pairs, nodes=[
        {"kind": "composite"}, {"kind": "effect", "file": "zoomblur", "instance": 2}, DELAY]))
    assert spec.notes == ()
    assert O.wire_loops(list(spec.wires)) == {}


def test_reach_runs_back_from_the_outputs_and_a_delay_only_once_read():
    d = [{"kind": "delay"}]
    spec = O.read(section(RUN, ("scene", "delay.1.image"), nodes=d))
    assert "delay.1" not in O.reaches(spec)
    assert G.Wire("scene", "delay.1.image") not in spec.wiring().wires
    spec = O.read(section(RUN, ("scene", "delay.1.image"), ("delay.1", "output.2.image"),
                          nodes=d))
    assert {"delay.1", "scene"} <= O.reaches(spec)
    assert {G.Wire("scene", "delay.1.image"), G.Wire("delay.1", "output.2.image")} <= set(
        spec.wiring().wires)
    # a branch to the faces reaches
    spec = O.read(section(("media.a", "acid.2.image"), ("acid.2", "tripcolour.2.image"),
                          ("tripcolour.2", "shape.faces")))
    assert not spec.notes
    assert O.reaches(spec) >= {"media.a", "acid.2", "tripcolour.2"}


def test_the_reader_reads_a_delay_a_resize_an_echo_and_the_old_dream_entry():
    # delay, resize, and the old words the migration's reader reads: an
    # echo, and the dream effect's old entry
    spec = O.read(section(
        RUN, ("scene", "delay.1.image"), ("delay.1", "shape.faces"), ("media.a", "resize.1.image"),
        ("resize.1", "output.2.image"), ("echo.3", "output.3.image"), ("dream.1", "acid.2.aux"),
        nodes=[{"kind": "delay"}, {"kind": "delay", "instance": 2}, {"kind": "resize"},
               {"kind": "echo", "index": 3}, {"kind": "dream"},
               {"kind": "effect", "file": "acid", "instance": 2}]))
    assert spec.notes == ()
    assert O.read(spec.to_json()) == spec
    assert spec.delays == (G.DelayAt(1), G.DelayAt(2))
    assert spec.resizes == (G.ResizeAt(1),)
    assert spec.echoes == (O.EchoAt(3),)
    # (an old `{"kind": "dream"}` reads as the dream effect's entry)
    assert O.PlacedAt("dream", 1) in spec.effects
    assert {"kind": "effect", "file": "dream"} in spec.to_json()["nodes"]
    assert G.DelayAt(2).to_json() == {"kind": "delay", "instance": 2}
    assert O.EchoAt(3).to_json() == {"kind": "echo", "index": 3}
    assert O.old_dream({"kind": "dream"}) == {"kind": "effect", "file": "dream"}
    assert O.old_dream({"kind": "dream", "instance": 2}) == {
        "kind": "effect", "file": "dream", "instance": 2}

    # an unplaced effect is written as {kind, file}, instance 1 or not
    for entry in ({"kind": "effect", "file": "acid"},
                  {"kind": "effect", "file": "acid", "instance": 1}):
        unplaced = {"nodes": [entry], "wires": [{"from": "frame", "to": "fx.image"}]}
        spec = O.read(unplaced, effects={"acid"})
        assert spec.notes == () and spec.effects == (O.PlacedAt("acid", 1),)
        out = spec.to_json()
        assert out["nodes"] == [{"kind": "effect", "file": "acid"}]
        assert O.read(out, effects={"acid"}) == spec
        assert "acid.1" not in O.reaches(spec) and spec.effect_counts() == {}
    placed = {"nodes": [{"kind": "effect", "file": "palette", "after": "hands"}]}
    assert O.read(placed).to_json() == placed


def test_an_old_cloud_wire_is_the_meta_controllers_and_a_bus_cable_is_not():
    assert O.is_old_cloud_wire(G.Wire("cloud", "scene.geometry"))
    assert not O.is_old_cloud_wire(G.Wire("output.all.image", "output.1.image"))
