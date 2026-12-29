"""Which pad is which role: controller specs matched to models, the GLFW
joysticks and the one lent USB reader the pads share, the hid hub's lending
by controller, and the layout rows a model brings."""

from types import SimpleNamespace as NS

import pytest
from support.pads_hid import EDGE as EDGE_INFO
from support.pads_hid import FakeDev
from support.pads_nintendo import JOYCON_L, JOYCON_R, FakeJoyCon
from support.pads_sony import usb_report
from support.totem import DT

import hyperspace.gamepad as gp
from devices._7 import EDGE, JOYCON, ArmedLearn, layout_rig, press
from hyperspace import deviceentry, devices, totem
from hyperspace.devices import Context, PadDevice
from hyperspace.gamepad import Pad
from hyperspace.pads import hid, layout, models
from hyperspace.surface import status

DUALSENSE_BT = {"path": b"ds-1", "vendor_id": 0x054C, "product_id": 0x0CE6,
                "usage_page": 1, "usage": 5, "bus_type": 2}
EDGE_GUID = "030000004c050000f20d000000010000"
XBOX_GUID = "030000005e040000130b000009050000"


def test_a_controller_spec_matches_models_by_id_family_and_usb_id():
    edge = models.MODELS["edge"]
    assert models.by_ids(0x054C, 0x0DF2) is edge
    assert models.by_ids(0x045E, 0x0B13).id == "xbox"        # any Microsoft pad
    assert models.by_ids(0x1234, 0x5678).id == "generic" and models.by_ids(None, None).id == "generic"
    assert models.glfw_ids("030000004c050000f20d000000010000") == (0x054C, 0x0DF2)
    assert models.glfw_ids("030000005e040000130b000009050000") == (0x045E, 0x0B13)
    assert models.glfw_ids(b"030000004c050000f20d000000010000") == (0x054C, 0x0DF2)   # as GLFW gives it
    assert models.glfw_ids(None) == (None, None) and models.glfw_ids("78696e70757401") == (None, None)
    assert models.parse_spec(" Edge ") == "edge" and models.parse_spec("054C:0DF2") == "054c:0df2"
    assert models.parse_spec("wiimote") is None and models.parse_spec(3) is None
    for spec, ok in (("any", True), ("edge", True), ("sony", True), ("dualsense", False),
                     ("xbox", False), ("054c:0df2", True), ("054c:0ce6", False)):
        assert models.matches(spec, edge, 0x054C, 0x0DF2) is ok, spec
    assert edge.has("back") and not models.MODELS["dualsense"].has("back")
    assert edge.outputs == {"light", "rumble", "triggers", "players", "mic"}
    assert models.N_CANON > max(models.CANON.values())
    assert models.is_model(edge) and not models.is_model(object())


# ---- the GLFW joysticks and the lent USB reader ----

def report(b2=0, b3=0, lt=0, rt=0, lx=0, ly=0, rx=0, ry=0) -> bytes:
    def s16(v):
        return int(v).to_bytes(2, "little", signed=True)
    return bytes((0x00, 0x14, b2, b3, lt, rt)) + s16(lx) + s16(ly) + s16(rx) + s16(ry) + bytes(6)


class FakeJoysticks:
    """Several GLFW joysticks: `present` is the set of jids plugged in,
    each with its own buttons (button `jid` held, so a test can tell
    which one a pad reads)."""

    def __init__(self, *present: int):
        self.present = set(present)

    def install(self, monkeypatch):
        def buttons(j):
            b = [0] * 16
            b[j] = 1
            return (b, len(b))
        monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j in self.present)
        monkeypatch.setattr(gp.glfw, "get_joystick_buttons", buttons)
        monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: ([0], 1))
        monkeypatch.setattr(gp.glfw, "get_joystick_axes",
                            lambda j: ([0.0, 0.0, 0.0, 0.0, -1.0, -1.0], 6))


def two_pads(*, pin2=None, usb=False):
    claims = gp.Claims()
    one, two = Pad(usb=usb), Pad(usb=usb)
    one.attach(claims, "pad")
    two.attach(claims, "p2", joystick=pin2)
    return claims, one, two


