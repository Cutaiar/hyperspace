"""The players board: the screen of player tokens, lanes and the tray, driven by the mouse and
keys through the real panel and the real `MetaController`. The decks stand in: what a pointer's
move does to a row belongs to the players tests; here, that the board moved it."""

import json
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import deck as deck_mod
from hyperspace import devicelist, devices, routing, ui_graph, ui_players, undo
from hyperspace.deck import MetaController
from hyperspace.midiports import PortNames
from hyperspace.pads import models
from hyperspace.params import Registry
from hyperspace.players import FILE, Duty, Players
from hyperspace.ui import PAGE_KEYS

WIDE = (1600, 900)
ROLES = ("pad", "p2", "apc40", "leap")


class Fake(devices.Base):
    """A controller of `kind` with a status to read."""

    def __init__(self, role, kind="gamepad", said="connected", ctx=None):
        super().__init__(role, None, ctx)
        self.kind, self.said, self.io = kind, said, object()

    @property
    def status(self):
        return self.said


def _with_meta(r, tmp_path, monkeypatch, roles=ROLES):
    """The real meta controller over stand-in decks, and a list of controllers."""
    monkeypatch.setattr(deck_mod, "meta_stack", lambda first, moves=None: SimpleNamespace())
    monkeypatch.setattr(deck_mod.undos, "install_meta", lambda u: None)
    meta = MetaController(SimpleNamespace(name="one", undo=SimpleNamespace()),
                          SimpleNamespace(name="two", undo=SimpleNamespace()),
                          Players.load(tmp_path))
    ctx = devices.Context(players=meta.players)
    kinds = {"apc40": "midi", "leap": "hands"}
    devs = [Fake(role, kinds.get(role, "gamepad"), ctx=ctx) for role in roles]
    regs = devices.DeviceRegistry(devices=devs, ctx=ctx)
    meta.players.tell(roles, ("pad", "apc40"))
    regs.point(meta.pointer, meta.panel_pointer)
    r.panel.meta, r.panel.devices = meta, regs
    return meta


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        r.meta = _with_meta(r, tmp_path, monkeypatch)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        r.reg["ui.page"].set(PAGE_KEYS.index("players"))
        d.run(d.wait(3))
        r.d = d
        yield r


@pytest.fixture()
def bare(tmp_path, monkeypatch):
    """The panel with no meta controller."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        r.reg["ui.page"].set(PAGE_KEYS.index("players"))
        r.d = d
        yield r


class Opened:
    """A stand-in's adapter, as a port that opened."""

    on, error, name, last, bindings = True, "", "", "", ()

    def close(self):
        pass


@pytest.fixture()
def tray(rig, tmp_path, monkeypatch):
    """The board over a real registry and a real list in a scratch library, with what a
    Mac would see stood in: a MIDI port, and a pad a hub reads."""
    r = rig
    monkeypatch.setattr(devices.MidiDevice, "open", lambda self: setattr(self, "io", Opened()))
    monkeypatch.setattr(devices.PadDevice, "open", lambda self: setattr(self, "io", Opened()))
    monkeypatch.setattr(ui_players, "port_names", lambda: PortNames(r.ports, [], r.why))
    r.ports, r.why = ["Launch Control XL"], ""
    r.root = tmp_path / "Drive"
    r.root.mkdir()
    (tmp_path / "home").mkdir()
    seed = [{"role": "pad", "kind": "gamepad", "enabled": False},
            {"role": "apc40", "kind": "midi", "enabled": False}]
    r.store = devicelist.DeviceList(r.root, tmp_path / "home", seed=seed)
    r.store.sync()
    ctx = devices.Context(players=r.meta.players, notes=[])
    regs = devices.DeviceRegistry(r.store.checked()[0], ctx, store=r.store)
    regs.point(r.meta.pointer, r.meta.panel_pointer)
    r.meta.on_players.append(lambda: regs.apply(regs.entries))
    r.panel.devices = regs
    ui_players._state(r.panel)["loose_at"] = -1e9
    r.d.run(r.d.wait(3))
    return r


def _corner(d, key):
    """A point on the lane its tokens leave free: its heading."""
    x0, y0, x1, _y1 = d.rect(key)
    return (x0 + x1) / 2, y0 + 4


def _head(d, key):
    """A token's own head, its number: its controllers are their own controls."""
    x0, y0, _x1, _y1 = d.rect(key)
    return x0 + 8, y0 + 8


