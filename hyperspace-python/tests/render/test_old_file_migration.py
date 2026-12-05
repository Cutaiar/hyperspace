"""An old file's look-back and dream open as the same look in public parts.

A saved dream (`{"kind": "dream"}`) opens as Resize (keyed: brightness is
coverage) → Dream → Hue turn / Palette / Curve, each only where its old value
is off neutral → Fade (mix × (1 − darken)) → Composite over the input
(`graphmigrate.dreams`, the ladder's last step; `fragments.forward` for a
fragment). A saved look-back (`lookback`, `lookback.<n>`), its echo pins and
its knobs (`dream.*`, `dream.<n>.*`) open as Curve → Fade (keyed) → Resize →
Delay ═► Trail → Cut parts (`GM.lookbacks`). Rows retarget with
their ranges, the old per-frame units are read as seconds, and the migrated
parts draw as the old pass did."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest
from support.dream_effect import Fake
from support.media_channels import EIGHT

from hyperspace import graph as G
from hyperspace import patches
from hyperspace.fx import FxState
from hyperspace.media.channels import MediaState
from hyperspace.media.frame import MediaFrame
from hyperspace.outputs import Switches, View
from tools.migration import fragments
from tools.migration import graphmigrate as GM

# a fragment from before `/4`: the one the tool lifts, its retired words with it
OLD_FRAGMENT = "hyperspace.patch/3"

W, H = 512, 320
DT = 1 / 60
N = 7                       # pictures drawn; the trail at the last holds N − 1


def doc(values=None, wires=None, nodes=None, **rest):
    return {"schema": GM.TWELVE_SCHEMA, "name": "t",
            "graph": {"frame": "wired",
                      "nodes": nodes if nodes is not None else [{"kind": "dream"}],
                      "wires": wires if wires is not None else [
                          {"from": "scene", "to": "dream.image"},
                          {"from": "dream", "to": "output.all.image"}]},
            "values": {"dream.on": True, **(values or {})}, **rest}


def migrated(d):
    out, notes = GM.dreams(d)
    return out, notes, out["graph"]


def node_files(g):
    return [e.get("file") or e.get("kind") for e in g["nodes"]]


def into(g, port):
    return [w["from"] for w in g["wires"] if w["to"] == port]


def _doc(wires, values=None, nodes=(), **rest):
    return {"schema": "hyperspace.loadable/14", "name": "t",
            "graph": {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"}, *nodes],
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "pattern", "to": "shape.faces"}, *wires]},
            "values": dict(values or {}), **rest}


TRAIL = [{"from": "scene", "to": "lookback.image"}, {"from": "scene", "to": "lookback.occluder"},
         {"from": "scene.cover", "to": "lookback.cover"},
         {"from": "scene", "to": "composite.under"}, {"from": "lookback", "to": "composite.over"},
         {"from": "composite", "to": "output.all.image"}]
COMP = [{"kind": "composite", "blend": "add"}]


def _wires(doc):
    return [(w["from"], w["to"]) for w in doc["graph"]["wires"]]


def _reads(doc):
    spec = G.read_graph(doc["graph"], effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    return spec


ROWS = [{"source": "lane:0", "target": "dream.echo_mix", "op": "push", "value": 0.3},
        {"source": "lane:1", "target": "dream.darken", "op": "push", "value": 0.4},
        {"source": "lane:2", "target": "dream.darken", "op": "set", "value": 0.2},
        {"source": "lane:3", "target": "dream.echoes", "op": "push", "value": 0.5},
        {"source": "lane:4", "target": "dream.gap", "op": "push", "value": 0.5},
        {"source": "lane:5", "target": "dream.occlude", "op": "push", "value": 0.6},
        {"source": "lane:6", "target": "dream.contrast", "op": "push", "value": 0.2},
        {"source": "lane:7", "target": "dream.mix", "op": "push", "value": 0.2}]


def test_a_default_dream_is_resize_dream_fade_composite_over_its_input():
    """The darken (its default 0.1) and the mix each a Fade of their own: a
    desk row on either moves one level."""
    out, notes, g = migrated(doc())
    assert sorted(node_files(g)) == ["composite", "dream", "fade", "fade", "resize"]
    assert {"kind": "dream"} not in g["nodes"]
    assert into(g, "resize.image") == ["scene"]
    assert into(g, "dream.image") == ["resize"]
    assert into(g, "fade.image") == ["dream"]
    assert into(g, "fade.2.image") == ["fade"]
    assert into(g, "composite.over") == ["fade.2"]
    assert into(g, "composite.under") == ["scene"]
    assert into(g, "output.all.image") == ["composite"]
    assert g["keys"] == ["resize"]                    # brightness is coverage, as the mask
    v = out["values"]
    assert v["fx.dream.on"] is True and v["fx.dream.mix"] == 1.0 and v["fx.dream.blend"] == 0
    assert v["fx.dream.k"] == 0.05                    # the old default, written
    assert v["fx.dream.layer"] == 1 and v["fx.dream.steps"] == 2
    assert v["fx.fade.level"] == pytest.approx(0.9)            # 1 − darken
    assert v["fx.fade.2.level"] == pytest.approx(0.7)          # mix
    assert v["resize.size"] == 5                      # res 256 short → 512 long (16 : 10)
    assert v["key.resize.measure"] == 0 and v["key.resize.ramp"] == 1
    assert v["key.resize.soft"] == pytest.approx(0.25)          # 4 × brightness, as the mask
    comp = next(e for e in g["nodes"] if e["kind"] == "composite")
    assert comp.get("blend", "over") == "over"
    assert not any(k.startswith("dream.") for k in v)
    assert any("public parts" in n for n in notes)
    G.read_graph(g, effects={"dream", "fade", "hueturn", "palette", "curve"})


def test_a_dream_off_and_undriven_drew_nothing_left_out_said():
    out, notes, g = migrated(doc({"dream.on": False}))
    assert node_files(g) == []
    assert into(g, "output.all.image") == ["scene"]
    assert any("was off" in n for n in notes)
    assert not any(k.startswith(("dream.", "fx.dream.")) for k in out["values"])


def test_a_dream_off_but_driven_keeps_its_parts_off():
    d = doc({"dream.on": False}, routes=[{"source": "key:d", "target": "dream.on",
                                         "op": "toggle"}])
    out, _, g = migrated(d)
    assert "dream" in node_files(g) and out["values"]["fx.dream.on"] is False
    assert out["routes"][0]["target"] == "fx.dream.on"


def test_a_file_with_no_dream_is_untouched_but_loses_old_ids_quietly():
    d = {"schema": GM.TWELVE_SCHEMA, "name": "t",
         "graph": {"frame": "wired", "nodes": [], "wires": []},
         "values": {"dream.layer": 3, "dream.darken": 0.1, "fx.acid.on": True}}
    out, notes = GM.dreams(d)
    assert out["values"] == {"fx.acid.on": True} and notes == []
    plain = {**d, "values": {"fx.acid.on": True}}
    assert GM.dreams(plain)[0] is plain


def test_a_fragment_holding_a_dream_is_its_parts():
    frag = {"schema": OLD_FRAGMENT, "name": "f",
            "nodes": [{"kind": "dream"}],
            "wires": [],
            "ports": [{"id": "in", "type": "image", "to": "dream.image", "was": "scene"},
                      {"id": "out", "type": "image", "from": "dream",
                       "was": "output.all.image"}],
            "values": {"dream.on": True, "dream.mix": 0.5}}
    out = fragments.forward(frag)
    assert {"kind": "dream"} not in out["nodes"]
    ins = [p for p in out["ports"] if "to" in p]
    assert {p["to"] for p in ins} == {"resize.image", "composite.under"}
    assert len({p["id"] for p in out["ports"]}) == len(out["ports"])     # ids unique
    assert {p.get("was") for p in ins} == {"scene"}
    assert [p["from"] for p in out["ports"] if "from" in p] == ["composite"]
    assert not any(k.startswith("dream.") for k in out["values"])


def test_a_fragment_retires_its_look_back_and_its_ports():
    doc = {"schema": OLD_FRAGMENT, "name": "f",
           "nodes": [{"kind": "composite", "blend": "add"}],
           "wires": [{"from": "lookback", "to": "composite.over"}],
           "ports": [{"name": "in", "to": "lookback.image"},
                     {"name": "out", "from": "composite"}],
           "values": {"dream.echoes": 4}}
    got = fragments.forward(doc)
    assert {"from": "trail", "to": "composite.over"} in got["wires"]
    assert {"name": "in", "to": "fade.image"} in got["ports"]
    assert got["values"]["delay.depth"] == 4 and got["keys"] == ["fade"]


def test_a_fragment_with_no_dream_drops_a_desk_row_onto_the_hosts_dream():
    """A row whose source is not the fragment's
    own (a desk knob) onto the host's dream is nothing of the patch's —
    `patches.check` refused the whole file. It goes; its copy onto the part
    stays, and a row from the fragment's own LFO keeps both (above)."""
    doc = {"schema": OLD_FRAGMENT, "name": "f",
           "nodes": [{"kind": "composite", "blend": "add"}],
           "wires": [{"from": "lookback", "to": "composite.over"}],
           "ports": [{"id": "in", "type": "image", "to": "lookback.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "composite",
                      "was": "output.all.image"}],
           "desk": [{"source": "cc:0:48", "target": "dream.contrast", "op": "abs"}],
           "values": {"dream.echoes": 4, "dream.contrast": 1.0}}
    got = fragments.forward(doc)
    assert [r["target"] for r in got["desk"]] == ["fx.curve.shape"], got["desk"]
    assert patches.check(got) == []


