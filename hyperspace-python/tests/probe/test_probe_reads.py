"""``hyperspace probe`` against a served engine: the frame times, the GPU cost per
node, the state, and the activity of a window, as JSON through the command line's own
functions; an engine that lacks the ``probe`` read is asked by ``status``."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest
from support.wire import Engine as Rig

from hyperspace import cli, probe
from hyperspace.frametimes import FORCED_OF, PICTURES, FrameTimes, PanelFrames
from hyperspace.surface.wire import remote
from hyperspace.surface.wire import server as wire_server
from hyperspace.surface.wire.client import Engine


@pytest.fixture()
def served(tmp_path):
    r = Rig(tmp_path / "home", entry={"owner": True}, meta=True).start()
    ring = FrameTimes()
    for ms in [16.0] * 90 + [25.0] * 9 + [40.0]:
        ring.add(ms / 1000.0)
    r.api.frames = ring
    r.r.deck.renderer = SimpleNamespace(stats={
        "gpu_ms": {"scene": 34.0, "fx": 2.5, "out": 0.5}, "gpu_note": "", "gpu_owner": {"scene.aux": "scene"}})
    r.api.devices = r.devices
    yield r
    r.close()


def _owner(rig) -> dict:
    return json.loads((rig.dir / wire_server.OWNER).read_text())


@pytest.fixture()
def eng(served):
    with Engine(_owner(served), name="cli", role="panel", read=False) as e:
        yield e


def test_frames_are_the_ring_systems_card_reads(eng):
    got = probe.frames(eng, 10.0)
    assert got["count"] == 100 and got["current_ms"] == 40.0 and got["max_ms"] == 40.0
    assert got["p50_ms"] == 16.0 and got["p99_ms"] == 25.0
    assert got["over"] == {"16.7": 10, "20": 10, "33.4": 1}
    assert got["mean_ms"] == pytest.approx(17.05, abs=0.01) and got["loop_hz"] == pytest.approx(58.65, abs=0.01)


def test_a_shorter_window_takes_the_newest_frames(eng):
    got = probe.frames(eng, 0.1)
    assert 3 <= got["count"] <= 5 and got["current_ms"] == 40.0 and got["window_s"] >= 0.1


def test_passes_list_each_decks_nodes_dearest_first(eng):
    got = probe.passes(eng, 2)
    on = got["decks"][0]
    assert on["on_air"] and on["total_ms"] == 37.0 and on["timed"] == 3
    assert [n["name"] for n in on["nodes"]] == ["scene", "fx"]
    assert on["share"] == pytest.approx(2.22, abs=0.01) and got["owner"] == {"scene.aux": "scene"}


def test_state_says_what_the_owner_reads_by_eye(served, eng):
    with served.held():
        served.r.deck.undo.stack.extend([object(), object()])
        served.r.deck.undo.redos.append(object())
        served.r.deck.undo._say("undid Brightness 1.20x")
    got = probe.state(eng)
    assert [d["on_air"] for d in got["decks"]] == [True, False]
    assert got["decks"][0]["patch"] == "kinetic/kinetic-tunnel"
    assert got["undo"]["deck"] == {"undo": 2, "redo": 1} and got["undo"]["meta"] is not None
    assert got["footer"] == "undid Brightness 1.20x"
    assert any(d["role"] == "control" for d in got["devices"])
    assert got["people"] == [] and got["analyzers"] == [] and "missing" not in got


def test_desk_presses_carry_their_age(served, eng):
    from hyperspace import midi
    stamps = iter(["12:00:00", "12:00:03"])
    log = midi.DeskLog(wall=lambda: next(stamps))
    log.add("FADER 3", "set Brightness", "preset")
    log.add("PAD 1", "load", "global")
    served.r.deck.midi = SimpleNamespace(desk_log=log)
    got = probe.state(eng)
    assert [r["control"] for r in got["desk"]] == ["PAD 1", "FADER 3"]
    assert all(isinstance(r["age_s"], float) and r["age_s"] >= 0 for r in got["desk"])


def test_an_engine_without_the_probe_read_is_asked_by_status(served, tmp_path, monkeypatch):
    monkeypatch.setattr(wire_server, "READS", wire_server.READS - {"probe"})
    with Engine(_owner(served), name="cli", role="panel", read=False) as old:
        assert not probe.has_probe(old)
        assert probe.frames(old, 10.0)["count"] == 100
        assert probe.passes(old, 5)["decks"][0]["total_ms"] == 37.0
        st = probe.state(old)
    assert "undo depth" in st["missing"] and st["undo"] is None
    assert st["decks"][0]["patch"] == "kinetic/kinetic-tunnel"


def test_a_name_that_is_no_part_is_refused_in_words(eng):
    with pytest.raises(probe.ProbeError, match="probe reads frames, passes, state, stages, not 'nope'"):
        probe.asked(eng, [["probe", [], {"parts": ["nope"]}]])


# ---- the panels ----

@pytest.fixture()
def panel(served, monkeypatch):
    """A panel process's session, and its frames said as its host says them."""
    conn = remote.Connection.connect(served.dir, name="panel")
    yield remote.RemoteSurface(conn)
    conn.close()


