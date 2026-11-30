"""The one output stream: opened late, off the frame thread, kept, and
reopened when it fails. No audio device: the mixer is handed a fake stream
factory."""

import threading
import time

import pytest
from support.media_mixer import DT, FakeStream, opened, rig, settle

from hyperspace.media import mixer as M


def test_the_stream_opens_when_a_channel_first_asks_for_sound_and_stays_open():
    m, _, f = rig("shared:a.mp4")
    for k in range(5):
        m.poll(DT, k * DT)
    assert f.calls == 0 and m.mixer.state == "off" and m.mixer.line() == ""
    m.channels["a"].play_audio = True
    m.poll(DT, 1.0)
    s = opened(m, f)
    m.channels["a"].play_audio = False
    for k in range(5):                          # off again: left open, playing silence
        m.poll(DT, 2.0 + k)
    m.channels["a"].play_audio = True
    m.poll(DT, 9.0)
    assert f.calls == 1 and f.made == [s] and not s.closed
    # the toggle asks, heard or not yet: at rate 0 or gain off the stream
    # comes up, so the sound is there the moment play resumes
    m, _, f = rig("shared:a.mp4", "shared:b.mp4")
    m.channels["a"].rate = 0.0
    m.channels["b"].gain = 0.0
    for c in "ab":
        m.channels[c].play_audio = True
    m.poll(DT, 0.0)
    assert m.mixer.playing == 0
    opened(m, f)


def test_opening_the_stream_never_holds_the_frame_thread():
    gate = threading.Event()
    m, _, f = rig("shared:a.mp4", gate=gate)
    m.channels["a"].play_audio = True
    t0 = time.monotonic()
    m.poll(DT, 0.0)
    m.poll(DT, 0.1)
    assert time.monotonic() - t0 < 0.2 and m.mixer.state == "opening"
    gate.set()
    opened(m, f)


def test_a_failed_open_is_said_and_retried_after_the_wait_from_the_failure():
    m, _, f = rig("shared:a.mp4", fail=True)
    m.channels["a"].play_audio = True
    m.poll(DT, 0.0)
    settle(m)
    assert m.mixer.state.startswith("error: OSError") and m.mixer.failed
    m.poll(DT, 1.0)
    assert f.calls == 1                         # not every frame
    f.fail = False
    m.mixer._failed_at -= M.RETRY_S             # RETRY_S since the failure
    m.poll(DT, 2.0)
    opened(m, f)
    # an open that took long to fail waits RETRY_S from its failure, not
    # from its start
    gate = threading.Event()
    m, _, f = rig("shared:a.mp4", gate=gate, fail=True)
    m.channels["a"].play_audio = True
    m.poll(DT, 0.0)
    began = time.monotonic()
    time.sleep(0.05)
    gate.set()
    settle(m)
    assert m.mixer._failed_at >= began + 0.05
    m.poll(DT, 1.0)
    assert f.calls == 1


@pytest.mark.parametrize("how", ["stops", "raises"])
def test_a_stream_that_stops_or_cannot_say_is_reopened(how):
    m, _, f = rig("shared:a.mp4")
    m.channels["a"].play_audio = True
    m.poll(DT, 0.0)
    s = opened(m, f)
    if how == "stops":                          # a device unplugged
        s.active = False
    else:                                       # sounddevice raises for a dead stream

        class Dead(FakeStream):
            @property
            def active(self):
                raise OSError("PortAudioError: stream is not running")

            @active.setter
            def active(self, v):
                pass

        s.__class__ = Dead
    m.poll(DT, 0.1)                             # no raise
    assert m.mixer.failed and "stopped" in m.mixer.state and m.mixer._stream is None
    deadline = time.monotonic() + 2.0
    while not s.closed and time.monotonic() < deadline:
        time.sleep(0.01)
    assert s.aborted and s.closed
    m.poll(DT, 0.2)
    assert f.calls == 1                         # not before RETRY_S
    m.mixer._failed_at -= M.RETRY_S
    m.poll(DT, 0.3)
    settle(m)
    assert len(f.made) == 2 and m.mixer._stream is f.made[1] and m.mixer.state == "open"
