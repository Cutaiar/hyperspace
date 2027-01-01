"""Every way out: the one teardown and its order, Ctrl-C, ⌘Q, Cmd+R's exec and keep-awake."""

from __future__ import annotations

import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.app_boundary import _boom, _host
from support.media_channels import FakeOpener

from hyperspace import app

_STUCK_EXIT = r"""
import sys, threading, time
from pathlib import Path
from types import SimpleNamespace

import av
from hyperspace import app
from hyperspace.media import pool, proxy
from hyperspace.media.video import VideoSource

home = Path(sys.argv[1])
never = threading.Event()
media = app._open_media(str(home / "lib"), home / "home")
# three stills mid-download: every pool worker stuck in a read
for _ in range(pool.WORKERS + 2):
    pool.submit(never.wait)
pool.submit_thumb(never.wait)
# a transcode running on the proxy worker
started = threading.Event()
def transcode(path, cache, cancel=None):
    started.set()
    never.wait()
proxy.make_proxy = transcode
clip = home / "clip.mp4"
clip.write_bytes(b"x")
proxy.submit(clip, home / "cache")
started.wait(2)
# a video on a channel stuck in av.open
av.open = lambda *a, **k: never.wait()
media.state.opener = lambda sid, r: VideoSource(sid, clip)
media.state.resolver.path = lambda sid: clip
media.state.hold("a")
media.state.assign("a", 0, "local:clip.mp4")
media.poll(1 / 60, 0.0)
time.sleep(0.1)
print("closing", time.time(), flush=True)
t = time.monotonic()
app.close_all(SimpleNamespace(stop=lambda: None), media)
print("closed", time.monotonic() - t, flush=True)
"""


_CMD_Q = r"""
import glfw
from AppKit import (NSApplication, NSEvent, NSEventModifierFlagCommand,
                    NSEventTypeKeyDown)

assert glfw.init()
win = glfw.create_window(240, 140, "cmd-q", None, None)
assert win
glfw.poll_events()
nsapp = NSApplication.sharedApplication()
make = getattr(NSEvent, "keyEventWithType_location_modifierFlags_timestamp_"
               "windowNumber_context_characters_charactersIgnoringModifiers_"
               "isARepeat_keyCode_")
cmd_q = make(NSEventTypeKeyDown, (0.0, 0.0), NSEventModifierFlagCommand, 0.0, 0, None,
             "q", "q", False, 12)
# the keystroke as AppKit delivers it: through the main menu's key equivalents,
# which fire the Quit item's `terminate:` on NSApp. An uncancelled terminate:
# ends the process here and the lines below never print
print("handled", nsapp.mainMenu().performKeyEquivalent_(cmd_q), flush=True)
print("should_close", glfw.window_should_close(win), flush=True)
glfw.destroy_window(win)
glfw.terminate()
print("alive after-cmd-q", flush=True)
"""


class FakeProc:
    def __init__(self, args, **kw):
        self.args, self.kw = args, kw
        self.terminated = self.waited = False

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        self.waited = True
        return 0


@pytest.fixture
def handler():
    """`_install_quit_signals` on a clock of the test's own, with this
    process's own handlers — and its alarm — put back after it. The teardown
    matters: a signal here arms a real SIGALRM, and the default action for
    one is to kill this worker."""
    before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)}
    clock, forced = [0.0], []
    quitting = app._install_quit_signals(clock=lambda: clock[0], hard=lambda: forced.append(1))
    try:
        yield signal.getsignal(signal.SIGINT), quitting, clock, forced
    finally:
        if quitting.armed:          # only ours: `no_deadline_of_its_own` owns the rest
            signal.alarm(0)
        for s, was in before.items():
            signal.signal(s, was)


@pytest.fixture
def no_deadline_of_its_own():
    """A test of the backstop needs a process with no deadline running, and
    this is not one: pytest-timeout holds `ITIMER_REAL` for its own `--timeout`
    (`_arm_hard_exit` finds it there and declines to take it over). Stand it down, and put it back to
    the microsecond after."""
    left = signal.setitimer(signal.ITIMER_REAL, 0)[0]
    try:
        yield
    finally:
        if left:
            signal.setitimer(signal.ITIMER_REAL, left)


