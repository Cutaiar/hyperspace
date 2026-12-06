"""Looking for MIDI ports never crashes the app: CoreMIDI's refusal stays a sentence and
never reaches RtMidi, whose answer to it is an abort."""

from __future__ import annotations

import itertools
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import mido
import pytest
from support.devicelist import LISTED, toml

from hyperspace import bridge, midi, midiports
from hyperspace.devicelist import DeviceList
from hyperspace.midi import Ports, find_port
from hyperspace.midiports import LOOK_S, REFUSED_RETRY_S, port_names

HERE = Path(__file__).resolve().parents[2] / "hyperspace"
REFUSED = -10844            # kMIDIServerStartErr, as one such answer


class Clock:
    def __init__(self, t: float = 100.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


class FakeIn:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class FakeOut:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


def cc(control, value, channel=0):
    return mido.Message("control_change", channel=channel, control=control, value=value)


def fresh_gate(monkeypatch) -> None:
    monkeypatch.setattr(midiports, "_gate", midiports._Gate())


def refusing(monkeypatch) -> list:
    """CoreMIDI says no; the count of what was asked of it."""
    asked = []

    def create() -> int:
        asked.append(1)
        return REFUSED
    monkeypatch.setattr(midiports, "_create_client", create)
    return asked


@pytest.fixture()
def refused(monkeypatch):
    """CoreMIDI says no; anything that would reach RtMidi fails the test (there it
    would abort the process). The count of what was asked of CoreMIDI."""
    asked = refusing(monkeypatch)

    def reached(*a, **k):
        pytest.fail("reached RtMidi while CoreMIDI refuses")
    for fn in ("get_input_names", "get_output_names", "open_input", "open_output"):
        monkeypatch.setattr(mido, fn, reached)
    return asked


def test_a_coremidi_refusal_is_words_with_no_names_and_rtmidi_untouched(refused, monkeypatch):
    seen = port_names()
    assert seen.inputs == [] and seen.outputs == []
    assert seen.why == f"CoreMIDI refused a client ({REFUSED})"
    # ports open nothing while CoreMIDI refuses, and say why
    p = midi.Ports("desk", "desk", clock=Clock())
    assert not p.connect() and not p.on
    assert p.error == f"CoreMIDI refused a client ({REFUSED})"
    # the bridge's out port opens nothing and makes no virtual port
    assert bridge._open_out("Hands") == (None, f"out 'Hands': CoreMIDI refused a client ({REFUSED})", False)
    # no CoreMIDI framework at all is no MIDI and no crash
    fresh_gate(monkeypatch)

    def gone():
        raise OSError("no CoreMIDI")
    monkeypatch.setattr(midiports, "_create_client", gone)
    assert port_names().why == "OSError: no CoreMIDI"


def test_a_refusal_is_asked_again_slowly_and_clears_when_coremidi_comes_back(refused, monkeypatch):
    asked = refused
    clock = Clock()
    for _ in range(60):                     # a panel, once a second
        port_names(clock)
        clock.t += 1.0
    assert len(asked) == 1 + 60 // int(REFUSED_RETRY_S) - (60 % int(REFUSED_RETRY_S) == 0)
    # CoreMIDI comes back: the next ask lands, and it is never asked again
    monkeypatch.setattr(midiports, "_create_client", lambda: 0)
    monkeypatch.setattr(mido, "get_input_names", lambda: ["desk"])
    monkeypatch.setattr(mido, "get_output_names", lambda: ["desk out"])
    clock.t += REFUSED_RETRY_S
    assert port_names(clock) == (["desk"], ["desk out"], "", "")
    monkeypatch.setattr(midiports, "_create_client", lambda: pytest.fail("asked twice"))
    assert port_names(clock) == (["desk"], ["desk out"], "", "")

    # Ports' error says what is true now: CoreMIDI back, the desk still missing, no words
    fresh_gate(monkeypatch)
    monkeypatch.setattr(mido, "get_input_names", list)
    monkeypatch.setattr(mido, "get_output_names", list)
    clock = Clock()
    status = [REFUSED]
    monkeypatch.setattr(midiports, "_create_client", lambda: status[0])
    p = midi.Ports("desk", "desk", clock=clock)
    assert not p.connect() and p.error.startswith("CoreMIDI refused")
    status[0] = 0
    midiports._gate.next_ask = float("-inf")
    assert not p.connect() and p.error == ""


@pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("sandbox-exec"), reason="a Mac's CoreMIDI")
def test_a_real_sandboxed_refusal_leaves_the_process_alive():
    """The real thing, in a process of its own: a sandbox keeps it from the MIDI server, so
    CoreMIDI truly refuses and no port of this machine is reached. Bare RtMidi dies here
    (exit 134); a change to either side shows up as this failing."""
    deny = '(version 1)(allow default)(deny mach-lookup (global-name-regex #"midi"))'
    code = "from hyperspace.midiports import port_names as p; s = p(); print(s.why); print(s.inputs)"
    got = subprocess.run(["sandbox-exec", "-p", deny, sys.executable, "-c", code], text=True,
                         capture_output=True, timeout=60, cwd=HERE.parent, check=False)
    if "sandbox_apply" in got.stderr:
        pytest.skip("already in a sandbox: " + got.stderr[:80])
    assert got.returncode == 0, got.stderr
    assert "CoreMIDI refused a client" in got.stdout and "[]" in got.stdout