def test_a_fragment_with_no_dream_keeps_its_rows_onto_the_hosts_dream():
    """Only the dream's values are the host's in
    a fragment with no dream — a row from the fragment's own LFO (voice 1,
    lane `lfo:0`) onto `dream.contrast` may drive the host's, and keeps doing so beside the
    Curve it now drives too. The host's dream has no contrast
    (an effect, `fx.dream.*`), so that copy is left out, said — the row drives the
    Curve alone."""
    doc = {"schema": OLD_FRAGMENT, "name": "f",
           "nodes": [{"kind": "composite", "blend": "add"}],
           "wires": [{"from": "lookback", "to": "composite.over"}],
           "ports": [{"id": "in", "type": "image", "to": "lookback.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "composite",
                      "was": "output.all.image"}],
           "lfos": [1],
           "routes": [{"source": "lfo:0", "target": "dream.contrast", "op": "push",
                       "value": 0.2}],
           "values": {"dream.echoes": 4, "dream.contrast": 1.0}}
    got = fragments.forward(doc)
    targets = sorted(r["target"] for r in got["routes"])
    assert targets == ["fx.curve.shape"], got["routes"]
    assert "dream.contrast" not in got["values"]
    assert patches.check(got) == []


def test_a_fragment_with_no_dream_keeps_none_of_the_dreams_values():
    """A saved look-back fragment holds the dream's shared knobs (darken,
    contrast, res) from its lift; with no dream node in it they are the
    host's, and `patches.check` refuses a fragment setting them — so they go
    with the look-back (its parts hold the converted copies)."""
    doc = {"schema": OLD_FRAGMENT, "name": "f",
           "nodes": [{"kind": "composite", "blend": "add"}],
           "wires": [{"from": "lookback", "to": "composite.over"}],
           "ports": [{"id": "in", "type": "image", "to": "lookback.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "composite",
                      "was": "output.all.image"}],
           "values": {"dream.echoes": 4, "dream.darken": 0.2, "dream.contrast": 1.0,
                      "dream.res": 2}}
    got = fragments.forward(doc)
    assert not [k for k in got["values"] if k.startswith("dream.")], got["values"]
    assert got["values"]["fx.fade.level"] == pytest.approx(0.8)
    assert patches.check(got) == []


