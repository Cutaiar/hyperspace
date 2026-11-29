"""Choosing a patch to load is the meta controller's (ui_browse.py): **load…**
on GRAPH's deck row opens the library's folders in a file dialog, and a pick
lands on the deck off air by the pads' road — never the room, refused while
the crossfader is between its ends. Nothing in the side pane lists a patch
to load (test_ui_loadable)."""

from types import SimpleNamespace

from test_ui_shell import frame, rig  # noqa: F401 — the fixture


def test_load_named_goes_by_the_pads_road(rig):  # noqa: F811
    """`DeckInstall.load_named`: the deck `row_load` names, refused (said)
    while the fader is between its ends."""
    from hyperspace.library import DeckInstall

    said, loaded = [], []
    deck = SimpleNamespace(current=None)

    def load(name):
        loaded.append(name)
        deck.current = name
    deck.load = load
    target = SimpleNamespace(_loader=lambda: deck, lib=SimpleNamespace(error=""))
    inst = DeckInstall.__new__(DeckInstall)
    object.__setattr__(inst, "lib", SimpleNamespace(say=lambda **k: said.append(k)))
    object.__setattr__(inst, "meta", SimpleNamespace(
        row_load=lambda: (target, None), loaded_words=lambda n: f"{n} loaded off air"))
    target.lib.say = lambda **k: said.append(k)
    assert inst.load_named("TRIP") == "TRIP" and loaded == ["TRIP"]
    assert said[-1] == {"status": "TRIP loaded off air"}
    object.__setattr__(inst, "meta", SimpleNamespace(row_load=lambda: (None, "between its ends")))
    assert inst.load_named("WAKE") is None and loaded == ["TRIP"]
    assert "between its ends" in said[-1]["warning"]
