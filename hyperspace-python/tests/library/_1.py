"""Two real decks over one meta controller, shared by the load tests."""

import json

from support.loadable import put
from support.undo import boot

from hyperspace.deck import Deck

TWO_HANDS = {"nodes": [{"kind": "hands", "into": "scene"}, {"kind": "hands", "instance": 2}]}
ONE_HAND = {"nodes": [{"kind": "hands", "into": "scene"}]}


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
