"""The band rig: node groups that bring an interface and an analyzer per microphone,
and a loadable patch that gives each player their own params of the shape."""

from __future__ import annotations

import json
from collections import Counter

import numpy as np
import pytest
from support.graph_groups import spawned
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import audio, bandrig, patches
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.devices import DeviceRegistry
from hyperspace.library import LOADABLE
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.routing_sources import Sources
from hyperspace.view import ViewState

RATE, DT = 48_000.0, 1 / 60
BLOCK = int(RATE * DT)
LANES = 6


class _Store:
    """The device list's surface a landing uses: its entries, and adopt."""

    def __init__(self):
        self.raw: list[dict] = []

    def adopt(self, entry):
        self.raw.append(dict(entry))
        return entry["role"]


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    reg = DeviceRegistry([], devices=[])
    reg.store, reg.relist = _Store(), lambda: None
    shell_rig.panel.devices = reg
    return shell_rig


def _sections():
    return [None, *bandrig.SECTIONS]


@pytest.mark.parametrize("rehearse", [False, True])
@pytest.mark.parametrize("section", _sections())
def test_every_group_is_a_patch_the_library_will_save(section, rehearse):
    doc = bandrig.group_doc(section, rehearse=rehearse)
    assert patches.check(doc) == []
    roles = [e["role"] for e in doc[patches.DEVICES]]
    assert len(roles) == len(set(roles))
    assert doc["routes"] == [], "a group's rows must involve its own members: the routes are the look's"


def test_the_sections_are_the_band_once_each_and_every_id_is_an_analyzers():
    ids = [m.ident for m in bandrig.MICS]
    assert len(ids) == len(set(ids)) and set(ids) == {e["role"] for e in
            bandrig.group_doc()[patches.DEVICES] if e["kind"] == "analyzer"}
    assert all(audio.id_refusal(i) is None for i in ids)
    assert {r[0] for r in bandrig.ROUTES} == set(ids), "every analyzer drives something"


def test_a_mic_moves_to_another_input_and_the_interface_to_another_name():
    devs = bandrig.group_doc("Vocals", device="AudioBox", moved={"vox": 1})[patches.DEVICES]
    assert devs[0] == {"role": "scarlett", "kind": "audio-in", "device": "AudioBox",
                       "channels": 0, "rate": 0}
    assert devs[1]["taps"] == [[1, 1.0]] and devs[1]["source"] == "scarlett"
    assert bandrig.group_doc("Vocals")[patches.DEVICES][1]["taps"] == [[7, 1.0]]


def test_the_rehearsal_listens_to_one_blackhole_and_stereo_inserts_sum_to_unity():
    devs = bandrig.group_doc(rehearse=True)[patches.DEVICES]
    assert devs[0] == {"role": "bh", "kind": "audio-in", "device": "BlackHole 16ch",
                       "channels": 0, "rate": 0}
    by = {d["role"]: d for d in devs[1:]}
    assert {d["source"] for d in by.values()} == {"bh"} and set(by) == {m.ident for m in bandrig.MICS}
    for who in ("kick", "snare", "bass", "gtr", "vox"):
        assert [c for c, _ in by[who]["taps"]] == list(bandrig.REHEARSAL[who]) and len(by[who]["taps"]) == 2
        assert sum(g for _, g in by[who]["taps"]) == pytest.approx(1.0)
    taken = [c for chans in bandrig.REHEARSAL.values() for c in chans]
    assert len(taken) == len(set(taken)) and max(taken) <= 16, "no insert shares a channel"
    assert all(chans[0] % 2 == 1 for chans in bandrig.REHEARSAL.values() if len(chans) == 2), "a stereo insert is on an aligned pair"
    assert bandrig.group_doc(rehearse=True)["name"] != bandrig.group_doc()["name"]