def test_pads_take_joysticks_in_list_order_and_a_pin_holds_one(monkeypatch, tmp_path):
    # each pad reads its own controller: the next present GLFW joystick no other pad has
    # taken, in list order (the order they poll)
    fake = FakeJoysticks(0, 1)
    fake.install(monkeypatch)
    claims, one, two = two_pads()
    one.poll()
    two.poll()
    assert (one.jid, two.jid) == (0, 1) and one.on and two.on
    assert one.down(0) and two.down(1) and not one.down(1)
    assert claims.taken == {0: one, 1: two}
    one.poll()
    two.poll()
    assert (one.jid, two.jid) == (0, 1)                   # each keeps its own

    # an unpinned pad whose joystick leaves is lost, then takes the next free one
    fake = FakeJoysticks(0, 1)
    fake.install(monkeypatch)
    claims, one, two = two_pads()
    one.poll()
    two.poll()
    fake.present.discard(0)
    one.poll()
    two.poll()
    assert not one.on and one.jid is None and two.jid == 1   # pad 1 is lost; p2 keeps reading
    assert 0 not in claims.taken
    fake.present.add(2)                                    # a third pad appears
    one.poll()
    two.poll()
    assert one.on and one.jid == 2 and two.jid == 1
    fake.present.add(0)                                    # the first comes back: free, untaken
    one.poll()
    two.poll()
    assert (one.jid, two.jid) == (2, 1)

    # `joystick = 1` pins a pad: it reads only that index, waits while it is absent, and no
    # unpinned pad takes it
    fake = FakeJoysticks(0)
    fake.install(monkeypatch)
    claims, one, two = two_pads(pin2=1)
    assert claims.pinned == {1: two}
    one.poll()
    two.poll()
    assert one.jid == 0 and not two.on                    # p2 waits for joystick 1
    fake.present = {1}
    one.poll()
    two.poll()
    assert not one.on and two.jid == 1                    # 1 is p2's, never pad's
    fake.present = {0, 1}
    one.poll()
    two.poll()
    assert (one.jid, two.jid) == (0, 1)

    # an unpinned pad reading a joystick pinned to another pad (it took it before the pin)
    # lets it go once the pinned pad asks
    fake = FakeJoysticks(1)
    fake.install(monkeypatch)
    claims = gp.Claims()
    one, two = Pad(), Pad()
    one.attach(claims, "pad")
    one.poll()
    assert one.jid == 1
    two.attach(claims, "p2", joystick=1)
    one.poll()
    two.poll()
    assert one.jid is None and two.jid == 1

    # a gamepad entry's `joystick` is a GLFW index, 0-15: a whole number in range pins the
    # pad; anything else is a note and the pad takes the next free one
    ents, problems, said = deviceentry.checked([
        {"role": "pad", "kind": "gamepad"},
        {"role": "p2", "kind": "gamepad", "joystick": "x"},
        {"role": "p3", "kind": "gamepad", "joystick": 2},
        {"role": "p4", "kind": "gamepad", "joystick": 16}], tmp_path)
    ents = {e["role"]: e for e in ents}
    assert "joystick" not in ents["pad"] and "joystick" not in ents["p2"]
    assert ents["p3"]["joystick"] == 2 and "joystick" not in ents["p4"]
    said = [n for n in said if "joystick" in n]
    assert len(said) == 2 and "'x'" in said[0] and "16" in said[1]
    assert len(gp.JOYSTICKS) == deviceentry.JOYSTICKS           # the two counts agree
    # one GLFW index, one pad: a second entry pinned to it is dropped, said
    ents, problems, _ = deviceentry.checked([{"role": "pad", "kind": "gamepad", "joystick": 1},
                                              {"role": "p2", "kind": "gamepad", "joystick": 1}],
                                             tmp_path)
    assert [e["role"] for e in ents] == ["pad"]
    assert any("joystick = 1 is pinned by an earlier pad" in n for n in problems)


def config_entries(entries: list[dict]) -> list[dict]:
    """Entries with the kind's defaults filled in, as `deviceentry.checked` gives them."""
    return [{**deviceentry.kind_defaults(e["kind"]), **e} for e in entries]


class Rest:
    """A USB reader at rest that never closes anything real."""

    name, note = "", ""

    def latest(self):
        return gp.decode(report())

    def close(self):
        pass


