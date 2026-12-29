"""Each voice is read by a head slaved to its transport: in order at rate 1,
slewed, cut, held.

Deterministic, no audio device and no threads: the voices come from a real
`Transport`, stepped here, and the blocks are pulled through the callback by
hand, so the order of steps and callbacks is the test's. The soundtrack is a
ramp: each sample's value is its own place in the clip, so what comes out
*is* the read head, sample by sample, and a repeat, a skip or a click is
visible as a slope that moved."""

import numpy as np
import pytest
from support.media_audio import _peak_hz, _until, _write_clip
from support.media_channels import EIGHT
from support.media_mixer import DT, Factory, opened, rig, track

from hyperspace.media import adapters, video
from hyperspace.media import mixer as M
from hyperspace.media.channels import MediaState
from hyperspace.media.transport import Transport
from hyperspace.media.video import AUDIO_RATE

N = M.BLOCK
SCALE = 1e-6            # a ramp's value per sample: 1e6 samples before it clips (21 s)


class Ramp:
    """Sample `i` is `i × SCALE` on both sides, for i in `span`, else zeros."""

    def __init__(self, length=30 * AUDIO_RATE, start=0):
        self.start, self.length = start, length
        self.reads = []

    @property
    def ends_at(self):
        return self.start + self.length

    def holds(self, at, n):
        return self.start <= at and at + n <= self.start + self.length

    def read(self, at, n, out=None):
        self.reads.append((at, n))
        i = np.arange(at, at + n, dtype=np.float64)
        v = np.where((i >= self.start) & (i < self.start + self.length), i * SCALE, 0.0)
        block = np.stack([v, v], axis=1).astype(np.float32)
        if out is None:
            return block
        out = out[:n]
        out[:] = block
        return out


class Deck:
    """One transport, one track, one mixer; `frame` and `block` in any order."""

    def __init__(self, duration=10.0, track=None, loop="loop", gain=1.0):
        self.tr = Transport(duration)
        self.track = track if track is not None else Ramp()
        self.loop, self.gain = loop, gain
        self.rate, self.pos, self.jog = 1.0, 0.0, 0.0
        self.mx = M.Mixer(make=Factory())

    def frame(self, dt=DT):
        self.tr.step(dt, self.rate, self.pos, self.jog, self.loop)
        self.feed()

    def feed(self):
        self.mx.feed((M.Voice(self.track, self.tr.playhead, self.gain, self.tr.velocity,
                              self.tr.wrap, self.tr),), asked=False)

    def block(self, frames=N):
        out = np.full((frames, 2), 9.0, np.float32)
        self.mx._callback(out, frames, None, None)
        return out[:, 0].astype(np.float64)

    def play(self, n, rate=None):
        """`n` frames each with one block; every sample out, joined."""
        if rate is not None:
            self.rate = rate
        got = []
        for _ in range(n):
            self.frame()
            got.append(self.block())
        return np.concatenate(got)

    @property
    def head(self):
        return self.mx._live[0][1]


def places(out):
    """A ramp's output as the sample places it read."""
    return np.round(out / SCALE, 1)

@pytest.mark.parametrize("phase, warm, frames, on_transport", [
    ((1,), 2, 120, True),
    ((0, 2, 1, 1, 2, 0, 1), 3, 240, False),
], ids=["in_phase", "out_of_phase"])
def test_rate_1_reads_every_sample_once_in_order_on_the_transport(phase, warm, frames, on_transport):
    """Steps and callbacks in phase, or a callback twice between two steps and
    a step with no callback: the samples still come out one after another."""
    d = Deck()
    if on_transport:
        d.pos = d.tr.last_pos = 0.1
        d.tr.playhead = 1.0
    d.play(warm)                               # (the first block fades in)
    got = []
    for k in range(frames):
        d.frame()
        for _ in range(phase[k % len(phase)]):
            got.append(d.block())
    steps = np.diff(places(np.concatenate(got)))
    assert np.all(np.abs(steps - 1.0) < 0.5), "not one repeated or skipped sample"
    assert d.head.speed == 1.0, "no trim: the head is on the transport"
    if on_transport:
        assert abs(round(d.tr.playhead * AUDIO_RATE) + N - d.head.at) <= 1


