"""The engine's watch on its panel process (`panelwatch.Watch`), over a stand-in
for the process and the clock: a crash is said and the panel started again after
a wait that grows, a panel that crashes too often is left down and says so, a
panel closed at its window stays closed, a restart starts any of them again, the
engine's quit closes the panel's pipe before any signal, a front request is sent
on, and the frame's share of it all is a look at an empty queue. Then the
command line's and the wire's ``panel``."""

from __future__ import annotations

import signal
import subprocess
import time
from types import SimpleNamespace as NS

import pytest

from hyperspace import cli, panelwatch, sourcewatch
from hyperspace.panelwatch import (
    CLOSED,
    EXITED,
    GIVEN_UP,
    RESTARTED,
    RUNNING,
    STARTED,
    STOPPED,
    WAITING,
    Watch,
)


class Pipe:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class Proc:
    """A process as `Popen` makes one: it ends when the test says, or when it is
    sent a signal it does not ignore, or (`goes_at_eof`) once its pipe closes."""

    def __init__(self, pid: int, goes_at_eof: bool = True):
        self.pid, self.goes_at_eof = pid, goes_at_eof
        self.stdin = Pipe()
        self.returncode: int | None = None

    def poll(self) -> int | None:
        if self.returncode is None and self.goes_at_eof and self.stdin.closed:
            self.returncode = 0
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        if self.poll() is None:
            raise subprocess.TimeoutExpired("panel", timeout or 0.0)
        assert self.returncode is not None
        return self.returncode


class Bench:
    """A watch over `Proc`s, its clock the test's, stepped by hand."""

    def __init__(self, goes_at_eof: bool = True, **kw):
        self.now = 100.0
        self.procs: list[Proc] = []
        self.spawned: list[dict] = []
        self.signals: list[tuple[int, int]] = []
        self.goes_at_eof = goes_at_eof
        self.w = Watch(panelwatch.PROCESS, ["panel", "--supervised"], env={}, spawn=self.spawn,
                       kill=self.kill, clock=lambda: self.now, stop_s=(0.0, 0.0, 0.0), **kw)

    def spawn(self, cmd, **kw):
        self.spawned.append({"cmd": cmd, **kw})
        p = Proc(1000 + len(self.procs), self.goes_at_eof)
        self.procs.append(p)
        return p

    def kill(self, pid, sig):
        self.signals.append((pid, sig))
        p = next(p for p in self.procs if p.pid == pid)
        if sig in (signal.SIGTERM, signal.SIGKILL) and p.returncode is None:
            p.returncode = -sig

    def states(self) -> list[str]:
        out = []
        while self.w.events:
            out.append(self.w.events.popleft()["state"])
        return out


def test_the_panel_is_started_in_a_session_of_its_own_with_its_pipe_and_its_number():
    r = Bench()
    r.w.start(thread=False)
    got = r.spawned[0]
    assert got["cmd"] == ["panel", "--supervised"] and got["stdin"] == subprocess.PIPE
    assert got["start_new_session"] is True and got["env"][panelwatch.ID_ENV] == "1"
    assert r.w.read()["state"] == RUNNING and r.w.read()["pid"] == 1000
    assert r.states() == [STARTED]


def test_the_command_runs_the_panels_entry_on_the_engines_folder_supervised():
    cmd = panelwatch.command_for("/x/control")
    assert cmd[1:] == ["-m", "hyperspace.panelmain", "--dir", "/x/control", "--supervised"]


def test_a_crash_is_said_and_the_panel_started_again_after_a_wait_that_grows():
    r = Bench(backoff=(0.5, 2.0))
    r.w.start(thread=False)
    r.procs[0].returncode = -signal.SIGKILL
    r.w.step()
    e = r.w.events[-1]
    assert e["state"] == EXITED and e["signal"] == "SIGKILL" and e["pid"] == 1000 and e["code"] is None
    assert r.w.read()["state"] == WAITING and r.w.read()["bad"]
    assert "crashed (SIGKILL)" in r.w.read()["line"]
    r.now += 0.4
    r.w.step()
    assert len(r.procs) == 1                          # not yet
    r.now += 0.2
    r.w.step()
    assert len(r.procs) == 2 and r.w.read()["state"] == RUNNING and r.w.read()["restarts"] == 1
    assert r.spawned[1]["env"][panelwatch.ID_ENV] == "2"
    r.procs[1].returncode = 1
    r.w.step()
    r.now += 1.0
    r.w.step()
    assert len(r.procs) == 2                          # the second crash lately waits 2 s
    r.now += 1.1
    r.w.step()
    assert len(r.procs) == 3
    assert r.states() == [STARTED, EXITED, RESTARTED, EXITED, RESTARTED]


