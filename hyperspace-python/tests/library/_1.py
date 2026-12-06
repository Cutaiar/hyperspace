"""Two real decks over one meta controller, shared by the load tests."""

import json

import frame_runs
from support.loadable import put
from support.undo import boot

from hyperspace.deck import Deck

# hands 1 drawn in the scene, with a second hands node beside it or alone
TWO_HANDS = frame_runs.as_saved(frame_runs.section(scene_hands=(1,), more_hands=(2,)))
ONE_HAND = frame_runs.as_saved(frame_runs.section(scene_hands=(1,)))



class Two:
    """Two real decks over one meta controller, deck 1 from the rig."""

    def __init__(self, home):
        self.rig = boot(home)
        self.home = home
        self.decks = {"a": self.rig.deck, "b": Deck.beside(self.rig.deck)}
        self.a, self.b = self.decks["a"], self.decks["b"]
        self.meta = self.a.meta_reg

    def land(self, deck, name: str, graph: dict) -> None:
        deck.loaded_patch.load_doc(json.loads(put(self.home, name, graph=graph).read_text()), None)
