"""Sink rows seeded once, and the bridge and midi-out sinks sending effective
values out."""

import itertools
import json
from types import SimpleNamespace as NS

import mido
import pytest
from support.analyzer import feed
from support.hands import DT, FakeSource, hand

from devices._2 import (
    Clock,
    FakeIn,
    FakeOut,
    bridge,
    bridge_device,
    pitches,
    rig,
    table_rig,
)
from hyperspace import bridge as bridge_mod
from hyperspace import deviceentry, devices, midiports, routing
from hyperspace.bands import CEIL
from hyperspace.bridge import FULL, Bridge, quantize
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.routing import SINK_OP, Binding, Bindings


class FlakyOut:
    name = "Fake DAW"

    def __init__(self):
        self.sent, self.broken, self.closed = [], False, False

    def send(self, m):
        if self.broken:
            raise OSError("port yanked")
        self.sent.append(m)

    def close(self):
        self.closed = True


class Backend:
    """mido's output side as the tests see it: a port list and an opener."""

    def __init__(self, names):
        self.names, self.opened, self.fail = list(names), [], False

    def get_output_names(self):
        return list(self.names)

    def open_output(self, name, virtual=False):
        if self.fail:
            raise RuntimeError("no backend")
        self.opened.append((name, virtual))
        return FlakyOut()


def daw_rig(monkeypatch, names):
    """The hands' DAW out as it runs: a `HandsIO` that opens no port, and the
    `hands-daw` sink, a `midi-out` device carrying its messages through a
    `bridge.OutPort` found by name, over a fake backend. `port` is the
    sink's port, `io` the instrument."""
    be = Backend(names)
    monkeypatch.setattr(bridge_mod.mido, "get_output_names", be.get_output_names)
    monkeypatch.setattr(bridge_mod.mido, "open_output", be.open_output)
    settings = HandSettings.from_config({"out": "fake daw"})
    settings.catch_s, settings.rate, settings.pinch_hold = 0.0, 0, 0.0
    clock = Clock()
    src = FakeSource(clock)
    io = HandsIO(settings, {"out": "fake daw"}, source=src, clock=clock)
    leap = NS(role="leap", io=io)
    ctx = devices.Context(devices=NS(get=lambda role: leap if role == "leap" else None))
    port = bridge_mod.OutPort("fake daw", clock=clock, who="hands-daw")
    sink = devices.MidiOutDevice("hands-daw", {"port": "fake daw", "carries": "leap"}, ctx,
                                 io=port, sender=bridge_mod.Sender(clock=clock))
    port.open()
    return NS(io=io, src=src, clock=clock, s=settings, be=be, port=port, sink=sink)


def drun(r, frames=1, *hs_):
    """`frames` render frames through the registry's slots: the sink's `poll`
    (its port looked for again), the hands' frame, the sink's `send`."""
    out = []
    for _ in range(frames):
        r.clock.t += DT
        r.src.put(*hs_)
        r.sink.poll(DT, r.clock.t)
        out += r.io.poll(DT)
        r.sink.send(None, None)
    return out


def notes(msgs, kind="note_on"):
    return [m.note for m in msgs if m.type == kind]


