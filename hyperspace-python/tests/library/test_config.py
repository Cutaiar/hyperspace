"""config.toml: defaults, bad values, the library path, the devices list."""

import pytest

from hyperspace import config
from hyperspace.hands import core as hc


def test_a_config_that_will_not_parse_is_the_defaults_with_the_error_said(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("[output\nmonitor = 1\n")
    cfg = config.load(p)
    assert cfg["error"].startswith("config:")
    assert cfg["midi"]["enabled"] is True and cfg["output"] == config.DEFAULTS["output"]
    p.write_text("[output]\nmonitor = 1\n")
    assert "error" not in config.load(p)

    # a scalar where a table belongs: every section is guarded, each bad one is named
    p.write_text("trackpad = true\noutput = 3\n[library]\npath = \"lib\"\n")
    cfg = config.load(p)
    assert cfg["trackpad"] == config.DEFAULTS["trackpad"]
    assert cfg["output"] == config.DEFAULTS["output"]
    assert cfg["library"]["path"] == str((tmp_path / "lib").resolve())   # the good section lands
    assert "[trackpad] must be a table" in cfg["error"]
    assert "[output] must be a table" in cfg["error"]
    assert cfg["error"].startswith("config:")


@pytest.mark.parametrize("text, what", [
    ("[overlay]\non_start = true\n", "[overlay]"),
    ("[midi]\nenabled = false\n", "[midi]"),
    ('[gamepad]\nusb = false\n[hands]\nenabled = true\n', "[gamepad], [hands]"),
    ("[[bridge]]\nenabled = true\n", "[bridge]"),
    ('[library]\npath = ""\ngit = true\n', "[library] git"),
    ("[[output.screens]]\nhands = false\n", "[[output.screens]] hands"),
])
def test_an_older_form_is_refused_whole_and_left_as_it_is(tmp_path, capsys, text, what):
    p = tmp_path / "config.toml"
    p.write_text(f'[output]\nmonitor = 2\n{text}')
    cfg = config.load(p)
    assert cfg["error"] == config.MIGRATE_WORDS.format(path=p, what=what)
    assert "tools/migrate_library.py" in cfg["error"]
    assert cfg["output"] == config.DEFAULTS["output"]           # the defaults, not a part of it
    assert [e["role"] for e in config.devices(cfg)] == ["pad", "apc40", "leap", "bridge",
                                                         "analyzer"]
    assert "device_seed" not in cfg                             # it seeds nothing
    assert p.read_text() == f'[output]\nmonitor = 2\n{text}'
    assert cfg["error"] in capsys.readouterr().err
    assert config.read_devices(p) == ([], [cfg["error"]])


def test_every_key_has_a_default_and_a_file_overrides_it(tmp_path, capsys):
    p = tmp_path / "config.toml"
    cfg = config.load(p)
    assert cfg["output"] == config.DEFAULTS["output"]
    assert "overlay" not in cfg
    p.write_text("[output]\nmonitor = 1\nbg = 0.5\n")
    cfg = config.load(p)
    assert cfg["output"]["monitor"] == 1 and cfg["output"]["bg"] == 0.5
    assert cfg["output"]["alpha"] == 1.0                       # the defaults fill the rest

    # no screens list is one output from the scalar keys
    for text in ("", "[output]\nmonitor = 1\nfullscreen = true\n"):
        p.write_text(text)
        cfg = config.load(p)
        assert "screens" not in cfg["output"] and "notes" not in cfg
        oc = cfg["output"]
        assert config.screens(cfg) == [{**config.SCREEN, "monitor": oc["monitor"],
                                        "fullscreen": oc["fullscreen"]}]
    assert config.screens(config.load(p))[0]["monitor"] == 1
    assert config.load(tmp_path / "none.toml")["output"] == config.DEFAULTS["output"]
    assert config.screens({}) == [config.SCREEN]                  # any cfg, never empty
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("text, read, want, notes", [
    ('[output]\nkeep_awake = "no"\n', lambda c: c["output"]["keep_awake"], True,
     ["config: [output] keep_awake = 'no' is not true or false — the Mac is kept awake"]),
    (None, lambda c: c["output"]["keep_awake"], True, None),
    (("[[output.screens]]\ndim = 0.0\n[[output.screens]]\ndim = 0.05\n"
      "[[output.screens]]\ndim = 3\n[[output.screens]]\ndim = 0.1\n"),
     lambda c: [s["dim"] for s in config.screens(c)], [0.1, 0.1, 1.0, 0.1],
     ["config: [[output.screens]] output 1: dim = 0 would launch it black — 0.1",
      "config: [[output.screens]] output 2: dim = 0.05 would launch it black — 0.1"]),
    ('[output]\nbg = "x"\nalpha = true\n',
     lambda c: (c["output"]["bg"], c["output"]["alpha"]), (0.0, 1.0),
     ["config: [output] bg = 'x' is not a number — 0.0",
      "config: [output] alpha = True is not a number — 1.0"]),
    ("[output]\nbg = 0.5\nalpha = 1\n",
     lambda c: (c["output"]["bg"], c["output"]["alpha"]), (0.5, 1), None),
    (None, lambda c: c["launch"]["opens"], "startup", None),
    ('[launch]\nopens = "screen"\n', lambda c: c["launch"]["opens"], "screen", None),
    ('[launch]\nopens = "newest"\n', lambda c: c["launch"]["opens"], "startup",
     [("config: [launch] opens = 'newest' is not one of startup, latest, screen — "
       "a launch opens the startup patch")]),
])
def test_a_bad_scalar_value_becomes_its_default_with_a_note(tmp_path, text, read, want, notes):
    p = tmp_path / "config.toml"
    if text is not None:
        p.write_text(text)
    cfg = config.load(p)
    assert read(cfg) == want
    if notes is None:
        assert "notes" not in cfg
    else:
        assert cfg["notes"] == notes


def test_the_screens_list_is_checked_entry_by_entry(tmp_path, capsys):
    # a screen that is neither a number nor a name is -1, said once
    p = tmp_path / "config.toml"
    p.write_text('[output]\nmonitor = "MStar #2"\ncontrol_monitor = [1]\nbg = 0.3\n')
    cfg = config.load(p)
    assert cfg["output"]["monitor"] == "MStar #2" and cfg["output"]["control_monitor"] == -1
    assert cfg["output"]["bg"] == 0.3
    assert cfg["notes"] == [
        "config: [output] control_monitor = [1] is not a screen index — using the last position",
    ]
    err = capsys.readouterr().err
    assert all(n in err for n in cfg["notes"]) and "error" not in cfg
    p.write_text("[output]\nmonitor = nan\ncontrol_monitor = inf\n")
    cfg = config.load(p)
    assert cfg["output"]["monitor"] == cfg["output"]["control_monitor"] == -1
    assert len(cfg["notes"]) == 2
    capsys.readouterr()
    for text, want in (("monitor = 1\ncontrol_monitor = 0", (1, 0)), ('monitor = "1"', (1, -1)),
                       ("monitor = 2.0\ncontrol_monitor = -5", (2, -1)), ("monitor = 99", (99, -1))):
        p.write_text(f"[output]\n{text}\n")
        cfg = config.load(p)
        assert (cfg["output"]["monitor"], cfg["output"]["control_monitor"]) == want, text
        assert type(cfg["output"]["monitor"]) is int and "notes" not in cfg
    assert capsys.readouterr().err == ""

    # a screens list wins over the scalar keys with a note
    p.write_text('[output]\nmonitor = 0\nfullscreen = false\nbg = 0.4\n'
                 '[[output.screens]]\nname = "glass"\nmonitor = 1\nfullscreen = true\n'
                 '[[output.screens]]\nname = "projector"\nmonitor = 2\npicture = true\n'
                 'through = true\ndim = 0.6\n')
    cfg = config.load(p)
    oc = cfg["output"]
    glass, proj = config.screens(cfg)
    assert glass == {**config.SCREEN, "name": "glass", "monitor": 1, "fullscreen": True}
    assert proj == {**config.SCREEN, "name": "projector", "monitor": 2, "dim": 0.6}
    # output 1's entry is what the first window's readers see
    assert (oc["monitor"], oc["fullscreen"], oc["bg"]) == (1, True, 0.4)
    assert cfg["notes"] == [config.THROUGH_IS_WIRING.format(n=2),
                            ("config: [[output.screens]] is listed, so [output] monitor and "
                             "fullscreen are ignored — output 1's entry says")]
    assert capsys.readouterr().err.strip().splitlines() == cfg["notes"]
    # no scalar keys in the file: nothing to say
    p.write_text('[[output.screens]]\nmonitor = 1\n[[output.screens]]\nmonitor = -1\n')
    cfg = config.load(p)
    assert "notes" not in cfg and len(config.screens(cfg)) == 2
    # every key checked: a wrong kind is the default, with a note, never a dead launch
    p.write_text('[[output.screens]]\nmonitor = [1]\nfullscreen = "yes"\npicture = 1\n'
                 'dim = "x"\nmonitr = 2\nname = 7\n')
    cfg = config.load(p)
    (one,) = config.screens(cfg)
    assert one == {**config.SCREEN, "name": "7"}
    assert len(cfg["notes"]) == 5 and all("output 1:" in n for n in cfg["notes"])
    assert "unknown key 'monitr'" in cfg["notes"][0]

    # outputs past four drop with a note
    p.write_text("".join(f'[[output.screens]]\nname = "s{k}"\n' for k in range(6)))
    cfg = config.load(p)
    assert [s["name"] for s in config.screens(cfg)] == ["s0", "s1", "s2", "s3"]
    assert cfg["notes"] == [("config: [[output.screens]] lists 6 outputs, 4 at most — "
                            "output 5 on dropped")]
    # an entry that is not a table is dropped, and an empty or non-list
    # `screens` is one output as [output] says
    p.write_text('[output]\nscreens = [{monitor = 1}, 3]\n')
    cfg = config.load(p)
    assert [s["monitor"] for s in config.screens(cfg)] == [1]
    assert cfg["notes"] == ["config: [[output.screens]] entry 2 is not a table (3) — dropped"]
    for text in ("screens = []", "screens = 3"):
        p.write_text(f"[output]\nmonitor = 1\n{text}\n")
        cfg = config.load(p)
        assert "screens" not in cfg["output"] and cfg["output"]["monitor"] == 1
        assert len(cfg["notes"]) == 1 and "one output, as [output] says" in cfg["notes"][0]

    # a monitor named in a list is kept for the launch
    p.write_text('[[output.screens]]\nmonitor = "MStar #1"\n'
                 '[[output.screens]]\nmonitor = "MStar #2"\n[[output.screens]]\nmonitor = 1\n')
    cfg = config.load(p)
    assert [s["monitor"] for s in config.screens(cfg)] == ["MStar #1", "MStar #2", 1]
    assert cfg["output"]["monitor"] == "MStar #1" and "notes" not in cfg


@pytest.mark.parametrize("value, rel, shown", [
    ('"~/Dropbox/Hyperspace"', "me/Dropbox/Hyperspace", None),
    ('"../shared"', "shared", None),
    ('"{tmp}/abs"', "abs", None),
    ("true", None, True),
    ("1", None, 1),
    ('["a"]', None, ["a"]),
])
def test_the_library_path_is_resolved_to_an_absolute_path(tmp_path, monkeypatch, capsys,
                                                          value, rel, shown):
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    p = tmp_path / "home" / "config.toml"
    p.parent.mkdir()
    p.write_text(f"[library]\npath = {value.format(tmp=tmp_path)}\n")
    cfg = config.load(p)
    if rel is not None:
        assert cfg["library"]["path"] == str((tmp_path / rel).resolve())
        assert "notes" not in cfg
    else:
        assert cfg["library"]["path"] == ""
        assert cfg["notes"] == [(f"config: [library] path = {shown!r} is not text "
                                "— the library stays in the home")]
        assert "[library] path" in capsys.readouterr().err


def test_laptop_reads_an_environment_config_as_one_plain_window(tmp_path, capsys):
    p = tmp_path / "config.toml"
    p.write_text('[output]\noverlay = true\non_start = true\ncontrol_monitor = 1\n'
                 '[[output.screens]]\nname = "glass"\nmonitor = 1\nfullscreen = true\n'
                 'syphon = "Glass"\n'
                 '[[output.screens]]\nname = "projector"\nmonitor = 2\nfullscreen = true\n')
    cfg = config.load(p)
    capsys.readouterr()
    config.laptop(cfg)
    oc = cfg["output"]
    (one,) = config.screens(cfg)
    assert one == {**config.SCREEN, "name": "glass", "syphon": "Glass"}
    assert (oc["monitor"], oc["control_monitor"], oc["fullscreen"], oc["on_start"]) \
        == (-1, -1, False, False)
    assert oc["overlay"] is True                       # T can still float it
    assert cfg["notes"][-1] == config.LAPTOP_NOTE
    assert capsys.readouterr().err.strip() == config.LAPTOP_NOTE
    # no list: the scalar keys alone; any cfg, never a dead launch
    p.write_text('[output]\nmonitor = 1\nfullscreen = true\n')
    cfg = config.load(p)
    config.laptop(cfg)
    assert config.screens(cfg) == [config.SCREEN] and "screens" not in cfg["output"]
    for odd in ({}, {"output": 3}):
        config.laptop(odd)
        assert config.screens(odd) == [config.SCREEN]


def test_the_devices_list_is_checked_per_entry(tmp_path, capsys):
    p = tmp_path / "config.toml"
    p.write_text(
        '[[devices]]\nrole = "apc40"\nkind = "midi"\n'
        '[[devices]]\nrole = "leap"\nkind = "hands"\ndofs = ["x"]\ncalibration = "c.json"\n'
        '[[devices]]\nrole = "phone"\nkind = "osc"\nhost = "0.0.0.0"\nenabled = "yes"\n'
        '[[devices]]\nrole = "x:y"\nkind = "midi"\n'
        '[[devices]]\nkind = "midi"\n'
        '[[devices]]\nrole = "apc40"\nkind = "midi"\n'
        '[[devices]]\nrole = "pad2"\n'
        '[[devices]]\nrole = "pad2"\nkind = 3\n')
    cfg = config.load(p)
    got = config.devices(cfg)
    # (the enabled hands' default DAW out becomes a midi-out sink after them)
    assert [(e["role"], e["kind"], e["enabled"]) for e in got] == [
        ("apc40", "midi", True), ("leap", "hands", True), ("hands-daw", "midi-out", True),
        ("phone", "osc", True)]
    # the defaults fill the entry's missing keys
    assert got[0]["port"] is None and got[0]["profile"] == "apc40"
    assert got[1]["dofs"] == ["x"] and got[1]["calibration"] == str(tmp_path / "c.json")
    assert got[3] == {"role": "phone", "kind": "osc", "enabled": True, "host": "0.0.0.0"}
    assert cfg["midi"]["port"] is None and cfg["midi"]["enabled"] is True
    # the hands setup reads the first hands entry itself: no folded copy
    hands = config.hands_entry(cfg)
    assert hands["dofs"] == ["x"] and hands["enabled"] is True and "hands" not in cfg
    assert hands["calibration"] == str(tmp_path / "c.json")
    assert cfg["gamepad"]["enabled"] is False and cfg["bridge"]["enabled"] is False
    assert cfg["problems"] == [
        "config: [[devices]] entry 4: role = 'x:y' is not a name without ':' — dropped",
        "config: [[devices]] entry 5: role = None is not a name without ':' — dropped",
        "config: [[devices]] entry 6: role 'apc40' is listed twice — the second dropped",
        "config: [[devices]] entry 7: (pad2) kind = None is not a kind — dropped",
        "config: [[devices]] entry 8: (pad2) kind = 3 is not a kind — dropped",
    ]
    assert cfg["notes"] == [
        "config: [[devices]] entry 3: (phone) enabled = 'yes' is not true or false — true",
        *cfg["problems"],
    ]
    assert "error" not in cfg
    err = capsys.readouterr().err
    assert all(n in err for n in cfg["notes"])
    # `devices = 3`, or an entry that is not a table: a problem, the rest stand
    p.write_text("devices = 3\n")
    cfg = config.load(p)
    assert config.devices(cfg) == [] and "error" not in cfg
    assert cfg["problems"] == ["config: devices = 3 is not a list of [[devices]] tables"]
    p.write_text('devices = [{role = "a", kind = "midi"}, 7]\n')
    cfg = config.load(p)
    assert [e["role"] for e in config.devices(cfg)] == ["a"]
    assert cfg["problems"] == ["config: [[devices]] entry 2 is not a table (7) — dropped"]
    # any other top-level list is still an error
    p.write_text("[[trackpad]]\nmultitouch = true\n")
    assert "[trackpad] must be a table" in config.load(p)["error"]

    # read_devices: the checked entries and every reason to keep the old list, printing nothing
    capsys.readouterr()
    p.write_text('[output]\nmonitor = 1\n[[devices]]\nrole = "a"\nkind = "midi"\n')
    entries, problems = config.read_devices(p)
    assert [e["role"] for e in entries] == ["a"] and problems == []
    p.write_text('[[devices]]\nrole = "a"\nkind = "midi"\n[[devices]]\nrole = "a"\nkind = "midi"\n')
    entries, problems = config.read_devices(p)
    assert [e["role"] for e in entries] == ["a"]
    assert problems == ["config: [[devices]] entry 2: role 'a' is listed twice — the second dropped"]
    p.write_text("[[devices\n")
    entries, problems = config.read_devices(p)
    assert len(problems) == 1 and problems[0].startswith("config: ") and entries == []
    # an error elsewhere in the file is not the list's problem: the list still applies
    p.write_text('trackpad = true\n[[devices]]\nrole = "a"\nkind = "midi"\n')
    entries, problems = config.read_devices(p)
    assert [e["role"] for e in entries] == ["a"] and problems == []
    assert "[trackpad] must be a table" in config.load(p)["error"]
    assert capsys.readouterr().err == ""


def test_no_list_is_the_default_list_and_an_entry_says_its_kind(tmp_path, capsys):
    p = tmp_path / "config.toml"
    cfg = config.load(p)
    assert [(e["role"], e["kind"], e["enabled"]) for e in config.devices(cfg)] == [
        ("pad", "gamepad", True), ("apc40", "midi", True), ("leap", "hands", False),
        ("bridge", "bridge", False), ("analyzer", "analyzer", True)]
    assert cfg["device_seed"] == list(config.DEFAULT_DEVICES) and cfg["device_here"] == {}
    assert not cfg["device_seed_listed"] and not cfg["no_midi_look"]
    assert "notes" not in cfg and capsys.readouterr().err == ""
    pad, midi, leap, bridge, analyzer = config.devices(cfg)
    assert pad == {"role": "pad", "kind": "gamepad", "enabled": True, "usb": True,
                   "hid": True, "controller": "any",
                   "dial_left": "petal", "dial_right": "blend"}
    assert midi == {"role": "apc40", "kind": "midi", "enabled": True, "port": None,
                    "profile": "apc40"}
    assert {k for k in leap if k not in ("role", "kind", "enabled")} == set(hc.DEFAULTS) - {"enabled"}
    assert bridge["send"] == ["lane@analyzer:*"] and bridge["in_lanes"] == 16
    assert analyzer == {"role": "analyzer", "kind": "analyzer", "enabled": True,
                        "source": "audio", "taps": [[1, 1.0]], "name": ""}
    p.write_text('[[devices]]\nrole = "apc40"\nkind = "midi"\nport = "Launchpad"\n'
                 '[[devices]]\nrole = "leap"\nkind = "hands"\ntape = "t.json"\n')
    cfg = config.load(p)
    # the hands on: their DAW out is a sink entry right after them, the default port silently
    midi, leap, daw = config.devices(cfg)
    assert (midi["port"], leap["enabled"], leap["tape"]) == ("Launchpad", True,
                                                            str(tmp_path / "t.json"))
    assert daw == {"role": "hands-daw", "kind": "midi-out", "enabled": True, **config.MIDI_OUT,
                   "port": "Hyperspace Hands", "carries": "leap"}
    assert config.hands_entry(cfg)["tape"] == str(tmp_path / "t.json")
    assert cfg["midi"]["port"] == "Launchpad"
    assert cfg["gamepad"]["enabled"] is False                  # no pad listed
    assert "notes" not in cfg and "problems" not in cfg

    # a hands entry's out is the hands-daw entry, with a note when written
    p.write_text('[[devices]]\nrole = "leap"\nkind = "hands"\nout = "IAC Bus 2"\n')
    cfg = config.load(p)
    got = {e["role"]: e for e in config.devices(cfg)}
    assert got["hands-daw"] == {"role": "hands-daw", "kind": "midi-out", "enabled": True,
                                **config.MIDI_OUT, "port": "IAC Bus 2", "carries": "leap"}
    assert sum("hands out is a [[devices]] entry" in n for n in cfg["notes"]) == 1
    # out = "": no DAW out at all; the hands off: none either
    p.write_text('[[devices]]\nrole = "leap"\nkind = "hands"\nout = ""\n')
    assert "hands-daw" not in {e["role"] for e in config.devices(config.load(p))}
    p.write_text('[[devices]]\nrole = "leap"\nkind = "hands"\nenabled = false\nout = "IAC"\n')
    assert "hands-daw" not in {e["role"] for e in config.devices(config.load(p))}
    # a list that carries the hands itself keeps its own entry
    p.write_text('[[devices]]\nrole = "leap"\nkind = "hands"\n'
                 '[[devices]]\nrole = "daw"\nkind = "midi-out"\nport = "Bus"\ncarries = "leap"\n')
    assert [e["role"] for e in config.devices(config.load(p))] == ["leap", "daw"]


def test_every_midi_entry_off_means_no_midi_look(tmp_path):
    p = tmp_path / "config.toml"
    for text, no_look in (
            ('[[devices]]\nrole = "apc40"\nkind = "midi"\nenabled = false\n', True),
            (('[[devices]]\nrole = "apc40"\nkind = "midi"\nenabled = false\n'
              '[[devices]]\nrole = "box"\nkind = "midi"\nport = "Box"\n'), False),
            ('[[devices]]\nrole = "pad"\nkind = "gamepad"\n', False),   # no MIDI: not said
            ("", False)):
        p.write_text(text)
        assert config.load(p)["no_midi_look"] is no_look, text


def test_a_gamepad_entry_checks_its_keys(tmp_path):

    p = tmp_path / "config.toml"
    p.write_text('[[devices]]\nrole = "pad"\nkind = "gamepad"\n'
                 'hid = "false"\ncontroller = "wiimote"\nplayer = 9\n')
    cfg = config.load(p)
    (pad,) = [e for e in config.devices(cfg) if e["kind"] == "gamepad"]
    assert pad["hid"] is True and pad["controller"] == "any" and "player" not in pad
    notes = " ".join(cfg.get("notes", []))
    assert "hid = 'false'" in notes and "wiimote" in notes and "player = 9" in notes
