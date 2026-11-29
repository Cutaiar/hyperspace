"""Plan 32 T5 — the media channels in the preset: the `media` section (the
bins), the channel params, and the old `view.bmp_*` dropped with a note.
Row 394: every save is `hyperspace.preset/6` with the section and every
media value (plan 32's "/4 only when a preset uses them" is gone with the
ladder).

Rigs are test_loadable.boot / test_undo.boot (app.main's order on a tmp
home); the registry's own `MediaState` (`reg.media`) is handed a fake
resolver and opener from test_media_channels, so nothing is decoded."""

import json

import pytest
from test_loadable import boot
from test_media_channels import FakeOpener, Here

from hyperspace import loadable
from hyperspace.media.channels import CHANNELS, MediaState
from hyperspace.params import Kind, build_registry


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def save_text(r, name):
    return loadable.dumps(r.loaded_patch.document(name))


def test_channel_params_registered(rig):
    reg = rig.reg
    media = [p.id for p in reg if p.id.startswith("media.")]
    assert len(media) == 64      # eight params a channel (plan 45 V2: audio, gain)
    for c in CHANNELS:
        slot = reg[f"media.{c}.slot"]
        assert slot.kind is Kind.CONTINUOUS and slot.integer and (slot.lo, slot.hi) == (0, 15)
        assert reg[f"media.{c}.fit"].choices == ["cover", "contain", "stretch"]
        assert (reg[f"media.{c}.rate"].lo, reg[f"media.{c}.rate"].hi) == (-4.0, 4.0)
        assert (reg[f"media.{c}.pos"].lo, reg[f"media.{c}.pos"].hi) == (0.0, 1.0)
        assert (reg[f"media.{c}.jog"].lo, reg[f"media.{c}.jog"].hi) == (-1.0, 1.0)
        assert reg[f"media.{c}.loop"].choices == ["loop", "pingpong", "once"]
        assert all(reg[f"media.{c}.{k}"].modulatable
                   for k in ("slot", "fit", "rate", "pos", "jog", "loop", "audio", "gain"))
    # (plan 33 T7: `backdrop.channel` and `view.media` retired — which
    # channel each draws is the graph's wire into `backdrop.image` /
    # `pattern.media`; plan 35 T3: and `backdrop.history`, the wire into
    # `lookback.capture`)
    assert sorted(p.id for p in reg if p.id.startswith("backdrop.")) == ["backdrop.alpha"]
    assert reg["backdrop.alpha"].kind is Kind.CONTINUOUS
    views = sorted(p.id for p in reg if p.id.startswith("view.media"))
    assert views == ["view.media_alpha", "view.media_amp", "view.media_mode",
                     "view.media_rate", "view.media_scale"]
    assert reg["view.media_alpha"].label == "Media alpha"
    # of the bitmap's ids only the factory knob 7's is left, an alias
    assert [p.id for p in reg if p.id.startswith("view.bmp")] == ["view.bmp_alpha"]
    assert reg["view.bmp_alpha"].alias
    # the params write the registry's own MediaState
    reg["media.c.slot"].set(4)
    reg["media.c.fit"].set(2)
    assert reg.media.channels["c"].slot == 4 and reg.media.channels["c"].fit == 2
    assert rig.loaded_patch.media is reg.media


def test_build_registry_takes_a_media_state(rig):
    from types import SimpleNamespace

    from hyperspace.view import ViewState
    m = MediaState(Here())
    reg = build_registry(ViewState(), rig.control, SimpleNamespace(chain=rig.chain), media=m)
    assert reg.media is m
    reg["media.a.rate"].set(-2.0)
    assert m.channels["a"].rate == -2.0


def test_the_sound_params_per_channel(rig):
    """Plan 45 V2: `media.<c>.audio` (a toggle, off) and `media.<c>.gain`
    (unity, `tapers.T_MEDIA_GAIN`) on every channel — performance,
    persisted, modulatable — writing the channel's `play_audio` / `gain`."""
    from hyperspace import tapers
    m = rig.reg.media
    for c in CHANNELS:
        a, g = rig.reg[f"media.{c}.audio"], rig.reg[f"media.{c}.gain"]
        assert a.kind is Kind.TOGGLE and a.value is False
        assert g.kind is Kind.CONTINUOUS and g.value == 1.0 and g.taper is tapers.T_MEDIA_GAIN
        assert all(p.persist and p.modulatable and p.group == "media" for p in (a, g))
        a.set(True)
        g.set(0.5)
        assert m.channels[c].play_audio is True and m.channels[c].gain == 0.5
    t = tapers.T_MEDIA_GAIN
    assert t.map(t.unity) == 1.0 and t.map(0) == 0.0 and t.map(t.steps) == pytest.approx(2.0)
    assert t.unmap(t.map(t.unity)) == t.unity
    assert tapers.fmt_level(1.0) == "0.0 dB" and tapers.fmt_level(0.0) == "off"
    assert tapers.fmt_level(0.5) == "−6.0 dB" and tapers.fmt_level(2.0) == "+6.0 dB"


