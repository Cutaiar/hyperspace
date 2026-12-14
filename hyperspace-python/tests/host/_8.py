"""Helpers the deck tests share: two decks over one meta, a frame of both, the chase, and the fade over stand-ins."""

from __future__ import annotations

from types import SimpleNamespace

from support.analyzer import feed
from support.deck import _feed
from support.undo import DT, boot

from hyperspace.deck import Deck, Fade, Mix
from hyperspace.ghost import OneTracker
from hyperspace.pointer import Pointer
from hyperspace.routing import Binding


def pair(tmp_path):
    a = boot(tmp_path / "a")
    return a, Deck.beside(a.deck)


def one_pass(*pairs, chain=None, t=100.0):
    """One frame's pass in `app.frame`'s order: the lead's, then each deck
    off air's, each with its apply; `chain`'s lanes fed as the analyzer's."""
    for router, reg in pairs:
        if chain is not None:
            feed(router, chain)
        router.modulate(DT, t)
        reg.apply()


def frame(rig) -> None:
    """One frame as `app.frame` runs it: the macros', the feeds, the lead's pass
    first, then the other's, then the integrators."""
    r, meta = rig.r, rig.meta
    r.t += DT
    r.clock.tick(r.t)
    _feed(r.router.sources, r.t)
    on, off = meta.on_air, meta.off_air
    for d in (on, off):
        d.router.follow_macros()
    for d in (on, off):
        d.undo.tick(r.t)
    for d in (on, off):
        feed(d.router, rig.chain)
        d.router.modulate(DT, r.t)
        d.reg.apply()
    for d in (on, off):
        d.view.integrate(DT)


def chased(rig):
    """On air: a chase with a push still out on `shape.1.bright`, a real route."""
    one = rig.one
    one.table.add(Binding("axis:LX", "shape.1.bright", "push", 0.5))
    one.chase(True)
    for _ in range(20):
        frame(rig)
    one.chase(False)
    for _ in range(3):
        frame(rig)
    p = one.reg["shape.1.bright"]
    assert p._trim, "the proof needs a push out"
    return p


class _R:
    bg_alpha, max_frame, dim = 1.0, None, 1.0
    bands = ()

    mix_error = ""

    def __init__(self, log, name, boom=False):
        self.log, self.name, self.boom = log, name, boom
        self.hands_devices = OneTracker(None)
        self.fx = SimpleNamespace(dream_source=None,
                                  state=SimpleNamespace(values={"dream.1": {"on": True}}))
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
    return SimpleNamespace(effects=[SimpleNamespace(name="dream.1", file="dream")] if dreams else [],
                           wires=[])


def fade_of(log, k=0.0, dream=None, boom=False, dreams=True):
    a = SimpleNamespace(renderer=_R(log, "a"), reg="reg a", view="view a")
    b = SimpleNamespace(renderer=_R(log, "b", boom), reg="reg b", view="view b",
                        graph=SimpleNamespace(spec=_spec(dreams)))
    a.renderer.fx.dream_source = dream
    return Fade(a, b, Mix(xfade=k), None, dream=dream, make_target=_Target)


class Dream:
    def __init__(self):
        self.lent = []

    def lend(self, reg):
        self.lent.append(reg)


def fading(dreams=(True, True)):
    def deck(name, on):
        effects = [SimpleNamespace(name="dream.1", file="dream")] if on else []
        spec = SimpleNamespace(effects=effects, wires=[])
        return SimpleNamespace(reg=f"reg {name}", graph=SimpleNamespace(spec=spec),
                               renderer=SimpleNamespace(fx=SimpleNamespace(
                                   dream_source=None,
                                   state=SimpleNamespace(values={"dream.1": {"on": True}}))))

    a, b = deck("a", dreams[0]), deck("b", dreams[1])
    dream = Dream()
    mix = Mix()
    pointer = Pointer(a)
    a.renderer.fx.dream_source = dream
    return SimpleNamespace(a=a, b=b, fade=Fade(a, b, mix, None, dream=dream, pointer=pointer),
                           mix=mix, pointer=pointer, dream=dream)