def _drag(d, grip, to):
    """Press on `grip` (an id, or a point) and drop on `to` (a point, or a function
    of the driver, read once the press has scrolled what it needs into view)."""
    d.run(d.move(grip), d.wait(1), d.press(True), d.wait(1))
    d.run(d.move(to() if callable(to) else to, frames=6), d.wait(1), d.press(False), d.wait(1),
          d.park(), d.wait(1))


def _click(d, to):
    d.run(d.move(to), d.wait(1), d.press(True), d.press(False), d.wait(1))


def _said(r):
    return ui_players._state(r.panel)["said"]


def _lands(r, raw):
    """The other Mac changes the list, and the registry sees it."""
    (r.root / devicelist.FILE).write_text(json.dumps({"schema": devicelist.SCHEMA, "devices": raw}))
    r.store.waiting.clear()     # (the seed's hold, long over by then)
    r.store.sync()
    assert r.panel.devices.watch()


def _on_disk(r):
    r.store.sync()
    return {e["role"]: e for e in json.loads((r.root / devicelist.FILE).read_text())["devices"]}


def _real_stack(r, monkeypatch):
    """The board's moves on a real meta stack: the fixture's decks stand in, so the
    stack is over nothing else. `tick` is its frames, and the meta controller's."""
    meta = r.meta
    stack = undo.Undo(Registry(), deck_mod.MetaRows(SimpleNamespace(rows=[])),
                      moves=deck_mod.MetaPlayers(meta), called="on the meta controller")
    meta.undo = stack
    meta.presence = r.panel.devices.presence
    deck = undo.Undo(Registry(), deck_mod.MetaRows(SimpleNamespace(rows=[])), called="on deck 1")
    monkeypatch.setattr(undo, "_meta", stack)
    monkeypatch.setattr(undo, "_installed", deck)
    monkeypatch.setattr(undo, "_focused", deck)
    monkeypatch.setattr(undo, "_where", r.panel.in_meta_section)
    clock = [0.0]

    def tick(n=30):
        for _ in range(n):
            clock[0] += 1 / 60
            stack.tick(clock[0])
            deck.tick(clock[0])
            meta.tick(clock[0], 1 / 60)
        r.d.run(r.d.wait(2))
    r.tick = tick
    return stack


def _over(d, key="players.lane.on_air"):
    d.run(d.move(_corner(d, key)), d.wait(2))


def _drop(d, grip, to):
    """As `_drag`, with the mouse left where it dropped: over the board."""
    d.run(d.move(grip), d.wait(1), d.press(True), d.wait(1))
    d.run(d.move(to(), frames=6), d.wait(1), d.press(False), d.wait(1))


def _spying_window(monkeypatch):
    """What the board took of Esc and what GRAPH was told, each frame Esc was pressed."""
    seen = []
    real = ui_players.window

    def spying(panel):
        pressed = imgui.is_key_pressed(imgui.Key.escape, False)
        real(panel)
        if pressed:
            seen.append((ui_players.took_escape(), ui_graph.escaped()))
    monkeypatch.setattr(ui_players, "window", spying)
    return seen


# ---------------------------------------------------------------- a duty

SAID_DUTY = {
    1: None,
    2: "Player 2 off air: p2 now on deck 2; rows on deck 1 go quiet. Stays until moved.",
    3: "Player 3 off air: holds no controller yet. Stays until moved.",
}


@pytest.mark.parametrize("number", [1, 2, 3], ids=["small-holder", "holder-two", "empty-seat"])
@pytest.mark.parametrize("big", ["", "big."], ids=["small-board", "large-board"])
@pytest.mark.parametrize("how", ["drag", "click"])
def test_a_token_dragged_or_clicked_across_changes_duty_as_one_said_step(rig, tmp_path, monkeypatch,
                                                                         how, big, number):
    r, d, meta = rig, rig.d, rig.meta
    st = ui_players._state(r.panel)
    if big:
        _click(d, "players.open")
        assert st["large"], "the footer chip opens it large"
        d.run(d.wait(2))
        small, large = d.rect("players.p1"), d.rect("players.big.p1")
        assert large[2] - large[0] > (small[2] - small[0]) * 1.5, "large is large"
    pushed = []
    real = deck_mod.undos.push_meta
    monkeypatch.setattr(deck_mod.undos, "push_meta",
                        lambda words, *a, **k: (pushed.append(words), real(words, *a, **k))[1])

    def move(lane):
        head, to = _head(d, f"players.{big}p{number}"), _corner(d, f"players.{big}lane.{lane}")
        if how == "drag":
            _drag(d, head, to)
            return
        before = meta.players.get(number).duty
        _click(d, head)
        assert st["sel"] == (ui_players.SEL_PLAYER, number)
        assert meta.players.get(number).duty == before, "a click on a token alone moves nobody"
        _click(d, to)

    def decks(duty):
        deck = meta.off_air if duty == Duty.OFF_AIR else meta.on_air
        for role in ROLES:
            mine = meta.players.player_of(role).number == number
            assert meta.pointer(role).deck is (deck if mine else meta.on_air), role

    assert meta.players.get(number).duty == Duty.ON_AIR
    move("off_air")
    assert meta.players.get(number).duty == Duty.OFF_AIR
    decks(Duty.OFF_AIR)
    assert (tmp_path / FILE).exists(), "it stays: remembered"
    said = _said(r)
    assert said, "the line says it"
    assert r.lib.status == said, "on the footer too, the moment it happens"
    if SAID_DUTY[number]:
        assert said == SAID_DUTY[number]
    assert pushed == [f"player {number} to off air"], "one step to undo"
    move("on_air")
    assert meta.players.get(number).duty == Duty.ON_AIR
    decks(Duty.ON_AIR)
    assert pushed == [f"player {number} to off air", f"player {number} to on air"]


