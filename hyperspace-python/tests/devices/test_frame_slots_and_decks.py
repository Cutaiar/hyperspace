# ruff: noqa: F811 — `build` and the rigs are taken from support as each test's fixture argument
"""The three frame slots run in list order, and each device acts on the deck
its pointer is on."""

from __future__ import annotations

import math
from types import SimpleNamespace
from types import SimpleNamespace as NS

import pytest
from support.device_inputs import build, entries, frame  # noqa: F401
from support.loadable import have_instances
from support.meta_controller import DESK, _pointed
from support.midi import cc, note, push
from support.pad_learn import ScriptedPad
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import apc40, devices, lfo, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.params import build_meta
from hyperspace.pointer import Pointer
from hyperspace.routing import Binding, Bindings


class Fake(devices.Base):
    """A device that logs every call under its role."""

    kind = "fake"
    schemes = ("fake",)

    def __init__(self, role: str, log: list[str], *, opened: bool = True):
        super().__init__(role, io=object() if opened else None)
        self.log = log

    def poll(self, dt: float, now: float) -> None:
        self.log.append(f"{self.role}.poll")

    def learn(self, learn) -> bool:
        self.log.append(f"{self.role}.learn")
        return False

    def act(self, router) -> None:
        self.log.append(f"{self.role}.act")

    def feed(self, router) -> None:
        self.log.append(f"{self.role}.feed")

    def send(self, reg, analyzer) -> None:
        self.log.append(f"{self.role}.send")


class DeckPad:
    """Every button held, pressed or let go together, as the test says; sticks at rest."""

    on, hat = True, 0
    dt_hint = 0.0
    is_down, was_down = True, False

    def poll(self):
        pass

    def lanes(self):
        return None

    def down(self, _b):
        return self.is_down

    def pressed(self, _b):
        return self.is_down and not self.was_down

    def released(self, _b):
        return self.was_down and not self.is_down

    def hat_pressed(self, _bit):
        return False

    hat_released = hat_pressed

    def axis(self, _i):
        return 0.0

    def trigger(self, _i):
        return 0.0


class DialPad(ScriptedPad):
    """A scripted pad its device can poll: no hardware to read."""

    def poll(self) -> None:
        pass


