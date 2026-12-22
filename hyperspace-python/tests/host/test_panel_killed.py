"""A panel process killed while the engine runs: a headless engine runs its
frames, its control server on with an owner's token; the panel's watch starts a
stand-in panel (`support/standin_panel.py`) that says hello over the wire in the
``panel`` role, holds a gesture open and sends a batch every few milliseconds.
SIGKILL it: the frames go on with no gap past `GAP_S`, its session ends with
nothing of it left held (its gesture's step closed, no batch of its waiting, no
claim), the watch says the crash and starts it again, and the new panel says
hello and lands its batches. What its window held down goes with its session
(`ClientsDevice.panel_keys`). At the engine's quit the panel goes on its pipe."""

from __future__ import annotations

import itertools
import json
import os
import signal
import sys
import time
from pathlib import Path

import pytest
from support.wire import Engine

from hyperspace import panelwatch
from hyperspace.surface.clients import PANEL

STANDIN = Path(__file__).resolve().parents[1] / "support" / "standin_panel.py"
HELD = 66             # the key the stand-in holds down (`standin_panel.HELD`)
GAP_S = 0.25          # the longest wall-clock gap between two frames the kill may cause
WAIT_S = 30.0         # a panel's start and hello on a loaded runner


def _until(what, within: float = WAIT_S, every: float = 0.01):
    end = time.monotonic() + within
    while time.monotonic() < end:
        got = what()
        if got:
            return got
        time.sleep(every)
    raise AssertionError(f"not within {within} s")


def _panel_landed(eng: Engine, besides: set[str]) -> str | None:
    """The id of a panel session, not one of `besides`, whose batch has landed."""
    with eng.held():
        api = eng.api
        for e in list(api.watched.log):
            cid = e.get("by")
            if (e.get("kind") == "written" and cid not in besides and cid in api.clients
                    and api.clients[cid].role == PANEL):
                return cid
    return None


def _keys_of(eng: Engine) -> dict[str, frozenset[int]]:
    """What each live panel session holds down, by its id (`ClientsDevice.panel_keys`)."""
    with eng.held():
        live = eng.clients.panel_keys()
        return {cid: k.down for cid, k in eng.clients.__dict__.get("held_keys", {}).items()
                if any(k is x for x in live)}


@pytest.fixture()
def running(tmp_path):
    eng = Engine(tmp_path / "home", entry={"owner": True}).start(hz=500)
    watch = panelwatch.Watch(panelwatch.PROCESS,
                             [sys.executable, str(STANDIN), "--dir", str(eng.dir), "--supervised"],
                             backoff=(0.2,))
    eng.panels = eng.api.panels = watch
    try:
        yield eng, watch
    finally:
        watch.close()
        eng.close()


@pytest.mark.timeout(3 * WAIT_S)
def test_a_panel_killed_mid_stream_leaves_the_frames_and_the_engine_whole_and_comes_back(running):
    eng, watch = running
    watch.start()
    first = _until(lambda: _panel_landed(eng, set()))
    with eng.held():
        assert (first, "drag") in eng.api.__dict__.get("gestures", {})      # its gesture is open
        sessions = {s.client.id: s.ident for s in eng.control.io.sessions.values()}
    _until(lambda: _keys_of(eng).get(first))
    assert first in sessions
    pid = watch.read()["pid"]
    with eng.held():
        k = len(eng.stamps)
    os.kill(pid, signal.SIGKILL)

    # the watch says the crash and starts another, which says hello and lands
    second = _until(lambda: _panel_landed(eng, {first}))
    got = watch.read()
    assert got["state"] == panelwatch.RUNNING and got["pid"] != pid and got["restarts"] == 1
    # its session ended with nothing of it held
    _until(lambda: first not in eng.api.clients)
    with eng.held():
        api = eng.api
        assert not [key for key in api.__dict__.get("gestures", {}) if key[0] == first]
        assert not [w for w in eng.clients.waiting if w[0].id == first]
        assert sessions[first] not in eng.control.io.sessions
        assert (second, "drag") in api.__dict__.get("gestures", {})
    _until(lambda: _keys_of(eng).get(second))
    held = _keys_of(eng)
    assert first not in held and held[second] == frozenset({HELD})     # the dead panel's B let go
    with eng.held():
        states = [e["state"] for e in api.watched.log if e.get("kind") == "panel"]
        killed = next(e for e in api.watched.log if e.get("kind") == "panel" and e["state"] == "exited")
        stamps = eng.stamps[k - 1:]
    assert states == ["started", "exited", "restarted"], states
    assert killed["pid"] == pid and killed["signal"] == "SIGKILL"
    # and the frames never stopped
    gaps = [b - a for a, b in itertools.pairwise(stamps)]
    assert len(gaps) > 50 and max(gaps) < GAP_S, f"worst gap {max(gaps) * 1000:.1f} ms"
    assert not eng.errors

    # the quit: the panel goes on its pipe, no signal needed
    proc = watch.proc
    watch.close()
    assert proc.returncode == 0 and watch.read()["state"] == panelwatch.STOPPED


@pytest.mark.timeout(3 * WAIT_S)
def test_a_panel_closed_at_its_window_stays_closed_and_the_engine_runs_on(tmp_path):
    eng = Engine(tmp_path / "home", entry={"owner": True}).start(hz=500)
    watch = panelwatch.Watch(panelwatch.PROCESS,
                             [sys.executable, str(STANDIN), "--dir", str(eng.dir), "--supervised",
                              "--close-after", "0.3"], backoff=(0.05,))
    eng.panels = eng.api.panels = watch
    try:
        watch.start()
        _until(lambda: watch.read()["state"] == panelwatch.CLOSED)
        n = eng.frames(20, lambda r: len(eng.stamps))
        time.sleep(0.5)
        assert watch.read()["starts"] == 1 and len(eng.stamps) > n
        with eng.held():
            said = [e["state"] for e in eng.api.watched.log if e.get("kind") == "panel"]
        assert said == ["started", "closed"]
    finally:
        watch.close()
        eng.close()


def test_the_wire_says_how_the_panel_is_and_restarts_it_for_a_panel_alone(running):
    from hyperspace.surface.wire.client import Engine as Client
    from hyperspace.surface.wire.client import EngineError

    eng, watch = running
    owner = json.loads((eng.dir / "owner.json").read_text())
    with Client(owner, name="cli", role="panel", read=False) as c:
        got = c.ask({"op": "panel"})["panel"]
        assert got["mode"] == "process" and got["state"] == "off"
        with pytest.raises(EngineError) as e:
            c.ask({"op": "panel", "do": "stop"})
        assert e.value.code == "bad-command"
        assert c.ask({"op": "panel", "do": "restart"})["panel"]["mode"] == "process"
        _until(lambda: watch.read()["state"] == panelwatch.RUNNING)
    with Client.connect(eng.dir, name="telephone") as t:
        assert "panel" not in t.welcome["ops"]
        with pytest.raises(EngineError) as e:
            t.ask({"op": "panel"})
        assert e.value.code == "role"
    eng.api.panels = None
    with Client(owner, name="cli", role="panel", read=False) as c, pytest.raises(EngineError) as e:
        c.ask({"op": "panel"})
    assert "supervises no panel" in e.value.words
