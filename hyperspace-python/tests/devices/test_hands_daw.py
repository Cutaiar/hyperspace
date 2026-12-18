"""The hands' DAW out: layouts, encodings, rate and hysteresis, presence and pinch notes."""

import pytest
from support.hands import hand, rig, run

from hyperspace import config, hands
from hyperspace.hands import HandSettings
from hyperspace.hands import signal as hs


def ax(r, name):
    return r.io.axis(name)


def test_the_default_layout_gives_consecutive_ccs_left_hand_first():
    s = HandSettings.from_config({"dofs": ["x", "y", "grab"], "cc": 102})
    assert [(a.name, a.channel, a.number) for a in s.axes] == [
        ("left.x", 16, 102), ("left.y", 16, 103), ("left.grab", 16, 104),
        ("right.x", 16, 105), ("right.y", 16, 106), ("right.grab", 16, 107)]
    assert [a.bipolar for a in s.axes[:3]] == [True, False, False]


def test_each_encoding_reaches_the_port_as_its_messages():
    m = hs.encode("cc14", 15, 5, 0x1234)
    assert [(x.control, x.value) for x in m] == [(5, 0x1234 >> 7), (37, 0x1234 & 0x7F)]
    assert hs.encode("pitch", 3, 0, 8192)[0].pitch == 0
    assert hs.encode("pitch", 3, 0, 16383)[0].pitch == 8191
    p = hs.encode("pressure", 2, 0, 99)[0]
    assert (p.type, p.channel, p.value) == ("aftertouch", 2, 99)
    assert hs.encode("off", 0, 0, 1) == []
    assert hs.valid("cc14", 40) and not hs.valid("cc14", 31) and not hs.valid("cc", 127)

    r = rig()
    ax_ = r.s.axes
    ax_[ax(r, "right.x")].out, ax_[ax(r, "right.x")].number = "cc14", 1
    ax_[ax(r, "right.y")].out, ax_[ax(r, "right.y")].channel = "pitch", 2
    ax_[ax(r, "right.z")].out, ax_[ax(r, "right.z")].channel = "pressure", 3
    for name in ("right.roll", "right.pitch", "right.yaw"):
        ax_[ax(r, name)].out = "off"
    msgs = run(r, 1, hand(pos=(100.0, 225.0, 100.0)))[1:]      # past the presence note
    kinds = sorted((m.type, m.channel) for m in msgs)
    assert kinds == [("aftertouch", 2), ("control_change", 15), ("control_change", 15),
                     ("pitchwheel", 1)]
    bend = next(m for m in msgs if m.type == "pitchwheel")
    assert bend.pitch == pytest.approx(0, abs=2)                  # y mid-range: centred

    s = HandSettings.from_config({})
    a, b = s.axes[0], s.axes[1]
    a.out, a.number = "cc14", 40
    assert "0–31" in hands.conflicts(s)[a.name]
    a.out, a.number, a.channel = "cc14", 4, 16
    b.out, b.number, b.channel = "cc", 36, 16                # a's LSB
    assert "left.x" in hands.conflicts(s)[b.name]
    a.out = b.out = "pitch"
    assert hands.conflicts(s)[b.name]                        # one bend per channel
    b.channel = 15
    assert hands.conflicts(s) == {}


def test_bad_layouts_and_pinch_notes_are_refused():
    with pytest.raises(ValueError, match="unknown"):
        HandSettings.from_config({"dofs": ["x", "wiggle"]})
    with pytest.raises(ValueError, match="past 127"):
        HandSettings.from_config({"cc": 120})
    with pytest.raises(ValueError, match="past 127"):
        HandSettings.from_config({"pinch_note": 125})
    with pytest.raises(ValueError, match="collide"):
        HandSettings.from_config({"pinch_note": 118})      # 118–125 straddles presence 120–121


