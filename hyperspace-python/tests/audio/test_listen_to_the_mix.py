"""The analyzer listens to the media mix: the mixer's summed block, pushed by its
callback into the engine's ring as mono at 48 kHz (`Mixer.listen`,
`AudioEngine.start_mix`, the ``audio.mix`` toggle).

No audio device: the mixer gets a fake stream factory (the test pulls blocks through
the callback) and the engine's `sounddevice` is a fake. The soundtrack is synthetic:
a sine read at the sample the transport says."""

import numpy as np
import pytest
from support.analyzer import engine
from support.audio import FakeStream, fake_sd  # noqa: F401
from support.audio_mix import HZ, Sine
from support.media_mixer import DT, opened, rig

from hyperspace.analysis import FFT_SIZE
from hyperspace.audio import MIX_IDLE_FRAMES, AudioEngine
from hyperspace.control import Control
from hyperspace.media import mixer as M
from hyperspace.media.video import AUDIO_RATE
from hyperspace.params import build_registry
from hyperspace.view import ViewState

from ._3 import TARGET, lanes, others, road, window  # noqa: F401

pytestmark = pytest.mark.usefixtures("fake_sd")


def heard(n=1, amp=0.5, amp_r=None):
    """`n` channels heard, each a `Sine`."""
    m, _, f = rig(*(f"shared:{c}.mp4" for c in "ab"[:n]))
    m.poll(DT, -DT)                           # the sources open (nothing heard yet)
    for c in "ab"[:n]:
        m.channels[c].source.audio = Sine(amp, amp_r)
        m.channels[c].play_audio = True
    return m, f


def test_the_mix_lands_in_the_ring_as_the_mean_mono_with_the_gains_and_no_stream():
    m, f = heard(1, amp=0.4, amp_r=0.2)
    m.channels["a"].gain = 0.5
    a = AudioEngine()
    assert a.start_mix(m.mixer)
    assert a.on and a.mode == "mix" and a.rate == AUDIO_RATE
    assert FakeStream.opened == [], "no input device is grabbed for the mix"
    m.poll(DT, 0.0)
    s = opened(m, f)
    s.pull()                                  # a new voice's first block fades in
    a._bus.drain()[:, 0]
    out = s.pull()
    got = a._bus.drain()[:, 0]
    assert len(got) == M.BLOCK
    np.testing.assert_allclose(got, out.mean(axis=1), atol=1e-6)    # what is heard, mono
    at = round(m.channels["a"].transport.playhead * AUDIO_RATE) + M.BLOCK     # the head's
    want = 0.5 * (0.4 + 0.2) / 2 * np.sin(2 * np.pi * HZ * (at + np.arange(M.BLOCK)) / AUDIO_RATE)
    np.testing.assert_allclose(got, want, atol=1e-5)

    # the mono is the mean over however many channels
    mx = M.Mixer(make=lambda **kw: None)
    b = AudioEngine()
    b.start_mix(mx)
    mx._push(np.array([[0.3, 0.6, 0.9]] * 4, np.float32), 4)
    np.testing.assert_allclose(b._bus.drain()[:, 0], 0.6, atol=1e-6)
    assert mx.tap_errors == 0


def test_the_mix_is_taken_after_the_clip():
    m, f = heard(2, amp=0.9)                  # two channels at 0.9: the peaks clip at 1
    a = AudioEngine()
    a.start_mix(m.mixer)
    m.poll(DT, 0.0)
    out = opened(m, f).pull()
    got = a._bus.drain()[:, 0]
    assert np.abs(got).max() <= M.CEILING + 1e-6
    np.testing.assert_allclose(got, out.mean(axis=1), atol=1e-6)


