"""The live-device lock (tests/live_lock.py, conftest's
`pytest_runtest_protocol` and `pytest_runtest_setup`): live tests of two
pytest processes take turns, and so do two workers of one `--dist load`
run; a waiter skips, saying why, after a bounded wait behind
another run or a holder that names none, and waits on behind its own
run; the lock comes free when a test raises. A live test's fixture wider
than the test is an error by name before it is set up."""

import multiprocessing as mp
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import live_lock
import pytest

TESTS = Path(__file__).resolve().parents[1]



def _hold(path, held, release, run=""):
    """In another process: take the lock (as `run`), say so, hold it until told."""
    import live_lock

    fd = live_lock.acquire(Path(path), wait_s=5, run=run)
    assert fd is not None
    held.set()
    release.wait(120)       # (set once the caller is done; a safety cap)
    live_lock.release(fd)


def _holder(path, run=""):
    ctx = mp.get_context("spawn")
    held, release = ctx.Event(), ctx.Event()
    p = ctx.Process(target=_hold, args=(str(path), held, release, run))
    p.start()
    assert held.wait(30), "the holder never took the lock"
    return p, release



def test_a_second_process_gets_the_lock_once_the_holder_lets_go_or_dies(tmp_path):
    path = tmp_path / "live.lock"
    p, release = _holder(path)
    try:
        t = time.monotonic()
        assert live_lock.acquire(path, wait_s=0.3, poll_s=0.05) is None
        assert 0.25 < time.monotonic() - t < 5
    finally:
        release.set()
        p.join(10)
    fd = live_lock.acquire(path, wait_s=1)        # free once the holder let go
    assert fd is not None
    live_lock.release(fd)

    # a waiter gets it when the holder lets go
    p, release = _holder(path)
    let_go = threading.Timer(0.4, release.set)
    t = time.monotonic()
    let_go.start()
    try:
        with live_lock.held(path, wait_s=10, poll_s=0.05) as why_not:
            assert why_not is None
            assert time.monotonic() - t >= 0.35
    finally:
        let_go.cancel()
        release.set()
        p.join(10)

    # a dead holder leaves it free
    p, _release = _holder(path)
    p.kill()
    p.join(10)
    fd = live_lock.acquire(path, wait_s=2, poll_s=0.05)
    assert fd is not None
    live_lock.release(fd)


@pytest.mark.parametrize("holder_run, dead_own_pid, waiter_run, wait_s, run_wait_s, let_go_s,"
                         " prefix, names, min_wait", [
    ("xdist-R", False, "xdist-S", 0.2, 0.2, None, "SKIP_REASON", "xdist-R", 0),
    ("xdist-R", False, "xdist-R", 0.2, 0.2, 2.0, None, "", 1.9),
    ("", False, "xdist-R", 0.1, 1.0, None, "UNKNOWN_REASON", "", 0.95),
    ("", True, "xdist-R", 0.1, 0.5, None, "UNKNOWN_REASON", "", 0),
], ids=["another-run", "own-run", "no-run", "own-run-dead-pid"])
def test_the_wait_is_bounded_by_who_holds_the_lock(tmp_path, holder_run, dead_own_pid, waiter_run,
                                                   wait_s, run_wait_s, let_go_s, prefix, names,
                                                   min_wait):
    """The holder wrote its run's id into the file (or none: an older build's
    holder): a waiter of another run gives up at `wait_s`, saying whose run; one
    that names no run is waited for `run_wait_s`, and so is this run's id with a
    dead pid; one of the holder's own run waits on past both bounds until the
    holder lets go."""
    path = tmp_path / "live.lock"
    p, release = _holder(path, run=holder_run)
    if dead_own_pid:
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        fd = os.open(path, os.O_RDWR)
        os.pwrite(fd, f"{waiter_run}:{dead.pid}".encode(), 0)
        os.close(fd)
    let_go = threading.Timer(let_go_s or 0, release.set)
    try:
        t = time.monotonic()
        if let_go_s:
            let_go.start()
        fd, why = live_lock.wait_for(path, wait_s=wait_s, poll_s=0.05, run=waiter_run,
                                     run_wait_s=run_wait_s)
        assert time.monotonic() - t >= min_wait
        if prefix is None:
            assert fd is not None and why == ""
            assert live_lock.holder(fd) == f"{waiter_run}:{os.getpid()}"
            live_lock.release(fd)
        else:
            assert fd is None and why.startswith(getattr(live_lock, prefix)), why
            assert names in why, why
    finally:
        let_go.cancel()
        release.set()
        p.join(10)


