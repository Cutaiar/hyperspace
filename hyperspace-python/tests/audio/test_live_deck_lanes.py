"""Real audio through BlackHole 16ch: two decks each own an analyzer named
``bass``, deck 1's on channels 13–14 and deck 2's on 15–16. A tone played
into channel 13 raises deck 1's ``lane@bass`` alone; one into 15, deck 2's
alone. BlackHole loops each output channel back to the same input channel.

Channels 13–16 only: BlackHole mixes every client, and the live rig listens
on 1–12. Runs with ``HYPERSPACE_LIVE_AUDIO=1`` and BlackHole 16ch present."""

import os
import time

import numpy as np
import pytest
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import audio, devices

BLACKHOLE = "BlackHole 16ch"
LIT = 0.2          # a lane the tone reaches reads above this
DARK = 0.05        # a lane it must not reach stays below this
SECS = 2.0
FRAME = 1 / 60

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
    """A sine at `hz` into output channel `ch` (13–16 only) of BlackHole, for
    `SECS`; the other channels of the stream carry zeros."""
    assert 13 <= ch <= 16
    t = np.arange(int(rate * SECS)) / rate
    fade = np.minimum(1.0, np.minimum(t, SECS - t) / 0.05)
    audio.sd.play((0.3 * np.sin(2 * np.pi * hz * t) * fade).astype(np.float32),
                  samplerate=rate, device=BLACKHOLE, mapping=[ch])


def _peaks(x, secs: float) -> tuple[float, float]:
    """Each deck's loudest ``lane@bass`` reading over `secs` of real frames."""
    peak = [0.0, 0.0]
    end = time.monotonic() + secs
    while time.monotonic() < end:
        x.audio.step(FRAME)
        x.audio.publish(x.one.sources)
        for k, d in enumerate((x.one, x.two)):
            v = d.router.feeds.get("lane@bass")
            if v is not None:
                peak[k] = max(peak[k], float(np.max(v)))
        time.sleep(FRAME)
    return peak[0], peak[1]


def test_a_tone_raises_only_the_deck_whose_analyzer_taps_its_channel(tmp_path):
    info = _blackhole()
    rate = float(audio.sd.query_devices(info["index"])["default_samplerate"])
    x = _pointed(boot(tmp_path / "home"))
    x.audio = x.r.audio
    # the input opened as an audio-in device opens it, at the device's own rate
    bh = devices.AudioInDevice("bh", {"device": BLACKHOLE, "rate": rate},
                               devices.Context(audio=x.audio))
    bh.open()
    try:
        one = x.one.add_analyzer("bass", "bh", [13, 14])
        two = x.two.add_analyzer("bass", "bh", [15, 16])
        hz = float(one.chain.spec[1].f)
        quiet = _peaks(x, 1.5)
        _tone(13, hz, rate)
        on_13 = _peaks(x, SECS)
        audio.sd.wait()
        _peaks(x, 1.0)                    # let deck 1's lanes fall back
        _tone(15, hz, rate)
        on_15 = _peaks(x, SECS)
        audio.sd.wait()
    finally:
        audio.sd.stop()
        bh.close()
    print(f"\n{BLACKHOLE} at {rate:g} Hz, a {hz:g} Hz tone; lane@bass peaks (deck 1, deck 2):"
          f"\n  silence     {quiet[0]:.3f}  {quiet[1]:.3f}"
          f"\n  tone on 13  {on_13[0]:.3f}  {on_13[1]:.3f}"
          f"\n  tone on 15  {on_15[0]:.3f}  {on_15[1]:.3f}")
    assert one.live and two.live
    assert on_13[0] > LIT and on_13[1] < DARK
    assert on_15[1] > LIT and on_15[0] < DARK
