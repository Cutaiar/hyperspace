"""A deck has the media channels its patch has: an entry keeps one, a wire
out of one declares it, a filled bin keeps it on load; the picker adds the
next letter, Delete removes one with its bin and params, undo brings it
back."""

from __future__ import annotations

from support.graph_edit import free_rig
from support.loadable import boot, put
from support.media_channels import FakeOpener, Here
from support.undo import frames

from hyperspace import graph as G
from hyperspace import loadable
from hyperspace.media.channels import Channels


def _channel(c: str) -> dict:
    return {"kind": "channel", "channel": c}


def test_hold_makes_and_drops_channels_and_a_dropped_source_goes_to_the_closer():
    m = Channels(Here("shared:x.png"), opener=FakeOpener())
    assert list(m.channels) == []
    assert m.hold("cab") == ("a", "b", "c")
    assert list(m.channels) == ["a", "b", "c"]
    m.assign("b", 0, "shared:x.png")
    m.poll(1 / 60, 1.0)
    src = m.channels["b"].source
    assert src is not None
    closed = []
    m._closer().put = closed.append
    assert m.hold("ac") == ("b",)
    assert list(m.channels) == ["a", "c"] and closed == [src]


def test_a_graph_has_the_channels_its_entries_wires_and_keys_name():
    spec = G.read_graph({"frame": "wired", "nodes": [_channel("d")],
                         "wires": [{"from": "channel.b", "to": "backdrop.image"}],
                         "keys": ["channel.f"]})
    assert spec.channel_letters() == ("b", "d", "f")
    assert G.with_channels(spec, "ab").channel_letters() == ("a", "b", "d", "f")
    assert {"kind": "channel", "channel": "a"} in G.with_channels(spec, "a").to_json()["nodes"]


def test_a_channel_entry_is_one_letter_a_to_z():
    for bad in ({"kind": "channel", "channel": "aa"}, {"kind": "channel", "channel": "A"},
                {"kind": "channel", "channel": 3}, {"kind": "channel", "n": 1}):
        try:
            G.read_graph({"frame": "wired", "nodes": [bad]})
        except G.GraphError as e:
            assert "channel" in str(e)
        else:
            raise AssertionError(bad)


def test_a_new_patch_has_one_channel_a_and_its_params(tmp_path):
    rig = boot(tmp_path)
    rig.loaded_patch.new()
    assert list(rig.reg.media.channels) == ["a"]
    assert "media.a.slot" in rig.reg and "media.b.slot" not in rig.reg
    doc = rig.loaded_patch.document("x")
    assert {"kind": "channel", "channel": "a"} in doc["graph"]["nodes"]


def test_a_file_has_its_wired_and_filled_channels_and_drops_the_rest_unsaid(tmp_path):
    rig = boot(tmp_path)
    values = {f"media.{c}.rate": 2.0 for c in "abcdefgh"}
    put(rig.home, "OLD", graph={"frame": "wired", "wires": [
        {"from": "channel.c", "to": "backdrop.image"}]},
        media={"channels": {"e": ["shared:e.png"]}}, values=values)
    assert rig.loaded_patch.load("OLD") == []
    assert not [n for n in rig.loaded_patch.notes if "unknown" in n], rig.loaded_patch.notes
    assert list(rig.reg.media.channels) == ["c", "e"]
    assert rig.reg["media.c.rate"].value == 2.0 and rig.reg["media.e.rate"].value == 2.0
    assert "media.a.rate" not in rig.reg
    doc = rig.loaded_patch.document("x")
    assert {"kind": "channel", "channel": "e"} in doc["graph"]["nodes"]
    assert set(doc[loadable.MEDIA_KEY]["channels"]) == {"e"}
    assert not any(k.startswith("media.a.") for k in doc["values"])


def test_the_picker_adds_the_next_free_letter(tmp_path):
    rig, e, pushed = free_rig(tmp_path, ("channel.a", "backdrop.image"), nodes=[_channel("c")])
    assert e.add_node("channel") is None and e.added == "channel.b"
    assert list(rig.reg.media.channels) == ["a", "b", "c"]
    assert "media.b.gain" in rig.reg and pushed == ["add channel.b"]
    assert e.add_node("channel") is None and e.added == "channel.d"


