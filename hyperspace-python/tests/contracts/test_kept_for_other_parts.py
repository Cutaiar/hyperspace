"""Whole-app checks whose outcomes belong to the host and media parts: hot reload, the quit
signals, the keyed ramp. They stay here until those parts claim them."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

import numpy as np
import pytest

from contracts._4 import PACKAGE, refusal, report
from hyperspace import glsl, machinestore
from hyperspace.hotreload import MODULES

ROOT = Path(__file__).resolve().parents[2]

# ---- hot reload


@pytest.mark.live
def test_a_save_reaches_every_live_object_of_the_real_app(gl_window_ok, tmp_path):
    """`app.main`, in a process of its own, with `tools/drive_hot_reload.py` marking the
    first module on the list saved, so every module reloads and every target is re-classed:
    no error, none left on an old class, `Renderer.on_reload` ran, the frames after it draw."""
    env = dict(os.environ, HYPERSPACE_TOUCH=MODULES[0], TMPDIR=str(tmp_path))
    out = subprocess.run(
        [sys.executable, "tools/app_driver.py", "tools/drive_hot_reload.py",
         "--out", str(tmp_path / "run"), "--every", "100000"],
        capture_output=True, text=True, check=False, cwd=str(ROOT), env=env, timeout=110)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    assert f"reloaded: {MODULES[0]}" in out.stdout, out.stdout[-2000:] + out.stderr[-2000:]


REPORT = "import sys; sys.path.insert(0, 'tests'); from contracts import _4 as t; t.report()"
# no module of the app's own core may go unread for want of an import
CORE = {"library", "deck", "render", "outputs", "ui", "routing", "params", "loadable", "motion",
        "hands.core", "media.mixer"}


@pytest.mark.slow
def test_every_class_in_a_hot_module_can_be_re_classed():
    """Over a hot class, a hot class can't add to the layout: it can't declare slots, and
    it can't be slotless over one that declares any (it gains a `__dict__`). A class that
    needs slots there takes them from `hot_slots.py`. A module whose optional dependency is
    missing is skipped by name; CORE is not."""
    out = subprocess.run([sys.executable, "-c", REPORT], capture_output=True, text=True,
                         check=False, cwd=str(ROOT), timeout=110)
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert not got["wrong"], got["wrong"]
    assert not got["unmodelled"], got["unmodelled"]
    assert not {f"{PACKAGE}.{name}" for name in CORE} & set(got["skipped"]), got["skipped"]
    assert got["checked"] > 300, got


def _hot(source: str) -> tuple[type, set[str]]:
    """The class `V` of `source`, as a module named `hotmod` defines it; `Cold` is cold."""
    mod = types.ModuleType("hotmod")
    mod.__dict__["Cold"] = type("Cold", (), {"__slots__": ("c",), "__module__": "coldmod"})
    exec(source, mod.__dict__)  # noqa: S102 — this file's own literals
    return mod.V, {"hotmod"}


GENERIC = """
from typing import Generic, TypeVar
T = TypeVar('T')
class Lib(Generic[T]): pass
class V(Lib[int]):
    __slots__ = ('a',)
"""
SLOTTED_DATACLASS = """
from dataclasses import dataclass
class Lib: pass
@dataclass(slots=True)
class V(Lib):
    a: int = 0
"""
ABSTRACT = """
from abc import ABC, abstractmethod
class V(ABC):
    @abstractmethod
    def f(self): ...
