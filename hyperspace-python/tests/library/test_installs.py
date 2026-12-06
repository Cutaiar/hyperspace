"""Installs: save and open, launch, home, the bank's length, the launch playlist."""

import json

import pytest
from conftest import opened_last
from support.analyzer import engine

from hyperspace import library, playlist
from hyperspace.control import Control
from hyperspace.library import INSTALL_SCHEMA, Library, LibraryError
from hyperspace.params import build_registry
from hyperspace.view import ViewState
from tools.migration.shows import install_doc

from ._3 import band, make

SHOW = {"schema": "hyperspace.project/3", "name": "party", "note": "n", "startup": "TRIP",
        "bank": ["TRIP", "gone", None],
        "session": {"tempo.bpm": 128.0, "tempo.nudge": 0.2, "hands.mirror": True,
                    "ghost.2.mirror": True, "output.bg": 0.5, "output.alpha": 0.9,
                    "master.gain": 1.0},
        "modules": {"band": "Balanced"}, "layout": {"group:output": [1, 2]}}


LAYOUT = "band.analyzer.layout"


def _eight_band_install(rig):
    """An install saved on eight bands whose layout's eighth band won't read:
    the file and its text."""
    rig.control.add_band()
    rig.control.add_band()
    rig.reg["band.analyzer.7.atk"].set_value(0.9)
    path = rig.lib.install.save("Wide")
    doc = json.loads(path.read_text())
    layout = json.loads(doc["tuning"][LAYOUT])
    del layout["bands"][7]["q"]
    doc["tuning"][LAYOUT] = json.dumps(layout, sort_keys=True)
    path.write_text(json.dumps(doc))
    return path, path.read_text()


def test_an_install_saved_and_opened_again_restores_its_meta_tuning_and_bank(tmp_path):
    # the file as written: tuning, bank, startup and the playlist at launch; an
    # old band module is no module of an install's
    rig = make(tmp_path / "a")
    home = tmp_path / "a"
    path = home / "installs" / "room.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**install_doc(SHOW), "plays": "cart"}))
    pr = rig.lib.install
    pr.load(path)
    assert (pr.stem, pr.startup, pr.plays) == ("room", "TRIP", "cart")
    assert pr.bank[:3] == ["TRIP", "gone", None]
    assert pr.session["output.bg"] == 0.5 and pr.modules == {}
    assert pr.session["band.analyzer.gain"] == 1.0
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
    gain = rig.reg["band.analyzer.gain"]
    gain.set_value(gain.value * 0.5)
    assert pr.is_dirty()
    pr.save()
    assert not pr.is_dirty()
    pr.bank[1] = "other"
    assert pr.is_dirty()
    pr.write()
    assert not pr.is_dirty()
    pr.startup = None
    assert pr.is_dirty()

    # an analyzer's layout comes back: an install saved on eight bands opens on eight
    rig = make(tmp_path / "b")
    lib, control, chain = rig.lib, rig.control, rig.chain
    band(tmp_path / "b", "Balanced")
    control.add_band()
    control.add_band()
    chain.set_band(7, name="TOP")
    p = lib.install.save("Wide")
    tuning = json.loads(p.read_text())["tuning"]
    assert json.loads(tuning[LAYOUT])["bands"][7]["name"] == "TOP"
    assert lib.install.to_doc()["modules"] == {}
    assert control.load_preset("Balanced")
    assert chain.n == 6
    assert lib.install.load("Wide") == []
    assert chain.n == 8 and chain.band_names[7] == "TOP"
    # an edit saved with the install comes back as it was saved
    rig.reg["band.analyzer.7.atk"].set_value(0.9)
    edited = chain.params[7].atk                         # as detented by the taper
    lib.install.save("Wide")
    assert control.load_preset("Balanced")
    assert chain.n == 6
    lib.install.load("Wide")
    assert chain.n == 8 and chain.params[7].atk == edited
    assert not lib.install.is_dirty()
    # a new install goes back to the layout the app started with
    lib.install.new()
    assert chain.n == 6
    # the install holds the layout itself: no band preset file is needed to open it
    (tmp_path / "b" / "patches" / "band" / "balanced.json").unlink()
    lib._sync(tmp_path / "b" / "patches" / "band" / "balanced.json")
    assert lib.install.load(p) == []
    assert chain.n == 8 and chain.band_names[7] == "TOP"


def test_an_install_whose_analyzer_layout_wont_read_is_refused_whole(tmp_path):
    """An install saved on eight bands whose layout has a band that won't read,
    opened on six bands: refused in words naming the file and the layout,
    nothing lands, and the file is left as it was."""
    rig = make(tmp_path)
    lib, chain = rig.lib, rig.chain
    path, text = _eight_band_install(rig)

    lib.install.new()
    assert chain.n == 6
    before = (chain.layout(), rig.reg.snapshot(), lib.install.name)
    with pytest.raises(LibraryError, match=r"wide\.json: .*layout"):
        lib.install.load(path)
    assert (chain.layout(), rig.reg.snapshot(), lib.install.name) == before
    assert path.read_text() == text


def test_a_launch_on_a_remembered_install_whose_analyzer_layout_wont_read_opens_untitled(
        tmp_path):
    """The install a launch reopens takes the same check as a load: refused in
    words, the launch carries on untitled on six bands, the file untouched."""
    path, text = _eight_band_install(make(tmp_path))

    audio, lst = engine()
    control = Control(audio)
    launch = Library(opened_last(tmp_path, "wide"), period=0.0)
    reg = build_registry(ViewState(), control, audio, launch.install)
    control.library = launch
    launch.attach(reg)
    assert launch.install.name == library.UNTITLED and launch.install.path is None
    assert "wide.json" in launch.error and "layout" in launch.error
    assert lst.chain.n == 6 and path.read_text() == text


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