# ---------------------------------------------------------------- a controller

@pytest.mark.parametrize("how,target,owner,says", [
    ("drag", "head.p2", 2, "leap to player 2, on deck 2."),
    ("click", "head.p4", 4, "leap to player 4, on deck 1."),
    ("click", "ctl.p2", 2, "leap to player 2, on deck 2."),
    ("click", "ctl.pad", 1, None),
], ids=["drag-to-token", "click-then-token", "click-then-its-controller", "same-player-re-picks"])
def test_a_controller_dragged_or_clicked_onto_a_token_registers_it(rig, how, target, owner, says):
    r, d, meta = rig, rig.d, rig.meta
    told = []
    meta.on_players.append(lambda: told.append(1))
    meta.move_player(2, Duty.OFF_AIR)
    d.run(d.wait(2))
    kind, name = target.split(".")

    def where():
        return _head(d, f"players.{name}") if kind == "head" else f"players.ctl.{name}"

    if how == "drag":
        _drag(d, "players.ctl.leap", where)
    else:
        _click(d, "players.ctl.leap")
        assert ui_players._state(r.panel)["sel"] == (ui_players.SEL_CTL, "leap")
        assert meta.players.player_of("leap").number == 1
        _click(d, where())
    assert meta.players.player_of("leap").number == owner
    if says is None:
        assert ui_players._state(r.panel)["sel"] == (ui_players.SEL_CTL, name), "only picked again"
        assert told == [] and "leap" in meta.players.controllers_of(1)
        return
    assert told == [1]
    deck = meta.off_air if meta.players.get(owner).duty == Duty.OFF_AIR else meta.on_air
    assert meta.pointer("leap").deck is deck, "it goes to its new player's deck"
    assert "leap" in meta.players.controllers_of(owner)
    assert "leap" not in meta.players.controllers_of(1)
    assert _said(r) == says
    assert ui_players._state(r.panel)["sel"] is None


# ---------------------------------------------------------------- nothing moves

def _lane_click_with_no_pick(r):
    _click(r.d, _corner(r.d, "players.lane.off_air"))
    assert "first" in _said(r)
    return {}


def _drop_outside_any_lane(r):
    x0, y0, _x1, _y1 = r.d.rect("players.lane.on_air")
    _drag(r.d, _head(r.d, "players.p2"), (x0 - 200, y0 + 10))
    assert ui_players._state(r.panel)["drag"] is None
    return {}


def _drop_in_own_lane(r):
    _drag(r.d, _head(r.d, "players.p2"), _corner(r.d, "players.lane.on_air"))
    assert not _said(r)
    return {}


def _stray_click_after_a_move(r):
    d = r.d
    _click(d, _head(d, "players.p2"))
    _click(d, _corner(d, "players.lane.off_air"))
    assert r.meta.players.get(2).duty == Duty.OFF_AIR
    _click(d, _corner(d, "players.lane.on_air"))
    return {2: Duty.OFF_AIR}


def _controller_dragged_to_a_lane(r):
    _drag(r.d, "players.ctl.leap", _corner(r.d, "players.lane.off_air"))
    return {}


def _tray_item_dropped_on_nothing(r):
    _drag(r.d, "players.tray.0", (1, 1))
    assert set(_on_disk(r)) == {"pad", "apc40"} and not _said(r)
    return {}


@pytest.mark.parametrize("fixture,case", [
    ("rig", _lane_click_with_no_pick), ("rig", _drop_outside_any_lane), ("rig", _drop_in_own_lane),
    ("rig", _stray_click_after_a_move), ("rig", _controller_dragged_to_a_lane),
    ("tray", _tray_item_dropped_on_nothing)],
    ids=lambda v: v if isinstance(v, str) else v.__name__)
