"""What a source says as the engine takes it where nothing else catches what it cannot read: a program
on another computer may be of another build. And two computers' units of one name."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import rekordboxlink, soundin, sources
from hyperspace.bridge import Inbound
from hyperspace.channelnative import MESSAGE, MOVED, SAID, SOUND, VALUE, Port, Standing
from hyperspace.media import record
from hyperspace.sources import Said, told


class Desk:
    """The channel's end of each source: what it was told."""

    def __init__(self):
        self.said, self.sounds, self.shelf = [], [], self

    def say(self, whose, port, message):
        self.said.append((whose.decode(), json.loads(message)))

    def set(self, *_a):
        pass

    def sound(self, *_a):
        return self.sounds.pop(0) if self.sounds else None


def hub(ports, *names):
    h, desk = sources.Hub(), Desk()
    h.take([(f"{n}{m}".encode(), Standing(n, True, ports, m)) for n, m in names], [], desk)
    return h, desk


NONSENSE = [b"", b"\xff", b"[", b"null", b"3", b"[]", b"{}", b'{"who": 3, "error": null}', b'{"who": "t"}',
            b'{"words": 1, "found": "x", "linked": []}', b'{"bpm": null, "beat": "x"}', b"[" * 100_000]


@pytest.mark.parametrize("message", NONSENSE)
def test_a_message_that_is_not_what_it_should_be_is_passed_over(message):
    h, _ = hub((Port("channels", VALUE, 2), Port("settings", MESSAGE, 0, True), Port("state", MESSAGE), Port("beat", MESSAGE)),
               ("audio:Mic", "booth"), ("rekordbox:0", "booth"))
    inputs, session = soundin.Inputs(h), rekordboxlink.Session(h)
    mic = inputs.open("Mic@booth", 2, 48000, "t")
    session.poll(0.0)
    for link in h.links.values():
        link._said += [Said(port, SAID, message) for port in ("state", "beat")]
    assert mic.active and mic.error == ""
    assert session.poll(0.0) is None and session.words() == "Reading Rekordbox… (booth)"


def test_told_is_the_object_with_each_field_of_its_type():
    assert told(Said("state", SAID, b'{"a": 1, "b": "x", "c": 0}'), a=int, b=str) == {"a": 1, "b": "x", "c": 0}
    assert told(Said("state", SAID, b'{"a": "1"}'), a=int) is None and told(Said("state", MOVED, (1.0,)), a=int) is None


def test_the_bridge_hears_this_computers_port_where_another_has_one_of_its_name():
    ports = (Port("settings", MESSAGE, 0, True), Port("state", MESSAGE))
    h, desk = hub(ports, ("midi:IAC Bus 1", "booth"), ("midi:IAC Bus 1", ""))
    inbound = Inbound(h, "IAC Bus 1")
    inbound.take()
    assert inbound.link.machine == "" and [w for w, _ in desk.said] == ["midi:IAC Bus 1"]
    away = Inbound(h, "IAC Bus 1@booth")
    away.take()
    assert away.link.machine == "booth"


def test_sound_after_its_source_was_gone_is_recorded_where_it_was_made():
    name = f"rec/{record.AUDIO_RATE}/1"
    h, desk = hub((Port("channels", VALUE, 1), Port("settings", MESSAGE, 0, True), Port("state", MESSAGE),
                   Port(name.replace("rec", "record"), SOUND, 1, rate=record.AUDIO_RATE)), ("audio:Mic", ""))
    now = NS(t=0.0)
    cap = record._DeviceCapture(soundin.Inputs(h).open_named, "Mic", lambda: now.t)
    block, out = np.ones((record.AUDIO_RATE // 100, 1), np.float32), []

    def frames(n, heard=True):
        for _ in range(n):
            now.t += 0.01
            if heard:
                desk.sounds.append((block, 0))
            got = cap.drain()
            if got is not None:
                out.append(got[0])
    link = h.links["audio:Mic"]
    frames(100)
    link.open = False                               # its program crashed, and was started again 2 s later
    frames(200, heard=False)
    link.open, link.met = True, link.met + 1
    frames(5, heard=False)                          # opening the device
    frames(100)
    desk.sounds.append((block, record.AUDIO_RATE // 10))        # some lost on the way
    now.t += 0.11
    out.append(cap.drain()[0])
    got = np.concatenate(out)[:, 0]
    assert abs(len(got) / record.AUDIO_RATE - now.t) < 0.005
    first = record.AUDIO_RATE
    assert got[:first].all() and not got[first:first + int(2.04 * record.AUDIO_RATE)].any() and got[-len(block):].all()
    assert got[int(3.06 * record.AUDIO_RATE):int(4.04 * record.AUDIO_RATE)].all()
