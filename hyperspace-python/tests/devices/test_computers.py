"""Sources on another computer: paired once by a code, known here as its own, let go of when
forgotten. Both computers are this one, with a home each, over the real network door."""

from __future__ import annotations

import json
import socket
import stat
import threading
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.wire import Engine

from devices._12 import until
from hyperspace import cli, computers, detected, kinect, machinestore, sourceprogram, sources
from hyperspace import devicecatalog as cat
from hyperspace.channelnative import BUTTON, DOWN, MESSAGE, VALUE, Card, Port, Standing
from hyperspace.soundin import Inputs
from hyperspace.surface import PANEL, PERFORMER, Batch, Command


def _free() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def two(tmp_path, monkeypatch):
    """An engine at ``stage`` and the home of ``studio``."""
    for port in ("PORT", "PAIR_PORT"):
        monkeypatch.setattr(computers, port, _free())
    stage, studio = tmp_path / "stage", tmp_path / "studio"
    stage.mkdir()
    studio.mkdir()
    monkeypatch.setattr(computers, "name", lambda: threading.current_thread().name)
    monkeypatch.setattr(threading.current_thread(), "name", "stage")
    hub = sources.Hub()
    e = Engine(tmp_path / "engine", patch=None, hub=hub)
    now = NS(t=0.0)
    here = computers.Computers(stage, clock=lambda: now.t, ports=(computers.PORT, computers.PAIR_PORT))
    made: list = []

    def frame() -> None:
        e.frame()
        here.follow(e.control.io)

    def pair(code: str, home=studio, name: str = "studio"):
        """Typed at the other computer while frames run here: its engine, or why not."""
        got: list = []

        def typed() -> None:
            try:
                got.append(computers.pair_with(home, "127.0.0.1", code))
            except RuntimeError as why:
                got.append(str(why))
        t = threading.Thread(target=typed, name=name)
        t.start()
        assert until(lambda: frame() or not t.is_alive(), 12)
        frame()
        return got[0]

    def source(name: str, home=studio):
        made.append(sourceprogram.afar(home).source(name))
        return made[-1]

    frame()
    yield NS(e=e, here=here, hub=hub, stage=stage, studio=studio, frame=frame, pair=pair, source=source, now=now,
             seen=lambda fn: until(lambda: frame() or fn(), 10))
    for s in made:
        s.close()
    e.close()


def test_a_computer_paired_by_the_code_plays_here_and_a_restart_remembers_it(two):
    assert two.here.at == "" and two.here.read()["paired"] == []
    assert two.here.pair() == ""
    code = two.here.code
    assert len(code) == 6 and two.here.read()["left"] == 300
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    assert "not the code" in two.pair(wrong)
    assert two.pair(f"{code[:3]} {code[3:]}").name == "stage"
    assert two.here.code == "" and [c.name for c in two.here.cards] == ["studio"] and two.here.at
    assert stat.S_IMODE((two.studio / computers.KEY_FILE).stat().st_mode) == 0o600
    assert computers.own_keys(two.studio).secret not in (two.studio / machinestore.FILE).read_text()

    desk = two.source("midi:Akai APC40")
    knob, pad = desk.port("cc:0:7", VALUE), desk.port("note:0:59", BUTTON)
    link = two.hub.link("midi:Akai APC40@studio", "studio")
    assert two.seen(lambda: link.open)
    desk.set(knob, 0.5)
    desk.down(pad)
    heard: list = []
    assert two.seen(lambda: heard.extend(link.take()) or any(h.what == DOWN for h in heard))
    assert [h.value for h in heard if h.port == "cc:0:7"][-1] == (0.5,)
    assert two.here.read()["paired"][0] | {"key": ""} == {"key": "", "name": "studio", "sources": ["Akai APC40"]}
    assert computers.Computers(two.stage).cards == two.here.cards


def test_a_picture_comes_whole_and_a_computer_forgotten_is_gone(two):
    two.here.pair()
    two.pair(two.here.code)
    k = two.source("kinect:0")
    port = k.picture_port("depth", (480, 640), np.uint16)
    link = two.hub.link("kinect:0@studio", "studio")
    assert two.seen(lambda: link.open and link.port("depth"))
    assert two.here.read()["paired"][0]["sources"] == ["Kinect"]
    others = [two.source(n) for n in ("pad:054c:0ce6/hid0a DualSense", "leap:0", "osc:in", "rekordbox:0", "feeds:syphon")]
    assert two.seen(lambda: sum(x.open for x in two.hub.links.values()) == 6), len(others)
    assert sorted(two.here.read()["paired"][0]["sources"]) == ["DualSense", "Kinect", "Ultraleap"]
    link.want("depth", 1000.0)
    room = (np.arange(480 * 640, dtype=np.uint16) % 900 + 1500).reshape(480, 640)
    assert two.seen(lambda: k.picture(port, room))
    got = link.picture("depth", 5.0)
    assert got is not None and (got[0] == room).all()

    key = two.here.cards[0].key
    assert two.here.forget("nobody") == "no such computer is paired"
    assert two.here.forget(key) == "" and two.here.at == ""
    assert two.seen(lambda: not link.open)
    assert computers.Computers(two.stage).cards == []


