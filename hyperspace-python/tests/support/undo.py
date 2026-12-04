"""Helpers the undo tests share with other test modules."""

import math
from pathlib import Path
from types import SimpleNamespace

import mido
from conftest import opened_last

from hyperspace import hands, lfo, routing, tempo, undo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.deck import Deck, Mix, meta_stack, register_xfade
from hyperspace.library import Library
from hyperspace.midi import MidiIO
from hyperspace.overlay import Output
from hyperspace.routing import Bindings, bindings_path

DT = 1 / 60


SETTLE = math.ceil(undo.SETTLE_S / DT) + 3      # frames that end a step for sure


def boot(home, show: str | None = None, *, fx=None, ghost=None, sources=None, lfos=None):
    """app.main's construction order, headless, over `home` (opening `show`
    last when one is named). The deck is `Deck.build`'s, the one order
    `app.main` runs too; the rig around it is stand-ins: no GL (no renderer), a namespace for the audio
    engine, a bare `Output`, the panel's params without imgui, and one
    `MidiIO` over fake ports. `sources`: shared
    sources (routing_sources.Sources) for the deck's router to read, as a
    second deck's would; None, its own. `lfos`: the bank the deck starts
    with; None, four seeded LFOs."""
    if show:
        opened_last(home, show)
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain, on=True)
    lib = Library(home, period=0.0)
    # the meta controller's own wiring, before the deck (as app.main): the band hooks
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})
    lib.on_load("band", control.scene_loaded)
    control.library = lib
    r = SimpleNamespace(t=100.0)
    inp, out = FakeIn(), FakeOut()

    def hands_setup(reg):
        r.settings = hands.HandSettings.from_config({})
        hands.register(reg, r.settings)
        return r.settings

    def outputs_setup(reg):
        r.output = Output(None, None)
        r.output.register(reg)
        r.mix = Mix()
        register_xfade(reg, r.mix)
        return r.output

    def load_table(reg):
        # the desk's shared meta params before attach, as app.main has them:
        # declared late, desk.slew would read as an unsaved show
        table = Bindings.load(bindings_path(home), legacy_midi=None)
        routing.register_desk(reg, table)
        return table

    def panel_setup(reg, view, **handles):
        # the panel's own params, declared as ui.Panel declares them (no imgui)
        from hyperspace.ui import Panel
        Panel._register_panel_params(SimpleNamespace(reg=reg, open=True, cheatsheet=True,
                                                     desk=True, page=1))

    def devices_setup(reg, router, learn, **made):
        r.midi = MidiIO(reg, router.table, inp=inp, out=out, learner=learn)
        return r.midi

    deck = Deck.build(library=lib, control=control, audio=audio, table=load_table,
                      fx=fx, ghost=ghost,
                      # shared sources bring their one clock
                      clock=(sources.clock if sources is not None and sources.clock
                             is not None else tempo.Clock(now=lambda: r.t)),
                      lfos=lfos if lfos is not None else lfo.LFOs(seed=1),
                      hands=hands_setup, outputs=outputs_setup, panel=panel_setup,
                      devices=devices_setup, sources=sources)
    # the meta controller's stack, as `MetaController` builds it
    meta_undo = meta_stack(deck)
    undo.install_meta(meta_undo)
    r.__dict__.update(lib=lib, reg=deck.reg, view=deck.view, control=control, chain=chain,
                      audio=audio, router=deck.router, table=deck.table, loaded_patch=deck.loaded_patch,
                      clock=deck.clock, lfos=deck.lfos, learn=deck.learn, inp=inp,
                      out=out, undo=deck.undo, envs=deck.envs, seq=deck.seq, home=Path(home),
                      deck=deck, meta_undo=meta_undo)
    return r


def frames(r, n: int = 1, *, hand=None, lanes: bool = False) -> None:
    """`n` frames in app.frame's order. `hand(t)` is the hand lanes' vector
    for the frame (None: no tracker feeds)."""
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.midi.poll()
        r.router.follow_macros()
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        if hand is not None:
            r.router.feed("hand", hand(r.t))
        r.router.modulate(r.chain if lanes else None)
        r.reg.apply()
        r.view.integrate(DT)


def settle(r) -> None:
    frames(r, SETTLE)


def labels(r) -> list[str]:
    return [s.label for s in r.undo.stack]


def cc(control, value, channel=0):
    return mido.Message("control_change", channel=channel, control=control, value=value)


class FakeIn:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class FakeOut:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)
