"""A deck's own analyzers: added by the deck, run by the one engine, read by
that deck's rows alone. Deck 1's ``lane@bass`` never reaches deck 2's rows,
a deck's own ``lane@<id>`` shadows the environment's for that deck only, and
the desk controls the on-air deck's analyzer."""

import numpy as np
import pytest
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace.audio import ENV, Bus
from hyperspace.routing import Binding

DT = 1 / 60
BLOCK = 800
RATE = 48_000.0
TARGET = "shape.1.bright"


@pytest.fixture()
def decks(tmp_path):
    """Two decks over one engine and one set of sources, as the app has them,
    and a four-channel bus ``desk`` the analyzers listen to."""
    x = _pointed(boot(tmp_path / "home"))
    x.audio = x.r.audio
    x.bus = Bus(4, RATE)
    x.audio.attach_bus("desk", x.bus)
    x.k = 0
    return x


def _route(deck, source: str = "lane@bass:0") -> None:
    deck.table.set_routes([*deck.table.routes(), Binding(source, TARGET, "push", 1.0)])


def _frames(x, n: int, **tones) -> None:
    """`n` frames in app.frame's order: the engine steps and publishes, then
    each deck's pass runs. ``c<n>=hz``: a tone on channel n."""
    for _ in range(n):
        block = np.zeros((BLOCK, x.bus.channels))
        t = (np.arange(BLOCK) + x.k * BLOCK) / RATE
        for name, hz in tones.items():
            block[:, int(name[1:]) - 1] = 0.4 * np.sin(2 * np.pi * hz * t)
        x.k += 1
        x.bus.push(block)
        x.audio.step(DT)
        x.audio.publish(x.one.sources)
        for d in (x.one, x.two):
            d.router.modulate(DT)
            d.reg.apply()


def _moved(deck, base: float) -> float:
    return abs(float(deck.reg.get(TARGET).value) - base)


def _hz(lst) -> float:
    return float(lst.chain.spec[0].f)


def test_each_deck_holds_its_own_bass_and_reads_only_its_own(decks):
    x = decks
    a = x.one.add_analyzer("bass", "desk", [1])
    b = x.two.add_analyzer("bass", "desk", [2])
    assert a is not b and x.one.analyzers() == [a] and x.two.analyzers() == [b]
    for d in (x.one, x.two):
        _route(d)
    base = float(x.one.reg.get(TARGET).value), float(x.two.reg.get(TARGET).value)
    _frames(x, 40, c1=_hz(a))
    assert _moved(x.one, base[0]) > 0.05
    assert _moved(x.two, base[1]) == 0.0
    assert x.one.router.feeds["lane@bass"].max() > 0.2
    assert x.two.router.feeds["lane@bass"].max() == 0.0
    assert "lane@bass" not in x.one.sources.feeds          # never the shared sources


def test_deck_ones_analyzer_never_reaches_deck_twos_rows(decks):
    x = decks
    a = x.one.add_analyzer("bass", "desk", [1])
    _route(x.two)                                   # deck 2 reads a lane@bass it doesn't have
    base = float(x.two.reg.get(TARGET).value)
    _frames(x, 40, c1=_hz(a))
    assert x.one.router.feeds["lane@bass"].max() > 0.2
    assert x.two.router.feeds.get("lane@bass") is None and "lane@bass" not in x.two.router.labels
    assert _moved(x.two, base) == 0.0


def test_a_decks_own_lane_shadows_the_environments_for_that_deck_only(decks):
    x = decks
    x.audio.add_analyzer("bass", "desk", [3])       # the environment's, an analyzer device's
    own = x.one.add_analyzer("bass", "desk", [1])
    _frames(x, 40, c3=_hz(own))
    assert x.one.router.feeds["lane@bass"].max() == 0.0     # its own, on silent channel 1
    assert x.two.router.feeds["lane@bass"].max() > 0.2      # the environment's
    x.one.drop_analyzer("bass")
    assert x.one.router.feeds["lane@bass"] is x.one.sources.feeds["lane@bass"]


def test_a_patch_unloading_drops_every_analyzer_of_its_deck(decks):
    x = decks
    x.one.add_analyzer("bass", "desk", [1])
    x.one.add_analyzer("kick", "desk", [2])
    keep = x.two.add_analyzer("bass", "desk", [1])
    _frames(x, 2)
    x.one.drop_analyzers()
    assert x.one.analyzers() == [] and x.two.analyzers() == [keep]
    assert "lane@kick" not in x.one.router.lanes.feeds
    assert "lane@bass" in x.two.router.lanes.feeds


def test_deck_two_beside_deck_one_runs_on_the_same_engine(decks):
    assert decks.two.audio is decks.one.audio is decks.audio


def test_the_desk_controls_the_on_air_decks_analyzer(decks):
    x = decks
    env = x.audio.controls()
    assert env is not None and env.owner == ENV       # boot's: the environment's `analyzer`
    bass = x.two.add_analyzer("bass", "desk", [1])
    assert x.audio.controls() is env                  # deck 2 is off air
    x.meta._go_on_air(x.two)
    assert x.audio.controls() is bass
    assert x.audio.__dict__["_controlled"] is bass    # its params were rebuilt with it
    x.meta._go_on_air(x.one)
    assert x.audio.controls() is env


def test_a_deck_with_no_engine_refuses_an_analyzer(decks):
    x = decks
    x.two.audio = None
    with pytest.raises(ValueError, match="no audio engine"):
        x.two.add_analyzer("bass", "desk", [1])
    assert x.two.analyzers() == []
