"""Lighting apart from the engine: what group looks come to on a universe, how
each protocol carries it, and the rig's file."""

from __future__ import annotations

import os
import socket
import sys

import pytest

from hyperspace import params
from hyperspace.lights import artnet, rig, sacn, spec, usbpro

RED = spec.Look(1.0, (1.0, 0.0, 0.0))


def _at(levels: bytes, address: int, n: int) -> list[int]:
    return list(levels[address - 1:address - 1 + n])


def test_a_dimmer_channel_takes_the_brightness_and_the_colour_stays_full():
    f = spec.Fixture("drgb", 10)
    got = spec.levels([f], {1: spec.Look(0.5, (1.0, 0.0, 0.0))})
    assert _at(got, 10, 4) == [128, 255, 0, 0]
    assert len(got) == 512 and sum(got) == 128 + 255


def test_with_no_dimmer_the_colour_is_scaled_and_the_master_scales_it_again():
    got = spec.levels([spec.Fixture("rgb", 1)], {1: spec.Look(0.5, (1.0, 1.0, 0.0))}, master=0.5)
    assert _at(got, 1, 3) == [64, 64, 0]


def test_white_and_amber_are_taken_out_of_the_colour():
    white = spec.levels([spec.Fixture("rgbw", 1)], {1: spec.Look(1.0, (1.0, 1.0, 1.0))})
    amber = spec.levels([spec.Fixture("rgba", 1)], {1: spec.Look(1.0, (1.0, 0.5, 0.0))})
    assert _at(white, 1, 4) == [0, 0, 0, 255]
    assert _at(amber, 1, 4) == [0, 0, 0, 255]


def test_blackout_darkens_everything_but_a_held_channel():
    got = spec.levels([spec.Fixture("drgbsf0", 1)], {1: spec.Look(1.0, (1.0, 1.0, 1.0), 1.0)}, blackout=True)
    assert _at(got, 1, 7) == [0, 0, 0, 0, 0, 255, 0]


def test_each_fixture_shows_its_own_group():
    got = spec.levels([spec.Fixture("rgb", 1, 1), spec.Fixture("rgb", 4, 2)],
                      {1: RED, 2: spec.Look(1.0, (0.0, 0.0, 1.0))})
    assert _at(got, 1, 6) == [255, 0, 0, 0, 0, 255]


@pytest.mark.parametrize("entry", [
    {"protocol": "dmx"}, {"direction": "both"}, {"universe": 0}, {"universe": 70000},
    {"protocol": "usbpro"}, {"fixtures": [{"layout": "rgz"}]}, {"fixtures": [{"address": 511}]},
    {"fixtures": [{"group": spec.GROUPS + 1}]}, {"direction": "in", "channels": 33},
])
def test_a_link_that_cannot_be_is_refused(entry):
    with pytest.raises(ValueError):
        spec.link(entry)


def test_the_params_an_output_watches_are_the_ones_declared():
    reg = params.Registry()
    from hyperspace.lights import params as light_params
    light_params.register(reg)
    light_params.register_room(reg)
    assert all(pid in reg for pid in spec.PARAMS)


def test_the_rig_is_written_whole_and_a_bad_link_writes_nothing(tmp_path):
    rig.write(tmp_path, {"front": {"universe": 3, "fixtures": [{"layout": "rgb", "address": 1}]}})
    assert rig.read(tmp_path)["front"]["universe"] == 3
    with pytest.raises(ValueError, match="back"):
        rig.write(tmp_path, {"back": {"universe": 0}})
    assert list(rig.read(tmp_path)) == ["front"]


def test_an_sacn_packet_is_the_length_and_shape_e131_gives():
    data = bytes(range(256)) * 2
    p = sacn.packet(7, data, 5, b"c" * 16)
    assert len(p) == 638 and p[4:16] == sacn.ACN_ID
    assert int.from_bytes(p[16:18], "big") == 0x7000 | (638 - 16)
    assert sacn.parse(p) == (7, 0, data)
    assert sacn.parse(p[:100]) is None
    assert sacn.group(0x0102) == "239.255.1.2"


def test_an_artdmx_packet_round_trips_with_an_even_length():
    p = artnet.packet(0x0123, b"\x01\x02\x03", 1)
    assert p[:8] == artnet.HEADER and p[14:16] == b"\x23\x01"
    assert artnet.parse(p) == (0x0123, b"\x01\x02\x03\x00")
    assert artnet.parse(b"nonsense") is None


def test_usbpro_messages_are_read_out_of_a_broken_stream():
    one, two = usbpro.message(usbpro.GOT_DMX, b"\x00\x00\x09"), usbpro.message(8, b"")
    buffer = bytearray(b"junk" + one + two[:3])
    assert usbpro.messages(buffer) == [(usbpro.GOT_DMX, b"\x00\x00\x09")]
    buffer += two[3:]
    assert usbpro.messages(buffer) == [(8, b"")] and not buffer


@pytest.mark.skipif(sys.platform == "win32", reason="serial devices by path")
def test_usbpro_sends_and_hears_dmx_on_a_serial_device():
    master, slave = os.openpty()
    try:
        path = os.ttyname(slave)
        out = usbpro.Out(spec.Link("usbpro", serial=path))
        out.send(b"\x0a\x0b")
        assert os.read(master, 100) == usbpro.message(usbpro.SEND_DMX, b"\x00\x0a\x0b")
        out.close()
        heard = usbpro.In(spec.Link("usbpro", "in", serial=path))
        assert os.read(master, 100) == usbpro.message(usbpro.RECEIVE_ON_CHANGE, b"\x00")
        os.write(master, usbpro.message(usbpro.GOT_DMX, b"\x00\x00\x07\x08"))
        assert heard.read() == b"\x07\x08"
        heard.close()
    finally:
        os.close(master)
        os.close(slave)


def test_a_socket_that_cannot_be_bound_says_which_port(monkeypatch):
    held = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    held.bind(("", 0))
    monkeypatch.setattr(artnet, "PORT", held.getsockname()[1])
    try:
        with pytest.raises(OSError, match="UDP port"):
            artnet.In(spec.Link("artnet", "in")).close()
    finally:
        held.close()