OF = "" if FORCED_OF == "thread" else " of the process"


def _frames(*looks: float) -> PanelFrames:
    """A record of panel frames, each 16 ms and a picture looked up in so many s."""
    t = [0.0]
    rec = PanelFrames(lambda: t[0], cpu=lambda: 0.002, forced=lambda: 0, load=lambda: 3.0)

    def look(s: float) -> None:
        t[0] += s

    for s in looks:
        rec.frame()
        t[0] += 0.016
        rec.timed(PICTURES, look)(s)
    rec.frame()
    return rec


def _said(eng, panel, doc: dict) -> dict:
    """`doc` said by the panel, and its row once the engine has heard it."""
    panel.say_frames(doc)
    end = time.monotonic() + 10
    while time.monotonic() < end:
        rows = [r for r in probe.panels(eng)["panels"] if r["pid"] == doc["pid"]]
        if rows:
            return rows[0]
        time.sleep(0.01)
    raise AssertionError("the engine never heard the panel")


def test_a_frame_that_stalls_a_panel_is_said_with_the_part_that_took_it_while_the_engine_is_well(eng, panel):
    row = _said(eng, panel, {"pid": 7, **_frames(*[0.0] * 30, 1.0, *[0.0] * 10).report()})
    assert row["of"] == "panel" and row["panel"] == panel.me.id
    assert row["count"] == 41 and row["max_ms"] == 1016.0 and row["parts"]["pictures"]["max_ms"] == 1000.0
    assert row["said"] == [("froze: a frame of 1016 ms, 0 s ago, most of it in pictures "
                            f"(there, its thread's CPU 0 ms and 0 forced switches{OF}; load 3.0)")]
    got = probe.frames(eng, 10.0)
    assert got["of"] == "engine" and got["max_ms"] == 40.0          # the engine's own numbers, as ever
    assert got["panels"][0]["worst_hitch"] == {"ms": 1016.0, "ago_s": 0.2, "part": "pictures"}
    assert "parts" not in got["panels"][0]


def test_a_panel_that_stops_reporting_is_said_silent_and_its_last_numbers_are_kept_apart(
        served, eng, panel):
    _said(eng, panel, {"pid": 7, **_frames(*[0.0] * 30).report()})
    with served.held():
        for s in served.control.io.sessions.values():
            s.frames_at -= 12.0
    row = probe.panels(eng)["panels"][0]
    assert row["heard_s"] >= 12.0 and "nothing heard for 12 s" in row["said"][0]
    assert "mean_ms" not in row and row["last"]["mean_ms"] == 16.0
    assert "mean_ms" not in probe.frames(eng, 10.0)["panels"][0]


def test_a_panels_stalest_read_is_said_once_it_is_old(eng, panel):
    doc = {"pid": 7, **_frames(0.0, 0.0).report()}
    assert _said(eng, panel, {**doc, "stalest": {"read": "status", "age_s": 0.4}})["said"] == []
    row = _said(eng, panel, {**doc, "pid": 8, "stalest": {"read": "status", "age_s": 31.0}})
    assert row["said"] == ["stale: its read status has had no fresh answer for 31 s"]


def test_a_panel_that_never_said_its_frames_is_listed_and_the_command_lines_own_sessions_are_not(
        served, eng, panel):
    with Engine(_owner(served), name="cli", role="panel", read=False):
        rows = probe.panels(eng)["panels"]
    assert [(r["panel"], r["pid"], r["said"]) for r in rows] == [(panel.me.id, None, [probe.NEVER])]


def test_with_no_panel_process_the_probe_says_there_is_none(eng):
    got = probe.panels(eng)
    assert got["panels"] == [] and got["note"] == probe.NO_PANEL


def test_a_panel_drawn_by_the_engine_is_said_to_be_the_engines(served, eng):
    from hyperspace import panelwatch
    served.panels = served.api.panels = panelwatch.Watch(panelwatch.HERE)
    got = probe.panels(eng)
    assert got["note"] == probe.IN_ENGINE and got["process"] == panelwatch.HERE_WORDS


def test_an_engine_that_keeps_no_panels_frames_says_it_is_older_and_is_told_none(served, monkeypatch):
    monkeypatch.setattr(wire_server, "OPS", tuple(o for o in wire_server.OPS if o != "panel_frames"))
    with Engine(_owner(served), name="cli", role="panel", read=False) as old:
        assert probe.panels(old)["note"] == probe.OLDER
    conn = remote.Connection.connect(served.dir, name="panel")
    api = remote.RemoteSurface(conn)
    sent = conn.requests
    api.say_frames({"pid": 7})
    assert conn.requests == sent
    conn.close()


