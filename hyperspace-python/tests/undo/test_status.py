"""What the status line shows after an undo or redo: the undo line the control API reads."""

from support.undo_stacks import go, rig  # noqa: F401

from hyperspace.surface import PANEL, ClientsDevice, Surface
from hyperspace.ui import Panel
from hyperspace.ui_client import PanelClient

# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument


def test_the_undo_line_is_whichever_stack_spoke_last(rig):
    """The line reads both stacks: an undo in a meta section is said, as a deck's is."""
    api = Surface(meta=rig.meta)
    me = api.hello("panel", role=PANEL, pointer=rig.meta.panel_pointer)
    deck_u, meta_u = rig.one.undo, rig.meta.undo
    deck_u._now, meta_u._now = 1.0, 2.0
    deck_u._say("undid a")
    meta_u._say("undid b")
    assert api.undo_said(me) == {"status": "undid b", "at": 2.0, "standing": True}
    deck_u._now = 3.0
    deck_u._say("undid c")
    assert api.undo_said(me) == {"status": "undid c", "at": 3.0, "standing": True}
    performer = api.hello("desk")
    assert not isinstance(api.undo_said(performer), dict)


def test_the_undo_line_stops_standing_when_any_stacks_history_moves(rig):
    """The meta controller's undo said last; a step then pushed on the deck's stack
    moves the history, so the line no longer stands."""
    api = Surface(meta=rig.meta)
    me = api.hello("panel", role=PANEL, pointer=rig.meta.panel_pointer)
    rig.meta.undo._now = rig.r.t + 100.0
    rig.meta.undo._say("undid b")
    assert api.undo_said(me)["standing"]
    rig.one.reg["shape.1.bright"].step(3)
    go(rig)
    got = api.undo_said(me)
    assert got["status"] == "undid b" and not got["standing"]


def test_the_status_line_follows_the_panels_deck(rig):
    """The panel's client reads through its pointer: moved to deck 2, its stack's
    words reach the status line; what deck 2 said before the move does not."""
    two = rig.two
    two.undo._say("old words")
    api = Surface(meta=rig.meta)
    p = Panel.__new__(Panel)
    p.client = PanelClient(api, ClientsDevice(api), rig.meta.panel_pointer, lands=True)
    rig.r.t += 10.0
    go(rig, 1)
    rig.one.undo._say("deck 1 said")
    Panel._message(p, now=100.0)
    rig.meta.point_panel(two)
    assert Panel._message(p, now=100.1)[0] != "old words"
    two.undo._now = rig.r.t + 5.0
    two.undo.undo()
    assert Panel._message(p, now=100.2)[0] == "nothing to undo"
