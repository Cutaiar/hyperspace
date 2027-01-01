"""The pad window's read: what each control of the pad drawn does on the
client's deck, the pad as it reads now, the stick's quiet lanes and the free
axes' job, the totem's and the poi's state; the panel's alone."""

from __future__ import annotations

from types import SimpleNamespace as NS

from support.paired_axes import ScriptedPad
from support.presses import deliver
from support.totem import DT
from support.totem import FakePad as MotionPad
from support.totem import rig as totem_rig

from hyperspace import gamepad, params, routing
from hyperspace.devices import Context, PadDevice
from hyperspace.pads import lanes, layout, models
from hyperspace.routing import Binding, Bindings, padmap
from hyperspace.surface import PANEL, Surface, gamepads
from hyperspace.surface.refusal import Refusal

JOYCON, EDGE = models.MODELS["joycon-l"], models.MODELS["edge"]


def _table(*rows):
    return routing.Bindings([
        routing.Binding("pad:S", "shape.1.faces", "toggle"),
        routing.Binding("pad:LB", "shape.1.form", "step", -1.0),
        routing.Binding("pad:RB", "shape.1.form", "step", 1.0),
        routing.Binding("pad:VIEW", "tempo.tap", "fire"),
        routing.Binding("pad:LSTICK", "shape.1.points", "toggle"),
        routing.Binding("pad:LP", "shape.1.lines", "toggle"),
        routing.Binding("pad:MENU", "shape.1.lines", "toggle"),
        *rows,
    ])


def _api(reg, table=None, pad=None, devices=None):
    """A surface over one deck holding `pad`, and the panel's session."""
    router = routing.Router(reg, table) if table is not None else None
    api = Surface(deck=NS(reg=reg, router=router, pad=pad, devices=devices))
    return api, api.hello("panel", role=PANEL)


def test_each_control_is_lit_by_the_first_enabled_row_it_has():
    table = Bindings(padmap())
    got = gamepads.rows(table)
    assert set(got) == {b.source for b in padmap()}
    assert all(got[s].source == s and layout.control(s) is not None for s in got)
    # touch and motion rows light the touchpad and the tilt
    said = NS(of=lambda *s: [Binding("touch:x", "zoomblur.1.cx", "position"),
                             Binding("motion:roll", "shape.1.phase.XY", "push", 0.25)])
    assert set(gamepads.rows(said)) == {"pad:TOUCH", "motion:roll"}
    row = next(b for b in table.bindings if b.source == "pad:S")
    row.enabled = False
    assert "pad:S" not in gamepads.rows(table)
    # a model's own layout stands in for the table's rows, by the control and by the address
    table = _table()
    said = gamepads.source_rows(table, JOYCON)
    assert said["pad:RP"].target == "shape.1.form" and said["pad:SHARE"].target == "totem.on"
    assert said["pad:VIEW"].target == "totem.reset"
    assert said["pad:LB"].target == params.CHASE_PARAM
    edge = gamepads.source_rows(table, EDGE)
    assert edge["pad:MENU"].target == "preset.save_new"
    assert edge["pad:VIEW"].target == "record.on" and edge["pad:LB"].target == "shape.1.form"
    assert gamepads.source_rows(table, None)["pad:VIEW"].target == "tempo.tap"
    assert gamepads.rows(table, JOYCON)["pad:LSTICK"].target == "shape.1.reset"
    # a pair's row is on both its poles
    pair = Binding("pair:hat.N/hat.S", "shape.1.bright", "step", 1.0)
    got = gamepads.rows(Bindings([pair]))
    assert got["hat:N"] is pair and got["hat:S"] is pair


def test_a_stick_read_as_a_dial_is_the_primarys_alone():
    other = Bindings([Binding("axis@p2:L.N", "instances.1.amplitude", "push", 1.0)])
    assert gamepads.dialed(other) == set()
    other.add(Binding("axis:R.N", "shape.1.bright", "push", 1.0))
    assert gamepads.dialed(other) == {"R"}


