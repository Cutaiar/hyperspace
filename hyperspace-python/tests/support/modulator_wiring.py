"""Helpers shared by the modulator-wiring tests: a registry/router rig on a
hand-ticked clock, the frame step, an envelope preset and the app builder."""

from types import SimpleNamespace

from hyperspace import envelope, lfo, sequencer
from hyperspace.envelope import Envelopes
from hyperspace.lfo import LFOs
from hyperspace.params import Registry
from hyperspace.routing import Bindings, Router
from hyperspace.sequencer import Sequencer
from hyperspace.tempo import Clock
from hyperspace.tempo import register as register_tempo


def rig(routes=()):
    """A registry with the clock, four LFOs, the envelopes and the
    sequencer, a target param `t.x` (0–1) and a trigger `t.hit` that
    counts; a router stepping all of it, as app.main wires it."""
    reg = Registry()
    clock = Clock(now=lambda: 0.0)
    lfos, envs, seq = LFOs(seed=1), Envelopes(), Sequencer()
    register_tempo(reg, clock)
    lfo.register(reg, lfos, clock)
    envelope.register(reg, envs, clock)
    sequencer.register(reg, seq, clock)
    box = SimpleNamespace(x=0.0, hits=[])
    reg.continuous("t.x", "x", lambda: box.x, lambda v: setattr(box, "x", float(v)),
                   group="view")
    reg.trigger("t.hit", "hit", lambda: box.hits.append(clock.t), group="view")
    router = Router(reg, Bindings(list(routes)))
    router.use_lfos(lfos, clock)
    router.use_bank(envs, clock)
    router.use_sequencer(seq, envs)
    return SimpleNamespace(reg=reg, clock=clock, lfos=lfos, envs=envs, seq=seq,
                           router=router, box=box)


def frame(r, t: float, dt: float = 1 / 60) -> None:
    r.clock.tick(t)
    r.router.modulate(None, dt, t)
    r.reg.apply()


def one_shot(r, n: int, attack=0.1, decay=0.2, release=0.3) -> None:
    """Envelope n as a drum hit: linear, no hold, sustain 0."""
    reg = r.reg
    reg[f"env.{n}.mode"].set(envelope.ONE_SHOT)
    reg[f"env.{n}.attack"].set(attack)
    reg[f"env.{n}.decay"].set(decay)
    reg[f"env.{n}.sustain"].set(0.0)
    reg[f"env.{n}.release"].set(release)


def make_app(tmp_path, env_seq: bool = True):
    """The app's registry, library, router and loadable patches over `tmp_path`;
    `env_seq` False is a build with no envelopes and no sequencer. (It lives in `hyperspace.headless.make_app`, so
    tools/migrate_library.py saves through the same app without importing a
    test.)"""
    
    from hyperspace import headless

    return headless.make_app(tmp_path, env_seq)
