"""The process that looks at the watched files: what it scans, what it says, that a quiet
poll makes no system call, that no change is lost, and that it goes with the engine."""

import contextlib
import os
import signal
import subprocess
import sys
import textwrap
import time

import pytest
from support.loadable import boot, put

from hyperspace import filewatch, library
from hyperspace.fx import FxState
from hyperspace.hotreload import HotReloader
from hyperspace.render import Renderer
from hyperspace.view import shape_of

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the app runs on macOS and Linux")
PERIOD = 0.02
_clock = [1_000_000_000.0]


@pytest.fixture
def watch(monkeypatch):
    monkeypatch.setattr(filewatch, "_watch", None)
    w = filewatch.start(PERIOD)
    yield w
    w.close()


def until(ask, seconds=20.0):
    end = time.monotonic() + seconds
    while not (got := ask()):
        assert time.monotonic() < end, "nothing within the wait"
        time.sleep(0.005)
    return got


def touch(path):
    _clock[0] += 2
    os.utime(path, (_clock[0], _clock[0]))


def alive(pid: int) -> bool:
    """Running: a zombie nobody reaped is not."""
    said = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True,
                          check=False).stdout.strip()
    return bool(said) and not said.startswith("Z")


@contextlib.contextmanager
def posix_calls():
    """The names of the `posix` functions this thread calls inside, but the ones that
    only work on a string."""
    made: list[str] = []

    def heard(_frame, event, arg):
        if event == "c_call":
            home = getattr(arg, "__module__", None) or type(getattr(arg, "__self__", None)).__module__
            if home == "posix" and arg.__name__ not in ("fspath", "_path_normpath", "_path_splitroot_ex"):
                made.append(arg.__name__)

    sys.setprofile(heard)
    try:
        yield made
    finally:
        sys.setprofile(None)


# ---- what is scanned ----

def test_a_folder_entry_names_its_files_by_depth_links_and_hidden_folders(tmp_path):
    for name in ("top.json", "a/one.json", "a/b/two.json", "a/note.txt", ".hid/no.json"):
        f = tmp_path / "lib" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{}")
    away = tmp_path / "away"
    away.mkdir()
    (away / "far.json").write_text("{}")
    (tmp_path / "lib" / "link").symlink_to(away)
    (tmp_path / "lib" / "a" / "gone.json").symlink_to(tmp_path / "nowhere")

    def seen(*a, **k):
        return {os.path.relpath(p, tmp_path / "lib")
                for p in filewatch.scan(filewatch.folder(tmp_path / "lib", ".json", *a, **k))}

    assert seen() == {"top.json"}
    assert seen(1, 1) == {"a/one.json", "link/far.json"}
    assert seen(1, 1, hidden=True) == {"a/one.json", "link/far.json", ".hid/no.json"}
    assert seen(0, None, links=False) == {"top.json", "a/one.json", "a/b/two.json"}
    assert filewatch.scan(filewatch.folder(tmp_path / "none", ".json")) == {}
    assert filewatch.scan(filewatch.files([tmp_path / "none"])) == {}