def test_a_gap_of_none_is_every_frame_and_contrast_brings_a_curve():
    got, _ = GM.lookbacks(_doc(TRAIL, {"dream.gap": 0.0, "dream.contrast": 2.0}, COMP))
    v = got["values"]
    assert (v["delay.every"], v["delay.frames"]) == (0, 1) and "delay.hz" not in v
    assert ("scene", "curve.image") in _wires(got) and ("curve", "fade.image") in _wires(got)
    assert v["fx.curve.shape"] == pytest.approx(0.5)           # log₄ 2
    _reads(got)


def test_a_look_back_a_group_of_the_file_held_brings_its_parts_into_it():
    """Old files could group the look-back itself (`render:lookback`): its
    parts join that group — a node is in one group at most — and no
    second group is made."""
    doc = {"schema": "hyperspace.loadable/14", "name": "t",
           "graph": {"frame": "wired", "nodes": [{"kind": "effect", "file": "acid"}],
                     "wires": [{"from": "scene", "to": "lookback.image"},
                               {"from": "lookback", "to": "acid.image"},
                               {"from": "acid", "to": "output.all.image"}]},
           "values": {"dream.echoes": 8},
           "groups": [{"id": "group.1", "name": "mine",
                       "nodes": ["render:acid", "render:lookback"], "open": True}]}
    got, _ = GM.lookbacks(doc)
    assert got["groups"] == [{"id": "group.1", "name": "mine", "open": True, "nodes": [
        "render:acid", "render:delay", "render:fade", "render:resize", "render:trail"]}]


def test_a_look_back_into_a_look_back_takes_the_first_ones_parts():
    doc = {"schema": "hyperspace.loadable/14", "name": "t",
           "graph": {"frame": "wired",
                     "wires": [{"from": "scene", "to": "lookback.image"},
                               {"from": "lookback", "to": "lookback.2.image"},
                               {"from": "lookback.2", "to": "output.all.image"},
                               {"from": "shape", "to": "scene.geometry"},
                               {"from": "pattern", "to": "shape.faces"}]},
           "values": {}}
    got, _ = GM.lookbacks(doc)
    wires = got["graph"]["wires"]
    assert not [w for w in wires if "lookback" in w["from"] or "lookback" in w["to"]], wires
    assert {"from": "trail", "to": "fade.2.image"} in wires
    spec = G.read_graph(got["graph"], effects={"fade", "trail"})
    assert not spec.notes, spec.notes


def test_a_look_back_lands_in_one_new_group_of_its_parts():
    """The parts a look-back becomes are one new group, numbered past every
    group the file named; the Reads of its echo pins are the patch's, not
    the group's."""
    doc = {"schema": "hyperspace.loadable/14", "name": "t",
           "graph": {"frame": "wired", "nodes": [{"kind": "effect", "file": "acid"}],
                     "wires": [{"from": "scene", "to": "lookback.image"},
                               {"from": "scene", "to": "lookback.occluder"},
                               {"from": "lookback", "to": "acid.image"},
                               {"from": "lookback.echo.2", "to": "shape.faces"},
                               {"from": "acid", "to": "output.all.image"}]},
           "values": {"dream.echoes": 8},
           "groups": [{"id": "group.4", "name": "mine", "nodes": ["render:acid"], "open": True}]}
    got, _ = GM.lookbacks(doc)
    assert got["groups"][0] == doc["groups"][0]
    g = got["groups"][1]
    assert g["id"] == "group.5"
    assert g["nodes"] == ["render:fade", "render:resize", "render:delay", "render:trail",
                          "render:matte", "render:cut"]   # (no faces: no cover cut)
    assert doc["groups"] == [{"id": "group.4", "name": "mine", "nodes": ["render:acid"],
                              "open": True}]        # (pure)


def test_a_macro_on_darken_is_copied_and_turned_over():
    macros = {"m1": {"subs": [{"base": "dream.darken", "from": 0.0, "to": 0.5},
                              {"base": "dream.echo_mix"}]}}
    got, _ = GM.lookbacks(_doc(TRAIL, {}, COMP, macros=macros))
    subs = got["macros"]["m1"]["subs"]
    assert {"base": "dream.darken", "from": 0.0, "to": 0.5} in subs
    assert {"base": "fx.fade.level", "from": 1.0, "to": 0.5} in subs
    assert {"base": "fx.trail.level"} in subs


@pytest.mark.parametrize("bad", [{"routes": [{"source": "cc:0:1", "target": [], "op": "abs"}]},
                                 {"lfos": 1}], ids=["list-target", "lfos-a-number"])
