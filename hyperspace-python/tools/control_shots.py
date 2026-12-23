#!/usr/bin/env python3
"""Screenshots of the control window, one per page of the panel.

Runs the real app in-process for a few frames per page, cycling
``ui.page``, and reads the control window's framebuffer back after each
imgui render — so what lands in the output folder is exactly what the
window shows. A panel exception is re-raised (the app's loop
would otherwise swallow it into the hot-reload toast).

  HYPERSPACE_HOME=$(mktemp -d) uv run python tools/control_shots.py \
      [--mod | --bands | --hands] [--out <scratch>/control-shots]

The pictures land in ``--out``, else in a fresh temp folder; each path is
printed as it is written.

--mod holds a lane on a few params so the ghost markers show.
--bands feeds the analyser a synthetic signal — a kick, a
sweeping tone, hat bursts — with the audio engine switched on, so the
spectrogram fills and the legacy routes run live; adds a lane → band
route so the matrix's live bars show; and shoots the default analyzer's
pane on GRAPH (its node selected, as analyzer-editor.png) and the routing
page after the meters have settled.
--hands moves two synthetic hands — no SDK — through a
HandsIO on the app's own setup and shoots the HANDS page.
"""

from __future__ import annotations

import sys
import tempfile
import traceback
from pathlib import Path
from types import SimpleNamespace

import glfw
import numpy as np
from OpenGL import GL
from PIL import Image

from hyperspace import app, devices, hands, ui
from hyperspace.routing import Binding
from hyperspace.ui import PAGE_KEYS

OUT = (Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv
       else Path(tempfile.mkdtemp(prefix="hyperspace-control-shots-")))
SETTLE = 12          # frames on a page before the shot (imgui needs a frame or two)
MOD = "--mod" in sys.argv
BANDS = "--bands" in sys.argv
HANDS = "--hands" in sys.argv
MODULATED = {"shape.1.bright": 0.18, "shape.1.faces": 1.0, "shape.1.scale": 0.12,
             "pattern.1.mod.0": 0.3}

state = {"frame": 0, "panel": None, "shot": None, "router": None, "t": 0.0}
if HANDS:
    SETTLE = 150
    schedule = [(PAGE_KEYS.index("hands"), "hands"),
                (PAGE_KEYS.index("routing"), "routing-gated")]
elif BANDS:
    # the ring holds 4 s of frame time: settle long enough to fill it
    SETTLE = 600
    schedule = [(PAGE_KEYS.index("graph"), "analyzer-editor"),
                (PAGE_KEYS.index("routing"), "routing")]
else:
    schedule = list(enumerate(PAGE_KEYS))

_draw = ui.Panel.draw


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
        hs = {h.type.name.lower(): (hands.features(h), 1.0)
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


def draw(self, dt, fps):
    state["panel"] = self
    n = state["frame"]
    k = min(n // SETTLE, len(schedule) - 1)
    self.go_page(schedule[k][0])
    if BANDS and schedule[k][1] == "analyzer-editor" and n % SETTLE == 0:
        lst = self.audio.controls()
        if lst is not None:
            self.select_graph_node(f"device:{lst.id}")
    if HANDS and self.hand_settings is not None:
        if not isinstance(getattr(self.hands, "source", None), SynthHands):
            if self.hands is not None:      # a hands device open: drop the real tracker,
                self.hands.close()          # the shots must not depend on a camera
            self.hands = hands.HandsIO(self.hand_settings, source=SynthHands(), out=NullOut())
            self._hands_sel = self.hands.axis("right.pitch")
            a = self.hand_settings.axes[self._hands_sel]
            a.curve, a.deadzone, a.attack, a.decay = 0.5, 0.08, 0.05, 0.3
        # the HANDS page reads the tracker through the device registry, which
        # lists no Leap (DEBT leap-not-listed): the synthetic tracker is listed
        # as its hands device, never opened by it, and polled here
        listed = self.client.api.devices
        held = next((d for d in listed if d.kind == "hands"), None)
        if held is None:
            listed.devices.append(devices.HandsDevice("hands", {}, listed.ctx, io=self.hands))
        else:
            held.io = self.hands
        self.hands.poll(1 / 60, self.midi, state["router"])
        r = state["router"]
        if r is not None and not any(b.when for b in r.table.bindings):
            # just two hand routes, the same axis gated and not, so the
            # shot shows the picker both ways instead of 13 band rows
            for b in list(r.table.routes()):
                r.table.remove(b)
            y = self.hands.axis("right.y")
            gate = self.hands.gate_lane("right", "index")
            r.table.add(Binding(f"hand:{y}", "shape.1.bright", "push", 0.5,
                                when=f"hand:{gate}"))
            r.table.add(Binding(f"hand:{y}", "shape.1.speed", "push", 0.5))
            self.router = r
    if MOD:
        for pid, u in MODULATED.items():
            if pid in self.reg:             # a node's params exist while its node does
                self.reg[pid].modulate(u)
        self.reg.apply()
    if BANDS:
        a = self.audio
        if not a.on:
            # no stream: the frame's step reads what is pushed into the ring
            a._attach("mix", "synth", a.sr)
            lst = a.controls()
            if lst is not None:
                lst.chain.warm = 0
            r = state["router"]
            if r is not None and lst is not None:
                r.table.add(Binding(f"lane@{lst.id}:1", "shape.1.speed", "push", 0.25))
                self.router = r
        a._bus.push(synth(state["t"], int(a.rate / 60) + 64, a.rate))
        state["t"] += 1 / 60
    try:
        _draw(self, dt, fps)
    except Exception:  # noqa: BLE001 — surface it, the loop would swallow it
        traceback.print_exc()
        raise SystemExit(1)
    state["shot"] = schedule[k][1] if n % SETTLE == SETTLE - 1 else None
    state["frame"] = n + 1


class ShotRenderer(app.ControlRenderer):
    def render(self, draw_data):
        super().render(draw_data)
        name = state["shot"]
        if name is None:
            return
        w, h = glfw.get_framebuffer_size(self.window)
        raw = GL.glReadPixels(0, 0, w, h, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        px = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)[::-1]
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"{name}{'-mod' if MOD else ''}.png"
        Image.fromarray(px).save(path, optimize=True)
        print(f"wrote {path}")


class ShotRouter(app.Router):
    """The app's router, caught on construction so --bands can reach it."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        state["router"] = self


if __name__ == "__main__":
    ui.Panel.draw = draw    # DEBT: tools-drive-in-process-panel
    app.ControlRenderer = ShotRenderer
    app.Router = ShotRouter
    import os

    os.environ["HYPERSPACE_FRAMES"] = str(SETTLE * len(schedule) + 2)
    app.main(["--panel", "here"])        # the panel drawn in this process, where the shots patch it
