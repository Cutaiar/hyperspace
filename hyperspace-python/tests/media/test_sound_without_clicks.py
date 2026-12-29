"""Levels glide: fades at voices, windows, loop seams and track ends.

Deterministic, no audio device and no threads: the voices come from a real
`Transport`, stepped here, and the blocks are pulled through the callback by
hand. The soundtrack is a ramp, each sample's value its own place in the
clip, so what comes out is the read head and a click is a slope that moved."""

import numpy as np
import pytest
from support.media_mixer import Factory

from hyperspace.media import mixer as M
from hyperspace.media.transport import Transport
from hyperspace.media.video import AUDIO_RATE, AUDIO_WINDOW_S, Soundtrack, _Window

DT = 1 / 60
N = M.BLOCK
SCALE = 1e-6            # a ramp's value per sample: 1e6 samples before it clips (21 s)
LIMIT = 2.5e-4          # the ramp is at most 0.048 + a fade's slope: a hard step is 0.048


class Ramp:
    """Sample `i` is `i x SCALE` on both sides, for i in `span`, else zeros."""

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


def hard_step(out):
    """The largest sample-to-sample move: a ramp's slope, or a fade's over a
    block (0.1 of value over 800 samples is 1.25e-4), or a click."""
    return np.abs(np.diff(out)).max()


def _ramp_data(start, n):
    v = (start + np.arange(n, dtype=np.float64)) * SCALE
    return np.stack([v, v], axis=1).astype(np.float32)


def test_a_gain_move_glides_across_a_block():
    d = Deck()
    d.pos = d.tr.last_pos = 0.5
    d.tr.playhead = 5.0
    d.play(3)
    d.gain = 0.5
    d.frame()
    out = d.block()
    assert np.abs(out[1:] / out[:-1] - 1.0).max() < 0.01, "no step in the level"
    assert out[-1] == pytest.approx(0.5 * (out[0] + (N - 1) * SCALE * 0.5), rel=0.01)
    assert d.head.level == 0.5


def test_a_voice_turned_off_fades_in_one_block_and_is_let_go():
    d = Deck()
    d.pos = d.tr.last_pos = 0.5
    d.tr.playhead = 5.0
    d.play(3)
    d.mx._stream = object()                     # (a stream is there to play the fade)
    d.mx.feed((), asked=False)
    assert d.mx.voices == () and len(d.mx._live) == 1, "one more block, to fade out"
    out = np.zeros((N, 2), np.float32)
    d.mx._callback(out, N, None, None)
    assert out[0, 0] > 0.0 and out[-1, 0] == 0.0
    d.mx.feed((), asked=False)
    assert d.mx._live == () and d.mx._heads == {}, "and nothing is kept"


def test_a_block_outside_the_held_window_fades_out_and_back_in():
    """A longer track has let the head go: zeros for one decode, no click at
    the window's arrival, and the head has kept up meanwhile."""
    D = 1.0
    st = Soundtrack("nothing.mov")
    length = AUDIO_RATE
    st._win = _Window(0, _ramp_data(0, round(0.5 * length)))     # the window: the first half
    d = Deck(duration=D, track=st)
    d.pos = d.tr.last_pos = 0.25
    d.tr.playhead = 0.25
    d.play(3)
    assert d.head.level == 1.0
    st._win = _Window(round(0.6 * length), _ramp_data(round(0.6 * length), round(0.4 * length)))
    # the head is at 0.25: now outside what is held
    d.frame()
    out = d.block()
    assert d.head.level == 0.0 and out[-1] == 0.0
    silent = d.play(5)
    assert not silent.any(), "a block outside the window is zeros"
    assert d.mx.errors == 0
    st._win = _Window(0, _ramp_data(0, length))                  # the decode lands
    d.frame()
    back = d.block()
    assert d.head.level == 1.0
    assert abs(back[0]) < abs(back[-1]) / 20, "it fades back in, on the transport"
    assert abs(round(d.tr.playhead * AUDIO_RATE) + N - d.head.at) <= N


def test_a_voice_with_nothing_to_hear_yet_reads_nothing_and_keeps_up():
    d = Deck(track=Ramp(length=AUDIO_RATE, start=100 * AUDIO_RATE))
    d.play(10)
    assert d.track.reads == [] and d.head.level == 0.0
    assert d.head.at == round(d.tr.playhead * AUDIO_RATE), "it sits on the transport"


