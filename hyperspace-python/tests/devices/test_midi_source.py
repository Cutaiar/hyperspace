"""A MIDI controller read by a program of its own (`midisource`) and heard by the engine over the
channel (`sources`): what it does lands, what the engine lights reaches it, and either side going
away loses nothing that matters."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace as NS

import mido
import pytest
from support.midi import FakeIn, FakeOut, cc, note
from support.wire import Engine

from hyperspace import apc40, channelnative, devices, midisource, sources, sourcewatch
from hyperspace.channelnative import DOWN, MOVED, SAID, UP, Heard, Port, Standing
from hyperspace.midisource import DeskSource
from hyperspace.routing import Binding
from tools.local_desk import LocalLink

TESTS = Path(__file__).resolve().parents[1]
DESK = "Akai APC40"
APC = {"role": "apc40", "kind": "midi", "enabled": True, "port": DESK, "profile": "apc40"}
HELD = "note:0:94"
# (the program itself, but for the one ask that would reach this machine's MIDI)
RUN = ("import sys; from hyperspace import midiports, midisource; midiports._create_client = lambda: 0; "
       "sys.exit(midisource.main(sys.argv[1:]))")


# ---- the engine's end ----

def test_a_link_is_one_source_through_its_programs_ends_and_starts():
    hub = sources.Hub()
    link = hub.link("midi:desk")
    assert not link.open and link.take() == [] and not link.say("settings", b"{}")
    ports = (Port("settings", 3, 1, True), Port("cc:0:7", 0))
    hub.take([(b"a", Standing("midi:desk", True, ports))], [(b"a", [Heard(1, MOVED, (3.0,), 0)])], None)
    assert link is hub.link("midi:desk") and link.open and link.met == 1
    assert link.take() == [("cc:0:7", MOVED, (3.0,))] and link.take() == []
    # another run of it, whose first run's end is heard late: it is there throughout
    hub.take([(b"b", Standing("midi:desk", True, ports)), (b"a", Standing("midi:desk", False, ports))],
             [(b"a", [Heard(1, MOVED, (9.0,), 0)]), (b"b", [Heard(1, MOVED, (4.0,), 0)])], None)
    assert link.open and link.met == 2 and link.take() == [("cc:0:7", MOVED, (4.0,))]
    hub.take([(b"b", Standing("midi:desk", False, ports))], [], None)
    assert not link.open
    hub.take([(b"b", Standing("midi:desk", True, ports))], [], None)
    assert link.open and link.met == 3
    hub.shut()
    assert not link.open and hub.units("midi") == []


# ---- the controller's end ----

def _asked(profile: str = "apc40", **ports) -> NS:
    ports = ports or {"inp": FakeIn(), "out": FakeOut()}
    link = LocalLink("midi:d", "d", **ports)
    link.say("settings", f'{{"open": true, "profile": "{profile}"}}'.encode())
    link.take()
    return NS(link=link, desk=link.desk, **ports)


def test_nothing_is_read_or_sent_before_the_engine_asks_and_the_port_is_let_go_when_it_says():
    inp, out = FakeIn(), FakeOut()
    link = LocalLink("midi:d", "d", inp=inp, out=out)
    inp.queue.append(note(94))
    assert link.take() == [] and inp.queue and out.sent == []
    link.say("settings", b'{"open": true, "profile": "apc40"}')
    assert [s.port for s in link.take()] == ["state", HELD] and out.sent[0].type == "sysex"
    link.say("settings", b'{"open": false}')
    said = link.take()
    assert (HELD, UP, ()) in said, "a press is let go: no release will be read"
    assert out.sent[-1].type == "sysex" and not link.desk.ports.on


def test_every_control_is_the_kind_of_port_it_is():
    d = _asked()
    d.inp.queue += [cc(apc40.CC_MASTER, 90), cc(apc40.CC_CUE, 127), note(94, 64), note(94, 0)]
    assert d.link.take() == [(f"cc:0:{apc40.CC_MASTER}", MOVED, (90.0,)), (f"cc:0:{apc40.CC_CUE}", 2, (-1,)),
                             (HELD, DOWN, (64 / 127,)), (HELD, UP, ())]
    # a device nothing is known of: every message of a CC arrives, two alike in a row too
    d = _asked("generic")
    d.inp.queue += [cc(5, 65), cc(5, 65), mido.Message("pitchwheel", pitch=8191)]
    assert d.link.take() == [("cc:0:5", SAID, b"A"), ("cc:0:5", SAID, b"A"), ("pitch:0", MOVED, (16383.0,))]


def test_a_power_cycle_is_met_with_the_mode_and_every_light_again():
    d = _asked()
    t = [0.0]
    d.link.clock = lambda: t[0]
    d.link.set(f"led:0:{apc40.N_PLAY}", 1)
    d.out.sent.clear()
    t[0] = time.monotonic() + 60
    d.inp.queue.append(cc(apc40.DEVICE_KNOBS[0], 5, 3))      # a track's own: Generic mode alone sends it
    said = d.link.take()
    assert next(s for s in said if s.port == "state").value.endswith(b'"why": "mode"}')
    assert d.out.sent[0].type == "sysex"
    assert any(m.type == "note_on" and m.note == apc40.N_PLAY and m.velocity == 1 for m in d.out.sent)


def test_a_light_or_a_device_that_fails_stops_nothing():
    class Yanked(FakeOut):
        def send(self, msg):
            raise OSError("gone")
    d = _asked(inp=FakeIn(), out=Yanked())
    assert not d.desk.ports.on
    said = d.link.take()
    assert any(s.port == "state" and b'"on": false' in s.value for s in said) or not d.desk._on


# ---- the program, over the real channel ----

@pytest.fixture()
def real(tmp_path) -> Iterator[NS]:
    if not channelnative.built():
        if os.environ.get("CI"):
            pytest.fail(channelnative.WHY_NOT)
        pytest.skip(channelnative.WHY_NOT)
    midi = tmp_path / "midi"
    port = midi / DESK
    port.mkdir(parents=True)
    (port / "in").touch()
    (port / "out").touch()
    (tmp_path / "home").mkdir()
    hub = sources.Hub()
    e = Engine(tmp_path / "home", patch=None, more=[APC], hub=hub).start()
    env = {**os.environ, "MIDO_BACKEND": "support.midi_files", "FAKE_MIDI": str(midi),
           "PYTHONPATH": os.pathsep.join((str(TESTS), str(TESTS.parent)))}
    running: list[subprocess.Popen] = []

    def run() -> subprocess.Popen:
        running.append(subprocess.Popen([sys.executable, "-c", RUN, "--dir", str(e.dir), "--supervised"],
                                        stdin=subprocess.PIPE, env=env))
        return running[-1]

    def play(*msgs: mido.Message) -> None:
        with (port / "in").open("a") as f:
            f.write("".join(m.hex() + "\n" for m in msgs))

    def sent() -> list[mido.Message]:
        return [mido.Message.from_hex(x) for x in (port / "out").read_text().splitlines()]

    def until(what: Callable[[], bool], why: str) -> None:
        end = time.monotonic() + 20
        while True:
            with e.held():
                if what():
                    return
            assert time.monotonic() < end, why
            time.sleep(0.01)
    r = NS(e=e, hub=hub, run=run, play=play, sent=sent, until=until, port=port,
           desk=e.devices.get("apc40"), reg=e.r.reg)
    yield r
    for p in running:
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdin.close()
    e.close()


def test_a_controller_works_through_its_program_and_outlives_it(real):
    r = real
    assert r.desk.status == "lost"
    first = r.run()
    r.until(lambda: r.desk.status == "connected", "the desk was never there")
    assert [x.name for x in r.hub.units("midi")] == [f"midi:{DESK}"]
    dim = r.reg["output.dim"]
    r.play(cc(apc40.CC_MASTER, 127))
    # (only where a fader is is sent, not each place it was: a move from here is one that is heard)
    r.until(lambda: ("cc", 0, apc40.CC_MASTER) in r.desk.io._hw, "the fader never arrived")
    r.play(cc(apc40.CC_MASTER, 32))
    r.until(lambda: dim.norm < 0.5, "the fader's move never landed")
    assert r.sent()[0].type == "sysex"
    with r.e.held() as h:
        h.router.table.add(Binding(HELD, "shape.1.faces", "momentary"))
        h.reg["shape.1.faces"].set(False)
    lit = [m for m in r.sent() if m.type == "note_on"]
    assert len(lit) > 50
    faces = r.reg["shape.1.faces"]
    r.play(note(94))
    r.until(lambda: bool(faces.value), "the press never landed")

    # its program is killed with the button down: the button is let go, for no release will come
    first.send_signal(signal.SIGKILL)
    r.until(lambda: not faces.value and r.desk.status == "lost", "a dead source held a button")
    before = len(r.sent())
    second = r.run()
    r.until(lambda: r.desk.status == "connected", "the desk never came back")
    r.until(lambda: len(r.sent()) > before + 50, "its lights never came back")
    r.play(cc(apc40.CC_MASTER, 34), cc(apc40.CC_MASTER, 64))
    r.until(lambda: 0.45 < dim.norm < 0.55, "the fader never worked again")

    # the engine's end of the pipe closed is the engine gone: it leaves the desk as it found it
    second.stdin.close()
    assert second.wait(timeout=10) == 0
    assert r.sent()[-1].type == "sysex"
    r.e.frames(3)
    assert not r.e.errors


def test_the_engine_reads_no_midi_itself(real):
    r = real
    r.play(cc(apc40.CC_MASTER, 0))
    r.e.frames(5)
    assert r.desk.status == "lost" and r.hub.units("midi") == []


# ---- the program kept running ----

class _Proc:
    def __init__(self, pid: int):
        self.pid, self.returncode, self.stdin = pid, None, NS(close=lambda: self.ended(0))

    def ended(self, code: int) -> None:
        if self.returncode is None:
            self.returncode = code

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode


def test_the_program_is_started_for_each_server_and_never_given_up():
    t, procs, cmds = [0.0], [], []

    def spawn(cmd, **_):
        cmds.append(cmd)
        procs.append(_Proc(len(procs) + 1))
        return procs[-1]
    w = sourcewatch.Watch(sourcewatch.PROGRAMS[0], spawn=spawn, clock=lambda: t[0])
    w.thread = NS(join=lambda timeout: None)         # (the test makes each look itself)
    w.follow(None)
    w.step()
    assert procs == []
    server = NS(folder="/a")
    w.follow(server)
    assert procs == [], "the frame thread started it"
    w.step()
    w.follow(server)
    w.step()
    assert len(procs) == 1 and cmds[0][1:] == ["-m", "hyperspace.midisource", "--dir", "/a", "--supervised"]
    # a clean end is a crash too, and twenty of them in a row change nothing
    for k in range(20):
        procs[-1].ended(k % 2)
        w.step()
        assert w.read()["bad"] and "MIDI" not in w.read()["line"]
        t[0] += 8.0
        w.step()
        assert w.read()["state"] == "running", k
    n = len(procs)
    w.follow(NS(folder="/b"))
    w.step()
    assert len(procs) == n + 1 and "/b" in cmds[-1]
    heard, log = [], []
    w.tick(NS(watched=NS(say=heard.append)), log=log.append)
    assert {(e["kind"], e["of"]) for e in heard} == {("source", "MIDI controllers")}
    assert log[0].startswith("MIDI controllers: started")
    w.close()
    w.step()
    assert procs[-1].returncode == 0


def test_its_ports_are_offered_but_our_own_and_the_kinds_are_the_catalogs():
    assert midisource.offered(["Akai APC40", "Hyperspace Hands"]) == ["Akai APC40"]
    assert set(midisource.WIRES) == set(devices.MIDI_PROFILES) == set(midisource.IDLE_SETS)
    assert isinstance(_asked().desk, DeskSource)