def test_close_all_closes_every_adapter_in_order_and_survives_a_broken_one():
    log: list[str] = []
    audio = SimpleNamespace(stop=lambda: log.append("audio"))
    midi = SimpleNamespace(close=lambda: log.append("midi"))
    bridge = SimpleNamespace(close=_boom)
    hands = SimpleNamespace(close=lambda: log.append("hands"))
    app.close_all(audio, midi, bridge, hands, None)
    assert log == ["midi", "hands", "audio"]

    # one close that raises leaves the others to close
    closed = []

    def boom():
        closed.append("deck 1")
        raise RuntimeError("boom")

    app._close_each([boom, lambda: closed.append("deck 2")])
    assert closed == ["deck 1", "deck 2"]


def test_the_host_adapters_are_media_devices_dream_and_style_in_shutdown_order():
    """The one close list is the media channels and folder,
    the registry — every device, last listed first, the pad
    included — then the dream worker and the style worker."""
    log: list[str] = []
    h = _host(log)
    assert h.adapters == (h.media, h.devices, None, None)
    app.close_all(SimpleNamespace(stop=lambda: log.append("audio")), *h.adapters)
    assert log == ["media.close", "bridge.close", "hands.close", "midi.close", "pad.close",
                   "audio"]
    assert all(d.io is None for d in h.devices) and h.pad is None


def test_a_linked_clocks_link_is_closed_before_the_devices():
    log: list[str] = []
    h = _host(log)
    h.clock = SimpleNamespace(link=SimpleNamespace(close=lambda: log.append("link.close")))
    app.close_all(SimpleNamespace(stop=lambda: log.append("audio")), *h.adapters)
    assert log[:2] == ["link.close", "media.close"]


def test_both_exits_destroy_every_window_before_terminate(monkeypatch):
    """Both exits destroy each window themselves first, `None` skipped, one
    that raises stopping none, and the restart does so before terminate."""
    log: list[str] = []

    def destroy(w):
        log.append(f"destroy {w}")
        if w == "bad":
            raise RuntimeError("gone")

    monkeypatch.setattr(app, "glfw", SimpleNamespace(
        destroy_window=destroy, terminate=lambda: log.append("terminate")))
    app._destroy_windows(["w2", None, "bad", "ctrl", "render"])
    assert log == ["destroy w2", "destroy bad", "destroy ctrl", "destroy render"]

    # the restart: the windows go after the closes and before terminate and execv
    log.clear()
    monkeypatch.setattr(app.os, "execv", lambda *a: log.append("execv"))
    audio = SimpleNamespace(stop=lambda: log.append("audio"))
    app._restart(audio, (), windows=["ctrl", "render"])
    assert log == ["audio", "destroy ctrl", "destroy render", "terminate", "execv"]


def test_the_media_exit_joins_everything_within_two_seconds(tmp_path):
    """The app's media close — every channel's
    source closed and its thread joined, the folder's timer stopped, the
    proxy worker and the pool let go — ends well inside 2 s, and leaves no
    media thread of the channels' or the folder's running."""
    lib = tmp_path / "lib"
    media = app._open_media(str(lib), tmp_path / "home")
    assert media.folder.shared == lib / "media" and media.folder.local == tmp_path / "home" / "media"
    assert media.state.resolver.proxy_cache == tmp_path / "home" / "media-cache" / "proxies"
    op = FakeOpener(thread=True)
    media.state.opener = op
    media.state.resolver.path = lambda sid: Path("/x")
    media.state.hold("abcd")
    for c in "abcd":
        media.state.assign(c, 0, f"local:{c}.png")
    media.poll(1 / 60, 0.0)
    assert op.opens == 4
    t = time.monotonic()
    media.close()
    assert time.monotonic() - t < 2.0
    assert op.closes == 4
    left = [th.name for th in threading.enumerate()
            if th.name.startswith(("media-fake-", "media-folder-watch"))]
    assert left == []
    other = app._open_media("", tmp_path / "home2")      # no library path: no shared folder
    assert other.folder.shared is None
    other.close()


