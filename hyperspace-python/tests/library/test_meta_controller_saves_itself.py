"""The meta controller saves itself in this Mac's store: what it holds, when it
is written, and a launch from it."""

import json

from support.analyzer import engine

from hyperspace import library, machinestore, metastore, playlist
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.view import ViewState

from ._3 import band, make

LAYOUT = "band.analyzer.layout"


def _stored(home) -> dict:
    return machinestore.read(home, machinestore.META)


def _launch(home):
    """A second launch on `home`: a library, a registry, attached."""
    audio, lst = engine()
    control = Control(audio)
    lib = Library(home, period=0.0)
    reg = build_registry(ViewState(), control, audio, lib.meta_state)
    control.library = lib
    lib.attach(reg)
    return lib, reg, lst.chain


# ---------------------------------------------------------------- the saver

class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_a_change_is_written_once_it_has_stood_and_a_burst_is_one_write(tmp_path):
    clock, wrote = _Clock(), []
    saver = metastore.Saver(tmp_path, clock=clock,
                            write=lambda m, owner, state: wrote.append((owner, state)) or True)
    saver.seed({"bank": []})
    assert not saver.offer({"bank": []})            # what the file says: nothing to write
    assert saver.offer({"bank": ["a"]})
    clock.t += metastore.SAVE_S / 2
    assert saver.offer({"bank": ["a", "b"]})        # another change: the wait starts again
    clock.t += metastore.SAVE_S / 2
    saver.tick()
    assert saver.pending
    clock.t += metastore.SAVE_S / 2
    saver.tick()
    assert not saver.pending
    saver.flush()
    assert wrote == [(machinestore.META, {"bank": ["a", "b"]})]


def test_a_quit_writes_what_waits_at_once(tmp_path):
    saver = metastore.Saver(tmp_path)
    saver.offer({"bank": ["a"], "startup": "a"})
    assert saver.pending and _stored(tmp_path) == {}
    saver.flush()
    assert _stored(tmp_path) == {"bank": ["a"], "startup": "a"}


def test_a_write_that_fails_is_said_and_tried_again_with_the_next_offer(tmp_path):
    clock, fail = _Clock(), [True]

    def write(machine, owner, state):
        if fail[0]:
            raise machinestore.StoreError("disk full")
        return machinestore.write(machine, owner, state)

    saver = metastore.Saver(tmp_path, clock=clock, write=write)
    saver.offer({"bank": ["a"]})
    saver.flush()
    assert "disk full" in saver.error and _stored(tmp_path) == {}
    fail[0] = False
    assert saver.offer({"bank": ["a"]})             # the same state is news again
    saver.flush()
    assert saver.error == "" and _stored(tmp_path) == {"bank": ["a"]}


def test_a_namespace_that_does_not_read_is_the_empty_meta_controller(tmp_path):
    assert metastore.read(tmp_path) == {"values": {}, "modules": {}, "bank": [], "startup": None,
                                        "plays": None, "layout": {}, "analyzers": {},
                                        "groups": {}, "bridge": {}, "osc": {}, "midi_out": {}, "clouds": {},
                                        "inputs": {}}
    machinestore.write(tmp_path, machinestore.META, {"values": [1], "bank": "x", "startup": "",
                                                     "plays": "cart", "layout": {"a": [1, 2]}})
    got = metastore.read(tmp_path)
    assert (got["values"], got["bank"], got["startup"]) == ({}, [], None)
    assert (got["plays"], got["layout"]) == ("cart", {"a": [1, 2]})


# ---------------------------------------------------------------- the library's