def test_a_drop_or_click_on_nothing_moves_nobody(request, tmp_path, fixture, case):
    r = request.getfixturevalue(fixture)
    duties = {p.number: p.duty for p in r.meta.players}
    moved = case(r)
    assert {p.number: p.duty for p in r.meta.players} == {**duties, **moved}
    assert (tmp_path / FILE).exists() is bool(moved)


# ---------------------------------------------------------------- a drag that is let go of

def _hidden(r):
    d = r.d
    head, aim = "players.p2", _corner(d, "players.lane.off_air")
    d.run(d.move(_head(d, head)), d.wait(1), d.press(True), d.wait(1))
    d.run(d.move(aim, frames=4), d.wait(1))
    st = ui_players._state(r.panel)
    assert st["drag"] is not None
    r.reg["ui.page"].set(PAGE_KEYS.index("view"))
    d.run(d.press(False), d.wait(3))
    r.reg["ui.page"].set(PAGE_KEYS.index("players"))
    d.run(d.wait(3))
    assert st["drag"] is None
    return ""


def _large_closed(r):
    d = r.d
    st = ui_players._state(r.panel)
    st["large"] = True
    d.run(d.wait(2))
    d.run(d.move(_head(d, "players.big.p2")), d.wait(1), d.press(True), d.wait(1))
    d.run(d.move(_corner(d, "players.big.lane.off_air"), frames=4), d.wait(1))
    assert st["drag"] is not None and st["drag"][0] == ".big"
    st["large"] = False
    d.run(d.wait(3))
    assert st["drag"] is None
    d.run(d.press(False), d.wait(2))
    st["large"] = True
    d.run(d.wait(3))
    return "big."


def _esc(r):
    d = r.d
    st = ui_players._state(r.panel)
    d.run(d.move(_head(d, "players.p2")), d.wait(1), d.press(True), d.wait(1))
    aim = _corner(d, "players.lane.off_air")
    d.run(d.move(aim, frames=4), d.wait(1))
    assert st["drag"] is not None
    d.run(d.key(imgui.Key.escape), d.wait(2))
    assert st["drag"] is None, "and it is not picked straight back up"
    d.run(d.press(False), d.wait(2))
    assert st["sel"] is None, "the release is no click either"
    return ""


@pytest.mark.parametrize("case", [_hidden, _large_closed, _esc], ids=lambda f: f.__name__)
def test_a_drag_dies_with_its_board_or_esc(rig, tmp_path, case):
    r, d, meta = rig, rig.d, rig.meta
    big = case(r)
    assert meta.players.get(2).duty == Duty.ON_AIR and not (tmp_path / FILE).exists()
    _drag(d, _head(d, f"players.{big}p2"), _corner(d, f"players.{big}lane.off_air"))
    assert meta.players.get(2).duty == Duty.OFF_AIR, "the next press drags as ever"


# ---------------------------------------------------------------- the tray

def _a_pad_no_entry_reads(r):
    claims = SimpleNamespace(taken={}, hub=SimpleNamespace(
        readers={"a": SimpleNamespace(name="DualSense", model=models.MODELS["dualsense"]),
                 "b": SimpleNamespace(name="Joy-Con (L)", model=models.MODELS["joycon-l"])},
        held={"b": object()}))
    r.panel.devices.ctx.pads = claims
    loose = ui_players.loose(r.panel)
    assert [(h.role, h.glyph) for h in loose] == [("DualSense", "sony")]
    st = ui_players._state(r.panel)
    assert ui_players._tray(r.panel, st, now=1e9) == loose
    r.d.run(r.d.wait(2))
    assert "players.tray.0" in r.d.rects


def _a_pad_an_entry_is_off_for_or_waits_for(r):
    edge = models.MODELS["edge"]
    ctx = r.panel.devices.ctx
    r.panel.devices.devices.append(devices.OffDevice("spare", "gamepad", {"controller": "edge"}, ctx))
    ctx.pads = SimpleNamespace(taken={}, hub=SimpleNamespace(
        readers={"a": SimpleNamespace(name="DualSense Edge", model=edge, vid=None, pid=None),
                 "b": SimpleNamespace(name="DualSense Edge", model=edge, vid=None, pid=None)},
        held={}))
    assert [h.role for h in ui_players.loose(r.panel)] == ["DualSense Edge"], "one is spoken for"