def test_the_bands_see_a_videos_tone_as_they_would_the_mics():
    m, f = heard(1, amp=0.5)
    a, lst = engine()
    a.start_mix(m.mixer)
    m.poll(DT, 0.0)
    s = opened(m, f)
    for _ in range(FFT_SIZE // M.BLOCK + 2):
        s.pull()
    a.step(DT)
    assert lst.live
    channel = a.channels[("audio", 1)]
    spec = channel.magnitude()
    want = round(HZ / (AUDIO_RATE / 2) * channel.an.bins)
    assert abs(int(np.argmax(spec)) - want) <= 1


def test_a_silent_or_stalled_mix_reads_silence():
    m, _, f = rig("shared:a.mp4")
    a, _ = engine()
    assert a.start_mix(m.mixer) and a.error == ""
    m.poll(DT, 0.0)                           # no channel asks: no stream at all
    assert f.made == [] and m.mixer.state == "off"
    a.step(DT)
    assert not np.any(window(a))
    m.channels["a"].play_audio = True         # a channel asks, then stops
    m.poll(DT, 0.1)
    s = opened(m, f)
    m.channels["a"].play_audio = False
    m.poll(DT, 0.2)
    s.pull()
    got = a._bus.drain()[:, 0]
    assert len(got) == M.BLOCK and not got.any(), "no voice pushes zeros: the bands decay"

    m, f = heard(1, amp=0.5)
    a, _ = engine()
    a.start_mix(m.mixer)
    m.poll(DT, 0.0)
    s = opened(m, f)
    for _ in range(6):
        s.pull()
    a.step(DT)
    assert window(a).any()
    assert m.mixer.state == "open"           # still "open": PortAudio stalled, no callback
    for _ in range(MIX_IDLE_FRAMES - 1):
        a.step(DT)
    assert window(a).any(), "a frame or two with no block is jitter, not silence"
    a.step(DT)
    assert not window(a).any()
    s.pull()                                 # the callback comes back: the sound does too
    a.step(DT)
    assert window(a).any() and a._mix_idle == 0


def test_switching_away_from_the_mix_releases_only_this_engines_tap():
    m, f = heard(1)
    a, lst = engine()
    lst.chain.gain = 1.6
    a.start_mix(m.mixer)
    assert m.mixer.tap is a._bus
    a.start_mic(0)                            # mix → mic
    assert m.mixer.tap is None and a.mode == "mic" and lst.chain.gain == 1.6
    m.poll(DT, 0.0)
    opened(m, f).pull()
    assert len(a._bus.drain()) == 0, "the mix no longer reaches the analyzer"
    mic = FakeStream.opened[-1]
    a.start_mix(m.mixer)                      # mic → mix: the mic's stream closes
    assert mic.closed and m.mixer.tap is a._bus and lst.chain.gain == 1.6
    a.stop()
    assert m.mixer.tap is None and not a.on

    m, _, _ = rig("shared:a.mp4")
    a, _ = engine()
    reg = build_registry(ViewState(), Control(a), a, media=m)
    mix, mic = reg["audio.mix"], reg["audio.mic"]
    assert mix.value is False and not mix.persist
    streams = len(FakeStream.opened)
    mix.set(True)
    assert a.mode == "mix" and m.mixer.tap is a._bus
    assert len(FakeStream.opened) == streams, "the toggle grabs no input device"
    assert mix.value is True and mic.value is False
    mic.set(True)
    assert a.mode == "mic" and m.mixer.tap is None and mix.value is False
    mix.set(True)
    mix.set(False)
    assert not a.on and m.mixer.tap is None


def test_the_mix_toggle_exists_only_with_the_hosts_media():
    a, _ = engine()
    reg = build_registry(ViewState(), Control(a), a)          # no media: no fed mixer
    assert "audio.mix" not in reg and "audio.mic" in reg


def test_a_ring_that_raises_costs_the_analyzer_not_the_sound():
    class Bad:
        def push(self, x):
            raise RuntimeError("full")

    m, f = heard(1, amp=0.4)
    m.mixer.listen(Bad())
    m.poll(DT, 0.0)
    out = opened(m, f).pull()
    assert out.any() and m.mixer.tap_errors == 1 and m.mixer.errors == 0
    assert "1 analyzer push errors" in m.mixer.line() and "read errors" not in m.mixer.line()


def test_on_air_video_sound_moves_only_the_routes_target(road):  # noqa: F811
    off, on = road.second.channels["a"], road.first.channels["a"]
    assert road.meta.on_air is road.one and road.meta.off_air is road.two
    target = road.two.reg[TARGET]
    road.step()
    silent, silent_lanes = target.value, lanes(road.engine)
    assert silent_lanes == 0.0
    before = others(road.two.reg), others(road.one.reg)
    channel_before = off.play_audio, off.gain, off.bin[off.index()], off.index()
    on_target = road.one.reg[TARGET].value

    on.play_audio = True                                     # the video on air, heard
    road.step()
    assert road.streams.made, "the on-air video's sound opened the mixer's stream"
    assert lanes(road.engine) > 0.0, "the analyzer hears what the room hears"
    assert target.value != silent, "and the route off air reads the analyzer"

    moved_off = {k: v for k, v in others(road.two.reg).items() if before[0].get(k) != v}
    moved_on = {k: v for k, v in others(road.one.reg).items() if before[1].get(k) != v}
    assert moved_off == {}
    assert moved_on == {"channel.a.audio": "True"}, "the toggle the test pressed, and no more"
    assert (off.play_audio, off.gain, off.bin[off.index()], off.index()) == channel_before
    assert off.heard is None, "the on-air sound asks nothing of a soundtrack off air"
    assert off.source.audio.reads == [], "and reads nothing of one"
    assert road.one.reg[TARGET].value == on_target, "a route off air moves nothing on air"
    assert not road.one.table.routes_to(TARGET), "and adds no row on air"


@pytest.mark.parametrize("case", ["off_air", "mic", "nothing"])
def test_off_air_video_or_a_non_mix_source_never_reaches_the_analyzer(road, case):  # noqa: F811
    target = road.two.reg[TARGET]
    if case == "off_air":
        road.step()
        still = target.value
        road.second.channels["a"].play_audio = True
        road.step()
        assert not road.streams.made or lanes(road.engine) == 0.0
        assert road.second.channels["a"].heard is None
        assert road.second.channels["a"].source.audio.reads == []
        assert not window(road.engine).any()
        assert target.value == still
        return
    if case == "mic":
        road.engine.start_mic(0)
    else:
        road.engine.stop()
    road.step()
    still = target.value
    road.first.channels["a"].play_audio = True
    road.step()
    assert road.streams.made, "the video on air is sounding"
    assert road.first.live_mixer().tap is None and target.value == still
    assert not window(road.engine).any()


def test_the_mixer_without_a_listener_is_unchanged():
    m, f = heard(1, amp=0.4)
    m.poll(DT, 0.0)
    s = opened(m, f)
    assert m.mixer.tap is None
    out = s.pull()
    assert out.shape == (M.BLOCK, 2) and out.any() and m.mixer.errors == 0


def test_a_mixer_without_a_tap_attribute_learns_to_listen_after_a_hot_reload():
    mx = M.Mixer(make=lambda **kw: None)
    del mx.__dict__["tap"], mx.__dict__["_mono"]
    out = np.ones((M.BLOCK, 2), np.float32)
    mx._callback(out, M.BLOCK, None, None)     # no tap: the plain callback, untouched
    assert not out.any()
    a = AudioEngine()
    assert a.start_mix(mx) and mx.tap is a._bus
    mx._callback(out, M.BLOCK, None, None)
    assert a._bus.avail == M.BLOCK