def test_rows_deleted_on_routing_never_come_back(tmp_path):
    """The translation is marked done in the table's document (`sinks_seeded`),
    not by consuming the entry's key: × every bridge row, reload the table,
    re-run the registry (a launch) and re-apply the entries (a device's
    entry changing mid-session) — no row comes back. A file from before the mark
    that already holds rows on the role counts as seeded (the mark added)."""
    entries = [{"role": "bridge", "kind": "bridge", "enabled": True, "send": ["lane@analyzer:*"]}]
    path = tmp_path / "desk.json"
    t = Bindings.load(path)
    rig = devices.DeviceRegistry(entries, devices.Context(table=t, notes=[]))
    assert len(t.sinks("bridge")) == 1 and t.sinks_seeded == ["bridge"]
    assert '"sinks_seeded": ["bridge"]' in path.read_text()
    for b in t.sinks(enabled=False):                 # ROUTING's ×, each writing the file
        t.remove(b)
        t.write()
    rig.apply([dict(entries[0], rate=50)])           # the entry changed mid-session
    assert t.sinks(enabled=False) == []
    again = Bindings.load(path)
    assert again.sinks_seeded == ["bridge"]
    notes: list[str] = []
    devices.DeviceRegistry(entries, devices.Context(table=again, notes=notes))
    assert again.sinks(enabled=False) == [] and notes == []
    # a home whose file holds rows on the role but no mark (written before it)
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"schema": routing.SCHEMA, "profile": "apc40", "bindings": [
        {"source": "lane@analyzer:0", "target": "bridge:0", "op": "send"}]}))
    t2 = Bindings.load(old)
    devices.DeviceRegistry(entries, devices.Context(table=t2, notes=(n2 := [])))
    assert [b.source for b in t2.sinks()] == ["lane@analyzer:0"] and n2 == []
    assert t2.sinks_seeded == ["bridge"] and "sinks_seeded" in old.read_text()


def test_a_routed_param_goes_out_as_its_effective_value_after_apply_only_on_change(tmp_path):
    """The frame's order: a lane pushes shape.1.bright (Router.modulate), the
    registry commits (`reg.apply`), then the sinks send — the bridge's
    fake port receives the effective norm, not the base."""
    r = table_rig(tmp_path)
    r.table.add(Binding("param:shape.1.bright", "bridge:1", SINK_OP))
    r.table.set_routes([Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5, rest=0.0)])
    d, out = bridge_device(r)
    registry = devices.DeviceRegistry(devices=[d], ctx=d.ctx)
    p = r.reg["shape.1.bright"]
    p.set_norm(0.25)
    r.chain.out[:] = 0.0
    r.chain.out[0] = CEIL                       # u = 1: the push adds 0.5
    registry.poll(1 / 60, 0.0, router=r.router)
    registry.feed(r.router)
    feed(r.router, r.chain)
    r.router.modulate(1 / 60)
    r.reg.apply()
    registry.send(r.reg, r.audio)
    assert p.norm == pytest.approx(0.25) and p.eff_norm == pytest.approx(0.75)
    assert pitches(out) == {1: quantize(0.75)} and quantize(0.75) != quantize(0.25)
    # nothing changed: nothing more goes out; the base moves: the change does
    registry.send(r.reg, r.audio)
    assert len(out.sent) == 1
    d.io.clock.t += 1.0
    p.set_norm(0.0)
    feed(r.router, r.chain)
    r.router.modulate(1 / 60)
    r.reg.apply()
    registry.send(r.reg, r.audio)
    assert out.sent[-1].channel == 1 and out.sent[-1].pitch + 8192 == quantize(0.5)

    # the registry's own lanes carry the effective norm
    r = rig()
    b, _, out = bridge(r.reg, send=["lane@analyzer:0", "param:shape.1.bright", "param:shape.1.rotate"])
    r.chain.out[:] = 0.0
    p = r.reg["shape.1.bright"]
    p.set_norm(0.25)
    b.step(r.audio)
    by_ch = {m.channel: m.pitch + 8192 for m in out.sent}
    assert by_ch[1] == quantize(p.eff_norm) == round(0.25 * FULL)
    assert by_ch[2] == FULL                   # a toggle's norm: 1 while on
    p.modulate(0.5)                           # a lane rides on the base
    r.reg.apply()
    b.clock.t += 1.0
    b.step(r.audio)
    assert out.sent[-1].channel == 1 and out.sent[-1].pitch + 8192 == quantize(0.75)

    # a midi-out sink sends its row's effective value as a cc14 pair
    (tmp_path / "lights").mkdir()
    r = table_rig(tmp_path / "lights")
    clock = Clock()
    out = FakeOut()
    ctx = devices.Context(reg=r.reg, table=r.table)
    d = devices.MidiOutDevice("lights", {"port": "x", "encoding": "cc14", "cc": 20}, ctx,
                              io=bridge_mod.OutPort("x", out=out, clock=clock),
                              sender=bridge_mod.Sender("cc14", 0, 20, 100, clock))
    registry = devices.DeviceRegistry(devices=[d], ctx=ctx)
    r.table.add(Binding("param:shape.1.bright", "lights:2", SINK_OP))
    r.reg["shape.1.bright"].set_norm(0.5)
    r.reg.apply()
    registry.send(r.reg, None)
    v = quantize(r.reg["shape.1.bright"].eff_norm)
    assert [(m.control, m.value) for m in out.sent] == [(22, v >> 7), (54, v & 0x7F)]
    assert d.status == "connected" and d.last.endswith(f"cc 54 = {v & 0x7F} ch1")
    assert [p.address for p in d.sinks][:2] == ["lights:0", "lights:1"]


