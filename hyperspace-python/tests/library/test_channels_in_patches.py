"""A media channel is a patch's own node: a group holds it, a saved patch
carries it with its bin under the lowest letter, and a spawn lands it at
the host's next free letter with its bin and its params."""

from support.graph_groups import rig, spawned, wires  # noqa: F401
from support.patches import parts
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graph as G
from hyperspace import graphview, patches
from hyperspace.media_tex import MediaTextures, _Slot
from hyperspace.patches import Host, spawn

CLIP = "shared:loops/tunnel.mp4"


def _doc():
    return {"graph": {"frame": "wired",
                      "nodes": [{"kind": "channel", "channel": "a"}],
                      "wires": [{"from": "channel.c", "to": "backdrop.image"},
                                {"from": "scene", "to": "backdrop.scene"},
                                {"from": "backdrop", "to": "output.all.image"}]},
            "values": {"media.c.rate": -2.0, "media.a.rate": 1.0, "backdrop.alpha": 0.5},
            "layout": {"render:channel.c": [300, 100], "render:backdrop": [560, 100]}}


def test_a_channel_is_the_patchs_own_node_no_lock_and_groupable():
    assert "channel" not in patches.FIXTURE_KINDS and "channel" in patches.MAY_HOLD
    assert patches.held_words("channel.c") is None
    spec, table, *_ = parts(_doc())
    members, refused = patches.select(spec, table, ["render:channel.c", "render:backdrop"])
    assert refused == [] and set(members.render) == {"channel.c", "backdrop"}


def test_lift_carries_a_member_channels_bin_under_the_lowest_letter():
    bins = {"a": ["shared:a.png"], "c": [None, CLIP, None]}
    doc, refused = patches.lift(*parts(_doc()), ["render:channel.c", "render:backdrop"], bins)
    assert refused == []
    assert {"kind": "channel", "channel": "a"} in doc["nodes"]
    assert {"from": "channel.a", "to": "backdrop.image"} in doc["wires"]
    assert doc["values"]["media.a.rate"] == -2.0 and "media.c.rate" not in doc["values"]
    assert doc[patches.MEDIA] == {"channels": {"a": [None, CLIP]}}
    assert "render:channel.a" in doc["layout"]
    assert patches.check({**doc, "name": "x"}) == []


def test_a_spawn_lands_a_channel_at_the_hosts_next_letter_with_its_bin():
    doc, _ = patches.lift(*parts(_doc()), ["render:channel.c", "render:backdrop"],
                          {"c": [CLIP]})
    landing = spawn(doc, Host(names=frozenset({"channel.a", "channel.b", "backdrop"})))
    assert landing.refusal is None
    assert landing.renames == {"channel.a": "channel.c", "backdrop": "backdrop.2"}
    assert {"kind": "channel", "channel": "c"} in landing.nodes
    assert {"from": "channel.c", "to": "backdrop.2.image"} in landing.wires
    assert landing.values["media.c.rate"] == -2.0
    assert landing.bins == {"c": [CLIP]}
    alone = spawn(doc, Host(names=frozenset()))
    assert alone.renames == {} and alone.bins == {"a": [CLIP]}


def test_a_spawn_with_no_letter_left_is_refused_whole():
    doc, _ = patches.lift(*parts(_doc()), ["render:channel.c"], {})
    full = frozenset(G.channel_name(c) for c in G.MEDIA_CHANNELS)
    landing = spawn(doc, Host(names=full))
    assert landing.full == ("channel.a",) and "every letter" in landing.refusal


def test_check_refuses_a_bin_of_no_member_and_a_bin_too_long():
    doc, _ = patches.lift(*parts(_doc()), ["render:channel.c"], {"c": [CLIP]})
    doc["name"] = "x"
    assert patches.check({**doc, "media": {"channels": {"b": [CLIP]}}}) == [
        "media: channel.b is no member"]
    assert patches.check({**doc, "media": {"channels": {"a": [CLIP] * 17}}}) == [
        "media: channel.a's bin is not 16 source ids at most"]
    assert patches.check({**doc, "media": []}) == ["media is not a map of channels"]


def test_a_spawned_channel_lands_its_bin_in_the_host(rig):  # noqa: F811
    doc, _ = patches.lift(*parts(_doc()), ["render:channel.c", "render:backdrop"],
                          {"c": [CLIP]})
    doc["name"] = "clip under"
    rig.lib.save_patch(doc)
    media = rig.reg.media
    assert list(media.channels) == ["a"]          # the shell's startup patch's one
    spawned(rig, "clip-under")
    assert list(media.channels) == ["a", "b"]
    assert media.channels["b"].bin[0] == CLIP and rig.reg["media.b.rate"].value == -2.0
    assert ("channel.b", "backdrop.image") in wires(rig)


def test_the_canvas_marks_no_channel_outside_the_patch():
    n = graphview.VNode("render:channel.a", "channel", "Channel A")
    assert not graphview.outside(n)


class _Res:
    def __init__(self):
        self.released = False

    def release(self):
        self.released = True


def test_media_textures_keep_only_the_channels_the_patch_has():
    mt = MediaTextures.__new__(MediaTextures)
    a, b = _Slot(tex=_Res()), _Slot(tex=_Res(), fbo=_Res())
    mt._slots, mt._previews, mt._shown = {"a": a, "b": b}, {"b": _Slot(tex=_Res())}, {"b": 1}
    gone = mt._previews["b"]
    mt.keep("a")
    assert list(mt._slots) == ["a"] and mt._previews == {} and mt._shown == {}
    assert b.tex.released and b.fbo.released and gone.tex.released and not a.tex.released