def test_a_panel_that_crashes_too_often_is_left_down_and_says_so_until_restarted():
    r = Bench(backoff=(0.1,), cap=(3, 60.0))
    r.w.start(thread=False)
    for _ in range(3):
        r.procs[-1].returncode = 1
        r.w.step()
        r.now += 0.2
        r.w.step()
    assert len(r.procs) == 3 and r.w.read()["state"] == GIVEN_UP and r.w.read()["bad"]
    assert "crashed 3 times in 60 s" in r.w.read()["line"]
    assert "`hyperspace panel restart`" in r.w.read()["line"]
    r.now += 100.0
    r.w.step()
    assert len(r.procs) == 3                           # left down, however long
    assert r.states()[-1] == GIVEN_UP
    assert r.w.restart() is None
    r.w.step()
    assert len(r.procs) == 4 and r.w.read()["state"] == RUNNING and r.states() == [STARTED]


def test_crashes_spread_wider_than_the_window_never_reach_the_cap():
    r = Bench(backoff=(0.1,), cap=(2, 10.0))
    r.w.start(thread=False)
    for _ in range(4):
        r.procs[-1].returncode = 1
        r.w.step()
        r.now += 11.0
        r.w.step()
    assert r.w.read()["state"] == RUNNING and len(r.procs) == 5


def test_a_panel_closed_at_its_window_is_not_started_again_and_the_engine_runs_on():
    r = Bench()
    r.w.start(thread=False)
    r.procs[0].returncode = 0
    r.w.step()
    r.now += 60.0
    r.w.step()
    assert len(r.procs) == 1 and r.w.read()["state"] == CLOSED and not r.w.read()["bad"]
    assert r.states() == [STARTED, CLOSED]
    r.w.restart()
    r.w.step()
    assert len(r.procs) == 2 and r.states() == [STARTED]


def test_a_restart_of_a_running_panel_asks_it_to_go_then_starts_another():
    r = Bench()
    r.w.start(thread=False)
    r.w.restart()
    r.w.step()
    assert r.procs[0].stdin.closed and r.procs[0].returncode == 0 and r.signals == []
    assert len(r.procs) == 2 and r.states() == [STARTED, STARTED]   # no crash said


def test_the_quit_closes_the_pipe_first_and_signals_only_a_panel_that_stays():
    r = Bench()
    r.w.start(thread=False)
    r.w.close()
    assert r.procs[0].stdin.closed and r.signals == [] and r.w.read()["state"] == STOPPED
    r = Bench(goes_at_eof=False)
    r.w.start(thread=False)
    r.w.close()
    assert r.signals == [(1000, signal.SIGTERM)] and r.procs[0].returncode == -signal.SIGTERM
    assert r.states() == [STARTED, STOPPED]


def test_a_panel_that_will_not_start_is_a_crash_said_in_its_words():
    def spawn(cmd, **kw):
        raise FileNotFoundError(2, "No such file", cmd[0])

    w = Watch(panelwatch.PROCESS, ["nowhere"], spawn=spawn, clock=lambda: 0.0)
    w.start(thread=False)
    got = w.read()
    assert got["state"] == WAITING and "it would not start" in got["line"]


def test_a_front_request_is_sent_on_to_a_running_panel_alone():
    r = Bench()
    assert not r.w.front()
    r.w.start(thread=False)
    assert r.w.front()
    r.w.step()
    assert r.signals == [(1000, panelwatch.FRONT_SIGNAL)]
    assert not Watch(panelwatch.NONE).front()


def test_where_no_process_is_watched_nothing_starts_and_a_restart_says_why():
    w = Watch(panelwatch.NONE, spawn=lambda *a, **k: pytest.fail("started"))
    w.start()
    assert w.restart() == panelwatch.NO_PANEL_WORDS and w.thread is None
    got = w.read()
    assert got["mode"] == got["state"] == panelwatch.NONE and not got["bad"]
    w.close()


def test_the_frame_moves_what_the_thread_saw_onto_the_event_feed_and_the_log():
    r = Bench()
    r.w.start(thread=False)
    heard, logged = [], []
    r.w.tick(NS(watched=NS(say=heard.append)), log=logged.append)
    assert [e["kind"] for e in heard] == ["panel"] and heard[0]["state"] == STARTED
    assert logged == ["panel: started, pid 1000"] and not r.w.events


