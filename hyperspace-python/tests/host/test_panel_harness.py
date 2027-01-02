"""`tools/panel_harness.py`: its flicker finder on made-up frames, and a run
against a real engine, with a real panel window: a script opens sections, presses
a chord the panel's key reader hears and pictures the window, and its report
says so. A script that raises fails the run. The window needs a display
(xvfb on CI); with none the run skips."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from support.wire import Engine

from hyperspace.media import remote as remote_pictures
from hyperspace.media.syphonclient import SyphonOut

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))

import panel_harness

SCRIPT = """
def script(d, panel, h):
    yield from h.section("system")
    yield from h.section("audio")
    yield from h.watch("chips", frames=20, over=["##pane.system"])
    before = panel.page
    yield from h.chord("cmd+[")
    yield from d.wait(10)
    h.note(back_from=before, back_to=panel.page)
    yield from h.shot("end")
"""

REAL_MOUSE = """
import glfw
from imgui_bundle import imgui

def script(d, panel, h):
    window = glfw.get_current_context()
    yield
    io = imgui.get_io()
    was = tuple(io.mouse_pos)
    # setting a callback hands back the one it replaces: what hears the real mouse, which
    # is called here as GLFW calls it
    for heard, said in ((glfw.set_cursor_pos_callback, (37.0, 41.0)), (glfw.set_mouse_button_callback, (0, glfw.PRESS, 0)),
                        (glfw.set_scroll_callback, (0.0, 3.0))):
        hears = heard(window, None)
        hears(window, *said)
        heard(window, hears)
    yield
    assert tuple(io.mouse_pos) == was and not io.mouse_down[0] and io.mouse_wheel == 0.0
"""


def _frames(values: list[int]) -> list[np.ndarray]:
    """A frame a value: a still picture whose top left square shows it."""
    out = []
    for v in values:
        f = np.full((32, 32, 3), 10, np.uint8)
        f[:8, :8] = v
        out.append(f)
    return out


def test_a_square_that_keeps_going_back_is_flickering_at_any_period():
    got = panel_harness.flickering(_frames(([200] * 7 + [40] * 3) * 4))
    assert got == {"blocks": 1, "box": [0, 0, 8, 8]}


@pytest.mark.parametrize("values", [
    [200] * 20,                               # still
    list(range(0, 250, 10)),                  # moving on
    [40] * 5 + [200] * 20,                    # arrived once
    [40] * 5 + [200] * 5 + [40] * 20,         # shown and put away once
])
def test_a_picture_that_holds_moves_on_or_changes_once_does_not_flicker(values):
    assert panel_harness.flickering(_frames(values))["blocks"] == 0


def test_a_chord_names_its_keys():
    assert panel_harness.key_code("k") == ord("K")
    with pytest.raises(ValueError, match="no key"):
        panel_harness.key_code("hyper")


@pytest.fixture()
def engine(tmp_path):
    eng = Engine(tmp_path / "home", entry={"owner": True}, meta=True)
    eng.api.shared = remote_pictures.engine_shared(SyphonOut if sys.platform == "darwin" else None)
    eng.start(hz=240)
    yield eng
    eng.close()


def _drive(engine: Engine, tmp_path: Path, script: str) -> tuple[subprocess.CompletedProcess, dict]:
    (tmp_path / "script.py").write_text(script)
    home, out = tmp_path / "machine", tmp_path / "out"
    home.mkdir()
    done = subprocess.run(
        [sys.executable, str(TOOLS / "panel_harness.py"), str(tmp_path / "script.py"),
         "--out", str(out), "--dir", str(engine.dir)],
        env={**os.environ, "HYPERSPACE_HOME": str(home)}, capture_output=True, text=True, timeout=200, check=False)
    report = out / "report.json"
    assert report.exists(), done.stderr[-3000:]
    return done, json.loads(report.read_text())


@pytest.mark.slow
@pytest.mark.timeout(240)
def test_a_script_opens_sections_and_presses_a_chord_in_a_real_panel(engine, tmp_path, gl_window_ok):
    done, report = _drive(engine, tmp_path, SCRIPT)
    assert done.returncode == 0, done.stderr[-3000:]
    assert report["error"] is None
    assert [n["section"] for n in report["notes"] if "section" in n] == ["system", "audio"]
    watched = next(n for n in report["notes"] if "watch" in n)
    assert watched["frames"] == 20 and watched["blocks"] == 0          # a chip holds still
    chord = next(n for n in report["notes"] if "back_from" in n)
    assert chord["back_to"] != chord["back_from"]            # ⌘[ reached the panel
    assert (tmp_path / "out" / "end.png").stat().st_size > 1000


@pytest.mark.slow
@pytest.mark.timeout(240)
def test_the_real_mouse_is_unheard_while_a_script_runs(engine, tmp_path, gl_window_ok):
    done, report = _drive(engine, tmp_path, REAL_MOUSE)
    assert done.returncode == 0 and report["error"] is None, done.stderr[-3000:]


@pytest.mark.slow
@pytest.mark.timeout(240)
def test_a_script_that_raises_fails_the_run_with_its_error(engine, tmp_path, gl_window_ok):
    done, report = _drive(engine, tmp_path, "def script(d, panel, h):\n    yield\n    raise KeyError('nope')\n")
    assert done.returncode == 1
    assert "nope" in report["error"]
