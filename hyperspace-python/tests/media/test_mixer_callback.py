"""The audio callback never blocks, never raises, sums and clips, and feeds
the analyzer. No audio device and no threads: the blocks are pulled through
the callback by hand. Where a voice's level matters the soundtrack is a
ramp, each sample's value its own place in the clip, so what comes out is
the read head."""

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.allocations import peaks
from support.media_mixer import DT, Factory, FakeTrack, opened, rig, track

from hyperspace.media import mixer as M
from hyperspace.media.transport import Transport
from hyperspace.media.video import AUDIO_RATE, Soundtrack, _Window

N = M.BLOCK
SCALE = 1e-6            # a ramp's value per sample: 1e6 samples before it clips (21 s)


def warm(s):
    """One block pulled: a new voice's fade-in, so the next is at its level."""
    s.pull()
    return s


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


def _ramp_data(start, n):
    v = (start + np.arange(n, dtype=np.float64)) * SCALE
    return np.stack([v, v], axis=1).astype(np.float32)


def test_the_callback_sums_each_heard_channel_at_its_gain():
    m, _, f = rig("shared:a.mp4", "shared:b.mp4", "shared:c.mp4",
                  values={"shared:a.mp4": 0.2, "shared:b.mp4": 0.3, "shared:c.mp4": 0.9})
    a, b, c = (m.channels[k] for k in "abc")
    a.play_audio, a.gain = True, 0.5
    b.play_audio = True
    c.gain = 1.0                              # c's sound is off: never read
    m.poll(DT, 0.0)
    s = opened(m, f)
    assert s.kw["samplerate"] == AUDIO_RATE and s.kw["channels"] == 2 and s.started
    out = warm(s).pull()
    assert out.dtype == np.float32 and out.shape == (M.BLOCK, 2)
    assert np.allclose(out, 0.2 * 0.5 + 0.3)
    for ch in (a, b):
        at = round(ch.transport.playhead * AUDIO_RATE)
        assert ch.source.audio.reads == [(at, M.BLOCK), (at + M.BLOCK, M.BLOCK)]
    assert track(m, "c").reads == [] and not track(m, "c").enabled


def test_the_sum_is_clipped_at_the_ceiling():
    m, _, f = rig("shared:a.mp4", "shared:b.mp4",
                  values={"shared:a.mp4": 0.8, "shared:b.mp4": 0.7})
    for c in "ab":
        m.channels[c].play_audio = True
    m.poll(DT, 0.0)
    assert np.allclose(warm(opened(m, f)).pull(), M.CEILING)


def test_no_voice_is_silence():
    m, _, f = rig("shared:a.mp4")
    m.channels["a"].play_audio = True
    m.poll(DT, 0.0)
    s = opened(m, f)
    m.channels["a"].play_audio = False
    m.poll(DT, 0.1)
    assert not s.pull().any(), "never heard: nothing to fade out"


def test_a_voice_whose_read_raises_is_silence_counted_once():
    m, _, f = rig("shared:a.mp4", "shared:b.mp4", raises=("shared:a.mp4",),
                  values={"shared:b.mp4": 0.5})
    for c in "ab":
        m.channels[c].play_audio = True
    m.poll(DT, 0.0)
    out = warm(opened(m, f)).pull()
    assert np.allclose(out, 0.5) and m.mixer.errors == 2      # one a block

    class Bad(Ramp):
        def read(self, at, n, out=None):
            raise RuntimeError("bad read")

    d = Deck(track=Bad())
    d.mx._stream = object()
    d.frame()
    d.head.level = 1.0                          # it was sounding when it broke
    d.block()
    assert d.mx.errors == 1 and d.head.level == 0.0
    d.mx.feed((), asked=False)
    assert d.mx._live == () and d.mx._heads == {}, "nothing pinned"


def test_a_read_error_is_counted_but_only_a_failed_stream_warns():
    # not at the top: `peaks` imports this file in a child, which needs no surface
    from hyperspace.surface import media as surface_media

    m, _, f = rig("shared:a.mp4", raises=("shared:a.mp4",))
    m.channels["a"].play_audio = True
    m.poll(DT, 0.0)
    opened(m, f).pull()
    api = NS(deck_of=lambda by: NS(reg=NS(media=m)))      # the media sound read, on m's deck
    said = surface_media.sound(api, None)
    assert "1 read errors" in said["line"] and not said["failed"] and not m.mixer.failed
    m.mixer.state = "error: OSError: gone"
    assert surface_media.sound(api, None)["failed"] is True


def test_a_wrong_shape_or_a_broken_voice_list_is_a_silent_block():
    mx = M.Mixer(make=Factory())

    class Short(FakeTrack):
        def read(self, at, n, out=None):
            return np.zeros((n - 1, 2), np.float32)

    mx.feed(((Short(), 0.0, 1.0),), asked=False)
    out = np.ones((8, 2), np.float32)
    mx._callback(out, 8, None, None)
    assert not out.any() and mx.errors == 1
    mx._live = (("not a voice",),)
    out[:] = 1
    mx._callback(out, 8, None, None)            # anything else wrong: silence
    assert not out.any()


