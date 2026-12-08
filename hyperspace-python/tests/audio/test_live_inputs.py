"""Real audio through BlackHole 16ch: an input on it, one analyzer tapping 13–14 and one
tapping 15–16; a tone on 13 moves the first analyzer's lanes and not the second's, a tone
on 15 the second's and not the first's. Channels 13–16 only (`tools/tone.py` refuses
below 13). Skipped unless HYPERSPACE_LIVE_AUDIO=1 and the device is there (conftest)."""

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from hyperspace.audio import AudioEngine
from hyperspace.bands import CEIL
from hyperspace.inputs import Inputs
from hyperspace.routing_sources import LaneLayer

pytestmark = [pytest.mark.live, pytest.mark.live_audio]

DEVICE = "BlackHole 16ch"
TONE_S = 1.5
REST = 0.05          # a lane at most this high (out / CEIL) is at rest
RISEN = 0.15         # the loudest lane of an analyzer hearing its tone reaches at least this
TONE = Path(__file__).resolve().parents[2] / "tools" / "tone.py"


def _tone(ch: int, hz: float) -> subprocess.Popen:
    """`tools/tone.py` in a process of its own: CoreAudio refuses an output stream on a
    device this process already captures from (AUHAL -10863, "cannot do in current
    context"), and the tone comes back silent."""
    return subprocess.Popen([sys.executable, str(TONE), "--device", DEVICE,
                             "--ch", f"{ch}={hz}", "--secs", str(TONE_S)])


def _listen(eng: AudioEngine, ins: Inputs, secs: float) -> dict[str, float]:
    """Step the engine in real time for `secs`; each analyzer's loudest lane seen."""
    peak = {lst.id: 0.0 for lst in eng.every()}
    end = time.monotonic() + secs
    while time.monotonic() < end:
        ins.poll(time.monotonic())
        eng.step(1 / 60)
        for lst in eng.every():
            if lst.live:
                peak[lst.id] = max(peak[lst.id], float(np.max(lst.chain.lanes)) / CEIL)
        time.sleep(1 / 60)
    return peak


def test_a_tone_on_one_analyzers_channels_moves_its_lanes_and_not_the_others():
    eng = AudioEngine()
    ins = Inputs(eng)
    name = ins.add(DEVICE)
    ins.poll(time.monotonic())
    try:
        assert ins.inputs[name].status == "connected", ins.inputs[name].last
        assert ins.inputs[name].channels >= 16
        deck = LaneLayer()
        eng.add_analyzer("low", name, [13, 14], owner=deck)
        eng.add_analyzer("high", name, [15, 16], owner=deck)
        quiet = _listen(eng, ins, 1.0)
        print(f"\nsilence:      {quiet}")
        assert all(v <= REST for v in quiet.values()), quiet

        played = _tone(13, 220.0)
        on13 = _listen(eng, ins, TONE_S + 0.5)
        assert played.wait(10) == 0
        print(f"tone on 13:   {on13}")
        _listen(eng, ins, 1.0)                    # the tone ends; the lanes fall
        played = _tone(15, 3000.0)
        on15 = _listen(eng, ins, TONE_S + 0.5)
        assert played.wait(10) == 0
        print(f"tone on 15:   {on15}")

        assert on13["low"] >= RISEN and on13["high"] <= REST, on13
        assert on15["high"] >= RISEN and on15["low"] <= REST, on15
    finally:
        ins.close()