def test_the_meta_controller_comes_back_at_the_next_launch_with_no_save(tmp_path):
    rig = make(tmp_path)
    lib, reg = rig.lib, rig.reg
    pr = lib.meta_state
    pr.bank[0], pr.bank[3] = "TRIP", "gone"
    pr.startup, pr.plays = "TRIP", "cart"
    reg["band.analyzer.gain"].set_value(1.5)
    reg["hands.mirror"].set(not reg["hands.mirror"].value)
    reg["shape.1.bright"].set_value(2.0)            # a patch's value: never the meta controller's
    lib.close_meta()                                # (a quit)
    stored = _stored(tmp_path)
    assert stored["bank"][:4] == ["TRIP", None, None, "gone"]
    assert len(stored["bank"]) == 8
    assert (stored["startup"], stored["plays"]) == ("TRIP", "cart")
    assert stored["values"]["band.analyzer.gain"] == reg["band.analyzer.gain"].value
    assert not set(reg.snapshot(part="patch")) & set(stored["values"])
    assert not (tmp_path / "installs").exists()

    again, reg2, _chain = _launch(tmp_path)
    pr2 = again.meta_state
    assert pr2.bank[:4] == ["TRIP", None, None, "gone"] and len(pr2.bank) == library.SLOTS
    assert (pr2.startup, pr2.plays) == ("TRIP", "cart")
    assert reg2["band.analyzer.gain"].value == reg["band.analyzer.gain"].value and reg2["hands.mirror"].value == reg["hands.mirror"].value


def test_a_bank_change_is_offered_at_once_and_a_poll_writes_it_off_the_frame(tmp_path):
    rig = make(tmp_path)
    lib = rig.lib
    saver = lib.meta_saver
    assert not saver.pending                        # a launch writes nothing
    lib.meta_state.bank[2] = "moo"
    lib.meta_state.write()
    assert saver.pending and _stored(tmp_path) == {}
    lib.poll(now=10**9)                             # long after: handed to the worker
    saver.flush()
    assert _stored(tmp_path)["bank"][2] == "moo"


def test_an_analyzer_layout_comes_back_with_its_edits(tmp_path):
    rig = make(tmp_path)
    lib, control, chain = rig.lib, rig.control, rig.chain
    band(tmp_path, "Balanced")
    control.add_band()
    control.add_band()
    chain.set_band(7, name="TOP")
    rig.reg["band.analyzer.7.atk"].set_value(0.9)
    edited = chain.params[7].atk                    # as detented by the taper
    lib.close_meta()
    assert json.loads(_stored(tmp_path)["values"][LAYOUT])["bands"][7]["name"] == "TOP"
    (tmp_path / "patches" / "band" / "balanced.json").unlink()   # no band preset is needed

    _again, _reg, chain2 = _launch(tmp_path)
    assert chain2.n == 8 and chain2.band_names[7] == "TOP" and chain2.params[7].atk == edited


def test_a_meta_controller_whose_analyzer_layout_wont_read_launches_on_the_defaults(tmp_path):
    rig = make(tmp_path)
    rig.control.add_band()
    rig.control.add_band()
    rig.lib.close_meta()
    values = _stored(tmp_path)["values"]
    layout = json.loads(values[LAYOUT])
    del layout["bands"][7]["q"]
    values[LAYOUT] = json.dumps(layout, sort_keys=True)
    machinestore.write(tmp_path, machinestore.META, {"values": values})

    lib, _reg, chain = _launch(tmp_path)
    assert "layout" in lib.error and chain.n == 6
    assert lib.meta_state.bank == [None] * library.SLOTS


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


class _Meta:
    def __init__(self, plays):
        self.plays = plays


def test_the_launch_playlist_is_kept_by_the_meta_controller(tmp_path):
    # a launch plays the list the meta controller names, and none that cannot be selected
    p = _Playing()
    assert playlist.at_launch(p, _Meta("cart")) is True and p.on and p.chose == "cart"
    q = _Playing()
    assert playlist.at_launch(q, _Meta(None)) is False and not q.on and q.chose is None
    gone = _Playing(ok=False)
    assert playlist.at_launch(gone, _Meta("gone")) is False and not gone.on

    # kept at once, and clearing removes it
    rig = make(tmp_path)
    rig.lib.meta_state.play_at_launch("cart")
    rig.lib.close_meta()
    assert _stored(tmp_path)["plays"] == "cart"
    rig.lib.meta_state.play_at_launch(None)
    rig.lib.close_meta()
    assert _stored(tmp_path)["plays"] is None