def test_a_loadable_without_the_sound_params_loads_them_at_their_defaults(rig):
    """No schema move (row 582): a file from before V2 names neither id and
    loads with no note, each channel's sound off at unity — even after a
    loadable patch that had them on; one that names them lands them, and the save
    holds them."""
    doc = json.loads(save_text(rig, "x"))
    assert doc["values"]["media.a.audio"] is False and doc["values"]["media.a.gain"] == 1.0
    on = json.loads(json.dumps(doc))
    on["values"]["media.a.audio"], on["values"]["media.a.gain"] = True, 0.5
    assert rig.loaded_patch.load_doc(on) == [] and rig.loaded_patch.notes == []
    assert rig.reg["media.a.audio"].value is True and rig.reg["media.a.gain"].value == 0.5
    old = json.loads(json.dumps(doc))
    for c in CHANNELS:
        del old["values"][f"media.{c}.audio"], old["values"][f"media.{c}.gain"]
    assert rig.loaded_patch.load_doc(old) == [] and rig.loaded_patch.notes == []
    assert rig.reg["media.a.audio"].value is False and rig.reg["media.a.gain"].value == 1.0
    # the same schema the build writes, whatever it is: the ids did not move it
    assert json.loads(save_text(rig, "y"))["schema"] == old["schema"]


# the effect files added after the base was written (plan 32 T7)


def test_a_media_loadable_and_one_without_are_both_six(rig):
    """Row 394: with media or without, the save is `/6`, with the bins (an
    empty section when none is assigned) and every media-family value."""
    doc = rig.loaded_patch.document("x")
    assert doc["schema"] == loadable.SAVE_SCHEMA == "hyperspace.loadable/13"
    assert doc[loadable.MEDIA_KEY] == {"channels": {}}
    rig.reg.media.assign("a", 0, "shared:loops/tunnel.mp4")
    doc = rig.loaded_patch.document("x")
    assert doc["schema"] == loadable.SAVE_SCHEMA
    assert doc[loadable.MEDIA_KEY] == {"channels": {"a": ["shared:loops/tunnel.mp4"]}}
    assert doc["values"]["media.a.slot"] == 0
    for pid, v in (("media.b.rate", 2.0), ("view.media_alpha", 0.5),
                   ("backdrop.alpha", 0.5)):
        rig.reg[pid].set(v)
        assert rig.loaded_patch.document("x")["values"][pid] == v, pid


def test_a_row_on_a_media_param_survives_the_save(rig):
    """A route, a macro subscriber or a desk row on a media-family param is
    saved with the loadable patch (`/6`, as every save)."""
    from test_loadable import put
    put(rig.home, "LFOPOS", routes=[{"source": "lfo:0", "target": "media.a.pos",
                                     "op": "push", "value": 0.2}])
    assert rig.loaded_patch.load("LFOPOS") == []
    doc = rig.loaded_patch.document("LFOPOS")
    assert doc["schema"] == loadable.SAVE_SCHEMA
    assert any(r["target"] == "media.a.pos" for r in doc["routes"])
    put(rig.home, "MACROALPHA", macros={"macro.1": {"subs": [
        {"base": "backdrop.alpha", "from": 0, "to": 1}]}})
    assert rig.loaded_patch.load("MACROALPHA") == []
    doc = rig.loaded_patch.document("MACROALPHA")
    assert doc["schema"] == loadable.SAVE_SCHEMA
    assert doc["macros"]["macro.1"]["subs"][0]["base"] == "backdrop.alpha"
    put(rig.home, "DESKALPHA", desk=[{"source": "cc:0:48", "target": "backdrop.alpha",
                                      "op": "set"}])
    assert rig.loaded_patch.load("DESKALPHA") == []
    doc = rig.loaded_patch.document("DESKALPHA")
    assert doc["schema"] == loadable.SAVE_SCHEMA
    assert any(r.get("target") == "backdrop.alpha" for r in doc["desk"])
    put(rig.home, "PLAIN", routes=[{"source": "lfo:0", "target": "camera.zoom",
                                    "op": "push", "value": 0.1}])
    assert rig.loaded_patch.load("PLAIN") == []
    assert rig.loaded_patch.document("PLAIN")["schema"] == loadable.SAVE_SCHEMA