def test_an_idle_tick_costs_the_frame_next_to_nothing():
    """The frame's share when nothing happened: a look at an empty queue."""
    w = Watch(panelwatch.PROCESS, ["x"])
    n = 20_000
    t0 = time.perf_counter()
    for _ in range(n):
        w.tick(None)
    each_us = (time.perf_counter() - t0) / n * 1e6
    assert each_us < 20.0, each_us


def test_the_thread_starts_the_panel_again_on_its_own(tmp_path):
    """The real thread over real processes: one that exits 3 is started again."""
    import sys
    w = Watch(panelwatch.PROCESS, [sys.executable, "-c", "import sys; sys.exit(3)"],
              backoff=(0.05,), cap=(3, 60.0))
    try:
        w.start()
        end = time.monotonic() + 30.0
        while w.read()["state"] != GIVEN_UP and time.monotonic() < end:
            time.sleep(0.02)
        got = w.read()
        assert got["state"] == GIVEN_UP and got["starts"] == 3 and "exit 3" in got["line"]
    finally:
        w.close()
    assert not w.thread.is_alive()


# ---- the command line ----


class FakeEngine:
    """What the command line asks of a session about its panel."""

    def __init__(self, answers):
        self.answers, self.asked = list(answers), []

    def ask(self, msg, timeout=None):
        self.asked.append(msg)
        got = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(got, BaseException):
            raise got
        return {"op": "panel", "panel": got}


def test_panel_restart_asks_then_waits_until_its_own_restart_is_carried_out(capsys, monkeypatch):
    monkeypatch.setattr(cli, "PANEL_LOOK_S", 0.0)
    eng = FakeEngine([{"state": "given_up", "asked": 2, "answered": 1, "line": "old"},
                      {"state": "given_up", "asked": 2, "answered": 1, "line": "old"},
                      {"state": "running", "asked": 2, "answered": 2, "line": "its own process, pid 7"}])
    assert cli.panel_restart(eng) == cli.OK
    assert eng.asked[0] == {"op": "panel", "do": "restart"}
    assert capsys.readouterr().out.strip() == "panel: its own process, pid 7"


def test_panel_restart_refused_or_gone_again_is_said_and_exits_1(capsys, monkeypatch):
    monkeypatch.setattr(cli, "PANEL_LOOK_S", 0.0)
    no = cli.wire().EngineError("refused", panelwatch.NO_PANEL_WORDS)
    assert cli.panel_restart(FakeEngine([no])) == cli.REFUSED
    assert panelwatch.NO_PANEL_WORDS in capsys.readouterr().err
    eng = FakeEngine([{"state": "running", "asked": 1, "answered": 0, "line": ""},
                      {"state": "waiting", "asked": 1, "answered": 1, "line": "crashed (exit 1)"}])
    assert cli.panel_restart(eng) == cli.REFUSED
    assert "did not start again: crashed (exit 1)" in capsys.readouterr().err


def test_a_restart_is_counted_when_asked_and_when_carried_out():
    r = Bench()
    r.w.start(thread=False)
    assert r.w.restart() is None
    got = r.w.read()
    assert (got["asked"], got["answered"]) == (1, 0)
    r.w.step()
    got = r.w.read()
    assert (got["asked"], got["answered"]) == (1, 1) and got["state"] == RUNNING
    w = Watch(panelwatch.PROCESS, ["x"], spawn=Bench().spawn)
    try:
        w.restart()                                   # never started: the restart starts it
        assert (w.read()["asked"], w.read()["answered"]) == (1, 1) and w.read()["state"] == RUNNING
    finally:
        w.stop_s = (0.0, 0.0, 0.0)
        w.close()


def test_a_look_that_raises_is_said_and_the_watch_goes_on_looking(monkeypatch):
    r = Bench()
    r.w.start(thread=False)
    calls = []

    def step():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("a typo saved")
        return len(calls) > 2

    monkeypatch.setattr(r.w, "step", step)
    monkeypatch.setattr(panelwatch, "LOOK_S", 0.0)
    seen = []
    real = r.w.wake.wait
    r.w.wake.wait = lambda t: seen.append(r.w.read()) or real(0)
    r.w._run()
    assert len(calls) == 3
    assert seen[0]["bad"] and "the watch on the panel failed: RuntimeError: a typo saved" in seen[0]["line"]
    assert not seen[1]["bad"]