"""

SHAPES = [
    # a `__slots__` subclass of a hot base
    ("class Lib: pass\nclass V(Lib):\n    __slots__ = ('a',)", True),
    ("class Lib: pass\nclass V(Lib):\n    __slots__ = ['a']", True),
    # a slotless class over a slotted one gains a __dict__: refused, even over empty slots
    ("class S:\n    __slots__ = ('x',)\nclass V(S): pass", True),
    ("class S:\n    __slots__ = ()\nclass V(S): pass", True),
    # the spellings a reading of the source would miss
    ("class Lib: pass\nclass V(Lib):\n    __slots__: tuple = ('a',)", True),
    (GENERIC, True),
    ("class Lib: pass\nAlias = Lib\nclass V(Alias):\n    __slots__ = ('a',)", True),
    (SLOTTED_DATACLASS, True),
    # how it is done, and what was always fine
    ("class Lib: pass\nclass V(Cold, Lib): pass", False),
    ("class Lib: pass\nclass V(Lib): pass", False),
    ("class S:\n    __slots__ = ('x',)\nclass V(S):\n    __slots__ = ()", False),
    ("class Lib: pass\nclass V(Lib):\n    __slots__ = ()", False),
    ("class V(Cold):\n    __slots__ = ('a',)", False),
    ("class V:\n    __slots__ = ('a',)", False),
    (ABSTRACT, False),
]
# Only a third-party `ModuleNotFoundError` skips. A cycle in `from .x import Name`
# form, or a package that's there and won't load, fails rather than leave classes unread.
IMPORT_ERRORS = [
    ModuleNotFoundError("No module named 'hyperspace.gone'", name="hyperspace.gone"),
    ImportError("cannot import name 'X' from partially initialized module",
                name="hyperspace.ui_desk"),
    ImportError("cannot open shared object file"),
    ImportError("libfoo.so: cannot open shared object file", name="third_party"),
]


@pytest.mark.parametrize("case", [*SHAPES, *IMPORT_ERRORS],
                         ids=[f"shape{i}" for i in range(len(SHAPES))]
                         + [f"import{i}" for i in range(len(IMPORT_ERRORS))])
def test_the_reclass_rule_refuses_what_it_should_and_skips_only_a_missing_third_party_package(
        case):
    if isinstance(case, BaseException):
        def importer(_name):
            raise case

        with pytest.raises(ImportError):
            report(importer)
    else:
        source, refused = case
        cls, hot = _hot(source)
        assert bool(refusal(cls, hot)) is refused


COLD = """
import importlib, json, pkgutil, sys
import hyperspace
names = sorted(m.name for m in pkgutil.walk_packages(hyperspace.__path__, "hyperspace."))
bad = {}
for name in names:
    for k in [k for k in sys.modules if k == "hyperspace" or k.startswith("hyperspace.")]:
        del sys.modules[k]
    try:
        importlib.import_module(name)
    except (AttributeError, ImportError) as e:
        if isinstance(e, AttributeError) or "circular" in str(e) or "partially" in str(e):
            bad[name] = f"{type(e).__name__}: {e}"
    except Exception:
        pass            # an optional dependency's own failure: not a cycle
print(json.dumps({"n": len(names), "bad": bad}))
"""


# the cold walk on a shared CI runner takes 65-75 s and has passed 110 s under load
COLD_S = 240


@pytest.mark.slow
@pytest.mark.timeout(COLD_S + 60)
def test_every_module_imports_alone():
    """Each of the package's modules imports first, into a process with none of the
    package loaded, so an import cycle the app's own order never meets still fails."""
    out = subprocess.run([sys.executable, "-c", COLD], capture_output=True, text=True,
                         check=False, cwd=str(ROOT), timeout=COLD_S)
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["n"] > 100 and not got["bad"], got["bad"]


# ---- quit signals

# what `[project.scripts]` runs with no verb: `hyperspace = "hyperspace.cli:run"`
LAUNCH = [sys.executable, "-c", "from hyperspace.cli import run; run()"]
# the launches the quit is held for: the default (this user's engine and its panel
# process) and the engine with the panel drawn in its own process; both serve
# control, which is how the test hears that the frames run
PANELS = {"process": [], "here": ["--engine", "--panel", "here"]}
# the `dream` namespace of the home's machine.json: the dream off, as
# tools/app_driver.py launches with
DREAM = {"enabled": False}
UP_S = 90.0        # startup, as slow as a loaded runner's software GL makes it
QUIT_S = 20.0      # the signal to the exit: `close_all` shares a 2 s deadline
SETTLE_S = 0.5     # frames drawn before the signal, so it lands mid-frame


def _env(home: Path, engine: Path) -> dict[str, str]:
    """The app's environment: a home and an engine folder of its own, and
    `HYPERSPACE_FRAMES` high enough to be no exit of its own."""
    return dict(os.environ, HYPERSPACE_HOME=str(home), HYPERSPACE_FRAMES="100000000",
                HYPERSPACE_ENGINE=str(engine))


