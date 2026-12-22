"""``hyperspace probe`` against a served engine: the frame times, the GPU cost per
node, the state, and the activity of a window, as JSON through the command line's own
functions; an engine that lacks the ``probe`` read is asked by ``status``."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from support.wire import Engine as Rig

from hyperspace import cli, probe
from hyperspace.frametimes import FrameTimes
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
