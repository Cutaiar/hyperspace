"""Real audio through BlackHole 16ch into the on-air deck's analyzer node, with
the desk's controls on it: deck 1, on air, holds node ``analyzer`` on channels
13–14 beside the environment's device ``analyzer``. A band patch opened from the
desk (``band.preset``) changes how the node's band 1 answers a tone on 13; with
that band put back to its stock strip, the desk's band reset (``band.reset``)
puts it back to the patch's and leaves the device's alone. BlackHole loops each
output channel back to the same input channel.

Channels 13–16 only: BlackHole mixes every client, and the live rig listens
on 1–12. Runs with ``HYPERSPACE_LIVE_AUDIO=1`` and BlackHole 16ch present."""

import os
import time

import numpy as np
import pytest
from built import patch
from support import band_presets
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import audio, devices

BLACKHOLE = "BlackHole 16ch"
SECS = 2.0
TRIES = 4
FRAME = 1 / 60
PATCH = "Air & Lace"          # band 1 trimmed 14 dB down, its post 0.15
TRIM = "band.analyzer.1.trim"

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


def _peak(x, secs: float) -> tuple[float, float]:
    """Over `secs` of real frames, the highest ``lane@analyzer:1`` a sink would
    send, and the loudest sample the bus took in on channel 13."""
    most = raw = 0.0
    end = time.monotonic() + secs
    while time.monotonic() < end:
        x.audio.step(FRAME)
        x.audio.publish(x.one.sources)
        x.one.router.modulate(FRAME)
        x.one.reg.apply()
        v = x.audio.sent_lanes("lane@analyzer")
        most = max(most, float(v[1]) if v is not None else 0.0)
        block = x.audio.blocks.get("bh")
        if block is not None and len(block):
            raw = max(raw, float(np.abs(block[:, 12]).max()))
        time.sleep(FRAME)
    return most, raw


def _heard(x, hz: float, rate: float) -> float:
    """The lane's peak under a tone on 13. A tone the bus never took in (an
    output stream CoreAudio refused to start) is played again, at most
    `TRIES` times in all."""
    for _ in range(TRIES):
        _peak(x, 1.0)                      # the lane falls back first
        _tone(13, hz, rate)
        got, raw = _peak(x, SECS)
        audio.sd.wait()
        if raw > 0.0:
            return got
        audio.sd.stop()
        time.sleep(1.0)
    pytest.fail(f"no tone reached {BLACKHOLE} channel 13 in {TRIES} tries")


def test_a_desk_band_patch_and_reset_reach_the_on_air_node(tmp_path):
    info = _blackhole()
    rate = float(audio.sd.query_devices(info["index"])["default_samplerate"])
    home = tmp_path / "home"
    x = _pointed(boot(home))
    band_presets.seed(home)
    x.audio, control = x.r.audio, x.r.control
    meta = x.one.reg.meta_reg
    bh = devices.AudioInDevice("bh", {"device": BLACKHOLE, "rate": rate},
                               devices.Context(audio=x.audio))
    bh.open()
    try:
        x.one.loaded_patch.load_doc(patch("node", graph={"frame": "wired", "nodes": [
            {"kind": "analyzer", "id": "analyzer", "source": "bh", "taps": [13, 14]}]}))
        (node,) = x.one.analyzers()
        assert control.lst is node
        hz = float(node.chain.spec[1].f)
        stock = _heard(x, hz, rate)
        meta["band.preset"].set(control.preset_names().index(PATCH))
        trimmed = _heard(x, hz, rate)
        landed = float(x.one.reg[TRIM].base)
        device_trim = float(meta[TRIM].base)
        x.one.reg["band.analyzer.1.reset"].fire()      # the node's band 1 to its stock strip
        off = _heard(x, hz, rate)
        control.selb = 1
        meta["band.reset"].fire()                      # the desk's reset: back to the patch's
        reset = _heard(x, hz, rate)
    finally:
        audio.sd.stop()
        bh.close()
    print(f"\n{BLACKHOLE} at {rate:g} Hz, a {hz:g} Hz tone on 13; lane@analyzer:1 sent, at most:"
          f"\n  stock strip     {stock:.3f}"
          f"\n  {PATCH:<15} {trimmed:.3f}  (node {TRIM} {landed:g})"
          f"\n  band 1 stock    {off:.3f}"
          f"\n  desk's reset    {reset:.3f}  (node {TRIM} {x.one.reg[TRIM].base:g}, "
          f"device {TRIM} {float(meta[TRIM].base):g})")
    assert stock > 0.2 and trimmed < stock - 0.1 and off > trimmed + 0.1
    assert landed == pytest.approx(-14.0) and x.one.reg[TRIM].base == pytest.approx(-14.0)
    assert reset < off - 0.1
    assert float(meta[TRIM].base) == pytest.approx(device_trim), "the device's band is untouched"
