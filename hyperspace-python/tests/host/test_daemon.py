"""The per-user engine's lock, its files and its control entry, and the command
line's reading of what it is given, with no engine running."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from hyperspace import cli, daemon, detected, machinestore

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def base():
    # ipc paths are short: a folder straight under the temp dir
    d = Path(tempfile.mkdtemp(prefix="hs-"))
    yield d
    for p in sorted(d.rglob("*"), reverse=True):
        p.unlink() if not p.is_dir() else p.rmdir()
    d.rmdir()


# ---- the lock ----


def test_one_engine_holds_the_lock_and_a_second_is_refused_in_words(base):
    (base / daemon.LOG).write_text("this run's words\n")
    held = daemon.hold(base)
    assert isinstance(held, daemon.Held)
    assert daemon.holder(base) == os.getpid()
    again = daemon.hold(base)
    assert again == daemon.TAKEN_WORDS.format(pid=os.getpid())
    held.release()
    assert daemon.holder(base) is None and list(base.iterdir()) == []      # the log goes too
    held.release()                                   # once is all it does
    second = daemon.hold(base)
    assert isinstance(second, daemon.Held)
    second.release()


HOLD = """
import sys, time
from hyperspace import daemon
held = daemon.hold(sys.argv[1])
print("held" if isinstance(held, daemon.Held) else held, flush=True)
time.sleep(60)
"""


def test_a_crashed_engines_lock_file_holds_nothing(base):
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(base)], cwd=str(ROOT),
                         stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "held"
        assert daemon.holder(base) == p.pid
        assert daemon.hold(base) == daemon.TAKEN_WORDS.format(pid=p.pid)
    finally:
        p.send_signal(signal.SIGKILL)
        p.wait()
    assert (base / daemon.LOCK).exists()             # left behind…
    assert daemon.holder(base) is None               # …and held by no one
    held = daemon.hold(base)
    assert isinstance(held, daemon.Held) and daemon.holder(base) == os.getpid()
    held.release()


# the main thread alone ends, leaving the process's other thread running
MAIN_THREAD_ENDS = """
import ctypes, sys, threading, time
from pathlib import Path
from hyperspace import daemon
held = daemon.hold(Path(sys.argv[1]))
threading.Thread(target=time.sleep, args=(60,)).start()
print("up", flush=True)
ctypes.CDLL(None).pthread_exit(None)
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_a_process_runs_until_its_last_thread_has_ended(base):
    """A killed engine's main thread can be a zombie while its other threads,
    still ending, hold the lock: `alive` says it runs until the lock is free."""
    child = subprocess.Popen([sys.executable, "-c", MAIN_THREAD_ENDS, str(base)],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline() == "up\n"
        stat = Path(f"/proc/{child.pid}/stat")
        end = time.monotonic() + 10
        while stat.read_text().rsplit(")", 1)[-1].split()[0] != "Z":
            assert time.monotonic() < end, "the main thread did not end"
            time.sleep(0.01)
        assert daemon.holder(base) == child.pid
        assert daemon.alive(child.pid)
    finally:
        child.kill()
        child.wait()
        child.stdout.close()
    assert not daemon.alive(child.pid) and daemon.holder(base) is None


def test_what_a_dead_engine_left_is_removed_and_another_engines_is_not(base):
    ctl = daemon.control_dir(base)
    sock = ctl / "cmd.sock"
    sock.write_text("")
    (ctl / daemon.DISCOVERY).write_text(json.dumps({"pid": 4242, "cmd": f"ipc://{sock}"}))
    (ctl / daemon.OWNER).write_text(json.dumps({"pid": 4242, "cmd": f"ipc://{sock}"}))
    (base / daemon.LOCK).write_text("4242\n")
    assert daemon.leftovers(9999, base) == []                          # not its files
    gone = daemon.leftovers(4242, base)
    assert {p.name for p in gone} == {"cmd.sock", daemon.DISCOVERY, daemon.OWNER, daemon.LOCK}
    assert list(ctl.iterdir()) == []


def test_the_engines_folder_is_the_variables_else_the_users(monkeypatch, tmp_path):
    monkeypatch.setenv(daemon.ENV, str(tmp_path))
    assert daemon.folder() == daemon.control_dir() == tmp_path       # one runtime folder
    monkeypatch.delenv(daemon.ENV)
    assert daemon.folder() == Path("~/.hyperspace/control").expanduser()


def test_owner_reads_none_when_there_is_none_or_it_will_not_read(base):
    assert daemon.owner(base) is None
    (daemon.control_dir(base) / daemon.OWNER).write_text("{half")
    assert daemon.owner(base) is None


# ---- the control entry ----


def _control(store) -> dict:
    entries, _problems, _notes = store.checked()
    return next(e for e in entries if e["kind"] == "control")


def _own(engine: bool, base) -> tuple:
    return tuple((*o[:2], daemon.control(base)) if engine and o[1] == "control" else o
                 for o in detected.OWN)


def test_the_app_serves_control_always_and_as_this_macs_settings_say(tmp_path, base):
    machinestore.write(tmp_path, machinestore.DEVICES,
                       {"control": {"transport": "tcp", "roles": ["performer"], "enabled": False}})
    store = detected.DeviceSet(detected.Detector(tmp_path, scans={}),
                               own=_own(False, base))
    got = _control(store)
    assert got["transport"] == "tcp" and got["roles"] == ["performer"] and "owner" not in got
    assert got["enabled"] is True, "every source comes in by it"


def test_the_engine_lays_its_server_over_this_macs_settings_for_its_run_alone(tmp_path, base):
    machinestore.write(tmp_path, machinestore.DEVICES,
                       {"control": {"transport": "tcp", "roles": ["performer"], "enabled": False}})
    before = machinestore.read(tmp_path, machinestore.DEVICES)
    store = detected.DeviceSet(detected.Detector(tmp_path, scans={}),
                               own=_own(True, base))
    got = _control(store)
    assert got["enabled"] is True and got["owner"] is True and got["dir"] == str(base)
    assert got["transport"] == "tcp" and got["roles"] == ["performer"]      # this Mac's own
    assert _control(store) == got                                          # every relist
    assert machinestore.read(tmp_path, machinestore.DEVICES) == before    # nothing kept


# ---- the command line ----


@pytest.mark.parametrize("raw, form, args", [
    ("40%", None, {"norm": 0.4}),
    ("0.4", "norm", {"norm": 0.4}),
    ("on", None, {"on": True}),
    ("off", None, {"on": False}),
    ("0.25", None, {"value": 0.25}),
    ("-3", None, {"value": -3.0}),
    ("spiral", None, {"choice": "spiral"}),
    ("12", "choice", {"choice": "12"}),
    ("on", "choice", {"choice": "on"}),
    ("hello there", "text", {"text": "hello there"}),
])
def test_a_set_reads_its_value_as_it_looks_or_as_told(raw, form, args):
    assert cli.value_args(raw, form) == args


@pytest.mark.parametrize("raw, form", [("loud", "value"), ("maybe", "on")])
def test_a_value_that_is_not_its_form_is_refused_in_words(raw, form):
    with pytest.raises(ValueError, match=repr(raw)):
        cli.value_args(raw, form)


@pytest.mark.parametrize("raw, s", [("30s", 30.0), ("2m", 120.0), ("1h", 3600.0), ("500ms", 0.5),
                                    ("90", 90.0), ("1.5m", 90.0)])
def test_a_duration_reads_in_its_unit(raw, s):
    assert cli.seconds(raw) == pytest.approx(s)


def test_a_duration_that_does_not_read_is_said():
    with pytest.raises(Exception, match="30s, 2m or 1h"):
        cli.seconds("soon")


def test_no_verb_is_the_app_as_it_always_was(monkeypatch):
    from hyperspace import app

    ran = []
    monkeypatch.setattr(app, "run", lambda: ran.append("app"))
    for argv in ([], ["--laptop"], ["--engine", "--no-window"]):
        monkeypatch.setattr(sys, "argv", ["hyperspace", *argv])
        cli.run()
    assert ran == ["app", "app", "app"]


def test_a_verb_with_no_engine_says_so_and_exits_3(monkeypatch, base, capsys):
    monkeypatch.setenv(daemon.ENV, str(base))
    for argv in (["set", "shape.1.speed", "40%"], ["engine", "status"]):
        assert cli.main(argv) == cli.NO_ENGINE
    said = capsys.readouterr()
    assert said.err.count("no engine runs") == 1 and said.out.count("no engine runs") == 1
    assert cli.main(["engine", "stop"]) == cli.OK                     # nothing to stop


def test_a_command_line_that_does_not_read_exits_2():
    with pytest.raises(SystemExit) as e:
        cli.main(["publish", "spout", "on"])
    assert e.value.code == cli.USAGE


LIGHT = """
import sys
from hyperspace import cli
cli.wire()
print(" ".join(sorted(m for m in sys.modules if m.split(".")[0] == "hyperspace")))
"""


def test_the_command_line_imports_nothing_of_the_engines():
    out = subprocess.run([sys.executable, "-c", LIGHT], cwd=str(ROOT), capture_output=True,
                         text=True, check=True, timeout=60)
    assert out.stdout.split() == ["hyperspace", "hyperspace.cli", "hyperspace.daemon"]
    assert "zmq" in subprocess.run([sys.executable, "-c", LIGHT + "print(sorted(sys.modules))"],
                                   cwd=str(ROOT), capture_output=True, text=True, check=True,
                                   timeout=60).stdout


def test_a_look_at_the_lock_does_not_turn_an_engine_away(base):
    import fcntl
    import threading

    path = base / daemon.LOCK
    path.write_text("")
    fd = os.open(path, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_SH)               # `holder` looking, as an engine starts
    threading.Timer(0.05, lambda: os.close(fd)).start()
    held = daemon.hold(base)
    assert isinstance(held, daemon.Held), held
    held.release()


def test_a_restart_runs_the_command_line_it_was_given(monkeypatch):
    from hyperspace import app

    monkeypatch.setattr(sys, "argv", ["/venv/bin/hyperspace", "--engine"])
    assert app._command_line() == [sys.executable, "/venv/bin/hyperspace", "--engine"]
    monkeypatch.setattr(sys, "argv", ["-c", "--engine", "--no-window"])
    monkeypatch.setattr(sys, "orig_argv", ["python", "-c", "from hyperspace.cli import run; run()",
                                           "--engine", "--no-window"])
    assert app._command_line() == [sys.executable, "-c", "from hyperspace.cli import run; run()",
                                   "--engine", "--no-window"]


class FakeEngine:
    """What `do_record` reads of a session: the snapshot, the batches it sends,
    and the events, each `poll` handing the next list (or raising it)."""

    def __init__(self, recording: bool = False, events=()):
        self.recording, self.events, self.sent = recording, list(events), []

    def snapshot(self):
        return {"values": {"columns": ["id", "base"], "rows": [[cli.RECORD_ON, self.recording]]}}

    def batch(self, commands, label="", epoch=None):
        self.sent.extend((c["id"], c.get("on")) for c in commands)
        return cli.wire().Reply(True, results=[{}])

    def poll(self, wait=0.0):
        got = self.events.pop(0) if self.events else []
        if isinstance(got, BaseException):
            raise got
        return got


def test_a_recording_already_running_is_refused_and_left_alone(capsys):
    eng = FakeEngine(recording=True)
    assert cli.do_record(eng, None, None, 1.0) == cli.REFUSED
    assert eng.sent == [] and "being recorded already" in capsys.readouterr().err


def test_a_ctrl_c_before_the_recorder_starts_stops_what_it_asked(capsys):
    eng = FakeEngine(events=[KeyboardInterrupt()])
    assert cli.do_record(eng, None, None, 1.0) == cli.REFUSED
    assert eng.sent == [(cli.RECORD_ON, True), (cli.RECORD_ON, False)]


def test_a_start_that_fails_is_said_in_the_recorders_words_and_asked_off(capsys):
    line = "error: could not start: no folder to record into"
    eng = FakeEngine(events=[[{"kind": "recorder", "on": False, "made": 0, "error": True, "line": line}]])
    assert cli.do_record(eng, None, None, 1.0) == cli.REFUSED
    assert capsys.readouterr().err.strip() == f"the recorder did not start: {line}"
    assert eng.sent[-1] == (cli.RECORD_ON, False)


def test_an_earlier_files_finish_landing_first_is_not_taken_for_this_start(capsys):
    eng = FakeEngine(events=[
        [{"kind": "recorder", "on": False, "made": 3, "error": False, "line": "saved /m/a.mp4 (05:00)",
          "file": "", "done": ["a.mp4"]}],
        [{"kind": "recorder", "on": True, "made": 3, "error": False, "line": "REC", "file": "b.mp4",
          "done": ["a.mp4"]}],
        [], [{"kind": "recorder", "on": False, "made": 4, "error": False, "line": "saved /m/b.mp4 (00:01)",
              "file": "", "done": ["a.mp4", "b.mp4"]}]])
    assert cli.do_record(eng, None, None, 0.0) == cli.OK
    assert capsys.readouterr().out.splitlines()[-1] == "saved /m/b.mp4 (00:01)"
    assert eng.sent == [(cli.RECORD_ON, True), (cli.RECORD_ON, False)]


def test_a_recording_waits_for_its_file_and_says_where_it_is(capsys):
    eng = FakeEngine(events=[[{"kind": "recorder", "on": True, "made": 2, "line": "REC", "file": "a.mp4",
                               "done": []}],
                             [], [{"kind": "recorder", "on": False, "made": 3, "line": "saved /m/a.mp4 (00:01)",
                                   "file": "", "done": ["a.mp4"]}]])
    assert cli.do_record(eng, None, None, 0.0) == cli.OK
    assert capsys.readouterr().out.splitlines()[-1] == "saved /m/a.mp4 (00:01)"
    assert eng.sent == [(cli.RECORD_ON, True), (cli.RECORD_ON, False)]


def test_an_earlier_recordings_file_finishing_is_not_this_ones(capsys):
    """A recording left finishing (its command line stopped waiting) ends while the next
    records: that file's event is not the next one's file saved."""
    eng = FakeEngine(events=[
        [{"kind": "recorder", "on": True, "made": 2, "line": "REC", "file": "b.mp4", "done": []}],
        [{"kind": "recorder", "on": True, "made": 3, "line": "REC", "file": "b.mp4", "done": ["a.mp4"]}],
        [{"kind": "recorder", "on": False, "made": 3, "line": "saved /m/a.mp4 (05:00)", "file": "",
          "done": ["a.mp4"]}],
        [],
        [{"kind": "recorder", "on": False, "made": 4, "line": "saved /m/b.mp4 (00:10)", "file": "",
          "done": ["a.mp4", "b.mp4"]}]])
    assert cli.do_record(eng, None, None, 60.0) == cli.OK
    assert capsys.readouterr().out.splitlines()[-1] == "saved /m/b.mp4 (00:10)"
    assert not eng.events                        # it waited for b's own event


def test_an_engine_that_did_not_run_keeps_its_log_to_say_why(base):
    (base / daemon.LOG).write_text("engine: the control server did not open\n")
    held = daemon.hold(base)
    held.release(keep_log=True)
    assert [p.name for p in base.iterdir()] == [daemon.LOG]


def test_a_timed_recording_counts_from_when_its_encoder_takes_frames_not_its_ask(capsys, monkeypatch):
    starting = {"kind": "recorder", "on": True, "starting": True, "made": 0, "line": "starting", "file": "a.mp4",
                "done": []}
    monkeypatch.setattr(cli, "RECORD_START_S", 0.2)
    monkeypatch.setattr(cli, "WARM_S", 0.0)
    eng = FakeEngine(events=[[starting]])
    assert cli.do_record(eng, None, None, 1.0) == cli.REFUSED     # still loading: no clip counted yet
    assert "did not start" in capsys.readouterr().err
    eng = FakeEngine(events=[
        [starting],
        [{**starting, "starting": False, "line": "REC"}],
        [], [{"kind": "recorder", "on": False, "made": 1, "line": "saved /m/a.mp4 (00:01)", "file": "",
              "done": ["a.mp4"]}]])
    assert cli.do_record(eng, None, None, 0.0) == cli.OK
    assert capsys.readouterr().out.splitlines()[-1] == "saved /m/a.mp4 (00:01)"
    assert eng.sent == [(cli.RECORD_ON, True), (cli.RECORD_ON, False)]
