"""Real audio through BlackHole 16ch into an analyzer node made on the GRAPH page:
added from the canvas's add menu, pointed at the BlackHole bus and at channels
13–14 by its pane's own controls (the source combo and the channel chips), its
band 1 cabled to ``shape.1.bright``. A tone into 13 moves the param, one into 15
does not. BlackHole loops each output channel back to the same input channel.

Channels 13–16 only: BlackHole mixes every client, and the live rig listens
on 1–12. Runs with ``HYPERSPACE_LIVE_AUDIO=1`` and BlackHole 16ch present."""

import os
import time

import numpy as np
import pytest
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import audio, devices, graphview, ui_analyzer_node, ui_graph, ui_menu
from hyperspace.deck import AnalyzerNodes

BLACKHOLE = "BlackHole 16ch"
TARGET = "shape.1.bright"
NODE = "analyzer:analyzer"
MOVED = 0.05       # the param moves past this off its base under the tone
STILL = 0.01       # …and stays within this of it otherwise
HEARD = 0.2        # the node's band 1 rises past this under the tone
QUIET = 0.05       # …and stays under this otherwise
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
    """A sine at `hz` into output channel `ch` (13–16 only) of BlackHole, for `SECS`."""
    assert 13 <= ch <= 16
    t = np.arange(int(rate * SECS)) / rate
    fade = np.minimum(1.0, np.minimum(t, SECS - t) / 0.05)
    audio.sd.play((0.3 * np.sin(2 * np.pi * hz * t) * fade).astype(np.float32),
                  samplerate=rate, device=BLACKHOLE, mapping=[ch])


def _swing(r, secs: float) -> tuple[float, float]:
    """How far `TARGET` moves off its base, and the node's band 1 lane at most,
    over `secs` of real frames."""
    p = r.reg[TARGET]
    base, most, lane = float(p.base), 0.0, 0.0
    end = time.monotonic() + secs
    while time.monotonic() < end:
        r.eng.step(FRAME)
        r.eng.publish(r.router.sources)
        r.router.modulate(FRAME)
        r.reg.apply()
        most = max(most, abs(float(p.value) - base))
        v = r.router.lanes.feeds.get("lane@analyzer")
        lane = max(lane, float(v[1]) if v is not None else 0.0)
        time.sleep(FRAME)
    return most, lane


def test_a_node_made_on_the_page_hears_its_channels_and_no_other(tmp_path, monkeypatch):
    info = _blackhole()
    rate = float(audio.sd.query_devices(info["index"])["default_samplerate"])
    eng = audio.AudioEngine()
    bh = devices.AudioInDevice("bh", {"device": BLACKHOLE, "rate": rate},
                               devices.Context(audio=eng))
    bh.open()
    try:
        with build_rig(tmp_path, audio=eng) as r:
            gs = r.loaded_patch.graph
            gs.analyzers = AnalyzerNodes(r.reg, r.router.lanes, eng)
            r.eng, r.panel.desk = eng, False
            d = Driver(step=lambda: frame(r.panel, "graph"))
            d.record(monkeypatch.setattr)
            d.run(d.wait(2))
            m = ui_menu.Menu("t")       # the canvas's add menu
            ui_graph.picker(r.panel, ui_graph._state(r.panel)["view"], None, m)
            assert m.pick(f"graph.pick.{graphview.ANALYZER}")
            r.panel.select_graph_node(NODE)
            d.run(d.wait(4))
            d.run(d.pick("analyzer.analyzer.source", ui_analyzer_node.sources(eng).index("bh")),
                  d.park(), d.wait(3))
            for ch in (13, 14, 1):
                d.run(d.click(f"analyzer.analyzer.ch.{ch}"), d.park(), d.wait(2))
            (a,) = gs.spec.analyzers
            assert (a.source, [c for c, _ in a.taps]) == ("bh", [13, 14])
            ui_graph.connect(r.panel, "out:lane@analyzer:1", f"mod:{TARGET}")
            (row,) = [b for b in r.router.table.routes() if b.target == TARGET]
            assert row.source == "lane@analyzer:1"
            row.value = 0.6
            r.reg[TARGET].set(0.2)
            lst = gs.analyzers.held["analyzer"]
            hz = float(lst.chain.spec[1].f)
            quiet = _swing(r, 1.5)
            _tone(13, hz, rate)
            on_13 = _swing(r, SECS)
            audio.sd.wait()
            _swing(r, 1.5)                   # let the lane fall back
            _tone(15, hz, rate)
            on_15 = _swing(r, SECS)
            audio.sd.wait()
    finally:
        audio.sd.stop()
        bh.close()
    print(f"\n{BLACKHOLE} at {rate:g} Hz, a {hz:g} Hz tone; node {a.id} on {a.source} "
          f"taps {list(a.taps)}; ({TARGET} off its base, lane@analyzer:1) at most:"
          f"\n  silence     {quiet[0]:.3f}  {quiet[1]:.3f}"
          f"\n  tone on 13  {on_13[0]:.3f}  {on_13[1]:.3f}"
          f"\n  tone on 15  {on_15[0]:.3f}  {on_15[1]:.3f}")
    assert on_13[1] > HEARD and quiet[1] < QUIET and on_15[1] < QUIET
    assert on_13[0] > MOVED and quiet[0] < STILL and on_15[0] < STILL