def test_the_usb_reader_is_lent_to_the_pad_with_no_joystick(monkeypatch):
    # the one libusb reader is lent, not owned: one `UsbPad` ever, lent to the first pad in
    # list order with `usb` on and no GLFW joystick, and kept by its holder while that holds
    # (sticky). A pad reading GLFW never holds it; the reader closes once, when the last pad
    # that could borrow it closes
    fake = FakeJoysticks(0)
    fake.install(monkeypatch)
    made = []
    rest = gp.decode(report())

    class Counted:
        def __init__(self):
            made.append(self)
            self.name, self.note, self.closed = "", "", 0

        def latest(self):
            return rest

        def close(self):
            self.closed += 1

    monkeypatch.setattr(gp, "UsbPad", Counted)
    claims, one, two = two_pads(usb=True)
    for _ in range(3):
        one.poll()
        two.poll()
    assert one.jid == 0 and one.source == "glfw" and two.source == "usb"
    assert len(made) == 1 and claims.usb is two and two.usb_pad is made[0]
    assert one.usb_pad is None and one.usb and two.usb       # nobody's switch was turned off
    assert one.usb_note == "usb: lent to p2" and two.usb_note == ""
    fake.present.discard(0)                                  # the Bluetooth pad goes
    for _ in range(2):
        one.poll()
        two.poll()
    assert claims.usb is two and two.source == "usb" and not one.on   # sticky: p2 keeps it
    assert len(made) == 1
    two.close()
    assert made[0].closed == 0                               # pad may still borrow it
    one.poll()
    assert claims.usb is one and one.usb_pad is made[0] and one.source == "usb"
    assert one.usb_note == "" and len(made) == 1
    one.close()
    assert made[0].closed == 1 and claims.reader is None
    assert claims.usb is None and claims.taken == {} and claims.order == []

    # a holder that gets a GLFW joystick lets the reader go that poll
    fake = FakeJoysticks()
    fake.install(monkeypatch)
    monkeypatch.setattr(gp, "UsbPad", Rest)
    claims, one, two = two_pads(usb=True)
    one.poll()
    two.poll()
    assert claims.usb is one and one.source == "usb" and two.usb_note == "usb: lent to pad"
    fake.present.add(0)
    one.poll()
    two.poll()
    assert one.source == "glfw" and one.usb_pad is None and claims.usb is two
    assert two.source == "usb"

    # both entries at the default `usb = true`; the Bluetooth pad reads GLFW joystick 0, so the
    # one USB reader is lent to the second pad: its line names the wired pad, the first says to
    # whom the reader is lent
    class Wired:
        name, note = "Afterglow", ""

        def latest(self):
            return gp.decode(bytes((0x00, 0x14)) + bytes(18))

        def close(self):
            pass

    monkeypatch.setattr(gp, "UsbPad", Wired)
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j == 0)
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: ([0] * 16, 16))
    monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: ([0], 1))
    monkeypatch.setattr(gp.glfw, "get_joystick_axes",
                        lambda j: ([0.0, 0.0, 0.0, 0.0, -1.0, -1.0], 6))
    entries = [{"role": "pad", "kind": "gamepad", "enabled": True},
               {"role": "p2", "kind": "gamepad", "enabled": True}]
    reg = devices.DeviceRegistry(config_entries(entries), devices.Context())
    reg.open_all()
    reg.poll(1 / 60, 0.0)
    assert status.device_lines(reg) == [
        "pad  ·  gamepad  ·  connected  ·  27 sources  ·  glfw 0  ·  usb: lent to p2",
        "p2  ·  gamepad  ·  connected  ·  27 sources  ·  usb: Afterglow"]
    reg.close()

    # the libusb road honours `controller`
    claims = gp.Claims()
    edge, x360 = gp.Pad(usb=True, controller="edge"), gp.Pad(usb=True, controller="x360")
    edge.attach(claims, "pad")
    x360.attach(claims, "p2")
    assert claims.lend() is x360


# ---- the hid hub ----

def glfw_sees(monkeypatch, guids: dict[int, str]):
    """GLFW's raw API over joysticks with these GUIDs, all at rest."""
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j in guids)
    monkeypatch.setattr(gp.glfw, "get_joystick_guid", lambda j: guids[j])
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: ([0] * 19, 19))
    monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: ([0], 1))
    monkeypatch.setattr(gp.glfw, "get_joystick_axes", lambda j: ([0.0] * 4 + [-1.0, -1.0], 6))


