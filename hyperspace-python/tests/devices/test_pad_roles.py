"""Which pad is which role: controller specs matched to models, who borrows which pad, by its place,
its road and its controller, and the layout rows a model brings."""

import pytest
from support.pads_hid import EDGE as EDGE_INFO
from support.pads_local import Joystick, Joysticks, Plugged, Wired
from support.pads_nintendo import JOYCON_L, JOYCON_R, FakeJoyCon
from support.pads_sony import usb_report
from support.presses import totem_step
from support.totem import DT

import hyperspace.gamepad as gp
from devices._7 import EDGE, JOYCON, ArmedLearn, layout_rig, press
from hyperspace import deviceentry, devices, padwire, totem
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


# ---- who borrows which ----

def two_pads(hub, *, pin2=None, **how):
    claims = hub.claims()
    one, two = Pad(**how), Pad(**how)
    one.attach(claims, "pad")
    two.attach(claims, "p2", joystick=pin2)
    return claims, one, two


def polled(*pads):
    """The index of the GLFW joystick each reads after a poll, None for none."""
    for p in pads:
        p.poll(1 / 60)
    return tuple(int(p.hid_pad.key) if p.on else None for p in pads)


def test_pads_take_joysticks_in_list_order_and_a_pin_holds_one(monkeypatch, tmp_path):
    # each pad reads its own controller: the next joystick there that no other pad has taken,
    # in list order (the order they poll)
    sticks = Joysticks(monkeypatch, 0, 1)
    for j, stick in sticks.at.items():
        stick.buttons[j] = 1                              # which one a pad reads
    hub = Plugged()
    _, one, two = two_pads(hub)
    assert polled(one, two) == (0, 1)
    assert one.down(0) and two.down(1) and not one.down(1)
    assert polled(one, two) == (0, 1)                     # each keeps its own

    # an unpinned pad whose joystick leaves is lost, then takes the next free one
    gone = sticks.at.pop(0)
    hub.look()
    assert polled(one, two) == (None, 1)                  # pad 1 is lost; p2 keeps reading
    sticks.at[2] = Joystick()                             # a third pad appears
    hub.look()
    assert polled(one, two) == (2, 1)
    sticks.at[0] = gone                                   # the first comes back: free, untaken
    hub.look()
    assert polled(one, two) == (2, 1)

    # `joystick = 1` pins a pad: it reads only that index, waits while it is absent, and no
    # unpinned pad takes it
    sticks = Joysticks(monkeypatch, 0)
    hub = Plugged()
    _, one, two = two_pads(hub, pin2=1)
    assert polled(one, two) == (0, None)                  # p2 waits for joystick 1
    sticks.at = {1: Joystick()}
    hub.look()
    assert polled(one, two) == (None, 1)                  # 1 is p2's, never pad's
    sticks.at[0] = Joystick()
    hub.look()
    assert polled(one, two) == (0, 1)

    # an unpinned pad reading a joystick pinned to another pad (it took it before the pin)
    # lets it go once the pinned pad asks
    Joysticks(monkeypatch, 1)
    claims = Plugged().claims()
    one, two = Pad(), Pad()
    one.attach(claims, "pad")
    assert polled(one) == (1,)
    two.attach(claims, "p2", joystick=1)
    assert polled(one, two) == (None, 1)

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
    assert padwire.glfw.JOYSTICK_LAST + 1 == deviceentry.JOYSTICKS           # the two counts agree
    # one GLFW index, one pad: a second entry pinned to it is dropped, said
    ents, problems, _ = deviceentry.checked([{"role": "pad", "kind": "gamepad", "joystick": 1},
                                              {"role": "p2", "kind": "gamepad", "joystick": 1}],
                                             tmp_path)
    assert [e["role"] for e in ents] == ["pad"]
    assert any("joystick = 1 is pinned by an earlier pad" in n for n in problems)


def config_entries(entries: list[dict]) -> list[dict]:
    """Entries with the kind's defaults filled in, as `deviceentry.checked` gives them."""
    return [{**deviceentry.kind_defaults(e["kind"]), **e} for e in entries]


