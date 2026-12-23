"""tools/hitchtrace.py: faulthandler's dumps read back as the main thread's
stacks, paired with the frames that ran long, grouped and summarised;
the A/B settings it applies before the app starts; and its load, which goes on
air and is said in the summary."""

from __future__ import annotations

import argparse
import faulthandler
import importlib.util
import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest
from support.wire import Engine as Rig

from hyperspace import daemon, library

ROOT = Path(__file__).resolve().parents[2]


def _tool():
    if "hitchtrace" in sys.modules:
        return sys.modules["hitchtrace"]
    spec = importlib.util.spec_from_file_location("hitchtrace", ROOT / "tools" / "hitchtrace.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["hitchtrace"] = mod
    spec.loader.exec_module(mod)
    return mod


ht = _tool()
PKG = "/x/hyperspace-python/hyperspace"
STACKS = f"""Timeout (0:00:00.025000)!
Thread 0x0000000000000002 [worker] (most recent call first):
  File "{PKG}/segment.py", line 9 in run

Thread 0x0000000000000001 [Hyperspace] (most recent call first):
  File "/venv/moderngl/__init__.py", line 368 in read
  File "{PKG}/fx.py", line 1790 in field_range_end
  File "{PKG}/render.py", line 800 in _field_of
  File "{PKG}/graph.py", line 4000 in run
  File "{PKG}/app.py", line 3190 in main
Timeout (0:00:00.025000)!
Thread 0x0000000000000001 [Hyperspace] (most recent call first):
  File "{PKG}/graph.py", line 4000 in run
  File "{PKG}/app.py", line 3190 in main
Timeout (0:00:00.025000)!
Thread 0x0000000000000002 [worker] (most recent call first):
  File "{PKG}/segment.py", line 9 in run

Thread 0x0000000000000001 [Hyperspace] (most recent call first):
  File "/venv/moderngl/__init__.py", line 368 in read
  File "{PKG}/fx.py", line 1790 in field_range_end
  File "{PKG}/render.py", line 800 in _field_of
  File "{PKG}/graph.py", line 4000 in run
  File "{PKG}/app.py", line 3190 in main
"""


def test_each_dump_is_the_main_threads_stack_innermost_first():
    got = ht.dumps(STACKS, main=1)
    assert len(got) == 3
    assert got[0][0][2] == "read" and got[0][1][2] == "field_range_end"
    assert got[1][0][2] == "run"
    assert ht.dumps(STACKS)[0] == got[0]          # no ident: the last thread listed


def test_a_stack_is_grouped_by_its_innermost_frame_and_the_packages_frames():
    s = ht.dumps(STACKS, main=1)[0]
    assert ht.group(s, depth=2) == "moderngl/__init__.py:read < hyperspace.fx:field_range_end < hyperspace.render:_field_of"
    assert ht.module_of(f"{PKG}/surface/wire/server.py") == "hyperspace.surface.wire.server"
    assert ht.module_of("/usr/lib/python3/threading.py") is None
    assert ht.module_of("/home/u/hyperspace/hyperspace-python/.venv/lib/python3.14/site-packages/glfw/__init__.py") is None
    assert ht.module_of("/home/u/hyperspace/hyperspace-python/tools/hitchtrace.py") is None
    assert ht.module_of("/venv/lib/python3.14/site-packages/hyperspace/fx.py") == "hyperspace.fx"


def test_the_summary_pairs_dumps_with_the_long_frames_in_order():
    frames = {"ms": 25.0, "main": 1, "frames_ms": [16.0, 60.0, 17.0, 30.0, 140.0],
              "gc": [[0, 0.2]],
              "guard": [[], [["readback", "hyperspace.fx:field_range_end", 40.0]], [], [],
                        [["readback", "hyperspace.fx:field_range_end", 120.0],
                         ["query", "hyperspace.render:PassTimer.end_frame", 0.5]]]}
    s = ht.summarise(frames, STACKS)
    assert s["long_frames"] == 3 and s["dumps"] == 3
    top = s["stacks"][0]
    assert top["dumps"] == 2 and top["stack"].endswith("hyperspace.app:main")
    assert top["frame_p50_ms"] == 60.0 and top["frame_max_ms"] == 140.0
    assert s["stacks"][1]["frame_max_ms"] == 30.0
    g = s["guard"]["readback hyperspace.fx:field_range_end"]
    assert g["calls"] == 2 and g["max_ms"] == 120.0 and g["in_long_frames"] == 2
    assert s["frames"]["over"]["100"] == 1 and s["gc"]["count"] == 1
    assert "field_range_end" in ht.as_text(s)


def test_a_setting_is_a_dotted_name_and_a_literal_and_is_applied_and_refused_when_absent():
    assert ht.setting("render.PassTimer.LAG=8") == ("render", "PassTimer.LAG", 8)
    with pytest.raises(argparse.ArgumentTypeError):
        ht.setting("LAG=8")
    with pytest.raises(argparse.ArgumentTypeError):
        ht.setting("render.X=not a literal")
    from hyperspace import render
    old = ht.apply_setting("render", "PassTimer.LAG", 8)
    try:
        assert render.PassTimer.LAG == 8
    finally:
        render.PassTimer.LAG = old
    with pytest.raises(SystemExit):
        ht.apply_setting("render", "PassTimer.NOT_THERE", 1)


def test_a_real_dump_of_a_frame_that_runs_long_is_read_back(tmp_path):
    """faulthandler's own dump of this thread, stuck past the threshold, is one
    stack whose innermost function is the one that held it."""
    out = tmp_path / "stacks.txt"

    def stuck():
        time.sleep(0.15)

    with open(out, "wb", buffering=0) as f:
        faulthandler.dump_traceback_later(0.03, file=f)
        stuck()
        faulthandler.cancel_dump_traceback_later()
    got = ht.dumps(out.read_text(), main=threading.get_ident())
    assert len(got) == 1 and got[0][0][2] == "stuck"


def test_summary_writes_its_files_from_a_runs_folder(tmp_path):
    (tmp_path / "frames.json").write_text(json.dumps({"ms": 25.0, "frames_ms": [10.0, 30.0]}))
    (tmp_path / "stacks.txt").write_text(STACKS.split("Timeout")[0] + "Timeout" + STACKS.split("Timeout")[1])
    assert ht.main(["summary", str(tmp_path)]) == 0
    s = json.loads((tmp_path / "summary.json").read_text())
    assert s["dumps"] == 1 and s["stacks"][0]["frame_max_ms"] == 30.0
    assert (tmp_path / "summary.txt").read_text().startswith("frames 2:")


@pytest.fixture()
def served(tmp_path, monkeypatch):
    """An engine in this process, as the traced app is, that `hyperspace` finds."""
    r = Rig(tmp_path / "home", entry={"owner": True}, meta=True)
    monkeypatch.setenv(daemon.ENV, str(r.dir))
    held = daemon.hold(r.dir)
    r.start()
    yield r
    held.release()
    r.close()


def test_the_load_puts_the_patch_on_the_deck_on_air(served):
    said: list[str] = []
    assert ht.load_when_up("kinetic/kinetic-tunnel", said) is True
    assert len(said) == 1 and said[0].endswith("on air")


def test_a_refused_load_fails_in_the_engines_words(served):
    said: list[str] = []
    assert ht.load_when_up("kinetic/no-such-patch", said) is False
    assert "exit 1: refused (nothing): no patch" in said[0]


def test_a_load_that_lands_off_air_fails(served):
    with served.held():
        served.meta.on_air_pointer.deck = served.meta.decks[1]
    said: list[str] = []
    assert ht.load_when_up("kinetic/kinetic-tunnel", said) is False
    assert "exit 0" in said[0] and said[0].endswith("off air")


def test_a_load_waits_for_this_engine_to_serve_and_says_when_it_never_does(tmp_path, monkeypatch):
    monkeypatch.setenv(daemon.ENV, str(tmp_path))
    monkeypatch.setattr(ht, "LOAD_WAIT_S", 0.0)
    held = daemon.hold(tmp_path)           # the lock is held, control not served yet
    said: list[str] = []
    try:
        assert ht.load_when_up("a/b", said) is False
    finally:
        held.release()
    assert said == ["load a/b: no engine answered in 0 s"]


def test_a_channels_source_and_status_are_read_and_an_unanswered_read_is_said(served, tmp_path, monkeypatch):
    folder = tmp_path / "home" / library.LOADABLE / "flow"
    folder.mkdir(parents=True)
    shutil.copy(ROOT / "loadable" / "flow" / "flow-obstacle.json", folder)
    assert ht.load_when_up("flow/flow-obstacle", []) is True
    said: list[str] = []
    got = ht.channel_statuses(said)
    assert said == [] and list(got) == ["a"]
    assert got["a"]["source"] == "camera:FaceTime HD Camera" and got["a"]["status"] != "ready"
    monkeypatch.setenv(daemon.ENV, str(tmp_path / "none"))
    assert ht.channel_statuses(said) == {} and said[0].startswith("channels not read: no engine runs")


def test_the_summary_says_the_loads_outcome_and_the_channels():
    lost = {"a": {"source": "camera:FaceTime HD Camera", "status": "lost"}}
    s = ht.summarise({"said": ["load a/b: exit 1: refused"], "loaded": False, "channels": {"end": lost}}, "")
    assert s["said"] == ["load a/b: exit 1: refused"] and s["loaded"] is False and s["channels"] == {"end": lost}
    text = ht.as_text(s)
    assert "LOAD FAILED" in text and "load a/b: exit 1: refused" in text
    assert "channel a at the end: camera:FaceTime HD Camera lost" in text


@pytest.mark.parametrize(("argv", "loaded", "code"), [
    (["--load", "a/b"], True, 0), (["--load", "a/b"], False, 1), (["--load", "a/b"], None, 1), ([], None, 0)])
def test_a_run_exits_1_unless_the_load_it_was_asked_for_is_on_air(tmp_path, monkeypatch, argv, loaded, code):
    from hyperspace import app
    monkeypatch.setattr(sys, "argv", list(sys.argv))
    monkeypatch.setattr(ht.Trace, "install", lambda self: setattr(self, "loaded", loaded))
    monkeypatch.setattr(app, "run", lambda: None)
    assert ht.main([*argv, "--out", str(tmp_path)]) == code