def claims_with_edge(found=(EDGE_INFO,)):
    """The registry's shared claims, its hub over a fake hidapi seeing `found`."""
    claims = gp.Claims()
    claims.hub = hid.HidHub(start=False, enumerate_=lambda v, p: list(found),
                            opener=lambda i: FakeDev(), start_readers=False)
    claims.hub.scan()
    for r in claims.hub.readers.values():
        r._take(bytes(usb_report(p7=0x28)))          # reporting: the cross held
    return claims


def test_the_hubs_lend_pads_by_controller_in_list_order(monkeypatch):
    found = [EDGE_INFO, DUALSENSE_BT]
    hub = hid.HidHub(start=False, enumerate_=lambda v, p: found, opener=lambda i: FakeDev(),
                     start_readers=False)
    hub.scan()
    assert len(hub.readers) == 2
    for r in hub.readers.values():
        r.transport = "usb"
    a, b, c = object(), object(), object()
    assert hub.take(a, "dualsense").model.id == "dualsense"
    assert hub.take(b, "any").model.id == "edge"
    assert hub.take(c, "edge") is None                       # the Edge is b's
    assert hub.take(b, "any").model.id == "edge"             # kept while held
    hub.release(b)
    assert hub.take(c, "054c:0df2").model.id == "edge"
    assert hub.holds(0x054C, 0x0DF2)
    found.remove(EDGE_INFO)                                  # unplugged
    hub.scan()
    assert hub.take(c, "edge") is None and not hub.holds(0x054C, 0x0DF2)
    # only the gamepad interface, one record per path
    assert [d["path"] for d in hid.sony_devices(
        lambda v, p: [EDGE_INFO, EDGE_INFO, {**EDGE_INFO, "path": b"kb", "usage": 6},
                      {**EDGE_INFO, "path": b"x", "product_id": 0x1234}])] == [b"edge-1"]

    # Joy-Cons go only to an entry that may take them
    found = [JOYCON_L, JOYCON_R]
    hub = hid.HidHub(start=False, enumerate_=lambda vid, pid: [d for d in found
                                                                if d["vendor_id"] == vid],
                     opener=lambda i: FakeJoyCon(), start_readers=False)
    hub.scan()
    assert {r.model.id for r in hub.readers.values()} == {"joycon-l", "joycon-r"}
    xbox_only, right, any_ = NS(), NS(), NS()
    assert hub.take(xbox_only, "xbox") is None
    assert hub.take(right, "joycon-r").model.id == "joycon-r"
    assert hub.take(any_, "nintendo").model.id == "joycon-l"
    assert models.may_be_hid("joycon-l") and models.may_be_hid("057e:2006")
    assert models.may_be_hid("nintendo") and not models.may_be_hid("xbox")
    assert hid.pad_devices(lambda vid, pid: [d for d in found if d["vendor_id"] == vid]) == found

    # an xbox-only entry builds no hid hub
    monkeypatch.setattr(hid, "available", lambda: True)
    pad = gp.Pad(hid=True, controller="xbox")
    assert pad._hub() is None and pad.__dict__.get("_own_hub") is None

    # a pad on a joystick keeps it when an Edge arrives
    glfw_sees(monkeypatch, {0: XBOX_GUID})
    claims = claims_with_edge(found=())
    one, two = gp.Pad(hid=True), gp.Pad(hid=True)
    one.attach(claims, "pad")
    two.attach(claims, "p2")
    for p in (one, two):
        p.poll(1 / 60)
    assert one.source == "glfw" and not two.on
    claims.hub.enumerate_ = lambda v, p: [EDGE_INFO]      # the Edge plugged in mid-show
    claims.hub.scan()
    for r in claims.hub.readers.values():
        r._take(bytes(usb_report()))
    for p in (one, two):
        p.poll(1 / 60)
    assert one.source == "glfw" and one.jid == 0          # nobody moved
    assert two.source == "hid" and two.model.id == "edge"


# ---- layouts ----