@pytest.mark.slow
def test_the_app_exits_within_two_seconds_with_reads_and_a_transcode_stuck(tmp_path):
    """With every pool worker stuck in a
    cloud file's read, a thumbnail job and a transcode running and a
    video stuck opening, the app's close path (`close_all`, one shared
    deadline) returns and the interpreter exits — no worker joined at
    exit — inside 2 s of the close starting."""
    script = tmp_path / "stuck_exit.py"
    script.write_text(_STUCK_EXIT)
    p = subprocess.Popen([sys.executable, str(script), str(tmp_path)], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, cwd=Path(__file__).parents[2])
    try:
        out, err = p.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
        out, err = p.communicate()
        pytest.fail(f"the process never exited: {out!r} {err[-2000:]!r}")
    ended = time.time()
    assert p.returncode == 0, err[-2000:]
    lines = dict(line.split(" ", 1) for line in out.splitlines() if " " in line)
    assert float(lines["closed"]) < 2.0, out
    assert ended - float(lines["closing"]) < 2.0, (ended, out)


@pytest.mark.skipif(sys.platform != "darwin", reason="⌘Q is the Mac's own menu item")
def test_cmd_q_asks_the_loop_to_quit_and_never_ends_the_process(gl_window_ok, tmp_path):
    """⌘Q reaches the loop, so the one teardown runs.

    GLFW builds the Mac's application menu at `glfwInit`, and its Quit item
    is `terminate:` on NSApp — which on its own would end the process under
    the loop, with the audio stream, the devices, the publishers and the
    panel's layout all unsaved. GLFW's own application delegate answers
    `applicationShouldTerminate:` with NSTerminateCancel and asks every
    window to close instead, which is the door `Host.quit` and the close
    button use. Nothing of ours has to be installed for that; this holds it,
    so a GLFW whose delegate stopped cancelling is caught here.
    """
    import gl_probe

    script = tmp_path / "cmd_q.py"
    script.write_text(_CMD_Q)
    p = subprocess.run([sys.executable, str(script), *gl_probe.APPKIT_ARGS],
                       capture_output=True, text=True, timeout=30, check=False,
                       cwd=Path(__file__).parents[2])
    said = dict(line.split(" ", 1) for line in p.stdout.splitlines() if " " in line)
    # the process is still ours after the ⌘Q, and the window was asked to close
    assert said.get("alive") == "after-cmd-q", (p.returncode, p.stdout, p.stderr[-2000:])
    assert said["handled"] == "True", p.stdout
    assert said["should_close"] == "1", p.stdout


def test_the_first_ctrl_c_asks_the_loop_to_quit_and_arms_the_backstop(no_deadline_of_its_own,
                                                                      handler):
    """It asks — and leaves nothing resting on the asking being heard."""
    fire, quitting, clock, forced = handler
    assert not quitting.asked and not quitting.armed
    clock[0] = 7.0
    fire(signal.SIGINT, None)
    assert quitting.asked and quitting.at == 7.0 and not forced
    assert quitting.armed
    assert signal.getsignal(signal.SIGALRM) is signal.SIG_DFL, "the kernel does this one"
    assert 0 < signal.getitimer(signal.ITIMER_REAL)[0] <= app.QUIT_HARD_S


def test_the_restore_disarms_the_backstop_and_gives_the_signals_back(no_deadline_of_its_own,
                                                                     handler):
    """What `main` does on its way out: a tool that calls it goes on owning
    its own Ctrl-C, and the alarm set for a quit that finished is gone."""
    fire, quitting, _, _ = handler
    before = signal.getsignal(signal.SIGALRM)
    fire(signal.SIGINT, None)
    app._restore_quit_signals(quitting)
    assert not quitting.armed and signal.getitimer(signal.ITIMER_REAL)[0] == 0
    assert signal.getsignal(signal.SIGINT) is not fire
    assert signal.getsignal(signal.SIGALRM) is before, "SIGALRM was left at SIG_DFL"