def _a_midi_port_nobody_lists(r):
    assert [h.role for h in ui_players.loose(r.panel)] == ["Launch Control XL"]
    r.d.run(r.d.wait(5))
    assert "players.tray.0" in r.d.rects
    assert set(_on_disk(r)) == {"pad", "apc40"}, "plugged in, and nothing is written"
    assert r.panel.devices.get("launch-control-xl") is None


def _a_port_an_entry_names_or_our_own(r):
    r.ports = ["Akai APC40", "Hyperspace Hands", "My Box", "Launch Control XL"]
    _lands(r, [*r.store.raw, {"role": "box", "kind": "midi", "profile": "generic", "port": "my box",
                              "enabled": False}])
    assert [h.role for h in ui_players.loose(r.panel)] == ["Launch Control XL"]


def _two_pads_of_one_model(r):
    joy = models.MODELS["joycon-l"]
    one = ui_players.Held(joy.name, "joycon-l", joy.name, "on", devicelist.pad_entry(joy))
    st = ui_players._state(r.panel)
    st["loose"] = [one, one]
    ui_players.adopt(r.panel, one, 2)
    assert st["loose"] == [one]
    ui_players.adopt(r.panel, one, 3)
    assert [k for k in _on_disk(r) if k.startswith("joycon")] == ["joycon-l", "joycon-l-2"]


def _a_desk_like_another(r):
    r.ports = ["Akai APC40", "APC40 mkII"]
    got = ui_players.loose(r.panel)
    assert [h.role for h in got] == ["APC40 mkII"], "the entry reads the first; the second is free"
    assert got[0].entry["port"] == "APC40 mkII"
    ui_players.adopt(r.panel, got[0], 2)
    assert _on_disk(r)["apc40-2"]["port"] == "APC40 mkII"
    assert not ui_players.loose(r.panel)


@pytest.mark.parametrize("fixture,case", [
    ("rig", _a_pad_no_entry_reads), ("rig", _a_pad_an_entry_is_off_for_or_waits_for),
    ("tray", _a_midi_port_nobody_lists), ("tray", _a_port_an_entry_names_or_our_own),
    ("tray", _two_pads_of_one_model), ("tray", _a_desk_like_another)],
    ids=lambda v: v if isinstance(v, str) else v.__name__)
def test_the_tray_lists_only_what_no_entry_reads(request, fixture, case):
    case(request.getfixturevalue(fixture))


# ---------------------------------------------------------------- adopting

def _dragged_from_the_tray(r):
    d, meta = r.d, r.meta
    meta.move_player(2, Duty.OFF_AIR)
    d.run(d.wait(2))
    _drag(d, "players.tray.0", lambda: _head(d, "players.p2"))
    role = "launch-control-xl"
    assert _on_disk(r)[role] == {"role": role, "kind": "midi", "profile": "generic",
                                 "port": "Launch Control XL"}
    assert list(_on_disk(r)) == ["pad", "apc40", role], "at the end: nothing else moves"
    assert meta.players.player_of(role).number == 2
    assert meta.pointer(role).deck is meta.off_air
    assert r.panel.devices.get(role).status == "connected"
    assert _said(r) == ("Launch Control XL adopted as launch-control-xl: player 2 holds it here, "
                        "on deck 2. It goes on the list both Macs share.")
    assert json.loads(r.meta.players.path.read_text())["controllers"] == {role: 2}, \
        "who holds it is this Mac's"
    assert "controllers" not in json.loads((r.root / devicelist.FILE).read_text())
    ui_players._state(r.panel)["loose_at"] = -1e9
    d.run(d.wait(2))
    assert not ui_players._state(r.panel)["loose"], "and it has left the tray"


def _clicked_then_a_token(r):
    d, meta = r.d, r.meta
    _click(d, "players.tray.0")
    assert ui_players._state(r.panel)["sel"][0] == ui_players.SEL_TRAY
    _click(d, _head(d, "players.p3"))
    assert meta.players.player_of("launch-control-xl").number == 3
    assert ui_players._state(r.panel)["sel"] is None


def _a_pad_by_its_model(r):
    d, meta = r.d, r.meta
    r.ports = []
    r.panel.devices.ctx.pads = SimpleNamespace(taken={}, hub=SimpleNamespace(
        readers={"a": SimpleNamespace(name="Joy-Con (L)", model=models.MODELS["joycon-l"])}, held={}))
    # (the list's own pad entry, off, would take this one: one that takes only an Edge)
    _lands(r, [{"role": "pad", "kind": "gamepad", "controller": "edge", "enabled": False},
               {"role": "apc40", "kind": "midi", "enabled": False}])
    ui_players._state(r.panel)["loose_at"] = -1e9
    d.run(d.wait(3))
    _drag(d, "players.tray.0", lambda: _head(d, "players.p2"))
    assert _on_disk(r)["joycon-l"]["controller"] == "joycon-l"
    assert r.panel.devices.get("joycon-l").qualifier == "p2", "player 2's first pad: @p2's rows"
    assert meta.players.player_of("joycon-l").number == 2