def test_a_models_layout_rows_stand_in_on_that_pad_alone():
    # a control the layout holds is no pole
    joy = models.MODELS["joycon-l"]
    assert not models.control_free(joy, "LP") and not models.control_free(joy, "RP")
    assert ("RP", "LP") not in models.natural_pairs(joy)
    assert layout.paired_with("pad:LP", joy) is None
    assert models.control_free(joy, "N")

    # each Joy-Con's reset zeroes the totem and its switch toggles it
    for model, reset, switch in ((JOYCON, "VIEW", "SHARE"),
                                 (models.MODELS["joycon-r"], "MENU", "GUIDE")):
        reg, state, router, pad = layout_rig(model)
        assert reg["totem.on"].value is False
        press(router, pad, switch)
        assert reg["totem.on"].value is True
        state.ang[0] = 1.0
        press(router, pad, reset)
        assert state.ang == [0.0] * 6
        press(router, pad, switch)
        assert reg["totem.on"].value is False

    # the Edge has rows of its own and keeps its steering job and its A reset
    assert EDGE.layout and not EDGE.totem_layout
    assert JOYCON.totem_layout and models.MODELS["joycon-r"].totem_layout

    reg, state, router, pad = layout_rig(EDGE)
    start, lines = reg["shape.1.form"].base, reg["shape.1.lines"].value
    press(router, pad, "LB")
    assert reg["shape.1.form"].base != start                  # the factory's row
    press(router, pad, "LP")
    assert reg["shape.1.lines"].value == lines                # its back buttons are its layout's
    assert not models.control_free(EDGE, "LP") and models.control_free(EDGE, "LB")
    assert totem.skip_of(pad) == totem.SKIP
    dev = PadDevice("edge", {}, Context(reg=reg), io=pad)
    dev._dt = DT
    reg["totem.on"].set(True)
    state.driving = "edge"
    state.ang[0] = 1.0
    pad.frame(hold=("S",))
    totem.step(state, pad, reg, DT, "edge")
    assert state.ang[0] == pytest.approx(0.0, abs=1e-6)     # A resets the Edge's totem

    # the Edge's unrouted stick keeps orbiting under the totem; a Joy-Con's is let go
    for model, orbits in ((EDGE, True), (JOYCON, False)):
        reg, _, router, pad = layout_rig(model)
        pad.axis = lambda i: 1.0 if i == gp.AX_LX else 0.0
        pad.lanes = lambda: [1.0, 0.5, 0.5, 0.5, 0.0, 0.0]
        dev = PadDevice("pad", {}, Context(reg=reg), io=pad)
        dev._dt = 1 / 60
        reg["totem.on"].set(True)
        yaw = reg["shape.1.orientation.y"].base
        for _ in range(5):
            pad.frame()
            dev.act(router)
        assert (reg["shape.1.orientation.y"].base != pytest.approx(yaw, abs=1e-6)) is orbits, model.id

    # the Edge's unrouted trigger keeps riding view.depth4 under the totem; a Joy-Con's is
    # kept off the steering job
    for model, rides in ((EDGE, True), (JOYCON, False)):
        reg, _, router, pad = layout_rig(model)
        pad.trigger = lambda i: 1.0 if i == gp.AX_RT else 0.0
        pad.lanes = lambda: [0.5, 0.5, 0.5, 0.5, 0.0, 1.0]
        dev = PadDevice("pad", {}, Context(reg=reg), io=pad)
        dev._dt = 1 / 60
        reg["totem.on"].set(True)
        depth = reg["shape.1.depth4"].base
        for _ in range(5):
            pad.frame()
            dev.act(router)
        assert (reg["shape.1.depth4"].base != pytest.approx(depth, abs=1e-6)) is rides, model.id

    # a learn leaves the Edge's record, its save and its four chase buttons alone and takes
    # every other
    own = {"VIEW", "MENU", "LP", "RP", "LFN", "RFN"}
    reg, _, _, pad = layout_rig(EDGE)
    assert own < set(pad.buttons_named)
    dev = PadDevice("edge", {}, Context(reg=reg), io=pad)
    for button in pad.buttons_named:
        lands = button not in own
        pad.frame()
        pad.frame(hold=(button,))
        learn = ArmedLearn()
        assert dev.learn(learn) is lands, button
        assert learn.got == ([f"pad:{button}"] if lands else []), button


def test_the_detector_knows_a_pad_whose_guid_glfw_gives_as_bytes(monkeypatch):
    import glfw

    from hyperspace import detected, devicecatalog
    monkeypatch.setattr(glfw, "joystick_present", lambda j: j == glfw.JOYSTICK_1)
    monkeypatch.setattr(glfw, "get_joystick_name", lambda j: b"DualSense Edge Wireless Controller")
    monkeypatch.setattr(glfw, "get_joystick_guid", lambda j: b"030000004c050000f20d000000010000")
    (found,) = detected.glfw_scan()
    assert (found.vid, found.pid) == (0x054C, 0x0DF2)
    assert devicecatalog.recognise(found).id == "edge"
