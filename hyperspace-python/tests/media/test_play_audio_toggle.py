"""The per-channel play-audio toggle and gain, and the voices they hand the
mixer. No audio device: the channels hold fake video sources whose `audio` is
a fake soundtrack counting each `enable` / `disable`."""

import json
import threading

import numpy as np
import pytest
from lifted import lifted
from support.loadable import boot, have_channels
from support.media_channels import EIGHT
from support.media_loadable import save_text
from support.media_mixer import DT, Factory, FakeTrack, opened, rig, track

from hyperspace.media import mixer as M
from hyperspace.media.channels import OFF_FRAMES, MediaState
from hyperspace.media.video import AUDIO_RATE
from hyperspace.params import Kind


def warm(s):
    """One block pulled: a new voice's fade-in, so the next is at its level."""
    s.pull()
    return s


class SlowOff(FakeTrack):
    """A soundtrack whose `disable` is held mid-way; it counts an enable
    landing inside a disable."""

    def __init__(self):
        super().__init__()
        self.gate, self.inside = threading.Event(), threading.Event()
        self.overlaps = 0
        self._in = False

    def enable(self):
        if self._in:
            self.overlaps += 1
        super().enable()

    def disable(self):
        self._in = True
        self.enabled = False
        self.inside.set()
        self.gate.wait(5.0)
        self.disables += 1
        self._in = False


def slow(m) -> SlowOff:
    """Channel a's source opened, its soundtrack swapped for a `SlowOff`."""
    m.poll(DT, 0.0)
    t = m.channels["a"].source.audio = SlowOff()
    return t


def test_the_toggle_enables_on_the_flip_and_lets_go_after_thirty_frames():
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    m.poll(DT, 0.0)
    t = track(m, "a")
    assert (t.enables, t.disables) == (0, 0), "nothing until something asks"
    ch.play_audio = True
    for k in range(3):
        m.poll(DT, 0.1 + k * DT)
    assert (t.enables, t.disables) == (1, 0)
    ch.play_audio = False
    for k in range(OFF_FRAMES - 1):
        m.poll(DT, 0.2 + k * DT)
    assert m.drain(2.0) and (t.enables, t.disables) == (1, 0), "let go only after a while"
    m.poll(DT, 0.9)
    assert m.drain(2.0)                         # the disable runs on the closer
    assert (t.enables, t.disables) == (1, 1)
    ch.play_audio = True
    m.poll(DT, 0.3)
    assert (t.enables, t.disables) == (2, 1)


def test_a_toggle_flicked_every_frame_queues_nothing():
    """A toggle flipped every frame never stays off `OFF_FRAMES`, so nothing
    is disabled or re-decoded; the sound is in the mix only on the frames it
    is on."""
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    for k in range(120):
        ch.play_audio = k % 2 == 0
        m.poll(DT, k * DT)
        assert m.mixer.playing == (1 if ch.play_audio else 0)
    assert m.drain(2.0)
    t = track(m, "a")
    assert (t.enables, t.disables) == (1, 0) and m.closer.done == 0


def test_flicks_during_a_running_disable_are_one_disable_and_no_enable():
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    t = slow(m)
    ch.play_audio = True
    m.poll(DT, 0.0)
    ch.play_audio = False
    for k in range(OFF_FRAMES):
        m.poll(DT, k * DT)
    assert t.inside.wait(2.0)
    for flip in range(6):                       # on, off, on ... while it is held
        ch.play_audio = flip % 2 == 0
        m.poll(DT, 1.0 + flip * DT)
    ch.play_audio = False
    for k in range(OFF_FRAMES + 2):
        m.poll(DT, 2.0 + k * DT)
    t.gate.set()
    assert m.drain(2.0)
    assert (t.disables, t.enables, t.overlaps) == (1, 1, 0) and not t.enabled


def test_an_enable_never_lands_inside_a_disable():
    """Off long enough for the disable to start on the closer, then on again
    while it is still inside it: the frame thread does not enable then; the
    closer enables once its disable is done, so the track ends enabled, with
    no overlap, and the next frames add nothing."""
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    t = slow(m)
    ch.play_audio = True
    m.poll(DT, 0.0)
    assert t.enables == 1
    ch.play_audio = False
    for k in range(OFF_FRAMES):
        m.poll(DT, k * DT)
    assert t.inside.wait(2.0)                   # the closer is inside the disable
    ch.play_audio = True
    for k in range(3):
        m.poll(DT, 1.0 + k * DT)
    assert t.enables == 1 and not t.enabled, "no enable while the disable runs"
    t.gate.set()
    assert m.drain(2.0)
    assert (t.enables, t.disables, t.overlaps) == (2, 1, 0) and t.enabled
    for k in range(3):
        m.poll(DT, 2.0 + k * DT)
    assert t.enables == 2


def test_an_enable_that_raises_is_tried_again_next_frame():
    """`heard` is set only once `on` returned, so an enable that raised is
    retried rather than forgotten."""
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    m.poll(DT, 0.0)
    t = track(m, "a")
    real, calls = t.enable, []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("not yet")
        real()

    t.enable = flaky
    ch.play_audio = True
    m.poll(DT, 0.1)
    assert ch.heard is None and not t.enabled
    m.poll(DT, 0.2)
    assert ch.heard is t and t.enabled and len(calls) == 2


