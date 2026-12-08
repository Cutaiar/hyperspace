"""The engine holds analyzers by owner, each deck's lane layer. Two owners
may each hold one id with their own settings and trackers; a deck's lanes go
into its own lane layer; each tapped channel is still transformed once a
frame whoever taps it; a deck's new analyzer starts warm from a running twin;
the desk controls the on-air deck's analyzer, and none while that deck holds
none."""

import numpy as np
import pytest

from hyperspace.audio import AudioEngine, Bus
from hyperspace.bands import CEIL
from hyperspace.routing_sources import LaneLayer

RATE = 48_000.0
DT = 1 / 60
BLOCK = 800


def _tone(hz: float, n: int = BLOCK, k: int = 0, amp: float = 0.4) -> np.ndarray:
    t = (np.arange(n) + k * n) / RATE
    return amp * np.sin(2 * np.pi * hz * t)


def _rig(channels: int = 4):
    eng = AudioEngine(RATE)
    bus = Bus(channels, RATE)
    eng.attach_bus("desk", bus)
    return eng, bus


def _push(bus, k: int, **tones) -> None:
    """One block into `bus`: channel ``c<n>`` gets a tone at the given Hz."""
    block = np.zeros((BLOCK, bus.channels))
    for name, hz in tones.items():
        block[:, int(name[1:]) - 1] = _tone(hz, k=k)
    bus.push(block)


def test_two_owners_each_hold_one_id_with_their_own_settings():
    eng, _bus = _rig()
    one, two, three = LaneLayer(), LaneLayer(), LaneLayer()
    a = eng.add_analyzer("bass", "desk", [1], owner=one)
    b = eng.add_analyzer("bass", "desk", [2], owner=two)
    c = eng.add_analyzer("bass", "desk", [3], owner=three)
    assert len({id(a), id(b), id(c)}) == 3
    assert eng.analyzer("bass", one) is a and eng.analyzer("bass", two) is b
    assert eng.analyzer("bass", three) is c
    a.chain.dyn = 0.25
    a.chain.params[0].atk = 0.5
    assert b.chain.dyn == c.chain.dyn == 1.0
    assert b.chain.params[0] is not a.chain.params[0]
    assert a.owner is one and c.owner is three
    assert eng.listed(one) == [a] and eng.listed(LaneLayer()) == []
    assert eng.every() == [a, b, c]


def test_a_decks_lanes_go_to_its_own_layer():
    eng, bus = _rig()
    one, two, three = LaneLayer(), LaneLayer(), LaneLayer()
    eng.add_analyzer("bass", "desk", [1], owner=one)
    eng.add_analyzer("bass", "desk", [2], owner=two)
    for k in range(30):
        _push(bus, k, c1=80.0)
        eng.step(DT)
        eng.publish()
    lit, dark = one.feeds["lane@bass"], two.feeds["lane@bass"]
    assert lit is not None and dark is not None
    assert lit.max() > 0.2 and dark.max() == 0.0
    assert one.labels["lane@bass"] == eng.analyzer("bass", one).chain.band_names
    np.testing.assert_allclose(lit, eng.lanes_of("lane@bass", one))
    assert eng.lanes_of("lane@bass", three) is None   # a deck holding no bass
    assert not three.feeds and not three.labels


def test_a_decks_analyzer_dropped_leaves_its_layer_at_once():
    eng, bus = _rig()
    one = LaneLayer()
    eng.add_analyzer("bass", "desk", [1], owner=one)
    eng.add_analyzer("kick", "desk", [1], owner=one)
    _push(bus, 0, c1=80.0)
    eng.step(DT)
    eng.publish()
    assert "lane@bass" in one.feeds
    eng.drop_analyzer("bass", owner=one)
    assert "lane@bass" not in one.feeds and "lane@bass" not in one.labels
    assert eng.analyzer("bass", one) is None and "bass" not in eng.held(one)
    eng.drop_owner(one)
    assert not one.feeds and not one.labels and eng.every() == []


def test_every_owner_on_one_channel_shares_its_one_transform(monkeypatch):
    eng, bus = _rig(2)
    for taps in ([1], [1], [[1, 0.5]]):
        eng.add_analyzer("bass", "desk", taps, owner=LaneLayer())
    calls = []
    rfft = np.fft.rfft
    monkeypatch.setattr(np.fft, "rfft", lambda x, *a, **k: calls.append(1) or rfft(x, *a, **k))
    _push(bus, 0, c1=80.0, c2=900.0)
    eng.step(DT)
    assert len(calls) == 1 and list(eng.channels) == [("desk", 1)]


