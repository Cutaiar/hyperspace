"""Devices connecting, lost or off are said once and listened for; the SYSTEM
page's lines and the patch's wanted devices in words."""

from __future__ import annotations

from types import SimpleNamespace

from support.device_inputs import APC, entries, frame
from support.device_inputs import build as inputs_build  # noqa: F401 — the fake-bus host fixture

from hyperspace import devices, modifiers
from hyperspace.devices import Want
from hyperspace.routing import Binding, Bindings
from hyperspace.surface import status

HAND_ROWS = (Binding("hand:right.y", "shape.1.bright", "position"),
             Binding("hand:right.roll", "view.spin", "push", 0.5),
             Binding("hand:left.x", "view.zoom", "position"))


def table_of(*rows: Binding) -> Bindings:
    return Bindings(list(rows))


def rig_of(*ents: dict) -> devices.DeviceRegistry:
    """A registry over device entries, nothing opened: a listed,
    enabled device reads `lost` (no adapter), an ``enabled = false`` one
    `off`."""
    return devices.DeviceRegistry(list(ents))


HANDS = {"role": "leap", "kind": "hands", "enabled": True}
DESK = {"role": "apc40", "kind": "midi", "enabled": True, "port": "APC40", "profile": "apc40"}


class _Live(devices.Base):
    """A listed device whose adapter is there."""

    kind = "fake"

    def __init__(self, role: str, schemes: tuple[str, ...]):
        super().__init__(role, io=object())
        self.schemes = self.feeds = schemes


class _Flip(devices.Base):
    """A device whose hardware comes and goes inside its adapter, as a
    `MidiDevice`'s does (`Ports.retry`): `on` is the adapter's."""

    kind = "midi"
    schemes = ("cc", "note", "pitch")

    def __init__(self, role: str):
        super().__init__(role, io=object())
        self.on = False
        self.polls = 0

    @property
    def status(self) -> str:
        return "connected" if self.on else "lost"

    def poll(self, dt, now):
        self.polls += 1


class Fake(devices.Base):
    """A device that logs every call under its role."""

    kind = "fake"
    schemes = ("fake",)

    def __init__(self, role: str, log: list[str]):
        super().__init__(role, io=object())
        self.log = log

    def poll(self, dt: float, now: float) -> None:
        self.log.append(f"{self.role}.poll")


class _Pad(Fake):
    """A pad entry whose controller comes and goes (`io.on`), its status
    the pad device's: connected while one is behind it, lost while not."""

    kind = "gamepad"

    def __init__(self, role, log, on=False):
        super().__init__(role, log)
        self.io = SimpleNamespace(on=on)

    def open(self) -> None:
        self.log.append(f"{self.role}.open")

    @property
    def status(self) -> str:
        return "connected" if self.io.on else "lost"


def test_a_connect_or_loss_is_said_once_with_its_controls_and_the_listeners_told_once_a_frame(
        inputs_build):  # noqa: F811
    # the launch says nothing, steady frames fire nothing, a change fires once
    t = table_of(*(Binding(f"cc:0:{48 + k}", "shape.1.bright", "abs", layer="preset")
                   for k in range(6)))
    d = _Flip("apc40")
    rig = devices.DeviceRegistry(devices=[d], ctx=devices.Context(table=t))
    said: list[tuple] = []
    told: list[int] = []
    rig.said = lambda role, was, now: said.append(
        (role, was, now, devices.arrival(t, rig, role, was, now)))
    rig.listeners.append(lambda: told.append(1))
    rig.open_all()
    assert told == [1] and said == []                     # the launch is no change
    for _ in range(100):
        rig.poll(1 / 60, 0.0)
    assert told == [1] and said == [] and d.polls == 100  # steady: nothing fires
    d.on = True
    rig.poll(1 / 60, 0.0)
    rig.poll(1 / 60, 0.0)
    assert told == [1, 1]
    assert said == [("apc40", "lost", "connected", "apc40 connected — 6 controls live")]
    d.on = False
    rig.poll(1 / 60, 0.0)
    assert said[-1][3] == "apc40 lost — 6 controls wait" and told == [1, 1, 1]
    # no rows wanted: the connection alone
    assert devices.said_words("apc40", "lost", "connected", []) == "apc40 connected"
    assert devices.said_words("leap", "off", "connected",
                              [Want("leap", "connected", "hand", ("a", "b", "c"))]) == \
        "leap on — 3 rows live"
    assert devices.said_words("leap", "connected", "off") == "leap off"
    assert devices.said_words("leap", "connected", "error: boom") == ""

    # a real midi device coming back over the fake bus fires each once
    r = inputs_build(entries(launch=False), plug=())
    rig = r.devices
    apc = rig.get("apc40")
    assert apc.status == "lost"
    told = []
    said_words: list[str] = []
    rig.listeners.append(lambda: told.append(1))
    rig.said = lambda role, was, now: said_words.append(
        devices.arrival(r.table, rig, role, was, now))
    for _ in range(5):
        frame(r)
    assert told == [] and said_words == []
    io = apc.io
    r.bus.plug(APC)
    io.link.desk.ports._next_try = 0.0                          # its retry is due
    frame(r)
    assert apc.status == "connected" and apc.io is io
    for _ in range(5):
        frame(r)
    assert told == [1]
    # the factory desk's patch layer: 26 controls, counted by `wants`
    assert said_words == ["apc40 connected — 26 controls live"]

    # two devices changing in one frame are both said and the listeners told once
    a, b = _Flip("apc40"), _Flip("launch")
    rig = devices.DeviceRegistry(devices=[a, b])
    told = []
    said_roles: list[str] = []
    rig.said = lambda role, was, now: said_roles.append(role)
    rig.listeners.append(lambda: told.append(1))
    rig.open_all()
    a.on = b.on = True
    rig.poll(1 / 60, 0.0)
    assert told == [1, 1] and said_roles == ["apc40", "launch"]


