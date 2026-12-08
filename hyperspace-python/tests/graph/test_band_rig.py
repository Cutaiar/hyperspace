"""The band rig: node groups that bring an analyzer node per microphone, each on
an input of the Mac by name, and a loadable patch that gives each player their
own params of the shape."""

from __future__ import annotations

import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from support.graph_groups import spawned
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import audio, bandrig, library, patches
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.library import LOADABLE
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.view import ViewState

RATE, DT = 48_000.0, 1 / 60
BLOCK = int(RATE * DT)
LANES = 6
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _sections():
    return [None, *bandrig.SECTIONS]


def _tool():
    name = "band_rig_tool"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / "band_rig.py")
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


@pytest.mark.parametrize("rehearse", [False, True])
@pytest.mark.parametrize("section", _sections())
def test_every_group_is_a_patch_of_analyzer_nodes_the_library_will_save(section, rehearse):
    doc = bandrig.group_doc(section, rehearse=rehearse)
    assert patches.check(doc) == []
    assert "devices" not in doc
    ids = [e["id"] for e in doc["nodes"]]
    assert all(e["kind"] == "analyzer" for e in doc["nodes"])
    assert len(ids) == len(set(ids))
    assert doc["layout"] == {f"analyzer:{i}": [0, k * bandrig.NODE_STEP]
                             for k, i in enumerate(ids)}
    assert doc["routes"] == [], "a group's rows must involve its own members: the routes are the look's"


def test_the_sections_are_the_band_once_each_and_every_id_is_an_analyzers():
    ids = [m.ident for m in bandrig.MICS]
    assert ids == [e["id"] for e in bandrig.group_doc()["nodes"]]
    assert len(ids) == len(set(ids))
    assert all(audio.id_refusal(i) is None for i in ids)
    assert {r[0] for r in bandrig.ROUTES} == set(ids), "every analyzer drives something"


def test_a_mic_moves_to_another_channel_of_its_input():
    (vox,) = bandrig.group_doc("Vocals", moved={"vox": 1})["nodes"]
    assert vox == {"kind": "analyzer", "id": "vox", "source": "scarlett",
                   "taps": [[1, 1.0]], "name": "vocals"}
    assert bandrig.group_doc("Vocals")["nodes"][0]["taps"] == [[7, 1.0]]
    assert bandrig.inputs_of() == ["scarlett", "fl"]
    assert bandrig.inputs_of(bandrig.SECTIONS["Vocals"]) == ["scarlett"]


def test_the_rehearsal_listens_to_one_blackhole_and_stereo_inserts_sum_to_unity():
    by = {e["id"]: e for e in bandrig.group_doc(rehearse=True)["nodes"]}
    assert {e["source"] for e in by.values()} == {"bh"} and set(by) == {m.ident for m in bandrig.MICS}
    assert bandrig.inputs_of(rehearse=True) == ["bh"]
    assert by["bass"]["taps"] == [[7, 1.0]], "bass is mono"
    for who in ("kick", "snare", "gtr", "vox"):
        assert [c for c, _ in by[who]["taps"]] == list(bandrig.REHEARSAL[who]) and len(by[who]["taps"]) == 2
        assert sum(g for _, g in by[who]["taps"]) == pytest.approx(1.0)
    taken = [c for chans in bandrig.REHEARSAL.values() for c in chans]
    assert len(taken) == len(set(taken)) and max(taken) <= 16, "no insert shares a channel"
    assert bandrig.group_doc(rehearse=True)["name"] != bandrig.group_doc()["name"]