def test_a_deadline_someone_else_set_is_never_taken_over(handler):
    """SIGALRM is one timer for the whole process. A caller that had a
    deadline of its own running when it called `main` keeps it, to the
    second: this quit is the one that goes without a backstop, because
    theirs is not ours to shorten, and a restore putting back an
    approximation of what is left is not the same promise."""
    fire, quitting, _, _ = handler
    signal.setitimer(signal.ITIMER_REAL, 30.0)      # a caller's, running
    try:
        fire(signal.SIGINT, None)
        assert quitting.asked, "the quit is still asked for"
        assert not quitting.armed, "it armed over a deadline that was not its own"
        assert signal.SIGALRM not in quitting.before, "it took SIGALRM's handler too"
        assert 25.0 < signal.getitimer(signal.ITIMER_REAL)[0] <= 30.0, "the caller's deadline"
        app._restore_quit_signals(quitting)
        assert signal.getitimer(signal.ITIMER_REAL)[0] > 25.0, "the restore cancelled theirs"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


@pytest.mark.parametrize(("gap", "forced_exits"),
                         [(app.QUIT_GRACE_S - 0.01, []), (app.QUIT_GRACE_S, [1])],
                         ids=["inside_the_grace_window", "after_the_grace_window"])
def test_a_second_ctrl_c_is_a_double_tap_inside_the_grace_window_and_an_exit_after_it(
        handler, gap, forced_exits):
    """Mashing Ctrl-C must not take the teardown away from a quit that is
    already under way; the escape hatch for a teardown that wedges is the
    only exit that skips it."""
    fire, quitting, clock, forced = handler
    fire(signal.SIGINT, None)
    clock[0] = gap
    fire(signal.SIGINT, None)
    assert forced == forced_exits
    if not forced_exits:
        assert quitting.at == 0.0


def test_sigterm_is_left_to_the_kernel(handler):
    """Installing leaves SIGTERM exactly as it was, so the kernel's default
    disposition still holds it."""
    fire, quitting, _, _ = handler
    assert signal.getsignal(signal.SIGTERM) is not fire
    assert signal.SIGTERM not in quitting.before
    again = app._install_quit_signals(quitting)
    assert again is quitting and signal.getsignal(signal.SIGINT) is not fire
    assert signal.getsignal(signal.SIGTERM) is not quitting.handler


def test_caffeinate_holds_display_and_idle_sleep_tied_to_our_pid():
    a = app.Awake(pid=4321, popen=FakeProc, which=lambda _: "/usr/bin/caffeinate",
                  platform="darwin")
    assert a.note == ""
    assert a.proc.args == ["/usr/bin/caffeinate", "-d", "-i", "-w", "4321"]
    proc = a.proc
    a.close()
    assert proc.terminated and proc.waited and a.proc is None
    a.close()                                   # a second close is nothing


def test_no_mac_or_no_caffeinate_is_a_note_never_a_raise():
    a = app.Awake(popen=FakeProc, which=lambda _: "/x", platform="linux")
    assert a.proc is None and "not macOS" in a.note
    a = app.Awake(popen=FakeProc, which=lambda _: None, platform="darwin")
    assert a.proc is None and "no caffeinate" in a.note

    def boom(*_a, **_k):
        raise OSError("denied")
    a = app.Awake(popen=boom, which=lambda _: "/x", platform="darwin")
    assert a.proc is None and "denied" in a.note
    a.close()


def test_keep_awake_is_on_unless_the_config_turns_it_off(monkeypatch):
    made = []
    monkeypatch.setattr(app, "Awake", lambda: made.append(1) or type("A", (), {"note": ""})())
    assert app._open_awake({"output": {"keep_awake": False}}) is None
    assert made == []
    assert app._open_awake({"output": {}}) is not None
    assert app._open_awake({"output": {"keep_awake": True}}) is not None
    assert len(made) == 2


@pytest.mark.slow
@pytest.mark.skipif(sys.platform != "darwin", reason="caffeinate is macOS's")
def test_the_real_caffeinate_holds_off_display_sleep_and_lets_go():
    def held() -> bool:
        out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True,
                             text=True, check=False).stdout
        return any(f"pid {a.proc.pid}(caffeinate)" in line and "PreventUserIdleDisplaySleep"
                   in line for line in out.splitlines()) if a.proc else False
    a = app.Awake()
    try:
        assert a.proc is not None, a.note
        for _ in range(20):                     # caffeinate takes a moment to assert
            if held():
                break
            time.sleep(0.05)
        assert held()
    finally:
        proc = a.proc
        a.close()
    assert proc.poll() is not None
