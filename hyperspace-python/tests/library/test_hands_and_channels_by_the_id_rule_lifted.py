"""Every hands node is `hands.<n>` from 1, declared by its entry, its params
`hands.<n>.<key>` with no `ghost`; the room's mirror is the tracker's
`hands.mirror`; a channel's params are `channel.<c>.<key>` with no `media`.
The tool lifts every stored surface that names one (a loadable patch, a
patch, a machine's `bindings.json`, a device's send in `config.toml` and the
shared device list, an install's tuning), and the app reads only the lifted
form, refusing the older one in words."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from support.analyzer import engine

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from hyperspace.ghost import GhostState
from hyperspace.media import channels as media_channels
from hyperspace.params import is_node_param
from hyperspace.routing import Binding
from tools.migration import bindings as B
from tools.migration import fragments, idrule, machine, shows
from tools.migration import graphmigrate as M


def _sixteen():
    return {"schema": "hyperspace.loadable/16", "name": "t",
            "values": {"ghost.on": True, "ghost.alpha": 0.4, "ghost.2.style": 3,
                       "media.a.rate": 0.5, "view.speed": 0.4},
            "routes": [{"source": "lfo:1", "target": "ghost.alpha", "op": "push"}],
            "desk": [{"source": "cc:0:48", "target": "media.a.gain", "op": "abs"},
                     {"source": "cc:0:49", "target": "hands.smooth", "op": "abs"}],
            "macros": {"macro.1": {"subs": [{"base": "ghost.2.alpha", "from": 0.0,
                                             "to": 1.0}]}},
            "layout": {"render:hands": [1, 2], "render:hands.layer": [3, 4],
                       "rin:hands.guide/hands": [0, 0], "render:hands.2": [5, 6]},
            "groups": [{"id": "group.1", "name": "g", "open": False,
                        "nodes": ["render:hands", "render:hands.2.layer"]}],
            "graph": {"frame": "wired",
                      "nodes": [{"kind": "hands", "instance": 2, "draw": "lines"},
                                {"kind": "channel", "channel": "a"}],
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "hands", "to": "scene.geometry"},
                                {"from": "hands.2", "to": "hands.2.layer.hands"},
                                {"from": "hands", "to": "hands.guide.hands"},
                                {"from": "hands.layer", "to": "output.all.hands"},
                                {"from": "channel.a", "to": "output.all.image"}],
                      "keys": ["channel.a"]}}


def test_a_sixteen_names_every_hands_node_and_its_params_and_a_channels_by_the_rule():
    out = M.forward(_sixteen(), {}).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/28"
    sec = out["graph"]
    # hands 1 was there with no entry: its entry declares it now, first of the hands
    # and the scene its camera (`cameraids`); the layer on All outputs' hands is a
    # composite's `over` on the picture (`outputports`); each hands layer is a scene of
    # its own, numbered after the scenes the section holds (`handsnodes`)
    # (hands 2's entry `draw` is its param `hands.2.draw` now)
    assert sec["nodes"] == [{"kind": "hands"}, {"kind": "hands", "instance": 2},
                            {"kind": "channel", "channel": "a"}, {"kind": "camera"},
                            {"kind": "composite"}, {"kind": "scene", "instance": 2},
                            {"kind": "scene", "instance": 3}]
    # (hands 2's layer reaches nothing: its hands wire stands, into its scene; hands 1's
    # layer had no hands wire, so its scene draws nothing; a guide of hands that had a
    # layer stays on the reference eye)
    assert [(w["from"], w["to"]) for w in sec["wires"]] == [
        ("camera.1", "scene.camera"), ("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"),
        ("hands.2", "scene.3.geometry"),
        ("hands.1", "hands.1.guide.hands"), ("channel.a", "composite.1.under"),
        ("scene.2", "composite.1.over"), ("composite.1", "output.all.image")]
    assert sec["keys"] == ["channel.a"]
    # hands 1's opacity is the opacity of the composite that lays their scene
    assert out["values"] == {"hands.1.on": True, "composite.1.over_alpha": 0.4,
                             "hands.2.style": 3, "channel.a.rate": 0.5, "shape.1.speed": 0.4,
                             "hands.2.draw": 1}
    assert out["routes"][0]["target"] == "composite.1.over_alpha"
    # the tracker's own settings keep their ids
    assert [r["target"] for r in out["desk"]] == ["channel.a.gain", "hands.smooth"]
    # (nothing lays hands 2 over a picture: the macro's row on their opacity goes)
    assert out["macros"]["macro.1"]["subs"] == []
    assert out["layout"] == {"render:hands.1": [1, 2], "render:scene.2": [3, 4],
                             "rin:hands.1.guide/hands": [0, 0], "render:hands.2": [5, 6]}
    assert out["groups"][0]["nodes"] == ["render:hands.1", "render:scene.3"]
    assert [g["nodes"] for g in out["groups"][1:]] == [["render:scene.2", "render:composite.1"]]
    spec = G.read_graph(sec)
    assert spec.notes == ()
    assert [h.n for h in spec.hands] == [1, 2]
    # a fixed point: a current file comes back as it is, and the step is idempotent
    assert M.forward(out, {}).doc == out
    assert idrule.loadable(out) is out


def test_an_older_sections_bare_hands_waits_for_its_wiring():
    """In a section before the wired frame `hands` was the hands' layer:
    the first pass leaves its bare names to the steps that wire it."""
    old = {"schema": "hyperspace.loadable/12", "values": {"ghost.alpha": 0.3},
           "graph": {"wires": [{"from": "hands", "to": "output.2.image"}]},
           "layout": {"render:hands": [0, 0]}}
    got = idrule.loadable(old)
    assert got["graph"] == old["graph"] and got["layout"] == old["layout"]
    assert got["values"] == {"hands.1.alpha": 0.3}


def test_the_app_reads_no_sixteen_and_no_old_hands_or_channel_id():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/16"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/7", "name": "p"})
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "hands", "to": "scene.geometry"}]})
    assert any("no node 'hands'" in n for n in spec.notes), spec.notes
    # no hands node is there that no entry or wire declares, the first neither
    assert G.read_graph({"frame": "wired"}).hands == ()
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "scene", "instance": 2}],
                         "wires": [{"from": "hands.2", "to": "scene.2.geometry"}]})
    assert [h.n for h in spec.hands] == [2] and spec.notes == ()
    # a hands layer is no node: a wire from one is refused in words, an entry for one too
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "hands.2.layer", "to": "output.all.image"}]})
    assert spec.notes == ("wire hands.2.layer → output.all.image — "
                          + G.LAYER_GONE.format(name="hands.2.layer"),)
    with pytest.raises(G.GraphError, match="run tools/migrate_library.py"):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "layer", "instance": 2}]})
    for old in ("ghost.on", "ghost.2.alpha", "ghost.mirror", "media.a.rate", "media.b.gain"):
        assert view.before_id_rule(old), old
    for new in ("hands.1.on", "hands.2.style", "hands.mirror", "hands.smooth",
                "hands.sel.return", "channel.a.rate", "pattern.1.media_alpha"):
        assert not view.before_id_rule(new), new


def test_whose_param_a_hands_nodes_or_a_channels_is_is_read_off_its_id():
    assert view.node_owner("hands.1.style") == "hands.1" and is_node_param("hands.1.style")
    assert view.node_owner("hands.12.style") == "hands.12"
    assert view.node_owner("channel.b.rate") == "channel.b"
    for other in ("hands.smooth", "hands.mirror", "hands.L.x.curve", "hands.sel.return",
                  "channel.rate", "view.media_rate"):
        assert view.node_owner(other) is None, other
    assert view.CHANNEL_LETTERS == media_channels.CHANNELS


def test_a_patch_seven_lifts_its_hands_and_spawns_beside_a_hosts_hands_1():
    doc = {"schema": "hyperspace.patch/7", "name": "p",
           "nodes": [{"kind": "hands", "instance": 2}, {"kind": "layer", "instance": 2},
                     {"kind": "channel", "channel": "a"}],
           "wires": [{"from": "hands.2", "to": "hands.2.layer.hands"}],
           "values": {"ghost.2.alpha": 0.5, "media.a.rate": 2.0},
           "routes": [{"source": "lfo:1", "target": "ghost.2.alpha", "op": "push"}],
           "lfos": [1],
           "ports": [{"id": "out", "type": "image", "from": "hands.2.layer",
                      "was": "output.all.hands"}],
           "layout": {"render:hands.2": [0, 0]}}
    notes: list[str] = []
    out = fragments.forward(doc, notes=notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/18"
    # the layer is a scene of its own, and the port leaves it; no composite of the patch
    # lays hands 2, so their opacity (value and route) goes, said
    assert {"kind": "scene", "instance": 2} in out["nodes"]
    assert out["ports"][0]["from"] == "scene.2"
    assert out["values"] == {"channel.a.rate": 2.0}
    assert out["routes"] == []
    assert sum("hands.2.alpha" in n for n in notes) == 2
    assert patches.check(out) == []
    assert fragments.forward(out) == out
    landing = patches.spawn(out, patches.Host(names=frozenset({"hands.1"})))
    assert landing.refusal is None
    # the patch's hands node is numbered from 1 and lands as the host's next
    assert landing.values["channel.a.rate"] == 2.0
    assert {(w["from"], w["to"]) for w in landing.wires} == {("hands.2", "scene.2.geometry")}


def test_a_bindings_six_moves_its_hands_and_channel_ids_and_nothing_else():
    six = {"schema": "hyperspace.bindings/6", "profile": "apc40",
           "bindings": [{"source": "key:F9", "target": "ghost.on", "op": "toggle"},
                        {"source": "param:ghost.2.alpha", "target": "bridge:4", "op": "send"},
                        {"source": "cc:0:51", "target": "hands.sel.return", "op": "abs"},
                        {"source": "cc:0:52", "target": "media.c.jog", "op": "rel"},
                        {"source": "key:F10", "target": "ghost.mirror", "op": "toggle"}]}
    assert "tools/migrate_library.py" in routing.refusal(six)
    out, notes = B.migrate(six)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/18"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("key:F9", "hands.1.on"),
        ("cc:0:51", "hands.sel.return"), ("cc:0:52", "channel.c.jog"),
        ("key:F10", "hands.mirror")]
    # (a send of hands 2's opacity: the opacity is the laying composite's, a
    # patch's param the machine's file cannot name — dropped, said)
    assert any(n.startswith("dropped the row param:hands.2.alpha") for n in notes)
    assert len(notes) == 5 and routing.refusal(out) is None and not B.owed(out)
    old = Binding("param:ghost.alpha", "bridge:3", routing.SINK_OP)
    assert "tools/migrate_library.py" in routing.sink_refusal(old)
    assert routing.sink_refusal(Binding("param:hands.1.alpha", "bridge:3",
                                        routing.SINK_OP)) is None


def test_the_factory_bindings_are_current():
    data = json.loads((Path(routing.__file__).parent / "bindings.default.json").read_text())
    assert data["schema"] == routing.SCHEMA and routing.refusal(data) is None
    assert not [r for r in data["bindings"] if view.before_id_rule(r["target"])
                or view.before_id_rule(str(r["source"]).partition(":")[2])]


def test_a_devices_send_names_a_hands_nodes_and_a_channels_param_by_the_rule():
    text = ('[[devices]]\nkind = "bridge"\nrole = "bridge"\n'
            'send = ["param:ghost.style", "param:media.b.pos", "param:view.bright"]\n')
    new, notes = machine.config_text(text)
    assert tomllib.loads(new)["devices"][0]["send"] == [
        "param:hands.1.style", "param:channel.b.pos", "param:shape.1.bright"]
    assert len(notes) == 3 and machine.config_text(new) == (new, [])
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": ["param:ghost.3.style"]}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == ["param:hands.3.style"]
    assert machine.devices_doc(got) is None


def test_an_installs_mirror_is_the_trackers():
    doc = {"schema": "hyperspace.install/1", "name": "s",
           "tuning": {"ghost.mirror": True, "ghost.on": True, "ghost.2.mirror": False,
                      "hands.smooth": 2.0}}
    got = shows.install_tidy(doc)
    assert got is not None and got["tuning"] == {"hands.mirror": True, "hands.smooth": 2.0}
    assert shows.install_tidy(got) is None


def _registry():
    from hyperspace.control import Control
    from hyperspace.params import build_registry

    v = view.ViewState()
    audio, _ = engine()
    return v, build_registry(v, Control(audio), audio, None)


def test_every_hands_nodes_state_lives_in_the_view_store_and_follows_the_rooms_mirror():
    from hyperspace.params import declare_nodes

    v, reg = _registry()
    assert "hands.mirror" in reg and reg["hands.mirror"].group == "hands"
    assert not [p.id for p in reg if p.id.startswith("ghost.")]
    declare_nodes(reg, "hands", ["hands.1", "hands.2"])
    one, two = v.nodes["hands.1"], v.nodes["hands.2"]
    assert isinstance(one, GhostState) and isinstance(two, GhostState)
    assert reg["hands.2.style"].label == "Hands 2 style"
    reg["hands.2.style"].set(3)
    assert two.style == 3 and one.style != 3
    reg["hands.mirror"].set(True)
    assert one.mirror and two.mirror
    # a node the graph lets go leaves the store with its params; none is "the first"
    declare_nodes(reg, "hands", ["hands.2"])
    assert "hands.1" not in v.nodes and "hands.1.on" not in reg and "hands.2.on" in reg


def test_the_renderer_draws_each_hands_node_from_its_own_state_and_tracker():
    from hyperspace.render import Renderer

    trackers = NS(hands_tracker=lambda role=None: {None: "tracker", "leap 2": "second"}[role])
    r = NS(ghost_states={}, hands_devices=trackers, hands_router=None, ctx=None,
           wiring=G.Wiring(hands=(G.HandsAt(1), G.HandsAt(2), G.HandsAt(3, device="leap 2"))))
    r.hands_tracker = Renderer.hands_tracker.__get__(r)
    got = Renderer.ghost_of.__get__(r)       # (no GL: a Ghost holds its context only)
    a, b, c = got("hands.1"), got("hands.2"), got("hands.3")
    assert a is not b and a.state is r.ghost_states["hands.1"]
    # a node naming no device follows the one listed; one naming a role, that device
    assert a.source == b.source == "tracker" and c.source == "second"


def _keyed_sixteen():
    return {"schema": "hyperspace.loadable/16", "name": "keyed",
            "graph": {"frame": "wired",
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "scene", "to": "output.all.image"},
                                {"from": "hands", "to": "hands.layer.hands"},
                                {"from": "hands", "to": "hands.guide.hands"},
                                {"from": "hands.layer", "to": "output.all.hands"},
                                {"from": "hands.guide", "to": "output.all.guide"}],
                      "keys": ["hands.layer", "hands.guide"]},
            "values": {"hands.layer.key.level": 0.9, "key.hands.guide.soft": 0.4},
            "routes": [{"source": "lfo:1", "target": "hands.layer.key.soft", "op": "push",
                        "value": 0.25}]}


def test_a_keyed_first_hands_layers_and_guides_knobs_and_rows_follow_it(tmp_path):
    from hyperspace import headless, library

    # (the layer is a scene of its own, `scene.2`: its key and knobs are the scene's;
    # the composites laying it and the guide take the show's opacity)
    out = M.forward(_keyed_sixteen(), {}).doc
    assert out["graph"]["keys"] == ["scene.2", "hands.1.guide"]
    assert ("hands.1", "scene.2.geometry") in {(w["from"], w["to"]) for w in out["graph"]["wires"]}
    assert out["values"] == {"scene.2.key.level": 0.9, "hands.1.guide.key.soft": 0.4,
                             "composite.1.over_alpha": 0.5, "composite.2.over_alpha": 0.5}
    assert out["routes"][0]["target"] == "scene.2.key.soft"
    assert M.forward(out, {}).doc == out
    # and the app lands them on the keyed layer's knobs
    folder = tmp_path / library.LOADABLE
    folder.mkdir(parents=True)
    (folder / "keyed.json").write_text(json.dumps(out))
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load("keyed") == []
    assert app.reg["scene.2.key.level"].base == pytest.approx(0.9)
    assert app.reg["hands.1.guide.key.soft"].base == pytest.approx(0.4)
    assert [(b.source, b.target) for b in app.router.table.routes()
            if ".key." in b.target] == [("lfo:1", "scene.2.key.soft")]


def test_a_value_an_older_file_holds_wins_over_its_shows_look():
    nine = {"schema": "hyperspace.loadable/9", "name": "t",
            "values": {"ghost.style": 1}, "graph": {"frame": "wired"}}
    got = M.forward(nine, {}, look={"ghost.style": 2, "ghost.on": False})
    assert got.doc["values"]["hands.1.style"] == 1
    assert got.doc["values"]["hands.1.on"] is False
    assert "ghost.style" not in got.doc["values"]
    assert got.from_show == frozenset({"hands.1.on"})