def test_lanes_go_out_quantised_to_14_bits_on_each_lanes_channel():
    """u = lane / CEIL, as Router.modulate reads a lane; the asymptote is full."""
    r = rig()
    b, _, out = bridge(r.reg)
    r.chain.out[:] = 0.0
    r.chain.out[0], r.chain.out[1] = CEIL, 1.0
    b.step(r.audio)
    by_ch = {m.channel: m.pitch + 8192 for m in out.sent}
    assert by_ch[0] == FULL
    assert by_ch[1] == round(FULL / CEIL)
    assert by_ch[2] == 0 and len(by_ch) == r.chain.n
    assert quantize(0.0) == 0 and quantize(1.0) == FULL
    assert quantize(1.7) == FULL and quantize(-0.2) == 0
    r = rig()
    b, _, out = bridge(r.reg, encoding="cc14", channel=2, cc=20, send=["lane@analyzer:1"])
    r.chain.out[1] = CEIL / 2
    b.step(r.audio)
    v = quantize(0.5)
    assert [(m.channel, m.control, m.value) for m in out.sent] == [
        (2, 20, v >> 7), (2, 52, v & 0x7F)]


def test_only_changed_lanes_are_sent_and_a_resting_analyzer_sends_zeros_once():
    r = rig()
    b, _, out = bridge(r.reg)
    r.chain.out[:] = 1.0
    b.step(r.audio)
    n = len(out.sent)
    assert n == r.chain.n
    for _ in range(50):
        b.step(r.audio)
    assert len(out.sent) == n                 # nothing moved, nothing sent
    r.chain.out[2] = 2.0
    b.clock.t += 1.0
    b.step(r.audio)
    assert len(out.sent) == n + 1 and out.sent[-1].channel == 2

    # the analyzer rests: every lane goes to zero once, and not again
    r = rig()
    b, _, out = bridge(r.reg)
    r.chain.out[:] = 1.0
    b.step(r.audio)
    out.sent.clear()
    b.clock.t += 1.0
    r.lst.live = False
    b.step(r.audio)
    assert len(out.sent) == r.chain.n and all(m.pitch == -8192 for m in out.sent)
    b.clock.t += 1.0
    b.step(r.audio)
    assert len(out.sent) == r.chain.n

    # a band added at runtime gets its lane
    r = rig()
    b, _, out = bridge(r.reg)
    r.chain.out[:] = 1.0
    b.step(r.audio)
    n = r.chain.n
    r.chain.add_band()
    r.chain.out[:] = 1.0
    b.clock.t += 1.0
    b.step(r.audio)
    assert max(m.channel for m in out.sent) == n


