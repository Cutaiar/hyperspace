"""Sink rows: what goes out to the bridge each frame. A sink row is a meta row of
the meta controller's table (`SINK_OP`: ``param:<id>`` / ``lane@<id>:<i>`` / ``lane@<id>:*`` to
``<role>:<channel>``), read after `reg.apply`."""

import json
from types import SimpleNamespace as NS

import pytest
from support.analyzer import engine
from support.routing import rig as full_rig

from hyperspace import lfo, routing
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import CEIL, default_params
from hyperspace.control import Control
from hyperspace.params import build_registry
from hyperspace.routing import SINK_OP, Binding, Bindings, Router
from hyperspace.view import ViewState


def _rig(tmp_path):
    audio, lst = engine(chain=Analyzer(Analyser(48_000.0), default_params(),
                                       layout=legacy_layout()), live=True)
    control = Control(audio)
    reg = build_registry(ViewState(), control, audio, None)
    table = Bindings.load(tmp_path / "bindings.json")
    router = Router(reg, table)
    return NS(reg=reg, audio=audio, lst=lst, chain=lst.chain, table=table, router=router)


def test_a_sink_row_is_a_meta_row_that_round_trips(tmp_path):
    """The sink row's form: ``{"source": "param:<id>" | "lane@<id>:<i>" |
    "lane@<id>:*", "target": "<role>:<channel>", "op": "send"}``. bindings.json
    keeps it; it is no route, owns nothing, and a loadable patch never sees it."""
    r = _rig(tmp_path)
    rows = [Binding("param:shape.1.bright", "bridge:3", SINK_OP),
            Binding("lane@analyzer:*", "bridge:0", SINK_OP),
            Binding("lane@analyzer:2", "hands-daw:1", SINK_OP, enabled=False)]
    for b in rows:
        r.table.add(b)
    assert all(b.is_sink and not b.is_performer and routing.is_meta_row(b) for b in rows)
    assert r.table.routes() == [] and r.table.owner("shape.1.bright") is None
    assert [b.sink for b in rows] == [("bridge", 3), ("bridge", 0), ("hands-daw", 1)]
    r.table.write()
    doc = json.loads((tmp_path / "bindings.json").read_text())
    assert {"source": "param:shape.1.bright", "target": "bridge:3", "op": "send"} in doc["bindings"]
    assert {"source": "lane@analyzer:2", "target": "hands-daw:1", "op": "send",
            "enabled": False} in doc["bindings"]
    again = Bindings.load(tmp_path / "bindings.json")
    assert [(b.source, b.target, b.op, b.enabled) for b in again.sinks(enabled=False)] == [
        (b.source, b.target, b.op, b.enabled) for b in rows]
    assert not again.notes
    assert [b.target for b in again.sinks("bridge")] == ["bridge:3", "bridge:0"]
    # what a sink row cannot be: the referee's door says why
    for bad in (Binding("hand:right.roll", "bridge:0", SINK_OP),
                Binding("param:shape.1.bright", "shape.1.bright", SINK_OP),
                Binding("lane@analyzer:x", "bridge:0", SINK_OP),
                Binding("lane:*", "bridge:0", SINK_OP)):          # names no analyzer
        with pytest.raises(ValueError):
            r.table.add(bad)


def test_a_sink_row_on_an_owned_param_asks_nothing(tmp_path):
    """The referee rules unchanged: a hand performs shape.1.bright, and the
    param still goes out on a sink: no `Owned`, the owner untouched."""
    r = _rig(tmp_path)
    hand = r.table.add(Binding("hand:right.y", "shape.1.bright", "position"))
    r.table.add(Binding("param:shape.1.bright", "bridge:0", SINK_OP))
    assert r.table.owner("shape.1.bright") is hand
    with pytest.raises(routing.Owned):
        r.table.add(Binding("lfo:0", "shape.1.bright", "push"))      # a second performer still asks


def test_a_sink_reads_the_effective_norm_or_the_lane_after_apply(tmp_path):
    r = _rig(tmp_path)
    r.chain.out[:] = 0.0
    r.chain.out[1] = CEIL / 2
    p = r.reg["shape.1.bright"]
    p.set_norm(0.25)
    rows = [Binding("lane@analyzer:*", "s:0", SINK_OP), Binding("param:shape.1.bright", "s:2", SINK_OP),
            Binding("lane@analyzer:1", "s:9", SINK_OP), Binding("param:nope", "s:10", SINK_OP),
            Binding("lane@analyzer:3", "s:11", SINK_OP, enabled=False)]
    got = routing.sink_values(rows, r.reg, r.audio)
    assert got[1] == pytest.approx(0.5) and got[9] == pytest.approx(0.5)
    assert got[2] == pytest.approx(p.eff_norm)              # the row wins the star's channel
    assert got[10] == 0.0 and 11 not in got and len(got) == r.chain.n + 2
    # the analyzer resting: the star's lanes (its band count) fall to 0
    r.lst.live = False
    idle = routing.sink_values(rows, r.reg, r.audio)
    assert [idle[k] for k in range(r.chain.n) if k != 2] == [0.0] * (r.chain.n - 1)

    # the sinks read this frame's effective values after `reg.apply()`: a param the
    # pass lands early (LFO 1's depth, which LFO 1 reads) and a param `reg.apply`
    # lands (the brightness LFO 1 pushes) both reach a sink row at this frame's value
    f = full_rig(tmp_path=tmp_path / "full", full=True)
    table = Bindings([Binding("hand:0", "lfo.1.depth", "position"),
                      Binding("lfo:0", "shape.1.bright", "push", 0.5),
                      Binding("param:lfo.1.depth", routing.sink_target("daw", 0), "send"),
                      Binding("param:shape.1.bright", routing.sink_target("daw", 1), "send")])
    router = Router(f.reg, table)
    router.use_lfos(f.lfos, f.clock)
    one = f.lfos[0]
    one.shape, one.sync, one.phase = lfo.SHAPES.index("square"), 0, 0.0
    depth, bright = f.reg["lfo.1.depth"], f.reg["shape.1.bright"]
    bright.set_value(0.5)
    router.feed("hand", [0.6])
    f.clock.tick(1.0)
    router.modulate(1 / 60, now=1.0)
    landed_early = depth.value
    f.reg.apply()
    sent = routing.sink_values(table.sinks("daw"), f.reg)
    assert landed_early == pytest.approx(0.6)                   # in the pass, before LFO 1
    assert f.lfos.outputs[0] == pytest.approx(0.5 + 0.5 * 0.6)  # LFO 1 read it this frame
    assert sent[0] == pytest.approx(depth.eff_norm) and sent[0] == pytest.approx(0.6)
    assert sent[1] == pytest.approx(bright.eff_norm)            # this frame's push, after apply
    assert bright.value != pytest.approx(0.5)
