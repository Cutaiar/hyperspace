"""The panel as a process of its own (`panelmain`): it says hello in the
panel role, runs its frames in its own window and GL context, lands what it
sends through the engine's frame, and goes with a bye; the engine keeps its
frames all the while. Each test opens a real GLFW window (xvfb on CI)."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time

import pytest
from support.wire import Engine as Served

from hyperspace import machinestore, panelmain, surface, ui_client, ui_patch_browser
from hyperspace.surface import Command
from hyperspace.surface.wire import remote
from hyperspace.surface.wire import server as wire_server

pytestmark = pytest.mark.slow

FRAMES = 120
BRIGHT = "shape.1.bright"


@pytest.fixture()
def served(tmp_path):
    r = Served(tmp_path / "home", entry={"owner": True}, meta=True).start(hz=240)
    yield r
    r.close()


def _panels(served) -> list:
    with served.held():
        return [c for c in served.api.clients.values() if c.role == surface.PANEL]


def test_a_panel_process_says_hello_runs_its_frames_and_the_engine_keeps_its_own(
        served, tmp_path, gl_window_ok):
    env = {**os.environ, "HYPERSPACE_HOME": str(tmp_path / "machine")}
    (tmp_path / "machine").mkdir()
    before = len(served.costs)
    proc = subprocess.Popen([sys.executable, "-m", "hyperspace.panelmain", "--dir", str(served.dir),
                             "--frames", str(FRAMES)], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    try:
        end = time.monotonic() + 60
        while time.monotonic() < end and not _panels(served) and proc.poll() is None:
            time.sleep(0.01)
        seen = _panels(served)
        at = len(served.costs)
        out, err = proc.communicate(timeout=120)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, err
    assert seen and seen[0].pointer is served.meta.panel_pointer
    assert f"panel: {FRAMES} frames, connected 1×" in out, (out, err)
    assert len(served.costs) - at > 10 and at > before        # the engine framed on while the panel ran
    assert served.errors == []
    end = time.monotonic() + 5
    while time.monotonic() < end and _panels(served):          # its bye ended its session
        time.sleep(0.01)
    assert _panels(served) == []


def test_the_panel_hosts_frame_reads_through_the_wire_and_lands_a_batch(served, tmp_path, gl_window_ok):
    heard, frames = [], []

    def keys(win, panel):            # once a frame, after imgui's new frame
        frames.append(panel)
        if len(frames) == 10:
            ui_client.of(panel).send(Command("set", BRIGHT, {"value": 2.0}), label="brighter",
                                     heard=heard.append)

    host = panelmain.PanelHost(served.dir, keys=keys)
    assert panelmain.main(["--dir", str(served.dir), "--frames", str(FRAMES)], host=host) == 0
    assert host.frames == FRAMES and len(frames) == FRAMES and host.connects == 1
    assert heard and heard[0].ok, heard
    with served.held() as r:
        assert r.reg[BRIGHT].base == pytest.approx(2.0)
    assert host.api is None or host.api.refreshes <= FRAMES
    assert frames[-1].hot_error == "", frames[-1].hot_error


def test_a_panel_process_listens_to_the_trackpad_itself(served, tmp_path, gl_window_ok, monkeypatch):
    """A trackpad listener hears only its own process, and the GRAPH canvas it
    feeds is drawn in this one. A library path that cannot be expanded costs
    the panel neither its launch nor the listeners."""
    machine = tmp_path / "machine"
    machine.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    machinestore.write(machine, "library", {"path": "~no-such-account-here/patches"})
    machinestore.write(machine, "trackpad", {"multitouch": True})
    installed = []
    monkeypatch.setattr(panelmain, "install_pinch", lambda: installed.append("pinch"))
    monkeypatch.setattr(panelmain, "install_multitouch",
                        lambda on: installed.append(("multitouch", on)))
    host = panelmain.PanelHost(served.dir, keys=lambda win, panel: None)
    assert panelmain.main(["--dir", str(served.dir), "--frames", "2"], host=host) == 0
    assert installed == ["pinch", ("multitouch", True)]


def test_a_panel_process_whose_picture_stalls_its_frames_says_so_through_the_engine(
        served, gl_window_ok):
    """The stall is made in the pictures seam, where a page's read waits on
    another process; the engine hears it from the panel's own report."""
    stalls = []

    class Pictures:
        late = shown = False

        def attach(self, share) -> None:
            pass

        def owns(self, kind) -> bool:
            return False

        def frame(self) -> None:
            if host.frames in (40, 41):
                stalls.append(True)
                time.sleep(0.4)

        def read(self, late: bool = True) -> None:
            pass

    heard = []

    def keys(win, panel) -> None:
        with served.held():
            for s in served.control.io.sessions.values():
                if s.frames is not None and s.frames not in heard:
                    heard.append(s.frames)

    host = panelmain.PanelHost(served.dir, pictures=Pictures(), keys=keys)
    assert panelmain.main(["--dir", str(served.dir), "--frames", "200"], host=host) == 0
    assert len(stalls) == 2
    assert heard and heard[0]["frames"] == 0 and all(h["pid"] == os.getpid() for h in heard)
    hitches = [h for h in heard[-1]["hitches"] if h["part"] == "pictures"]
    assert len(hitches) == 2 and all(h["parts"]["pictures"] >= 390 for h in hitches)
    assert {"pace", "wire", "draw", "render", "swap"} <= set(heard[-1]["parts"])