def test_the_soundchecks_level_sums_taps_and_says_when_a_channel_is_missing():
    from tools.band_soundcheck import level
    block = np.zeros((480, 4))
    block[:, 0] = block[:, 1] = 0.5
    rms, peak = level(block, [[1, 0.5], [2, 0.5]])
    assert rms == pytest.approx(20 * np.log10(0.5)) and peak == pytest.approx(rms)
    assert level(block, [[3, 1.0]])[0] == float("-inf")
    assert level(block, [[5, 1.0]]) is None


def test_each_target_has_one_player_and_each_player_their_own_params():
    targets = Counter(t for _, _, t, _, _ in bandrig.ROUTES)
    assert [t for t, n in targets.items() if n > 1] == [], "a target has one performer"
    eng = AudioEngine()
    reg = build_registry(ViewState(), Control(eng), eng)
    declare_nodes(reg, "shape", [f"shape.{n}" for n in range(1, 6)])
    declare_nodes(reg, "instances", ["instances.1"])
    for who, lane, target, depth, _ in bandrig.ROUTES:
        assert target in reg and reg[target].modulatable, target
        assert 0 <= lane < LANES and depth != 0


def test_spawning_the_full_band_lands_the_interfaces_and_every_analyzer_once(rig):
    store = rig.panel.devices.store
    for section in _sections():
        rig.lib.save_patch(bandrig.group_doc(section))
    assert spawned(rig, "full-band") is None
    roles = [e["role"] for e in store.raw]
    assert roles[:2] == ["scarlett", "fl"] and len(roles) == 2 + len(bandrig.MICS)
    for slug in ("band-drums", "band-fl-studio"):
        assert spawned(rig, slug) is None
    assert [e["role"] for e in store.raw] == roles, "a section lands nothing twice"
    names = [g["name"] for g in rig.panel.library.loaded_patch.groups]
    assert names[-2:] == ["Band: Drums", "Band: FL Studio"]


def test_the_look_loads_with_every_row_and_its_bases(rig):
    folder = rig.lib.home / LOADABLE / bandrig.FOLDER
    folder.mkdir(parents=True)
    (folder / f"{bandrig.LOOK}.json").write_text(json.dumps(bandrig.look_doc()))
    rig.lib.load(LOADABLE, f"{bandrig.FOLDER}/{bandrig.LOOK}")
    table = rig.router.table
    assert {b.source for b in table.routes()} == {
        f"lane@{who}:{lane}" for who, lane, *_ in bandrig.ROUTES}
    assert rig.reg["shape.1.faces"].value is True
    assert rig.reg["shape.1.faces_opacity"].value == pytest.approx(0.15)


def test_each_player_has_a_shape_of_their_own_and_the_backing_has_the_copies():
    look = bandrig.look_doc()
    wires = {(w["from"], w["to"]) for w in look["graph"]["wires"]}
    assert {(f"shape.{n}", "scene.geometry") for n in range(1, 5)} <= wires
    assert ("shape.5", "instances.1.geometry") in wires and ("instances.1", "scene.geometry") in wires
    forms = [look["values"][f"shape.{n}.form"] for n in range(1, 6)]
    assert len(forms) == len(set(forms)), "no two shapes are the same polytope"
    owner = {}
    for who, _, target, _, _ in bandrig.ROUTES:
        owner.setdefault(target.split(".")[0] + "." + target.split(".")[1], set()).add(who)
    assert owner["shape.1"] == {"kick", "snare", "room-l", "room-r"}
    assert [owner[f"shape.{n}"] for n in (2, 3, 4)] == [{"bass"}, {"gtr"}, {"vox"}]
    assert owner["instances.1"] == {"fl-mix", "fl-drums", "fl-bass", "fl-lead"}


def _tone(k: int, freqs, amp: float) -> np.ndarray:
    t = (np.arange(BLOCK) + k * BLOCK) / RATE
    return amp * sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)


def _hit(k: int, hz: float, every: int, decay: float, noise: float, rng) -> np.ndarray:
    t = (np.arange(BLOCK) + k * BLOCK) / RATE
    env = np.exp(-(t % (every / 60)) / decay)
    return 0.6 * env * (np.sin(2 * np.pi * hz * t) * (1 - noise) + noise * rng.standard_normal(BLOCK))


