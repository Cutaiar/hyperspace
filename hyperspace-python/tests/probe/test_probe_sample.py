"""``hyperspace probe sample``: a ``sample`` report's main thread summarised as self time
in buckets, and the command line around it."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from hyperspace import cli, daemon, probe_sample, surface
from hyperspace.surface import seen

REPORT = """Analysis of sampling python3.14 (pid 4242) every 10 milliseconds
Process:         python3.14 [4242]

Call graph:
    1000 Thread_1   DispatchQueue_1: com.apple.main-thread  (serial)
    + 1000 start  (in dyld) + 1  [0x1]
    +   1000 Py_RunMain  (in Python) + 1  [0x2]
    +     450 _PyEval_EvalFrameDefault  (in Python) + 8  [0x3]
    +     ! 300 glTexSubImage2D  (in libGL.dylib) + 160  [0x4]
    +     ! : 300 __psynch_cvwait  (in libsystem_kernel.dylib) + 8  [0x5]
    +     ! 50 __stat64  (in libsystem_kernel.dylib) + 8  [0x6]
    +     ! 20 ImGui::Render  (in imgui_bundle.so) + 8  [0x7]
    +     ! 10 mach_msg2_trap  (in libsystem_kernel.dylib) + 8  [0x8]
    +     ! 50 _pthread_cond_wait  (in libsystem_pthread.dylib) + 8  [0x9]
    +     !   50 __psynch_cvwait  (in libsystem_kernel.dylib) + 8  [0xa]
    +     550 _PyEval_EvalFrameDefault  (in Python) + 8  [0xb]
    +     ! 100 PyObject_Call  (in Python) + 8  [0xc]
    +     ! : 90 PyArray_Foo  (in _multiarray_umath.so) + 8  [0xd]
    1000 Thread_2   Thread name: audio
    + 1000 __psynch_cvwait  (in libsystem_kernel.dylib) + 8  [0xe]