def test_a_malformed_fragment_migrates_and_is_refused_by_check(bad):
    """The filter of rows onto the host's dream
    reads the file before `check` does — a malformed one must pass through
    to be refused in words (a LibraryError), never raise and stop the list."""
    doc = {"schema": OLD_FRAGMENT, "name": "f",
           "nodes": [{"kind": "composite", "blend": "add"}],
           "wires": [{"from": "lookback", "to": "composite.over"}],
           "ports": [{"id": "in", "type": "image", "to": "lookback.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "composite",
                      "was": "output.all.image"}],
           "values": {"dream.echoes": 4}, **bad}
    got = fragments.forward(doc)
    assert patches.check(got) != []


def _migrated_dream(ctx, *, on=True, routes=(), source=None, value=0.125, frames=3):
    """An old dream (`{"kind": "dream"}`) on a dim Colour, opened as its chain
    (`graphmigrate.dreams`) and drawn: the output's centre, and the Colour's own."""
    from support.graph_faces import _faces, _fbo, _px

    from hyperspace.render import Renderer
    from hyperspace.view import KeyState, ResizeState

    old = {"schema": GM.TWELVE_SCHEMA, "name": "t",
           "graph": {"frame": "wired", "nodes": [{"kind": "effect", "file": "colour"},
                                                 {"kind": "dream"}],
                     "wires": [{"from": "colour", "to": "dream.image"},
                               {"from": "dream", "to": "output.1.image"},
                               {"from": "colour", "to": "output.2.image"}]},
           "values": {"dream.on": on}, "routes": list(routes)}
    migrated_doc, _ = GM.dreams(old)
    r = Renderer(ctx)
    r.ghost.state.on = False
    spec = G.read_graph(migrated_doc["graph"], effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.dream_source = source
    count: dict = {}
    for e in migrated_doc["graph"]["nodes"]:
        if e.get("kind") == "effect":
            count[e["file"]] = max(count.get(e["file"], 1), e.get("instance", 1))
    r.fx.state.set_instances(count)
    s = _faces()
    keys: dict = {}
    for k, v in migrated_doc["values"].items():
        if k.startswith("fx."):
            name, _, key = k[3:].rpartition(".")
            r.fx.state.values[name][key] = v
        elif k.startswith("key."):
            node, _, key = k[4:].rpartition(".")
            keys.setdefault(node, {})[key] = v
        elif k.startswith("resize"):
            node, _, key = k.rpartition(".")
            st = s.resize.setdefault(node, ResizeState())
            setattr(st, key, v)
    for node, kw in keys.items():
        s.keys[node] = KeyState(**kw)
    r.fx.state.values["colour"].update({"on": True, "hue": 0.0, "saturation": 0.0,
                                       "value": value})
    for i in range(frames):
        vs = [View(Switches(), (32, 24), target=_fbo(ctx, 32, 24)) for _ in range(2)]
        r.draw_outputs(s, 32, 24, 1.0, vs, t_now=1.0 + i / 60)
    return [_px(v.target)[12, 16] for v in vs]


@pytest.mark.slow
@pytest.mark.parametrize("kw, lit", [
    ({"value": 0.125}, False),
    ({"value": 0.6}, False),
    ({"on": False, "routes": [{"source": "key:d", "target": "dream.on", "op": "toggle"}]},
     False),
    ({"value": 0.6, "source": Fake(lambda px: np.full_like(px, 255))}, True),
], ids=["no-worker-dim", "no-worker-bright", "switched-off-by-its-row", "white-answer"])
def test_a_migrated_dream_draws_as_before(ctx, kw, lit):
    """With no dream result, or switched off, the chain is its input (the keyed
    copy laid over its own source by its alpha, premultiplied, is the source
    again); with a white answer it is laid over where it is lit."""
    out, src = _migrated_dream(ctx, **kw)
    if lit:
        assert out[0] > src[0] + 40                # the dream (white) at its mix, over
    else:
        assert np.abs(out[:3] - src[:3]).max() <= 2, (out, src)


def test_a_negative_hue_turns_the_other_way_round_the_wheel():
    out, _, _ = migrated(doc({"dream.hue": -90.0}))
    assert out["values"]["fx.hueturn.turn"] == 270.0


def test_a_patch_with_no_look_back_keeps_all_but_its_retired_knobs():
    doc = _doc([], {"dream.darken": 0.1, "dream.mix": 0.7})
    got, notes = GM.lookbacks(doc)
    assert got is doc and notes == []
    doc = _doc([], {"dream.echo_mix": 0.4, "dream.fade": 0.2, "dream.darken": 0.1,
                    "dream.mix": 0.7, "dream.2.echoes": 3},
               routes=[{"source": "lane:0", "target": "dream.fade", "op": "push"}])
    got, notes = GM.lookbacks(doc)
    assert got["values"] == {"dream.darken": 0.1, "dream.mix": 0.7}
    assert got["routes"] == [] and any("dream.fade" in n for n in notes)
    assert got["graph"] == doc["graph"]


def test_a_row_on_hold_keeps_its_reach_on_the_log_range():
    rows = [{"source": "lfo:1", "target": "dream.k", "op": "set", "value": 0.5}]
    out, _, _ = migrated(doc(routes=rows))
    k = 0.03 + 0.5 * 0.27                       # the old linear 0.03 … 0.3
    want = math.log(k / 0.03) / math.log(1.0 / 0.03)
    assert out["routes"][0]["value"] == pytest.approx(want, abs=1e-6)


def test_a_second_look_back_has_its_own_parts_and_knobs():
    wires = [*TRAIL, {"from": "scene", "to": "lookback.2.image"},
             {"from": "lookback.2", "to": "output.2.image"}]
    got, _ = GM.lookbacks(_doc(wires, {"dream.2.echo_mix": 0.9, "dream.2.echoes": 3,
                                                 "dream.2.darken": 0.0, "dream.echoes": 5},
                                         [*COMP, {"kind": "lookback", "instance": 2}]))
    v = got["values"]
    assert v["delay.depth"] == 5 and v["delay.2.depth"] == 3
    assert v["fx.trail.2.level"] == 0.9 and v["fx.fade.2.level"] == 1.0
    assert ("trail.2", "output.2.image") in _wires(got)
    assert not any(k.startswith("dream.2.") for k in v)
    assert sorted(got["graph"]["keys"]) == ["fade", "fade.2"]
    _reads(got)


def test_defaults_are_the_old_look_backs():
    got, _ = GM.lookbacks(_doc(TRAIL, {}, COMP))
    v = got["values"]
    assert (v["delay.depth"], v["delay.hz"]) == (8, 30.0)
    assert (v["fx.trail.level"], v["fx.trail.fade"]) == (0.4, 0.2252)
    assert v["fx.fade.level"] == pytest.approx(0.9) and v["cut.amount"] == 1.0


def test_desk_rows_on_mix_and_darken_each_move_their_own_fade():
    """Absolute desk rows on the old mix and darken each land
    on a Fade of their own — never one level two knobs set. The darken's
    runs the other way now (a level is 1 − darken; a row cannot turn its
    throw over), said."""
    rows = [{"source": "cc:0:18", "target": "dream.darken", "op": "abs"},
            {"source": "cc:0:19", "target": "dream.mix", "op": "abs"},
            {"source": "lfo:0", "target": "dream.darken", "op": "push", "value": 0.3}]
    out, notes, _ = migrated(doc({"dream.darken": 0.0}, desk=rows[:2], routes=rows[2:]))
    got = {r["source"]: r for r in out["desk"] + out["routes"]}
    assert got["cc:0:18"]["target"] == "fx.fade.level"           # the darken's
    assert got["cc:0:19"]["target"] == "fx.fade.2.level"         # the mix's
    assert got["lfo:0"]["value"] == pytest.approx(-0.3)          # a push turned over
    assert any("cc:0:18" in n and "other way" in n for n in notes)


def test_echo_pins_are_reads_and_a_deeper_one_a_second_delay():
    wires = [{"from": "scene", "to": "lookback.image"},
             {"from": "lookback.echo.3", "to": "output.1.image"},
             {"from": "lookback.echo.20", "to": "output.2.image"}]
    got, notes = GM.lookbacks(_doc(wires, {"dream.echoes": 8}))
    w = _wires(got)
    assert ("delay", "read.stack") in w and ("read", "output.1.image") in w
    assert ("resize", "delay.2.image") in w and ("delay.2", "read.2.stack") in w
    assert ("read.2", "output.2.image") in w
    v = got["values"]
    assert (v["fx.read.at"], v["fx.read.between"]) == (2.0, 1)
    assert v["fx.read.2.at"] == 19.0 and v["delay.2.depth"] == 20 and v["delay.depth"] == 8
    assert "trail" not in json.dumps(got["graph"])     # its own picture read by none
    assert sum("Read of" in n for n in notes) == 2
    _reads(got)


def test_grades_off_neutral_are_parts_in_the_old_order():
    out, _, g = migrated(doc({"dream.hue": 90.0, "dream.sat": 1.2, "dream.tint": 0.5,
                              "dream.tint_hue": 30.0, "dream.tint_sat": 0.8,
                              "dream.contrast": 2.0, "dream.darken": 0.0, "dream.mix": 0.5}))
    assert into(g, "hueturn.image") == ["dream"]
    assert into(g, "palette.image") == ["hueturn"]
    assert into(g, "curve.image") == ["palette"]
    assert into(g, "fade.image") == ["curve"]
    v = out["values"]
    assert v["fx.hueturn.turn"] == 90.0 and v["fx.hueturn.sat"] == 1.2
    assert v["fx.hueturn.paint"] == 0.0 and v["fx.hueturn.speed"] == 0.0
    assert v["fx.palette.mode"] == 1 and v["fx.palette.anchors"] == 2
    assert v["fx.palette.mix"] == 0.5 and v["fx.palette.a2_hue"] == 30.0
    assert v["fx.palette.a2_sat"] == 0.8 and v["fx.palette.a1_val"] == 0.0
    assert v["fx.curve.shape"] == pytest.approx(math.log(2.0) / math.log(4.0))
    assert v["fx.fade.level"] == pytest.approx(0.5)            # the mix (darken 0: no Fade)
    assert "fx.fade.2.level" not in v


def test_it_runs_once():
    out, _, _ = migrated(doc())
    again, notes = GM.dreams(out)
    assert again is out and notes == []


def test_new_parts_take_the_next_free_instance():
    nodes = [*COMP, {"kind": "delay"}, {"kind": "effect", "file": "fade"}, {"kind": "cut"}]
    wires = [*TRAIL, {"from": "scene", "to": "delay.image"}, {"from": "delay", "to": "fade.image"},
             {"from": "fade", "to": "cut.image"}, {"from": "cut", "to": "output.2.image"}]
    got, _ = GM.lookbacks(_doc(wires, {}, nodes))
    w = _wires(got)
    assert ("scene", "fade.2.image") in w and ("resize", "delay.2.image") in w
    assert ("trail", "cut.2.image") in w and ("cut.3", "composite.over") in w
    assert ("delay", "fade.image") in w                          # (theirs, untouched)
    _reads(got)


def test_new_parts_take_the_next_free_instances():
    nodes = [{"kind": "dream"}, {"kind": "composite"}, {"kind": "effect", "file": "fade"}]
    wires = [{"from": "scene", "to": "fade.image"}, {"from": "fade", "to": "dream.image"},
             {"from": "dream", "to": "composite.over"}, {"from": "scene", "to": "composite.under"},
             {"from": "composite", "to": "output.all.image"}]
    _, _, g = migrated(doc(nodes=nodes, wires=wires))
    assert into(g, "resize.image") == ["fade"]
    assert "composite.2" in into(g, "composite.over") or into(g, "composite.over") == [
        "composite.2"]
    assert into(g, "composite.2.under") == ["fade"]
    assert into(g, "fade.2.image") == ["dream"]


def test_old_dream_presets_are_retired_left_on_disk_and_said_once(tmp_path):
    from types import SimpleNamespace as NS

    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.library import RETIRED_MODULES, Library
    from hyperspace.params import build_registry
    from hyperspace.view import ViewState

    folder = tmp_path / "patches" / "dream"
    folder.mkdir(parents=True)
    old = folder / "wake.json"
    old.write_text(json.dumps({"schema": "hyperspace.patch/2", "name": "wake",
                               "group": "dream", "values": {"dream.k": 0.08}}))
    chain = Analyzer(Analyser())
    reg = build_registry(ViewState(), Control(chain), NS(chain=chain))
    lib = Library(tmp_path)
    lib.attach(reg)
    assert "dream" in RETIRED_MODULES and "dream" not in lib.groups()
    assert "dream" in lib.warning and "1 file of the retired dream group" in lib.warning
    lib.warning = ""
    lib.groups()
    assert lib.warning == ""                       # once
    assert old.exists()                            # left on disk


def test_only_what_is_wired_is_cut():
    wires = [x for x in TRAIL if x["to"] not in ("lookback.occluder", "lookback.cover")]
    got, _ = GM.lookbacks(_doc(wires, {}, COMP))
    assert ("trail", "composite.over") in _wires(got)
    assert "matte" not in json.dumps(got["graph"]) and '"cut' not in json.dumps(got["graph"])


def test_res_sets_the_resize_and_the_linger_merges_into_hold_said():
    out, notes, _ = migrated(doc({"dream.res": 0, "dream.mask_decay": 0.95}))
    assert out["values"]["resize.size"] == 4                    # 128 short → 256 long
    assert any("mask_decay" in n and "Hold" in n for n in notes)


def test_rows_follow_their_knob():
    rows = [{"source": "lfo:1", "target": "dream.step", "op": "push", "value": 0.2},
            {"source": "lfo:2", "target": "dream.hue", "op": "push", "value": 0.5},
            {"source": "lfo:3", "target": "dream.mix", "op": "push", "value": 0.4},
            {"source": "lfo:4", "target": "dream.res", "op": "push", "value": 0.4}]
    out, notes, g = migrated(doc(routes=rows))
    got = {r["source"]: r for r in out["routes"]}
    assert got["lfo:1"]["target"] == "fx.dream.step" and got["lfo:1"]["value"] == 0.2
    assert got["lfo:2"]["target"] == "fx.hueturn.turn"          # a driven hue brings Hue turn
    assert "hueturn" in node_files(g)
    assert got["lfo:3"]["target"] == "fx.fade.2.level"          # the mix's own Fade
    assert got["lfo:3"]["value"] == pytest.approx(0.4)          # its own range: as it was
    assert "lfo:4" not in got and any("dream.res" in n for n in notes)


def test_rows_retarget_with_their_ranges():
    got, notes = GM.lookbacks(_doc(TRAIL, {"dream.contrast": 1.0}, COMP, routes=ROWS))
    rows = {(r["source"], r["target"]): r.get("value") for r in got["routes"]}
    assert rows[("lane:0", "fx.trail.level")] == 0.3
    assert rows[("lane:1", "fx.fade.level")] == -0.4 and rows[("lane:1", "dream.darken")] == 0.4
    assert rows[("lane:2", "fx.fade.level")] == pytest.approx(0.8)
    assert rows[("lane:3", "delay.depth")] == pytest.approx(0.5 * 32 / 63, abs=1e-6)
    assert not any(s == "lane:4" for s, _ in rows)                       # gap: left out
    assert rows[("lane:5", "cut.amount")] == rows[("lane:5", "cut.2.amount")] == 0.6
    # (contrast driven: a curve; d shape = d c / (c ln 4), a norm of 2 wide)
    assert rows[("lane:6", "dream.contrast")] == 0.2
    assert rows[("lane:6", "fx.curve.shape")] == pytest.approx(0.2 * 2.5 / math.log(4) / 2,
                                                               abs=1e-6)
    assert rows[("lane:7", "dream.mix")] == 0.2                            # the dream's own
    assert any("dream.gap" in n and "left out" in n for n in notes)
    assert ("scene", "curve.image") in _wires(got)


def test_the_ladder_runs_it_last():
    fw = GM.forward(doc(), {})
    assert "dream" in node_files(fw.doc["graph"])
    assert any("public parts" in n for n in fw.migrate_notes)


def test_the_master_switch_compensated_as_the_look_backs():
    d = doc({"fx.on": False, "fx.acid.on": True},
            nodes=[{"kind": "dream"}, {"kind": "effect", "file": "acid"}])
    out, notes, _ = migrated(d)
    v = out["values"]
    assert v["fx.on"] is True and v["fx.acid.on"] is False
    assert any("fx.on" in n for n in notes)


def test_the_master_switch_keeps_wire_declared_and_default_mix_effects_as_they_drew():
    """An effect declared by a wire alone is the patch's too: switched off
    where the master was; one with no saved mix is at its file's mix (here
    acid's 1), scaled by the master's."""
    doc = {"schema": "hyperspace.loadable/14", "name": "t",
           "graph": {"frame": "wired",
                     "wires": [{"from": "scene", "to": "acid.image"},
                               {"from": "acid", "to": "lookback.image"},
                               {"from": "lookback", "to": "output.all.image"},
                               {"from": "shape", "to": "scene.geometry"},
                               {"from": "pattern", "to": "shape.faces"}]},
           "values": {"fx.on": False, "fx.acid.on": True}}
    got, _ = GM.lookbacks(doc)
    assert got["values"]["fx.on"] is True and got["values"]["fx.acid.on"] is False
    doc["values"] = {"fx.mix": 0.25, "fx.acid.on": True}
    got, _ = GM.lookbacks(doc)
    assert got["values"]["fx.mix"] == 1.0
    assert got["values"]["fx.acid.mix"] == pytest.approx(0.25)


class Frames:
    """A channel source showing picture `i` of its list (stepped by the test)."""

    kind, timed, duration, status = "still", False, 0.0, "ready"

    def __init__(self, pics):
        self.pics, self.i = pics, 0

    def open(self):
        pass

    def close(self):
        pass

    def want(self, t):
        pass

    def latest(self):
        return MediaFrame(self.pics[self.i], 1.0, self.i)


def _pics(seed, n):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        p = rng.integers(0, 256, (H // 8, W // 8, 4), dtype=np.uint8)
        p = np.repeat(np.repeat(p, 8, 0), 8, 1)          # 8-px blocks: no filter between
        p[..., 3] = 255
        out.append(np.ascontiguousarray(p))
    return out


def _migrated_trail(values):
    doc = {"schema": "hyperspace.loadable/14", "name": "t",
           "graph": {"frame": "wired", "nodes": [{"kind": "composite", "blend": "add"}],
                     "wires": [{"from": "channel.a", "to": "lookback.image"},
                               {"from": "channel.b", "to": "lookback.occluder"},
                               {"from": "channel.a", "to": "composite.under"},
                               {"from": "lookback", "to": "composite.over"},
                               {"from": "composite", "to": "output.2.image"},
                               {"from": "shape", "to": "scene.geometry"},
                               {"from": "pattern", "to": "shape.faces"}]},
           "values": dict(values)}
    got, _ = GM.lookbacks(doc)
    return got


def _land(r, s, doc):
    """The migrated values onto the renderer's states, as a load lands them."""
    from hyperspace.view import CutState, DelayState, KeyState, MatteState, ResizeState
    v = doc["values"]

    def of(prefix):
        return {k[len(prefix):]: x for k, x in v.items() if k.startswith(prefix)
                and "." not in k[len(prefix):]}
    s.delay["delay"] = DelayState(**of("delay."))
    s.resize["resize"] = ResizeState(**of("resize."))
    m = of("matte.")
    m["source"] = m.pop("from")
    s.mattes["matte"] = MatteState(**m)
    s.cuts["cut"] = CutState(**of("cut."))
    s.keys["fade"] = KeyState(**of("key.fade."))
    r.fx.state.on = True
    for eff in ("curve", "fade", "trail"):
        got = of(f"fx.{eff}.")
        if got:
            r.fx.state.values[eff].update(got)


def _oracle(a_pics, occ, under, values, n_held):
    """The old trail pass in float64, oldest first, the newest a frame old:
    per echo, ``c = pow(L, contrast)·(1 − darken)``, ``a = w·peak(c)``,
    ``w = echo_mix·½^(age / fade)``, ``wake = wake·(1 − a) + c·w``; held back by
    ``1 − occlude·min(4·peak(occluder), 1)`` and added under its picture."""
    echo_mix, fade = values["dream.echo_mix"], values["dream.fade"]
    darken, contrast = values["dream.darken"], values.get("dream.contrast", 1.0)
    occlude = values["dream.occlude"]
    wake = np.zeros((H, W, 3))
    for k in range(n_held, 0, -1):                 # age k frames
        L = a_pics[-1 - k][..., :3] / 255.0
        c = np.power(np.maximum(L, 1e-6), contrast) * (1.0 - darken)
        w = echo_mix * 0.5 ** (k * DT / fade)
        a = w * c.max(axis=2, keepdims=True)
        wake = wake * (1.0 - a) + c * w
    cover = occlude * np.minimum(4.0 * (occ[..., :3] / 255.0).max(axis=2, keepdims=True), 1.0)
    wake *= 1.0 - cover
    return np.minimum(under[..., :3] / 255.0 + wake, 1.0) * 255.0


@pytest.mark.slow
@pytest.mark.parametrize("values", [
    {"dream.echo_mix": 0.4, "dream.fade": 0.2252, "dream.darken": 0.1, "dream.occlude": 1.0},
    {"dream.echo_mix": 0.7, "dream.fade": 0.05, "dream.darken": 0.0, "dream.occlude": 0.3},
    {"dream.echo_mix": 1.0, "dream.fade": 10.0, "dream.darken": 0.5, "dream.occlude": 0.0},
], ids=["defaults", "tracer", "long"])
def test_the_migrated_trail_is_the_old_pass(ctx, values):
    from support.graph_faces import _fbo, _px

    from hyperspace.render import Renderer
    from hyperspace.view import ViewState

    values = {**values, "dream.gap": 0.0, "dream.echoes": 8}
    doc = _migrated_trail(values)
    a, b = Frames(_pics(1, N)), Frames(_pics(2, N))
    by_id = {"file:/fake/a.png": a, "file:/fake/b.png": b}
    media = MediaState(opener=lambda sid, resolver: by_id[sid], letters=EIGHT)
    media.assign("a", 0, "file:/fake/a.png")
    media.assign("b", 0, "file:/fake/b.png")
    r = Renderer(ctx)
    r.ghost.state.on = False
    r.media = media
    spec = G.read_graph(doc["graph"], effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    s = ViewState(lines=False, points=False, faces=False)
    _land(r, s, doc)
    for i in range(N):
        a.i = b.i = i
        media.poll(DT, 2.0 + i * DT)
        vs = [View(Switches(), (W, H), target=_fbo(ctx, W, H)) for _ in range(2)]
        r.draw_outputs(s, W, H, 1.0, vs, t_now=2.0 + i * DT)
        assert ctx.error == "GL_NO_ERROR"
    got = _px(vs[1].target)[..., :3]          # (rows top first, as the pictures)
    want = _oracle(a.pics, b.pics[-1], a.pics[-1], values, N - 1)
    d = np.abs(got - want)
    # (to the GPU's rounding; where darken is not 0, the faded picture is held
    # at 8 bits before the delay — the old ring held the picture and darkened
    # each layer in float — so each kept layer may round by half a level more,
    # up to its weight: 2 levels at most over the trail)
    bound = 1.0 if values["dream.darken"] == 0.0 else 2.0
    assert d.max() <= bound + 1e-9, (d.max(), np.unravel_index(d.argmax(), d.shape))
    assert math.isfinite(float(d.mean()))


def test_the_parts_draw_whatever_the_master_switch_said():
    """The look-back drew under `fx.on` off and at any `fx.mix`; its parts are
    effects, which those gate and scale — so they are on and at 1, and the
    patch's other effects stay as they drew: off, or at their mix × the master's."""
    nodes = [*COMP, {"kind": "effect", "file": "acid"}, {"kind": "effect", "file": "wave"}]
    wires = [*TRAIL, {"from": "scene", "to": "acid.image"}, {"from": "acid", "to": "wave.image"},
             {"from": "wave", "to": "output.2.image"}]
    got, notes = GM.lookbacks(_doc(wires, {"fx.on": False, "fx.acid.on": True,
                                                     "fx.wave.on": False}, nodes))
    v = got["values"]
    assert v["fx.on"] is True and v["fx.acid.on"] is False and v["fx.wave.on"] is False
    assert v["fx.trail.on"] is True and v["fx.fade.on"] is True
    got, notes = GM.lookbacks(_doc(wires, {"fx.mix": 0.5, "fx.acid.on": True,
                                                     "fx.acid.mix": 0.8}, nodes,
                                             routes=[{"source": "lane:0", "target": "fx.mix",
                                                      "op": "push"}]))
    v = got["values"]
    assert v["fx.mix"] == 1.0 and v["fx.acid.mix"] == pytest.approx(0.4)
    assert v["fx.acid.on"] is True
    assert any("fx.mix" in n and "parts too" in n for n in notes)


def test_the_trail_is_public_parts():
    got, notes = GM.lookbacks(_doc(TRAIL, {"dream.echo_mix": 0.6, "dream.fade": 0.5,
                                                     "dream.echoes": 12, "dream.gap": 0.05,
                                                     "dream.darken": 0.25,
                                                     "dream.occlude": 0.3}, COMP))
    w = _wires(got)
    for pair in [("scene", "fade.image"), ("fade", "resize.image"), ("resize", "delay.image"),
                 ("delay", "trail.stack"), ("trail", "cut.image"), ("scene", "matte.image"),
                 ("matte", "cut.mask"), ("cut", "cut.2.image"), ("scene.cover", "cut.2.mask"),
                 ("cut.2", "composite.over"), ("scene", "composite.under")]:
        assert pair in w, pair
    assert not any("lookback" in x for p in w for x in p)
    assert not any(n.get("kind") == "lookback" for n in got["graph"]["nodes"])
    assert "curve" not in json.dumps(got["graph"])          # contrast 1, undriven
    assert got["graph"]["keys"] == ["fade"]
    v = got["values"]
    assert v["fx.fade.level"] == 0.75 and v["fx.fade.on"] is True
    assert (v["key.fade.measure"], v["key.fade.ramp"], v["key.fade.level"], v["key.fade.soft"],
            v["key.fade.keep"]) == (0, 1, 0.0, 1.0, True)
    assert v["resize.size"] == 5                              # 512 on the long side
    assert (v["delay.depth"], v["delay.every"], v["delay.hz"]) == (12, 1, 20.0)
    assert (v["fx.trail.level"], v["fx.trail.fade"], v["fx.trail.lay"]) == (0.6, 0.5, 0)
    assert (v["matte.from"], v["matte.ramp"], v["matte.key"], v["matte.soft"]) == (
        3, 1, 0.125, 0.125)
    assert v["cut.amount"] == v["cut.2.amount"] == 0.3
    assert v["cut.invert"] is v["cut.2.invert"] is True       # held back where it passes
    for gone in ("echo_mix", "fade", "echoes", "gap", "occlude"):
        assert f"dream.{gone}" not in v
    assert v["dream.darken"] == 0.25                          # the dream's still
    assert any("lookback is public parts now" in n for n in notes)
    _reads(got)


def test_the_workers_ids_move_to_the_effects():
    out, _, _ = migrated(doc({"dream.layer": 4, "dream.octaves": 2, "dream.jitter": 3,
                              "dream.step": 0.02, "dream.steps": 3, "dream.k": 0.1}))
    v = out["values"]
    assert (v["fx.dream.layer"], v["fx.dream.octaves"], v["fx.dream.jitter"],
            v["fx.dream.step"], v["fx.dream.steps"], v["fx.dream.k"]) == (4, 2, 3, 0.02, 3, 0.1)
