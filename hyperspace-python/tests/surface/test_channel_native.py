"""The compiled channel as Python calls it (`channelnative`): what comes is taken as bytes, what
fails is said in words, and a build without the library says what to run. How it keeps its
sockets is its own tests' (``native/hs_channel/tests``)."""

from __future__ import annotations

import os
import shutil
import threading
import time

import pytest
import zmq

from hyperspace import channelnative as N
from hyperspace.surface.wire.server import ControlDevice

LIMITS = {"event_hwm": 100, "feed_hwm": 4, "fed_hwm": 16, "heartbeat_ms": 1000,
          "heartbeat_timeout_ms": 5000, "most_request": 1 << 20, "most_fed": 1 << 16}
ANY = ["tcp://127.0.0.1:*"] * 4


@pytest.fixture()
def intake():
    if not N.built():
        if os.environ.get("CI"):
            pytest.fail(N.WHY_NOT)
        pytest.skip(N.WHY_NOT)
    i = N.Intake(ANY, N.Limits(**LIMITS))
    yield i
    i.close()


@pytest.fixture()
def sockets():
    ctx = zmq.Context()

    def make(kind, at):
        s = ctx.socket(kind)
        s.setsockopt(zmq.LINGER, 0)
        s.setsockopt(zmq.RCVTIMEO, 10_000)
        s.connect(at)
        return s
    yield make
    ctx.destroy(linger=0)


def _until(done):
    end = time.monotonic() + 10
    while not done():
        assert time.monotonic() < end, "it never came"
        time.sleep(0.001)


def test_what_comes_is_taken_whole_empty_and_binary_messages_too(intake, sockets):
    dealer, push = sockets(zmq.DEALER, intake.at[0]), sockets(zmq.PUSH, intake.at[3])
    said = [b"", b"{\x00}", "é".encode() * 40_000]
    for m in said:
        dealer.send(m)
        push.send(m)
    # (the last is past what may be fed, which ends that connection)
    _until(lambda: intake.waiting() == (3, 2))
    got = intake.take(2, 9)
    assert [m for _, m in got.requests] == said[:2] and got.fed == said[:2]
    whose = got.requests[0][0]
    assert intake.take(9, 9).requests == [(whose, said[2])]
    assert intake.take(9, 9) == ([], [], [], 0, [], [])
    intake.answer(whose, b"\x00yes")
    assert dealer.recv() == b"\x00yes"
    assert intake.reach(whose, b"") and dealer.recv() == b""
    assert not intake.reach(b"nobody", b"")
    assert intake.take(9, 9) == ([], [], [b"nobody"], 1, [], [])


def test_events_and_a_topics_newest_reach_who_listens(intake, sockets):
    events, feed = sockets(zmq.SUB, intake.at[1]), sockets(zmq.SUB, intake.at[2])
    intake.newest(b"mine", b"1")
    feed.setsockopt(zmq.SUBSCRIBE, b"mine")
    events.setsockopt(zmq.SUBSCRIBE, b"E")
    assert feed.recv() == b"mine1"
    events.setsockopt(zmq.RCVTIMEO, 50)
    for _ in range(100):
        intake.event(b"E!")
        try:
            assert events.recv() == b"E!"
            break
        except zmq.Again:
            continue
    else:
        pytest.fail("no event came")


def test_an_address_in_use_is_said_and_a_closed_intake_refuses(intake):
    with pytest.raises(RuntimeError, match="in use"):
        N.Intake([intake.at[0], *ANY[1:]], N.Limits(**LIMITS))
    with pytest.raises(ValueError, match="refused its arguments"):
        N.Intake(ANY[:2], N.Limits(**LIMITS))
    other = N.Intake(ANY, N.Limits(**LIMITS))
    other.close()
    other.close()
    with pytest.raises(RuntimeError, match="closed"):
        other.take(1, 1)


def test_its_thread_needs_no_interpreter_lock(intake, sockets):
    """Python busy in one long call that keeps the lock, the messages are taken off the wire."""
    dealer = sockets(zmq.DEALER, intake.at[0])
    dealer.send(b"first")
    _until(lambda: intake.waiting()[0] == 1)
    before = threading.active_count()
    for _ in range(100):
        dealer.send(b"x")
    end = time.monotonic() + 0.2
    sum(range(20_000_000))                      # one call: nothing else in Python runs
    assert time.monotonic() > end - 0.2
    assert intake.waiting()[0] == 101
    assert threading.active_count() == before   # no Python thread of it either


def test_without_the_library_the_server_says_what_to_run(tmp_path, monkeypatch):
    assert N._load(tmp_path / "none.so")[2] == "hs_channel is not built: run tools/build_channel.sh"
    monkeypatch.setattr(N, "WAITS", None)
    monkeypatch.setattr(N, "WHY_NOT", "hs_channel is not built: run tools/build_channel.sh")
    folder = tmp_path / "control"
    with pytest.raises(RuntimeError, match=r"run tools/build_channel\.sh"):
        ControlDevice("control", {"dir": str(folder)}).open()
    assert list(folder.iterdir()) == []
    shutil.rmtree(folder)


def test_a_library_of_another_build_is_refused_in_words(monkeypatch):
    if not N.PATH.exists():
        pytest.skip(N.WHY_NOT)
    monkeypatch.setattr(N, "ABI", N.ABI + 1)
    assert N._load(N.PATH)[2] == (f"hs_channel is ABI {N.ABI - 1}, this build needs {N.ABI}: "
                                  "run tools/build_channel.sh again")
