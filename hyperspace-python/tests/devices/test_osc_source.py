"""OSC held by a program of its own (`oscsource`), over the channel: the real program, its messages in
order, and its death."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from pythonosc.udp_client import SimpleUDPClient
from support.wire import Engine

from devices._12 import until
from hyperspace import oscsource, sources
from tools.local_source import Wire

ENTRY = {"role": "phone", "kind": "osc", "enabled": True, "host": "127.0.0.1", "port": 0, "axes": ["/x"], "hits": ["/hit"]}


def _run(folder: Path) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "hyperspace.oscsource", "--dir", str(folder), "--supervised"],
                            stdin=subprocess.PIPE, env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[2])})


def test_the_program_holds_the_port_and_a_new_one_takes_it_up(tmp_path):
    e = Engine(tmp_path, patch=None, more=[ENTRY], hub=sources.Hub()).start(hz=120)
    d = e.devices.get("phone")
    programs = [_run(e.dir)]
    try:
        was = 0
        for again in (False, True):
            if again:
                was = d.io.port
                os.kill(programs[-1].pid, signal.SIGKILL)
                assert until(lambda: not d.io._door.open, 10), "its end is seen"
                programs.append(_run(e.dir))
                assert until(lambda was=was: d.io.port != was, 20)
            assert until(lambda: d.io.port != 0, 20), "it says which port it took"
            phone = SimpleUDPClient("127.0.0.1", d.io.port)

            def heard(value: float, phone: SimpleUDPClient = phone) -> bool:
                phone.send_message("/x", value)
                return d.values.size == 1 and abs(float(d.values[0]) - value) < 1e-6
            assert until(lambda a=again: heard(0.75 if a else 0.25), 10)
            assert d.status == "connected"
        programs[-1].stdin.close()
        assert programs[-1].wait(10) == 0, "it goes with its engine"
    finally:
        for p in programs:
            p.kill()
            p.wait()
        e.close()


def test_every_message_to_an_address_that_is_no_axis_comes_in_its_order():
    wire = Wire()
    s = oscsource.Sender(wire, "127.0.0.1", 0, ["/x"])
    try:
        out = SimpleUDPClient("127.0.0.1", s.sock.getsockname()[1])
        for n in range(20):
            out.send_message("/x", n / 20)
            out.send_message("/hit", [n, "a"])
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"nonsense", s.sock.getsockname())
        assert until(lambda: s.step() or s.bad == 1)
        said = [(wire.ports[h.port].name, h.value) for h in wire.said]
        assert [v for p, v in said if p == "sent"] == [f'["/hit", [{n}, "a"]]'.encode() for n in range(20)]
        assert [v for p, v in said if p == "/x"] == [(pytest.approx(n / 20),) for n in range(20)]
    finally:
        s.close()