def test_an_error_never_flaps_but_a_failed_open_that_succeeds_is_said():
    log: list[str] = []
    d = _Flip("apc40")
    d.on = True
    rig = devices.DeviceRegistry(devices=[d])
    said: list[tuple] = []
    told: list[int] = []
    rig.said = lambda role, was, now: said.append((role, was, now))
    rig.listeners.append(lambda: told.append(1))
    rig.open_all()

    def boom(dt, now):
        raise RuntimeError("flaky")
    for k in range(10):
        d.poll = boom if k % 2 == 0 else (lambda dt, now: None)
        rig.poll(1 / 60, 0.0)
    assert said == [] and told == [1]
    # a failed open, retried
    clock = [100.0]

    class Shut(_Flip):
        fails = True

        @property
        def status(self) -> str:
            return f"error: {self.error}" if self.error else super().status

        def open(self):
            log.append("open")
            if self.fails:
                raise RuntimeError("no port")
            self.on = True

    s = Shut("launch")
    s.io = None
    rig2 = devices.DeviceRegistry(devices=[s], clock=lambda: clock[0], notes=[])
    rig2.said = lambda role, was, now: said.append((role, was, now))
    rig2.listeners.append(lambda: told.append(2))
    rig2.open_all()
    assert s.status.startswith("error") and told == [1, 2]
    s.fails = False
    clock[0] += devices.RETRY_S
    rig2.poll(1 / 60, 0.0)
    assert s.status == "connected" and told == [1, 2, 2]
    assert said == [("launch", "lost", "connected")]
    assert devices.said_words("launch", "lost", "connected") == "launch connected"


def test_a_device_added_to_the_list_is_said_through_apply():
    t = table_of(*HAND_ROWS)
    rig = devices.DeviceRegistry([DESK], ctx=devices.Context(table=t))
    said: list[str] = []
    rig.said = lambda role, was, now: said.append(devices.arrival(t, rig, role, was, now))
    rig.apply([DESK, {**HANDS, "enabled": False}])
    assert said == ["leap off"]
    assert rig.apply([DESK]) and said == ["leap off"]          # a removal says nothing here
    assert "leap" not in rig._status                          # …and is forgotten


def test_each_device_status_maps_to_connected_lost_off_or_error():
    t = table_of(*HAND_ROWS)
    assert devices.wants(t, rig_of({**HANDS, "enabled": False}))[0].state == "off"
    assert devices.wants(t, rig_of(HANDS))[0].state == "lost"
    assert devices.wants(t, devices.DeviceRegistry(devices=[_Live("leap", ("hand", "hands"))])
                         )[0].state == "connected"
    # a hands device under another role is that role's: the registry names it
    other = rig_of({**HANDS, "role": "hands1", "enabled": False})
    assert [(w.role, w.state) for w in devices.wants(t, other)] == [("hands1", "off")]

    from hyperspace import apc40

    calls: list = []
    io = SimpleNamespace(poll=lambda: calls.append("poll"), on=True, error="", name="Akai APC40",
                         last="", profile=apc40, bindings=[1, 2])
    d = devices.MidiDevice("apc40", io=io)
    d.poll(1 / 60, 0.0)
    d.act(object())
    d.feed(object())
    assert calls == ["poll"]                                # rows and learn happen in poll
    assert d.status == "connected"
    io.on = False
    assert d.status == "lost"
    io.error = "open APC40: busy"
    assert d.status == "error: open APC40: busy"


def test_the_system_page_has_one_line_per_device_and_a_raising_status_is_a_line():
    log: list[str] = []
    a = Fake("a", log)
    b = devices.OffDevice("b", "hands")
    reg = devices.DeviceRegistry(devices=[a, b])
    assert reg.lines() == [("a", "fake", "connected", 0, ""), ("b", "hands", "off", 0, "")]
    assert status.device_lines(reg) == ["a  ·  fake  ·  connected  ·  0 sources",
                                    "b  ·  hands  ·  off  ·  0 sources"]
    pad = devices.PadDevice("pad", io=SimpleNamespace(on=True, source="usb",
                                                       usb_pad=SimpleNamespace(name="AX.1")))
    assert status.device_lines(devices.DeviceRegistry(devices=[pad])) == [
        "pad  ·  gamepad  ·  connected  ·  27 sources  ·  usb: AX.1"]
    # a status that raises is a line, not a page that will not draw
    bad = Fake("c", log)
    type(bad).last = property(lambda self: 1 / 0)
    try:
        assert devices.DeviceRegistry(devices=[bad]).lines()[0][2].startswith("status: ZeroDiv")
    finally:
        del type(bad).last


