"""The fast feed's streams: a source's lanes and an analyzer's spectrum, by ids
that name no param, subscribed to and sent as a param's are, latest-wins; an
analyzer keeps its history only while a feed watches its spectrum."""

from __future__ import annotations

import json

import numpy as np
import pytest
from support.undo import DT, boot

from hyperspace import devices as D
from hyperspace import surface, undo
from hyperspace.analyzer import HIST_F, HIST_S
from hyperspace.audio import AudioEngine, Bus
from hyperspace.surface import ClientsDevice


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    r.eng = AudioEngine()
    r.bus = Bus(4, 48_000.0)
    r.eng.attach_bus("scarlett", r.bus)
    r.dev = D.make({"role": "scar-1", "kind": "analyzer", "source": "scarlett",
                    "taps": [[1, 1.0]], "name": "kick"}, D.Context(audio=r.eng))
    r.dev.open()
    r.api = surface.Surface(deck=r.deck, audio=r.eng)
    r.cd = ClientsDevice(r.api)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    """Frames of the engine (a tone on the bus), its lanes published, then the clients' slot."""
    for _ in range(n):
        r.t += DT
        r.bus.push(np.ones((800, 4)) * 0.2)
        r.eng.step(DT)
        r.eng.publish(r.deck.router.sources)
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.reg.apply()


def test_a_lane_is_watched_by_its_source_id_and_sent_with_its_name(rig):
    t = rig.api.hello("telephone")
    _frame(rig)
    said = rig.api.subscribe(t, ["lane@scar-1:0", "lane@scar-1:*", "lane@gone:0", "shape.1.bright"])
    assert said["ids"] == ["shape.1.bright", "lane@scar-1:0", "lane@scar-1:*"]
    assert said["unknown"] == ["lane@gone:0"]
    _frame(rig)
    got = rig.api.take_feed(t)
    one, every = got["lane@scar-1:0"], got["lane@scar-1:*"]
    names = rig.dev.io.chain.band_names
    assert one["name"] == names[0] and every["names"] == names
    lanes = rig.eng.lanes_of("lane@scar-1")
    assert one["value"] == pytest.approx(float(lanes[0]), abs=1e-6)
    assert every["values"] == pytest.approx([float(v) for v in lanes], abs=1e-6)


def test_a_lane_whose_source_is_not_live_says_none(rig):
    t = rig.api.hello("telephone")
    rig.deck.router.sources.feed("ext", None)
    rig.deck.router.sources.labels["ext"] = ["x", "y", "z"]
    rig.api.subscribe(t, ["ext:2", "ext:*", "ext:40"])
    _frame(rig)
    got = rig.api.take_feed(t)
    assert got["ext:2"] == {"value": None, "name": "z"}
    assert got["ext:*"] == {"values": None, "names": ["x", "y", "z"]}
    assert got["ext:40"] == {"value": None, "name": None}, "past its lanes: known, None"


def test_a_lane_is_sent_again_only_when_it_changed(rig):
    t = rig.api.hello("telephone")
    rig.deck.router.sources.feed("ext", [0.25, 0.5])
    rig.deck.router.sources.labels["ext"] = ["x", "y"]
    rig.api.subscribe(t, ["ext:1"])
    _frame(rig)
    assert rig.api.take_feed(t) == {"ext:1": {"value": 0.5, "name": "y"}}
    _frame(rig)
    assert rig.api.take_feed(t) == {}
    rig.deck.router.sources.feed("ext", [0.25, 0.75])
    _frame(rig)
    assert rig.api.take_feed(t) == {"ext:1": {"value": 0.75, "name": "y"}}


def test_a_first_read_of_a_stream_says_what_its_feed_would(rig):
    t = rig.api.hello("telephone")
    _frame(rig)
    got = rig.api.values(t, ["lane@scar-1:1", "spectrum@scar-1", "spectrum@gone", "lane@gone:1"])
    assert set(got) == {"lane@scar-1:1", "spectrum@scar-1"}
    assert got["lane@scar-1:1"]["name"] == rig.dev.io.chain.band_names[1]
    assert got["spectrum@scar-1"]["db"].shape[1] == HIST_F


