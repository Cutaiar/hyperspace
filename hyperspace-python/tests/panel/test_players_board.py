"""The players board: the screen of player tokens, lanes and the tray, driven by the mouse and
keys through the real panel and the real `MetaController`. The decks stand in: what a pointer's
move does to a row belongs to the players tests; here, that the board moved it."""

import json
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.players_store import players_held
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import deck as deck_mod
from hyperspace import devicelist, devices, ui_client, ui_graph, ui_players, undo
from hyperspace.deck import MetaController
from hyperspace.params import Registry
from hyperspace.players import Duty, Players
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
        r.panel.go_page(PAGE_KEYS.index("players"))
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
        r.panel.go_page(PAGE_KEYS.index("players"))
        r.d = d
        yield r


class Opened:
    """A stand-in's adapter, as a port that opened."""

    on, error, name, last, bindings = True, "", "", "", ()

    def close(self):
        pass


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


def _spying_tick(monkeypatch):
    """What the board took of Esc and what GRAPH was told, each frame Esc was pressed."""
    seen = []
    real = ui_players.tick

    def spying(panel):
        pressed = imgui.is_key_pressed(imgui.Key.escape, False)
        real(panel)
        if pressed:
            seen.append((ui_players.took_escape(), ui_graph.escaped()))
    monkeypatch.setattr(ui_players, "tick", spying)
    return seen


# ---------------------------------------------------------------- a duty

SAID_DUTY = {
    1: None,
    2: "Player 2 off air: p2 now on deck 2; rows on deck 1 go quiet. Stays until moved.",
    3: "Player 3 off air: holds no controller yet. Stays until moved.",
}


@pytest.mark.parametrize("number", [1, 2, 3], ids=["small-holder", "holder-two", "empty-seat"])
@pytest.mark.parametrize("how", ["drag", "click"])
def test_a_token_dragged_or_clicked_across_changes_duty_as_one_said_step(rig, tmp_path, monkeypatch,
                                                                         how, number):
    r, d, meta = rig, rig.d, rig.meta
    st = ui_players._state(r.panel)
    pushed = []
    real = deck_mod.undos.push_meta
    monkeypatch.setattr(deck_mod.undos, "push_meta",
                        lambda words, *a, **k: (pushed.append(words), real(words, *a, **k))[1])

    def move(lane):
        head, to = _head(d, f"players.p{number}"), _corner(d, f"players.lane.{lane}")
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
    assert players_held(tmp_path) is not None, "it stays: remembered"
    said = _said(r)
    assert said, "the line says it"
    assert ui_client.of(r.panel).noted == said, "on the footer too, the moment it happens"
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


@pytest.mark.parametrize("fixture,case", [
    ("rig", _lane_click_with_no_pick), ("rig", _drop_outside_any_lane), ("rig", _drop_in_own_lane),
    ("rig", _stray_click_after_a_move), ("rig", _controller_dragged_to_a_lane)],
    ids=lambda v: v if isinstance(v, str) else v.__name__)
def test_a_drop_or_click_on_nothing_moves_nobody(request, tmp_path, fixture, case):
    r = request.getfixturevalue(fixture)
    duties = {p.number: p.duty for p in r.meta.players}
    moved = case(r)
    assert {p.number: p.duty for p in r.meta.players} == {**duties, **moved}
    assert (players_held(tmp_path) is not None) is bool(moved)


# ---------------------------------------------------------------- a drag that is let go of

def _hidden(r):
    d = r.d
    head, aim = "players.p2", _corner(d, "players.lane.off_air")
    d.run(d.move(_head(d, head)), d.wait(1), d.press(True), d.wait(1))
    d.run(d.move(aim, frames=4), d.wait(1))
    st = ui_players._state(r.panel)
    assert st["drag"] is not None
    r.panel.go_page(PAGE_KEYS.index("seq"))
    d.run(d.press(False), d.wait(3))
    r.panel.go_page(PAGE_KEYS.index("players"))
    d.run(d.wait(3))
    assert st["drag"] is None
    return ""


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


