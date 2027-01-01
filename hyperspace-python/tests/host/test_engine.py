"""The per-user engine, for real: ``hyperspace engine start --no-window`` runs the
app in the background with no window shown, the verbs land through its control
server and are refused in its words, a second start is refused, ``stop`` leaves
nothing behind, and a crashed engine's lock does not stop the next start."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from hyperspace import cli, daemon, machinestore, panelwatch

ROOT = Path(__file__).resolve().parents[2]
CLI = [sys.executable, "-c", "from hyperspace.cli import run; run()"]
KINETIC_TUNNEL = ROOT / "loadable" / "kinetic" / "kinetic-tunnel.json"
UP_S = 110.0       # startup, as slow as a loaded runner's software GL makes it
ASK_S = 60.0       # one verb, a frame or two at most once the engine runs


@pytest.fixture
def rig(gl_window_ok):
    """A home with a library holding kinetic-tunnel and no dream, and an engine folder of
    its own (short: its sockets' paths have a limit); any engine left running
    is killed after."""
    top = Path(tempfile.mkdtemp(prefix="hs-"))
    home, base = top / "h", top / "e"
    library = home / "library"
    (library / "loadable" / "kinetic").mkdir(parents=True)
    shutil.copy(KINETIC_TUNNEL, library / "loadable" / "kinetic" / KINETIC_TUNNEL.name)
    machinestore.write(home, machinestore.LIBRARY, {"path": str(library)})
    machinestore.write(home, "dream", {"enabled": False})
    env = dict(os.environ, HYPERSPACE_HOME=str(home), **{daemon.ENV: str(base)})
    env.pop("HYPERSPACE_FRAMES", None)

    def hs(*argv: str, timeout: float = ASK_S) -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, *argv], cwd=str(ROOT), env=env, capture_output=True, text=True,
                              timeout=timeout, check=False)

    try:
        yield hs, base, home
    finally:
        pid = daemon.holder(base)
        if pid and pid > 0:
            os.kill(pid, signal.SIGKILL)
        shutil.rmtree(top, ignore_errors=True)


def _started(got: subprocess.CompletedProcess, base: Path) -> int:
    assert got.returncode == cli.OK, got.stdout + got.stderr
    assert "no window shown" in got.stdout
    pid = daemon.holder(base)
    assert pid and daemon.alive(pid)
    return pid


def _gone(pid: int, within: float = 10.0) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if not daemon.alive(pid):
            return True
        time.sleep(0.1)
    return False


@pytest.mark.slow
@pytest.mark.timeout(UP_S + 6 * ASK_S)
def test_an_engine_starts_takes_the_verbs_and_stops_leaving_nothing(rig):
    hs, base, _home = rig
    pid = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10), base)
    ctl = daemon.control_dir(base)
    found = json.loads((ctl / daemon.DISCOVERY).read_text())
    assert daemon.owner(base)["pid"] == pid == found["pid"]

    again = hs("engine", "start", "--no-window")
    assert again.returncode == cli.REFUSED
    assert again.stderr.strip() == daemon.TAKEN_WORDS.format(pid=pid)

    st = hs("engine", "status")
    assert st.returncode == cli.OK, st.stderr
    assert f"pid {pid}" in st.stdout and found["cmd"] in st.stdout
    assert f"panel: {panelwatch.NONE_WORDS}" in st.stdout       # --no-window: no panel either
    assert "clients: 0" in st.stdout                           # …and the engine holds no session
    said = re.search(r"^first frame (\d+\.\d) s after launch$", daemon.log_path(base).read_text(), re.MULTILINE)
    assert said and float(said[1]) < UP_S                     # said once its first frame ran

    got = hs("load", "kinetic/kinetic-tunnel")                  # as a pad loads it: off air
    assert got.returncode == cli.OK, got.stderr
    assert got.stdout.strip().endswith("off air"), got.stdout
    got = hs("load", "--air", "kinetic/kinetic-tunnel")
    assert got.returncode == cli.OK, got.stderr
    assert got.stdout.strip().endswith("on air"), got.stdout
    got = hs("load", "kinetic/no-such-patch")
    assert got.returncode == cli.REFUSED
    assert got.stderr.strip() == "refused (nothing): no patch 'kinetic/no-such-patch' in loadable"

    got = hs("set", "kaleido.1.segments", "8")
    assert got.returncode == cli.OK and got.stdout.strip() == "kaleido.1.segments = 8", got.stderr
    got = hs("set", "kaleido.1.zoom", "40%")
    assert got.returncode == cli.OK and got.stdout.startswith("kaleido.1.zoom = "), got.stderr
    got = hs("set", "kaleido.1.nothing", "1")
    assert got.returncode == cli.REFUSED
    assert got.stderr.startswith("refused (no-param): there is no param kaleido.1.nothing")
    got = hs("set", "kaleido.1.segments", "spiral")
    assert got.returncode == cli.REFUSED and got.stderr.startswith("refused ("), got.stderr

    got = hs("record", "--format", "hd", "--for", "1s")
    assert got.returncode == cli.OK, got.stdout + got.stderr
    line = got.stdout.strip().splitlines()[-1]
    assert line.startswith("saved "), line
    assert Path(line.removeprefix("saved ").rsplit(" (", 1)[0]).is_file()

    got = hs("engine", "stop")
    assert got.returncode == cli.OK and got.stdout.strip() == f"the engine (pid {pid}) has stopped"
    assert _gone(pid)
    assert daemon.holder(base) is None and not (base / daemon.LOCK).exists()
    assert sorted(p.name for p in ctl.iterdir()) == []      # no lock, log, discovery or socket
    assert hs("engine", "status").returncode == cli.NO_ENGINE


@pytest.mark.slow
@pytest.mark.timeout(2 * UP_S + 4 * ASK_S)
def test_a_crashed_engines_lock_and_files_do_not_stop_the_next_start(rig):
    hs, base, _home = rig
    pid = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10), base)
    os.kill(pid, signal.SIGKILL)
    assert _gone(pid)
    assert (base / daemon.LOCK).exists() and daemon.owner(base) is not None     # left behind
    assert hs("engine", "status").returncode == cli.NO_ENGINE

    second = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10), base)
    assert second != pid and daemon.owner(base)["pid"] == second
    got = hs("set", "shape.1.speed", "25%")
    assert got.returncode == cli.OK, got.stderr
    assert hs("engine", "stop").returncode == cli.OK
    assert _gone(second)


@pytest.mark.slow
@pytest.mark.timeout(UP_S + 4 * ASK_S)
def test_a_panel_process_attaches_to_the_engine_draws_its_frames_and_goes(rig):
    hs, base, _home = rig
    pid = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10), base)
    got = hs("panel", "--frames", "60")
    assert got.returncode == 0, got.stdout + got.stderr
    assert "panel: 60 frames, connected 1×" in got.stdout and "Traceback" not in got.stderr, got.stderr
    st = hs("engine", "status")
    assert st.returncode == cli.OK and f"pid {pid}" in st.stdout, st.stderr
    assert "(panel)" not in st.stdout                         # its bye ended its session
    assert hs("engine", "stop").returncode == cli.OK and _gone(pid)


@pytest.mark.slow
@pytest.mark.timeout(UP_S + 4 * ASK_S)
def test_kill_usr1_dumps_an_engine_into_its_stall_log_each_dump_whole(rig):
    hs, base, home = rig
    pid = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10), base)
    log = home / "stall.log"

    def whole() -> int:
        """The dumps with the engine's own thread, the last of one: its first frame is a module's."""
        return len(re.findall(r" in <module>\n(?!  File)", log.read_text() + "\n"))
    for n in (1, 2):                                  # the second while the engine moves the first
        end = time.monotonic() + ASK_S
        while time.monotonic() < end and whole() < n:
            # (CPython cuts a dump short where a thread ends under it, as some do at the launch: asked again)
            os.kill(pid, signal.SIGUSR1)
            with contextlib.suppress(AssertionError):
                _within(lambda n=n: whole() >= n, 1.0)
    text = log.read_text()
    assert whole() >= 2 and daemon.alive(pid), text[-2000:]
    # every line one faulthandler writes in a dump (a thread caught in a
    # collection has "  Garbage-collecting" over its frames)
    assert all(ln.startswith(("Current thread", "Thread 0x", "  File ", "  <", "<"))
               or ln == "  Garbage-collecting" or not ln
               for ln in text.splitlines()), text[-2000:]
    assert hs("engine", "stop").returncode == cli.OK and _gone(pid)
    assert sorted(p.name for p in home.glob("stall.log*")) == ["stall.log"]


@pytest.mark.timeout(2 * UP_S + 6 * ASK_S)
def test_a_panel_whose_engine_is_killed_waits_idle_and_finds_the_engine_started_again(rig):
    hs, base, home = rig
    first = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10), base)
    env = dict(os.environ, HYPERSPACE_HOME=str(home), **{daemon.ENV: str(base)})
    env.pop("HYPERSPACE_FRAMES", None)
    panel = subprocess.Popen([*CLI, "panel"], cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
    try:
        before = _within(lambda: _panel_sessions(hs), UP_S)
        os.kill(first, signal.SIGKILL)
        assert _gone(first)
        time.sleep(2.0)                                         # it has seen the engine go
        cpu = _cpu_s(panel.pid)
        time.sleep(IDLE_S)
        if cpu is not None:                                     # waiting is no busy loop
            assert _cpu_s(panel.pid) - cpu < 0.25 * IDLE_S, "the waiting panel spins"
        assert panel.poll() is None
        second = _started(hs("engine", "start", "--no-window", "--wait", str(UP_S), timeout=UP_S + 10),
                          base)
        assert second != first
        again = _within(lambda: _panel_sessions(hs), ASK_S)    # a new session with the new engine
        assert again and panel.poll() is None, before
        assert hs("engine", "stop").returncode == cli.OK and _gone(second)
        time.sleep(1.0)
        assert panel.poll() is None                             # unsupervised: it waits for the next
        panel.terminate()
        assert panel.wait(timeout=ASK_S) == 1
    finally:
        if panel.poll() is None:
            panel.kill()
        _out, err = panel.communicate()
    assert "Traceback" not in err, err


IDLE_S = 3.0       # how long a panel with no engine is watched for its CPU


def _cpu_s(pid: int) -> float | None:
    """`pid`'s CPU time so far in seconds, where /proc says it; else None."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except OSError:
        return None
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def _panel_sessions(hs) -> set[str]:
    """The panel sessions the engine lists (``panel``, ``panel.2`` …)."""
    st = hs("engine", "status")
    assert st.returncode == cli.OK, st.stderr
    return {line.split()[0] for line in st.stdout.splitlines()
            if line.startswith("  panel") and "(panel)" in line}


def _panel_pid(hs) -> int | None:
    st = hs("engine", "status")
    line = next((x for x in st.stdout.splitlines() if x.startswith("panel: ")), "")
    found = re.search(r"its own process, pid (\d+)", line)
    return int(found.group(1)) if found else None


def _within(what, within: float = ASK_S):
    end = time.monotonic() + within
    while time.monotonic() < end:
        got = what()
        if got:
            return got
        time.sleep(0.2)
    raise AssertionError(f"not within {within} s")


@pytest.mark.slow
@pytest.mark.timeout(UP_S + 8 * ASK_S)
def test_an_engine_supervises_its_panel_process_and_starts_it_again_when_killed(rig):
    hs, base, _home = rig
    pid = _started(hs("engine", "start", "--no-window", "--panel", "process", "--wait", str(UP_S),
                      timeout=UP_S + 10), base)
    first = _within(lambda: _panel_sessions(hs))              # the panel said hello
    assert first == {"panel"}                                 # the only one: the engine holds none
    panel = _panel_pid(hs)
    assert panel is not None and daemon.alive(panel)
    os.kill(panel, signal.SIGKILL)
    second = _within(lambda: (got := _panel_sessions(hs)) and not got & first and got)
    again = _panel_pid(hs)
    assert again is not None and again != panel                # started again, and said hello again
    got = hs("panel", "restart")
    assert got.returncode == cli.OK and got.stdout.startswith("panel: its own process"), got.stderr
    _within(lambda: (got := _panel_sessions(hs)) and not got & second)
    last = _panel_pid(hs)
    assert last is not None and last != again
    assert hs("engine", "stop").returncode == cli.OK and _gone(pid)
    assert _gone(last)                                          # the panel goes with it
