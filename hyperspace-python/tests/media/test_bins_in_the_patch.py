"""The channels' bins, saved in and loaded from the patch."""

from __future__ import annotations

import json

import pytest
from support.loadable import boot, have_channels, have_pattern, put
from support.media_channels import EIGHT, FakeOpener, Here
from support.undo import boot as undo_boot
from support.undo import frames, settle

from hyperspace import loadable
from hyperspace.media.channels import FITS, MediaState


def state(*files, **kw):
    op = FakeOpener(**kw)
    return MediaState(Here(*files), opener=op, letters=EIGHT), op


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def test_each_channel_held_has_a_bin_of_sixteen():
    assert FITS == ("cover", "contain", "stretch")
    m, _ = state()
    assert list(m.channels) == list(EIGHT)
    for name, ch in m.channels.items():
        assert ch.name == name and ch.bin == [None] * 16
        assert ch.source is None and ch.transport is None


def test_the_bins_section_round_trips_and_each_bad_thing_is_a_note():
    m, _ = state()
    m.assign("a", 0, "shared:loops/tunnel.mp4")
    m.assign("a", 2, "camera:FaceTime HD Camera")
    m.assign("h", 15, "local:x.png")
    doc = m.to_json()
    assert doc == {"channels": {"a": ["shared:loops/tunnel.mp4", None,
                                      "camera:FaceTime HD Camera"],
                                "h": [None] * 15 + ["local:x.png"]}}
    n, _ = state()
    assert n.from_json(doc) == []
    assert n.to_json() == doc
    notes = n.from_json({"channels": {"a": ["nope", "shared:ok.png", 3],
                                      "zz": ["shared:x.png"],
                                      "b": ["shared:b.png"] * 17}})
    assert n.channels["a"].bin[:3] == [None, "shared:ok.png", None]
    assert n.channels["b"].bin == ["shared:b.png"] * 16
    assert n.channels["h"].bin == [None] * 16   # a load replaces every bin
    assert len(notes) == 4 and any("'nope'" in s for s in notes)
    assert n.from_json({}) == [] and n.to_json() == {"channels": {}}


def test_a_saved_patch_loads_its_bins_back_and_one_without_them_empties_every_bin(rig):
    media = rig.reg.media
    have_pattern(rig)                   # (its media layer's alpha, `pattern.1.media_alpha`)
    have_channels(rig, "ab")
    assert rig.loaded_patch.document("x")[loadable.MEDIA_KEY] == {"channels": {}}
    media.assign("a", 0, "shared:loops/tunnel.mp4")
    doc = rig.loaded_patch.document("x")
    assert doc[loadable.MEDIA_KEY] == {"channels": {"a": ["shared:loops/tunnel.mp4"]}}
    assert doc["values"]["channel.a.slot"] == 0
    for pid, v in (("channel.b.rate", 2.0), ("pattern.1.media_alpha", 0.5)):
        rig.reg[pid].set(v)
        assert rig.loaded_patch.document("x")["values"][pid] == v, pid
    media.assign("a", 2, "local:x.png")
    rig.reg["channel.a.slot"].set(2)
    doc = rig.loaded_patch.document("x")
    assert doc[loadable.MEDIA_KEY] == media.to_json() != {"channels": {}}
    assert doc["values"]["channel.a.slot"] == 2
    saved = media.to_json()
    rig.loaded_patch.save_as("BINS")
    media.from_json({})
    rig.reg["channel.a.slot"].set(0)
    assert media.to_json() == {"channels": {}}
    assert rig.loaded_patch.load("BINS") == []
    assert media.to_json() == saved
    assert rig.reg["channel.a.slot"].value == 2
    put(rig.home, "NOBINS")
    assert rig.loaded_patch.load("NOBINS") == []
    assert media.to_json() == {"channels": {}}
    assert all(ch.bin == [None] * 16 for ch in media.channels.values())


def test_a_bad_entry_in_a_saved_bin_is_one_note_and_the_rest_loads(rig):
    put(rig.home, "BAD", schema="hyperspace.preset/4",
        media={"channels": {"a": ["shared:ok.png", "nonsense", None, "local:y.png"]}})
    assert rig.loaded_patch.load("BAD") == []
    assert rig.reg.media.channels["a"].bin[:4] == ["shared:ok.png", None, None, "local:y.png"]
    assert len(rig.loaded_patch.notes) == 1 and "'nonsense'" in rig.loaded_patch.notes[0]


def test_editing_a_bin_marks_the_patch_unsaved(rig):
    have_channels(rig, "e")
    rig.loaded_patch.save_as("CLEAN")
    rig.loaded_patch.load("CLEAN")
    assert not rig.lib.is_dirty("loadable")
    rig.reg.media.assign("e", 2, "local:a.png")
    assert rig.lib.is_dirty("loadable")


def test_undoing_a_load_puts_the_bins_back(tmp_path):
    r = undo_boot(tmp_path / "home")
    have_channels(r, "a")
    m = r.reg.media
    m.assign("a", 0, "shared:before.png")
    settle(r)
    put(r.home, "NEW", schema="hyperspace.preset/4",
        media={"channels": {"a": ["shared:after.png"]}})
    r.loaded_patch.load("NEW")
    frames(r)
    assert m.channels["a"].bin[0] == "shared:after.png"
    assert r.undo.undo()
    frames(r)
    assert m.channels["a"].bin[0] == "shared:before.png"
    json.dumps(m.to_json())