def test_each_holder_is_timed_on_its_own(tmp_path, monkeypatch):
    """Time behind a holder that names no run does not count toward
    another run's bound, and the reason names the holder whose bound ran
    out (the file is read through `holder`, scripted here)."""
    path = tmp_path / "live.lock"
    p, release = _holder(path)
    seen = iter([""] * 6 + ["xdist-S:1"] * 1000)
    monkeypatch.setattr(live_lock, "holder", lambda fd: next(seen))
    try:
        fd, why = live_lock.wait_for(path, wait_s=0.5, poll_s=0.1, run="xdist-R",
                                     run_wait_s=5.0)
    finally:
        release.set()
        p.join(10)
    # ~0.6 s behind "no id" (under its 5 s), then 0.5 s behind xdist-S: its bound
    assert fd is None and live_lock.SKIP_REASON in why and "(xdist-S)" in why, why


@pytest.mark.parametrize("error, says", [
    (PermissionError(13, "Permission denied"), "cannot be taken"),     # (another account's file)
    (OSError(77, "No locks available"), "No locks available"),
], ids=["open-refused", "flock-fails"])
def test_a_lock_file_that_cannot_be_opened_or_locked_is_a_skip_reason(tmp_path, monkeypatch,
                                                                       error, says):
    opened, closed = [], []

    def opening(*a, **k):
        if isinstance(error, PermissionError):
            raise error
        opened.append(os.open(*a, **k))
        return opened[-1]

    def closing(fd):
        closed.append(fd)
        os.close(fd)

    def no_locks(fd, op):
        raise error
    monkeypatch.setattr(live_lock, "_open", opening)
    monkeypatch.setattr(live_lock, "_close", closing)
    monkeypatch.setattr(live_lock, "_flock", no_locks)
    with live_lock.held(tmp_path / "live.lock", wait_s=0) as why_not:
        assert why_not and says in why_not
        if isinstance(error, PermissionError):
            assert "Permission denied" in why_not
    if not isinstance(error, PermissionError):
        assert len(opened) == 1
    assert closed == opened


def test_the_lock_file_is_the_accounts_own():
    assert str(os.getuid()) in live_lock.lock_path().name


# ---------------------------------------- the conftest fixture, in a pytest of its own

_CONFTEST = """
import importlib.util
import os
import sys

sys.path.insert(0, {tests!r})
import live_lock

live_lock.WAIT_S = float(os.environ.get("INNER_WAIT_S", "0.3"))
live_lock.RUN_WAIT_S = 0.6
_spec = importlib.util.spec_from_file_location("hs_conftest", {conftest!r})
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
pytest_runtest_protocol = _mod.pytest_runtest_protocol
pytest_runtest_setup = _mod.pytest_runtest_setup

if os.environ.get("INNER_SIGNAL"):          # say when the wait starts, whom it saw, how long
    import time

    _real_wait_for = live_lock.wait_for

    def _signalled_wait_for(path=None, *a, **k):
        sig = os.environ["INNER_SIGNAL"]
        fd = os.open(path or live_lock.lock_path(), os.O_RDWR | os.O_CREAT, 0o600)
        who = live_lock.holder(fd)
        os.close(fd)
        with open(sig + ".tmp", "w") as f:
            f.write(who)
        os.replace(sig + ".tmp", sig)
        t = time.monotonic()
        out = _real_wait_for(path, *a, **k)
        with open(sig + ".waited", "w") as f:
            f.write(str(time.monotonic() - t))
        return out

    live_lock.wait_for = _signalled_wait_for


def pytest_configure(config):
    config.addinivalue_line("markers", "live: live devices")
"""

_TESTS = """
import os
import fcntl

import pytest
import live_lock


def _free():
    fd = os.open(live_lock.lock_path(), os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


@pytest.mark.live
def test_a_live_test_holds_it_and_raises():
    assert not _free()
    raise RuntimeError("a live test failed")


def test_b_after_it_the_lock_is_free():
    assert _free()


def test_c_a_plain_test_never_takes_it():
    assert _free()
"""


def _inner_pytest(tmp_path, temp, tests=_TESTS, args=("-p", "no:xdist"), env=None):
    """Run `tests` in a pytest of their own, with this conftest's fixture
    and collection hook and TMPDIR (where the lock file lives) at `temp`."""
    run = tmp_path / "run"
    run.mkdir()
    (run / "conftest.py").write_text(_CONFTEST.format(
        tests=str(TESTS), conftest=str(TESTS / "conftest.py")))
    (run / "test_inner.py").write_text(textwrap.dedent(tests))
    (run / "pytest.ini").write_text("[pytest]\n")
    env = dict(os.environ, TMPDIR=str(temp), INNER_LOG=str(tmp_path / "log"), **(env or {}))
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
         *args, "-c", str(run / "pytest.ini"), "--rootdir", str(run),
         str(run / "test_inner.py")],
        cwd=run, env=env, capture_output=True, text=True, timeout=60, check=False)


_TWO_WORKERS = """
import os
import time

import pytest
import live_lock


def _turn(name):
    fd = os.open(live_lock.lock_path(), os.O_RDONLY)
    try:
        held_by = live_lock.holder(fd)
    finally:
        os.close(fd)
    start = time.time()
    time.sleep(0.8)
    with open(os.environ["INNER_LOG"], "a") as f:
        f.write(f"{name} {os.environ.get('PYTEST_XDIST_WORKER')} {held_by} {start} {time.time()}\\n")


@pytest.mark.live
def test_one():
    _turn("one")


@pytest.mark.live
def test_two():
    _turn("two")
"""