def test_only_a_change_is_sent_rate_limited_with_hysteresis():
    r = rig()
    run(r, 1, hand())
    assert run(r, 5, hand()) == []
    assert run(r, 3, fresh=False) == []              # no new tracking frame: hold
    msgs = run(r, 1, hand(pos=(0.0, 300.0, 0.0)))
    assert [(m.control, m.value) for m in msgs] == [(109, round(200 / 250 * 127))]

    last, edge = 64, 64.5 / 127
    for wobble in (-0.2, 0.2, -0.1, 0.3):
        last = hs.quantize(edge + wobble / 127, last, 0.35)
        assert last == 64
    assert hs.quantize(65.0 / 127, last, 0.35) == 65
    assert hs.quantize(1.0, None, 3, 16383) == 16383

    r = rig()
    r.s.rate = 10                                     # 10/s: one per 6 frames at 60 fps
    k = ax(r, "right.y")
    sent = []
    for j in range(60):                               # a 1 s sweep up
        sent += [m for m in run(r, 1, hand(pos=(0.0, 100 + 250 * j / 59, 0.0)))
                 if m.type == "control_change" and m.control == 109]
    assert 9 <= len(sent) <= 11
    run(r, 12, hand(pos=(0.0, 350.0, 0.0)))
    assert r.io.state[k].q == 127


def test_a_hand_entering_sends_presence_then_its_axes_and_a_pinch_its_note():
    r = rig()
    msgs = run(r, 1, hand("right", pos=(220.0, 350.0, 0.0)))
    assert (msgs[0].type, msgs[0].note, msgs[0].channel) == ("note_on", 121, 15)
    ccs = {m.control: m.value for m in msgs if m.type == "control_change"}
    assert set(ccs) == set(range(108, 114))          # only the right hand's six
    assert ccs[108] == 127 and ccs[109] == 127       # x, y at the top of their ranges
    assert ccs[111] == 64                            # roll 0 sits mid-range
    assert r.io.out.sent == msgs

    r = rig()
    open_hand = lambda: hand(tips=(60.0, 60.0, 60.0, 60.0), palm_w=100.0)
    # thumb to index only
    pinched = lambda: hand(tips=(10.0, 60.0, 60.0, 60.0), palm_w=100.0)
    run(r, 2, open_hand())
    assert r.io.lanes()[14:22] == [0.0] * 8
    msgs = run(r, 2, pinched())
    on = [m for m in msgs if m.type == "note_on"]
    assert len(on) == 1 and on[0].note == 104          # right index = 100 + 4
    assert r.io.gates["right"]["index"].on
    assert r.io.lanes()[18] == 1.0                     # R ind: 14 + 4
    off = [m for m in run(r, 2, open_hand()) if m.type == "note_off"]
    assert len(off) == 1 and off[0].note == 104
    assert not r.io.gates["right"]["index"].on


def test_the_daw_sink_comes_through_the_list_and_only_where_the_hands_are_on(tmp_path):
    raw = [{"role": "leap", "kind": "hands", "enabled": True, "out": "My DAW"}]
    entries, problems, _ = config.listed_devices(raw, tmp_path)
    assert not problems
    daw = next(e for e in entries if e["role"] == config.DAW_ROLE)
    assert daw["port"] == "My DAW" and daw["carries"] == "leap" and daw["enabled"]
    p = tmp_path / "config.toml"
    p.write_text('[[devices]]\nrole = "leap"\nkind = "hands"\nenabled = true\nout = "My DAW"\n')
    assert next(e for e in config.devices(config.read_toml(p)) if e["role"] == config.DAW_ROLE) == daw

    raw = [{"role": "leap", "kind": "hands", "enabled": False, "out": "My DAW"}]
    assert not any(e["role"] == config.DAW_ROLE for e in config.listed_devices(raw, tmp_path)[0])
    on = config.listed_devices(raw, tmp_path, {"leap": True})[0]
    assert any(e["role"] == config.DAW_ROLE for e in on)
    raw = [{"role": "leap", "kind": "hands", "enabled": True, "out": "My DAW"}]
    off = config.listed_devices(raw, tmp_path, {"leap": False})[0]
    assert not any(e["role"] == config.DAW_ROLE for e in off)