def test_the_status_line_is_the_engines_words_or_why_none():
    assert cli.panel_line(FakeEngine([{"line": "its own process, pid 7"}])) == "its own process, pid 7"
    no = cli.wire().EngineError("bad-command", "no op 'panel'")
    assert cli.panel_line(FakeEngine([no])) == "no op 'panel'"


def test_the_engine_and_the_app_take_the_panels_place_alike():
    p = cli.parser()
    assert p.parse_args(["engine", "start", "--no-panel"]).panel == panelwatch.NONE
    assert p.parse_args(["engine", "start", "--panel", "process"]).panel == panelwatch.PROCESS
    assert p.parse_args(["engine", "start"]).panel is None
    with pytest.raises(SystemExit):
        p.parse_args(["engine", "start", "--no-panel", "--panel", "here"])
    from hyperspace import app

    assert app._args(["--no-panel"]).panel == panelwatch.NONE
    plain = app._args([])
    assert plain.panel == panelwatch.DEFAULT_MODE == panelwatch.PROCESS
    assert plain.engine                                   # its panel finds the engine's folder
    assert app._args(["--panel", "process"]).engine
    with pytest.raises(SystemExit):
        app._args(["--panel", "here"])                    # the engine draws no panel
    assert app._args(["--no-panel"]).engine is False
    windowless = app._args(["--engine", "--no-window"])
    assert windowless.panel == panelwatch.NONE            # no window shown: no panel started either
    assert app._args(["--engine", "--no-window", "--panel", "process"]).panel == panelwatch.PROCESS
    with pytest.raises(SystemExit):
        app._args(["--no-window"])                        # the engine's alone


def test_hyperspace_panel_restarts_a_supervised_panel_else_runs_one_here(monkeypatch):
    did = []
    eng = FakeEngine([])
    monkeypatch.setattr(cli, "connect", lambda base: eng)
    monkeypatch.setattr(cli, "panel_restart", lambda e: did.append("restart") or cli.OK)
    from hyperspace import panelmain

    monkeypatch.setattr(panelmain, "main", lambda rest: did.append(("here", rest)) or 0)
    assert cli.main(["panel", "restart"]) == cli.OK
    monkeypatch.setattr(cli, "supervises", lambda e: True)
    assert cli.main(["panel"]) == cli.OK                  # the engine's own, started again
    monkeypatch.setattr(cli, "supervises", lambda e: False)
    assert cli.main(["panel"]) == 0                       # none supervised: one here
    assert cli.main(["panel", "--frames", "3"]) == 0      # flags: always one here
    assert did == ["restart", "restart", ("here", []), ("here", ["--frames", "3"])]
    assert cli.main(["panel", "restart", "now"]) == cli.USAGE


def test_engine_start_hands_the_panels_place_to_the_engine(monkeypatch, tmp_path):
    started = []

    class Popen:
        pid = 4242

        def __init__(self, cmd, **kw):
            started.append(cmd)

        def poll(self):
            return 9

    monkeypatch.setattr(cli.subprocess, "Popen", Popen)
    monkeypatch.setattr(cli.daemon, "holder", lambda base: None)
    cli.start(tmp_path, no_window=True, wait=1.0, panel=panelwatch.NONE)
    assert started[0][-3:] == ["--no-window", "--panel", "none"]


def test_a_stop_of_the_panel_and_of_every_source_fits_inside_the_engines_hard_deadline_on_its_quit():
    from hyperspace import app

    # (every program is told to go at once)
    assert panelwatch.BYE_S + panelwatch.TERM_S < app.QUIT_HARD_S
    assert all(sum(p.stop_s) < app.QUIT_HARD_S for p in (*sourcewatch.PROGRAMS, sourcewatch.LIGHTS))


def test_a_laptop_engine_starts_its_panel_with_laptop_and_the_panel_leaves_the_kept_place(tmp_path):
    from hyperspace import panelmain, placement

    assert panelwatch.command_for("/x/control", laptop=True)[-1] == "--laptop"
    assert "--laptop" not in panelwatch.command_for("/x/control")
    scr = [placement.Screen("Built-in", 0, 0, 1728, 1117, (0, 38, 1728, 1079))]
    kept = (900, 300, 700, 600)
    placement.save(tmp_path, kept, [], scr)
    assert panelmain.placed(tmp_path, scr)[0] == kept                    # a show's launch uses it
    laptop, _ = panelmain.placed(tmp_path, scr, laptop=True)
    assert laptop != kept                                                # a laptop run does not
    assert panelmain._args(["--laptop"]).laptop and not panelmain._args([]).laptop