Total number in stack (recursive counted multiple, when >=5):
"""


def _by(rows: list[dict], name: str) -> int:
    return next((r["samples"] for r in rows if r["bucket"] == name), 0)


def test_the_main_threads_self_time_is_put_in_buckets():
    got = probe_sample.summarise(REPORT)
    assert got["thread"].endswith("(serial)") and got["samples"] == 1000
    b = got["buckets"]
    assert _by(b, "waiting in glTexSubImage2D") == 300
    assert _by(b, "os.stat") == 50 and _by(b, "imgui") == 20 and _by(b, "mach_msg") == 10
    assert _by(b, "cond_wait") == 50
    assert _by(b, "Python") == 20 + 450 + 10
    assert _by(b, "other: _multiarray_umath.so") == 90
    assert sum(r["samples"] for r in b) == 1000
    assert {c["bucket"]: c["samples"] for c in got["categories"]}["wait"] == 360


def test_self_time_is_what_a_frame_has_less_its_callees():
    leaves = {r["frame"]: r["samples"] for r in probe_sample.summarise(REPORT)["top_leaves"]}
    assert leaves["_PyEval_EvalFrameDefault (Python)"] == 20 + 450
    assert leaves["__psynch_cvwait (libsystem_kernel.dylib)"] == 350


def test_another_thread_is_asked_for_by_a_word_of_its_name():
    got = probe_sample.summarise(REPORT, "audio")
    assert got["samples"] == 1000 and got["categories"][0]["bucket"] == "wait"


def test_a_thread_the_report_lacks_is_refused_in_words():
    with pytest.raises(ValueError, match="no thread of the report has 'gpu'"):
        probe_sample.summarise(REPORT, "gpu")


def test_the_command_line_reads_a_saved_report(tmp_path, capsys):
    f = tmp_path / "r.txt"
    f.write_text(REPORT)
    assert cli.main(["probe", "sample", "--from-file", str(f), "--top", "3"]) == cli.OK
    doc = json.loads(capsys.readouterr().out)
    assert doc["pid"] is None and len(doc["buckets"]) == 3 and doc["buckets"][0]["pct"] > 0


def test_a_saved_panel_report_is_read_with_no_engine_running(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(daemon.ENV, str(tmp_path / "no-engine"))
    f = tmp_path / "r.txt"
    f.write_text(REPORT)
    assert cli.main(["probe", "sample", "--panel", "--from-file", str(f), "--top", "3"]) == cli.OK
    doc = json.loads(capsys.readouterr().out)
    assert doc["of"] == "panel" and doc["pid"] is None and len(doc["buckets"]) == 3


def test_a_fresh_sample_runs_sample_on_the_pid_given(monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(probe_sample, "run_sample", lambda pid, s, ms: ran.append((pid, s, ms)) or REPORT)
    assert cli.main(["probe", "sample", "--pid", "4242", "--seconds", "2", "--interval-ms", "5"]) == cli.OK
    assert ran == [(4242, 2.0, 5)] and json.loads(capsys.readouterr().out)["pid"] == 4242


def test_no_engine_and_no_pid_is_said_on_stderr(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("HYPERSPACE_ENGINE", str(tmp_path / "none"))
    assert cli.main(["probe", "sample"]) == cli.NO_ENGINE
    out = capsys.readouterr()
    assert out.out == "" and "pass --pid" in out.err


def test_off_a_mac_sample_is_refused_in_words(monkeypatch):
    monkeypatch.setattr(probe_sample.sys, "platform", "linux")
    with pytest.raises(OSError, match="macOS"):
        probe_sample.run_sample(1)


def test_the_engines_pid_is_the_lock_holders(monkeypatch, tmp_path):
    monkeypatch.setattr(probe_sample.daemon, "holder", lambda base=None: 77)
    assert probe_sample.engine_pid() == 77


def test_help_names_every_probe(capsys):
    with pytest.raises(SystemExit):
        cli.main(["probe", "--help"])
    out = capsys.readouterr().out
    assert all(w in out for w in ("frames", "passes", "state", "activity", "sample"))


def test_people_and_analyzer_levels_are_read_from_what_the_app_keeps():
    people = SimpleNamespace(people=(1, 2), rate=14.5, error="", said="")
    registry = SimpleNamespace(devices=[SimpleNamespace(role="kinect", people_tracker=people),
                                        SimpleNamespace(role="mic")], lines=list)
    assert seen._people(registry) == [{"role": "kinect", "found": 2, "rate": 14.5, "said": ""}]
    lst = SimpleNamespace(id="bh", label="BlackHole", source="bh", live=True)
    audio = SimpleNamespace(listed=lambda: [lst], lanes_of=lambda s: [0.1234567, 0.5, 0.25])
    assert seen._levels(audio) == [{"id": "bh", "label": "BlackHole", "source": "bh", "live": True,
                                    "levels": [0.123, 0.5, 0.25], "peak": 0.5}]
    assert seen._levels(None) == [] and surface.PANEL == "panel"


def test_main_is_the_first_thread_when_none_is_on_the_main_queue():
    named = REPORT.replace("DispatchQueue_1: com.apple.main-thread  (serial)", "Thread name: Hyperspace")
    got = probe_sample.summarise(named)
    assert got["thread"].endswith("Hyperspace") and got["samples"] == 1000
    assert _by(got["buckets"], "waiting in glTexSubImage2D") == 300


def test_a_wait_in_a_cocoa_run_loop_is_named_so():
    looped = REPORT.replace("20 ImGui::Render  (in imgui_bundle.so)", "20 __CFRunLoopRun  (in CoreFoundation)"
                            ).replace("+     ! 10 mach_msg2_trap", "+     !   10 mach_msg2_trap")
    b = probe_sample.summarise(looped)["buckets"]
    assert _by(b, "run loop") == 10 and _by(b, "mach_msg") == 0