def test_the_patchs_wanted_devices_are_its_own_rows_in_words():
    # only the loadable's rows count: a meta row, a disabled row and the
    # built-in schemes are no device's; an analyzer's lane is that analyzer's
    t = table_of(Binding("cc:0:48", "shape.1.bright", "abs", layer="preset"),
                 Binding("cc:0:49", "shape.1.bright", "abs", layer="global"),
                 Binding("cc:0:50", "shape.1.bright", "abs"),
                 Binding("pad:S", "shape.1.faces", "toggle"),
                 Binding("key:B", "shape.1.faces", "toggle"),
                 Binding("lane@analyzer:0", "view.zoom", "push", 0.5),
                 Binding("lfo:0", "view.zoom", "push", 0.5),
                 Binding("env:0", "view.zoom", "push", 0.5),
                 Binding("seq:0", "view.zoom", "push", 0.5),
                 Binding("mod:1", "view.zoom", "push", 0.5),
                 Binding("axis:LX", "view.spin", "push", 0.5, enabled=False))
    t.modifiers = (modifiers.Modifier("mod.1", "smooth", ("hand:left.x",)),)
    ws = devices.wants(t, None)
    assert [(w.role, w.rows) for w in ws] == [("apc40", ("K1",)), ("analyzer", ("analyzer 1",)),
                                              ("leap", ("left hand x",))]
    # the same knob on two params is one control
    t2 = table_of(Binding("cc:0:48", "shape.1.bright", "abs", layer="preset"),
                  Binding("cc:0:48", "view.zoom", "abs", layer="preset"))
    assert devices.wants(t2, None)[0].rows == ("K1",)

    # wants_for keeps the rows that land on the ids, and want_words say them
    t = table_of(Binding("cc:0:48", "acid.2.speed", "abs", layer="preset"),
                 Binding("cc:0:49", "acid.2.mix", "abs", layer="preset"),
                 Binding("cc:0:50", "shape.1.bright", "abs", layer="preset"),
                 Binding("hand:right.y", "wobble.2.amount", "position"),
                 Binding("hand:left.x", "view.zoom", "position"))
    t.modifiers = (modifiers.Modifier("mod.3", "smooth", ("hand:right.roll",)),)
    rig = rig_of(DESK)
    ws = devices.wants_for(t, rig, ["acid.2", "wobble.2.amount", "mod.3"])
    assert ws == [Want("apc40", "lost", "cc", ("K1", "K2")),
                  Want("leap", "missing", "hand", ("right hand y", "right hand roll"))]
    assert devices.want_words(ws) == ("waits for apc40 (lost): K1, K2 · "
                                      "leap (not set up on this Mac): right hand y, right hand roll")
    assert devices.wants_for(t, rig, ["mod.1"]) == []
    assert devices.want_words([Want("apc40", "connected", "cc", ("K1",))]) == ""
    # a long list is cut, the rest counted
    many = Want("apc40", "lost", "cc", tuple(f"K{k}" for k in range(1, 12)))
    assert devices.want_lines([many])[0].endswith("K8, + 3 more")

    # hand rows on a meta without hands want a missing leap
    ws = devices.wants(table_of(*HAND_ROWS), rig_of(DESK))
    assert ws == [Want("leap", "missing", "hand",
                       ("right hand y", "right hand roll", "left hand x"))]
    assert ws[0].count == "3 rows" and ws[0].lacking
    # no registry at all: the same answer (a rig with nothing listed)
    assert devices.wants(table_of(*HAND_ROWS), None) == ws


def test_a_status_change_re_points_the_live_pad_picture():
    log: list[str] = []
    generic, joy = _Pad("pad", log), _Pad("joy", log)
    reg = devices.DeviceRegistry(devices=[generic, joy])
    reg.entries = [{"role": r, "kind": "gamepad", "enabled": True} for r in ("pad", "joy")]
    panel = SimpleNamespace(pad=None)
    reg.listeners.append(lambda: setattr(panel, "pad", reg.live_adapter("gamepad")))
    reg.open_all()
    assert panel.pad is generic.io and reg.adapter("gamepad") is generic.io
    reg.poll(1 / 60, 0.0)
    joy.io.on = True                                      # the Joy-Con pairs
    reg.poll(1 / 60, 0.0)
    assert panel.pad is joy.io
    assert reg.adapter("gamepad") is generic.io           # the plain pick is unchanged
    joy.io.on = False
    reg.poll(1 / 60, 0.0)
    assert panel.pad is generic.io