def _an_apc40_as_apc40(r):
    d = r.d
    r.ports = ["Akai APC40"]
    _lands(r, [e for e in r.store.raw if e["kind"] != "midi"])
    ui_players._state(r.panel)["loose_at"] = -1e9
    d.run(d.wait(3))
    assert [(h.glyph, h.entry["role"]) for h in ui_players._state(r.panel)["loose"]] == \
        [("apc40", "apc40")]
    _drag(d, "players.tray.0", lambda: _head(d, "players.p1"))
    assert _on_disk(r)["apc40"]["profile"] == "apc40"
    assert r.panel.devices.midi_roles() == ("apc40",)


def _the_same_cell_clicked_again(r):
    d = r.d
    r.ports = []
    joy = models.MODELS["joycon-l"]
    held = ui_players.Held(joy.name, "joycon-l", joy.name, "on", devicelist.pad_entry(joy))
    st = ui_players._state(r.panel)
    st["loose"], st["loose_at"] = [held], 1e12
    d.run(d.wait(2))
    _click(d, "players.tray.0")
    _click(d, _head(d, "players.p2"))
    assert held not in st["loose"], "not drawn again, this second or any other"
    d.run(d.wait(1))
    assert "players.tray.0" not in {k for k in d.rects if st["loose"]}
    assert [role for role in _on_disk(r) if role.startswith("joycon")] == ["joycon-l"]


def _its_own_undo_step(r):
    d = r.d
    calls = []
    real = deck_mod.undos.push_meta
    deck_mod.undos.push_meta = lambda words: (calls.append(words), real(words))
    try:
        _drag(d, "players.tray.0", lambda: _head(d, "players.p2"))
    finally:
        deck_mod.undos.push_meta = real
    assert calls == ["launch-control-xl to player 2"], "a step of its own, like any move"
    assert "⌘Z" not in _said(r), "it stays on the shared list, so ⌘Z isn't promised"


@pytest.mark.parametrize("case", [
    _dragged_from_the_tray, _clicked_then_a_token, _a_pad_by_its_model, _an_apc40_as_apc40,
    _the_same_cell_clicked_again, _its_own_undo_step], ids=lambda f: f.__name__)
def test_adopting_from_the_tray_writes_one_entry_and_one_undo_step(tray, case):
    case(tray)


# ---------------------------------------------------------------- what fails

def _midi_look_fails(r, monkeypatch):
    r.panel.devices.ctx.pads = SimpleNamespace(taken={}, hub=SimpleNamespace(
        readers={"a": SimpleNamespace(name="Joy-Con (L)", model=models.MODELS["joycon-l"])}, held={}))
    _lands(r, [{"role": "apc40", "kind": "midi", "enabled": False}])

    def boom():
        raise RuntimeError("no backend")
    monkeypatch.setattr(ui_players, "port_names", boom)
    st = ui_players._state(r.panel)
    assert [h.name for h in ui_players.loose(r.panel, st)] == ["Joy-Con (L)"]
    assert "no backend" in st["midi_why"]
    st["loose_at"] = -1e9
    r.d.run(r.d.wait(3))            # a frame of the board draws through it


def _midi_off(r, monkeypatch):
    r.store.no_midi_look = True
    monkeypatch.setattr(ui_players, "port_names", lambda: pytest.fail("looked"))
    assert not ui_players.loose(r.panel)


def _no_midi_is_said(r, monkeypatch):
    r.ports, r.why = [], "CoreMIDI refused a client (-10833)"
    ui_players._state(r.panel)["loose_at"] = -1e9
    r.d.run(r.d.wait(3))
    assert ui_players._state(r.panel)["midi_why"] == r.why


def _the_library_is_not_there(r, monkeypatch):
    d, meta = r.d, r.meta
    (r.root / devicelist.FILE).unlink()
    r.root.rmdir()
    r.store.sync()
    d.run(d.wait(2))
    assert "isn't there" in r.store.said
    _drag(d, "players.tray.0", lambda: _head(d, "players.p2"))
    assert meta.players.player_of("launch-control-xl").number == 2
    assert r.panel.devices.get("launch-control-xl").status == "connected"
    said = _said(r)
    assert said.endswith(r.store.said) and "isn't there" in said
    assert ui_players._state(r.panel)["said_warn"]
    assert not r.root.exists()


