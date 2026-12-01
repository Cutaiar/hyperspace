"""Each bank voice steps at its own node and publishes to the router the same frame."""

import math

import pytest

from hyperspace import modgraph
from hyperspace.lfo import REST, SHAPES, LFOs, register
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.tempo import Clock
from hyperspace.tempo import register as register_tempo

DT = 1 / 60


def rig(ids=None):
    reg = Registry()
    c = Clock(now=lambda: 0.0)
    lfos = LFOs(seed=1)
    register_tempo(reg, c)
    register(reg, lfos, c)
    if ids is not None:
        lfos.set(ids)
    return reg, c, lfos


@pytest.mark.parametrize("ids, src, dst, idle", [
    (None, 1, 2, 4),
    ([1, 3, 7], 3, 7, 1),
])
def test_an_lfo_owning_another_lfos_depth_changes_its_output_the_same_frame(ids, src, dst, idle):
    """LFO src pushes the depth of LFO dst, centred on the LFO rest of 0.5.
    The LFOs step inside the pass in dependency order: src first, then the
    depth lands, then dst steps on it, the same frame."""
    reg, c, lfos = rig(ids)
    one, two = lfos.voice(src), lfos.voice(dst)
    one.shape, one.rate = SHAPES.index("sine"), 1.0    # a quarter cycle per frame below
    one.depth = 1.0                                     # the full swing
    two.depth = 0.0                                     # silent on its own
    two.shape, two.rate = SHAPES.index("square"), 1.0
    if ids:
        reg[f"lfo.{dst}.depth"].set(0.0)
    table = Bindings([Binding(f"lfo:{src - 1}", f"lfo.{dst}.depth", "push", 1.0)])
    router = Router(reg, table)
    router.use_lfos(lfos, c)
    depth = reg[f"lfo.{dst}.depth"]
    dt = 0.25

    def frame(t):
        c.tick(t)
        router.modulate(None, dt, now=t)
        reg.apply()

    assert table.owner(f"lfo.{dst}.depth") is table.bindings[0]
    frame(0.25)
    assert lfos.outputs[src - 1] == pytest.approx(1.0)          # sine at its crest
    assert depth.modulated and depth.base == 0.0
    assert two.depth == pytest.approx(0.5)                       # 1.0 * (1.0 - rest 0.5)
    assert lfos.outputs[dst - 1] == pytest.approx(REST + 0.25)   # square high at depth 0.5, now
    assert len(router.rests["lfo"]) == len(lfos.outputs)
    assert set(router.rests["lfo"]) == {REST}
    assert router.labels["lfo"][dst - 1] == f"LFO {dst}"
    assert len(lfos.outputs) == (7 if ids else 4)
    assert list(router.feeds["lfo"]) == pytest.approx(lfos.outputs, nan_ok=bool(ids))   # each lane as it stepped
    if ids:
        assert math.isnan(lfos.outputs[3])
    frame(0.5)
    assert lfos.outputs[src - 1] == pytest.approx(REST, abs=1e-9)   # at its rest...
    assert two.depth == pytest.approx(0.0, abs=1e-9)                 # ...pushes nothing
    assert lfos.outputs[dst - 1] == pytest.approx(REST)              # depth 0 read the same frame
    frame(0.75)
    assert two.depth == 0.0                                          # the trough clamps at 0
    assert lfos.outputs[dst - 1] == pytest.approx(REST)
    # the source lets go: the base comes back, and the output with it
    table.bindings.clear()
    frame(1.0)
    assert not depth.modulated and two.depth == 0.0
    # an LFO with no cable still steps and publishes
    assert lfos.voice(idle).at == 1.0 and len(router.feeds["lfo"]) == len(lfos.outputs)


def test_the_lfo_bank_steps_the_knobs_the_graph_knows():
    assert LFOs.KNOBS == modgraph.LFO_KNOBS


def test_the_lfo_lanes_publish_floats_in_range():
    reg, c, lfos = rig()
    router = Router(reg, Bindings([]))
    for k in range(1, 30):
        lfos.step(DT, k * DT, c)
        lfos.publish(router)
        vec = router.feeds["lfo"]
        assert len(vec) == 4 and all(0.0 <= v <= 1.0 and not math.isnan(v) for v in vec)