def test_the_read_says_each_row_as_data_and_scans_no_row_until_the_table_moves():
    reg, _, _ = totem_rig()
    table = _table(Binding("pair:hat.N/hat.S", "shape.1.bright", "step", 1.0))
    api, me = _api(reg, table)
    got = api.pad(me)
    assert got["pad"] is None and got["model"] is None and got["table"]
    row = got["rows"]["pad:LB"]
    assert row == {"row": row["row"], "source": "pad:LB", "bare": "pad:LB", "scheme": "pad", "target": "shape.1.form",
                   "op": "step", "value": -1.0, "words": "", "describe": row["describe"],
                   "own": False, "node": False, "poles": None}
    assert row["describe"] == next(b for b in table.bindings if b.source == "pad:LB").describe()
    assert got["rows"]["hat:N"] is got["rows"]["hat:S"]
    assert got["rows"]["hat:N"]["row"] == got["rows"]["hat:S"]["row"] != row["row"]   # one row, one number
    assert got["rows"]["hat:N"]["poles"] == ["hat:N", "hat:S"]
    assert got["lanes"]["pair:hat.N/hat.S"] is got["rows"]["hat:N"]
    assert got["filled"] == 0 and got["away"] is False
    seen = []
    real_of = table.of
    table.of = lambda *s: (seen.append(s), real_of(*s))[1]
    again = api.pad(me)
    assert not seen and again["rows"] is got["rows"]             # nothing moved: no scan
    assert again["made"] == got["made"]
    b = table.add(Binding("pad:RFN", "shape.1.scale", "push", 0.5))
    moved = api.pad(me)
    assert moved["rows"]["pad:RFN"]["target"] == "shape.1.scale" and moved["made"] != got["made"]
    table.enable(b, False)
    assert "pad:RFN" not in api.pad(me)["rows"]
    table.enable(b, True)
    table.move_route(b, source="pad:LFN")
    got = api.pad(me)
    assert "pad:RFN" not in got["rows"] and got["lanes"]["pad:LFN"]["target"] == "shape.1.scale"
    assert seen
    # a pad asleep is drawn, and its rows read, as the model its entry names
    api, me = _api(reg, table, pad=NS(on=False, controller="joycon-l"))
    got = api.pad(me)
    assert got["model"] == "joycon-l" and got["pad"]["on"] is False
    assert got["rows"]["pad:LB"]["target"] == params.CHASE_PARAM and got["rows"]["pad:LB"]["own"]


def test_the_pad_reads_as_data_and_a_performer_may_not_read_it():
    reg, _, _ = totem_rig()
    pad = ScriptedPad()
    pad.frame(hat=lanes.HAT_UP)
    api, me = _api(reg, _table(), pad=pad)
    got = api.pad(me)["pad"]
    assert got["on"] and got["hats"] == ["N"] and got["hat"] == lanes.HAT_UP
    assert len(got["lanes"]) == len(gamepad.LANES)
    assert got["touch"] is None and got["effects"] is None and got["stick_norm"] is None
    assert isinstance(api.pad(api.hello("desk")), Refusal)


def test_a_joycons_stick_is_quiet_and_its_triggers_have_no_job_while_the_totem_is_off():
    reg, _, _ = totem_rig()
    table = _table(Binding("axis:0", "shape.1.position.x", "push"))
    pad = MotionPad()
    pad.model = JOYCON
    pad.buttons_named = {**gamepad.BUTTONS, "LP": models.LP, "RP": models.RP}
    pad.axis = lambda i: 1.0 if i == gamepad.AX_LX else 0.0
    pad.lanes = lambda: [1.0, 0.5, 0.5, 0.5, 0.0, 0.0]
    dev = PadDevice("joy", {}, Context(reg=reg), io=pad)
    dev._dt = DT
    api, me = _api(reg, table, pad=pad, devices=[dev])
    pad.frame()
    dev.act(api.deck.router)
    got = api.pad(me)
    assert got["role"] == "joy" and got["here"]
    quiet = {gamepad.LANES[i] for i in got["quiet"]}
    assert {"LX", "L.NE"} <= quiet and "RX" not in quiet
    assert got["no_job"] == ["axis:LT", "axis:RT"]
    # an Xbox face keeps every built-in job and hears every route
    api, me = _api(reg, table, pad=ScriptedPad())
    assert api.pad(me)["quiet"] == [] and api.pad(me)["no_job"] == []


def test_the_totem_and_the_poi_are_said_from_their_state():
    reg, _, _ = totem_rig()
    got = gamepads.totem_state(reg)
    assert got == {"on": False, "readout": "", "reading": False, "note": "",
                   "target": reg.get("totem.target") is not None}
    reg["totem.on"].set(True)
    got = gamepads.totem_state(reg)
    assert got["on"] and got["readout"] and not got["reading"]
    assert gamepads.totem_state(params.Registry()) is None
    assert gamepads.poi_state(params.Registry()) is None


