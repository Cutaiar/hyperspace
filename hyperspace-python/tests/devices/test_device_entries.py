"""A device entry, checked as the device registry's are (`deviceentry.checked`):
a bad role or kind drops it, a bad value is a note and its default stands, a
kind's own keys are filled from its defaults, and an enabled hands entry's
DAW out is a `midi-out` sink after it."""

from hyperspace import deviceentry


def test_each_entry_is_checked_and_filled_from_its_kinds_defaults(tmp_path, capsys):
    got, problems, notes = deviceentry.checked([
        {"role": "apc40", "kind": "midi"},
        {"role": "leap", "kind": "hands", "dofs": ["x"], "calibration": "c.json"},
        {"role": "phone", "kind": "osc", "host": "0.0.0.0", "enabled": "yes"},
        {"role": "x:y", "kind": "midi"},
        {"kind": "midi"},
        {"role": "apc40", "kind": "midi"},
        {"role": "pad2"},
        {"role": "pad2", "kind": 3}], tmp_path)
    # (the enabled hands' default DAW out becomes a midi-out sink after them)
    assert [(e["role"], e["kind"], e["enabled"]) for e in got] == [
        ("apc40", "midi", True), ("leap", "hands", True), ("hands-daw", "midi-out", True),
        ("phone", "osc", True)]
    assert got[0]["port"] is None and got[0]["profile"] == "apc40"
    assert got[1]["dofs"] == ["x"] and got[1]["calibration"] == str(tmp_path / "c.json")
    assert got[3] == {"role": "phone", "kind": "osc", "enabled": True, "host": "0.0.0.0"}
    assert problems == [
        "devices: entry 4: role = 'x:y' is not a name without ':' — dropped",
        "devices: entry 5: role = None is not a name without ':' — dropped",
        "devices: entry 6: role 'apc40' is listed twice — the second dropped",
        "devices: entry 7: (pad2) kind = None is not a kind — dropped",
        "devices: entry 8: (pad2) kind = 3 is not a kind — dropped",
    ]
    assert notes == ["devices: entry 3: (phone) enabled = 'yes' is not true or false — true"]


def test_a_kinds_defaults_fill_what_its_entry_leaves_out(tmp_path):
    (pad, midi, bridge, analyzer), _, _ = deviceentry.checked([
        {"role": "pad", "kind": "gamepad"}, {"role": "apc40", "kind": "midi"},
        {"role": "bridge", "kind": "bridge", "enabled": False},
        {"role": "kick", "kind": "analyzer", "source": "audio"}], tmp_path)
    assert pad == {"role": "pad", "kind": "gamepad", "enabled": True, "usb": True,
                   "hid": True, "controller": "any"}
    assert midi == {"role": "apc40", "kind": "midi", "enabled": True, "port": None,
                    "profile": "apc40"}
    assert bridge["send"] == ["lane@analyzer:*"] and bridge["in_lanes"] == 16
    assert analyzer == {"role": "kick", "kind": "analyzer", "enabled": True,
                        "source": "audio", "taps": [[1, 1.0]], "name": ""}


def test_an_enabled_hands_entrys_out_is_a_midi_out_sink_after_it(tmp_path):
    leap, daw = deviceentry.checked([{"role": "leap", "kind": "hands", "tape": "t.json"}],
                                    tmp_path)[0]
    assert leap["tape"] == str(tmp_path / "t.json")
    assert daw == {"role": "hands-daw", "kind": "midi-out", "enabled": True,
                   **deviceentry.MIDI_OUT, "port": "Hyperspace Hands", "carries": "leap"}
    got = deviceentry.checked([{"role": "leap", "kind": "hands", "out": "IAC Bus 2"}], tmp_path)[0]
    assert got[1]["port"] == "IAC Bus 2"
    # out = "": no DAW out at all; the hands off: none either
    for entry in ({"role": "leap", "kind": "hands", "out": ""},
                  {"role": "leap", "kind": "hands", "enabled": False, "out": "IAC"}):
        assert "hands-daw" not in {e["role"] for e in deviceentry.checked([entry], tmp_path)[0]}
    # entries that carry the hands themselves keep their own sink
    got = deviceentry.checked([{"role": "leap", "kind": "hands"},
                               {"role": "daw", "kind": "midi-out", "port": "Bus", "carries": "leap"}],
                              tmp_path)[0]
    assert [e["role"] for e in got] == ["leap", "daw"]


def test_a_gamepad_entry_checks_its_keys(tmp_path):
    (pad,), _, notes = deviceentry.checked([{"role": "pad", "kind": "gamepad", "hid": "false",
                                             "controller": "wiimote", "player": 9}], tmp_path)
    assert pad["hid"] is True and pad["controller"] == "any" and "player" not in pad
    said = " ".join(notes)
    assert "hid = 'false'" in said and "wiimote" in said and "player = 9" in said