def test_the_rate_limit_holds_the_latest_value_for_the_windows_end():
    r = rig()
    clk = Clock()
    b, _, out = bridge(r.reg, clk, rate=100, send=["lane@analyzer:0"])
    for k in range(200):                      # a lane sweeping at 1 kHz
        r.chain.out[0] = k / 200 * CEIL
        b.step(r.audio)
        clk.t += 0.001
    # 200 ms at 100 Hz: 20 windows (+ the first frame)
    assert 20 <= len(out.sent) <= 21
    # the last message carries the value at its send time, never an older one
    sent_at = [m.pitch + 8192 for m in out.sent]
    assert sent_at == sorted(sent_at)
    # a change that lands inside a window goes out when the window ends
    r.chain.out[0] = 0.0
    b.step(r.audio)                           # blocked: too soon
    clk.t += 0.02
    b.step(r.audio)
    assert out.sent[-1].pitch + 8192 == 0


def test_a_reconnect_resends_every_lane(monkeypatch):
    r = rig()
    clk = Clock()
    b, _, out = bridge(r.reg, clk)
    r.chain.out[:] = 1.0
    b.step(r.audio)
    n = len(out.sent)
    b.ports.injected = False                  # pretend these were real ports
    b.ports.inp = b.ports.out = None          # …and they went away
    clk.t += 10.0
    monkeypatch.setattr(mido, "get_input_names", list)
    monkeypatch.setattr(mido, "get_output_names", lambda: ["IAC Driver Bus 1"])
    monkeypatch.setattr(mido, "open_output", lambda name: out)
    b.step(r.audio)
    assert b.on and b.name == "IAC Driver Bus 1"
    assert len(out.sent) == 2 * n


def test_slots_past_the_encodings_room_are_dropped():
    r = rig()
    b, _, out = bridge(r.reg, channel=14)     # pitch: two channels left
    r.chain.out[:] = 1.0
    b.step(r.audio)
    assert sorted(m.channel for m in out.sent) == [14, 15]
    b2, _, out2 = bridge(r.reg, encoding="cc14", cc=30, send=["lane@analyzer:*", "param:shape.1.bright"])
    b2.step(r.audio)
    assert sorted(m.control for m in out2.sent) == [30, 31, 62, 63]


def test_a_bad_sink_entry_is_an_error_line(tmp_path):
    r = rig()
    with pytest.raises(ValueError):
        Bridge(r.reg, {"encoding": "osc"}, inp=FakeIn(), out=FakeOut())
    with pytest.raises(ValueError):
        Bridge(r.reg, {"cc": 40}, inp=FakeIn(), out=FakeOut())
    reg = devices.DeviceRegistry([{"role": "o", "kind": "midi-out", "enabled": True,
                                   **deviceentry.MIDI_OUT}], devices.Context(notes=[]))
    reg.open_all()
    assert reg.get("o").status.startswith("error: ValueError: a midi-out entry needs a port")


def test_the_hands_daw_sink_sends_exactly_this_frames_messages_and_handsio_opens_no_port(
        monkeypatch):
    """`HandsIO` opens no port whatever `[hands] out` says; the frame's DAW
    messages wait in `outbox` and the `hands-daw` sink sends exactly them,
    in order, directly and through the registry's slots."""
    r = daw_rig(monkeypatch, ["Fake DAW 1"])
    assert r.io.out is None and len(r.be.opened) == 1      # the sink's one port, not the hands'
    made = []
    for k in range(5):
        made += drun(r, 1, hand(pos=(10.0 * k, 200.0 + 5 * k, 0.0),
                               tips=(10.0, 80.0, 80.0, 80.0), palm_w=100.0))
    assert made and r.port.out.sent == made and r.io.outbox == []

    # through the registry's slots
    settings = HandSettings.from_config({})
    settings.catch_s, settings.rate, settings.pinch_hold = 0.0, 0, 0.0
    clock = Clock()
    src = FakeSource(clock)
    io = HandsIO(settings, {"out": "Hyperspace Hands"}, source=src, clock=clock)
    assert io.out is None
    out = FakeOut()
    ctx = devices.Context()
    sink = devices.MidiOutDevice("hands-daw", {"port": "x", "carries": "leap"}, ctx,
                                 io=bridge_mod.OutPort("x", out=out, clock=clock),
                                 sender=bridge_mod.Sender(clock=clock))
    registry = devices.DeviceRegistry(devices=[devices.HandsDevice("leap", io=io), sink], ctx=ctx)
    assert ctx.devices is registry
    made: list = []
    real = io.poll
    io.poll = lambda *a, **k: (made.extend(m := real(*a, **k)), m)[1]   # what HandsIO made
    for k in range(4):
        clock.t += 1 / 60
        src.put(hand(pos=(10.0 * k, 220.0, 0.0), tips=(10.0, 80.0, 80.0, 80.0), palm_w=100.0))
        registry.poll(1 / 60, clock.t)
        registry.feed(None)
        registry.send(None, None)
    assert made and out.sent == made and all(isinstance(m, mido.Message) for m in out.sent)
    assert io.out_name == "fake out" and io.last and io.outbox == []
    notes_on = [m.note for m in out.sent if m.type == "note_on"]
    assert 121 in notes_on and 104 in notes_on               # presence, R index pinch