@pytest.fixture()
def meta_rig(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


def _look(deck) -> dict:
    """What a loadable patch is, on one deck: nothing here may move when the other acts."""
    t = deck.table
    return {"bases": deck.reg.snapshot(part="patch"),
            "routes": [b.to_json() for b in t.routes()],
            "desk": [b.to_json() for b in t.desk()],
            "name": deck.loaded_patch.current,
            "landing": deck.loaded_patch.landing[1],
            "labels": dict(deck.loaded_patch.labels),
            "lit": deck.loaded_patch.active_slot,
            "steps": [s.label for s in deck.undo.stack]}


def _send(rig, *msgs) -> None:
    rig.r.inp.queue.extend(msgs)
    rig.r.midi.poll()


def _two_decks(home, launch=None):
    """Two decks as `app.main` builds them: the launch readings on the meta controller's
    registry before any deck's is built."""
    r = boot(home)
    meta_reg = build_meta(r.control, NS(chain=r.chain))
    meta_reg.dial_launch = launch
    first = Deck.build(library=r.lib, control=r.control, audio=NS(chain=r.chain),
                       table=lambda reg: Bindings([]), meta_reg=meta_reg,
                       startup=False, install=False)
    second = Deck.beside(first, lfos=lfo.LFOs(seed=1))
    meta = MetaController(first, second, mix=r.mix)
    r.lib.pointer = meta.panel_pointer
    return NS(lib=r.lib, one=first, two=second, meta=meta)


def _pointed_pads(t, *roles):
    """A pad device per role, each on its own pointer, as `app.main` points them."""
    ctx = devices.Context(reg=t.one.reg, table=t.one.table)
    made = [devices.PadDevice(role, None, ctx, io=DialPad()) for role in roles]
    for d in made:
        d.point(t.meta.pointer(d.role), t.meta.panel_pointer)
    return made


def _reads(dev) -> list[float]:
    """Stick `dev`'s left stick a little past N, polled: its left dial's lanes."""
    t = math.radians(30)
    near_ne = (math.sin(t), math.cos(t))
    dev.io.frame(axes=[near_ne[0], -near_ne[1], 0.0, 0.0, -1.0, -1.0])
    dev.poll(1 / 60, 0.0)
    return dev.io.dials()[:gp.DIAL]


def test_devices_run_poll_learn_act_then_feed_then_send_in_list_order():
    log: list[str] = []
    reg = devices.DeviceRegistry(devices=[Fake("a", log), Fake("b", log)])
    assert len(reg) == 2 and [d.role for d in reg] == ["a", "b"]
    reg.poll(1 / 60, 1.0, router=object(), learn=object())
    assert log == ["a.poll", "a.learn", "a.act", "b.poll", "b.learn", "b.act"]
    log.clear()
    reg.feed(object())
    reg.send(object(), None)
    assert log == ["a.feed", "b.feed", "a.send", "b.send"]
    log.clear()
    reg.poll(1 / 60, 1.0)                               # no router, no learn: polled only
    assert log == ["a.poll", "b.poll"]
    # a device that is not open is skipped in every slot
    log.clear()
    reg = devices.DeviceRegistry(devices=[Fake("a", log, opened=False), Fake("b", log)])
    reg.poll(1 / 60, 1.0, router=object())
    reg.feed(object())
    assert log == ["b.poll", "b.act", "b.feed"]


def test_a_press_that_completed_a_learn_delivers_no_rows_that_frame(monkeypatch):
    calls: list = []
    pad = SimpleNamespace(poll=lambda: calls.append("poll"), on=True, source="glfw", usb_pad=None)
    router = SimpleNamespace(pad=lambda p, buttons: calls.append(("rows", p is pad, buttons)))
    monkeypatch.setattr(gp, "learn_from", lambda p, learn, **kw: calls.append(("learn", learn)) or
                        learn == "taken")
    d = devices.PadDevice("pad", io=pad)
    d.poll(1 / 60, 0.0)
    assert d.learn("taken") is True
    d.act(router)
    assert calls == ["poll", ("learn", "taken"), ("rows", True, False)]
    calls.clear()
    d.poll(1 / 60, 0.0)
    assert d.learn("other") is False
    d.act(router)
    assert calls == ["poll", ("learn", "other"), ("rows", True, True)]
    assert d.status == "connected" and d.last == "glfw"
    assert [p.name for p in d.sources][:6] == list(gp.AXES)
    assert [p.address for p in d.sources][:6] == [f"axis:{n}" for n in gp.AXES]
    assert "pad:S" in [p.address for p in d.sources] and "hat:N" in [p.address for p in d.sources]
    assert [p.kind for p in d.sources].count("trigger") == len(gp.BUTTONS) + len(gp.HATS)
    assert {p.name: p.rest for p in d.sources if p.group == "sticks"} == {
        "LX": 0.5, "LY": 0.5, "RX": 0.5, "RY": 0.5}
    assert all(p.bipolar for p in d.sources if p.group == "sticks")
    pad.on = False
    pad.usb_pad = SimpleNamespace(note="usb pad: pyusb is not installed")
    assert d.status == "lost" and d.last == "usb pad: pyusb is not installed"


def test_each_shim_runs_its_halves_in_their_slots(build):
    # the bridge: reconnect in poll, publish in feed, transmit in send
    calls: list = []
    io = SimpleNamespace(reconnect=lambda: calls.append("reconnect"),
                         receive=lambda router: calls.append(("receive", router)),
                         publish=lambda router: calls.append(("publish", router)),
                         transmit=lambda chain: calls.append(("transmit", chain)),
                         on=True, error="", name="IAC", encoding="pitch", channel=0, cc=16,
                         room=16, sent=3, decoder=SimpleNamespace(n=4))
    d = devices.BridgeDevice("bridge", io=io)
    d.poll(0.0, 0.0)
    d.feed("R")
    d.send("REG", "CHAIN")
    d.send("REG", None)
    assert calls == ["reconnect", ("receive", "R"), ("publish", "R"), ("transmit", "CHAIN"),
                     ("transmit", None)]
    assert d.status == "connected" and d.last == "IAC  ·  pitch, 16 lanes  ·  3 sent"
    assert [p.address for p in d.sinks][:2] == ["bridge:0", "bridge:1"] and len(d.sinks) == 16
    assert [p.name for p in d.sources] == ["0", "1", "2", "3"]
    io.on = False
    assert d.status == "lost" and d.last == ""
    io.error = "read: gone"
    assert d.status == "error: read: gone"
    assert devices.BridgeDevice("b", {"in_lanes": 2}).sources == (
        devices.Port("0", "ext 0", group="ext", scheme="ext"),
        devices.Port("1", "ext 1", group="ext", scheme="ext"))

    # the hands: one call from the feed slot, with the frame's dt and the offered learn
    calls = []
    io = SimpleNamespace(poll=lambda dt, learn, router: calls.append((dt, learn, router)),
                         status="tracking", source=SimpleNamespace(on=True), last="", error="",
                         close=lambda: calls.append("close"))
    d = devices.HandsDevice("leap", io=io)
    d.poll(0.02, 1.0)
    assert d.learn("L") is False and calls == []
    d.feed("R")
    assert calls == [(0.02, "L", "R")]
    assert d.status == "connected" and d.last == "tracking"
    io.status, io.source.on = "connecting", False
    assert d.status == "lost" and d.last == "connecting"
    io.status = "OSError: no tracker"
    assert d.status == "error: OSError: no tracker"
    io.status = "tape"
    assert d.status == "lost"
    d.close()
    assert calls[-1] == "close" and d.io is None

    # the hands on the registry: the router holds `hand` and `hands` with their labels after a frame
    r = build(entries(launch=False) + [{"role": "leap", "kind": "hands", "enabled": True}],
              plug=())
    d = r.devices.get("leap")
    assert d.status == "connected"
    frame(r)
    lay = d.io.layout
    assert len(r.router.feeds["hand"]) == lay.n
    assert r.router.labels["hands"] == lay.pair_names
    assert len(d.sources) == lay.n + len(lay.pair_addresses)
    assert {p.scheme for p in d.sources} == {"hand", "hands"}
    assert devices.HandsDevice is type(d)


def test_a_device_gets_its_pointer_whenever_it_opens_and_its_own_io_takes_one_without_recursing():
    pointer = Pointer(SimpleNamespace(reg="r", table="t"))
    pad = devices.PadDevice("late", None, devices.Context(), io=None)
    pad.open = lambda: None
    pad.__dict__["status_"] = None
    registry = devices.DeviceRegistry(devices=[])
    registry.point(lambda role: pointer, Pointer(None))
    registry.devices.append(pad)
    assert pad.pointer is None
    assert registry._open(pad)
    assert pad.pointer is pointer and pad.reg == "r" and pad.table == "t"

    class Own(devices.Base):
        pass

    d = Own("cam", {})
    d.io = d
    ptr = object()
    d.point(ptr, None)
    assert d.pointer is ptr


def _desk_on_deck_2(rig):
    meta, one, two, midi = rig.meta, rig.one, rig.two, rig.r.midi
    mine, other = one.reg["shape.1.speed"], two.reg["shape.1.speed"]
    assert mine is not other
    one.table.add(Binding("cc:0:60", "shape.1.speed", "abs", layer="preset", pickup=False))
    two.table.add(Binding("cc:0:61", "shape.1.speed", "abs", layer="preset", pickup=False))
    mine.set_norm(0.0)
    other.set_norm(0.0)
    _send(rig, cc(60, 127))
    midi._land_all()
    assert mine.norm > 0.5 and other.norm == 0.0            # deck 1's row, deck 1's base
    landed, before = mine.norm, _look(one)
    meta.point(DESK, two)
    assert midi.reg is two.reg and midi.table is two.table
    _send(rig, cc(60, 0))                                    # deck 1's row is not on deck 2
    midi._land_all()
    assert other.norm == 0.0 and mine.norm == landed
    _send(rig, cc(61, 127))                                  # deck 2's own
    midi._land_all()
    assert other.norm > 0.5 and mine.norm == landed
    assert _look(one) == before


def _pad_on_deck_2(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    one.table.add(Binding("pad:RP", "shape.1.lines", "toggle", layer="preset"))
    two.table.add(Binding("pad:LP", "shape.1.lines", "toggle", layer="preset"))
    pad = devices.PadDevice("pad", None, devices.Context(reg=one.reg, table=one.table),
                            io=DeckPad())
    registry = devices.DeviceRegistry(devices=[pad])
    registry.point(meta.pointer, meta.panel_pointer)
    assert pad.pointer is meta.pointer("pad") and pad.reg is one.reg
    meta.point("pad", two)
    assert pad.reg is two.reg and pad.table is two.table
    assert registry.table_of("pad") is two.table
    before, was = _look(one), two.reg["shape.1.lines"].base
    registry.poll(1 / 60, 1.0, router=one.router)            # the frame's: for one unpointed
    assert not registry.error
    assert two.reg["shape.1.lines"].base != was
    assert _look(one) == before


def _learn_on_the_panels_deck(rig):
    meta, one, two, midi = rig.meta, rig.one, rig.two, rig.r.midi
    meta.point_panel(two)
    have_instances(two)                       # deck 2 copies its shape
    before = _look(one)
    midi.learner.arm("instances.1.amplitude")
    assert two.learn.learning == "instances.1.amplitude" and one.learn.learning is None
    _send(rig, cc(99, 64), cc(99, 90))
    assert [b for b in two.table.bindings if b.target == "instances.1.amplitude" and "99" in b.source]
    assert _look(one) == before


@pytest.mark.parametrize("case", [_desk_on_deck_2, _pad_on_deck_2, _learn_on_the_panels_deck],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_device_on_deck_2_moves_deck_2_and_leaves_deck_1(meta_rig, case):
    case(meta_rig)


def _gesture_in_flight(rig):
    """A glide in flight and a note down: gone at the first look after the move, so the
    glide does not step and the release does not fire on the new deck."""
    meta, one, two, midi = rig.meta, rig.one, rig.two, rig.r.midi
    one.table.add(Binding("cc:0:60", "shape.1.speed", "abs", layer="preset", pickup=False))
    one.table.add(Binding("note:0:70", "shape.1.lines", "toggle", layer="preset"))
    one.table.slew = 1.0
    _send(rig, cc(60, 127), note(70))
    assert midi._held and midi._slews
    other_was = two.reg["shape.1.speed"].base, two.reg["shape.1.lines"].base
    meta.point(DESK, two)
    _send(rig, note(70, 0))
    assert midi._held == {} and "shape.1.speed" not in midi._slews
    assert (two.reg["shape.1.speed"].base, two.reg["shape.1.lines"].base) == other_was


def _release_after_the_move(rig):
    """A press on deck 1, the desk moved, the note-off: the control's `momentary`
    row on deck 2 does not hear a release, so its latched toggle stays on."""
    meta, one, two, midi = rig.meta, rig.one, rig.two, rig.r.midi
    one.table.add(Binding("note:0:70", "shape.1.lines", "toggle", layer="preset"))
    two.table.add(Binding("note:0:70", "shape.1.lines", "momentary", layer="preset"))
    two.reg["shape.1.lines"].set(True)
    _send(rig, note(70))
    meta.point(DESK, two)
    _send(rig, note(70, 0))
    assert two.reg["shape.1.lines"].value is True
    assert midi._held == {}                                  # that release spent its key
    _send(rig, note(70), note(70, 0))                         # the next press is the new deck's
    assert two.reg["shape.1.lines"].value is False


@pytest.mark.parametrize("case", [_gesture_in_flight, _release_after_the_move],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_desk_moved_mid_gesture_leaves_nothing_on_either_deck(meta_rig, case):
    case(meta_rig)


def test_two_pads_on_two_decks_each_read_their_own_decks_dial_modes(tmp_path):
    t = _two_decks(tmp_path / "home")
    a, b = _pointed_pads(t, "pad", "p2")
    t.meta.point("pad", t.one)
    t.meta.point("p2", t.two)
    t.two.reg["pad.dial.left"].set(1)
    _reads(a), _reads(b)
    assert a.io.dial_modes["L"] == "petal" and b.io.dial_modes["L"] == "blend"


def test_the_crossfader_and_master_move_the_meta_param_whatever_deck_the_desk_is_on(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    r.mix.xfade = 0.0
    for on_air in (True, False):
        r.mix.xfade = 0.0
        if not on_air:
            meta.register("apc40", 2)
            meta.move_player(2, "off_air")
        assert (r.midi.reg is r.reg) is on_air
        xf, dim = r.reg["output.xfade"], r.reg["output.dim"]
        rows = {b.target: b for b in r.midi.table.bindings}
        rows["output.xfade"].caught = rows["output.dim"].caught = False
        push(r, cc(apc40.CC_XFADE, 0), cc(apc40.CC_XFADE, 64))
        assert xf.value == pytest.approx(64 / 127, abs=0.01), on_air
        push(r, cc(apc40.CC_MASTER, 127), cc(apc40.CC_MASTER, 64))
        assert dim.value == pytest.approx(64 / 127, abs=0.02), on_air
    undo.install(None)
