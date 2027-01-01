#!/usr/bin/env python3
"""Screenshots of the control window, one per page of the panel.

Runs an engine and a panel process (`tools/app_driver.py`), cycles ``ui.page``
and pictures the panel's window once each page has settled, so what lands in
the output folder is exactly what the window shows. A script that fails, or a
failure of its part in the engine, exits 1.

  uv run python tools/control_shots.py [--mod | --bands | --hands] \
      [--out <scratch>/control-shots]

The pictures land in ``--out``, else in a fresh temp folder; each path is
printed once the run is done. The home is a fresh temp one, or ``--home``'s.

--mod holds a lane on a few params so the ghost markers show.
--bands feeds the analyser a synthetic signal — a kick, a
sweeping tone, hat bursts — with the audio engine switched on, so the
spectrogram fills and the legacy routes run live; adds a lane → band
route so the matrix's live bars show; and shoots the default analyzer's
pane on GRAPH (its node selected, as analyzer-editor.png) and the routing
page after the meters have settled. A home that lists no analyzer (a fresh
one with no audio interface plugged in) has no route and no pane to show.
--hands moves two synthetic hands — no SDK — through a
HandsIO on the engine's own setup and shoots the HANDS page.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from hyperspace import devices, hands
from hyperspace.hands import leapwire
from hyperspace.routing import Binding
from hyperspace.ui import PAGE_KEYS

SETTLE = 30          # panel frames on a page before the shot
FILL_S = 4.5         # seconds of sound pushed before the spectrogram is full
MODULATED = {"shape.1.bright": 0.18, "shape.1.faces": 1.0, "shape.1.scale": 0.12,
             "pattern.1.mod.0": 0.3}


class SynthHands:
    """Two hands drifting through the box: the left circling slowly, the
    right tilting and rising — what the camera would report."""

    status, on = "synthetic", True

    def __init__(self):
        self.seq = 0

    def latest(self):
        self.seq += 1
        t = self.seq / 60
        pal = lambda x, y, z, nrm, d: SimpleNamespace(
            position=_v(x, y, z), normal=_v(*nrm), direction=_v(*d), width=90.0)

        def digits(obj, phase):
            """Fingers pinching in turn, so the switch row has something
            to show: each finger closes a quarter-cycle after the last."""
            obj.thumb = SimpleNamespace(distal=SimpleNamespace(next_joint=_v(0, 0, 0)))
            for i, f in enumerate(hands.PINCHES):
                gap = 12 + 48 * (0.5 + 0.5 * np.cos(t * 0.9 + phase + i * 1.6))
                setattr(obj, f, SimpleNamespace(
                    distal=SimpleNamespace(next_joint=_v(gap, 0, 0))))
            return obj
        left = SimpleNamespace(
            type=SimpleNamespace(name="Left"), confidence=1.0, grab_strength=0.0,
            pinch_strength=0.0, grab_angle=0.0, pinch_distance=80.0,
            palm=pal(-110 + 50 * np.cos(t), 190 + 30 * np.sin(t * 0.7), 40 * np.sin(t),
                     (0.3 * np.sin(t), -1, 0), (0, 0, -1)))
        a = 0.6 * np.sin(t * 1.3)
        right = SimpleNamespace(
            type=SimpleNamespace(name="Right"), confidence=1.0, grab_strength=0.0,
            pinch_strength=0.0, grab_angle=0.0, pinch_distance=80.0,
            palm=pal(120, 150 + 150 * (0.5 + 0.5 * np.sin(t * 0.5)), -30,
                     (0, -1, 0), (0, np.sin(a), -np.cos(a))))
        hs = {h.type.name.lower(): (leapwire.features(h), 1.0)
              for h in (digits(left, 0.0), digits(right, 2.2))}
        return self.seq, t, hs


def _v(x, y, z):
    return SimpleNamespace(x=float(x), y=float(y), z=float(z))


class NullOut:
    name = "Hyperspace Hands (shots)"

    def send(self, m):
        pass


def synth(t0: float, n: int, sr: float) -> np.ndarray:
    """A bar of fake music: kick every half second, a tone sweeping
    200 Hz → 2 kHz over four seconds, hats on the off-beats, a noise floor."""
    t = t0 + np.arange(n) / sr
    beat = t % 0.5
    kick = np.sin(2 * np.pi * (55 + 40 * np.exp(-beat * 20)) * beat) * np.exp(-beat * 9)
    sweep = np.sin(2 * np.pi * 200 * 10 ** ((t % 4.0) / 4.0) * t) * 0.35
    hat = np.random.default_rng(int(t0 * 1000)).standard_normal(n) * 0.25
    hat *= np.exp(-((t + 0.25) % 0.5) * 30)
    floor = np.random.default_rng(int(t0 * 7919)).standard_normal(n) * 0.004
    return (kick + sweep + hat + floor).astype(np.float64)


# ---- the engine's side ----

def modulate(e):
    """A lane's push held on each of `MODULATED`, every frame."""
    while True:
        reg = e.host.reg
        for pid, u in MODULATED.items():
            if pid in reg:              # a node's params exist while its node does
                reg[pid].modulate(u)
        reg.apply()
        yield


