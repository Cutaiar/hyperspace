"""`tools/panel_suite`: it edits only an engine it started, it sends real input
only to what it started, its report fails what did not run, and a run of it
drives a real engine and panel."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hyperspace import daemon

SUITE = Path(__file__).resolve().parents[2] / "tools" / "panel_suite"
sys.path.insert(0, str(SUITE))

import kit
import run
from macos import os_input

# ---- which engine a script may edit ----


@pytest.fixture()
def started(tmp_path):
    """A folder as the runner leaves it: the lock held, its marker written."""
    held = daemon.hold(tmp_path)
    assert isinstance(held, daemon.Held)
    (tmp_path / kit.MARKER).write_text(f'{{"pid": {os.getpid()}, "token": "t"}}')
    yield tmp_path
    held.release()


def test_the_engine_the_runner_started_is_edited(started):
    kit.guard(started, {kit.TOKEN_ENV: "t"})


@pytest.mark.parametrize("env, words", [
    ({}, "run this through"),
    ({kit.TOKEN_ENV: "another"}, "another run"),
])
def test_without_the_runs_own_token_nothing_is_edited(started, env, words):
    with pytest.raises(kit.Refused, match=words):
        kit.guard(started, env)


def test_the_users_own_engine_folder_is_refused_whatever_it_holds():
    with pytest.raises(kit.Refused, match="this user's engine folder"):
        kit.guard(Path(daemon.HOME).expanduser(), {kit.TOKEN_ENV: "t"})


def test_an_engine_nobody_marked_is_refused(tmp_path):
    with pytest.raises(kit.Refused, match="no engine the runner started"):
        kit.guard(tmp_path, {kit.TOKEN_ENV: "t"})


def test_a_marker_left_by_an_engine_that_is_gone_is_refused(started):
    (started / kit.MARKER).write_text('{"pid": 1, "token": "t"}')
    with pytest.raises(kit.Refused, match="not the one"):
        kit.guard(started, {kit.TOKEN_ENV: "t"})


# ---- where real input may go ----


class Posted:
    """Quartz as `os_input.Input` uses it, keeping what was posted."""

    kCGEventMouseMoved = kCGEventLeftMouseDown = kCGEventLeftMouseDragged = kCGEventLeftMouseUp = 0
    kCGHIDEventTap = kCGMouseButtonLeft = 0

    def __init__(self):
        self.events = []

    def CGEventCreateKeyboardEvent(self, _src, code, down):
        return ("key", code, down)

    def CGEventCreateMouseEvent(self, _src, kind, at, _button):
        return ("mouse", at)

    def CGEventSetFlags(self, _e, _flags):
        pass

    def CGEventPost(self, _tap, e):
        self.events.append(e)


def _input(front=10, over=10):
    windows = [{"pid": over, "layer": 0, "rect": (0, 0, 100, 100)}]
    guard = os_input.Guard([10], lambda: front, lambda: windows, lambda: "11 10\n12 11\n20 1\n")
    hand = os_input.Input.__new__(os_input.Input)
    hand.q, hand.guard, hand.held = Posted(), guard, []
    return hand


def test_a_run_owns_its_processes_and_their_children():
    assert os_input.family([10], "11 10\n12 11\n20 1\n") == {10, 11, 12}


def test_no_key_is_sent_while_another_app_is_in_front():
    hand = _input(front=20)
    with pytest.raises(os_input.FocusMoved, match="frontmost"):
        list(hand.chord("cmd+z"))
    assert hand.q.events == [] and hand.held == []


def test_focus_moving_mid_chord_lets_the_held_key_go_and_sends_no_more():
    hand = _input()
    chord = hand.chord("cmd+z")
    next(chord)                                     # ⌘ is down
    hand.guard.frontmost = lambda: 20
    with pytest.raises(os_input.FocusMoved):
        next(chord)
    code, _ = os_input.MODIFIERS["cmd"]
    assert hand.q.events == [("key", code, True), ("key", code, False)]


def test_no_click_lands_on_another_apps_window():
    hand = _input(over=20)
    with pytest.raises(os_input.FocusMoved, match="pid 20"):
        list(hand.click((5.0, 5.0)))
    assert hand.q.events == []


def test_a_window_above_the_menu_layer_is_not_what_a_click_reaches():
    windows = [{"pid": 1, "layer": 25, "rect": (0, 0, 10, 10)}, {"pid": 2, "layer": 0, "rect": (0, 0, 10, 10)}]
    assert os_input.covering(windows, (5, 5)) == 2 and os_input.covering(windows, (50, 5)) is None


# ---- the report ----


@pytest.mark.parametrize("report, code, words", [
    (None, None, "the script ran"),
    ({"notes": [], "error": "KeyError: nope"}, 1, "to its end"),
    ({"notes": [{"section": "audio"}], "error": None}, 0, "checked something"),
])
def test_a_script_that_did_not_run_through_or_checked_nothing_fails(report, code, words):
    got = run.checks_of(report, code)
    assert [c for c in got if not c["ok"]] and any(words in c["check"] for c in got)


def test_the_summary_counts_and_names_what_failed():
    words, failed = run.summary({"panes": [run.check("a", True), run.check("b", False, "still 1")]})
    assert failed == 1 and "FAIL b: still 1" in words and "total: 1 passed, 1 failed" in words


def test_the_run_is_refused_beside_the_users_engine(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(run, "another_engine", lambda: "this user's engine runs (pid 7)")
    monkeypatch.setattr(run, "Scratch", lambda: pytest.fail("nothing is made"))
    assert run.main(["--out", str(tmp_path)]) == 2
    assert "--beside" in capsys.readouterr().err


# ---- a run ----


@pytest.mark.slow
@pytest.mark.timeout(600)
def test_a_run_drives_a_real_panel_and_reports_its_checks(tmp_path, gl_window_ok):
    """The runner end to end: its engine, one script in a real panel, the
    report. Which checks of the panel pass is the report's to say, not this
    test's."""
    if why := run.another_engine():
        pytest.skip(why)
    done = subprocess.run([sys.executable, str(SUITE / "run.py"), "--out", str(tmp_path), "--only", "panes"],
                          capture_output=True, text=True, timeout=560, check=False)
    assert done.returncode in (0, 1), done.stdout[-4000:] + done.stderr[-4000:]
    checks = {c["check"]: c for c in json.loads((tmp_path / "summary.json").read_text())["panes"]}
    assert checks["the base patch loads"]["ok"], done.stdout[-4000:]
    assert checks["a step number sets the length"]["ok"], done.stdout[-4000:]
    assert "the script ran to its end" not in checks, done.stdout[-4000:]