def test_delete_removes_a_channel_with_its_bin_and_says_what_lost_its_picture(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("channel.b", "backdrop.image"),
                         nodes=[_channel("a")], undo_rig=True)
    media = rig.reg.media
    media.assign("b", 0, "shared:b.png")
    rig.reg["media.b.rate"].set(-1.0)
    frames(rig)
    assert e.drop_node("channel.b") is None
    assert "with its bin" in e.said and "Backdrop" in e.said, e.said
    assert list(media.channels) == ["a"] and "media.b.rate" not in rig.reg
    assert "b" not in rig.loaded_patch.document("x")[loadable.MEDIA_KEY]["channels"]
    frames(rig)
    assert rig.undo.undo()
    frames(rig)
    assert list(media.channels) == ["a", "b"]
    assert media.channels["b"].bin[0] == "shared:b.png"
    assert rig.reg["media.b.rate"].value == -1.0


def test_an_unwired_channel_stays_when_its_last_wire_is_cut(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("channel.b", "backdrop.image"))
    assert e.drop_node("backdrop") is None
    assert "b" in rig.reg.media.channels
    assert {"kind": "channel", "channel": "b"} in rig.loaded_patch.document("x")["graph"]["nodes"]


def test_the_backdrop_starter_brings_its_own_channel(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("channel.a", "pattern.media"))
    assert e.starter("backdrop") is None
    assert list(rig.reg.media.channels) == ["a", "b"]
    wires = rig.loaded_patch.document("x")["graph"]["wires"]
    assert {"from": "channel.b", "to": "backdrop.image"} in wires


def test_the_switch_spawn_is_over_the_patchs_channels(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("channel.c", "pattern.media"), nodes=[_channel("a")])
    assert e.switch_channels("pattern.media") is None
    wires = rig.loaded_patch.document("x")["graph"]["wires"]
    ins = sorted((x["to"], x["from"]) for x in wires if x["to"].startswith("switch.in"))
    assert ins == [("switch.in1", "channel.a"), ("switch.in2", "channel.c")]
    assert rig.reg["switch.select"].value == 2
    assert list(rig.reg.media.channels) == ["a", "c"]


def test_a_channel_a_wire_alone_declared_outlives_an_edit_that_takes_the_wire(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("channel.a", "output.all.image"))
    assert {"kind": "channel", "channel": "a"} in rig.loaded_patch.document("x")["graph"]["nodes"]
    rig.reg.media.assign("a", 0, "shared:a.png")
    assert e.starter("cut-out") is None             # All outputs' picture replaced
    assert list(rig.reg.media.channels) == ["a", "b"]
    assert rig.reg.media.channels["a"].bin[0] == "shared:a.png"


def test_a_channel_a_key_alone_declared_outlives_black_is_clear_going_off(tmp_path):
    rig, e, _ = free_rig(tmp_path, ("scene", "output.all.image"))
    gs = rig.loaded_patch.graph
    keyed = G.read_graph({"frame": "wired", "keys": ["channel.c"],
                          "wires": [{"from": "scene", "to": "output.all.image"}]})
    gs.land(keyed, keyed.to_json())
    rig.reg.media.assign("c", 0, "shared:c.png")
    assert e.add_node("channel") is None and e.added == "channel.a"   # c is taken
    assert e.set_key("channel.c", False) is None
    assert "c" in rig.reg.media.channels and rig.reg.media.channels["c"].bin[0] == "shared:c.png"


def test_a_refused_load_puts_the_outgoing_patchs_bins_back(tmp_path):
    rig = boot(tmp_path)
    put(rig.home, "HAS", graph={"frame": "wired", "nodes": [_channel("a")]},
        media={"channels": {"a": ["shared:a.png"]}})
    assert rig.loaded_patch.load("HAS") == []
    rig.reg["media.a.slot"].set(0)
    bad = {"schema": loadable.SAVE_SCHEMA, "name": "BAD", "values": {"view.bright": "bad"},
           "routes": [], "desk": [], "macros": {}, "graph": {"frame": "wired"}}
    try:
        rig.loaded_patch.load_doc(bad)
    except ValueError:
        pass
    assert list(rig.reg.media.channels) == ["a"]
    assert rig.reg.media.channels["a"].bin[0] == "shared:a.png"


def test_a_new_patchs_channel_is_at_a_new_channels_values(tmp_path):
    from hyperspace import headless

    app = headless.make_app(tmp_path)
    app.loaded_patch.new()
    app.reg["media.a.rate"].set(-2.0)
    app.loaded_patch.new()
    assert app.reg["media.a.rate"].value == 1.0