@pytest.mark.parametrize("case", ["forward", "reverse", "whole_track"])
def test_a_loop_wrap_reads_straight_through_the_seam(case):
    """No jump, no gap, the head modulo the loop: a clip's last sample is
    followed by its first (or, reversed, the other way), and a track held
    whole wraps on what it holds with no decode."""
    if case == "forward":
        d = Deck(duration=1.0, track=Ramp(length=AUDIO_RATE))
        d.play(2)
        p = places(d.play(70))                      # 1.17 s of a 1 s clip: one wrap
        seam = np.flatnonzero(np.diff(p) < 0)
        assert len(seam) == 1
        assert p[seam[0]] == AUDIO_RATE - 1 and p[seam[0] + 1] == 0
        steps = np.delete(np.diff(p), seam)
        assert np.all(np.abs(steps - 1.0) < 0.5)
        assert d.mx.errors == 0
    elif case == "reverse":
        d = Deck(duration=1.0, track=Ramp(length=AUDIO_RATE))
        d.pos = d.tr.last_pos = 0.1
        d.tr.playhead = 0.1
        d.rate = -1.0
        d.play(2)
        got = [d.play(1) for _ in range(20)]
        p = places(np.concatenate(got))
        seam = np.flatnonzero(np.diff(p) > 0)
        assert len(seam) == 1
        assert p[seam[0]] <= 1 and p[seam[0] + 1] >= AUDIO_RATE - 2
    else:
        st = Soundtrack("nothing.mov")
        length = AUDIO_RATE
        st._win = _Window(0, _ramp_data(0, length))
        st.duration, st.whole = 1.0, True
        assert st.duration <= AUDIO_WINDOW_S
        d = Deck(duration=1.0, track=st)
        d.pos = d.tr.last_pos = 0.9
        d.tr.playhead = 0.9
        d.play(2)
        p = places(d.play(20))
        assert p.min() == 0 and p.max() == length - 1, "over the seam, nothing lost"
        assert d.head.level == 1.0 and d.mx.errors == 0


def test_a_track_a_few_ms_short_of_the_loop_is_bridged_at_full_level():
    """A mux mismatch: AAC ending 5 ms before the picture. No dip at the wrap,
    the gap a line from the last sample to the first, and still on time."""
    short = AUDIO_RATE - 240
    d = Deck(duration=1.0, track=Ramp(length=short))
    d.play(2)
    levels, got = [], []
    for _ in range(70):
        d.frame()
        got.append(d.block())
        levels.append(d.head.level)
    assert set(levels) == {1.0}, "no dip on the loop"
    p = places(np.concatenate(got))
    seam = np.flatnonzero(np.diff(p) < 0)
    assert len(seam) >= 1 and hard_step(np.concatenate(got)) < 3e-4, "a line, not a click"
    top = np.argmax(p)
    assert p[top] == short - 1
    assert np.all(np.diff(p[top:top + 241]) < 0), "down the line over the gap"
    assert np.all(p[top + 241:top + 300] == np.arange(59)), "then the track's first samples"
    assert abs(round(d.tr.playhead * AUDIO_RATE) + N - d.head.at) <= 1


def test_a_track_far_shorter_than_its_loop_fades_out_and_back():
    d = Deck(duration=1.0, track=Ramp(length=round(0.8 * AUDIO_RATE)))
    d.play(2)
    out = d.play(150)
    assert hard_step(out) < LIMIT and (out == 0.0).sum() >= 0.2 * AUDIO_RATE - 2 * N


def test_a_track_past_the_picture_is_cut_at_the_pictures_end():
    d = Deck(duration=1.0, track=Ramp(length=2 * AUDIO_RATE))
    d.play(2)
    p = places(d.play(70))
    assert p.max() == AUDIO_RATE - 1 and p.min() == 0


def test_a_once_clip_running_out_of_track_fades_while_it_has_samples():
    d = Deck(duration=1.0, track=Ramp(length=AUDIO_RATE), loop="once")
    d.play(2)
    out = d.play(70)
    assert out[-1] == 0.0 and out.max() > 0.04
    assert hard_step(out) < LIMIT, "no step at the end of the track"


def test_a_pingpong_bounce_at_the_track_end_has_no_step():
    d = Deck(duration=1.0, track=Ramp(length=AUDIO_RATE), loop="pingpong")
    d.play(2)
    assert hard_step(d.play(150)) < LIMIT
