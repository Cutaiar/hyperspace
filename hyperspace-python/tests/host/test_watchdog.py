"""The stall log (watchdog.py), headless: stalls, render errors and render
stalls, and the watchdog never stopping the show.

A fake clock drives the stall rules without sleeping; one test runs the real
thread over a frame that blocks, one sends the process SIGUSR1, and the
render watch is driven through `app.frame` over the host's stubs. Every log
is on tmp_path, never ~/Hyperspace.
"""

import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.app_boundary import (
    _Ctx,
    _host,
    _Pres,
    _Renderer,
    _rig_root,
    _rig_slots,
    _SwapGlfw,
)

from hyperspace import app
from hyperspace.overlay import GlfwBackend
from hyperspace.watchdog import RETAKES, RenderWatch, Watchdog


class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture()
def fake(tmp_path):
    clock = Clock()
    wd = Watchdog(tmp_path / "stall.log", clock=clock, wall=lambda: 1_790_000_000.0,
                  loadable=lambda: "TUMBLE")
    assert wd.open()           # the file, without the thread: check() is driven by hand
    yield wd, clock
    wd.close()


def _raise_in_draw():
    raise ValueError("the scene texture is gone")


def _out_state(**kw):
    st = {"visible": True, "iconified": False, "focused": False, "monitor": "Projector",
          "framebuffer": (1920, 1080), "occluded": False, "presentable": True}
    st.update(kw)
    return st


def _run(rw, t, seconds):
    for _ in range(int(seconds * 60)):
        rw.drew(t)
        rw.tick(t)
        t += 1 / 60
    return t

def test_a_stall_is_logged_once_with_every_thread(fake):
    wd, clock = fake
    wd.pet(clock.t)
    clock.t += 1.9
    assert not wd.check(), "under the limit is not a stall"
    clock.t += 0.2
    assert wd.check()
    clock.t += 5.0
    assert not wd.check() and not wd.check(), "one dump per stall, not one per tick"
    text = wd.path.read_text()
    assert text.count("=== stall ") == 1 and wd.stalls == 1
    assert "patch TUMBLE" in text
    assert "no frame for 2.1 s" in text and "last completed frame at" in text
    assert "Current thread" in text and "test_a_stall_is_logged_once" in text
    # a frame completes, then the loop stalls again: a second dump
    wd.pet(clock.t)
    clock.t += 3.0
    assert wd.check()
    assert wd.path.read_text().count("=== stall ") == 2
    assert wd.status() == f"stall log: {wd.path} (2 stalls)"


def test_a_frame_that_blocks_is_caught_by_the_thread(tmp_path):
    """The real thread over a loop whose frame blocks: the dump names the
    blocking frame, the loop goes on, and the next frame pets it again."""
    wd = Watchdog(tmp_path / "stall.log", limit=0.15, period=0.02).start()
    try:
        release = threading.Event()

        def a_frame_that_blocks():
            release.wait(2.0)

        def loop():
            for _ in range(3):
                wd.pet(time.perf_counter())
                time.sleep(0.01)
            a_frame_that_blocks()
            wd.pet(time.perf_counter())

        t = threading.Thread(target=loop, name="frame-loop")
        t.start()
        deadline = time.monotonic() + 2.0
        while wd.stalls == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        release.set()
        t.join(2.0)
        time.sleep(0.1)
        assert wd.stalls == 1, wd.error
        assert "a_frame_that_blocks" in wd.path.read_text()
        assert wd.error == ""
    finally:
        wd.close()
    assert wd._thread is None


@pytest.mark.skipif(not hasattr(signal, "SIGUSR1"), reason="no SIGUSR1 on this platform")
def test_sigusr1_dumps_on_demand(tmp_path):
    wd = Watchdog(tmp_path / "stall.log", limit=60.0).start()
    try:
        os.kill(os.getpid(), signal.SIGUSR1)
        deadline = time.monotonic() + 2.0
        while "Current thread" not in wd.path.read_text() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "test_sigusr1_dumps_on_demand" in wd.path.read_text()
        assert wd.counts() == {"raw dump": 1}
        assert wd.status() == f"stall log: {wd.path} (1 raw dump)"
    finally:
        wd.close()


