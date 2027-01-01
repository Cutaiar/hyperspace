# ruff: noqa: F811 — the fixture `rig` is support.pad_learn's, taken as an argument
"""Meta rows in the desk's table: pad button and D-pad learns, and Learn sink."""

import json
from types import SimpleNamespace as NS

import pytest
from support.analyzer import engine
from support.pad_learn import ScriptedPad, rig  # noqa: F401
from support.paired_axes import clear_pad_rows
from support.presses import learn_from

import hyperspace.gamepad as gp
from hyperspace import devices, padwire, routing, ui
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.bridge import Bridge
from hyperspace.control import Control
from hyperspace.learn import Learn
from hyperspace.pads import lanes
from hyperspace.params import build_registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.surface import learns
from hyperspace.view import ViewState


def on_file(path) -> list[dict]:
    return json.loads(path.read_text())["bindings"]


class FakeIn:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class FakeOut:
    name = "fake out"

    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _rig(tmp_path):
    chain = Analyzer(Analyser(48_000.0), default_params(), layout=legacy_layout())
    audio, _ = engine(chain=chain)
    control = Control(audio)
    reg = build_registry(ViewState(), control, audio, None)
    table = Bindings.load(tmp_path / "desk.json")
    router = Router(reg, table)
    return NS(reg=reg, chain=chain, table=table, router=router)


def _bridge_device(r, clock=None, **cfg):
    """A bridge device on fake ports over the meta controller's table, opened."""
    out = FakeOut()
    io = Bridge(r.reg, cfg, inp=FakeIn(), out=out, clock=clock or Clock())
    d = devices.BridgeDevice("bridge", {"role": "bridge", "kind": "bridge", **cfg},
                             devices.Context(reg=r.reg, table=r.table), io=io)
    return d, out


@pytest.mark.parametrize("pid, src, held, hat, op, value", [
    ("shape.1.faces", "pad:N", {gp.Y}, 0, "toggle", 0.0),
    ("shape.1.reset", "pad:LB", {gp.LB}, 0, "fire", 0.0),
    ("shape.1.form", "pad:RB", {gp.RB}, 0, "toggle", 0.0),
    ("shape.1.bright", "hat:S", (), lanes.HAT_DOWN, "step", -1.0),
    ("instances.1.amplitude", "pad:GUIDE", {gp.GUIDE}, 0, "step", 1.0),
    ("shape.1.points", "pad:SHARE", {gp.SHARE}, 0, "toggle", 0.0),
])
def test_a_button_learns_a_meta_row_by_the_params_kind(rig, pid, src, held, hat, op, value):
    """The Share button (15) carries no factory row, and Learn pad puts a row
    on it like any other button."""
    pad, lrn = ScriptedPad(), rig.learn
    if src == "pad:SHARE":
        assert gp.BUTTONS["SHARE"] == 15 and gp.SHARE < padwire.N_BUTTONS
        assert not [b for b in routing.padmap() if b.source == "pad:SHARE"]
    pad.frame()
    lrn.arm(pid, "pad")
    pad.frame(held=held, hat=hat)
    assert learn_from(pad, lrn) is True
    rows = [b for b in rig.table.bindings if b.source == src]
    assert [(b.target, b.op, b.value) for b in rows] == [(pid, op, value)], pid
    assert lrn.learning is None and f"learned {pid}" in lrn.last and not lrn.refused
    written = {(d["source"], d["target"], d["op"]) for d in on_file(rig.path)}
    assert (src, pid, op) in written


def test_a_button_learn_replaces_the_buttons_row_and_keeps_the_params_others(rig):
    pad, lrn, t = ScriptedPad(), rig.learn, rig.table
    assert any(b.source == "pad:S" and b.target == "shape.1.faces" for b in t.bindings)
    assert any(b.source == "pad:N" and b.target == "shape.1.lines" for b in t.bindings)
    lrn.arm("shape.1.lines", "pad")
    pad.frame()
    pad.frame(held={gp.A})
    learn_from(pad, lrn)
    on_a = [b for b in t.bindings if b.source == "pad:S"]
    assert [(b.target, b.op) for b in on_a] == [("shape.1.lines", "toggle")]
    assert "shape.1.faces let go" in lrn.last
    assert any(b.source == "pad:N" and b.target == "shape.1.lines" for b in t.bindings)


def test_a_button_learn_on_one_pole_of_a_pair_leaves_the_other_moving(rig):
    p = rig.reg["shape.1.speed"]
    clear_pad_rows(rig.table)
    rig.table.add(Binding("pair:hat.N/hat.S", p.id, "step", 2.0))
    rig.learn.arm("shape.1.bright")
    assert rig.learn.learn_pad_button("hat:N")
    assert not rig.table.of("pair")
    assert [(b.source, b.target, b.value) for b in rig.table.of("hat")] == [
        ("hat:S", p.id, -2.0), ("hat:N", "shape.1.bright", 1.0)]
    assert "shape.1.speed keeps" in rig.learn.last
    # the other way about, on a second pad
    rig.table.add(Binding("pair@p2:hat.N/hat.S", p.id, "step", 2.0))
    rig.learn.arm("shape.1.bright")
    assert rig.learn.learn_pad_button("hat@p2:S")
    assert ("hat@p2:N", 2.0) in [(b.source, b.value) for b in rig.table.of("hat")]


def test_learn_sink_sends_a_param_on_a_port_as_a_meta_row_at_once(tmp_path):
    """Right-click → Learn sink ▸ bridge:2: the row lands at once in the
    meta controller (its table written), even on a param a hand performs — no
    Replace / Keep, no pending question, the performer untouched; a second
    param on the same port takes it; a trigger is refused."""
    r = _rig(tmp_path)
    d, _ = _bridge_device(r)
    rig = devices.DeviceRegistry(devices=[d], ctx=d.ctx)
    learn = Learn(r.reg, r.table, devices=rig)
    hand_row = r.table.add(Binding("hand:right.y", "shape.1.bright", "position"))
    items = ui.sink_items(learns.reading(NS(learn=learn), rig)["sinks"])
    assert [a for a, _ in items][:2] == ["bridge:0", "bridge:1"]
    assert items[2][1] == "bridge:2  ·  pitch ch3"
    b = learn.learn_sink("shape.1.bright", "bridge:2")
    assert (b.source, b.target, b.op) == ("param:shape.1.bright", "bridge:2", "send")
    assert learn.pending is None and not learn.refused and learn.learning is None
    assert r.table.owner("shape.1.bright") is hand_row
    doc = json.loads((tmp_path / "desk.json").read_text())
    assert {"source": "param:shape.1.bright", "target": "bridge:2", "op": "send"} in doc["bindings"]
    assert "sent shape.1.bright → bridge:2" in learn.last
    learn.learn_sink("shape.1.speed", "bridge:2")
    assert [(x.source, x.target) for x in r.table.sinks()] == [("param:shape.1.speed", "bridge:2")]
    assert "param:shape.1.bright let go" in learn.last
    trig = next(p for p in r.reg if p.kind.name == "TRIGGER")
    assert learn.learn_sink(trig.id, "bridge:3") is None and learn.refused
    assert learn.learn_sink("shape.1.speed", "bridge") is None and learn.refused
    # the rows the menu lists for the param
    from hyperspace import learn as learn_mod
    assert [x.target for x in learn_mod.sinks_of(r.table, ("shape.1.speed",))] == ["bridge:2"]