def _launch(home: Path, flags: list[str], engine: Path) -> subprocess.Popen:
    """The real app, headless-ish, running until something stops it."""
    home.mkdir(parents=True, exist_ok=True)
    machinestore.write(home, "dream", DREAM)
    return subprocess.Popen([*LAUNCH, *flags], cwd=str(ROOT), env=_env(home, engine), text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _in_the_loop(p: subprocess.Popen, home: Path, engine: Path) -> None:
    """Wait until the app is drawing frames: the engine answers its control
    clients from its frame loop alone, so `hyperspace engine status` answering
    is the loop running; `SETTLE_S` more and the signal lands inside a frame."""
    until = time.monotonic() + UP_S
    while time.monotonic() < until:
        got = subprocess.run([*LAUNCH, "engine", "status"], cwd=str(ROOT), env=_env(home, engine),
                             capture_output=True, text=True, check=False, timeout=30)
        if got.returncode == 0:
            time.sleep(SETTLE_S)
            return
        if p.poll() is not None:
            _, err = p.communicate()
            pytest.fail(f"the app exited during startup ({p.returncode}):\n{err[-3000:]}")
        time.sleep(0.05)
    p.kill()
    _, err = p.communicate()
    pytest.fail(f"the app never reached its frame loop:\n{err[-3000:]}")


@pytest.fixture
def quiet_on_a_mac(request):
    """The real app's windows take the focus on a Mac: there this waits for `--all`."""
    if sys.platform == "darwin" and not request.config.getoption("--all"):
        pytest.skip("the real app takes the focus on a Mac: `pytest --all`")


@pytest.mark.slow
@pytest.mark.parametrize("panel", sorted(PANELS))
def test_ctrl_c_quits_the_real_app_without_a_traceback(quiet_on_a_mac, gl_window_ok, tmp_path, panel):
    """A Ctrl-C into the running app leaves it the way quitting does:
    nothing on stderr, 0, and the teardown's own files written; with its
    panel in a process of its own, that process goes too."""
    home = tmp_path / "home"
    engine = Path(tempfile.mkdtemp(prefix="hs-"))     # short: its sockets' paths have a limit
    p = _launch(home, PANELS[panel], engine)
    _in_the_loop(p, home, engine)
    started = _panels_of(engine, within=UP_S if panel == "process" else 0.0)
    assert bool(started) == (panel == "process"), f"panel processes: {started}"

    sent = time.monotonic()
    p.send_signal(signal.SIGINT)
    try:
        _, err = p.communicate(timeout=QUIT_S)
    except subprocess.TimeoutExpired:
        p.kill()
        _, err = p.communicate()
        pytest.fail(f"Ctrl-C left the app running:\n{err[-3000:]}")

    tail = err[-3000:]
    assert "Traceback" not in err, f"Ctrl-C dumped a traceback:\n{tail}"
    assert "KeyboardInterrupt" not in err, f"Ctrl-C unwound the stack:\n{tail}"
    assert p.returncode == 0, f"Ctrl-C exited {p.returncode}:\n{tail}"
    # the teardown ran: `_quiet(save_windows)` is its first line, and nothing
    # else in a launch writes the windows' places (placement.py)
    assert machinestore.read(home, machinestore.WINDOWS), f"Ctrl-C skipped the teardown:\n{tail}"
    assert time.monotonic() - sent < QUIT_S
    for pid in started:
        assert not _alive(pid), f"the panel process {pid} outlived its engine"
    shutil.rmtree(engine, ignore_errors=True)


def _panels_of(engine: Path, within: float) -> list[int]:
    """The pids of the panel processes serving `engine`'s folder, waited for
    up to `within` s: the engine starts its panel once its frames run."""
    until = time.monotonic() + within
    while True:
        got = subprocess.run(["pgrep", "-f", f"hyperspace.panelmain --dir {engine}"],
                             capture_output=True, text=True, check=False).stdout.split()
        if got or time.monotonic() >= until:
            return [int(x) for x in got]
        time.sleep(0.1)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# A frame that never comes back to the loop's condition *and* never returns to
# the interpreter: two locks of a non-recursive mutex on one thread, which is a
# driver's deadlock without a driver. `pthread_mutex_lock` returns for no signal,
# so no Python handler runs again in this process.
WEDGED = """
import ctypes

from hyperspace import app

app._install_quit_signals()
lib = ctypes.CDLL(None)
m = ctypes.create_string_buffer(128)      # pthread_mutex_t: 40 bytes on glibc, 64 on macOS
lib.pthread_mutex_init(m, None)
lib.pthread_mutex_lock(m)
print("wedging", flush=True)
lib.pthread_mutex_lock(m)
print("impossible", flush=True)
"""


def test_one_sigterm_ends_an_app_wedged_in_a_native_call():
    """The rule that keeps `_install_quit_signals` to SIGINT.

    A show whose driver has deadlocked is exactly when a kill has to work,
    and it is exactly when no Python can run to notice one. The kernel's
    default disposition is the only thing that ends this process, so nothing
    may take SIGTERM away from it, not even a handler that arms a deadline.
    """
    p = subprocess.Popen([sys.executable, "-c", WEDGED], cwd=str(ROOT), text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert p.stdout is not None
    assert p.stdout.readline().strip() == "wedging", "the app never reached the deadlock"

    p.send_signal(signal.SIGTERM)
    try:
        out, err = p.communicate(timeout=QUIT_S)
    except subprocess.TimeoutExpired:
        p.kill()
        pytest.fail("one SIGTERM left a wedged app running: something is handling it")
    assert "impossible" not in out, "the mutex was not a deadlock; the test proves nothing"
    assert p.returncode == -signal.SIGTERM, f"{p.returncode}: {err[-2000:]}"


def test_the_quit_handlers_are_installed_before_the_windows_and_again_before_the_loop():
    """The first call is before `glfw.init`, so a Ctrl-C through startup is a quit
    too; the second after everything is open, in case a driver installed a
    SIGINT handler of its own over ours."""
    src = (ROOT / "hyperspace" / "app.py").read_text()
    assert src.index("quitting = _install_quit_signals()") < src.index("if not glfw.init():")
    assert src.index("_install_quit_signals(quitting)\n") < src.index("while not (quitting.asked")
    # and what main does on the way out, after the last window is gone
    assert src.index("_restore_quit_signals(quitting)\n") > src.index("glfw.terminate()")


# ---- the keyed ramp

def _key(ctx, level, soft, m, ramp) -> float:
    """Key's ramp (`glsl.KEY_RAMP`, peak) for one grey pixel `m`, read back as float."""
    prog = ctx.program(
        vertex_shader="#version 330\nin vec2 p; void main() { gl_Position = vec4(p, 0, 1); }",
        fragment_shader="#version 330\n" + glsl.KEY_RAMP + """
uniform float m;
out vec4 o;
void main() { o = vec4(key_ramp(vec3(m))); }""")
    for k, v in (("u_measure", 0), ("u_level", level), ("u_soft", soft), ("u_keep", 0),
                 ("u_invert", 0), ("u_ramp", ramp), ("m", m)):
        if k in prog:                 # (the compiler drops a uniform it can fold)
            prog[k].value = v
    vbo = ctx.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())
    vao = ctx.vertex_array(prog, [(vbo, "2f", "p")])
    fbo = ctx.framebuffer(color_attachments=[ctx.texture((1, 1), 4, dtype="f4")])
    fbo.use()
    vao.render()
    got = float(np.frombuffer(fbo.read(components=4, dtype="f4"), "f4")[0])
    for x in (fbo, vao, vbo, prog):
        x.release()
    return got


@pytest.mark.parametrize("ramp", [0, 1])
def test_a_narrow_ramp_has_a_coverage_at_its_level(ctx, ramp):
    """A softness too small to move the upper edge in float32
    (level 0.5, softness 1e-8) gave 0 / 0 at the level. The ramp takes its
    width, as the old linear branch divided by the softness itself."""
    assert np.float32(0.5) + np.float32(1e-8) == np.float32(0.5)     # (the edge does not move)
    got = _key(ctx, 0.5, 1e-8, 0.5, ramp)
    assert np.isfinite(got) and got == 0.0
    assert _key(ctx, 0.5, 1e-8, 0.75, ramp) == 1.0
    assert _key(ctx, 0.25, 0.5, 0.5, ramp) == pytest.approx(0.5, abs=1e-6)
