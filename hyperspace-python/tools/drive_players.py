"""tools/app_driver.py script: the player screen with a full set of controllers
(stood in: the driver's home detects none), by mouse — at 320 and 240 px in the pane,
a token dragged across, then a controller dragged between tokens,
each taken back by ⌘Z over the board, and redone by ⇧⌘Z; a controller unplugged since
is refused in words. Each step's words go to stderr; a step that does not do what it
should stops the run.

    uv run python tools/app_driver.py tools/drive_players.py --out <scratch>/run --every 10

The players' store (``meta.players``) is cut off first, so nothing is written.
"""

import sys
from types import SimpleNamespace as NS

from hyperspace import ui_graph
from hyperspace.pads import models
from hyperspace.ui import PAGE_KEYS


def dev(kind, status="connected", model=None):
    return NS(kind=kind, status=status, model=models.MODELS.get(model), entry={})


FAKES = {"edge": dev("gamepad", model="edge"), "apc40": dev("midi"),
         "leap": dev("hands", "lost"), "xbox": dev("gamepad", model="xbox"),
         "joyl": dev("gamepad", model="joycon-l"), "joyr": dev("gamepad", "lost", model="joycon-r"),
         "osc": dev("osc")}


# ---- the engine's side ----

def stand_in(e):
    """The controllers stood in as detected, three of them held by players 2 and 3,
    player 3 off air, and the players' store cut off so nothing is written."""
    meta, devs = e.host.meta, e.host.devices
    real = devs.get
    devs.get = lambda role: FAKES.get(role) or real(role)
    meta.players.tell(list(FAKES), ("edge", "apc40"))
    meta.players.tell = lambda *a, **k: None
    meta.players.machine = None
    for role, n in (("xbox", 2), ("joyl", 3), ("joyr", 3)):
        meta.players.held[role] = n
    meta.move_player(3, "off_air")


def status(e):
    return e.host.meta.undo.status


def duty(e, number):
    return e.host.meta.players.get(number).duty.value


def player_of(e, role):
    return e.host.meta.players.player_of(role).number


def unplug(e, role, status_word):
    FAKES[role].status = status_word


def tune(e):
    """A setting of another section, which the board's ⌘Z is not to take; its value."""
    tuned = e.host.reg["hands.smooth"]
    tuned.step(3)
    for _ in range(40):
        yield
    return tuned.base


def tuned_value(e):
    return e.host.reg["hands.smooth"].base


# ---- the panel's side ----

def head(d, key):
    x0, y0, _x1, _y1 = d.rect(key)
    return x0 + 8, y0 + 8


def lane(d, key):
    x0, y0, x1, _y1 = d.rect(key)
    return (x0 + x1) / 2, y0 + 5


def press(d, h, chord, wants):
    """`chord` over the board, two frames for the meta controller's tick; what its stack said."""
    yield from h.chord(chord)
    yield from d.wait(2)
    said = yield from h.engine("status")
    print(f"{chord}: {said}", file=sys.stderr)
    assert wants in said, f"{chord}: {said}"


def script(d, panel, h):
    yield from h.engine("stand_in")
    st = ui_graph._state(panel)
    panel.go_page(PAGE_KEYS.index("players"))
    st["side_w"] = 320.0
    yield from d.park()
    yield from d.wait(60)         # 320 px
    st["side_w"] = 240.0
    yield from d.wait(60)         # 240 px
    st["side_w"] = 320.0
    yield from d.wait(20)
    yield from d.move(head(d, "players.p2"), frames=10)
    yield from d.press(True)
    yield from d.move(lane(d, "players.lane.off_air"), frames=30)
    yield from d.wait(30)         # a token in the air
    yield from d.press(False)
    yield from d.park()
    yield from d.wait(60)         # what the move did, said
    assert (yield from h.engine("duty", 2)) == "off_air"
    yield from d.move(lane(d, "players.lane.off_air"), frames=10)
    yield from d.wait(30)         # past the settle time, over the board
    yield from press(d, h, "cmd+z", "undid player 2 to off air")
    assert (yield from h.engine("duty", 2)) == "on_air"
    yield from d.wait(60)         # the line under the lanes says what ⌘Z did
    yield from press(d, h, "cmd+shift+z", "redid player 2 to off air")
    assert (yield from h.engine("duty", 2)) == "off_air"
    yield from d.wait(60)
    yield from d.move("players.ctl.osc", frames=10)
    yield from d.press(True)
    yield from d.move(head(d, "players.p4"), frames=30)
    yield from d.wait(30)         # a controller in the air
    yield from d.press(False)
    yield from d.wait(60)         # who holds it, said; the mouse still over the board
    assert (yield from h.engine("player_of", "osc")) == 4
    yield from h.engine("unplug", "osc", "lost")
    yield from press(d, h, "cmd+z", "not undone: osc unplugged")
    assert (yield from h.engine("player_of", "osc")) == 4
    yield from d.wait(60)         # refused, in words
    yield from h.engine("unplug", "osc", "connected")
    yield from press(d, h, "cmd+z", "undid osc to player 4")
    assert (yield from h.engine("player_of", "osc")) != 4
    yield from d.wait(60)
    was = yield from h.engine("tune")     # a setting of another section: not the board's to take
    yield from press(d, h, "cmd+z", "nothing to undo on the player screen")
    assert (yield from h.engine("tuned_value")) == was
    yield from d.wait(60)         # refused, in the warning colour
    yield from d.park()
    yield from d.wait(30)
