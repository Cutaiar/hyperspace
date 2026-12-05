"""Look-back and dream words of an old frame: refused live, migrated by the ladder."""

from __future__ import annotations

import pytest

from hyperspace import graph as G
from tools.migration import graphmigrate as M
from tools.migration import oldsection as O


@pytest.mark.parametrize("entry", [
    {"kind": "lookback", "instance": 2}, {"kind": "echo", "index": 2}, {"kind": "dream"},
    {"kind": "history", "holds": "scene"}])
def test_a_live_frame_refuses_an_old_entry_kind_in_words(entry):
    """A look-back, a ring's echo, the dream node and the history are no
    entry kinds of a wired frame: the section is refused, the kind named,
    nothing converted."""
    with pytest.raises(G.GraphError, match=f"unknown node kind '{entry['kind']}'"):
        G.read_graph({"frame": "wired", "nodes": [entry]})


def test_a_live_frame_refuses_a_wire_on_a_look_back_as_no_node():
    """A wire naming the look-back, its capture or an echo names no node
    of a wired frame: each is dropped with a note, the rest standing."""
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                   {"from": "scene", "to": "lookback.capture"},
                                   {"from": "lookback", "to": "output.all.image"},
                                   {"from": "echo.2", "to": "output.2.image"},
                                   {"from": "lookback.echo.1", "to": "output.3.image"}]})
    assert [n.partition(" — ")[2].partition(":")[0] for n in spec.notes] == [
        "no input 'lookback.capture'", "no node 'lookback'", "no node 'echo.2'",
        "no node 'lookback.echo.1'"]
    assert spec.wires == (G.Wire("shape.1", "scene.geometry"),)


def _pairs(section):
    return [(w["from"], w["to"]) for w in section["wires"]]


@pytest.mark.parametrize(("values", "dream"), [
    ({"dream.on": True, "dream.mix": 0.5}, True),
    ({"dream.on": True, "dream.mix": 0.0}, False),
    ({"dream.on": False, "dream.mix": 0.5}, None),
])
def test_an_old_dream_loadable_migrates_to_the_drawn_chain(values, dream):
    """An old file's look-back: on with a dream mix, `scene → lookback →
    dream → composite (add, under the scene) → All outputs`, the cover and
    the occluder its own wires, `dream.on` on; on with no mix, the same
    without the dream and `dream.on` off; off, no look-back at all — the
    scene straight into All outputs, as it drew. The ladder's
    last step makes that look-back public parts — its picture, the last
    Cut's, where the look-back's went — and that graph reads clean."""
    out, notes = M.seven({"schema": "hyperspace.preset/2", "values": dict(values)}, {})
    assert notes == [] and out["schema"] == M.WIRED_SCHEMA
    got = _pairs(out["graph"])
    done, lb_notes = M.lookbacks(out)
    spec = O.read(M.dreams(done)[0]["graph"])
    assert spec.notes == () and G.read_graph(spec.to_json()).to_json() == spec.to_json()
    if dream is None:
        assert done is out and lb_notes == []
        assert ("scene", "output.all.image") in got
        assert not any("lookback" in a or "lookback" in b for a, b in got)
        assert out["values"]["dream.on"] is False
        return
    head = [("scene", "lookback.occluder"), ("scene", "composite.1.under")]
    head += ([("lookback", "dream.image"), ("dream", "composite.1.over")] if dream
             else [("lookback", "composite.1.over")])
    i = got.index(head[0])
    assert got[i:i + len(head)] == head
    assert {("composite.1", "output.all.image"), ("scene", "lookback.image"),
            ("scene.cover", "lookback.cover")} <= set(got)
    assert {"kind": "composite", "blend": "add"} in out["graph"]["nodes"]
    assert ({"kind": "dream"} in out["graph"]["nodes"]) is dream
    assert out["values"]["dream.on"] is dream
    assert out["values"]["dream.mix"] == values["dream.mix"]          # its meaning kept
    # (the parts, the scene recorded and cut by itself and its cover)
    parts = _pairs(done["graph"])
    assert not any("lookback" in a or "lookback" in b for a, b in parts)
    assert {("scene", "fade.1.image"), ("delay.1", "trail.1.stack"), ("trail.1", "cut.1.image"),
            ("scene", "matte.1.image"), ("scene.cover", "cut.2.mask"),
            ("scene", "composite.1.under"), ("composite.1", "output.all.image")} <= set(parts)
    assert (("cut.2", "dream.image") in parts and ("dream", "composite.1.over") in parts) is dream
    assert (("cut.2", "composite.1.over") in parts) is not dream
    assert done["values"]["dream.on"] is dream and done["values"]["dream.mix"] == values[
        "dream.mix"]
    assert len(lb_notes) == 1 and lb_notes[0].startswith("lookback is public parts now")