def test_v2_and_v4_both_load(rig):
    from test_loadable import put
    put(rig.home, "OLD", values={"view.bright": 2.0})
    put(rig.home, "NEW", schema=loadable.MEDIA_SCHEMA, values={"backdrop.channel": 2},
        media={"channels": {"b": ["shared:x.png"]}})
    assert rig.loaded_patch.load("OLD") == []
    assert rig.reg["view.bright"].value == 2.0
    assert rig.loaded_patch.load("NEW") == [] and rig.loaded_patch.notes == []
    # (plan 33 T7: the retired choice is read as its wire, never an unknown
    # id — plan 35 V2: in the new ids)
    from hyperspace import graph as G
    assert G.Wire("channel.b", "backdrop.image") in rig.loaded_patch.graph.spec.wires
    assert "backdrop.channel" not in rig.reg
    assert rig.reg.media.channels["b"].bin[0] == "shared:x.png"


def test_bmp_file_dropped_with_note(rig):
    from test_loadable import put
    put(rig.home, "BMP", values={"view.bmp_file": "/x.png", "view.bmp_alpha": 0.4,
                                 "view.bright": 1.5})
    assert rig.loaded_patch.load("BMP") == []
    assert rig.loaded_patch.notes == [
        "bitmap file /x.png is no longer read: put it on a media channel"]
    assert rig.reg["view.bright"].value == 1.5
    put(rig.home, "BMP0", values={"view.bmp_file": "", "view.bmp_scale": 0.3})
    assert rig.loaded_patch.load("BMP0") == [] and rig.loaded_patch.notes == []


def test_bad_id_in_bin_is_a_note(rig):
    from test_loadable import put
    put(rig.home, "BAD", schema=loadable.MEDIA_SCHEMA,
        media={"channels": {"a": ["shared:ok.png", "nonsense", None, "local:y.png"]}})
    assert rig.loaded_patch.load("BAD") == []
    assert rig.reg.media.channels["a"].bin[:4] == ["shared:ok.png", None, None, "local:y.png"]
    assert len(rig.loaded_patch.notes) == 1 and "'nonsense'" in rig.loaded_patch.notes[0]


def test_bins_change_lights_the_dirty_dot(rig):
    rig.loaded_patch.save_as("CLEAN")
    rig.loaded_patch.load("CLEAN")
    assert not rig.lib.is_dirty("loadable")
    rig.reg.media.assign("e", 2, "local:a.png")
    assert rig.lib.is_dirty("loadable")


def test_undo_of_a_slot_change_restores_the_source(tmp_path):
    from test_undo import boot as undo_boot
    from test_undo import frames, settle
    r = undo_boot(tmp_path / "home")
    m = r.reg.media
    op = FakeOpener()
    m.resolver, m.opener = Here("shared:x.png", "shared:y.png"), op
    m.assign("a", 0, "shared:x.png")
    m.assign("a", 1, "shared:y.png")
    m.poll(1 / 60, 0.0)
    assert m.channels["a"].source.sid == "shared:x.png"
    settle(r)
    r.reg["media.a.slot"].set(1)
    settle(r)
    m.poll(1 / 60, 1.0)
    assert m.channels["a"].source.sid == "shared:y.png"
    assert r.undo.undo()
    frames(r)
    m.poll(1 / 60, 2.0)
    assert r.reg["media.a.slot"].value == 0
    assert m.channels["a"].source.sid == "shared:x.png"


def test_undo_of_a_load_puts_the_bins_back(tmp_path):
    from test_loadable import put
    from test_undo import boot as undo_boot
    from test_undo import frames, settle
    r = undo_boot(tmp_path / "home")
    m = r.reg.media
    m.assign("a", 0, "shared:before.png")
    settle(r)
    put(r.home, "NEW", schema=loadable.MEDIA_SCHEMA,
        media={"channels": {"a": ["shared:after.png"]}})
    r.loaded_patch.load("NEW")
    frames(r)
    assert m.channels["a"].bin[0] == "shared:after.png"
    assert r.undo.undo()
    frames(r)
    assert m.channels["a"].bin[0] == "shared:before.png"
    json.dumps(m.to_json())
