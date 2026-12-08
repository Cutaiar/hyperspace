"""Two `Deck`s over one media mixer and one analyzer, the off-air deck's, shared by the
mix-listening tests."""

from __future__ import annotations

from functools import cache
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.audio_mix import HZ, Sine
from support.media_channels import EIGHT, Here
from support.media_mixer import DT, Factory, VideoOpener
from support.undo import boot

from hyperspace import app, lfo, undo
from hyperspace.analysis import FFT_SIZE, Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.audio import AudioEngine
from hyperspace.deck import Deck, MetaController
from hyperspace.media import mixer as M
from hyperspace.media.channels import Channels, MediaSources
from hyperspace.media.video import AUDIO_RATE
from hyperspace.routing import Binding

TARGET = "shape.1.bright"   # what the route off air moves
ON_AIR_VIDEO, OFF_AIR_VIDEO = "shared:on.mp4", "shared:off.mp4"
BLOCKS_A_FRAME = max(1, round(AUDIO_RATE * DT / M.BLOCK))  # the sound card keeps the transport's pace


@cache
def _lane_of_the_tone() -> int:
    """The band `Sine`'s tone lands in, asked of an analyzer of its own: a table takes one
    route to a param, so the test's one route has to be on the lane that will move."""
    an = Analyser(AUDIO_RATE)
    probe = Analyzer(an)
    tone = 0.5 * np.sin(2 * np.pi * HZ * np.arange(FFT_SIZE) / AUDIO_RATE)
    for _ in range(30):
        an.feed(tone.astype(np.float32))
        probe.step(DT)
    return int(np.argmax(probe.lanes[: probe.n]))


@pytest.fixture()
def road(tmp_path, fake_sd):
    """Two `Deck`s as `app.main` makes them, each with its own channels over the one
    media sources and the one analyzer, listening to the mix. Each `Deck` has one video
    with its own soundtrack; neither's sound is on yet. The `Deck` off air holds the
    analyzer and one route on its lanes."""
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
    engine = AudioEngine(AUDIO_RATE)
    engine.on_air = lambda: meta.on_air.analyzer_owner
    engine.add_analyzer("analyzer", "audio", owner=two.analyzer_owner)
    assert engine.start_mix(first.live_mixer())
    t = NS(now=1.0)

    def step(n: int = 30) -> None:
        """`n` frames in the app's order: the channels, the blocks the sound card pulls,
        the analyzer, its lanes published to its `Deck`'s routes."""
        for _ in range(n):
            t.now += DT
            io.poll(DT, t.now)
            for s in streams.made:
                for _block in range(BLOCKS_A_FRAME):
                    s.pull()
            engine.step(DT)
            engine.publish()
            for deck in (one, two):
                deck.router.modulate(DT, t.now)
                deck.reg.apply()

    two.table.add(Binding(f"lane@analyzer:{_lane_of_the_tone()}", TARGET, "push", 0.5))
    yield NS(one=one, two=two, meta=meta, first=first, second=second, engine=engine,
             step=step, streams=streams, r=r)
    sources.mixer.close()
    undo.install(None)


def others(reg) -> dict:
    """Every param's value on a `Deck` but the route's target and the panel's own."""
    return {p.id: repr(p.value) for p in reg if p.id != TARGET and p.group != "ui"}


def lanes(engine) -> float:
    (lst,) = engine.every()
    chain = lst.chain
    return float(np.max(chain.lanes[: chain.n]))


def window(engine) -> np.ndarray:
    """The samples the analyzer's channel of the ``audio`` source holds; zeros
    before it has one."""
    c = engine.channels.get(("audio", 1))
    return np.zeros(FFT_SIZE) if c is None else c.an._buf
