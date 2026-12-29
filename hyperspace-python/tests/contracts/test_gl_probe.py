"""tests/gl_probe.py: glfw.init() is probed in a child process with a hard
timeout and the answer cached. The child is stubbed (no window opens),
except in the last test, whose real children never touch glfw."""

import subprocess
import sys
import time

import gl_probe
import pytest


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(gl_probe, "_cache", [])


def _child_returning(code, err=""):
    calls = []

    def run(cmd, timeout):
        calls.append((cmd, timeout))
        return code, err
    return run, calls


def test_a_window_test_probes_glfw_in_a_capped_child_with_the_appkit_args(monkeypatch):
    run, calls = _child_returning(0)
    monkeypatch.setattr(gl_probe, "_run_child", run)
    assert gl_probe.reason() is None
    cmd, timeout = calls[0]
    assert cmd[:3] == [sys.executable, "-c", gl_probe.PROBE_CODE]
    assert "glfw.init()" in cmd[2]
    assert tuple(cmd[3:]) == gl_probe.APPKIT_ARGS == ("-ApplePersistenceIgnoreState", "YES")
    assert timeout == gl_probe.TIMEOUT_S


@pytest.mark.parametrize("code, err, starts, carries", [
    (gl_probe.INIT_FALSE, "GLFWError: no display\n",
     f"{gl_probe.NO_DISPLAY}: ", "GLFWError: no display"),
    (1, "Traceback ...\nModuleNotFoundError: No module named 'glfw'\n",
     "the glfw probe failed (exit 1): ", "No module named 'glfw'"),
], ids=["init-says-no", "any-other-exit"])
def test_a_probe_that_says_no_or_fails_is_a_skip_reason_with_its_stderr(
        monkeypatch, code, err, starts, carries):
    run, _ = _child_returning(code, err)
    monkeypatch.setattr(gl_probe, "_run_child", run)
    why = gl_probe.reason()
    assert why.startswith(starts)
    assert carries in why
    if code == gl_probe.INIT_FALSE:
        assert why == f"{gl_probe.NO_DISPLAY}: GLFWError: no display"


def test_the_probe_runs_once_per_worker(monkeypatch):
    run, calls = _child_returning(0)
    monkeypatch.setattr(gl_probe, "_run_child", run)
    gl_probe.reason()
    gl_probe.reason()
    assert len(calls) == 1


def test_require_skips_with_the_reason_and_passes_when_available(monkeypatch):
    monkeypatch.setattr(gl_probe, "_cache", [gl_probe.STUCK])
    with pytest.raises(pytest.skip.Exception, match="did not complete"):
        gl_probe.require()
    monkeypatch.setattr(gl_probe, "_cache", [None])
    gl_probe.require()


@pytest.mark.slow
def test_a_child_that_never_answers_ends_at_the_cap_and_is_a_skip(monkeypatch):
    """A real child that never answers (a sleep standing in for the modal):
    the cap ends it and the reason is STUCK; one that ignores SIGTERM gets
    SIGTERM first (a clean exit where the child allows it), SIGKILL a
    second later."""
    monkeypatch.setattr(gl_probe, "PROBE_CODE", "import time; time.sleep(60)")
    monkeypatch.setattr(gl_probe, "TIMEOUT_S", 0.3)
    t = time.monotonic()
    assert gl_probe.reason() == gl_probe.STUCK
    assert time.monotonic() - t < 5

    code = ("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "time.sleep(60)")
    t = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        gl_probe._run_child([sys.executable, "-c", code], 0.5)
    assert 1.3 < time.monotonic() - t < 5