def test_an_analyzer_keeps_its_history_only_while_a_feed_watches_its_spectrum(rig):
    chain = rig.dev.io.chain
    t = rig.api.hello("telephone")
    _frame(rig, 3)
    assert not chain.show_history and chain.columns == 0, "nobody watches it: nothing kept"
    rig.api.subscribe(t, ["spectrum@scar-1"])
    assert chain.show_history, "kept from the subscription on"
    _frame(rig, 4)
    got = rig.api.take_feed(t)["spectrum@scar-1"]
    assert got["db"].dtype == np.float32 and got["db"].max() > -120.0
    assert got["freqs"].shape == (HIST_F,) and got["seconds"] == HIST_S
    rig.api.subscribe(t, [])
    assert not chain.show_history
    kept = chain.columns
    _frame(rig, 3)
    assert chain.columns == kept


def test_a_spectrum_is_sent_again_only_when_a_column_was_written(rig):
    t = rig.api.hello("telephone")
    rig.api.subscribe(t, ["spectrum@scar-1"])
    _frame(rig)
    assert "spectrum@scar-1" in rig.api.take_feed(t)
    rig.cd.poll(DT, rig.t)            # the clients' slot again, the analyzer not stepped
    assert rig.api.take_feed(t) == {}


def test_a_client_gone_lets_its_spectrum_go(rig):
    chain = rig.dev.io.chain
    t = rig.api.hello("telephone")
    rig.api.subscribe(t, ["spectrum@scar-1"])
    other = rig.api.hello("panel two")
    rig.api.subscribe(other, ["spectrum@scar-1"])
    rig.api.subscribe(t, [])
    assert chain.show_history, "another feed still watches it"
    rig.api.bye(other.id)
    _frame(rig)
    assert not chain.show_history


def test_a_surface_with_no_audio_engine_knows_no_spectrum(rig):
    api = surface.Surface(deck=rig.deck)
    t = api.hello("telephone")
    assert api.subscribe(t, ["spectrum@scar-1"])["unknown"] == ["spectrum@scar-1"]


def test_a_spectrum_goes_over_the_wire_as_lists():
    pytest.importorskip("zmq")
    from hyperspace.surface.wire.server import _encode
    doc = {"ids": {"spectrum@a": {"db": np.full((2, 3), -90.0, dtype=np.float32),
                                  "freqs": np.array([20.0, 200.0, 2000.0]), "seconds": HIST_S}}}
    got = json.loads(_encode(doc))["ids"]["spectrum@a"]
    assert got["db"] == [[-90.0] * 3] * 2 and got["freqs"] == [20.0, 200.0, 2000.0]


def test_a_lane_index_that_is_no_ascii_number_is_unknown_not_an_error(rig):
    t = rig.api.hello("telephone")
    assert rig.api.subscribe(t, ["ext:²", "ext:1x"])["unknown"] == ["ext:²", "ext:1x"]


def test_a_panel_asking_for_a_stream_it_cannot_watch_subscribes_once(rig):
    from hyperspace import ui_client
    api = surface.Surface(deck=rig.deck)            # no audio engine: no spectrum
    client = ui_client.PanelClient(api, ClientsDevice(api), lands=True)
    calls = []
    real = api.subscribe
    api.subscribe = lambda by, ids: calls.append(list(ids)) or real(by, ids)
    for _ in range(4):
        client.entry("spectrum@scar-1")
        client.entry("shape.1.bright")
        client.frame()
    assert calls == [["shape.1.bright", "spectrum@scar-1"]]


def test_an_analyzers_meters_are_watched_by_its_id_with_each_bands_levels_name_and_edges(rig):
    t = rig.api.hello("telephone")
    got = rig.api.subscribe(t, ["meters@scar-1", "meters@gone"])
    assert got["ids"] == ["meters@scar-1"] and got["unknown"] == ["meters@gone"]
    _frame(rig, 3)
    said = rig.api.take_feed(t)["meters@scar-1"]
    chain = rig.eng.analyzer("scar-1").chain
    assert said["names"] == list(chain.band_names)
    assert len(said["inp"]) == len(said["out"]) == chain.n
    assert said["edges"] == [list(chain.edges(i)) for i in range(chain.n)]
    assert said["out"] == [round(float(v), 4) for v in chain.out[:chain.n]]