class _Reloader:
    """A hot reloader's face (`hotreload.HotReloader`): what `poll` swaps or fails with."""

    def __init__(self):
        self.error, self.status, self.next = "", "", None

    def poll(self):
        swapped, self.next = self.next, None
        if swapped == "fail":
            self.error = "hyperspace/ui.py:3: invalid syntax"
            return False
        if swapped == "swap":
            self.error, self.status = "", "reloaded ui"
            return True
        return False


def test_a_panel_process_takes_in_a_saved_panel_module_and_says_a_save_that_does_not_take(tmp_path):
    from types import SimpleNamespace as NS

    from hyperspace import panelmain

    host = panelmain.PanelHost(tmp_path)
    assert host.targets() == []                                         # nothing built yet
    client = NS(targets=lambda: [("client", "ui_client", "PanelClient")])
    host.panel = NS(hot_error="", client=client)
    host.panel.__dict__["client"] = client
    assert host.targets() == [(host.panel, "ui", "Panel"), ("client", "ui_client", "PanelClient")]
    r = _Reloader()
    r.next = "fail"
    host.reload(r)
    assert host.panel.hot_error == r.error                              # on the banner
    r.next = "swap"
    host.reload(r)
    assert host.panel.hot_error == ""                                   # a good save clears it
    host.panel.hot_error = "panel.draw: KeyError: 'x'"
    r.next = "swap"
    host.reload(r)
    assert host.panel.hot_error == "panel.draw: KeyError: 'x'"          # a page's own error stays


def test_a_panel_process_re_classes_its_session_and_its_side_of_the_wire(tmp_path):
    """The session's `Client` is told from a read's arguments by its class, so it
    is swapped with the wire's classes."""
    from types import SimpleNamespace as NS

    from hyperspace import panelmain
    from hyperspace.surface.clients import Client

    host = panelmain.PanelHost(tmp_path)
    me, conn, api, device = Client("panel", "panel"), NS(), NS(), NS()
    host.conn, host.api = conn, api
    client = NS(targets=list, me=me, device=device)
    host.panel = NS(hot_error="")
    host.panel.__dict__["client"] = client
    got = host.targets()
    assert (me, "surface.clients", "Client") in got
    for held in (conn, api, device):
        assert (held, "surface.wire.remote", "SimpleNamespace") in got


def test_a_panel_process_re_classes_its_key_reader_rows_and_layout_and_builds_the_panel_as_reloaded(
        tmp_path, monkeypatch):
    from types import SimpleNamespace as NS

    from hyperspace import navtable, panelmain, ui, ui_client, ui_keys

    host = panelmain.PanelHost(tmp_path)
    host.reader = ui_keys.Reader(None, get_key=lambda w, k: 0)
    layout = ui_client.Layout()
    held = NS(layout=layout)
    assert ui_client.PanelClient.targets(held) == [(held, "ui_client", "PanelClient"),
                                                   (layout, "ui_client", "Layout")]
    client = NS(targets=lambda: [("client", "ui_client", "PanelClient"), (layout, "ui_client", "Layout")])
    nav = navtable.Table.load(None)
    host.panel = NS(hot_error="")
    host.panel.__dict__.update(client=client, nav=nav)
    got = host.targets()
    assert (host.reader, "ui_keys", "Reader") in got and (layout, "ui_client", "Layout") in got
    assert (nav, "navtable", "Table") in got and all((r, "navtable", "Row") in got for r in nav.rows)

    class Reloaded(ui.Panel):           # `ui` as a reload before the first connection leaves it
        pass
    monkeypatch.setattr(ui, "Panel", Reloaded)
    built = []
    monkeypatch.setattr(Reloaded, "__init__", lambda self, *a, **k: built.append(type(self)))
    monkeypatch.setattr(panelmain.remote.Connection, "connect", classmethod(lambda cls, *a, **k: NS(
        id="panel", role="panel", welcome={}, reads=frozenset())))
    monkeypatch.setattr(panelmain.remote, "RemoteSurface", lambda conn, pics: NS(say_frames=lambda doc: None))
    monkeypatch.setattr(panelmain.remote, "RemoteDevice", lambda conn: NS())
    monkeypatch.setattr(panelmain.ui_client, "PanelClient", lambda *a, **k: NS())
    fresh = panelmain.PanelHost(tmp_path)
    monkeypatch.setattr(fresh.times, "wrap", lambda *a, **k: None)
    monkeypatch.setattr(fresh.times, "timed", lambda stage, fn: fn)
    assert fresh.connect() and built == [Reloaded]