def _a_bad_entry(r, monkeypatch):
    monkeypatch.setattr(devicelist, "midi_entry", lambda *a, **k: 1 / 0)
    r.ports = ["Somebody's Box"]
    assert ui_players.loose(r.panel) == []


@pytest.mark.parametrize("case", [_midi_look_fails, _midi_off, _no_midi_is_said,
                                  _the_library_is_not_there, _a_bad_entry], ids=lambda f: f.__name__)
def test_the_board_survives_midi_library_and_entry_failures(tray, monkeypatch, case):
    case(tray, monkeypatch)


def _a_move_the_file_did_not_keep(r, monkeypatch, tmp_path):
    d, meta = r.d, r.meta
    meta.players.path = tmp_path / "no-such-folder" / FILE
    _drag(d, _head(d, "players.p2"), _corner(d, "players.lane.off_air"))
    assert meta.players.get(2).duty == Duty.OFF_AIR
    said = _said(r)
    assert "not remembered" in said and "Stays until moved" not in said
    assert ui_players._state(r.panel)["said_warn"] and r.lib.warning == said


def _a_file_that_did_not_follow_the_undo(r, monkeypatch, tmp_path):
    d, meta = r.d, r.meta
    _real_stack(r, monkeypatch)
    _drop(d, _head(d, "players.p2"), lambda: _corner(d, "players.lane.off_air"))
    r.tick()
    meta.players.path = tmp_path / "no" / "such" / FILE
    _over(d)
    undo.undo()
    r.tick()
    assert "not remembered after this run" in _said(r)
    assert ui_players._state(r.panel)["said_warn"]


def _a_controller_unplugged_since(r, monkeypatch, tmp_path):
    d, meta = r.d, r.meta
    stack = _real_stack(r, monkeypatch)
    _drop(d, "players.ctl.leap", lambda: _head(d, "players.p2"))
    r.tick()
    r.panel.devices.get("leap").said = "lost"
    _over(d)
    undo.undo()
    r.tick()
    assert meta.players.player_of("leap").number == 2 and len(stack.stack) == 1
    assert _said(r) == ("not undone: leap unplugged since that move. Plug it back in and "
                        "try again")
    assert ui_players._state(r.panel)["said_warn"], "a refusal looks like one"
    r.panel.devices.get("leap").said = "connected"
    undo.undo()
    assert meta.players.player_of("leap").number == 1


@pytest.mark.parametrize("case", [_a_move_the_file_did_not_keep, _a_file_that_did_not_follow_the_undo,
                                  _a_controller_unplugged_since], ids=lambda f: f.__name__)
def test_a_write_that_failed_or_a_controller_unplugged_is_said(rig, monkeypatch, tmp_path, case):
    case(rig, monkeypatch, tmp_path)


def test_a_board_with_no_list_is_read_only(rig):
    r, d, meta = rig, rig.d, rig.meta
    r.panel.devices.ctx.pads = SimpleNamespace(taken={}, hub=SimpleNamespace(
        readers={"a": SimpleNamespace(name="DualSense", model=models.MODELS["dualsense"])}, held={}))
    ui_players._state(r.panel)["loose_at"] = -1e9
    d.run(d.wait(3))
    before = {n: meta.players.controllers_of(n) for n in (1, 2, 3, 4)}
    _drag(d, "players.tray.0", lambda: _head(d, "players.p2"))
    assert {n: meta.players.controllers_of(n) for n in (1, 2, 3, 4)} == before


def test_the_chip_turns_a_controller_on_or_off_on_this_mac_alone(tray):
    r, d = tray, tray.d
    before = (r.root / devicelist.FILE).read_text()
    assert r.panel.devices.get("pad").status.startswith("off")
    _click(d, "players.ctl.pad")
    d.run(d.wait(2))
    _click(d, "players.here")
    assert r.store.is_on("pad") and "on, on this Mac only" in _said(r)
    assert not r.panel.devices.get("pad").status.startswith("off")
    r.store.sync()
    assert (r.root / devicelist.FILE).read_text() == before
    assert json.loads((r.store.base / devicelist.HERE).read_text())["on"] == {"pad": True}


# ---------------------------------------------------------------- keys

def _key_opens_and_esc_closes(r):
    d = r.d
    st = ui_players._state(r.panel)
    d.run(d.key(imgui.Key.o))
    assert st["large"]
    d.run(d.key(imgui.Key.o))
    assert not st["large"]
    d.run(d.key(imgui.Key.o))
    assert st["large"]
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert not st["large"]
    d.run(d.key(imgui.Key.o, d.ctrl))
    assert not st["large"], "a modified O is not O"


