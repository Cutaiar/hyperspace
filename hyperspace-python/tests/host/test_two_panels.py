"""Two real panel processes on one engine (`support/driven_panel.py`: the
panel main, its window, its pages drawn, its client over the wire), each
editing a param of its own under a label of its own and showing output 1's
picture. Both land their batches, each its own undo step under its own
label. SIGKILL one: the other keeps reading and landing, the engine's
frames go on with no gap past `GAP_S`, and the shared picture holds what it
should: the dead session's hold let go, the live one's kept. Each panel
opens a real GLFW window (xvfb on CI); with no display the test skips. The
same runs with two stand-in panels (`support/standin_panel.py`), which need
no display."""

from __future__ import annotations

import gc
import itertools
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from support.wire import Engine

from hyperspace.media import remote as remote_pictures
from hyperspace.media import shared as shared_pictures
from hyperspace.media.syphonclient import SyphonOut
from hyperspace.surface.clients import PANEL

DRIVEN = Path(__file__).resolve().parents[1] / "support" / "driven_panel.py"
STANDIN = Path(__file__).resolve().parents[1] / "support" / "standin_panel.py"
GAP_S = 0.25          # the longest wall-clock gap between two engine frames the kill may cause
WAIT_S = 60.0         # a panel process's start, hello and first landing on a loaded runner
PANELS = {"A": ("shape.1.bright", "from panel A"), "B": ("shape.1.speed", "from panel B")}


def _until(what, within: float = WAIT_S, every: float = 0.02):
    end = time.monotonic() + within
    while time.monotonic() < end:
        got = what()
        if got:
            return got
        time.sleep(every)
    raise AssertionError(f"not within {within} s")


def _writers(eng: Engine) -> dict[str, str]:
    """Each param a live panel session has landed a write of → that session's id."""
    with eng.held():
        api = eng.api
        out = {}
        for e in list(api.watched.log):
            cid = e.get("by")
            if e.get("kind") == "written" and cid in api.clients and api.clients[cid].role == PANEL:
                for pid in e.get("ids") or ():
                    out[pid] = cid
        return out


def _landed_by(eng: Engine, cid: str) -> int:
    with eng.held():
        return sum(1 for e in list(eng.api.watched.log) if e.get("kind") == "written" and e.get("by") == cid)


def _labels(eng: Engine) -> list[str]:
    with eng.held():
        stacks = [eng.r.undo, eng.r.meta_undo, *(getattr(d, "undo", None) for d in eng.meta.decks)]
        return [s.label for st in stacks if st is not None for s in st.stack]


def _onair_holds(eng: Engine) -> set[str]:
    with eng.held():
        return set(eng.api.shared.asked.get(shared_pictures.ONAIR, {}))


@pytest.fixture()
def engine(tmp_path):
    eng = Engine(tmp_path / "home", entry={"owner": True}, meta=True)
    eng.api.shared = remote_pictures.engine_shared(SyphonOut if sys.platform == "darwin" else None)
    # what earlier tests left in this process is set aside: a collection that
    # walks it stops the frames, and is no cost of the kill's
    gc.collect()
    gc.freeze()
    eng.start(hz=240)
    yield eng
    eng.close()
    gc.unfreeze()


def _real(eng: Engine, tmp: Path, name: str) -> subprocess.Popen:
    param, label = PANELS[name]
    home = tmp / f"machine-{name}"
    home.mkdir()
    return subprocess.Popen(
        [sys.executable, str(DRIVEN), "--dir", str(eng.dir), "--param", param, "--label", label,
         "--every", "5"],
        env={**os.environ, "HYPERSPACE_HOME": str(home)}, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True)


def _standin(eng: Engine, tmp: Path, name: str) -> subprocess.Popen:
    param, label = PANELS[name]
    return subprocess.Popen(
        [sys.executable, str(STANDIN), "--dir", str(eng.dir), "--param", param, "--label", label,
         "--picture", "--no-gesture"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


@pytest.mark.slow
@pytest.mark.timeout(4 * WAIT_S)
def test_two_panel_processes_edit_one_engine_and_one_killed_leaves_the_other_and_the_frames_whole(
        engine, tmp_path, gl_window_ok):
    _two_panels(engine, {name: _real(engine, tmp_path, name) for name in PANELS})


@pytest.mark.timeout(4 * WAIT_S)
def test_two_standin_panels_edit_one_engine_and_one_killed_leaves_the_other_whole(engine, tmp_path):
    _two_panels(engine, {name: _standin(engine, tmp_path, name) for name in PANELS})


def _two_panels(eng: Engine, procs: dict[str, subprocess.Popen]) -> None:
    try:
        writers = _until(lambda: (w := _writers(eng)) and all(PANELS[n][0] in w for n in PANELS) and w)
        a, b = writers[PANELS["A"][0]], writers[PANELS["B"][0]]
        assert a != b
        # each its own undo step under its own label
        def mine(labels: list[str], n: str) -> list[str]:
            return [x for x in labels if x.endswith(f": {PANELS[n][1]}")]   # "<client name>: <label>"

        labels = _until(lambda: (got := _labels(eng)) and all(mine(got, n) for n in PANELS) and got)
        assert not set(mine(labels, "A")) & set(mine(labels, "B"))
        # both show output 1: the engine holds it published for each
        _until(lambda: {a, b} <= _onair_holds(eng))

        with eng.held():
            k = len(eng.stamps)
        procs["A"].send_signal(signal.SIGKILL)
        procs["A"].wait(timeout=10)
        _until(lambda: a not in eng.api.clients)
        before = _landed_by(eng, b)
        _until(lambda: _landed_by(eng, b) >= before + 5)        # B goes on reading and landing
        eng.frames(60)
        holds = _onair_holds(eng)
        assert a not in holds and b in holds                    # the dead session's hold let go
        with eng.held():
            stamps = eng.stamps[k - 1:]
        gaps = [y - x for x, y in itertools.pairwise(stamps)]
        assert len(gaps) > 50 and max(gaps) < GAP_S, f"worst gap {max(gaps) * 1000:.1f} ms"
        assert not eng.errors
        assert procs["B"].poll() is None
        print(f"two panels: {len(gaps)} frames after the kill, worst gap {max(gaps) * 1000:.1f} ms, "
              f"B landed {_landed_by(eng, b) - before} after it")
    finally:
        for p in procs.values():
            if p.poll() is None:
                p.terminate()
        for p in procs.values():
            try:
                _, err = p.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
                _, err = p.communicate()
            assert "Traceback" not in (err or ""), err