def test_a_decks_new_analyzer_starts_from_a_running_twins_trackers():
    eng, bus = _rig()
    env = eng.add_analyzer("analyzer", "desk", [1], owner=LaneLayer())
    for k in range(120):
        _push(bus, k, c1=80.0)
        eng.step(DT)
    deck = LaneLayer()
    warm = eng.add_analyzer("bass", "desk", [1], owner=deck)
    cold = eng.add_analyzer("other", "desk", [2], owner=deck)   # no twin on channel 2
    warm.chain.trim = 0.0
    _push(bus, 120, c1=80.0)
    eng.step(DT)
    # the same input, the same knobs, the same trackers: the same lanes from the first frame
    np.testing.assert_allclose(warm.chain.lanes, env.chain.lanes, rtol=0, atol=1e-12)
    assert warm.chain.warm == env.chain.warm and cold.chain.warm == 1
    assert not warm.cold and not cold.cold


def test_a_warm_started_analyzer_keeps_its_own_settings():
    eng, bus = _rig()
    env = eng.add_analyzer("analyzer", "desk", [1], owner=LaneLayer())
    for k in range(60):
        _push(bus, k, c1=80.0)
        eng.step(DT)
    deck = LaneLayer()
    lst = eng.add_analyzer("bass", "desk", [1], owner=deck)
    lst.chain.dyn = 0.0
    lst.chain.params[0].atk = 0.3
    _push(bus, 60, c1=80.0)
    eng.step(DT)
    assert lst.chain.dyn == 0.0 and lst.chain.params[0].atk == 0.3
    assert env.chain.dyn == 1.0 and env.chain.params[0].atk != 0.3
    assert lst.chain.warm == env.chain.warm


def test_a_warm_start_takes_only_the_bands_the_twin_has():
    eng, bus = _rig()
    env = eng.add_analyzer("analyzer", "desk", [1], owner=LaneLayer())
    for k in range(60):
        _push(bus, k, c1=80.0)
        eng.step(DT)
    lst = eng.add_analyzer("bass", "desk", [1], owner=LaneLayer())
    new = lst.chain.add_band(f=15000.0)       # a band the twin lacks
    eng._warm_start(lst, eng.every())
    same = [i for i in range(lst.chain.n) if i != new]
    np.testing.assert_array_equal(lst.chain.env[same], env.chain.env)
    assert env.chain.env.max() > 0.0
    assert lst.chain.env[new] == 0.0 and lst.chain.warm == 0   # it seeds as a new one does


def test_the_desk_controls_the_on_air_decks_lowest_id_and_none_while_it_holds_none():
    eng, _bus = _rig()
    one, two = LaneLayer(), LaneLayer()
    assert eng.controls() is None                  # no deck on air
    on_air = {"deck": one}
    eng.on_air = lambda: on_air["deck"]
    assert eng.controls() is None                  # deck 1 holds none
    kick = eng.add_analyzer("kick", "desk", [1], owner=one)
    eng.add_analyzer("snare", "desk", [1], owner=one)
    bass = eng.add_analyzer("bass", "desk", [1], owner=two)
    assert eng.controls() is kick
    on_air["deck"] = two
    assert eng.controls() is bass
    eng.drop_analyzer("bass", owner=two)
    assert eng.controls() is None
    eng.on_air = None
    assert eng.controls() is None and kick.listed


def test_the_controlled_analyzer_moving_with_on_air_rebuilds_its_params():
    eng, _bus = _rig()
    one, two, three = LaneLayer(), LaneLayer(), LaneLayer()
    eng.add_analyzer("bass", "desk", [1], owner=two)
    on_air = {"deck": one}
    eng.on_air = lambda: on_air["deck"]
    built = []
    eng.on_analyzers = lambda: built.append(eng.controls())
    eng.analyzers_changed()
    on_air["deck"] = three
    eng.on_air_moved()                        # still none controlled: nothing to rebuild
    assert built == [None]
    on_air["deck"] = two
    eng.on_air_moved()
    assert [lst and lst.id for lst in built] == [None, "bass"]


@pytest.mark.parametrize("ident", ["sel", "a.b", "12", ""])
def test_a_decks_analyzer_id_follows_the_one_id_rule(ident):
    eng, _bus = _rig()
    with pytest.raises(ValueError):
        eng.add_analyzer(ident, "desk", [1], owner=LaneLayer())


def test_the_hot_reloader_sees_every_owners_analyzers():
    eng, _bus = _rig()
    one = eng.add_analyzer("bass", "desk", [1], owner=LaneLayer())
    two = eng.add_analyzer("bass", "desk", [1], owner=LaneLayer())
    held = [t[0] for t in eng.targets() if t[2] == "Listener"]
    assert one in held and two in held and len(held) == 2


def test_lanes_read_as_a_route_reads_them():
    eng, bus = _rig()
    deck = LaneLayer()
    lst = eng.add_analyzer("bass", "desk", [1], owner=deck)
    _push(bus, 0, c1=80.0)
    eng.step(DT)
    np.testing.assert_allclose(eng.lanes_of("lane@bass", deck), lst.chain.lanes / CEIL)
