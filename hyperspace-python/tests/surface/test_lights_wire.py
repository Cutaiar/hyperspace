"""The lights program against a running engine, over the real sockets on both
sides: a param set in the engine comes out as a universe, and a universe that
comes in is a lane the engine's routes can read."""

from __future__ import annotations

import socket
import threading
import time
from types import SimpleNamespace

import pytest
from support.wire import Engine as Rig

from hyperspace import sourcewatch
from hyperspace.lights import params as light_params
from hyperspace.lights import rig as lights_rig
from hyperspace.lights import sacn, source, spec
from hyperspace.surface.wire.client import Engine


def _port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture()
def engine(tmp_path):
    r = Rig(tmp_path / "home").start(hz=200.0)
    with r.held() as held:
        light_params.register(held.reg)
        light_params.register_room(held.reg)
    yield r
    r.close()


@pytest.fixture()
def lights(engine, tmp_path):
    """The program's loop on a thread, its rig in `tmp_path`."""
    home = tmp_path / "machine"
    home.mkdir()
    stop = threading.Event()
    client = Engine.connect(engine.dir, name="lights", read=False)
    held = source.Rig(home, lambda name: Engine.connect(engine.dir, name="dmx", instance=name, read=False))
    thread = threading.Thread(target=source.run, args=(client, held, stop), daemon=True)
    thread.start()
    yield SimpleNamespace(home=home, rig=held)
    stop.set()
    thread.join(timeout=5)
    held.close()
    client.close()


def _until(want, wait: float = 5.0):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        got = want()
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError("it never happened")


def test_a_group_set_in_the_engine_comes_out_as_sacn(engine, lights, monkeypatch):
    monkeypatch.setattr(sacn, "PORT", _port())
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", sacn.PORT))
    rx.settimeout(0.2)
    lights_rig.write(lights.home, {"front": {"host": "127.0.0.1", "fixtures": [
        {"layout": "drgb", "address": 1, "group": 2}]}})
    with engine.held() as r:
        r.reg["light.2.colour"].set(1)          # its own colour
        r.reg["light.2.hue"].set(2.0 / 3.0)     # blue
        r.reg["light.2.dimmer"].set(0.5)

    def blue():
        try:
            got = sacn.parse(rx.recv(2048))
        except TimeoutError:
            return None
        return got if got and list(got[2][:4]) == [128, 0, 0, 255] else None

    try:
        assert _until(blue)[0] == 1
        assert "sACN universe 1" in _until(lambda: lights_rig.status(lights.home).get("front"))
    finally:
        rx.close()


def test_a_universe_coming_in_is_a_lane_named_for_its_link(engine, lights, monkeypatch):
    monkeypatch.setattr(sacn, "PORT", _port())
    lights_rig.write(lights.home, {"desk": {"direction": "in", "channels": 4}})
    _until(lambda: lights.rig.links.get("desk") and lights.rig.links["desk"].io)
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def lane():
        tx.sendto(sacn.packet(1, bytes((0, 255, 51)), 1, b"c" * 16), ("127.0.0.1", sacn.PORT))
        with engine.held():
            got = engine.control.io.lanes
            i = got.names.get("dmx-desk.2")
            return None if i is None else got.values[i]

    try:
        assert _until(lane) == 1.0
    finally:
        tx.close()


def test_the_lights_show_the_deck_on_air_through_a_crossfade(tmp_path):
    r = Rig(tmp_path / "home", meta=True).start(hz=200.0)
    try:
        with r.held():
            for deck, dimmer in zip(r.meta.decks, (0.25, 0.75), strict=True):
                light_params.register(deck.reg)
                deck.reg["light.1.dimmer"].set(dimmer)
        client = Engine.connect(r.dir, name="lights", read=False)
        try:
            client.subscribe(["light.1.dimmer"])

            def shows(level):
                client.poll(0.02)
                return client.feed.get("light.1.dimmer", {}).get("eff") == level

            _until(lambda: shows(0.25))
            with r.held():
                r.meta.on_air_pointer.deck = r.meta.decks[1]
            _until(lambda: shows(0.75))
        finally:
            client.close()
    finally:
        r.close()


def test_the_program_runs_only_while_there_is_a_rig(tmp_path):
    t, procs = [0.0], []

    class Process:
        def __init__(self, command, **_):
            self.command, self.pid, self.returncode, self.stdin = command, len(procs) + 1, None, self
            procs.append(self)

        def close(self):
            self.returncode = 0

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            return self.returncode

    w = sourcewatch.Watches((), home=tmp_path, spawn=Process, clock=lambda: t[0]).all[0]
    w.thread = SimpleNamespace(join=lambda timeout: None)        # the test makes each look itself
    server = SimpleNamespace(folder=tmp_path)

    def look():
        t[0] += sourcewatch.RIG_LOOK_S
        w.follow(server)
        w.step()

    look()
    assert not procs
    for n in (1, 2):
        lights_rig.write(tmp_path, {"front": spec.Link().doc()})
        look()
        look()
        assert len(procs) == n and procs[-1].command[2] == "hyperspace.lights.source" and procs[-1].poll() is None
        lights_rig.write(tmp_path, {})
        look()
        look()
        assert len(procs) == n and procs[-1].poll() == 0
        assert w.read()["state"] == "off" and not w.read()["bad"]
    assert not any(isinstance(w, sourcewatch.LightsWatch) for w in sourcewatch.Watches().all)