def _players(rng) -> dict:
    """What each analyzer hears, a block a frame: struck drums, steady notes."""
    room = lambda ph: lambda k: 0.15 * rng.standard_normal(BLOCK) * (0.6 + 0.4 * np.sin(k / 40 + ph))
    return {
        "kick": lambda k: _hit(k, 55, 30, 0.10, 0.0, rng),
        "snare": lambda k: _hit(k, 250, 30, 0.07, 0.7, rng) + 0.5 * _hit(k, 3500, 30, 0.05, 0.9, rng),
        "room-l": room(0.0), "room-r": room(1.5),
        "bass": lambda k: _tone(k, [55, 110, 165], 0.5),
        "gtr": lambda k: _tone(k, [330, 660, 1320, 2640, 5280], 0.5),
        "vox": lambda k: _tone(k, [440, 880, 1760, 3520, 7040], 0.5),
        "fl-mix": lambda k: _tone(k, [80, 110, 600], 0.4),
        "fl-drums": lambda k: _hit(k, 90, 15, 0.06, 0.0, rng),
        "fl-bass": lambda k: _tone(k, [40, 80], 0.5),
        "fl-lead": lambda k: _tone(k, [1200, 3000, 6000], 0.4),
    }


def _live_rig(rehearse: bool = False):
    """The engine with the interfaces' buses and every analyzer, the registry
    with the look's bases, and a router holding the look's rows."""
    look, eng, buses = bandrig.look_doc(), AudioEngine(), {}
    for e in bandrig.group_doc(rehearse=rehearse)[patches.DEVICES]:
        if e["kind"] == "audio-in":
            buses[e["role"]] = Bus({"scarlett": 8, "fl": 4}.get(e["role"], 16), RATE)
            eng.attach_bus(e["role"], buses[e["role"]])
        else:
            eng.add_analyzer(e["role"], e["source"], e["taps"], e["name"])
    reg = build_registry(ViewState(), Control(eng), eng)
    declare_nodes(reg, "shape", [f"shape.{n}" for n in range(1, 6)])
    declare_nodes(reg, "instances", ["instances.1"])
    for pid, v in look["values"].items():
        reg[pid].set(v)
    src = Sources()
    router = Router(reg, Bindings(), sources=src)
    for row in look["routes"]:
        router.table.add(Binding.from_json(row))
    return eng, buses, reg, src, router


@pytest.mark.parametrize("rehearse", [False, True])
@pytest.mark.parametrize("who", [m.ident for m in bandrig.MICS])
def test_a_player_moves_their_own_params_and_nobody_elses(who, rehearse):
    eng, buses, reg, src, router = _live_rig(rehearse)
    entry = next(e for e in bandrig.group_doc(rehearse=rehearse)[patches.DEVICES] if e["role"] == who)
    channels = [int(c) for c, _ in entry["taps"]]
    play = _players(np.random.default_rng(1))[who]
    base = {p.id: p.value for p in reg if isinstance(p.value, int | float)}
    moved: dict[str, float] = {}
    for k in range(240):
        for role, bus in buses.items():
            block = np.zeros((BLOCK, bus.channels))
            if role == entry["source"]:
                for c in channels:
                    block[:, c - 1] = play(k)
            bus.push(block)
        eng.step(DT)
        eng.publish(src)
        router.modulate(DT)
        reg.apply()
        for pid, v in base.items():
            if abs(reg[pid].value - v) > 1e-6 * max(1.0, abs(v)):
                moved[pid] = max(moved.get(pid, 0.0), abs(reg[pid].value - v))
    own = {t for w, _, t, _, _ in bandrig.ROUTES if w == who}
    assert set(moved) <= own, f"{who} moved what is not theirs: {sorted(set(moved) - own)}"
    assert len(moved) >= len(own) - 1, f"{who} moved only {sorted(moved)} of {sorted(own)}"