def test_each_pad_is_read_by_one_entry_over_whatever_road_it_takes(monkeypatch):
    # a Bluetooth Xbox pad over GLFW and a wired one over libusb: one each, in list order
    sticks = Joysticks(monkeypatch, 0)
    wired = Wired(padwire.decode(bytes((0x00, 0x14)) + bytes(18)))
    wired.name = "Afterglow"
    hub = Plugged(wired=wired)
    entries = [{"role": "pad", "kind": "gamepad", "enabled": True},
               {"role": "p2", "kind": "gamepad", "enabled": True}]
    reg = devices.DeviceRegistry(config_entries(entries), devices.Context(sources=hub))
    reg.open_all()
    reg.poll(1 / 60, 0.0)
    lines = status.device_lines(reg)
    assert {line.split("  ·  ")[-1] for line in lines} == {"glfw 0: stick 0", "usb: Afterglow"}, lines
    assert all("connected  ·  27 sources" in line for line in lines)
    sticks.at.clear()                                        # the Bluetooth pad goes
    hub.look()
    reg.poll(1 / 60, 0.0)
    assert sorted(d.status for d in reg.devices) == ["connected", "lost"]
    reg.close()
    assert wired.closed == 1

    # a pad goes only to an entry whose `controller` names it, and by a road it may take
    claims = Plugged(wired=wired).claims()
    edge, no_usb, x360 = Pad(usb=True, controller="edge"), Pad(usb=False), Pad(usb=True, controller="x360")
    for p in (edge, no_usb, x360):
        p.attach(claims, "")
    assert polled_on(edge, no_usb, x360) == (False, False, True)


def polled_on(*pads):
    for p in pads:
        p.poll(1 / 60)
    return tuple(p.on for p in pads)


def test_the_hubs_lend_pads_by_controller_in_list_order(monkeypatch):
    plugged = Plugged([EDGE_INFO, DUALSENSE_BT])
    hub = plugged.claims().hub

    def pad(**how):
        return Pad(hid=True, **how)
    a, b, c = pad(), pad(), pad()
    assert hub.take(a, "dualsense").model.id == "dualsense"
    assert hub.take(b, "any").model.id == "edge"
    assert hub.take(c, "edge") is None                       # the Edge is b's
    assert hub.take(b, "any").model.id == "edge"             # kept while held
    hub.release(b)
    assert hub.take(c, "054c:0df2").model.id == "edge"
    plugged.found.remove(EDGE_INFO)                          # unplugged
    plugged.look()
    assert hub.take(c, "edge") is None
    # only the gamepad interface, one record per path
    assert [d["path"] for d in hid.pad_devices(
        lambda v, p: [EDGE_INFO, EDGE_INFO, {**EDGE_INFO, "path": b"kb", "usage": 6},
                      {**EDGE_INFO, "path": b"x", "product_id": 0x1234}])] == [b"edge-1"]

    # Joy-Cons go only to an entry that may take them
    found = [JOYCON_L, JOYCON_R]
    hub = Plugged(found, opener=lambda i: FakeJoyCon()).claims().hub
    xbox_only, right, any_ = pad(), pad(), pad()
    assert hub.take(xbox_only, "xbox") is None
    assert hub.take(right, "joycon-r").model.id == "joycon-r"
    assert hub.take(any_, "nintendo").model.id == "joycon-l"
    assert models.may_be_hid("joycon-l") and models.may_be_hid("057e:2006")
    assert models.may_be_hid("nintendo") and not models.may_be_hid("xbox")
    assert hid.pad_devices(lambda vid, pid: [d for d in found if d["vendor_id"] == vid]) == found

    # a pad on a joystick keeps it when an Edge arrives
    Joysticks(monkeypatch, guids={0: XBOX_GUID})
    plugged = Plugged()
    _, one, two = two_pads(plugged, hid=True)
    assert polled_on(one, two) == (True, False)
    plugged.found.append(EDGE_INFO)                          # plugged in mid-show
    plugged.look()
    assert polled_on(one, two) == (True, False)              # asked for, and it has said nothing yet
    plugged.readers[0]._take(bytes(usb_report()))
    assert polled_on(one, two) == (True, True)
    assert one.source == "glfw" and two.source == "hid" and two.model.id == "edge"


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
    totem_step(state, pad, reg, DT, "edge")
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


def test_a_pad_is_listed_by_its_name_and_its_usb_id(monkeypatch):
    from hyperspace import detected, devicecatalog
    Joysticks(monkeypatch, guids={0: EDGE_GUID.encode(), 1: None})      # (GLFW gives a GUID as bytes)
    monkeypatch.setattr(padwire.glfw, "get_joystick_name", lambda j: b"DualSense Edge Wireless Controller")
    hub = Plugged(wired=Wired())
    of = {f.vid: f for f in detected.pad_scan(hub)()}
    edge, unknown, wired = of[0x054C], of[None], of[0x1BAD]
    assert (edge.vid, edge.pid, edge.name) == (0x054C, 0x0DF2, "DualSense Edge Wireless Controller")
    assert devicecatalog.recognise(edge).id == "edge"
    assert unknown.vid is None and devicecatalog.recognise(unknown).kind == "gamepad"
    assert devicecatalog.recognise(wired).id == "x360"