def test_a_row_on_a_choice_that_holds_nothing_is_said_empty():
    slots = NS(get=lambda pid: NS(kind=params.Kind.ENUM, has=lambda k: k == 0)
               if pid == "preset.select" else None)
    rows = [{"source": "pad:S", "target": "preset.select", "op": "set", "value": 0.0},
            {"source": "pad:E", "target": "preset.select", "op": "set", "value": 3.0},
            {"source": "pad:N", "target": "preset.select", "op": "step", "value": 1.0},
            {"source": "pad:W", "target": "shape.1.form", "op": "set", "value": 3.0}]
    assert gamepads.empty(slots, rows) == ["pad:E"]


def test_a_lane_that_reads_nothing_is_none_and_the_read_is_strict_json():
    import json
    import math

    reg, _, _ = totem_rig()
    pad = ScriptedPad()
    pad.frame()
    pad.touch_lanes = lambda: [math.nan] * 9
    api, me = _api(reg, _table(), pad=pad)
    got = api.pad(me)
    assert got["pad"]["touch"] == [None] * 9
    json.dumps(got, allow_nan=False)


def test_panels_on_two_decks_each_keep_their_rows():
    reg, _, _ = totem_rig()
    one, two = _table(), _table(Binding("pad:RFN", "shape.1.scale", "push", 0.5))
    api = Surface(deck=NS(reg=reg, router=routing.Router(reg, one), pad=None, devices=None))
    me = api.hello("panel", role=PANEL)
    other = Surface(deck=NS(reg=reg, router=routing.Router(reg, two), pad=None, devices=None))
    other.__dict__["pad_rows"] = api.__dict__.setdefault("pad_rows", {})   # one cache, two decks
    them = other.hello("panel", role=PANEL)
    a, b = api.pad(me)["rows"], deliver(other, them)["rows"]
    assert "pad:RFN" in b and "pad:RFN" not in a
    assert api.pad(me)["rows"] is a and deliver(other, them)["rows"] is b


def test_rows_cached_by_older_code_are_made_again_not_handed_on():
    """The rows cache lives on the surface and outlives a hot reload of
    this module; an entry an older shape left there is made again."""
    reg, _, _ = totem_rig()
    api, me = _api(reg, _table(Binding("pad:RFN", "shape.1.scale", "push", 0.5)))
    first = api.pad(me)
    cache = api.__dict__["pad_rows"]
    (k, (key, table, out)), = cache.items()
    cache[k] = (key, table, {n: v for n, v in out.items() if n != "made"})
    got = api.pad(me)
    assert got["made"] > first["made"] and "pad:RFN" in got["rows"]


def test_the_dials_read_while_the_pad_is_on_here_and_name_each_sectors_param():
    reg, _, _ = totem_rig()
    pad = ScriptedPad()
    pad.frame()
    pad.axes = [0.6, -0.6, 0.0, 0.0, -1.0, -1.0]
    api, me = _api(reg, _table(), pad=pad)
    got = api.pad(me)
    assert got["dials"] == [float(v) for v in pad.dials()] and got["dial_names"] == {}
    assert got["pad"]["axes"] == pad.axes
    table = _table(Binding("axis:L.NE", "shape.1.bright", "push", 1.0),
                   Binding("axis:L.NE", "shape.1.scale", "push", 1.0))
    api, me = _api(reg, table, pad=pad)
    assert api.pad(me)["dial_names"] == {"axis:L.NE": reg["shape.1.bright"].label}
    pad.lose()
    got = api.pad(me)
    assert got["dials"] is None and got["pad"]["axes"] == []


def test_the_feel_plot_reads_the_pads_own_lanes_and_the_routers_after_the_feel():
    reg, _, _ = totem_rig()
    pad = ScriptedPad()
    pad.frame()
    api, me = _api(reg, _table(), pad=pad)
    router = api.deck.router
    got = api.pad_feel(me)
    assert got["raw"] == [float(v) for v in pad.lanes()]
    assert got["felt"] == router.felt_lanes("axis")
    assert got["names"] == list(router.labels.get("axis") or [])
    pad.lose()
    assert not pad.on and api.pad_feel(me)["raw"] == router.feeds.get("axis")
    api, me = _api(reg, None, pad=pad)
    assert api.pad_feel(me) is None
    assert isinstance(api.pad_feel(api.hello("desk")), Refusal)