def test_what_each_consumer_asks_for_covers_every_file_it_stats(tmp_path):
    lib = boot(tmp_path / "home").lib
    root = lib.home
    away = tmp_path / "away"
    away.mkdir()
    (away / "far.json").write_text("{}")
    for name in ("loadable/A.json", "loadable/party/deep/B.json", "patches/p.json", "patches/view/v.json",
                 "patches/.odd/o.json", "playlists/l.json", "other/x.json", "other/deep/no.json",
                 "loadable/.cache/c.json", ".hid/h.json", "stray.json"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("{}")
    (root / "linked").symlink_to(away)
    (root / "loadable" / "linked").symlink_to(away)
    own = {str(p): p.stat().st_mtime_ns for p in lib._scan()}
    assert len(own) >= 8 and str(root / "linked" / "far.json") in own
    assert filewatch.scan(lib._watched()) == own

    fx = FxState()
    assert {os.path.basename(p) for p in filewatch.scan(fx._watched())} \
        == {"_common.glsl" if n == "_common" else n for n in fx._scan()}
    r = HotReloader(list, watchers=())
    assert set(filewatch.scan(r._watched())) == {str(f) for _name, f in r._files()}


# ---- a poll that looks only when something moved ----

def test_a_quiet_poll_makes_no_system_call_and_an_edit_is_still_seen(tmp_path, watch):
    rig = boot(tmp_path / "home")
    rig.lib.period = 0.0
    path = put(rig.home, "LIVE", values={"shape.1.form": 2})
    rig.loaded_patch.load("LIVE")
    fx = FxState()
    pics = Renderer.__new__(Renderer)       # (its shader check alone, which needs no context)
    pics._reload_check, pics._patterns_mtime = 29, Renderer._shader_mtime()
    r = HotReloader(list, period=0.0, watchers=[rig.lib])

    def poll():
        r.poll()
        fx.poll()
        pics._reload_check = 29
        pics._maybe_reload_patterns()

    def quiet():
        with posix_calls() as made:
            poll()
        return not made

    with posix_calls() as made:             # nobody has looked yet: each looks for itself
        poll()
    assert made.count("stat") > 100
    until(quiet)
    for _ in range(20):
        assert quiet()
    path.write_text(path.read_text().replace('"shape.1.form": 2', '"shape.1.form": 9'))
    touch(path)
    until(lambda: poll() or shape_of(rig.view).form == 9)
    until(quiet)


def test_our_own_writes_are_no_edit_and_a_hand_move_between_folders_is_followed(tmp_path, watch):
    rig = boot(tmp_path / "home")
    lib = rig.lib
    lib.period = 0.0
    lib.poll()
    until(lambda: not lib.poll() and watch.serial("library", lib._watched()) == lib._looked)
    path = put(rig.home, "Mine", values={"shape.1.form": 2})
    until(lambda: lib.poll())               # a file someone else made: seen
    rig.loaded_patch.load("Mine")
    at = lib._looked
    lib.overwrite("loadable")               # ours: said by the process, and no edit
    until(lambda: watch.serial("library", lib._watched()) != at)
    assert lib.poll() is False and lib._looked != at
    (path.parent / "party").mkdir()
    path.rename(path.parent / "party" / path.name)
    until(lambda: lib.poll())
    assert lib.current("loadable") == "party/Mine"


def test_a_file_added_is_listed_though_its_folders_time_did_not_move(tmp_path, watch, monkeypatch):
    """A coarse filesystem: the walk kept by the library reads as good, and the
    process says a change once."""
    rig = boot(tmp_path / "home")
    lib = rig.lib
    lib.period = 0.0
    put(rig.home, "One")
    monkeypatch.setattr(library, "_now", lambda: 0.0)       # the kept walk never ages
    monkeypatch.setattr(library, "_mtime", lambda _p: 1)
    until(lambda: not lib.poll() and watch.serial("library", lib._watched()) == lib._looked)
    put(rig.home, "Two")
    until(lambda: lib.poll())
    assert "Two" in lib.list("loadable")


def test_a_module_imported_later_is_seen_not_changed_and_its_next_save_lands(tmp_path, watch, monkeypatch):
    import importlib

    root = tmp_path / "latepkg"
    root.mkdir()
    for name, src in (("__init__", ""), ("mod_a", "V = 1\n"), ("mod_b", "V = 1\n")):
        (root / f"{name}.py").write_text(src)
        touch(root / f"{name}.py")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        importlib.import_module("latepkg.mod_a")
        r = HotReloader(list, package="latepkg", modules=("mod_a", "mod_b"), period=0.0)
        until(lambda: not r.poll() and r._looked is not None)
        mod_b = importlib.import_module("latepkg.mod_b")
        assert not r.poll()                 # new to the process: looked at here, and recorded
        until(lambda: not r.poll() and r._looked is not None)
        assert r.status == ""
        (root / "mod_b.py").write_text("V = 22\n")
        touch(root / "mod_b.py")
        until(lambda: r.poll())
        assert mod_b.V == 22 and "mod_b" in r.status
    finally:
        for name in ("latepkg", "latepkg.mod_a", "latepkg.mod_b"):
            sys.modules.pop(name, None)


def test_other_entries_for_a_name_are_looked_at_from_then_on(tmp_path, watch):
    """The library's root moves while the app runs."""
    one, two = tmp_path / "one", tmp_path / "two"
    for d in (one, two):
        d.mkdir()
        (d / "a.json").write_text("{}")
    first, second = filewatch.folder(one, ".json"), filewatch.folder(two, ".json")
    assert watch.serial("k", first) is None         # not looked at yet
    at = until(lambda: watch.serial("k", first))
    assert watch.serial("k", second) is None        # another place: unknown again
    now = until(lambda: watch.serial("k", second))
    assert now != at
    touch(one / "a.json")                           # nobody's now
    time.sleep(10 * PERIOD)
    assert watch.serial("k", second) == now
    touch(two / "a.json")
    until(lambda: watch.serial("k", second) != now)
    now = watch.serial("k", second)
    (two / "a.json").unlink()                       # a file gone is a change too
    until(lambda: watch.serial("k", second) != now)


# ---- with no process, and its end ----

def test_without_its_process_every_poll_looks_for_itself(tmp_path, watch, capfd):
    rig = boot(tmp_path / "home")
    rig.lib.period = 0.0
    until(lambda: not rig.lib.poll() and rig.lib._looked is not None)
    watch.proc.kill()
    until(lambda: not watch.up)
    assert "the frame looks for edits itself" in capfd.readouterr().err
    put(rig.home, "New")
    assert rig.lib.poll() and rig.lib._looked is None
    assert not rig.lib.poll()


def test_a_process_that_will_not_start_is_said_and_the_app_goes_on(monkeypatch, capfd):
    monkeypatch.setattr(filewatch, "_watch", None)
    monkeypatch.setattr(filewatch.sys, "executable", "/no/such/python")
    w = filewatch.start(PERIOD)
    until(lambda: not w.up)
    assert "did not start" in capfd.readouterr().err
    assert filewatch.serial("k", filewatch.files([__file__])) is None
    w.close()


def test_close_ends_the_process_and_reaps_it(watch):
    until(lambda: watch.proc)
    pid = watch.proc.pid
    until(lambda: alive(pid))
    watch.close()
    assert watch.proc.returncode == 0 and not alive(pid)
    assert watch.serial("k", filewatch.files([__file__])) is None


@pytest.mark.parametrize("stopped", [False, True], ids=["looking", "stuck"])
def test_close_does_not_wait_on_a_process_that_will_not_go(watch, stopped):
    until(lambda: watch.proc)
    if stopped:
        os.kill(watch.proc.pid, signal.SIGSTOP)
    t0 = time.monotonic()
    watch.close()
    assert time.monotonic() - t0 < 1.0 and watch.proc.returncode is not None


def test_the_process_goes_when_the_engine_is_killed():
    code = textwrap.dedent("""
        import time
        from hyperspace import filewatch
        w = filewatch.start(0.02)
        while w.serial("k", filewatch.files([filewatch.__file__])) is None:
            time.sleep(0.01)
        print(w.proc.pid, flush=True)
        time.sleep(60)
    """)
    engine = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        pid = int(engine.stdout.readline())
        assert alive(pid)
        engine.kill()
        engine.wait()
        until(lambda: not alive(pid))
    finally:
        engine.kill()
        engine.wait()
        engine.stdout.close()


def test_the_process_imports_nothing_of_the_package():
    code = f"import runpy, sys; runpy.run_path({filewatch.__file__!r}, run_name='x'); " \
           "print([m for m in sys.modules if m.split('.')[0] in ('hyperspace', 'numpy', 'glfw')])"
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
