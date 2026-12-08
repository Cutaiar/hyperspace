"""Real audio through BlackHole 16ch into a loadable patch's analyzer node: the
patch holds a node ``bass`` on channels 13–14 and a route from ``lane@bass:1``
to ``shape.1.bright``. A tone into 13 moves the param, one into 15 does not;
the patch saved and loaded again brings back the node, its taps and a band
setting it was changed to. BlackHole loops each output channel back to the
same input channel.

Channels 13–16 only: BlackHole mixes every client, and the live rig listens
on 1–12. Runs with ``HYPERSPACE_LIVE_AUDIO=1`` and BlackHole 16ch present."""

import os
import time

import numpy as np
import pytest
from built import patch
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import audio, devices

BLACKHOLE = "BlackHole 16ch"
TARGET = "shape.1.bright"
MOVED = 0.05       # the param moves past this off its base under the tone
STILL = 0.01       # …and stays within this of it otherwise
SECS = 2.0
FRAME = 1 / 60
ATK = "band.bass.1.atk"

pytestmark = [
    pytest.mark.live_audio,
    pytest.mark.skipif(os.environ.get("HYPERSPACE_LIVE_AUDIO") != "1",
                       reason="live audio: set HYPERSPACE_LIVE_AUDIO=1"),
]


def _blackhole() -> dict:
    info = audio.find_input(BLACKHOLE)
    if info is None or info["channels"] < 16:
        pytest.skip(f"{BLACKHOLE} is not here")
    return info


def _tone(ch: int, hz: float, rate: float):
    """A sine at `hz` into output channel `ch` (13–16 only) of BlackHole, for `SECS`."""
    assert 13 <= ch <= 16
    t = np.arange(int(rate * SECS)) / rate
    fade = np.minimum(1.0, np.minimum(t, SECS - t) / 0.05)
    audio.sd.play((0.3 * np.sin(2 * np.pi * hz * t) * fade).astype(np.float32),
                  samplerate=rate, device=BLACKHOLE, mapping=[ch])


def _swing(x, secs: float) -> float:
    """How far `TARGET` moves off its base over `secs` of real frames, at most."""
    p = x.one.reg[TARGET]
    base, most = float(p.base), 0.0
    end = time.monotonic() + secs
    while time.monotonic() < end:
        x.audio.step(FRAME)
        x.audio.publish(x.one.sources)
        x.one.router.modulate(FRAME)
        x.one.reg.apply()
        most = max(most, abs(float(p.value) - base))
        time.sleep(FRAME)
    return most


def test_a_tone_moves_the_patchs_route_and_the_node_survives_a_save(tmp_path):
    info = _blackhole()
    rate = float(audio.sd.query_devices(info["index"])["default_samplerate"])
    x = _pointed(boot(tmp_path / "home"))
    x.audio = x.r.audio
    lp = x.one.loaded_patch
    bh = devices.AudioInDevice("bh", {"device": BLACKHOLE, "rate": rate},
                               devices.Context(audio=x.audio))
    bh.open()
    try:
        lp.load_doc(patch("bass-live", graph={"frame": "wired", "nodes": [
            {"kind": "analyzer", "id": "bass", "source": "bh", "taps": [13, 14]}]},
            values={TARGET: 0.2},
            routes=[{"source": "lane@bass:1", "target": TARGET, "op": "push", "value": 0.6}]))
        (lst,) = x.one.analyzers()
        hz = float(lst.chain.spec[1].f)
        quiet = _swing(x, 1.5)
        _tone(13, hz, rate)
        on_13 = _swing(x, SECS)
        audio.sd.wait()
        _swing(x, 1.5)                   # let the lane fall back
        _tone(15, hz, rate)
        on_15 = _swing(x, SECS)
        audio.sd.wait()
    finally:
        audio.sd.stop()
        bh.close()
    print(f"\n{BLACKHOLE} at {rate:g} Hz, a {hz:g} Hz tone; {TARGET} off its base, at most:"
          f"\n  silence     {quiet:.3f}\n  tone on 13  {on_13:.3f}\n  tone on 15  {on_15:.3f}")
    assert on_13 > MOVED and quiet < STILL and on_15 < STILL
    # saved and loaded again: the node, its taps and a band setting come back
    x.one.reg[ATK].set(0.123)
    lp.save_as("bass-live")
    lp.load_doc(patch("other"))
    assert x.one.analyzers() == [] and ATK not in x.one.reg
    assert lp.load("bass-live") == []
    (back,) = x.one.analyzers()
    print(f"  reloaded    {back.id} on {back.source} taps {back.taps}, {ATK} "
          f"{x.one.reg[ATK].value:.3f}")
    assert (back.id, back.source, back.taps) == ("bass", "bh", [(13, 1.0), (14, 1.0)])
    assert x.one.reg[ATK].value == pytest.approx(0.123)