def test_a_slot_change_while_on_moves_the_sound_to_the_new_source():
    m, _, _ = rig("shared:a.mp4", "shared:b.mp4")
    m.assign("a", 1, "shared:b.mp4")
    ch = m.channels["a"]
    ch.play_audio = True
    m.poll(DT, 0.0)
    old = track(m, "a")
    ch.slot = 1.0
    m.poll(DT, 0.1)
    new = track(m, "a")
    assert new is not old
    assert m.drain(2.0)
    # the old track ends with its source's `close`: one closer job, no `_Silence`
    assert (old.enables, old.disables) == (1, 0) and m.closer.done == 1
    assert (new.enables, new.disables) == (1, 0)
    assert m.mixer.voices[0][0] is new


def test_gain_zero_gives_the_mixer_no_voice():
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio, ch.gain = True, 0.0
    m.poll(DT, 0.0)
    assert m.mixer.playing == 0
    ch.gain = float("nan")
    m.poll(DT, 0.1)
    assert m.mixer.playing == 0


def test_a_still_and_a_live_feed_have_no_sound_and_open_no_stream():
    m, _, f = rig("shared:x.png", "ndi:cam")
    for c in "ab":
        m.channels[c].play_audio = True
    m.poll(DT, 0.0)
    assert m.channels["a"].source.kind == "still" and m.channels["b"].source.kind == "ndi"
    assert m.mixer.voices == () and m.mixer.state == "off" and f.calls == 0


def test_a_heard_channels_voice_carries_its_transport():
    m, _, _ = rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio = True
    m.poll(DT, 0.0)
    v = m.mixer.voices[0]
    assert v.key is ch.transport and v.at == ch.transport.playhead and v.speed == 1.0
    assert v.wrap == ch.transport.duration                 # loop is the channel's default
    ch.rate = 0.0
    m.poll(DT, 0.1)
    assert m.mixer.voices[0].speed == 0.0 and m.mixer.voices[0].key is ch.transport
    assert m.mixer.playing == 0


def test_a_real_clip_is_heard_through_the_channel_at_its_gain(tmp_path):
    """A synthesized clip (440 Hz left, 880 Hz right) opened by the real
    adapter: the toggle enables its soundtrack, the mixer's block at the
    playhead carries both tones at the gain, and off again lets the samples
    go."""
    from support.media_audio import _peak_hz, _until, _write_clip

    from hyperspace.media import adapters, video

    clip = _write_clip(tmp_path / "tones.mov")

    class R:
        def path(self, s):
            return clip

        def live(self, s):
            return None

    m = MediaState(R(), opener=adapters.open_source, letters=EIGHT)
    f = Factory()
    m.mixer = M.Mixer(make=f)
    m.assign("a", 0, "file:" + str(clip))
    ch = m.channels["a"]
    try:
        m.poll(DT, 0.0)
        a = ch.source.audio
        assert a.status == video.OFF, "nothing read until the toggle"
        ch.play_audio, ch.gain = True, 0.5
        ch.pos = 1 / 3                          # scrub to 1 s of the 3 s clip
        m.poll(DT, 0.1)
        assert _until(lambda: a.status == video.READY and ch.source.duration > 0.0)
        m.poll(DT, 0.11)                        # (a clip not probed yet does not move)
        out = warm(opened(m, f)).pull(AUDIO_RATE // 2)
        assert _peak_hz(out[:, 0]) == pytest.approx(440.0, abs=4.0)
        assert _peak_hz(out[:, 1]) == pytest.approx(880.0, abs=4.0)
        assert np.abs(out).max() == pytest.approx(0.25, abs=0.02)
        ch.play_audio = False
        for k in range(OFF_FRAMES):
            m.poll(DT, 0.2 + k * DT)
        assert m.drain(2.0)
        assert a.status == video.OFF and a.nbytes == 0
    finally:
        assert m.close(2.0)


@pytest.fixture()
def booted(tmp_path):
    return boot(tmp_path)


def test_the_audio_and_gain_params_load_and_drive_each_channel(booted):
    have_channels(booted, EIGHT)
    reg = booted.reg
    m = reg.media
    for c in EIGHT:
        a, g = reg[f"channel.{c}.audio"], reg[f"channel.{c}.gain"]
        assert a.kind is Kind.TOGGLE and a.value is False
        assert g.kind is Kind.CONTINUOUS and g.value == 1.0
        assert all(p.persist and p.modulatable and p.group == "channel" for p in (a, g))
        a.set(True)
        g.set(0.5)
        assert m.channels[c].play_audio is True and m.channels[c].gain == 0.5
    for c in EIGHT:
        reg[f"channel.{c}.audio"].set(False)
        reg[f"channel.{c}.gain"].set(1.0)
    # a save lacking the params loads with no note, each channel off at unity,
    # even after a patch that had them on; one that names them lands them
    doc = json.loads(save_text(booted, "x"))
    assert doc["values"]["channel.a.audio"] is False and doc["values"]["channel.a.gain"] == 1.0
    on = json.loads(json.dumps(doc))
    on["values"]["channel.a.audio"], on["values"]["channel.a.gain"] = True, 0.5
    assert booted.loaded_patch.load_doc(lifted(on)) == [] and booted.loaded_patch.notes == []
    assert reg["channel.a.audio"].value is True and reg["channel.a.gain"].value == 0.5
    old = json.loads(json.dumps(doc))
    for c in EIGHT:
        del old["values"][f"channel.{c}.audio"], old["values"][f"channel.{c}.gain"]
    assert booted.loaded_patch.load_doc(lifted(old)) == [] and booted.loaded_patch.notes == []
    assert reg["channel.a.audio"].value is False and reg["channel.a.gain"].value == 1.0
    assert json.loads(save_text(booted, "y"))["schema"] == old["schema"]