@pytest.mark.parametrize("rate", [2.0, 0.5, 1.5, 4.0, -1.0, -2.0, -0.5])
def test_any_rate_reads_that_many_samples_a_sample(rate):
    d = Deck(duration=20.0)
    d.pos = d.tr.last_pos = 0.5
    d.tr.playhead = 10.0
    d.rate = rate
    d.play(3)
    out = d.play(60)
    steps = np.diff(places(out))
    assert np.all(np.abs(steps - rate) < 0.5), (steps.min(), steps.max())
    assert abs(round(d.tr.playhead * AUDIO_RATE) + rate * N - d.head.at) <= 2


def test_a_real_clip_at_rate_2_is_an_octave_up_and_reversed_is_the_same_tone(tmp_path):
    """Through the real adapter, the channel and the callback: 440 Hz left and
    880 Hz right in the file; the pitch follows the rate."""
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
        ch.play_audio = True
        m.poll(DT, 0.0)
        a = ch.source.audio
        assert _until(lambda: a.status == video.READY and ch.source.duration > 0.0)
        for rate, left, right in ((2.0, 880.0, 1760.0), (-1.0, 440.0, 880.0)):
            ch.rate = rate
            m.poll(DT, 0.1)
            s = opened(m, f)
            s.pull()                            # the glide to the new rate
            m.poll(DT, 0.2)
            out = s.pull(AUDIO_RATE // 2)
            assert _peak_hz(out[:, 0]) == pytest.approx(left, abs=8.0)
            assert _peak_hz(out[:, 1]) == pytest.approx(right, abs=8.0)
        assert m.mixer.errors == 0
    finally:
        assert m.close(2.0)


def test_the_callback_starts_at_the_playhead_and_never_moves_the_transport():
    m, _, f = rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio = True
    m.poll(DT, 0.0)
    s, tr = opened(m, f), ch.transport
    s.pull()
    reads = track(m, "a").reads
    assert reads[0] == (round(tr.playhead * AUDIO_RATE), M.BLOCK)
    before = tr.playhead
    s.pull()
    assert tr.playhead == before, "the callback never moves the transport"
    assert not any(hasattr(m.mixer, k) for k in ("_played", "position", "_offset"))


def test_rate_0_fades_over_one_block_then_reads_nothing():
    d = Deck()
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 1.0
    d.play(5)
    d.rate = 0.0
    d.frame()
    fade = d.block()
    assert abs(fade[0]) > 0.0 and fade[-1] == 0.0
    assert np.abs(np.diff(fade)).max() < abs(fade[0]) * 4 / N + 10 * SCALE
    seen = len(d.track.reads)
    for _ in range(10):
        d.frame()
        assert not d.block().any(), "not one sample held as DC"
    assert len(d.track.reads) == seen
    assert d.mx.playing == 0

    m, _, f = rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio = True
    m.poll(DT, 0.0)
    s = opened(m, f)
    ch.rate = 0.0
    m.poll(DT, 0.1)
    assert m.mixer.playing == 0 and not s.pull().any()
    assert track(m, "a").enabled, "a hold keeps the samples: play resumes at once"


def test_a_jogs_dying_coast_fades_to_silence():
    d = Deck()
    d.rate, d.jog = 0.0, 0.5
    for _ in range(30):
        d.frame()
        d.block()
    assert d.head.level == 1.0
    d.jog = 0.0
    for _ in range(600):
        d.frame()
        d.block()
        assert d.head.level <= min(2 * abs(d.tr.velocity) / M.FADE_SPEED, 1.0)
    assert d.head.level == 0.0 and not d.block().any()

    m, _, f = rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio, ch.rate, ch.jog = True, 0.0, 0.5
    for k in range(20):
        m.poll(DT, k * DT)
    assert m.mixer.playing == 1                 # the jog moves the clip: heard
    ch.jog = 0.0
    tr = ch.transport
    for k in range(600):
        m.poll(DT, 1.0 + k * DT)
        if abs(tr.speed) < M.HOLD_SPEED:
            assert m.mixer.playing == 0, tr.speed
    assert 0.0 < abs(tr.speed) < M.HOLD_SPEED or tr.speed == 0.0
    assert m.mixer.playing == 0 and not opened(m, f).pull().any()


def test_a_once_clip_parked_at_its_end_is_silent():
    d = Deck(duration=1.0, loop="once")
    d.pos = d.tr.last_pos = 0.99
    d.tr.playhead = 0.99
    d.play(2)
    for _ in range(5):
        d.frame()
        out = d.block()
    assert d.tr.velocity == 0.0 and d.tr.speed == 1.0
    assert not out.any() and d.mx.playing == 0

    m, _, f = rig("shared:a.mp4")
    ch = m.channels["a"]
    ch.play_audio, ch.loop = True, 2                # once
    ch.pos = 0.99
    m.poll(DT, 0.0)
    ch.pos = 0.995                                  # (a scrub near the end, then let go)
    m.poll(DT, 0.1)
    assert m.mixer.playing == 1                     # still short of the end: heard
    for k in range(60):                             # 0.05 s of clip left: it parks
        m.poll(DT, 0.2 + k * DT)
    tr = ch.transport
    assert tr.playhead == tr.duration and tr.speed == 1.0
    assert m.mixer.playing == 0 and not opened(m, f).pull().any()


def test_reverse_and_pingpongs_way_back_are_heard():
    """The voice carries the transport's sign: a negative rate, and
    pingpong's return leg at a positive one."""
    m, _, _ = rig("shared:a.mp4", "shared:b.mp4")
    a, b = m.channels["a"], m.channels["b"]
    a.play_audio, a.rate = True, -1.0
    b.play_audio, b.loop = True, 1                  # pingpong
    b.pos = 0.999
    m.poll(DT, 0.0)
    b.pos = 0.9995
    m.poll(DT, 0.1)
    for k in range(10):                             # past the end: on the way back
        m.poll(DT, 0.2 + k * DT)
    assert b.transport.direction == -1.0 and b.transport.speed == 1.0
    assert [v.speed for v in m.mixer.voices] == [-1.0, -1.0] and m.mixer.playing == 2


def test_a_drag_of_pos_reads_at_the_speed_of_the_drag():
    """An LFO on `pos`, or a hand: the transport says the drag's speed and
    the sound reads at it, like tape under a thumb, rate 0 or not."""
    d = Deck(duration=10.0)
    d.rate = 0.0
    d.pos = d.tr.last_pos = 0.2
    d.tr.playhead = 2.0
    d.play(3)
    got = []
    for _ in range(30):
        d.pos += 0.5 * DT / 10.0                # half the clip's own speed
        d.frame()
        got.append(d.block())
    assert d.tr.velocity == pytest.approx(0.5, abs=1e-6)
    steps = np.diff(places(np.concatenate(got[3:])))
    assert np.all(np.abs(steps - 0.5) < 0.5)
    assert d.head.level == 1.0
    d.frame()                                   # it rests: rate 0 again
    d.block()
    assert d.head.level == 0.0


def test_a_small_error_slews_shut_without_a_click():
    d = Deck(duration=20.0)
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 2.0
    d.play(5)
    d.tr.playhead += 0.1                        # 100 ms: under the cut
    assert 0.1 * AUDIO_RATE < M.CUT
    got = []
    for _ in range(120):
        d.frame()
        got.append(d.block())
    steps = np.diff(places(np.concatenate(got)))
    assert steps.max() < 1.5 and steps.max() > 1.05, "it bends the pitch, and only that"
    assert steps.min() > 0.85
    err = round(d.tr.playhead * AUDIO_RATE) + N - d.head.at
    assert abs(err) <= M.DEAD + 2


def test_a_slower_audio_clock_is_held_in_sync_by_an_inaudible_bend():
    """The two clocks really differ: the frame's dt says 0.1 % more than the
    blocks moved. The head does not drift away: it settles at the edge of
    the dead band, trimmed, with no cut."""
    d = Deck(duration=20.0)
    d.play(2)
    got = []
    for _ in range(60 * 15):
        d.frame(DT * 1.001)
        got.append(d.block())
    err = round(d.tr.playhead * AUDIO_RATE) - d.head.at
    assert abs(err) < M.DEAD * 1.5 + N
    assert abs(d.head.speed - 1.001) < 0.002
    steps = np.diff(places(np.concatenate(got)))
    assert np.abs(steps).max() < 1.5, "no cut, nothing jumped"


def test_inside_the_dead_band_the_head_is_left_alone():
    d = Deck(duration=20.0)
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 2.0
    d.play(5)
    d.tr.playhead += (M.DEAD - 100) / AUDIO_RATE
    d.frame()
    d.block()
    assert d.head.speed == 1.0


@pytest.mark.parametrize("rate", [1.0, 4.0, 8.0, 15.9, -4.0])
def test_clock_jitter_is_no_error_at_any_rate(rate):
    """±1.5 ms on the frame's dt, callbacks and steps out of phase: not one
    block's speed is bent and nothing reads as a jump, even near `MAX_SPEED`,
    where a block is more than `CUT` at speed 1."""
    rng = np.random.default_rng(45)
    d = Deck(duration=600.0, track=Ramp(length=600 * AUDIO_RATE))
    d.pos = d.tr.last_pos = 0.5
    d.tr.playhead = 300.0
    d.rate = rate
    d.play(5)
    frame_at, block_at, last = 0.0, 0.3 * DT, 0.0     # two clocks, the same mean period
    for k in range(1, 1200):
        frame_at = k * DT + rng.uniform(-0.0015, 0.0015)
        while block_at < frame_at:
            d.block()
            assert d.head.speed == rate and d.head.level == 1.0
            block_at += N / AUDIO_RATE
        d.frame(frame_at - last)
        last = frame_at


def test_a_slew_against_a_slow_transport_never_stops_the_tape():
    """Rate 0.1, the head well ahead: the trim stays under the speed."""
    d = Deck(duration=20.0)
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 2.0
    d.play(3)
    d.rate = 0.1
    d.play(10)
    d.tr.playhead -= 3000 / AUDIO_RATE
    for _ in range(60):
        d.frame()
        d.block()
        assert d.head.speed >= 0.05 and d.head.level == 1.0


def test_after_a_slew_rate_1_reads_whole_samples_again():
    d = Deck(duration=20.0)
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 2.0
    d.play(5)
    d.tr.playhead += 0.1 + 0.3 / AUDIO_RATE
    d.play(240)
    assert d.head.speed == 1.0 and d.head.at == round(d.head.at)
    out = d.play(5)
    want = (d.head.at - 5 * N + np.arange(5 * N)) * SCALE
    np.testing.assert_allclose(out, want, atol=2e-8)


def test_the_error_is_measured_the_short_way_round_the_loop():
    """The transport just wrapped and the head has not: a full duration
    apart on paper, a block apart on the tape. No cut, no trim."""
    d = Deck(duration=1.0, track=Ramp(length=AUDIO_RATE))
    d.pos = d.tr.last_pos = 0.98
    d.tr.playhead = 0.98
    d.play(2)
    levels = []
    for _ in range(4):
        d.frame()
        d.block()
        levels.append((d.head.level, d.head.speed))
    assert d.tr.playhead < 0.1
    assert levels == [(1.0, 1.0)] * 4

    # The head a block ahead (one callback with no step) and across the seam
    # while the transport is not: read on through the seam, never a cut.
    d = Deck(duration=1.0, track=Ramp(length=AUDIO_RATE))
    d.pos = d.tr.last_pos = 0.94
    d.tr.playhead = 0.94
    d.play(2)
    got = [d.block()]
    levels = []
    for _ in range(4):
        d.frame()
        got.append(d.block())
        levels.append((d.head.level, d.head.speed))
    assert d.tr.playhead < 0.1
    assert levels == [(1.0, 1.0)] * 4
    p = places(np.concatenate(got))
    seam = np.flatnonzero(np.diff(p) < 0)
    assert len(seam) == 1 and p[seam[0]] == AUDIO_RATE - 1 and p[seam[0] + 1] == 0
    assert np.all(np.abs(np.delete(np.diff(p), seam) - 1.0) < 0.5), "no cut at the seam"


def test_a_far_scrub_is_one_block_crossfade_then_on_the_transport():
    d = Deck(duration=20.0)
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 2.0
    d.play(5)
    before = d.head.at
    d.pos = 0.5                                # 10 s: too far to be a drag
    d.frame()
    assert d.tr.velocity == 1.0, "a jump plays on at the rate"
    cut = d.block()
    want_old = (before + np.arange(N)) * SCALE * (1.0 - (np.arange(N) + 1.0) / N)
    want_new = (10.0 * AUDIO_RATE + np.arange(N)) * SCALE * ((np.arange(N) + 1.0) / N)
    np.testing.assert_allclose(cut, want_old + want_new, atol=1e-4)
    assert np.abs(np.diff(cut)).max() < 2 * 10.0 * AUDIO_RATE * SCALE / N + 1e-4
    out = d.play(5)
    assert np.all(np.abs(np.diff(places(out)) - 1.0) < 0.5)
    assert abs(round(d.tr.playhead * AUDIO_RATE) + N - d.head.at) <= 1


def test_a_scrub_at_rate_0_lands_silent():
    d = Deck(duration=20.0)
    d.rate = 0.0
    d.play(3)
    d.pos = 0.5
    d.frame()
    assert not d.block().any(), "a jump at rate 0: nothing to hear, it just moves"
    assert d.head.at == round(10.0 * AUDIO_RATE)


def test_play_after_a_hold_starts_on_the_transport_fading_in():
    d = Deck()
    d.pos = d.tr.last_pos = 0.1
    d.tr.playhead = 1.0
    d.play(5)
    d.play(10, rate=0.0)
    held = round(d.tr.playhead * AUDIO_RATE)
    d.rate = 1.0
    d.frame()
    first = d.block()
    assert abs(first[0]) < first[-1] / 20 and d.head.level == 1.0
    assert d.head.at == round(held + DT * AUDIO_RATE) + N, "on the transport, at speed at once"


def test_reverse_through_zero_is_a_turn_not_a_click():
    d = Deck()
    d.pos = d.tr.last_pos = 0.5
    d.tr.playhead = 5.0
    d.play(5)
    d.rate = -1.0
    d.frame()
    turn = places(d.block())
    assert np.abs(np.diff(turn)).max() < 1.5
    assert turn[-1] < turn[N // 2], "over by the block's end: the head goes back"


def test_a_rate_change_glides_inside_one_block():
    d = Deck()
    d.play(10)
    d.rate = 2.0
    d.frame()
    glide = np.diff(places(d.block()))
    assert 0.9 < glide[0] < 1.2 and 1.8 < glide[-1] < 2.1
    assert np.all(np.diff(glide) > -0.5), "the speed rises, it does not step"


def test_a_stuck_frame_thread_is_ridden_through_then_faded():
    d = Deck(duration=20.0)
    d.play(5)
    d.frame()
    got = []
    for _ in range(int(M.STALE_S * AUDIO_RATE / N) - 2):
        got.append(d.block())
    steps = np.diff(places(np.concatenate(got)))
    assert np.all(np.abs(steps - 1.0) < 0.5), "a hitch is ridden through on the head"
    d.block()
    d.block()
    d.block()
    assert d.head.level == 0.0 and not d.block().any()
    d.frame(M.STALE_S)                         # it comes back: on the transport, fading in
    d.block()
    assert abs(round(d.tr.playhead * AUDIO_RATE) + N - d.head.at) <= N
    assert d.head.level == 1.0


def test_two_transports_on_one_track_read_apart_and_a_new_voice_fades_in():
    t = Ramp()
    a, b = Transport(10.0), Transport(10.0)
    a.playhead, b.playhead = 1.0, 5.0
    mx = M.Mixer(make=Factory())
    out = np.zeros((N, 2), np.float32)
    for _ in range(3):
        mx.feed((M.Voice(t, a.playhead, 1.0, 1.0, 0.0, a),
                 M.Voice(t, b.playhead, 1.0, 1.0, 0.0, b)), asked=False)
        mx._callback(out, N, None, None)
        a.playhead += DT
        b.playhead += DT
    heads = [h for _, h in mx._live]
    assert heads[0] is not heads[1]
    assert heads[1].at - heads[0].at == pytest.approx(4.0 * AUDIO_RATE)