@pytest.mark.slow
def test_live_tests_of_one_run_take_turns_and_hold_the_lock_through_a_failure(tmp_path):
    """`--dist load` hands the two live tests to two workers at
    once: the lock runs them one after the other, and the second, waiting
    past `WAIT_S` (0.3 s in the inner run) on its own run's holder, is not
    skipped."""
    temp = tmp_path / "temp"
    temp.mkdir()
    out = _inner_pytest(tmp_path, temp, _TWO_WORKERS, ("-n", "2", "--dist", "load"))
    assert "2 passed" in out.stdout, out.stdout + out.stderr
    rows = [line.split() for line in (tmp_path / "log").read_text().splitlines()]
    assert sorted(r[0] for r in rows) == ["one", "two"]
    assert {r[1] for r in rows} == {"gw0", "gw1"}               # two workers
    runs = {live_lock.run_of(r[2])[0] for r in rows}
    assert len(runs) == 1 and runs.pop().startswith("xdist-")    # one run's id
    (_, first_ends), (second_starts, _) = sorted((float(r[3]), float(r[4])) for r in rows)
    assert first_ends <= second_starts, f"the two live tests overlapped: {rows}"

    # a failing live test still frees the lock for the next
    failing = tmp_path / "failing"
    failing.mkdir()
    temp = failing / "temp"
    temp.mkdir()
    out = _inner_pytest(failing, temp)
    assert "1 failed, 2 passed" in out.stdout, out.stdout + out.stderr
    assert "a live test failed" in out.stdout


_WIDE = """
import os

import pytest


@pytest.fixture(scope="module")
def device():
    open(os.environ["INNER_LOG"], "a").write("opened\\n")
    yield "opened"


@pytest.mark.live
def test_a_live_test_on_a_module_fixture(device):
    pass


def test_a_plain_test_beside_it():
    pass
"""


@pytest.mark.slow
@pytest.mark.parametrize("args", [("-p", "no:xdist"), ("-n", "2", "--dist", "load")],
                         ids=["serial", "xdist"])
def test_a_live_test_on_a_wider_fixture_fails_by_name_before_setup(tmp_path, args):
    """The lock is per test, so a module- or
    session-scoped fixture would open its device outside it. The test is
    an error by name before the fixture is set up — under xdist too — and
    the rest of the run goes on."""
    temp = tmp_path / "temp"
    temp.mkdir()
    out = _inner_pytest(tmp_path, temp, _WIDE, args)
    text = out.stdout + out.stderr
    assert "1 passed, 1 error" in out.stdout, text
    assert "test_a_live_test_on_a_module_fixture" in text and "INTERNALERROR" not in text
    assert "outside the live lock" in text and "device (module-scoped)" in text, text
    assert not (tmp_path / "log").exists()          # the fixture never ran


_NO_TURN = """
import pytest


@pytest.fixture(scope="module")
def device():
    yield "opened"


@pytest.mark.live
@pytest.mark.skipif(True, reason="not on this machine")
def test_a_live_test_its_marks_skip():
    pass


@pytest.mark.live
@pytest.mark.skipif(True, reason="not on this machine")
def test_a_skipped_live_test_on_a_module_fixture(device):
    pass


@pytest.mark.live
def test_a_live_test_on_a_module_fixture(device):
    pass
"""


@pytest.mark.slow
def test_a_live_test_that_will_not_run_takes_no_turn(tmp_path):
    """While another run holds the lock (and the inner run would wait 30 s
    for it): a live test its skipif skips skips at once — a wide fixture
    beside the skip is a skip, not an error — and a wide-fixture test is
    its error at once; none of them waited for a turn."""
    temp = tmp_path / "temp"
    temp.mkdir()
    p, release = _holder(temp / live_lock.lock_path().name, run="xdist-other")
    try:
        t = time.monotonic()
        out = _inner_pytest(tmp_path, temp, _NO_TURN, env={"INNER_WAIT_S": "30"})
        took = time.monotonic() - t
    finally:
        release.set()
        p.join(10)
    text = out.stdout + out.stderr
    assert "2 skipped, 1 error" in out.stdout, text
    assert text.count("not on this machine") == 2 and "outside the live lock" in text, text
    assert took < 20, f"a test waited for a turn it would not use ({took:.1f} s)"


@pytest.mark.slow
def test_a_live_test_behind_another_runs_holder_skips_with_the_reason(tmp_path):
    temp = tmp_path / "temp"
    temp.mkdir()
    p, release = _holder(temp / live_lock.lock_path().name, run="xdist-other")
    try:
        out = _inner_pytest(tmp_path, temp)
    finally:
        release.set()
        p.join(10)
    assert "1 skipped" in out.stdout, out.stdout + out.stderr
    assert live_lock.SKIP_REASON in out.stdout and "xdist-other" in out.stdout