def test_a_panel_whose_engine_goes_waits_and_says_so_and_a_supervised_one_exits(
        served, tmp_path, gl_window_ok, monkeypatch):
    monkeypatch.setattr(remote, "LOST_S", 1.0)
    gone = []

    def keys(win, panel):
        if host.frames == 5 and not gone:
            gone.append(True)
            served.close()                 # the engine stops: no more answers, its files removed

    host = panelmain.PanelHost(served.dir, supervised=True, keys=keys)
    assert panelmain.main(["--dir", str(served.dir), "--frames", "100000"], host=host) == panelmain.GONE
    assert gone and host.quitting and host.frames < 100000
    assert host.said == panelmain.LOST


def test_a_supervised_panel_hears_its_supervisor_go_when_its_stdin_ends():
    heard = []
    panelmain._until_eof(io.StringIO("anything the supervisor wrote"), lambda: heard.append(True))
    assert heard == [True]


@pytest.mark.parametrize("supervised", [True, False], ids=["supervised", "by-hand"])
def test_closing_the_window_quits_the_engine_only_for_its_supervised_panel(
        tmp_path, gl_window_ok, monkeypatch, supervised):
    quits = []
    served = Served(tmp_path / "home", entry={"owner": True}, meta=True,
                    quit=lambda: quits.append(True)).start(hz=240)
    try:
        host = panelmain.PanelHost(served.dir, supervised=supervised, keys=lambda win, panel: None)
        monkeypatch.setattr(panelmain.glfw, "window_should_close", lambda win: host.frames >= 5)
        assert panelmain.main(["--dir", str(served.dir)], host=host) == panelmain.CLOSED
        assert quits == ([True] if supervised else [])
    finally:
        served.close()


def _launched(host, served) -> None:
    """`host`'s frames' share of the launch read, until the engine has answered it."""
    end = time.monotonic() + 10
    client = host.panel.__dict__["client"]
    while True:
        host.api.tick()
        host.take_launch()
        host.api.flush()
        if client.launch() is not None:
            break
        assert time.monotonic() < end, "the launch read was never answered"
        time.sleep(0.005)
    host.take_launch()


def test_a_panel_hears_the_launch_and_only_the_first_opens_the_start_screen(served):
    notes = ["config: output 2: no such monitor"]
    with served.held():
        served.api.launch_facts = {"config_error": "[output] is not a table", "config_notes": notes,
                                   "dream_error": "no dream worker: torch is not installed",
                                   "start_screen": True}
    first, second = panelmain.PanelHost(served.dir), panelmain.PanelHost(served.dir)
    try:
        assert first.connect()
        _launched(first, served)
        panel = first.panel
        assert panel.config_error == "[output] is not a table" and panel.config_notes == notes
        assert panel.dream_error == "no dream worker: torch is not installed"
        assert panel.start_screen

        panel.start_screen = False              # closed by the person
        with served.held():
            notes.append("output: output 2: its window could not be opened")
        end = time.monotonic() + 10
        while panel.config_notes != notes:      # a later note reaches it
            assert time.monotonic() < end, panel.config_notes
            _launched(first, served)
            time.sleep(0.01)
        assert not panel.start_screen           # and does not open the start screen again

        assert second.connect()
        _launched(second, served)
        assert second.panel.config_notes == notes and not second.panel.start_screen
    finally:
        first.close()
        second.close()


def test_the_launch_is_read_by_a_panel_alone(served):
    with served.held():
        api = served.api
        performer = api.hello("pad")
        assert api.launch(performer).code == "role"
        api.bye(performer.id)


def test_a_panel_on_an_engine_without_the_launch_read_goes_without_it(served, monkeypatch):
    monkeypatch.setattr(wire_server, "READS", wire_server.READS - {"launch"})
    host = panelmain.PanelHost(served.dir)
    try:
        assert host.connect()
        host.api.tick()
        host.take_launch()                      # nothing to hear, and no error
        assert not host.panel.start_screen and host.panel.config_notes == []
    finally:
        host.close()


def test_a_replacement_engines_start_screen_opens_with_its_own_cards(served):
    with served.held():
        served.api.launch_facts = {"start_screen": True}
    host = panelmain.PanelHost(served.dir)
    try:
        assert host.connect()
        _launched(host, served)
        kept = ui_patch_browser._state(host.panel)
        kept["start"], kept["start_sel"] = ["an/old-patch"], 3     # as the first screen left them
        host.panel.start_screen = False
        host.drop("the engine stopped")
        served.frames(5)                        # what that session had sent is read
        with served.held():
            served.api.launch_first = ""        # as a new engine's: nobody has asked it yet
        assert host.connect()
        _launched(host, served)
        assert host.panel.start_screen and "start" not in kept and "start_sel" not in kept
    finally:
        host.close()