def test_a_broken_backend_list_stops_only_who_needs_it(monkeypatch):
    """An out-only bridge doesn't go dark on a broken input list; a desk that needs both
    opens neither, and looks again."""
    def boom():
        raise RuntimeError("no MIDI backend")
    monkeypatch.setattr(mido, "get_input_names", boom)
    monkeypatch.setattr(mido, "get_output_names", lambda: ["out"])
    seen = port_names()
    assert seen == ([], ["out"], "RuntimeError: no MIDI backend", "")
    assert seen.why == "RuntimeError: no MIDI backend"

    fresh_gate(monkeypatch)

    def no_inputs():
        raise RuntimeError("no inputs")
    out = NS(close=lambda: None)
    monkeypatch.setattr(mido, "get_input_names", no_inputs)
    monkeypatch.setattr(mido, "get_output_names", lambda: ["bus"])
    monkeypatch.setattr(mido, "open_output", lambda name, virtual=False: out)
    bridge_side = midi.Ports(None, "bus", clock=Clock())
    assert bridge_side.connect() and bridge_side.out is out and bridge_side.error == ""
    desk = midi.Ports("bus", "bus", clock=Clock())
    assert not desk.connect() and not desk.on and desk.error == "RuntimeError: no inputs"
    assert bridge._open_out("bus") == (out, "", False)

    # RtMidi names an endpoint it is losing None: `find_port` lowers every name it is handed
    fresh_gate(monkeypatch)
    monkeypatch.setattr(mido, "get_input_names", lambda: [None, "desk"])
    monkeypatch.setattr(mido, "get_output_names", lambda: [None])
    assert port_names() == (["desk"], [], "", "")


def test_a_plain_look_is_shared_for_look_s(monkeypatch):
    """A panel may call it every frame: one look per LOOK_S, costed in the module's
    docstring. A port plugged in shows at the next look; an open never waits for one."""
    asked, looks, names = [], [], ["one"]
    clock = Clock()

    def listing():
        looks.append(1)
        return list(names)
    monkeypatch.setattr(midiports, "_create_client", lambda: asked.append(1) or 0)
    monkeypatch.setattr(mido, "get_input_names", listing)
    assert port_names(clock).inputs == ["one"] and len(looks) == 1
    names.append("two")
    for _ in range(100):
        assert port_names(clock).inputs == ["one"]
        clock.t += LOOK_S / 200
    assert len(looks) == 1
    assert port_names(clock, fresh=True).inputs == ["one", "two"] and len(looks) == 2
    assert port_names(clock).inputs == ["one", "two"] and len(looks) == 2     # (a fresh one is shared)
    names.append("three")
    clock.t += LOOK_S
    assert port_names(clock).inputs == ["one", "two", "three"] and len(looks) == 3
    assert len(asked) == 1