# a line of the log: a header, a body line the tests write, or a line of faulthandler's dump
LINE = re.compile(r'^(|=== .* ===|body \d+-\d+ x+|<freed thread state>|(Current thread|Thread) 0x[0-9a-f]+ .*\(most recent call first\):'
                  r'|  File ".*", line (\d+|\?\?\?) in \S+|  <no Python frame>|  <invalid frame>|  \.\.\.'
                  r'|Timeout \(\d+:\d\d:\d\d\)!'
                  r'|Stack \(most recent call first\):)$')

STACKS = re.compile(r"^((Current thread|Thread) 0x|<freed thread state>)")


def _whole(text: str) -> list[str]:
    """Each headed entry of the log, every line checked whole and each entry's body before its stacks."""
    bad = [ln for ln in text.splitlines() if not LINE.match(ln)]
    assert not bad, bad[:5]
    entries = text.split("\n=== ")[1:]
    for e in entries:
        head, *rest = e.split("\n")
        n = head.split("entry ")[-1].split(" ")[0]
        assert rest[0].startswith(f"body {n} ") and STACKS.match(rest[1]), e[:300]
    return entries


def _logs(wd: Watchdog, who: int, n: int) -> None:
    for i in range(n):
        wd.log("warning", f"entry {who}-{i} ===", f"body {who}-{i} " + "x" * 2000)


