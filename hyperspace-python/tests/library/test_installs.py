"""Installs: save and open, launch, home, the bank's length, the launch playlist."""

import json

from hyperspace import library, playlist
from hyperspace.library import INSTALL_SCHEMA, Library

from ._3 import make

INSTALL = {"schema": INSTALL_SCHEMA, "name": "party", "note": "n", "startup": "TRIP",
           "bank": ["TRIP", "gone", None],
           "tuning": {"tempo.bpm": 128.0, "hands.mirror": True, "output.bg": 0.5,
                      "output.alpha": 0.9},
           "modules": {}, "layout": {"group:output": [1, 2]}}


def test_an_install_saved_and_opened_again_restores_its_meta_tuning_and_bank(tmp_path):
    # the file as written: tuning, bank, startup and the playlist at launch
    rig = make(tmp_path / "a")
    home = tmp_path / "a"
    path = home / "installs" / "room.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**INSTALL, "plays": "cart"}))
    pr = rig.lib.install
    pr.load(path)
    assert (pr.stem, pr.startup, pr.plays) == ("room", "TRIP", "cart")
    assert pr.bank[:3] == ["TRIP", "gone", None]
    assert pr.session["output.bg"] == 0.5 and pr.modules == {}
    assert pr.session["hands.mirror"] is True
    assert "tempo.nudge" not in pr.session and "ghost.2.mirror" not in pr.session
    doc = pr.to_doc()
    assert doc["schema"] == INSTALL_SCHEMA and doc["plays"] == "cart" and doc["tuning"] == pr.session
    assert doc["startup"] == "TRIP" and doc["bank"] == library.bank_doc(pr.bank)
    assert "session" not in doc
    # it holds no patch value, and only the meta, the bank and the startup dirty it
    patch_ids = set(rig.reg.snapshot(part="patch"))
    assert not patch_ids & set(doc["tuning"])
    pr.save()
    assert not pr.is_dirty()
    rig.reg["shape.1.bright"].set_value(2.0)
    assert not pr.is_dirty()
    assert not patch_ids & set(json.loads(pr.path.read_text())["tuning"])
    mirror = rig.reg["hands.mirror"]
    mirror.set(not mirror.value)
    assert pr.is_dirty()
    pr.save()
    assert not pr.is_dirty()
    pr.bank[1] = "other"
    assert pr.is_dirty()
    pr.write()
    assert not pr.is_dirty()
    pr.startup = None
    assert pr.is_dirty()


def test_the_bank_is_written_to_its_last_filled_slot_and_never_fewer_than_eight():
    doc = library.bank_doc
    assert doc([None] * 24) == [None] * 8
    assert doc(["A", None, "C"] + [None] * 21) == ["A", None, "C"] + [None] * 5
    assert doc(["A"] * 8 + [None] * 16) == ["A"] * 8
    assert doc(["A"] * 8 + [None, None, "K"] + [None] * 13) == ["A"] * 8 + [None, None, "K"]
    assert doc(["A"] * 24) == ["A"] * 24
    assert doc(["A", "B"]) == ["A", "B"] + [None] * 6       # a short list is padded to eight
    bank = ["A"] * 8 + [None] * 16
    assert doc(bank) is not bank and len(bank) == 24        # a copy: the bank is not cut


class _Playing:
    def __init__(self, ok=True):
        self.ok, self.on, self.chose = ok, False, None

    def select(self, name):
        self.chose = name
        return self.ok

    def play(self):
        self.on = True


class _Install:
    def __init__(self, plays):
        self.plays = plays


def test_the_launch_playlist_is_kept_in_the_install(tmp_path):
    # a launch plays the list the install names, and none that cannot be selected
    p = _Playing()
    assert playlist.at_launch(p, _Install("cart")) is True and p.on and p.chose == "cart"
    q = _Playing()
    assert playlist.at_launch(q, _Install(None)) is False and not q.on and q.chose is None
    gone = _Playing(ok=False)
    assert playlist.at_launch(gone, _Install("gone")) is False and not gone.on

    # the install keeps which list at once, and clearing removes it
    lib = Library(tmp_path, period=0.0)
    lib.install.path = tmp_path / "installs/room.json"
    lib.install.play_at_launch("cart")
    assert json.loads(lib.install.path.read_text())["plays"] == "cart"
    lib.install.play_at_launch(None)
    assert "plays" not in json.loads(lib.install.path.read_text())

    # an unsaved install writes nothing
    unsaved = tmp_path / "unsaved"
    lib = Library(unsaved, period=0.0)
    lib.install.path = None
    lib.install.play_at_launch("cart")
    assert not (unsaved / "installs").exists() or not any((unsaved / "installs").iterdir())
