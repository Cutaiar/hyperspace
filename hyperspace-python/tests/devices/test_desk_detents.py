"""An encoder on a radio group: a fixed travel per choice, wrapping, and the
travel short of a step said as `Param.lean`."""

from __future__ import annotations

from support.midi import cc, push, rig  # noqa: F401 — the fixture

from hyperspace.midi import DETENT_TICKS
from hyperspace.routing import Binding

PID = "probe.radio"


def _probe(rig, choices: int = 5):  # noqa: F811 — the fixture
    at = [0]
    p = rig.reg.enum(PID, "Probe", lambda: at[0], lambda v: at.__setitem__(0, v),
                     [str(i) for i in range(choices)], widget="radio")
    rig.midi.table.add(Binding("cc:0:60", PID, "abs", layer="preset", feedback="ring", ring=1))
    push(rig)                          # the ring is sent, and re-bases the encoder at choice 0
    return p


def test_a_choice_takes_the_same_travel_however_many_there_are(rig):  # noqa: F811
    p = _probe(rig)
    push(rig, cc(60, DETENT_TICKS - 1))
    assert p.base == 0 and p.lean == (DETENT_TICKS - 1) / DETENT_TICKS
    push(rig, cc(60, DETENT_TICKS))
    assert p.base == 1 and p.lean == 0.0


def test_turning_back_undoes_travel_that_made_no_step(rig):  # noqa: F811
    p = _probe(rig)
    push(rig, cc(60, 5))
    push(rig, cc(60, 2))
    assert p.base == 0 and p.lean == 2 / DETENT_TICKS


def test_the_first_choice_wraps_back_to_the_last_against_the_end_stop(rig):  # noqa: F811
    p = _probe(rig)
    for _ in range(DETENT_TICKS):      # the encoder repeats its end for each tick past it
        push(rig, cc(60, 0))
    assert p.base == 4