@pytest.mark.parametrize("case", [_hidden, _esc], ids=lambda f: f.__name__)
def test_a_drag_dies_with_its_board_or_esc(rig, tmp_path, case):
    r, d, meta = rig, rig.d, rig.meta
    case(r)
    assert meta.players.get(2).duty == Duty.ON_AIR and players_held(tmp_path) is None
    _drag(d, _head(d, "players.p2"), _corner(d, "players.lane.off_air"))
    assert meta.players.get(2).duty == Duty.OFF_AIR, "the next press drags as ever"


# ---------------------------------------------------------------- the tray

def _a_move_the_file_did_not_keep(r, monkeypatch, tmp_path):
    d, meta = r.d, r.meta
    meta.players.machine = tmp_path / "no-such-folder"
    _drag(d, _head(d, "players.p2"), _corner(d, "players.lane.off_air"))
    assert meta.players.get(2).duty == Duty.OFF_AIR
    said = _said(r)
    assert "not remembered" in said and "Stays until moved" not in said
    assert ui_players._state(r.panel)["said_warn"] and ui_client.of(r.panel).warning == said


def _a_file_that_did_not_follow_the_undo(r, monkeypatch, tmp_path):
    d, meta = r.d, r.meta
    _real_stack(r, monkeypatch)
    _drop(d, _head(d, "players.p2"), lambda: _corner(d, "players.lane.off_air"))
    r.tick()
    meta.players.machine = tmp_path / "no" / "such"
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


# ---------------------------------------------------------------- keys

# ---------------------------------------------------------------- keys

def test_bare_o_is_no_players_key(rig):
    d = rig.d
    st = ui_players._state(rig.panel)
    _click(d, _head(d, "players.p2"))
    d.run(d.key(imgui.Key.o), d.wait(2))
    assert st["sel"] == (ui_players.SEL_PLAYER, 2), "O takes no pick and clears none"
    assert "players.p2" in d.rects


def test_a_drag_picked_before_a_hot_reload_is_dropped(rig):
    d = rig.d
    st = ui_players._state(rig.panel)
    st["drag"] = (".big", ui_players.SEL_CTL, "leap")      # the old tuple, with its board suffix
    st["drag_seen"] = imgui.get_frame_count()
    d.run(d.wait(1))
    assert st["drag"] is None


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
    r.panel.go_page(PAGE_KEYS.index("graph"))      # the selection: the board goes
    d.run(d.park(), d.wait(3))
    assert "players" not in ui_graph._state(r.panel)["pane_drawn"]
    assert st["sel"] is None, "it went with its board"
    seen = _spying_tick(monkeypatch)
    d.run(d.key(imgui.Key.escape), d.wait(1))
    assert seen == [(False, True)], "the board took nothing: GRAPH has it"


def _a_stale_stamp(r, monkeypatch):
    d = r.d
    r.panel.meta = None
    seen = []
    real = ui_players.tick

    def spying(panel):
        ui_players._esc_frame = imgui.get_frame_count()      # the coincidence
        real(panel)
        seen.append(ui_players.took_escape())
    monkeypatch.setattr(ui_players, "tick", spying)
    d.run(d.wait(1))
    assert seen and not any(seen)


@pytest.mark.parametrize("case", [_esc_lets_go_of_the_pick, _esc_with_no_board_is_graphs,
                                  _a_stale_stamp], ids=lambda f: f.__name__)
def test_esc_goes_to_the_pick_then_graph(rig, monkeypatch, case):
    case(rig, monkeypatch)


def test_the_app_hands_the_panel_its_meta_controller(bare, tmp_path, monkeypatch):
    r = bare
    assert r.panel.meta is None, "a panel built has none until it is handed one"
    meta = _with_meta(r, tmp_path, monkeypatch)
    assert r.panel.meta is meta
    r.d.run(r.d.wait(4))
    assert "players.lane.on_air" in r.d.rects
    _drag(r.d, _head(r.d, "players.p2"), _corner(r.d, "players.lane.off_air"))
    assert meta.players.get(2).duty == Duty.OFF_AIR
