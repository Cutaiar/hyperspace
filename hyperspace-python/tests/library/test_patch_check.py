"""A patch fragment is checked on read and save and read with its boundary classified."""

import json
import shutil

import pytest
from support.graph_groups import BREATH
from support.meta_rule import _with
from support.patches import ACID_WASH, example

from hyperspace import graph as G
from hyperspace import graphview, patches
from hyperspace.library import PATCHES, Library, LibraryError
from hyperspace.patches import read

WORDS = "band.analyzer.gain is the meta controller's"


def _swap(doc):
    """An edit that makes the fixture the document `doc`."""
    return lambda d: (d.clear(), d.update(doc))


@pytest.mark.parametrize("edit, said, exact", [
    (lambda d: d["nodes"].append({"kind": "output"}),
     "is the meta controller's window; left out", False),
    (lambda d: d["nodes"].append({"kind": "output"}),
     "output is the meta controller's window; left out — a patch's picture leaves by a port",
     True),
    (lambda d: d.update(media={"channels": {"b": ["shared:x.png"]}}),
     "media: channel.b is no member", True),
    (lambda d: d["wires"].append({"from": "delay.1", "to": "output.2.image"}),
     ("wire delay.1 → output.2.image: output.2 is the meta controller's window; left out — a patch's "
      "picture leaves by a port"), True),
    (lambda d: d["wires"].append({"from": "channel.a", "to": "wobble.1.aux"}),
     "wire channel.a → wobble.1.aux crosses the edge: a port says it", True),
    (lambda d: d["wires"].append({"from": "cloud.2", "to": "acid.1.aux"}),
     "wire cloud.2 → acid.1.aux crosses the edge: a port says it", True),
    (lambda d: d["ports"][0].update(type="colour"),
     ("port in: type 'colour' is not one of image, mask, geometry, value, field, stack, "
      "camera"), True),
    (lambda d: d["wires"].append({"from": "acid.1", "to": "zoomblur.1.image"}),
     "wire acid.1 → zoomblur.1.image crosses the edge: a port says it", True),
    (lambda d: d["values"].update({"shape.1.bright": 0.8}),
     "shape.1.bright is the host's: a patch drives a host param, never sets it", True),
    (lambda d: d.update(envs=[3]),
     "env.3 is a sequencer lane's envelope; left out (a patch's envelope spawns as 6 or more)",
     True),
    (lambda d: d.update(schema="hyperspace.preset/7"),
     f"schema 'hyperspace.preset/7' is not {patches.SCHEMA}", True),
    (lambda d: d["nodes"].append({"kind": "copy", "of": "zoomblur"}),
     patches.COPY_GONE_WORDS.format(name="copy"), True),
    # a crossing is a port, an open pin: a wire in the file is refused even where a port says it
    (lambda d: d["wires"].extend([{"from": "scene", "to": "acid.1.image"},
                                  {"from": "delay.1", "to": "output.all.image"}]),
     [("wire scene → acid.1.image crosses the edge: a port says it"),
      ("wire delay.1 → output.all.image: output.all is the meta controller's window; left out — a "
       "patch's picture leaves by a port")], None),
    # a reading is a whole loadable patch's: no node of a patch owns it
    (_swap({"schema": patches.SCHEMA, "name": "x", "nodes": [{"id": "wobble", "kind": "effect"}],
            "values": {"pad.dial.left": 1}}), "pad.dial.left", False),
    # a route, macro or desk row on a meta param is refused, naming the row
    (_swap(_with(routes=[{"source": "lfo:0", "target": "band.analyzer.gain", "op": "push",
                          "value": 0.2}])), WORDS, False),
    (_swap(_with(macros={"macro.3": {"subs": [{"base": "band.analyzer.gain"}]}})), WORDS, False),
    (_swap(_with(macros={"macro.3": {"subs": [
        {"depth": {"source": "lfo:0", "target": "band.analyzer.gain"}}]}})), WORDS, False),
    (_swap(_with(desk=[{"source": "lfo:0", "target": "tempo.bpm", "op": "abs"}])),
     "tempo.bpm is the meta controller's", False),
])
def test_check_refuses_what_a_patch_may_not_hold_in_words(edit, said, exact):
    assert patches.check(example()) == []
    assert patches.check(BREATH) == []
    doc = example()
    edit(doc)
    got = patches.check(doc)
    if exact is None:
        assert got == said
    elif exact:
        assert said in got, got
    else:
        assert any(said in why for why in got), got


