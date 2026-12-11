"""The Reverb G2 dongle road without a dongle: the HID DATA framing, a link's
queue and arrival times, and real reports from a right controller at rest."""

from __future__ import annotations

import itertools
import json
import statistics
from pathlib import Path

import pytest

from tools import wmr_bumble as B
from tools import wmr_probe as P

STILL = Path(__file__).resolve().parent.parent / "fixtures" / "pads" / "reverb-g2-right-still.jsonl"


def test_a_report_out_is_a_data_output_and_one_in_a_data_input():
    assert B.output_pdu(b"\x06\x00") == b"\xa2\x06\x00"
    assert B.input_report(b"\xa1\x01\x02") == b"\x01\x02"
    assert B.input_report(b"\xa3\x01\x02") is None
    assert B.input_report(b"\xa1") is None


def test_a_controller_is_known_by_its_name():
    assert B.is_controller("Motion controller - Left")
    assert not B.is_controller("Xbox Wireless Controller")


class FakeRadio:
    def __init__(self):
        self.calls = []

    def call(self, fn):
        fn()

    def run(self, coro, timeout=None):
        coro.close()


class FakeChannel:
    def __init__(self):
        self.written = []

    def write(self, pdu):
        self.written.append(pdu)


def test_a_link_reads_in_order_with_each_reports_arrival_and_ignores_other_messages(monkeypatch):
    link = B.Link(FakeRadio(), "B4:A9:FC:ED:11:F2", "Motion controller - Right")
    clock = iter([10.0, 10.005])
    monkeypatch.setattr(B.time, "monotonic", lambda: next(clock))
    link.on_interrupt(b"\xa1\x01first")
    link.on_interrupt(b"\x10")                      # a handshake, not data
    link.on_interrupt(b"\xa1\x01second")
    assert link.read(256, 10) == b"\x01first" and link.arrival == 10.0
    assert link.read(256, 10) == b"\x01second" and link.arrival == 10.005
    assert link.read(256, 0) == b""


def test_a_link_writes_on_the_interrupt_channel_and_refuses_once_closed():
    link = B.Link(FakeRadio(), "B4:A9:FC:ED:11:F2", "Motion controller - Right")
    assert link.write(b"\x06\x00") == -1           # no channel yet
    link.interrupt = FakeChannel()
    assert link.write(b"\x06\x00") == 2
    assert link.interrupt.written == [b"\xa2\x06\x00"]
    link.closed.set()
    assert link.write(b"\x06\x00") == -1
    with pytest.raises(OSError):
        link.read(256, 0)


def test_the_probe_times_a_dongle_report_by_when_it_arrived_not_when_it_was_read(monkeypatch):
    link = B.Link(FakeRadio(), "B4:A9:FC:ED:11:F2", "Motion controller - Right")
    reports = [json.loads(line)["r"] for line in STILL.read_text().splitlines()[1:4]]
    for k, r in enumerate(reports):
        monkeypatch.setattr(B.time, "monotonic", lambda k=k: 100.0 + k * 0.005)
        link.on_interrupt(b"\xa1" + bytes.fromhex(r))
    monkeypatch.setattr(B.time, "monotonic", lambda: 200.0)
    c = P.Controller(link.info(), P.Tape(None), dev=link)
    while c.read(1):
        pass
    assert c.timing.arrivals == [100.0, 100.005, 100.01]
    assert c.side == "right"


def test_real_reports_at_rest_read_one_g_at_two_hundred_samples_a_second():
    raw = [bytes.fromhex(json.loads(line)["r"]) for line in STILL.read_text().splitlines()]
    xs = [P.decode_input(r) for r in raw]
    assert all(x is not None for x in xs)
    first, rest = xs[0], xs[1:]
    assert first.accel_raw == (0, 0, 0) and first.gyro_raw == (0, 0, 0)   # the report after a sensor restart
    g = statistics.median(sum(v * v for v in x.accel_g) ** 0.5 for x in rest)
    assert 0.95 < g < 1.08
    steps = [(b.ticks - a.ticks) & 0xFFFFFFFF for a, b in itertools.pairwise(rest)]
    assert abs(statistics.median(steps) * P.TICK_S - 0.005025) < 0.00002
    assert all(x.buttons() == "-" and x.trigger == 0 for x in rest)


class FakeResponse:
    def __init__(self, data: bytes):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.data


def test_the_firmware_fetch_downloads_only_what_is_missing_and_refuses_an_empty_file(tmp_path):
    asked = []

    def get(url, timeout):
        asked.append(url)
        return FakeResponse(b"firmware")

    (tmp_path / B.FIRMWARE[1]).write_bytes(b"kept")
    written = B.fetch_firmware(tmp_path, get)
    assert written == [tmp_path / B.FIRMWARE[0]]
    assert asked == [B.FIRMWARE_URL + B.FIRMWARE[0]]
    assert (tmp_path / B.FIRMWARE[1]).read_bytes() == b"kept"
    assert B.missing_firmware(tmp_path) == []
    empty = tmp_path / "empty"
    with pytest.raises(OSError):
        B.fetch_firmware(empty, lambda url, timeout: FakeResponse(b""))
    assert B.missing_firmware(empty) == list(B.FIRMWARE)