def test_entries_logged_together_from_threads_and_processes_land_whole(tmp_path):
    log = tmp_path / "stall.log"
    code = ("import sys\nfrom hyperspace.watchdog import Watchdog\n"
            f"wd = Watchdog({str(log)!r})\nassert wd.open()\n"
            "for i in range(40):\n"
            "    wd.log('warning', f'entry 9{sys.argv[1]}-{i} ===', f'body 9{sys.argv[1]}-{i} ' + 'x' * 2000)\n"
            "wd.close()\n")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(k)], cwd=str(Path(__file__).parents[2]))
             for k in range(2)]
    wd = Watchdog(log)
    assert wd.open()
    threads = [threading.Thread(target=_logs, args=(wd, k, 40)) for k in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(p.wait(timeout=60) == 0 for p in procs)
    wd.close()
    entries = _whole(log.read_text())
    assert len(entries) == 6 * 40 and wd.error == ""


def _usr1_moved(wd: Watchdog) -> int:
    """The bytes of kill -USR1 dumps the watchdog has moved from its side file into the log."""
    got = wd._side.get("usr1")
    return got[2] if got is not None else 0


@pytest.mark.skipif(not hasattr(signal, "SIGUSR1"), reason="no SIGUSR1 on this platform")
def test_sigusr1_while_entries_are_written_breaks_none_and_each_dump_lands_whole(tmp_path):
    wd = Watchdog(tmp_path / "stall.log", limit=60.0, period=0.02).start()
    try:
        stop = threading.Event()

        written = [0]

        def signals():
            # one at a time: a signal sent while the last one's dump is still being
            # written is pending already, and a pending signal is not queued twice;
            # and an entry between two dumps, or the log reads them as one
            for _ in range(15):
                moved = _usr1_moved(wd)
                os.kill(os.getpid(), signal.SIGUSR1)
                until = time.monotonic() + 2.0
                while _usr1_moved(wd) <= moved and time.monotonic() < until:
                    time.sleep(0.005)
                after = written[0]
                while written[0] <= after and time.monotonic() < until:
                    time.sleep(0.005)
            stop.set()

        t = threading.Thread(target=signals)
        t.start()
        i = 0
        while not stop.is_set():
            wd.log("warning", f"entry 1-{i} ===", f"body 1-{i} " + "x" * 500)
            i += 1
            written[0] = i
        t.join()
        time.sleep(0.2)
    finally:
        wd.close()
    text = wd.path.read_text()
    entries = _whole(text)
    assert len(entries) == i and wd.counts() == {"warning": i, "raw dump": 15}
    assert list(tmp_path.iterdir()) == [wd.path]               # its side files gone with it


CUT_DUMP = ('Thread 0x0002 [worker] (most recent call first):\n  File "b.py", line 2 in ending\n'
            '\n<freed thread state>\n')
WHOLE_DUMP = ('Thread 0x0003 [worker] (most recent call first):\n  File "c.py", line 3 in waiting\n'
              '\nCurrent thread 0x0001 [main] (most recent call first):\n  File "a.py", line 1 in kept\n')


def _collected(wd: Watchdog, dumps: str) -> str:
    """The log after `dumps` land in the SIGUSR1 side file and the watchdog moves them."""
    assert wd.open()
    side = wd._side_file("usr1")
    side.write(dumps.encode())
    side.flush()
    wd._collect(last=True)
    return wd.path.read_text()


def test_a_dump_cut_by_an_ending_thread_is_replaced_by_a_whole_one_and_the_others_kept(tmp_path):
    wd = Watchdog(tmp_path / "stall.log")
    try:
        text = _collected(wd, WHOLE_DUMP + CUT_DUMP + CUT_DUMP + WHOLE_DUMP)
        assert "<freed thread state>" not in text and "in ending" not in text
        assert text.startswith(WHOLE_DUMP) and text.endswith(WHOLE_DUMP)
        assert wd.counts() == {"raw dump": 4} and wd.error == ""
        assert text.count("test_a_dump_cut_by_an_ending_thread") == 2
        wd._collect(last=True)
        assert wd.path.read_text() == text, "each dump is moved once"
    finally:
        wd.close()


@pytest.mark.parametrize("cuts", [1, 10_000], ids=["then whole", "every time"])
def test_a_replacement_that_is_cut_is_taken_again_and_the_tries_end(tmp_path, monkeypatch, cuts):
    wd = Watchdog(tmp_path / "stall.log")
    taken = []

    def stacks():
        taken.append(1)
        return (CUT_DUMP if len(taken) <= cuts else WHOLE_DUMP).encode()

    monkeypatch.setattr(wd, "_stacks", stacks)
    try:
        text = _collected(wd, CUT_DUMP)
        if cuts == 1:
            assert text == WHOLE_DUMP and len(taken) == 2
        else:
            assert text == CUT_DUMP and len(taken) == RETAKES
    finally:
        wd.close()


@pytest.mark.parametrize("written", [0, 60, WHOLE_DUMP.index("Current"), len(WHOLE_DUMP) - 5],
                         ids=["nothing", "part of a thread", "one thread of two", "all but its end"])
def test_a_replacement_a_full_disk_left_short_never_takes_the_cut_dumps_place(tmp_path, monkeypatch, written):
    wd = Watchdog(tmp_path / "stall.log")
    monkeypatch.setattr(wd, "_stacks", lambda: WHOLE_DUMP[:written].encode())
    try:
        assert _collected(wd, CUT_DUMP) == CUT_DUMP
        assert "no whole dump" in wd.error
    finally:
        wd.close()


def test_a_dump_a_killed_process_left_unmoved_is_moved_by_the_next_and_its_file_removed(tmp_path):
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    log = tmp_path / "stall.log"
    log.write_text("")
    moved = "Current thread 0x0001 (most recent call first):\n  File \"a.py\", line 1 in moved\n"
    left = "Timeout (0:00:02)!\nThread 0x0002 (most recent call first):\n  File \"b.py\", line 2 in left\n"
    (tmp_path / f"stall.log.{done.pid}.timer.{len(moved)}").write_text(moved + left)
    (tmp_path / f"stall.log.{os.getpid()}.usr1.0").write_text("not ours to move")   # a process that runs
    wd = Watchdog(log)
    assert wd.open()
    wd.close()
    assert log.read_text() == left
    assert sorted(p.name for p in tmp_path.iterdir()) == ["stall.log", f"stall.log.{os.getpid()}.usr1.0"]


def test_two_processes_opening_the_log_together_move_a_killed_ones_dump_once(tmp_path):
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    log = tmp_path / "stall.log"
    left = "Timeout (0:00:02)!\nThread 0x0002 (most recent call first):\n  File \"b.py\", line 2 in left\n"
    (tmp_path / f"stall.log.{done.pid}.timer.0").write_text(left)
    dogs = [Watchdog(log) for _ in range(4)]
    threads = [threading.Thread(target=d.open) for d in dogs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for d in dogs:
        d.close()
    assert log.read_text() == left and all(d.error == "" for d in dogs)


@pytest.mark.skipif(not hasattr(signal, "SIGUSR1"), reason="no SIGUSR1 on this platform")
def test_a_dump_asked_for_while_the_app_starts_lands_before_the_loop_runs(tmp_path):
    wd = Watchdog(tmp_path / "stall.log", period=0.02).listen()
    try:
        os.kill(os.getpid(), signal.SIGUSR1)
        end = time.monotonic() + 2.0
        while "Current thread" not in wd.path.read_text() and time.monotonic() < end:
            time.sleep(0.02)
        assert "Current thread" in wd.path.read_text() and wd.stalls == 0
    finally:
        wd.close()


def test_a_log_on_a_file_system_with_no_locks_still_opens_and_writes_whole(tmp_path, monkeypatch):
    from hyperspace import watchdog

    def no_lock(fd, how):
        raise OSError(45, "Operation not supported")

    monkeypatch.setattr(watchdog.fcntl, "flock", no_lock)
    wd = Watchdog(tmp_path / "stall.log")
    assert wd.open() and "no lock" in wd.error
    assert wd.log("warning", "entry 1-0 ===", "body 1-0 x")
    wd.close()
    assert len(_whole(wd.path.read_text())) == 1


@pytest.mark.skipif(not hasattr(signal, "SIGUSR1"), reason="no SIGUSR1 on this platform")
def test_sigusr1_with_no_side_file_dumps_to_stderr_and_never_ends_the_process(tmp_path):
    code = ("import os, signal, time\nfrom hyperspace.watchdog import Watchdog\n"
            f"wd = Watchdog({str(tmp_path / 'stall.log')!r})\n"
            "wd._side_file = lambda source: None\n"
            "wd.listen()\nos.kill(os.getpid(), signal.SIGUSR1)\ntime.sleep(0.2)\n"
            "print('alive', flush=True)\nwd.close()\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                         cwd=str(Path(__file__).parents[2]), check=False)
    assert out.returncode == 0 and out.stdout.strip() == "alive", out.stderr
    assert "Current thread" in out.stderr


@pytest.mark.slow
def test_a_stall_that_holds_the_gil_is_caught_by_faulthandler(tmp_path):
    """The thread cannot run while a C call holds the GIL, so it re-arms
    faulthandler's own timer every look; when it stops re-arming, the C
    timer dumps every thread with no GIL needed."""
    log = tmp_path / "stall.log"
    code = (
        "import time, ctypes\n"
        "from hyperspace.watchdog import Watchdog\n"
        f"wd = Watchdog({str(log)!r}, limit=0.2, period=0.05).start()\n"
        "time.sleep(0.2)\n"
        "def holds_the_gil():\n"
        "    ctypes.PyDLL(None).usleep(800000)\n"     # PyDLL keeps the GIL through the call
        "holds_the_gil()\n"
        "wd.close()\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=60, cwd=str(Path(__file__).parents[2]), check=False)
    assert out.returncode == 0, out.stderr
    text = log.read_text()
    assert "holds_the_gil" in text, text[-2000:]
    assert Watchdog(log).counts().get("raw dump", 0) >= 1


def test_the_watchdog_never_stops_the_show(tmp_path, monkeypatch):
    """A log that will not open leaves the watchdog off with the reason; a
    check that raises inside the thread is kept on `error`, not raised."""
    blocker = tmp_path / "file"
    blocker.write_text("")
    wd = Watchdog(blocker / "stall.log").start()     # a file, not a directory
    assert wd.error.startswith("stall log:") and wd._thread is None
    wd.pet(0.0)
    assert not wd.check() and wd.status() == "" and not wd.log("stall", "x")
    rw = RenderWatch(wd, info=lambda: 1 / 0)          # an info that raises, a dead log
    rw.failed(RuntimeError("boom"), 0.0)
    rw.tick(0.0)
    rw.tick(5.0)
    assert rw.alerts()                                # still said on the panel
    wd.close()

    ok = Watchdog(tmp_path / "stall.log", limit=0.01, period=0.01)
    monkeypatch.setattr(ok, "check", lambda: 1 / 0)
    ok.start()
    try:
        deadline = time.monotonic() + 1.0
        while not ok.error and time.monotonic() < deadline:
            time.sleep(0.01)
        assert "ZeroDivisionError" in ok.error
        assert ok._thread.is_alive(), "the thread goes on"
    finally:
        ok.close()


def test_a_raising_draw_is_logged_once_per_error_and_bannered(fake):
    """The owner's freeze: `renderer.draw` raises every frame, `app.frame`
    swallows it so the panel goes on, and the render window holds its last
    frame. The render watch writes the full traceback once per distinct
    error, and the banner names it until a draw succeeds."""
    wd, _ = fake
    log: list[str] = []
    h = _host(log)
    h.render_watch = RenderWatch(wd, info=lambda: {"presentable": True})

    def draw_render(dt):
        log.append("render.draw")
        _raise_in_draw()

    h.draw_render = draw_render
    for k in range(5):
        log.clear()
        assert app.frame(h, now=1.0 + k / 60, dt=1 / 60) is False
        assert log[-1] == "render.draw", "the frame goes on"
    text = wd.path.read_text()
    assert text.count("=== render error ") == 1, "once per distinct error"
    assert "Traceback (most recent call last)" in text and "_raise_in_draw" in text
    assert "ValueError: the scene texture is gone" in text and "patch TUMBLE" in text
    assert h.render_watch.alerts() == [
        "render window stopped — ValueError: the scene texture is gone"]
    assert h.reloader.runtime_error.startswith("render.draw: ValueError")
    # another error is another entry; a good draw clears the banner
    h.draw_render = lambda dt: (_ for _ in ()).throw(KeyError("u_mix"))
    app.frame(h, now=2.0, dt=1 / 60)
    assert wd.path.read_text().count("=== render error ") == 2
    h.draw_render = lambda dt: log.append("render.draw")
    assert app.frame(h, now=2.1, dt=1 / 60) is True
    assert h.reloader.runtime_error == ""            # the toast clears on a clean frame…
    rw = h.render_watch
    assert rw.error == "" and rw.error_count == 6    # …the render error does not: sticky
    [line] = rw.alerts()
    assert line.startswith("the render window stopped 6 times, last at ")
    assert "KeyError: 'u_mix'" in line and rw.dismissible
    rw.dismiss()
    assert rw.alerts() == [] and not rw.dismissible
    assert rw.errors_logged == 2
    assert wd.status() == f"stall log: {wd.path} (2 render errors)"


def test_a_stranded_target_nonfinite_params_and_warnings_are_logged_once(fake):
    wd, _ = fake
    rw = RenderWatch(wd)
    rw.failed(RuntimeError("once"), 0.0)
    rw.drew(0.1)
    for _ in range(3):
        rw.stranded(5)
    rw.nonfinite(["shape.1.speed", "shape.1.form"])
    rw.nonfinite(["shape.1.speed"])
    rw.nonfinite(lambda: None)                        # a stub registry: ignored
    for _ in range(2):
        rw.warn("patch WAKE: dream.on, but there is no dream worker")
    text = wd.path.read_text()
    assert text.count("=== stranded target ") == 1
    assert "framebuffer 5 was still bound" in text and "RuntimeError: once" in text
    assert text.count("=== non-finite ") == 2 and "shape.1.form" in text
    assert text.count("=== warning ") == 1
    alerts = rw.alerts()
    assert any("stranded" in a for a in alerts) and any("dream.on" in a for a in alerts)
    rw.dismiss()
    rw.warn("patch WAKE: dream.on, but there is no dream worker")   # the next WAKE load
    assert rw.alerts() == [], "a dismissed warning does not come back"
    assert wd.counts() == {"render error": 1, "stranded target": 1, "non-finite": 2,
                           "warning": 1}


def test_a_render_window_that_stops_presenting_is_a_render_stall(fake):
    """The frames go on, but the render window shows nothing new: hidden,
    minimised, occluded — a fullscreen Space or a second display. After
    2 s the watch logs the window's attributes, once, and the banner says
    why; a presented frame clears it and re-arms the log."""
    wd, _ = fake
    state = {"visible": True, "iconified": False, "focused": False,
             "monitor": "Projector", "framebuffer": (1920, 1080), "occluded": False,
             "presentable": True}
    rw = RenderWatch(wd, poll=0.0, info=lambda: dict(state))
    t = 0.0
    for _ in range(30):                 # healthy: presented frames
        rw.drew(t)
        rw.tick(t)
        t += 1 / 60
    assert rw.alerts() == [] and rw.stalls_logged == 0
    state.update(occluded=True, presentable=False)
    for _ in range(180):                # 3 s of frames that reach no screen
        rw.drew(t)
        rw.tick(t)
        t += 1 / 60
    assert rw.stalls_logged == 1, "once per stall"
    text = wd.path.read_text()
    assert text.count("=== render stall ") == 1
    assert "monitor=Projector" in text and "occluded=True" in text
    assert "visible=True" in text and "iconified=False" in text and "framebuffer=(1920, 1080)" in text
    assert rw.alerts() and "covered or on another Space" in rw.alerts()[0]
    state.update(occluded=False, presentable=True)
    rw.drew(t)
    rw.tick(t)
    assert rw.alerts() == []
    # the counter itself stopping (no completed draw) is a stall too
    for _ in range(150):
        rw.tick(t)
        t += 1 / 60
    assert rw.stalls_logged == 2
    assert wd.counts() == {"render stall": 2}


def test_the_backend_reads_the_window_state():
    """overlay.GlfwBackend.window_state over a fake GLFW: what the render
    stall entry records, and whether a frame reaches the screen."""
    attrs = {1: 1, 2: 0, 3: 1}
    g = SimpleNamespace(
        VISIBLE=1, ICONIFIED=2, FOCUSED=3,
        get_window_attrib=lambda w, a: attrs[a],
        get_framebuffer_size=lambda w: (2560, 1600),
        get_window_monitor=lambda w: None,
        get_window_pos=lambda w: (16, 16), get_window_size=lambda w: (1280, 800),
    )
    b = GlfwBackend(g)
    b._nswindow = lambda win: None
    st = b.window_state("win")
    assert st["presentable"] and st["monitor"] == "none (windowed)"
    assert st["framebuffer"] == (2560, 1600)
    attrs[2] = 1                          # minimised
    assert not b.window_state("win")["presentable"]


def test_one_dark_output_is_a_warning_and_all_dark_is_the_stall(fake, tmp_path):
    """The glass presents and the projector is minimised: no render stall
    (an output still shows the frame), but after 2 s a warning naming the
    projector with why and its window state in the log — once per message.
    It coming back clears nothing on the banner (a warning stays until
    dismissed) and logs nothing more."""
    wd, _ = fake
    glass, proj = _out_state(monitor="DELL"), _out_state()
    rw = RenderWatch(wd, poll=0.0, info=lambda: dict(glass),
                     outputs=lambda: [("output 1 (glass)", dict(glass)),
                                      ("output 2 (projector)", dict(proj))])
    t = _run(rw, 0.0, 0.5)
    proj.update(iconified=True, presentable=False)
    t = _run(rw, t, 1.9)
    assert rw.alerts() == []                              # under the limit
    t = _run(rw, t, 2.0)
    assert rw.stalls_logged == 0 and rw.stalled == ""
    msg = "output 2 (projector): no picture for 2 s — the window is minimised"
    assert rw.alerts() == [msg]
    text = wd.path.read_text()
    assert text.count("=== warning ") == 1 and msg in text
    assert "output 2 (projector): visible=True, iconified=True" in text
    t = _run(rw, t, 3.0)
    assert wd.path.read_text().count("=== warning ") == 1   # once
    # output 1 dark while 2 presents: the same rule, naming output 1
    proj.update(iconified=False, presentable=True)
    glass.update(occluded=True, presentable=False)
    t = _run(rw, t, 2.5)
    assert rw.stalls_logged == 0
    assert any(a.startswith("output 1 (glass): no picture") for a in rw.alerts())
    # a present that raised: a warning naming it, with its traceback
    try:
        raise RuntimeError("lost the context")
    except RuntimeError as e:
        rw.output_failed("output 2 (projector)", e)
        rw.output_failed("output 2 (projector)", e)
    text = wd.path.read_text()
    assert text.count("output 2 (projector): its picture failed — RuntimeError: "
                      "lost the context") == 1
    assert "Traceback" in text

    # both outputs dark: "no render frame presented" is the stall, as with
    # one window: one entry, and no per-output warning (no other output presents)
    both = Watchdog(tmp_path / "both.log", clock=Clock(), wall=lambda: 1_790_000_000.0,
                    loadable=lambda: "TUMBLE")
    assert both.open()
    try:
        glass, proj = _out_state(monitor="DELL"), _out_state()
        rw = RenderWatch(both, poll=0.0, info=lambda: dict(glass),
                         outputs=lambda: [("output 1 (glass)", dict(glass)),
                                          ("output 2 (projector)", dict(proj))])
        t = _run(rw, 0.0, 0.5)
        glass.update(occluded=True, presentable=False)
        proj.update(iconified=True, presentable=False)
        t = _run(rw, t, 3.0)
        assert rw.stalls_logged == 1 and "covered or on another Space" in rw.stalled
        assert rw.warnings == []
        assert both.counts() == {"render stall": 1}
        # one output listed: the first output's own answer, exactly as before
        one = RenderWatch(both, poll=0.0, info=lambda: dict(glass),
                          outputs=lambda: [("output 1", dict(glass))])
        _run(one, 0.0, 3.0)
        assert one.stalls_logged == 1
    finally:
        both.close()


def test_a_pending_gl_error_is_told_and_out_of_memory_reaches_the_banner():
    """Read before the flush, so PyOpenGL's check can't raise someone else's error as
    the frame's; out of memory reaches the banner, the rest the log, once each."""
    log: list[str] = []
    told: list = []
    errors = iter(["GL_INVALID_VALUE", "GL_OUT_OF_MEMORY", "GL_NO_ERROR"])

    class C(_Ctx):
        @property
        def error(self):
            return next(errors)

    g = _SwapGlfw(log)
    app_glfw, app.glfw = app.glfw, g
    try:
        slots = _rig_slots("glass", presenter=lambda sl: _Pres(log, sl.name))
        watch = SimpleNamespace(gl_error=lambda e: (told.append(e), log.append("told")))
        app._draw_render(_Renderer(log), C(log), object(), slots, _rig_root(log, slots, g), watch,
                         flush=lambda: log.append("flush"))
    finally:
        app.glfw = app_glfw
    assert told == ["GL_INVALID_VALUE", "GL_OUT_OF_MEMORY"]
    assert log.index("told") < log.index("flush")
    w = RenderWatch(SimpleNamespace(), info=dict)
    logged: list = []
    w._once = lambda key, kind, msg, body="": logged.append(key) or True
    w.gl_error("GL_INVALID_VALUE")
    assert w.warnings == [] and logged == ["gl error:GL_INVALID_VALUE"]
    w.gl_error("GL_OUT_OF_MEMORY")
    assert w.warnings == ["a render frame left GL_OUT_OF_MEMORY pending"]
