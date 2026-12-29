"""What keeps a test off the owner's machine: its own home, no real MIDI or
joysticks, a hang that fails alone, one GL context per test."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"


def test_every_test_runs_in_its_own_temporary_home(tmp_path):
    from hyperspace import config, library, routing

    assert os.environ["HYPERSPACE_HOME"] == str(tmp_path / "home")
    owner = Path("~/Hyperspace").expanduser()
    assert library.home() == tmp_path / "home"
    for path in (library.home(), routing.bindings_path(library.home()), library.home() / config.FILE):
        assert tmp_path in path.parents or path == tmp_path
        assert owner not in (path, *path.parents)
    assert not owner.is_relative_to(tmp_path)


def test_no_test_sees_a_real_midi_port_or_joystick():
    import glfw
    import mido

    assert list(mido.get_input_names()) == []
    assert list(mido.get_output_names()) == []
    with pytest.raises(OSError):
        mido.open_input("any port")
    with pytest.raises(OSError):
        mido.open_output("any port")
    with pytest.raises(OSError):
        mido.open_input()
    assert not glfw.joystick_present(0)
    assert glfw.get_joystick_guid(0) is None
    for getter in (glfw.get_joystick_buttons, glfw.get_joystick_hats, glfw.get_joystick_axes):
        assert not getter(0)


_HANG = """
import os
import time


def test_a_passes():
    pass


def test_b_hangs():
    time.sleep(300)


def test_c_passes():
    pass


def test_d_crashes_its_worker():
    if os.environ.get("INNER_CRASH"):
        os._exit(1)


def test_e_passes():
    pass
"""

_INNER_CONFTEST = """
import importlib.util

_spec = importlib.util.spec_from_file_location("hs_conftest", {conftest!r})
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
pytest_addoption = _mod.pytest_addoption
pytest_configure = _mod.pytest_configure
"""


def _inner(tmp_path, args, env=None):
    """Run `_HANG` in a pytest of its own with the repository's pytest settings
    (pyproject's addopts and timeout method) and this conftest's configure hook."""
    ini = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["pytest"]["ini_options"]
    run = tmp_path / "run"
    run.mkdir()
    (run / "conftest.py").write_text(_INNER_CONFTEST.format(conftest=str(TESTS / "conftest.py")))
    (run / "test_inner.py").write_text(textwrap.dedent(_HANG))
    (run / "pytest.ini").write_text(
        f"[pytest]\naddopts = {ini['addopts'].replace(chr(10), ' ')}\n"
        f"timeout_method = {ini['timeout_method']}\n")
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-c", str(run / "pytest.ini"),
         "--rootdir", str(run), *args, str(run / "test_inner.py")],
        cwd=run, env=dict(os.environ, **(env or {})), capture_output=True, text=True,
        timeout=100, check=False)


@pytest.mark.slow
def test_a_hung_test_fails_alone_and_names_itself(tmp_path):
    ini = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["pytest"]["ini_options"]
    assert "--timeout=120" in ini["addopts"]
    assert "--dist load" in ini["addopts"] and "--max-worker-restart=4" in ini["addopts"]
    assert ini["timeout_method"] == "thread"

    # xdist workers: the thread method ends a hang that no signal could interrupt, and the
    # run goes on (the cap is shortened from 120 s to keep the run short)
    xdist = tmp_path / "xdist"
    xdist.mkdir()
    out = _inner(xdist, ["-n", "2", "--timeout=3"])
    text = out.stdout + out.stderr
    assert "FAILED test_inner.py::test_b_hangs" in text, text
    assert "1 failed, 4 passed" in text, text

    # a serial run: the signal method fails the test and goes on
    serial = tmp_path / "serial"
    serial.mkdir()
    out = _inner(serial, ["-n0", "--timeout=2"])
    text = out.stdout + out.stderr
    assert "FAILED test_inner.py::test_b_hangs" in text and "Timeout" in text, text
    assert "1 failed, 4 passed" in text, text

    # a crashed worker's queue goes to its replacement: the run still reports the others
    crash = tmp_path / "crash"
    crash.mkdir()
    out = _inner(crash, ["-n", "2", "--timeout=3"], env={"INNER_CRASH": "1"})
    text = out.stdout + out.stderr
    assert "FAILED test_inner.py::test_d_crashes_its_worker" in text and "crashed" in text, text
    assert "FAILED test_inner.py::test_b_hangs" in text, text
    assert "2 failed, 3 passed" in text, text


def _ctx_fixtures():
    """(file, scope) of each module-level fixture named `ctx` in the shared conftest and
    in the part folders under tests/."""
    found = []
    for path in [TESTS / "conftest.py", *sorted(TESTS.glob("*/**/*.py"))]:
        if "__pycache__" in path.parts:
            continue
        for node in ast.parse(path.read_text()).body:
            if not (isinstance(node, ast.FunctionDef) and node.name == "ctx"):
                continue
            for dec in node.decorator_list:
                call = dec.func if isinstance(dec, ast.Call) else dec
                if ast.unparse(call) == "pytest.fixture":
                    keywords = dec.keywords if isinstance(dec, ast.Call) else []
                    scope = next((k.value.value for k in keywords if k.arg == "scope"),
                                 "function")
                    found.append((path, scope))
    return found


def test_the_gl_context_is_one_per_test_except_in_the_frame_modules():
    shared = TESTS / "conftest.py"
    mine = [scope for path, scope in _ctx_fixtures() if path == shared]
    assert mine == ["function"]
    fixture = next(n for n in ast.parse(shared.read_text()).body
                   if isinstance(n, ast.FunctionDef) and n.name == "ctx")
    body = [ast.unparse(s) for s in fixture.body]
    yielded = next(i for i, s in enumerate(body) if s.startswith("yield"))
    assert "c.release()" in body[yielded + 1:]

    wide = [path for path, scope in _ctx_fixtures() if scope != "function"]
    for path in wide:
        assert ("golden_frame" in path.stem or "graph_frame" in path.stem
                or ("frame" in path.stem and path.parent.name in {"golden", "graph"})), path
