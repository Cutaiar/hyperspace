"""Real audio through BlackHole 16ch into the on-air deck's analyzer node, with
the desk's controls on it: deck 1, on air, holds node ``analyzer`` on channels
13–14. A band patch opened from the desk (``band.preset``) changes how the
node's band 1 answers a tone on 13; with that band's trim moved off the
patch's, the node's own band reset and the desk's (``band.reset``) each put it
back to the patch's.
BlackHole loops each output channel back to the same input channel.

Channels 13–16 only: BlackHole mixes every client, and the live rig listens
on 1–12. Runs with ``HYPERSPACE_LIVE_AUDIO=1`` and BlackHole 16ch present."""

import os
import time

import numpy as np
import pytest
from built import patch
from support import band_presets, live_audio
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import audio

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
    live_audio.play(ch, hz, SECS)


def _peak(x, secs: float) -> tuple[float, float]:
    """Over `secs` of real frames, the highest ``lane@analyzer:1`` a sink would
    send, and the loudest sample the bus took in on channel 13."""
    most = raw = 0.0
    end = time.monotonic() + secs
    while time.monotonic() < end:
        x.audio.step(FRAME)
        x.audio.publish()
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
        live_audio.wait()
        if raw > 0.0:
            return got
        live_audio.stop()
        time.sleep(1.0)
    pytest.fail(f"no tone reached {BLACKHOLE} channel 13 in {TRIES} tries")


def _stock_band_1(x, node) -> None:
    """Band 1 of `node` set to its stock strip param by param, as a hand would."""
    from hyperspace.analyzer import band_strip, stock_values
    strip = band_strip(stock_values(node.chain.band_names), node.chain.n, bands=(1,))
    for pid, v in strip.items():
        x.one.reg[f"band.analyzer.{pid.partition('.')[2]}"].set(v)


def test_a_desk_band_patch_and_reset_reach_the_on_air_node(tmp_path):
    info = _blackhole()
    rate = float(audio.sd.query_devices(info["index"])["default_samplerate"])
    home = tmp_path / "home"
    x = _pointed(boot(home))
    band_presets.seed(home)
    x.audio, control = x.r.audio, x.r.control
    meta = x.one.reg.meta_reg
    bh = live_audio.open_input(x.audio, "bh")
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
        _stock_band_1(x, node)                         # band 1 off the patch, by hand
        off = _heard(x, hz, rate)
        x.one.reg["band.analyzer.1.reset"].fire()      # the node's own reset: back to the patch's
        own = _heard(x, hz, rate)
        _stock_band_1(x, node)
        control.selb = 1
        meta["band.reset"].fire()                      # the desk's reset: back to the patch's
        reset = _heard(x, hz, rate)
    finally:
        live_audio.stop()
        bh.close()
    print(f"\n{BLACKHOLE} at {rate:g} Hz, a {hz:g} Hz tone on 13; lane@analyzer:1 sent, at most:"
          f"\n  stock strip     {stock:.3f}"
          f"\n  {PATCH:<15} {trimmed:.3f}  (node {TRIM} {landed:g})"
          f"\n  band 1 stock    {off:.3f}"
          f"\n  node's reset    {own:.3f}"
          f"\n  desk's reset    {reset:.3f}  (node {TRIM} {x.one.reg[TRIM].base:g})")
    assert stock > 0.2 and trimmed < stock - 0.1 and off > trimmed + 0.1
    assert landed == pytest.approx(-14.0) and x.one.reg[TRIM].base == pytest.approx(-14.0)
    assert own < off - 0.1 and reset < off - 0.1
