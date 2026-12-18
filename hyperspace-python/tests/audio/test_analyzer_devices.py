# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""Analyzer devices: any number of analyzers, each on one source's channels,
owned by the engine, its lanes `lane@<id>`, its settings `band.<id>.*`."""

import json

import numpy as np
import pytest
from support.audio import fake_sd  # noqa: F401

from hyperspace import devices as D
from hyperspace.audio import AudioEngine, Bus, id_refusal, parse_taps
from hyperspace.bands import CEIL
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_meta, build_registry, is_ctl_id, part_of
from hyperspace.routing import Binding, Bindings, Router, sink_values
from hyperspace.routing_sources import Sources
from hyperspace.view import ViewState

RATE = 48_000.0
DT = 1 / 60


def _tone(hz: float, n: int = 4800, amp: float = 0.5) -> np.ndarray:
    return amp * np.sin(2 * np.pi * hz * np.arange(n) / RATE)


def _engine_with_scarlett(channels: int = 4) -> tuple[AudioEngine, Bus]:
    eng = AudioEngine()
    bus = Bus(channels, RATE)
    eng.attach_bus("scarlett", bus)
    return eng, bus


@pytest.mark.parametrize("ident, ok", [
    ("kick", True), ("scar-1", True), ("hands-daw", True),
    ("3", False), ("", False), ("a.b", False), ("a@b", False), ("a:b", False),
    ("sel", False), ("select", False), ("add", False),
])
def test_an_analyzer_id_is_never_decimal_and_never_holds_the_grammars_marks(ident, ok):
    assert (id_refusal(ident) is None) is ok


def test_taps_are_channels_from_one_with_a_gain_each():
    assert parse_taps(None) == [(1, 1.0)]
    assert parse_taps([3]) == [(3, 1.0)]
    assert parse_taps([[1, 0.5], [2, 0.0], 4]) == [(1, 0.5), (2, 0.0), (4, 1.0)]
    for bad in ([0], [[1, "loud"]], ["one"], [True]):
        with pytest.raises((ValueError, TypeError)):
            parse_taps(bad)


def test_each_analyzer_hears_its_own_taps_and_its_lanes_are_fed_under_its_id():
    eng, bus = _engine_with_scarlett()
    kick = eng.add_analyzer("kick", "scarlett", [[1, 1.0]])
    vox = eng.add_analyzer("vox", "scarlett", [[3, 1.0]], name="vocal")
    block = np.zeros((4800, 4))
    block[:, 0] = _tone(50)                       # input 1: a low thud
    block[:, 2] = _tone(5000)                     # input 3: a high voice
    src = Sources()
    for _ in range(40):
        bus.push(block)
        eng.step(DT)
        eng.publish(src)
    assert kick.live and vox.live and vox.label == "vocal"
    k, v = src.feeds["lane@kick"], src.feeds["lane@vox"]
    assert np.allclose(k, kick.chain.lanes / CEIL) and np.allclose(v, vox.chain.lanes / CEIL)
    assert int(np.argmax(k)) == 0 and int(np.argmax(v)) >= 4, "each hears its own input"
    assert src.labels["lane@kick"] == kick.chain.band_names
    assert not eng.on, "AUDIO's own source stays off"


def test_a_taps_gain_scales_it_and_zero_mutes_it():
    eng, _ = _engine_with_scarlett(2)
    mix = eng.add_analyzer("both", "scarlett", [[1, 0.5], [2, 0.0]])
    block = np.stack([np.ones(10), np.full(10, 9.0)], axis=1)
    assert np.allclose(mix.mono(block), 0.5)
    mix.taps = [(1, 1.0), (7, 1.0)]               # a tap past the source's channels is silent
    assert np.allclose(mix.mono(block), 1.0)


def test_an_analyzer_whose_source_is_gone_rests_and_comes_back_with_its_settings():
    eng, bus = _engine_with_scarlett()
    kick = eng.add_analyzer("kick", "scarlett")
    kick.chain.add_band(f=8000)
    kick.chain.params[0].atk = 0.321
    src = Sources()
    eng.step(DT)
    eng.publish(src)
    assert src.feeds["lane@kick"] is not None
    eng.detach_bus("scarlett", bus)               # unplugged
    eng.step(DT)
    eng.publish(src)
    assert not kick.live and src.feeds["lane@kick"] is None, "its routes let go"
    eng.drop_analyzer("kick")                     # its device closed
    eng.publish(src)
    assert "lane@kick" not in src.labels and eng.listed() == []
    again = eng.add_analyzer("kick", "scarlett")
    assert again is kick and again.chain.n == 7 and again.chain.params[0].atk == 0.321


def test_an_analyzer_runs_at_its_sources_rate():
    eng = AudioEngine()
    eng.attach_bus("fl", Bus(2, 44_100))
    a = eng.add_analyzer("fl-1", "fl")
    a.chain.params[1].dec = 0.77
    eng.buses["fl"].push(np.zeros((441, 2)))
    eng.step(DT)
    assert a.an.sample_rate == 44_100 and a.chain.params[1].dec == 0.77


def test_an_analyzer_may_listen_to_the_engines_own_sources(fake_sd):
    eng = AudioEngine()
    a = eng.add_analyzer("room", "mic", [2])
    assert eng.start_mic(2)                       # BlackHole 2ch
    from support.audio import FakeStream
    FakeStream.opened[-1].push(np.stack([np.zeros(4800), _tone(1000)], axis=1))
    eng.step(DT)
    assert a.live and eng.on


def test_the_audio_source_is_what_audio_picks_as_one_mono_channel(fake_sd):
    eng = AudioEngine()
    a = eng.add_analyzer("analyzer", "audio")
    eng.step(DT)
    assert not a.live, "nothing runs: nothing to hear"
    assert eng.start_mic(2)                       # BlackHole 2ch
    eng.channel = 1
    from support.audio import FakeStream
    FakeStream.opened[-1].push(np.stack([np.zeros(4800), _tone(1000)], axis=1))
    eng.step(DT)
    assert a.live and eng.blocks["audio"].shape == (4800, 1)
    assert np.allclose(eng.blocks["audio"][:, 0], _tone(1000)), "the mic's picked channel"
    eng.stop()
    eng.step(DT)
    assert not a.live


def test_the_default_entries_hold_one_analyzer_on_the_audio_source(tmp_path):
    from hyperspace import config
    # DEBT: config-default-device-list
    cfg = config.read_toml(tmp_path / "config.toml")
    analyzers = [e for e in config.devices(cfg) if e["kind"] == "analyzer"]
    assert [(e["role"], e["source"]) for e in analyzers] == [("analyzer", "audio")]
    eng = AudioEngine()
    d = D.make(analyzers[0], D.Context(audio=eng))
    d.open()
    assert [lst.id for lst in eng.listed()] == ["analyzer"]
    assert d.last == "waiting for audio"


def _device(eng, role="kick", **entry):
    return D.make({"role": role, "kind": "analyzer", "source": "scarlett", **entry},
                  D.Context(audio=eng))


def test_the_analyzer_device_is_a_view_on_the_engine():
    eng, _ = _engine_with_scarlett()
    d = _device(eng, taps=[[2, 1.0]], name="kick drum")
    assert isinstance(d, D.AnalyzerDevice)
    assert d.feeds == ("lane@kick",) and d.schemes == ("lane@kick",) and d.wants == ()
    d.open()
    assert eng.analyzer("kick") is d.io and d.io.taps == [(2, 1.0)]
    assert d.status == "lost" and d.last == "waiting for scarlett"
    eng.step(DT)
    assert d.status == "connected" and d.last == "kick drum  ·  scarlett:2  ·  6 bands"
    assert [p.address for p in d.sources][:2] == ["lane@kick:0", "lane@kick:1"]
    d.close()
    assert eng.analyzer("kick") is None and eng.analyzers["kick"].listed is False


@pytest.mark.parametrize("entry, words", [
    ({"source": ""}, "needs a source"),
    ({"role": "4"}, "only digits"),
    ({"taps": [[0, 1]]}, "channel"),
])
def test_an_analyzer_entry_that_cannot_stand_is_an_error(entry, words):
    eng, _ = _engine_with_scarlett()
    d = _device(eng, **entry)
    with pytest.raises(ValueError, match=words):
        d.open()


def test_no_player_holds_an_analyzer_and_both_decks_hear_it():
    entries = [{"role": "kick", "kind": "analyzer", "source": "scarlett"},
               {"role": "pad", "kind": "gamepad"}]
    assert D._controllers_in(entries) == ["pad"]
    eng, _ = _engine_with_scarlett()
    reg = D.DeviceRegistry([], devices=[_device(eng)])
    reg.devices[0].pointer = object()
    assert reg.holders() == {}


def test_a_route_from_an_analyzer_device_moves_a_param_on_any_router():
    eng, bus = _engine_with_scarlett()
    eng.add_analyzer("kick", "scarlett")
    reg = build_registry(ViewState(), Control(eng), eng)
    src = Sources()
    router = Router(reg, Bindings(), sources=src)
    router.table.add(Binding("lane@kick:0", "shape.1.bright", "push", 0.5))
    base = reg["shape.1.bright"].value
    block = np.zeros((4800, 4))
    block[:, 0] = _tone(50)
    for _ in range(30):
        bus.push(block)
        eng.step(DT)
        eng.publish(src)
        router.modulate(DT)
        reg.apply()
    assert reg["shape.1.bright"].value != pytest.approx(base)
    eng.detach_bus("scarlett", bus)
    eng.step(DT)
    eng.publish(src)
    router.modulate(DT)
    reg.apply()
    assert reg["shape.1.bright"].value == pytest.approx(base), "a resting analyzer lets go"


def test_a_sink_sends_an_analyzer_devices_lanes():
    eng, bus = _engine_with_scarlett()
    kick = eng.add_analyzer("kick", "scarlett")
    reg = build_registry(ViewState(), Control(eng), eng)
    bus.push(np.ones((4800, 4)) * 0.3)
    eng.step(DT)
    rows = [Binding("lane@kick:2", "bridge:0", "send"), Binding("lane@kick:*", "bridge:10", "send")]
    got = sink_values(rows, reg, eng)
    assert got[0] == pytest.approx(kick.chain.lanes[2] / CEIL)
    assert [got[10 + i] for i in range(6)] == pytest.approx(list(kick.chain.lanes / CEIL))
    eng.detach_bus("scarlett", bus)
    eng.step(DT)
    rest = {0: 0.0, **{10 + i: 0.0 for i in range(6)}}
    assert sink_values(rows, reg, eng) == rest, "a resting analyzer sends zeros on every band"
    eng.drop_analyzer("kick")
    assert sink_values(rows, reg, eng) == {0: 0.0}, "an unlisted analyzer has no star"
    from hyperspace.routing import sink_refusal
    assert sink_refusal(rows[0]) is None and sink_refusal(rows[1]) is None


def test_each_analyzers_settings_are_shared_meta_under_its_id_and_the_desk_reaches_the_lowest():
    eng, _ = _engine_with_scarlett()
    eng.add_analyzer("kick", "scarlett")
    reg = build_meta(Control(eng), eng)
    assert "band.kick.3.atk" in reg and "band.kick.layout" in reg
    assert part_of(reg["band.kick.3.atk"]) == "shared_meta" and reg["band.kick.3.atk"].group == "analyzer"
    assert "band.ctl.3.atk" in reg and "band.sel.fn" in reg
    assert is_ctl_id("band.ctl.3.atk") and is_ctl_id("band.sel.fn") and is_ctl_id("band.select")
    assert not is_ctl_id("band.kick.3.atk")
    eng.add_analyzer("hat", "scarlett")           # a new device: its params at once
    assert "band.hat.0.f" in reg
    assert reg.real_of(reg["band.ctl.3.atk"]) is reg["band.hat.3.atk"], "the lowest id"
    eng.analyzer("kick").chain.add_band(f=9000)
    eng.analyzers_changed()
    assert "band.kick.6.atk" in reg and "band.hat.3.atk" in reg, "one's rebuild leaves the others'"
    eng.drop_analyzer("hat")
    assert "band.hat.0.f" not in reg
    assert reg.real_of(reg["band.ctl.3.atk"]) is reg["band.kick.3.atk"]


def test_an_analyzers_layout_lands_from_its_text_and_builds_its_bands():
    eng, _ = _engine_with_scarlett()
    kick = eng.add_analyzer("kick", "scarlett")
    reg = build_meta(Control(eng), eng)
    layout = json.loads(reg["band.kick.layout"].value)
    layout["bands"] += [{"f": 9000.0, "q": 2.0, "curve": "tri"}, {"f": 12000.0, "q": 2.0, "curve": "rect"}]
    reg["band.kick.layout"].set(json.dumps(layout))
    assert kick.chain.n == 8 and "band.kick.7.atk" in reg
    with pytest.warns(UserWarning, match="band.kick.layout"):
        reg["band.kick.layout"].set("not json")   # a broken value moves nothing
    assert kick.chain.n == 8


def test_a_show_brings_an_analyzer_back_with_its_bands_and_knobs(tmp_path):
    eng, _ = _engine_with_scarlett()
    kick = eng.add_analyzer("kick", "scarlett")
    kick.chain.add_band(f=9000)
    kick.chain.add_band(f=13000)
    kick.chain.params[7].atk = 0.42
    kick.chain.dyn = 0.3
    reg = build_meta(Control(eng), eng)
    eng.analyzers_changed()
    saved = {p.id: p.base for p in reg if p.persist and p.id.startswith("band.kick.")}

    fresh, _ = _engine_with_scarlett()
    k2 = fresh.add_analyzer("kick", "scarlett")
    reg2 = build_meta(Control(fresh), fresh)
    lib = Library(tmp_path / "home", period=0.0)
    lib.reg = reg2
    missing = lib.restore(saved)
    assert missing == [], "band 7's knobs land after the layout made them"
    assert k2.chain.n == 8 and k2.chain.params[7].atk == pytest.approx(0.42)
    assert k2.chain.dyn == pytest.approx(0.3)