def test_a_lost_or_missing_daw_port_is_looked_for_again_and_the_daw_brought_up_to_date(
        monkeypatch, capsys):
    # the hands' out port keeps midiports.Ports' pace: RECONNECT_S for
    # RECONNECT_FAST looks, then RECONNECT_SLOW_S, and from the start again
    # once it has opened
    r = daw_rig(monkeypatch, ["Fake DAW 1"])
    be, clock, port = r.be, r.clock, r.port
    looks: list[float] = []
    real = be.get_output_names
    monkeypatch.setattr(bridge_mod.mido, "get_output_names",
                        lambda: (looks.append(clock.t), real())[1])
    drun(r, 1, hand())
    port.out.broken = True
    be.names = []
    drun(r, 1, hand(pos=(50.0, 300.0, 0.0)))
    assert port.out is None
    for k in range(600):
        clock.t += 0.1
        drun(r, 1, hand(pos=(50.0 + k % 7, 300.0, 0.0)))
    gaps = [round(b - a, 1) for a, b in itertools.pairwise(looks)]
    fast, slow = gaps[:midiports.RECONNECT_FAST - 1], gaps[midiports.RECONNECT_FAST:]  # (a 0.1 s poll)
    assert all(midiports.RECONNECT_S <= g <= midiports.RECONNECT_S + 0.2 for g in fast), fast
    assert slow and all(midiports.RECONNECT_SLOW_S <= g <= midiports.RECONNECT_SLOW_S + 0.2
                        for g in slow), slow
    assert len(looks) <= 12
    be.names = ["Fake DAW 1"]
    clock.t += midiports.RECONNECT_SLOW_S
    drun(r, 1, hand(pos=(60.0, 300.0, 0.0)))
    assert port.out is not None and port.misses == 0

    # a lost port is looked for again and the DAW brought up to date
    r = daw_rig(monkeypatch, ["Fake DAW 1"])
    io, be, clock, port = r.io, r.be, r.clock, r.port
    assert be.opened == [("Fake DAW 1", False)] and port.name == "Fake DAW" and port.error == ""
    assert r.sink.status == "connected"
    pinched = hand(tips=(10.0, 80.0, 80.0, 80.0), palm_w=100.0)   # R index closed
    drun(r, 1, pinched)
    out = port.out
    assert 120 + 1 in notes(out.sent) and 100 + 4 in notes(out.sent)     # presence, R ind
    assert io.last and io.out_name == "Fake DAW"                         # something went out
    last = io.last
    # the DAW goes away: the port fails, is closed, and nothing is said to have been sent
    out.broken = True
    be.names = []
    drun(r, 1, hand(pos=(50.0, 300.0, 0.0), tips=(10.0, 80.0, 80.0, 80.0), palm_w=100.0))
    assert port.out is None and port.error.startswith("send: port yanked")
    assert out.closed and io.last == last and r.sink.status == "lost"
    # a retry while the DAW is still gone makes no virtual port in its place
    clock.t += midiports.RECONNECT_S
    drun(r, 1, hand(pos=(60.0, 310.0, 0.0), tips=(10.0, 80.0, 80.0, 80.0), palm_w=100.0))
    assert port.out is None and port.error == "out 'fake daw': no such port"
    assert len(be.opened) == 1 and io.daw_error == port.error
    # the DAW is back: the port reopens, the notes that are on go out again,
    # and every axis resends its value rather than waiting for a change
    be.names = ["Fake DAW 1"]
    clock.t += midiports.RECONNECT_S
    drun(r, 1, hand(pos=(60.0, 310.0, 0.0), tips=(10.0, 80.0, 80.0, 80.0), palm_w=100.0))
    assert port.out is not None and port.out is not out and be.opened[-1] == ("Fake DAW 1", False)
    assert port.error == ""
    assert notes(port.out.sent)[:2] == [121, 104]                        # presence, R index
    ccs = [m for m in port.out.sent if m.type == "control_change"]
    assert {m.control for m in ccs} >= {a.number for a in r.s.axes if a.side == "right"}
    # the backend refusing: said once on stderr, retried every interval
    be.fail = True
    port.out.broken = True
    drun(r, 1, hand(pos=(80.0, 330.0, 0.0)))
    for _ in range(3):
        clock.t += midiports.RECONNECT_S
        drun(r, 1, hand(pos=(90.0, 330.0, 0.0)))
    assert port.out is None and port.error == "out 'fake daw': no backend"
    assert capsys.readouterr().err.count("no backend") == 1
    be.fail = False
    clock.t += midiports.RECONNECT_S
    drun(r, 1, hand(pos=(99.0, 330.0, 0.0)))
    assert port.out is not None and port.error == ""

    # a virtual port that fails is made again
    r = daw_rig(monkeypatch, [])                       # nothing to join: a virtual port
    be, clock, port = r.be, r.clock, r.port
    assert be.opened == [("fake daw", True)] and port.error == ""
    drun(r, 1, hand())
    port.out.broken = True
    drun(r, 1, hand(pos=(50.0, 300.0, 0.0)))
    assert port.out is None
    clock.t += midiports.RECONNECT_S
    drun(r, 1, hand(pos=(60.0, 300.0, 0.0)))
    assert port.out is not None and be.opened[-1] == ("fake daw", True) and port.error == ""