def test_only_midiports_lists_ports():
    """A new caller of mido's lists or a new open would go round the gate; the one
    thing the first RtMidi object can do is abort. (tools/midi_probe.py is a separate
    process run by hand: its abort costs nothing.)"""
    lists, opens = set(), set()
    for path in HERE.rglob("*.py"):
        text = path.read_text()
        name = path.relative_to(HERE).as_posix()
        if re.search(r"\bmido\.get_\w+_names\b|^\s*(import|from) rtmidi|\brtmidi\.Midi", text, re.MULTILINE):
            lists.add(name)
        if re.search(r"\bmido\.open_\w+\(", text):
            opens.add(name)
    assert lists == {"midiports.py"}
    assert opens == {"midi.py", "bridge.py"}


def test_a_port_is_found_by_exact_name_before_substring(monkeypatch):
    names = ["Launch Control XL 2", "Launch Control XL"]
    assert find_port(names, "launch control xl") == "Launch Control XL"
    assert find_port(names, "Launch Control XL 2") == "Launch Control XL 2"
    assert find_port(names, "Launch") == "Launch Control XL 2", "else the first it's part of"
    assert find_port(names, "APC") is None

    # each bridge side opens by its own name
    fin, fout = FakeIn(), FakeOut()
    monkeypatch.setattr(mido, "get_input_names", lambda: ["IAC Driver Bus 2", "APC40"])
    monkeypatch.setattr(mido, "get_output_names", lambda: ["IAC Driver Bus 1", "APC40"])
    monkeypatch.setattr(mido, "open_input", lambda name: fin)
    monkeypatch.setattr(mido, "open_output", lambda name: fout)
    p = Ports("Bus 2", "Bus 1", clock=Clock(0.0))
    assert p.connect() and p.inp is fin and p.out is fout and p.name == "IAC Driver Bus 2"
    p = Ports(None, "Bus 1", clock=Clock(0.0))
    assert p.connect() and p.inp is None and p.out is fout
    p = Ports("nothing", "nowhere", clock=Clock(0.0))
    assert not p.connect() and not p.on


def test_a_dead_port_drops_both_sides_and_is_looked_for_again_at_one_pace(monkeypatch):
    class Dead:
        def send(self, msg):
            raise OSError("gone")

    clk = Clock(0.0)
    p = Ports("x", "x", clock=clk)
    p.inp, p.out = FakeIn(), Dead()
    p.send(cc(1, 1))
    assert not p.on and p.error.startswith("send:")
    monkeypatch.setattr(mido, "get_input_names", list)
    monkeypatch.setattr(mido, "get_output_names", list)
    assert not p.retry()                      # too soon
    clk.t += 5.0
    assert not p.retry() and not p.on         # due, but nothing there

    # A look is cheap, so a desk plugged back in late comes back as fast as one just
    # lost: every RECONNECT_S, all night.
    fresh_gate(monkeypatch)
    looks: list[float] = []
    names: list[str] = []
    clk = Clock(0.0)

    def scan():
        looks.append(clk.t)
        return list(names)
    monkeypatch.setattr(mido, "get_input_names", scan)
    monkeypatch.setattr(mido, "get_output_names", list)
    monkeypatch.setattr(mido, "open_input", lambda name: FakeIn())
    p = Ports("desk", None, clock=clk)
    assert not p.connect()
    for _ in range(600):                      # a minute, polled every 0.1 s
        clk.t += 0.1
        p.retry()
    gaps = [round(b - a, 1) for a, b in itertools.pairwise(looks)]
    assert gaps and all(midi.RECONNECT_S <= g <= midi.RECONNECT_S + 0.2 for g in gaps), gaps
    assert 28 <= len(looks) <= 31
    # plugged in, a minute late: found at the next look
    names.append("The Desk")
    clk.t += midi.RECONNECT_S
    assert p.retry() and p.on


def test_midi_off_on_this_mac_means_no_port_look(tmp_path):
    root, one = tmp_path / "Drive", tmp_path / "one"
    for d in (root, one):
        d.mkdir()
    off = '[[devices]]\nrole = "apc40"\nkind = "midi"\nenabled = false\n'
    store = DeviceList.open(toml(one, f'[library]\npath = "{root}"\n{off}'), one)
    assert store.no_midi_look
    lst = LISTED.format(root=root)
    assert not DeviceList.open(toml(one, lst), one).no_midi_look
    # a list with no MIDI entry: that isn't this Mac saying it has none
    store = DeviceList.open(toml(one, f'[library]\npath = "{root}"\n[[devices]]\nrole = "pad"\nkind = "gamepad"\n'), one)
    assert not store.no_midi_look