def test_a_panels_pid_is_the_only_ones_the_named_ones_or_refused_in_words(served, eng, panel):
    _said(eng, panel, {"pid": 7})
    assert probe.panel_pid(eng) == 7
    conn = remote.Connection.connect(served.dir, name="panel")
    _said(eng, remote.RemoteSurface(conn), {"pid": 8})
    assert probe.panel_pid(eng, conn.id) == 8
    with pytest.raises(probe.ProbeError, match="several panels run"):
        probe.panel_pid(eng)
    with pytest.raises(probe.ProbeError, match="no panel 'nope'"):
        probe.panel_pid(eng, "nope")
    conn.close()


def test_with_none_named_the_panel_the_engine_supervises_comes_before_the_only_one_heard(
        served, eng, panel):
    _said(eng, panel, {"pid": 7})                 # a panel standing alone, the only one that reported
    with served.held():
        served.api.panels = SimpleNamespace(read=lambda: {"mode": "process", "state": "running", "pid": 99})
    try:
        assert probe.panel_pid(eng) == 99
    finally:
        with served.held():
            served.api.panels = None
    assert probe.panel_pid(eng) == 7


def test_a_performer_may_not_read_the_probe(served):
    with Engine.connect(served.dir, name="telephone", read=False) as e:
        assert "probe" not in e.welcome.get("reads", [])
        with pytest.raises(probe.ProbeError):
            probe.asked(e, [["probe", [], {}]])


def test_activity_names_the_params_whose_base_moved(served, eng):
    def move(_s: float) -> None:
        with served.held():
            served.r.reg["shape.1.bright"].step(3)
    got = probe.activity(eng, 5.0, sleep=move)
    assert [m["id"] for m in got["params_moved"]] == ["shape.1.bright"]
    assert got["params_moved"][0]["to"] != got["params_moved"][0]["from"] and got["seconds"] == 5.0


@pytest.fixture()
def by_cli(served, monkeypatch):
    """`cli.connect` as the command line makes it: a fresh owner session a verb, closed by the verb."""
    monkeypatch.setattr(cli, "connect", lambda base=None: Engine(_owner(served), name="cli", role="panel",
                                                                 read=False))


def test_the_command_line_prints_json_and_exits_zero(by_cli, capsys):
    assert cli.main(["probe", "frames", "--seconds", "10"]) == cli.OK
    assert json.loads(capsys.readouterr().out)["count"] == 100
    assert cli.main(["probe", "passes", "--top", "1"]) == cli.OK
    assert [n["name"] for n in json.loads(capsys.readouterr().out)["decks"][0]["nodes"]] == ["scene"]


def test_sample_takes_the_panels_process_when_asked_and_says_whose_it_is(
        by_cli, eng, panel, monkeypatch, capsys):
    from hyperspace import probe_sample
    ran = []
    report = "Call graph:\n    10 Thread_1: Main Thread   DispatchQueue_<multiple>\n    + 10 poll  (in libc) + 1\n"
    monkeypatch.setattr(probe_sample, "run_sample", lambda pid, s, ms: ran.append(pid) or report)
    monkeypatch.setattr(probe_sample, "engine_pid", lambda base=None: 99)
    _said(eng, panel, {"pid": 7})
    assert cli.main(["probe", "sample", "--panel"]) == cli.OK
    doc = json.loads(capsys.readouterr().out)
    assert ran == [7] and doc["of"] == "panel" and doc["pid"] == 7 and "Main Thread" in doc["thread"]
    assert cli.main(["probe", "sample"]) == cli.OK
    assert ran == [7, 99] and json.loads(capsys.readouterr().out)["of"] == "engine"


def test_undo_and_redo_land_on_the_panels_stack(served, eng, by_cli, capsys):
    assert eng.set("shape.1.bright", norm=0.9).ok
    served.frames(40)
    assert cli.main(["undo"]) == cli.OK
    assert capsys.readouterr().out.strip() != ""
    assert cli.main(["redo"]) == cli.OK


def test_nothing_to_undo_exits_one_in_the_engines_words(by_cli, capsys):
    code = cli.main(["undo", "--stack", "meta"])
    assert code == cli.REFUSED and "nothing to undo" in capsys.readouterr().out


def test_no_engine_exits_three_with_the_words_on_stderr(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("HYPERSPACE_ENGINE", str(tmp_path / "none"))
    assert cli.main(["probe", "state"]) == cli.NO_ENGINE
    out = capsys.readouterr()
    assert out.out == "" and "no engine runs" in out.err


def test_stages_says_the_engines_frame_by_stage_or_that_it_keeps_none(eng):
    got = probe.stages(eng)
    assert "note" in got or {"frames", "stages", "pressure", "hitch_rows", "deferred"} <= set(got)
