"""What the footer shows after an undo or redo."""

from types import SimpleNamespace

from support.undo_stacks import go, rig  # noqa: F401

# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument


def test_the_footer_shows_whichever_stack_spoke_last(tmp_path):
    """The message slot reads both stacks: an undo in a meta section is said, as a
    deck's is."""
    from hyperspace.ui import Panel

    deck_u = SimpleNamespace(status="undid a", said_at=1.0)
    meta_u = SimpleNamespace(status="", said_at=0.0)
    p = SimpleNamespace(undo=deck_u, meta_undo=meta_u, learn=None,
                        library=SimpleNamespace(status="", warning="", said={}))
    assert Panel._message(p, now=0.0) == ("", False)   # its first look only remembers
    meta_u.status, meta_u.said_at = "undid b", 2.0
    assert Panel._message(p, now=0.5)[0] == "undid b"
    deck_u.status, deck_u.said_at = "undid c", 3.0
    assert Panel._message(p, now=0.6)[0] == "undid c"


def test_the_footer_follows_the_panels_deck(rig):
    """`Panel.undo` reads through the panel's pointer: moved to deck 2, its stack's
    words reach the footer; what deck 2 said before the move does not."""
    from hyperspace.ui import Panel

    two = rig.two
    two.undo._say("old words")
    p = Panel.__new__(Panel)
    p.library = SimpleNamespace(status="", warning="", said={})
    p.meta_undo = rig.meta.undo
    p.pointer = rig.meta.panel_pointer
    rig.r.t += 10.0
    go(rig, 1)
    rig.one.undo._say("deck 1 said")
    Panel._message(p, now=100.0)
    rig.meta.point_panel(two)
    assert p.undo is two.undo
    assert Panel._message(p, now=100.1)[0] != "old words"
    two.undo._now = rig.r.t + 5.0
    two.undo.undo()
    assert Panel._message(p, now=100.2)[0] == "nothing to undo"