def test_the_tool_writes_the_groups_and_the_look_and_keeps_a_look_it_did_not_write(
        tmp_path, capsys):
    tool = _tool()
    lib = tmp_path / "Drive"
    lib.mkdir()
    assert tool.main(["--library", str(lib), "--move", "vox=1"]) == 0
    out = capsys.readouterr().out
    assert "the analyzers listen to this Mac's inputs scarlett, fl" in out
    folder = lib / library.PATCHES
    docs = {d["name"]: d for d in (json.loads(f.read_text()) for f in folder.rglob("*.json"))}
    assert set(docs) == {bandrig.NAME, *(f"Band: {s}" for s in bandrig.SECTIONS)}
    assert docs["Band: Vocals"]["nodes"] == bandrig.group_doc("Vocals", {"vox": 1})["nodes"]
    look = lib / LOADABLE / bandrig.FOLDER / f"{bandrig.LOOK}.json"
    assert json.loads(look.read_text()) == bandrig.look_doc()
    look.write_text("{}")
    assert tool.main(["--library", str(lib)]) == 0
    assert f"{bandrig.LOOK}: KEPT THEIRS" in capsys.readouterr().out
    assert look.read_text() == "{}"
    assert tool.main(["--library", str(lib), "--rehearse"]) == 0
    assert "inputs bh" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="--move"):
        tool.moves("nobody=1")
    with pytest.raises(SystemExit, match="--move is for the Scarlett"):
        tool.main(["--library", str(lib), "--rehearse", "--move", "vox=1"])
    with pytest.raises(SystemExit, match="is not there"):
        tool.main(["--library", str(tmp_path / "nowhere")])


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
    declare_nodes(reg, "instances", ["instances.1"])
    for who, lane, target, depth, _ in bandrig.ROUTES:
        assert target in reg and reg[target].modulatable, target
        assert 0 <= lane < LANES and depth != 0


def test_spawning_the_full_band_lands_every_analyzer_as_a_node_of_the_patch(rig):
    for section in _sections():
        rig.lib.save_patch(bandrig.group_doc(section))
    assert spawned(rig, "full-band") is None
    spec = rig.panel.library.loaded_patch.graph.spec
    landed = {a.id: (a.source, a.taps) for a in spec.analyzers}
    assert len(spec.analyzers) == len(landed) == len(bandrig.MICS)
    assert landed == {m.ident: (m.source, ((m.channel, 1.0),)) for m in bandrig.MICS}
    names = [g["name"] for g in rig.panel.library.loaded_patch.groups]
    assert names[-1] == bandrig.NAME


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
    """The engine with the inputs' buses and every analyzer node run for one
    deck's lane layer, the registry with the look's bases, and a router (that
    deck's) holding the look's rows."""
    look, eng, buses = bandrig.look_doc(), AudioEngine(), {}
    for name in bandrig.inputs_of(rehearse=rehearse):
        buses[name] = Bus({"scarlett": 8, "fl": 4}.get(name, 16), RATE)
        eng.attach_bus(name, buses[name])
    reg = build_registry(ViewState(), Control(eng), eng)
    declare_nodes(reg, "instances", ["instances.1"])
    for pid, v in look["values"].items():
        reg[pid].set(v)
    router = Router(reg, Bindings())
    for e in bandrig.group_doc(rehearse=rehearse)["nodes"]:
        eng.add_analyzer(e["id"], e["source"], e["taps"], e["name"], owner=router.lanes)
    for row in look["routes"]:
        router.table.add(Binding.from_json(row))
    return eng, buses, reg, router


@pytest.mark.parametrize("rehearse", [False, True])
@pytest.mark.parametrize("who", [m.ident for m in bandrig.MICS])
def test_a_player_moves_their_own_params_and_nobody_elses(who, rehearse):
    eng, buses, reg, router = _live_rig(rehearse)
    entry = next(e for e in bandrig.group_doc(rehearse=rehearse)["nodes"] if e["id"] == who)
    channels = [int(c) for c, _ in entry["taps"]]
    play = _players(np.random.default_rng(1))[who]
    base = {p.id: p.value for p in reg if isinstance(p.value, int | float)}
    moved: dict[str, float] = {}
    for k in range(240):
        for name, bus in buses.items():
            block = np.zeros((BLOCK, bus.channels))
            if name == entry["source"]:
                for c in channels:
                    block[:, c - 1] = play(k)
            bus.push(block)
        eng.step(DT)
        eng.publish()
        router.modulate(DT)
        reg.apply()
        for pid, v in base.items():
            if abs(reg[pid].value - v) > 1e-6 * max(1.0, abs(v)):
                moved[pid] = max(moved.get(pid, 0.0), abs(reg[pid].value - v))
    own = {t for w, _, t, _, _ in bandrig.ROUTES if w == who}
    assert set(moved) <= own, f"{who} moved what is not theirs: {sorted(set(moved) - own)}"
    assert len(moved) >= len(own) - 1, f"{who} moved only {sorted(moved)} of {sorted(own)}"