def _route(target):
    return {"source": "apc40.pad.1", "target": target, "mode": "toggle"}


def test_a_driven_dream_on_at_rest_off_draws_the_chain_and_says_so():
    """Final review: a file with `dream.on` off at rest but a route on it (a
    pad toggling the tracers live) drew its look-back whenever the pad was
    on, so the chain is drawn — and with `dream.mix` driven too, the dream
    — `dream.on` keeping its rest value (the pad switches the dream), and
    the load says what changed. The routes survive."""
    doc = {"schema": "hyperspace.preset/2",
           "values": {"dream.on": False, "dream.mix": 0.0},
           "routes": [_route("dream.on"), _route("dream.mix")]}
    out, notes = M.seven(doc, {})
    got = _pairs(out["graph"])
    assert ("scene", "lookback.image") in got
    assert ("lookback", "dream.image") in got and ("dream", "composite.1.over") in got
    assert ("composite.1", "output.all.image") in got
    assert out["values"]["dream.on"] is False
    assert [r["target"] for r in out["routes"]] == ["dream.on", "dream.mix"]
    assert M.LIVE_LOOK_NOTES["dream.on"] in notes
    assert M.LIVE_LOOK_NOTES["dream.mix"] in notes
    # (the look-back public parts, last; the routes untouched)
    done, _ = M.lookbacks(out)
    assert ("cut.2", "dream.image") in _pairs(done["graph"])
    assert [r["target"] for r in done["routes"]] == ["dream.on", "dream.mix"]
    assert O.read(M.dreams(done)[0]["graph"]).notes == ()


def test_a_driven_dream_on_with_no_mix_draws_the_trail_alone():
    out, notes = M.seven({"schema": "hyperspace.preset/6",
                          "values": {"dream.on": False, "dream.mix": 0.0},
                          "desk": [{"source": "apc40.pad.2", "target": "dream.on"}]}, {})
    got = _pairs(out["graph"])
    assert ("lookback", "composite.1.over") in got
    assert not any(n.get("kind") == "dream" for n in out["graph"]["nodes"])
    assert notes == [M.LIVE_LOOK_NOTES["dream.on"]]


def test_a_driven_dream_mix_at_zero_draws_the_dream():
    """`dream.on` on at rest, `dream.mix` 0 but pushed by a macro: the dream
    is drawn (it was, once pushed), `dream.on` on."""
    doc = {"schema": "hyperspace.preset/3", "values": {"dream.on": True, "dream.mix": 0.0},
           "macros": {"1": {"subs": [{"base": "dream.mix"}]}}}
    out, notes = M.seven(doc, {})
    got = _pairs(out["graph"])
    assert ("lookback", "dream.image") in got and ("dream", "composite.1.over") in got
    assert out["values"]["dream.on"] is True
    assert notes == [M.LIVE_LOOK_NOTES["dream.mix"]]


def test_the_old_echo_and_dream_readers_fold_into_the_two_nodes():
    """An old section's `echo.3 →` reads the look-back's pin `lookback.echo.3`
    (the look-back off: drawn only to record for it); its `dream →` reads
    the dream node, fed the look-back, `dream.on` on so it dreams. The
    ladder's last step makes the pin a Read of the delay at 2,
    nearest, and the dream is fed the trail."""
    out, _ = M.seven({"schema": "hyperspace.preset/5", "values": {"dream.on": False},
                      "graph": {"nodes": [{"kind": "echo", "index": 3}, {"kind": "dream"}],
                                "wires": [{"from": "frame", "to": "fx.image"},
                                          {"from": "echo.3", "to": "shape.1.faces"},
                                          {"from": "dream", "to": "output.2.image"}]}}, {})
    got = _pairs(out["graph"])
    assert ("lookback.echo.3", "shape.1.faces") in got and ("scene", "lookback.image") in got
    assert ("lookback", "dream.image") in got and ("dream", "output.2.image") in got
    assert ("scene", "output.all.image") in got                     # the look-back was off
    assert not any(n.get("kind") == "echo" for n in out["graph"]["nodes"])
    assert out["values"]["dream.on"] is True
    done, _ = M.lookbacks(out)
    parts = _pairs(done["graph"])
    assert ("delay.1", "read.1.stack") in parts and ("read.1", "shape.1.faces") in parts
    assert ("trail.1", "dream.image") in parts and ("dream", "output.2.image") in parts
    assert ("scene", "output.all.image") in parts
    assert (done["values"]["read.1.at"], done["values"]["read.1.between"]) == (2.0, 1)
    assert O.read(M.dreams(done)[0]["graph"]).notes == ()
