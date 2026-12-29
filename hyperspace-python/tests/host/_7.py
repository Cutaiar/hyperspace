"""Helpers the tests of this batch share: the fade over stand-ins, the warm draw, and the real mix pass."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from support.app_boundary import _Ctx, _rig_root, _rig_slots, _SwapGlfw

from hyperspace import app
from hyperspace.deck import Fade, Mix
from hyperspace.ghost import OneTracker
from hyperspace.pointer import Pointer


class _R:
    bg_alpha, max_frame, dim = 1.0, None, 1.0
    bands = ()

    mix_error = ""

    def __init__(self, log, name, boom=False):
        self.log, self.name, self.boom = log, name, boom
        self.hands_devices = OneTracker(None)
        self.fx = SimpleNamespace(dream_source=None,
                                  state=SimpleNamespace(values={"dream": {"on": True}}))
        self.calls = []
        self.released = 0

    def release_sized(self):
        self.released += 1

    def draw_outputs(self, s, w, h, dpr, views, t_now=None):
        self.log.append(f"draw {self.name}")
        self.calls.append(views)
        if self.boom:
            raise RuntimeError("deck 2 is broken")


class _Target:
    def __init__(self, ctx):
        self.tex = SimpleNamespace(size=None)
        self.sizes = []
        self.released = 0

    def fit(self, size):
        self.sizes.append(size)
        self.tex.size = size
        return f"fbo{size}"

    def release(self):
        self.released += 1


def _spec(dreams=True):
    """A stand-in graph spec: a `dream` instance of the effect, or none."""
    effects = [SimpleNamespace(name="dream.1", file="dream")] if dreams else []
    return SimpleNamespace(effects=effects, wires=[])


def _fade(log, k=0.0, dream=None, boom=False, dreams=True):
    a = SimpleNamespace(renderer=_R(log, "a"), reg="reg a", view="view a")
    b = SimpleNamespace(renderer=_R(log, "b", boom), reg="reg b", view="view b",
                        graph=SimpleNamespace(spec=_spec(dreams)))
    a.renderer.fx.dream_source = dream
    return Fade(a, b, Mix(xfade=k), None, dream=dream, make_target=_Target)


def _draw(monkeypatch, fade, log, n=1):
    g = _SwapGlfw(log, {"w1": (1600, 1000)})
    monkeypatch.setattr(app, "glfw", g)
    slots = _rig_slots(*("x" * n))
    slots[0].switches.flip_x, slots[0].switches.dim = True, 0.4
    app._draw_render(fade.on_air.renderer, _Ctx(log), object(), slots, _rig_root(log, slots, g),
                     flush=lambda: None, fade=fade)
    return slots


class _Dream:
    def __init__(self):
        self.lent = []

    def lend(self, reg):
        self.lent.append(reg)


def _fading(dreams=(True, True)):
    def deck(name, on):
        effects = [SimpleNamespace(name="dream.1", file="dream")] if on else []
        spec = SimpleNamespace(effects=effects, wires=[])
        return SimpleNamespace(reg=f"reg {name}", graph=SimpleNamespace(spec=spec),
                               renderer=SimpleNamespace(fx=SimpleNamespace(
                                   dream_source=None,
                                   state=SimpleNamespace(values={"dream": {"on": True}}))))

    a, b = deck("a", dreams[0]), deck("b", dreams[1])
    dream = _Dream()
    mix = Mix()
    pointer = Pointer(a)
    a.renderer.fx.dream_source = dream
    return SimpleNamespace(a=a, b=b, fade=Fade(a, b, mix, None, dream=dream, pointer=pointer),
                           mix=mix, pointer=pointer, dream=dream)


class _Tgt:
    def __init__(self, ctx=None):
        self.tex = object()
        self.released = False

    def fit(self, size):
        return self

    def release(self):
        self.released = True


def _warming(dreams=(False, False)):
    f = _fading(dreams)
    f.fade.make_target = _Tgt
    log = []
    for d, name in ((f.a, "a"), (f.b, "b")):
        d.view = name
        r = d.renderer
        r.reset_delays = lambda name=name: log.append(f"reset {name}")
        r.release_sized = lambda: None
        r.draw_outputs = lambda s, w, h, dpr, views: log.append(f"draw {s}")
    f.log = log
    return f


def _land(deck):
    deck.graph.spec = SimpleNamespace(effects=[], wires=[])


def _solid(ctx, size, rgba):
    tex = ctx.texture(size, 4)
    tex.write(np.tile(np.array(rgba, dtype=np.uint8), (size[1], size[0], 1)).tobytes())
    return tex


def _target(ctx, size, rgba):
    tex = _solid(ctx, size, rgba)
    return tex, ctx.framebuffer(color_attachments=[tex])


def _renderer(ctx):
    from hyperspace.render import Renderer
    return Renderer(ctx)


def _read(fbo, size):
    return np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(size[1], size[0], 4)
