"""The registry rig the routing tests share with other test files."""

from pathlib import Path
from types import SimpleNamespace

from hyperspace import envelope, hands, lfo, sequencer, tempo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.control import Control
from hyperspace.deck import Mix, register_xfade
from hyperspace.library import Library
from hyperspace.overlay import Output
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import TAB_KEYS
from hyperspace.view import PATTERN, ViewState


def rig(sr: float = 48_000.0, tmp_path: Path | None = None, full: bool = False):
    """A registry over a legacy-layout analyzer, with the faces pattern node
    (`pattern.1`) and an instancing node (`instances.1`); `full` adds the app-level
    params (panel, audio transport, overlay, themes) the factory table names."""
    chain = Analyzer(Analyser(sr), default_params(), layout=legacy_layout())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain, on=True)
    view = ViewState()
    lib = Library(tmp_path) if full else None
    project = lib.install if full else None
    reg = build_registry(view, control, audio, project)
    # the faces pattern node, as a loadable patch's graph that holds it declares it
    declare_nodes(reg, "pattern", [PATTERN])
    # an instancing node, as a graph that copies the shape declares it
    declare_nodes(reg, "instances", ["instances.1"])
    if full:
        lib.attach(reg)
    if full:
        reg.toggle("ui.panel", "Panel", lambda: True, lambda v: None)
        reg.toggle("ui.cheatsheet", "Sheet", lambda: True, lambda v: None)
        for word in (*range(TAB_KEYS), "prev", "next"):
            reg.trigger(f"ui.tab.{word}", f"Tab {word}", lambda: None)
        reg.trigger("audio.restart", "Restart", lambda: None)
        reg.trigger("audio.stop", "Stop", lambda: None)
        reg.toggle("audio.play", "Play", lambda: False, lambda v: None)
        Output(None, None).register(reg)
        register_xfade(reg, Mix())
        clock = tempo.Clock(now=lambda: 0.0)
        tempo.register(reg, clock)
        lfos = lfo.LFOs(seed=1)
        lfo.register(reg, lfos, clock)
        # the envelopes and the sequencer (seq-demo's ids)
        envelope.register(reg, envelope.Envelopes(), clock)
        sequencer.register(reg, sequencer.Sequencer(), clock)
        hands.register(reg, hands.HandSettings.from_config({}))  # the global track knobs
    return SimpleNamespace(reg=reg, view=view, control=control, audio=audio, chain=chain,
                           lib=lib, lfos=lfos if full else None, clock=clock if full else None)


def legacy6_routes() -> list:
    """The reference's band → plane table and shader inputs, as routes: the
    house presets' performer rows.

    The rate rows push dir · ROT_DEPTH · gain · u with u = out / CEIL, which
    on a base of 0 is dir · out · DRIVE · gain on the plane in rate units.
    The pattern rows push PATTERN_DEPTH · u on their base of 1: the input
    rises by PATTERN_DEPTH · out.
    """
    from hyperspace.bands import BANDS
    from hyperspace.routing import PATTERN_DEPTH, ROT_DEPTH, Binding

    rows = [Binding(f"lane:{i}", f"shape.1.rate.{b.pl}", "push", b.dir * ROT_DEPTH,
                    scale="master.gain") for i, b in enumerate(BANDS)]
    rows += [Binding(f"lane:{i}", f"pattern.1.mod.{i}", "push", PATTERN_DEPTH)
             for i in range(len(BANDS))]
    return rows