@pytest.mark.parametrize("case", ["an absurd velocity", "a 50 ms loop at rate 4"])
def test_an_extreme_rate_or_a_tiny_loop_never_reads_past_the_block(case):
    if case == "an absurd velocity":
        d = Deck()
        d.tr.velocity = 400.0
        d.feed()
        d.block()
        assert d.head.speed == M.MAX_SPEED
        assert max(n for _, n in d.track.reads) <= len(d.mx._src)
        assert d.mx.errors == 0
    else:
        d = Deck(duration=0.05, track=Ramp(length=round(0.05 * AUDIO_RATE)))
        d.rate = 4.0
        d.play(3)
        assert d.mx.errors == 0
        p = places(d.play(1))
        assert p.min() >= 0 and p.max() < 0.05 * AUDIO_RATE


def _warm_callback(probe, short):
    """Rate 1.37 with a wrap in the block and a gain moving: the worst of
    it, and with a seam to bridge (`short`). A real `Soundtrack`: the fake
    allocates."""
    st = Soundtrack("nothing.mov")
    st._win = _Window(0, _ramp_data(0, AUDIO_RATE - short))
    st.whole = True
    d = Deck(duration=1.0, track=st)
    d.rate = 1.37
    d.play(10)
    out = np.zeros((N, 2), np.float32)
    for k in range(200):
        d.gain = 0.5 + 0.5 * (k % 2)
        if k % 3 == 0:
            d.frame()               # (the frame thread's own, not the callback's)
        probe(f"block {k}", lambda: d.mx._callback(out, N, None, None), 2 * N)
    big = np.zeros((512, 2), np.float32)
    d.mx._callback(big, 512, None, None)        # a block of another size: warmed once
    for k in range(20):
        probe(f"512-frame block {k}", lambda: d.mx._callback(big, 512, None, None), 2 * 512)
    if d.mx.errors:
        raise AssertionError(f"{d.mx.errors} read errors")


def _allocates_per_block(probe, kind):
    """A stand-in callback that allocates what a real one must not: a list,
    or a numpy temporary made and freed within one statement."""
    out = np.zeros((N, 2), np.float32)
    mix = np.zeros((N, 2), np.float32)

    def callback():
        if kind == "list":
            scratch = [0.5] * N
            out[0, 0] = scratch[-1]
        else:
            out[:] = mix * 0.5

    callback()
    probe("block", callback, 2 * N)


def over(records):
    """What reached its limit: the first such call by name and where it
    allocated, then how many more and their largest peak. Empty if none."""
    hit = [r for r in records if r["peak"] >= r["limit"]]
    if not hit:
        return ""
    said = [f"{hit[0]['label']}: {hit[0]['peak']} bytes (limit {hit[0]['limit']})", *hit[0]["where"]]
    if len(hit) > 1:
        said.append(f"and {len(hit) - 1} more, up to {max(r['peak'] for r in hit[1:])} bytes")
    return "\n".join(said)


@pytest.mark.parametrize("short", [0, 240])
def test_the_callback_allocates_nothing_once_warm(short):
    """Each warm block's peak, under a limit a quarter of one block's array
    (N stereo float32 frames is N x 8 bytes): every array the callback
    touches is kept, and python's small objects (a float, a view) come and
    go. The blocks run in a child interpreter with only its main thread
    (`support.allocations`), because tracemalloc's peak counts every
    thread's allocations, and a snapshot filtered to the callback's frames
    would miss a block built and freed inside it."""
    records = peaks(__name__, "_warm_callback", short=short)
    assert len(records) == 220
    assert not over(records), over(records)


@pytest.mark.parametrize(("kind", "line"), [("list", "scratch = [0.5] * N"),
                                            ("temporary", "out[:] = mix * 0.5")])
def test_an_allocation_in_the_callback_is_caught_and_named(kind, line):
    said = over(peaks(__name__, "_allocates_per_block", kind=kind))
    assert said.startswith("block: ") and line in said, said
    assert int(said.splitlines()[1].split()[2]) >= N * 8, said


def test_the_mix_lands_in_the_analyzers_ring_as_heard():
    """Rate 2: the block in the ring is the block out, and a hold pushes
    zeros so the bands decay."""

    class Ring:
        def __init__(self):
            self.got = []

        def push(self, mono):
            self.got.append(mono.copy())

    d = Deck()
    ring = Ring()
    d.mx.listen(ring)
    d.rate = 2.0
    d.play(3)
    ring.got.clear()
    d.frame()
    out = d.block()
    np.testing.assert_allclose(ring.got[-1], out, atol=1e-7)
    assert np.abs(np.diff(places(out)) - 2.0).max() < 0.5
    d.rate = 0.0
    d.play(2)
    assert not ring.got[-1].any()