def sound(e):
    """The synthetic signal pushed into the analyzers' ring every frame."""
    a = e.host.audio
    if not a.on:
        # no stream: the frame's step reads what is pushed into the ring
        a._attach("mix", "synth", a.sr)
        lst = a.controls()
        if lst is not None:
            lst.chain.warm = 0
            e.host.router.table.add(Binding(f"lane@{lst.id}:1", "shape.1.speed", "push", 0.25))
    t = 0.0
    while True:
        a._bus.push(synth(t, int(a.rate / 60) + 64, a.rate))
        t += 1 / 60
        e.state.sound_s = t
        yield


def filled(e):
    """Wait for `FILL_S` of sound; the default analyzer's id, or None."""
    while getattr(e.state, "sound_s", 0.0) < FILL_S:
        yield
    lst = e.host.audio.controls()
    return None if lst is None else lst.id


def move_hands(e):
    """Two synthetic hands on the engine's own setup, listed as its hands
    device and polled every frame; two routes from one of them, one gated."""
    devs, router = e.host.devices, e.host.router
    settings = devs.ctx.hand_settings
    io = hands.HandsIO(settings, source=SynthHands(), out=NullOut())
    axis = io.axis("right.pitch")
    a = settings.axes[axis]
    a.curve, a.deadzone, a.attack, a.decay = 0.5, 0.08, 0.05, 0.3
    # the registry lists no Leap (DEBT leap-not-listed): the synthetic tracker
    # is listed as its hands device, never opened by it, and polled here
    held = next((d for d in devs.devices if d.kind == "hands"), None)
    if held is None:
        devs.devices.append(devices.HandsDevice("hands", {}, devs.ctx, io=io))
    else:
        held.io = io
    # just two hand routes, the same axis gated and not, so the shot shows
    # the picker both ways instead of every band row
    for b in list(router.table.routes()):
        router.table.remove(b)
    y = io.axis("right.y")
    gate = io.gate_lane("right", "index")
    router.table.add(Binding(f"hand:{y}", "shape.1.bright", "push", 0.5, when=f"hand:{gate}"))
    router.table.add(Binding(f"hand:{y}", "shape.1.speed", "push", 0.5))
    e.state.hands = io
    return axis


def poll_hands(e):
    while True:
        e.state.hands.poll(1 / 60, e.host.devices.adapter("midi"), e.host.router)
        yield


# ---- the panel's side ----

def shots(mod: bool, bands: bool, hands_shot: bool):
    """The panel script for these flags."""
    if hands_shot:
        schedule = [("hands", "hands"), ("routing", "routing-gated")]
    elif bands:
        schedule = [("graph", "analyzer-editor"), ("routing", "routing")]
    else:
        schedule = [(key, key) for key in PAGE_KEYS]

    def script(d, panel, h):
        if mod:
            h.start("modulate")
        analyzer = None
        if bands:
            h.start("sound")
            analyzer = yield from h.engine("filled")
            if analyzer is None:
                print("no analyzer listed: analyzer-editor.png shows none, and no lane is routed")
        if hands_shot:
            panel._hands_sel = yield from h.engine("move_hands")
            h.start("poll_hands")
        for key, name in schedule:
            panel.go_page(PAGE_KEYS.index(key))
            if name == "analyzer-editor" and analyzer is not None:
                panel.select_graph_node(f"device:{analyzer}")
            yield from d.wait(SETTLE)
            yield from h.shot(f"{name}{'-mod' if mod else ''}")
            yield
    return script


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mod", action="store_true")
    ap.add_argument("--bands", action="store_true")
    ap.add_argument("--hands", action="store_true")
    ap.add_argument("--out", type=Path, help="default: a fresh temp folder")
    ap.add_argument("--home", type=Path, help="a home to use (default: a fresh temp folder)")
    a = ap.parse_args()
    out = a.out or Path(tempfile.mkdtemp(prefix="hyperspace-control-shots-"))

    import app_driver

    code = app_driver.run(Path(__file__), out, every=10**9, home=a.home, script=shots(a.mod, a.bands, a.hands))
    for path in sorted(out.glob("*.png")):
        print(f"wrote {path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
