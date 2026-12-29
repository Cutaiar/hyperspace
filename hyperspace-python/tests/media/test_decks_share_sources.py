"""Two decks over one set of sources: each source is read once a frame
however many decks ask, and sound comes only from the deck on air."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.audio import fake_sd  # noqa: F401 — the fixture
from support.media_channels import EIGHT, FakeOpener, Here
from support.media_mixer import DT, Factory, VideoOpener
from support.undo import boot

from hyperspace import app, lfo, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.media import mixer as M
from hyperspace.media.channels import Channels, MediaSources, NoResolver
from hyperspace.media.frame import MediaFrame
from hyperspace.media.video import AUDIO_RATE

ON_AIR_VIDEO, OFF_AIR_VIDEO = "shared:on.mp4", "shared:off.mp4"
BLOCKS_A_FRAME = max(1, round(AUDIO_RATE * DT / M.BLOCK))  # the sound card keeps the transport's pace


def state(*files, **kw):
    op = FakeOpener(**kw)
    return Channels(Here(*files), opener=op, letters=EIGHT), op


def test_a_gl_poll_source_hands_its_gpu_frame_to_the_channel():
    m, _ = state("syphon:app/s")
    m.resolver.feeds["syphon:app/s"] = object()
    m.assign("a", 0, "syphon:app/s")
    m.poll(1 / 60, 0.0)
    src = m.channels["a"].source
    gpu = MediaFrame(None, 0.0, 1, texture=7, tex_size=(4, 4))
    src.gl_poll = lambda: gpu
    assert m.frame("a") is gpu


class Counting:
    """A source that makes a new frame for every `latest` and every `gl_poll`."""

    def __init__(self, gl=False):
        self.reads = 0
        if gl:
            self.gl_poll = self._read

    def _read(self):
        self.reads += 1
        return MediaFrame(None, 0.0, self.reads, texture=1, tex_size=(2, 2))

    def latest(self):
        return self._read()


@pytest.mark.parametrize("gl", [False, True], ids=["latest", "gl_poll"])
def test_a_source_is_read_once_a_frame_however_many_ask(gl):
    sources = MediaSources(Here())
    src = Counting(gl)
    one, two = Channels(sources=sources, letters=EIGHT), Channels(sources=sources, letters=EIGHT)
    one.channels["a"].source = two.channels["a"].source = src

    first, second = one.frame("a"), two.frame("a")      # before any begin_frame: fresh reads
    assert first is not second and src.reads == 2

    sources.begin_frame()
    first, second = one.frame("a"), two.frame("a")
    assert first is second and src.reads == 3
    assert sources.read(src) is first and src.reads == 3

    sources.begin_frame()                                # the next frame reads again
    assert one.frame("a") is not first and src.reads == 4


def test_two_decks_share_the_sources_and_mixer_but_not_their_channels():
    a = Channels(resolver=NoResolver(), letters=EIGHT)
    b = Channels(sources=a.sources, letters=EIGHT)
    assert isinstance(a.sources, MediaSources) and b.sources is a.sources
    assert b.resolver is a.resolver and b.live_mixer() is a.live_mixer()
    assert b.closer is a.closer and b.opener is a.opener
    assert b.channels["a"] is not a.channels["a"]
    a.channels["a"].slot = 3.0
    assert b.channels["a"].slot == 0.0


@pytest.fixture()
def road(tmp_path, fake_sd):  # noqa: F811
    """Two `Deck`s as `app.main` makes them, each with its own channels over the one
    media sources, listening to the mix. Each has one video with its own soundtrack."""
    from support.analyzer import engine as analyzer_engine
    from support.audio_mix import Sine

    r = boot(tmp_path / "home")
    sources = MediaSources(Here(ON_AIR_VIDEO, OFF_AIR_VIDEO), opener=VideoOpener())
    streams = Factory()
    sources.mixer = M.Mixer(make=streams)
    first, second = Channels(sources=sources, letters=EIGHT), Channels(sources=sources, letters=EIGHT)
    one = Deck.beside(r.deck, media=first, lfos=lfo.LFOs(seed=1))
    two = Deck.beside(r.deck, media=second, lfos=lfo.LFOs(seed=1))
    meta = MetaController(one, two, mix=r.mix)
    io = app.MediaIO(NS(stop=lambda: None), first)
    io.seat(meta)
    first.assign("a", 0, ON_AIR_VIDEO)
    second.assign("a", 0, OFF_AIR_VIDEO)
    io.poll(DT, 0.0)                                         # the sources open
    first.channels["a"].source.audio = Sine(0.5)
    second.channels["a"].source.audio = Sine(0.5)
    engine, _ = analyzer_engine()
    assert engine.start_mix(first.live_mixer())
    t = NS(now=1.0)

    def step(n: int = 30) -> None:
        """`n` frames in the app's order: the channels, the blocks the sound card
        pulls, the analyzer, its lanes published to each `Deck`'s routes."""
        for _ in range(n):
            t.now += DT
            io.poll(DT, t.now)
            for s in streams.made:
                for _block in range(BLOCKS_A_FRAME):
                    s.pull()
            engine.step(DT)
            for deck in (one, two):
                engine.publish(deck.router.sources)
                deck.router.modulate(DT, t.now)
                deck.reg.apply()

    yield NS(one=one, two=two, meta=meta, first=first, second=second, engine=engine,
             step=step, streams=streams, r=r)
    sources.mixer.close()
    undo.install(None)


def test_only_the_deck_on_air_is_heard_and_the_sound_follows_the_fader(road):
    road.first.channels["a"].play_audio = True
    road.second.channels["a"].play_audio = True
    road.step(5)
    assert road.first.channels["a"].heard is not None and road.second.channels["a"].heard is None
    road.r.mix.xfade = 1.0                                   # the real fader, past the middle
    assert road.meta.follow_fader() and road.meta.on_air is road.two
    road.step(5)
    assert road.second.channels["a"].heard is not None and road.first.channels["a"].heard is None


def test_drop_sources_hands_every_source_to_the_closer_and_opens_none_again():
    m, op = state("shared:x.png", "shared:y.png", thread=True)
    for c in "abc":
        m.assign(c, 0, "shared:x.png")
    m.assign("d", 0, "shared:y.png")
    m.poll(1 / 60, 0.0)
    assert op.opens == 4 and all(m.channels[c].source for c in "abcd")
    m.drop_sources()
    assert m.drain(2.0)
    assert op.closes == 4 and m.closer.done == 4
    assert all(ch.source is None for ch in m.channels.values())
    m.poll(1 / 60, 0.1)                                      # a poll after it opens nothing
    assert op.opens == 4