def test_the_out_port_joins_an_existing_port_else_makes_a_virtual_one(monkeypatch):
    calls = []
    monkeypatch.setattr(bridge_mod.mido, "get_output_names",
                        lambda: ["IAC Bus 1", "Hyperspace Hands"])
    monkeypatch.setattr(bridge_mod.mido, "open_output",
                        lambda name, virtual=False: calls.append((name, virtual)) or NS(name=name))
    port, err, made = bridge_mod._open_out("hyperspace hands")
    assert port.name == "Hyperspace Hands" and (err, made) == ("", False)
    assert calls == [("Hyperspace Hands", False)]
    port, err, made = bridge_mod._open_out("Other")
    assert port.name == "Other" and (err, made) == ("", True) and calls[-1] == ("Other", True)
    # a retry after a loss joins an existing port only
    assert bridge_mod._open_out("Other", virtual=False) == (None, "out 'Other': no such port", False)
    assert len(calls) == 2
    assert bridge_mod._open_out("") == (None, "", False)

    # a refusing backend comes back as an error line
    def boom():
        raise RuntimeError("no MIDI backend")

    monkeypatch.setattr(bridge_mod.mido, "get_output_names", boom)
    assert bridge_mod._open_out("Hands") == (None, "out 'Hands': RuntimeError: no MIDI backend", False)