@pytest.mark.parametrize("name, words", [
    *[(n, None) for n in ("scene", "shape.1", "pattern.1",
                          "dream.1", "hands.1", "hands.1.layer", "hands.1.guide", "hands.2", "acid.1",
                          "composite.2", "segment.1", "cloud.1", "cloud.2",
                          "channel.a", "channel.z", "camera.1", "camera.2")],
    ("output.all", patches.WINDOW_WORDS), ("output.2", patches.WINDOW_WORDS),
    ("camera", patches.NO_NODE_WORDS),
    ("fx", patches.NOT_HELD_WORDS),
])
def test_every_frame_kind_may_be_held_and_every_meta_kind_is_refused(name, words):
    if words is None:
        assert patches.held_words(name) is None
    else:
        assert patches.held_words(name) == words.format(name=name)
    # the lists stay honest as a kind is added
    assert set(G.FRAME_KINDS) <= set(patches.MAY_HOLD)
    assert not set(patches.FIXTURE_KINDS) & set(patches.MAY_HOLD)
    assert set(patches.ONE_PER_FRAME) <= set(patches.MAY_HOLD)
    assert "dream" not in patches.ONE_PER_FRAME          # (an effect)
    # a group never holds the meta kinds either: one list with graphview
    assert graphview.FIXTURE_KINDS is patches.FIXTURE_KINDS
    spec = G.read_graph({"frame": "wired", "wires": [
        {"from": "channel.a", "to": "warp.1.image"}, {"from": "warp.1", "to": "output.all.image"}]})
    held, said = patches.groupable(spec, None, ["render:channel.a", "render:warp.1",
                                                "render:output.all"])
    assert set(held.render) == {"channel.a", "warp.1"}
    assert said == [patches.WINDOW_WORDS.format(name="output.all")]


@pytest.fixture()
def lib(tmp_path):
    """A scratch library holding one patch (the example)."""
    home = tmp_path / "home"
    (home / PATCHES).mkdir(parents=True)
    shutil.copy(ACID_WASH, home / PATCHES / ACID_WASH.name)
    return Library(home, period=0.0)


def test_save_and_read_refuse_a_bad_patch_as_a_library_error(lib):
    doc = example()
    with pytest.raises(LibraryError, match="a patch needs a name"):
        lib.save_patch({**doc, "name": ""})
    with pytest.raises(LibraryError, match="shape.1.bright is the host's"):
        lib.save_patch({**doc, "values": {"shape.1.bright": 1.0}})
    (lib.home / PATCHES).mkdir(parents=True, exist_ok=True)
    (lib.home / PATCHES / "old.json").write_text(json.dumps(
        {**doc, "name": "old", "schema": f"{patches.KIND}/{patches.VERSION + 1}"}))
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        lib.read_patch("old")
    (lib.home / PATCHES / "bad.json").write_text(json.dumps(
        {**doc, "name": "bad", "nodes": [*doc["nodes"], {"kind": "output"}]}))
    with pytest.raises(LibraryError, match="is the meta controller's window"):
        lib.read_patch("bad")
    with pytest.raises(LibraryError, match="a patch is spawned, not loaded"):
        lib.load(PATCHES, "acid wash")


def test_read_classifies_the_boundary():
    # the example: the lane route and K1's desk row are control rows (verbatim); the two
    # picture ports are its host ports; the modifier's route is the patch's own, inside
    doc = example()
    p = read(doc)
    assert [r["source"] for r in p.control_rows] == ["lane@analyzer:0", "cc:0:48"]
    assert p.control_rows == (doc["routes"][1], doc["desk"][0])
    assert [h["id"] for h in p.host_ports] == ["in", "out"]
    assert p.host_ports == tuple(sorted(doc["ports"], key=lambda x: x["id"]))
    assert p.members.render == ("acid.1", "delay.1", "wobble.1")
    assert p.members.mods == (1,)

    # a route from a patch lane onto a host param, a route from a host lane onto a member,
    # a member macro's base on a host param and a modifier input from a host lane are host
    # ports, derived: not in `ports`
    doc = example()
    doc["lfos"] = [1]
    doc["routes"] += [{"source": "lfo:0", "target": "shape.1.bright", "op": "push"},
                      {"source": "lfo:3", "target": "wobble.1.freq", "op": "push"}]
    doc["macros"] = {"macro.2": {"subs": [{"base": "shape.1.speed", "from": 0, "to": 1}]}}
    doc["modifiers"].append({"id": "mod.2", "kind": "combine", "in": ["mod:1", "env:6"]})
    assert patches.check(doc) == []
    p = read(doc)
    values = [h for h in p.host_ports if h["type"] == G.VALUE]
    assert [(h.get("from"), h.get("to"), h["was"]) for h in values] == [
        ("lfo:0", None, "shape.1.bright"), (None, "wobble.1.freq", "lfo:3"),
        ("macro.2", None, "shape.1.speed"), (None, "mod.2.in2", "env:6")]
    assert [r["source"] for r in p.control_rows] == ["lane@analyzer:0", "cc:0:48"]
