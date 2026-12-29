"""An adapter library's first import (`media.live.need`): one that holds the
GIL for seconds, as FFmpeg's and pyobjc's do on a Mac's first launch, is
made in a child process first (`live.warm`), so a thread asking for it
never stops the others; the launch warms the cameras' and NDI's libraries
on a thread of its own (`live.prewarm`), and an NDI publisher made on the
frame thread imports nothing there."""

from __future__ import annotations

import sys
import threading
import time

import pytest

from hyperspace.media import live, publish

HELD_S = 1.5     # how long the stand-in library's first import holds the GIL

# imported for the first time on this machine (no mark yet), it holds the GIL
# HELD_S, then leaves the mark: what the system and the bytecode cache keep
SLOW = f"""
import ctypes, pathlib
_mark = pathlib.Path(__file__).with_suffix(".warm")
if not _mark.exists():
    ctypes.PyDLL(None).usleep({int(HELD_S * 1e6)})
    _mark.write_text("")
"""


@pytest.fixture
def slow(tmp_path, monkeypatch):
    name = f"hs_slow_{tmp_path.name.replace('-', '_')}"
    (tmp_path / f"{name}.py").write_text(SLOW)
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setattr(live, "_ending", threading.Event())   # an app's exit in this process sets it for good
    yield name
    sys.modules.pop(name, None)
    live._warmed.discard(name)


def _longest_gap_while(job) -> float:
    """The longest this thread went between two 5 ms ticks while `job` ran on another."""
    failed: list[BaseException] = []

    def run() -> None:
        try:
            job()
        except BaseException as e:  # noqa: BLE001 — handed to the test
            failed.append(e)

    t = threading.Thread(target=run)
    last, worst = time.perf_counter(), 0.0          # before the start: the job may hold the GIL at once
    t.start()
    while t.is_alive():
        time.sleep(0.005)
        now = time.perf_counter()
        worst, last = max(worst, now - last), now
    t.join()
    # (a job that held the GIL to its end left the loop no turn to see it)
    worst = max(worst, time.perf_counter() - last)
    assert not failed, failed
    return worst


@pytest.mark.slow
def test_a_first_import_that_holds_the_gil_never_stops_the_other_threads(slow):
    assert _longest_gap_while(lambda: live.need(slow)) < HELD_S / 3
    assert slow in sys.modules and slow in live._warmed


@pytest.mark.slow
def test_without_the_warm_the_same_import_stops_them_for_as_long_as_it_holds(slow, monkeypatch):
    monkeypatch.setattr(live, "warm", lambda lib: None)
    assert _longest_gap_while(lambda: live.need(slow)) > HELD_S * 0.8


def test_on_the_main_thread_a_library_is_imported_here_with_no_child(slow, monkeypatch):
    asked = []
    monkeypatch.setattr(live, "warm", asked.append)
    live.need(slow)
    assert asked == [] and slow in sys.modules


def test_a_library_is_warmed_once_and_one_imported_here_already_never(slow, monkeypatch):
    started = []
    real = live.subprocess.Popen
    monkeypatch.setattr(live.subprocess, "Popen", lambda *a, **kw: started.append(a) or real(*a, **kw))
    live.warm(slow)
    live.warm(slow)
    live.warm("json")
    assert len(started) == 1 and slow not in sys.modules


def test_the_launch_warms_only_what_is_installed(monkeypatch):
    warmed = []
    monkeypatch.setattr(live, "warm", warmed.append)
    live.prewarm(("json", "hs_no_such_library")).join(5)
    assert warmed == ["json"]
    assert set(live.WARMED) == {"av", "AVFoundation", "cyndilib"}


def test_an_ndi_publisher_made_on_the_frame_thread_imports_nothing_there(monkeypatch):
    imported = []
    monkeypatch.setattr(live, "need", imported.append)
    monkeypatch.setattr(live, "installed", lambda lib: True)
    out = publish.NdiOut("RIG", ctx=None)
    assert imported == [] and not out._fault
    monkeypatch.setattr(live, "installed", lambda lib: False)
    assert publish.NdiOut("RIG", ctx=None).status == "error: cyndilib not installed"


def test_the_end_kills_a_child_still_warming_and_starts_none_after(slow, monkeypatch, tmp_path):
    (tmp_path / "hs_forever.py").write_text("import time\ntime.sleep(60)\n")
    t = threading.Thread(target=live.warm, args=("hs_forever",))
    t.start()
    end = time.monotonic() + 10
    while not live._children and time.monotonic() < end:
        time.sleep(0.01)
    (child,) = live._children
    live.end_warms()
    t.join(5)
    assert child.poll() is not None and not t.is_alive()
    started = []
    monkeypatch.setattr(live.subprocess, "Popen", lambda *a, **kw: started.append(a))
    live.warm(slow)
    assert started == []
    live._warmed.discard("hs_forever")