def test_a_code_is_good_for_a_while_and_for_few_guesses(two):
    two.here.pair()
    two.now.t = computers.CODE_S
    two.frame()
    assert two.here.code == "" and "in time" in two.here.error
    assert "nothing answers" in two.pair("000000")
    two.here.pair()
    wrong = f"{(int(two.here.code) + 1) % 10**6:06d}"
    for _ in range(5):
        two.pair(wrong)
    assert two.here.code == "" and "wrong codes" in two.here.error and two.here.cards == []


def test_two_computers_of_one_name_are_told_apart_and_one_paired_again_is_itself(two, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    for home in (two.studio, other, two.studio):
        assert two.here.pair() == ""                # a code again, straight after the last was used
        two.pair(two.here.code, home)
    assert sorted(c.name for c in two.here.cards) == ["studio", "studio-2"]


def test_the_panel_alone_pairs_and_forgets(two):
    api = two.e.api
    api.computers = two.here
    me, other = api.hello("p", role=PANEL), api.hello("x", role=PERFORMER)

    def send(c, **args):
        return api.land(Batch(c.id, (Command("computers", "", args),)), c)
    assert not send(other, do="pair").ok and not send(me, do="dance").ok
    assert send(me, do="pair").ok and two.here.code
    assert api.status(me)["computers"]["code"] == two.here.code
    assert send(me, do="stop").ok and two.here.code == ""
    assert send(me, do="forget", key="x").ok and two.here.error


# ---- what a unit there is, here ----

def _hub(*said: tuple[str, str]) -> sources.Hub:
    hub = sources.Hub()
    ports = (Port("state", MESSAGE), Port("channels", VALUE, 2))
    hub.take([(f"{n}{m}".encode(), Standing(n, True, ports, m)) for n, m in said], [], None)
    return hub


def test_a_unit_has_its_role_at_any_computer_and_a_second_one_its_own_seat():
    hub = _hub(("midi:Akai APC40", "studio"), ("midi:nanoKONTROL", "studio"), ("midi:Akai APC40", ""))
    d = detected.Detector()
    d.take(detected.midi_scan(hub, lambda: ["nanokontrol"])())
    assert {e["role"]: e["port"] for e in d.entries} == {
        "apc40": "Akai APC40", "apc40-2": "Akai APC40@studio", "nanokontrol": "nanoKONTROL@studio"}


def test_a_kinect_is_found_at_its_own_computer():
    hub = _hub(("kinect:0", "studio"), ("kinect:0", ""), ("kinect2:77", "studio"))
    d = detected.Detector()
    d.take(detected.kinect_scan(hub)())
    at = {e["role"]: e for e in d.entries}
    assert [at[r].get("at", "") for r in ("kinect-360", "kinect-360-2", "kinect-one")] == ["", "studio", "studio"]
    for role, name in (("kinect-360", "kinect:0"), ("kinect-360-2", "kinect:0@studio")):
        k = kinect.KinectDevice(role, at[role], NS(sources=hub))
        assert k._link(k.options_type.of(k.entry)).name == name


def test_a_sound_input_there_is_listed_after_ours_by_where_it_is():
    hub = _hub(("audio:Microphone", "studio"), ("audio:Microphone", ""))
    assert [d["name"] for d in Inputs(hub).listed()] == ["Microphone", "Microphone@studio"]
    got = Inputs(hub).find("microphone@studio")
    assert got is not None and cat.audio_role(got["name"]) == "microphone-studio"


# ---- the command line ----

def test_the_command_line_says_what_is_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HYPERSPACE_ENGINE", str(tmp_path / "engine"))
    assert cli.main(["sources", "run"]) == cli.REFUSED and "paired with no other" in capsys.readouterr().err
    monkeypatch.setattr(computers, "pair", lambda *a: Card("k" * 40, "stage"))
    assert cli.main(["sources", "pair", "stage.local", "123456"]) == cli.OK
    kept = json.loads((tmp_path / "home" / machinestore.FILE).read_text())["computers"]["engine"]
    assert kept == {"host": "stage.local", "key": "k" * 40, "name": "stage"}
    assert cli.main(["sources", "forget"]) == cli.OK
    assert computers.engine(tmp_path / "home") is None
