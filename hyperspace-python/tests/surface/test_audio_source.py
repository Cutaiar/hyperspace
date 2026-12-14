# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The audio source through the control API: the AUDIO page's read says what
plays, at what rate, and a file's place in it; ``play_file`` plays a track as
the source, the panel's alone and no undo step, and a file the engine cannot
decode is refused at landing in its words."""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from support.analyzer import engine
from support.audio import fake_sd  # noqa: F401
from support.undo import DT, SETTLE, boot

from hyperspace import surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_COMMAND, FAILED, ROLE


@pytest.fixture()
def rig(tmp_path, fake_sd):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.eng, _lst = engine(sr=48_000.0)
    r.api = surface.Surface(deck=r.deck, audio=r.eng)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    sr = 44_100
    t = np.arange(sr) / sr
    r.track = tmp_path / "tone.wav"
    sf.write(r.track, np.stack([np.sin(2 * np.pi * 220 * t)] * 2, axis=1) * 0.5, sr)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, c=None):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds)), got.append)
    _frame(r)
    return got[0]


def test_a_track_played_is_the_source_the_page_reads(rig):
    steps = len(rig.undo.stack)
    got = _send(rig, Command("play_file", "", {"file": str(rig.track)}))
    assert got.ok and got.results[0]["label"] == "tone.wav"
    said = rig.api.audio_source(rig.panel)
    assert said["on"] and said["mode"] == "file" and said["playing"]
    assert said["label"] == "tone.wav" and said["rate"] == 44_100.0
    assert said["duration"] == pytest.approx(1.0) and said["mixer"] is None
    assert len(rig.undo.stack) == steps


def test_a_file_the_engine_cannot_decode_is_refused_at_landing_in_its_words(rig, tmp_path):
    bad = tmp_path / "noise.wav"
    bad.write_text("not a track")
    got = _send(rig, Command("play_file", "", {"file": str(bad)}))
    assert not got.ok and got.refusal.code == FAILED and "noise.wav" in got.refusal.words
    assert "noise.wav" in rig.api.audio_source(rig.panel)["error"]


def test_play_file_is_the_panels_alone_and_names_a_file(rig):
    t = rig.api.hello("telephone")
    got = _send(rig, Command("play_file", "", {"file": str(rig.track)}), c=t)
    assert not got.ok and got.refusal.code == ROLE
    assert not rig.api.audio_source(rig.panel)["on"]
    assert isinstance(Command.from_json({"verb": "play_file", "file": ""}), surface.Refusal)
    assert Command.from_json({"verb": "play_file"}).code == BAD_COMMAND


def test_a_surface_with_no_audio_engine_reads_no_source(rig):
    bare = surface.Surface(deck=type("D", (), {"reg": rig.reg, "table": rig.table})())
    c = bare.hello("panel", role=surface.PANEL)
    assert bare.audio_source(c) is None
    got = _send_on(bare, c, Command("play_file", "", {"file": str(rig.track)}))
    assert not got.ok and "no audio engine" in got.refusal.words


def _send_on(api, c, cmd):
    return api.land(Batch(c.id, (cmd,)), c)