def _a_row_on_the_key(r):
    d = r.d
    st = ui_players._state(r.panel)
    table = r.panel.router.table
    table.set_routes([*table.routes(),
                      routing.Binding(f"key:{ui_players.KEY}", "view.bright", "push", 1.0)])
    d.run(d.key(imgui.Key.o))
    assert not st["large"]


def _the_panel_folded(r):
    d = r.d
    r.panel.open = False
    d.run(d.wait(1), d.key(imgui.Key.o), d.wait(2))
    assert "players.big.p1" in d.rects


def _no_meta_controller(r):
    d = r.d
    d.run(d.wait(4), d.key(imgui.Key.o))
    assert "players.open" not in d.rects and "players.lane.on_air" not in d.rects


@pytest.mark.parametrize("fixture,case", [
    ("rig", _key_opens_and_esc_closes), ("rig", _a_row_on_the_key), ("rig", _the_panel_folded),
    ("bare", _no_meta_controller)], ids=lambda v: v if isinstance(v, str) else v.__name__)
def test_the_o_key_opens_the_board_only_bare(request, fixture, case):
    case(request.getfixturevalue(fixture))


def _esc_in_a_text_field(r, monkeypatch):
    d = r.d
    st = ui_players._state(r.panel)
    r.reg["ui.page"].set(PAGE_KEYS.index("view"))
    d.run(d.wait(3))
    st["large"] = True
    d.run(d.wait(2))
    io = imgui.get_io()
    d.run(d.move("view.instances"), d.wait(1))
    io.add_key_event(d.ctrl, True)
    d.run(d.press(True), d.press(False))
    io.add_key_event(d.ctrl, False)
    d.run(d.wait(2))
    assert io.want_text_input, "the field is open"
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert st["large"], "only the field closed"
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert not st["large"], "the next one is the board's"


def _esc_closes_the_board_not_graph(r, monkeypatch):
    d = r.d
    st = ui_players._state(r.panel)
    st["large"] = True
    d.run(d.wait(2))
    seen = _spying_window(monkeypatch)
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert not st["large"] and seen == [(True, False)]
    assert ui_players.took_escape() is False, "only for the frame it was taken"


def _esc_lets_go_of_the_pick(r, monkeypatch):
    d = r.d
    st = ui_players._state(r.panel)
    _click(d, _head(d, "players.p2"))
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert st["sel"] is None


def _esc_with_no_board_is_graphs(r, monkeypatch):
    d = r.d
    st = ui_players._state(r.panel)
    _click(d, _head(d, "players.p2"))
    assert st["sel"] == (ui_players.SEL_PLAYER, 2)
    r.reg["ui.page"].set(PAGE_KEYS.index("graph"))      # the selection: the board goes
    d.run(d.park(), d.wait(3))
    assert "players" not in ui_graph._state(r.panel)["pane_drawn"]
    assert st["sel"] is None, "it went with its board"
    seen = _spying_window(monkeypatch)
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert seen == [(False, True)], "the board took nothing: GRAPH has it"


def _a_stale_stamp(r, monkeypatch):
    d = r.d
    r.panel.meta = None
    seen = []
    real = ui_players.window

    def spying(panel):
        ui_players._esc_frame = imgui.get_frame_count()      # the coincidence
        real(panel)
        seen.append(ui_players.took_escape())
    monkeypatch.setattr(ui_players, "window", spying)
    d.run(d.wait(1))
    assert seen and not any(seen)


@pytest.mark.parametrize("case", [_esc_in_a_text_field, _esc_closes_the_board_not_graph,
                                  _esc_lets_go_of_the_pick, _esc_with_no_board_is_graphs,
                                  _a_stale_stamp], ids=lambda f: f.__name__)
def test_esc_goes_to_the_text_field_then_the_board_then_graph(rig, monkeypatch, case):
    case(rig, monkeypatch)


def test_the_app_hands_the_panel_its_meta_controller(bare, tmp_path, monkeypatch):
    r = bare
    assert r.panel.meta is None, "a panel built has none until it is handed one"
    meta = _with_meta(r, tmp_path, monkeypatch)
    assert r.panel.meta is meta
    r.d.run(r.d.wait(4))
    assert "players.lane.on_air" in r.d.rects and "players.open" in r.d.rects
    _drag(r.d, _head(r.d, "players.p2"), _corner(r.d, "players.lane.off_air"))
    assert meta.players.get(2).duty == Duty.OFF_AIR
