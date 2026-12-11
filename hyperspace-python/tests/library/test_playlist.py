"""The playlist: playing unattended, failing safe, its controls, editing it, and undo on an install.

The file, and `Playing.tick` over stand-in decks and a stand-in meta controller; the
edits over a real library; the popup over the real panel.
"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.ui_pane import _tall_driver
from support.ui_shell import build_rig

from hyperspace import playlist, ui_client, ui_pane, ui_playlist
from hyperspace.library import PLAYLISTS, Library, LibraryError
from hyperspace.playlist import LEAD_S, Entry, Playing, Playlist
from hyperspace.render import SceneTarget
from hyperspace.surface.playlists import state
from hyperspace.ui import PAGE_KEYS


class StandInMeta:
    """Two stand-in decks, a fader and the fade asked for."""

    def __init__(self, broken=(), gone=()):
        self.broken, self.gone = broken, gone
        self.decks = (self._deck(1), self._deck(2))
        self.on_air, self.off_air = self.decks
        self.fades: list = []
        self.mixing = False
        for d in self.decks:
            d.undo = NS(open=True)         # an open step, always: no guard asks

    def _deck(self, n: int):
        deck = NS(n=n, loads=[])

        def load(name):
            if name in self.gone:
                raise LibraryError(f"patch: no patch {name!r}")
            if name in self.broken:
                raise LibraryError(f"{name}.json is not a patch")
            deck.loads.append(name)

        deck.loaded_patch = NS(load=load)
        return deck

    def crossfade(self, to=None, seconds=None):
        self.fades.append(seconds)

    def across(self):
        """What a fade's end leaves: the deck faded to on air."""
        self.on_air, self.off_air = self.off_air, self.on_air


class StandInLib:
    """A library's say and one playlist's file, by the names it answers to."""

    def __init__(self, playlist_doc=None):
        self.doc, self.asked = playlist_doc, []
        self.status, self.warnings = [], []

    def say(self, status=None, *, warning=None):
        if status:
            self.status.append(status)
        if warning:
            self.warnings.append(warning)

    def read(self, group, name):
        self.asked.append(name)
        if self.doc is None:
            raise LibraryError(f"no playlist {name}")
        return json.loads(json.dumps(self.doc))


def lst(*entries, name="cart"):
    return Playlist(name, [Entry(*e) if isinstance(e, tuple) else Entry(e, 10.0) for e in entries])


def playing(*entries, gone=(), broken=(), fade=None):
    pl = lst(*entries)
    lib, meta = StandInLib(pl.to_doc()), StandInMeta(broken, gone)
    p = Playing(meta, lib, fade)
    assert p.select("cart")
    return p, meta, lib


def _real_list(tmp_path, *entries):
    """A real library and a `Playing` on a list of `entries`, over stand-in decks."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    lib = Library(tmp_path / "home", period=0.0)
    playlist.save(lib, lst(*entries))
    p = Playing(StandInMeta(), lib)
    assert p.select("cart")
    return p, lib


def _on_air(p, k):
    """Entry `k` on air, the next loaded nowhere yet."""
    p.at, p.next, p.on = k, k + 1, True


def _on_b():
    """Four entries, b on air."""
    p, meta, _ = playing(("a", 100.0), ("b", 100.0), ("c", 100.0), ("d", 100.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    p.step(1)
    p.tick(1.0)
    p.tick(1.0)
    meta.across()
    assert p.at == 1
    return p, meta


def test_the_next_entry_loads_off_air_lead_seconds_before_its_fade():
    # play lands the first entry on the deck off air, and fades a frame later (the warm is done)
    p, meta, _ = playing("a", "b")
    p.play()
    p.tick(100.0)
    assert meta.decks[1].loads == ["a"] and meta.decks[0].loads == [] and meta.fades == []
    p.tick(100.1)
    assert meta.fades == [None]                   # `output.xfade_s`, read by the meta controller
    assert p.at == 0

    # the next loads LEAD_S before its fade, and the dwell runs fade to fade
    p, meta, _ = playing(("a", 300.0), ("b", 60.0), ("c", 60.0))
    p.play()
    p.tick(100.0)
    p.tick(100.0)
    meta.across()
    p.tick(100.0 + 300.0 - LEAD_S - 0.01)
    assert meta.decks[0].loads == []              # not yet
    p.tick(100.0 + 300.0 - LEAD_S)
    assert meta.decks[0].loads == ["b"] and len(meta.fades) == 1
    p.tick(100.0 + 300.0 - 0.01)
    assert len(meta.fades) == 1                   # loaded, warmed, and waiting
    p.tick(100.0 + 300.0)
    assert len(meta.fades) == 2 and p.at == 1
    assert p.fade_at == 100.0 + 300.0 + 60.0      # b's dwell, from b's fade

    # each crossfade carries its entry's fade_s, and zero is a cut
    p, meta, _ = playing(("a", 5.0, 8.0), ("b", 5.0, 0.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    p.tick(5.0)
    p.tick(5.0)
    assert meta.fades == [8.0, 0.0]

    # no fade starts while the warm draw is pending, and a warm error skips the entry
    fade = NS(warm_deck=None, warm_error="")
    p, meta, lib = playing(("bad", 10.0), ("b", 10.0), fade=fade)
    p.play()
    p.tick(0.0)
    fade.warm_deck = meta.off_air                 # what `Fade.ask_warm` does at the load
    p.tick(0.0)
    assert meta.fades == []
    fade.warm_deck, fade.warm_error = None, "warm draw: no such shader"
    p.tick(0.0)
    assert meta.fades == [] and any("skipped bad: warm draw" in w for w in lib.warnings)
    p.tick(0.0)
    assert meta.off_air.loads == ["bad", "b"] and fade.warm_error == ""
    p.tick(0.0)
    assert p.at == 1 and len(meta.fades) == 1


def test_an_advance_waits_while_the_meta_controller_is_mixing():
    p, meta, lib = playing("a")
    meta.mixing = True
    p.play()
    p.tick(0.0)
    p.tick(1.0)
    assert meta.off_air.loads == [] and meta.fades == []
    assert lib.status.count("playlist: waiting for the crossfader to reach an end") == 1
    meta.mixing = False
    p.tick(2.0)
    assert meta.off_air.loads == ["a"]


def test_a_missing_or_unreadable_entry_is_skipped_and_said():
    p, meta, lib = playing("gone", "b", gone=("gone",))
    p.play()
    p.tick(0.0)
    assert meta.off_air.loads == ["b"]
    assert any("skipped gone: patch: no patch 'gone'" in w for w in lib.warnings)
    p.tick(0.0)
    assert p.at == 1 and p.on

    p, meta, lib = playing(("a", 10.0), ("b", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    lib.doc = None
    p.tick(10.0 - LEAD_S)
    assert meta.off_air.loads == ["b"] and any("as it last read" in w for w in lib.warnings)


def test_every_entry_failing_keeps_what_is_on_air_and_retries():
    # Drive offline: an install runs on and never stops itself
    p, meta, lib = playing(("x", 20.0), ("y", 20.0), gone=("x", "y"))
    p.play()
    p.tick(0.0)
    assert p.on and meta.fades == [] and meta.off_air.loads == []
    said = [w for w in lib.warnings if "none of its 2 entries will play" in w]
    assert len(said) == 1 and "What is on air stays" in said[0]
    count = len(lib.warnings)
    p.tick(19.9)
    assert p.load_at > 19.9                       # waits a dwell, with no spinning
    for t in (20.0, 40.0, 60.0):
        p.tick(t)
    assert len(lib.warnings) == count and p.on    # said once
    meta.gone = ()                                # and Drive is back
    p.tick(80.0)
    p.tick(80.0)
    assert meta.off_air.loads and len(meta.fades) == 1 and not p.lost
    p.meta.across()
    meta.gone = ("x", "y")                        # lost again: said again
    p.tick(200.0)
    assert len([w for w in lib.warnings if "none of its 2" in w]) == 2

    # an empty list stays on too, and plays when it has something
    p, meta, lib = playing(("a", 10.0))
    lib.doc = lst().to_doc()
    p.play()
    p.tick(0.0)
    assert p.on and "it has nothing in it" in lib.warnings[-1]
    lib.doc = lst(("a", 10.0)).to_doc()
    p.tick(300.0)
    assert meta.off_air.loads == ["a"]


def test_an_edited_file_is_read_again_at_the_next_advance():
    p, meta, lib = playing(("a", 10.0), ("b", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    lib.doc = lst(("a", 10.0), ("z", 10.0)).to_doc()
    p.tick(10.0 - LEAD_S)
    assert meta.off_air.loads == ["z"]

    # a row inserted by the other Mac keeps the place
    p, meta, lib = playing(("a", 10.0), ("b", 10.0), ("c", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    assert p.at == 0
    lib.doc = lst(("new", 10.0), ("a", 10.0), ("b", 10.0), ("c", 10.0)).to_doc()
    p.tick(10.0 - LEAD_S)
    assert meta.off_air.loads == ["b"] and p.playlist.entries[p.at].loadable == "a"

    # a conflict copy holds the name `cart`: it is read again by the key it was chosen by
    lib = StandInLib(lst(("a", 10.0), ("b", 10.0), name="cart").to_doc())
    p = Playing(StandInMeta(), lib)
    assert p.select("cart (Dan's conflicted copy)")
    p.play()
    p.tick(0.0)
    assert set(lib.asked) == {"cart (Dan's conflicted copy)"}


def test_an_unattended_cart_wraps_and_keeps_going():
    p, meta, _ = playing(("a", 10.0), ("b", 10.0))
    p.play()
    t = 0.0
    went: list[str] = []
    for _ in range(4000):                         # 400 s at 10 Hz
        before = len(meta.fades)
        p.tick(t)
        if len(meta.fades) > before:
            went.append(p.playlist.entries[p.at].loadable)
            meta.across()
        t += 0.1
    assert went[:4] == ["a", "b", "a", "b"] and len(went) in (39, 40, 41)
    assert meta.decks[0].loads and meta.decks[1].loads


def test_dwell_and_fade_out_of_range_are_refused_in_words(tmp_path):
    for bad in ({"dwell_s": math.inf}, {"dwell_s": 0.0}, {"fade_s": 1e999}, {"fade_s": 31.0}):
        with pytest.raises(ValueError, match="must be seconds"):
            Entry("a", **bad)
    with pytest.raises(ValueError, match="names no"):
        Entry("")

    # a bad row in a file is left out with a note naming it, and the rest plays
    rows = [
        ({"dwell_s": 3}, "names no loadable patch"),
        ({"loadable": "  "}, "names no loadable patch"),
        ("a line", "not an entry"),
        ({"loadable": "a", "dwell_s": 0.25}, "dwell_s must be seconds"),
        ({"loadable": "a", "dwell_s": "long"}, "dwell_s must be"),
        ({"loadable": "a", "dwell_s": True}, "dwell_s must be"),
        ({"loadable": "a", "dwell_s": math.inf}, "dwell_s must be"),
        ({"loadable": "a", "dwell_s": 10 ** 400}, "dwell_s must be"),
        ({"loadable": "a", "fade_s": -1}, "fade_s must be"),
        ({"loadable": "a", "fade_s": math.inf}, "fade_s must be"),
        ({"loadable": "a", "fade_s": math.nan}, "fade_s must be"),
        ({"loadable": "a", "fade_s": 31}, "fade_s must be"),
    ]
    for row, words in rows:
        doc = {"schema": playlist.SCHEMA, "name": "bad",
               "entries": [row, {"loadable": "good", "dwell_s": 9}]}
        pl = Playlist.from_doc(doc)
        assert [e.loadable for e in pl.entries] == ["good"], row
        assert len(pl.skipped) == 1 and pl.skipped[0].startswith("entry 1: ") and words in pl.skipped[0], row
        lib = StandInLib(doc)
        p = Playing(StandInMeta(), lib)
        assert p.select("bad")
        assert [w for w in lib.warnings if words in w and "left out entry 1" in w], row
        p.play()
        p.tick(0.0)
        p.tick(0.0)
        assert p.meta.off_air.loads == ["good"] and len(lib.warnings) == 1, row     # said once

    # a typed dwell is brought into range, and the line can say it
    typed_landed = [(math.inf, playlist.MAX_DWELL_S), (1e39, playlist.MAX_DWELL_S),
                    (0.0, playlist.MIN_DWELL_S), (math.nan, playlist.MIN_DWELL_S), (42.0, 42.0)]
    for i, (typed, landed) in enumerate(typed_landed):
        p, lib = _real_list(tmp_path / f"typed{i}", ("a", 10.0))
        assert p.set_dwell(0, "a", typed)
        assert playlist.read(lib, "cart").entries[0].dwell_s == landed, typed
        p.on, p.at, p.fade_at, p.last = True, 0, p.playlist.entries[0].dwell_s, 0.0
        assert ui_playlist.where(state(p))         # no OverflowError in the panel's draw


def test_a_playlist_of_another_kind_or_a_newer_build_is_refused(tmp_path):
    lib = Library(tmp_path / "home", period=0.0)
    folder = tmp_path / "home" / "playlists"
    folder.mkdir(parents=True)
    (folder / "newer.json").write_text(json.dumps(
        {"schema": "hyperspace.playlist/2", "name": "newer", "entries": []}))
    (folder / "preset.json").write_text(json.dumps(
        {"schema": "hyperspace.preset/2", "name": "preset", "entries": []}))
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        playlist.read(lib, "newer")
    with pytest.raises(LibraryError, match="is not a hyperspace.playlist"):
        playlist.read(lib, "preset")


def _stop_and_play():
    p, meta, _ = playing(("a", 10.0), ("b", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    p.stop()
    p.tick(100.0)
    assert meta.off_air.loads == [] and len(meta.fades) == 1 and p.left() is None
    p.play()
    p.tick(101.0)
    assert meta.off_air.loads == ["b"]


def _step_goes_on_or_back_now():
    p, meta, _ = playing(("a", 100.0), ("b", 100.0), ("c", 100.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    p.step(1)
    p.tick(1.0)
    p.tick(1.0)
    assert p.at == 1 and meta.decks[0].loads == ["b"]
    meta.across()
    p.step(-1)
    p.tick(2.0)
    p.tick(2.0)
    assert p.at == 0 and meta.decks[1].loads == ["a", "a"]


def _two_quick_steps_back():
    p, meta = _on_b()
    p.step(-1)
    p.step(-1)
    p.tick(2.0)
    assert meta.off_air.loads[-1] == "d"          # b, a, d


def _two_quick_steps_on():
    p, meta = _on_b()
    p.step(1)
    p.step(1)
    p.tick(2.0)
    assert meta.off_air.loads[-1] == "d"          # b, c, d


def _a_step_while_stopped():
    p, meta, _ = playing(("a", 10.0), ("b", 10.0), ("c", 10.0))
    p.step(1)
    p.step(1)
    assert meta.fades == [] and meta.off_air.loads == []
    p.play()
    p.tick(0.0)
    assert meta.off_air.loads == ["c"]
    p.stop()
    p.step(-1)
    p.play()
    p.tick(1.0)
    assert meta.off_air.loads == ["c", "b"]


def _a_step_with_a_look_armed():
    p, meta = _on_b()
    p.tick(100.0 - LEAD_S + 1.0)                  # c armed
    armed = meta.off_air.loads[-1]
    assert armed == "c"
    count = len(meta.off_air.loads)
    p.step(1)
    p.tick(100.0)
    assert len(meta.off_air.loads) == count and p.at == 2


def _play_with_nothing_chosen():
    lib = StandInLib()
    p = Playing(StandInMeta(), lib)
    p.play()
    assert not p.on and "choose one" in lib.warnings[-1]
    assert not p.select("nothing here") and lib.warnings[-1] == "no playlist nothing here"


@pytest.mark.parametrize("scene", [
    _stop_and_play, _step_goes_on_or_back_now, _two_quick_steps_back, _two_quick_steps_on,
    _a_step_while_stopped, _a_step_with_a_look_armed, _play_with_nothing_chosen,
], ids=lambda f: f.__name__.strip("_"))
def test_play_stop_and_step_move_the_place(scene):
    scene()


def test_a_hand_taking_the_armed_look_on_air_counts_as_played():
    p, meta, _ = playing(("a", 10.0), ("b", 20.0), ("c", 10.0))
    p.play()
    p.tick(0.0)
    assert meta.decks[1].loads == ["a"]
    meta.across()                                 # a hand on the fader, past the middle
    p.tick(1.0)
    assert p.at == 0 and p.armed is None and meta.fades == []     # no fade into itself
    assert p.fade_at == 11.0                      # its dwell, from the hand
    assert meta.decks[0].loads == []
    p.tick(11.0 - LEAD_S)
    assert meta.decks[0].loads == ["b"]           # and on to the next


def test_an_edit_writes_over_the_file_as_it_is_now_by_its_key(tmp_path):
    # the other Mac's save stands, and a row that moved is found by what it is
    p, lib = _real_list(tmp_path / "now", ("a", 10.0), ("b", 10.0))
    path = lib.path_of(PLAYLISTS, "cart")
    path.write_text(json.dumps(lst(("theirs", 10.0), ("a", 10.0), ("b", 10.0)).to_doc()))
    lib._docs.pop(path, None)
    assert p.remove(0, "a")                        # the panel still shows a at row 0
    assert [e.loadable for e in playlist.read(lib, "cart").entries] == ["theirs", "b"]
    assert [e.loadable for e in p.playlist.entries] == ["theirs", "b"]

    # a conflict copy holds the name inside its twin's: read and written by its own key
    home = tmp_path / "copy"
    lib = Library(home / "home", period=0.0)
    folder = lib.home / "playlists"
    folder.mkdir(parents=True)
    (folder / "cart.json").write_text(json.dumps(lst("real").to_doc()))
    (folder / "cart copy.json").write_text(json.dumps(lst("theirs").to_doc()))
    listed = next(n for n in lib.list(PLAYLISTS) if n != "cart")
    p = Playing(StandInMeta(), lib)
    assert p.select(listed)
    assert p.add("edited")
    assert playlist.read(lib, "cart").entries[0].loadable == "real"
    assert [e.loadable for e in playlist.read(lib, listed).entries] == ["theirs", "edited"]

    # a save by the key keeps a conflict copy itself
    lib = Library(tmp_path / "key" / "home", period=0.0)
    folder = tmp_path / "key" / "home" / "playlists"
    folder.mkdir(parents=True)
    (folder / "cart.json").write_text(json.dumps(lst("real").to_doc()))
    copy = "cart (Dan's conflicted copy)"
    (folder / f"{copy}.json").write_text(json.dumps(lst("theirs").to_doc()))
    listed = next(n for n in lib.list(PLAYLISTS) if n != "cart")
    pl = playlist.read(lib, listed)
    playlist.save(lib, Playlist(pl.name, [Entry("edited")]), listed)
    assert playlist.read(lib, "cart").entries[0].loadable == "real"
    assert playlist.read(lib, listed).entries[0].loadable == "edited"

    # a save goes over the file the name resolves to, never `<slug>.json` beside it
    lib = Library(tmp_path / "named" / "home", period=0.0)
    folder = tmp_path / "named" / "home" / "playlists"
    folder.mkdir(parents=True)
    named = folder / "my cart v2.json"
    named.write_text(json.dumps(lst("a", name="Cart").to_doc()))
    playlist.save(lib, lst("b", name="Cart"))
    assert [f.name for f in folder.glob("*.json")] == ["my cart v2.json"]
    assert playlist.read(lib, "Cart").entries[0].loadable == "b"


def test_a_new_list_never_empties_another(tmp_path):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        p = r.panel.playing = Playing(StandInMeta(), lib)
        playlist.save(lib, lst("a"))
        refused = {"name": "CART!"}
        ui_playlist._new(r.panel, refused)                  # its slug is cart's
        ui_client.of(r.panel).frame()                       # the verb lands
        assert playlist.read(lib, "cart").entries[0].loadable == "a"
        assert "already a list called CART!" in lib.warning
        assert refused["name"] == "CART!"                   # kept, to be changed
        st = {"name": "second"}
        ui_playlist._new(r.panel, st)
        ui_client.of(r.panel).frame()
        assert p.playlist.name == "second" and st["name"] == "" and p.key == "second"


def test_a_stale_or_refused_edit_changes_nothing_and_is_said(tmp_path, monkeypatch):
    p, lib = _real_list(tmp_path / "gone", ("a", 10.0), ("b", 10.0))
    path = lib.path_of(PLAYLISTS, "cart")
    path.write_text(json.dumps(lst(("b", 10.0)).to_doc()))
    lib._docs.pop(path, None)
    assert not p.remove(0, "a")
    assert "a is no longer in the file" in lib.warning
    assert [e.loadable for e in playlist.read(lib, "cart").entries] == ["b"]

    p, lib = _real_list(tmp_path / "refused", ("a", 10.0), ("b", 10.0))

    def refuse(*_a, **_k):
        raise LibraryError("the library is not there")
    monkeypatch.setattr(lib, "save_playlist", refuse)
    assert not p.remove(0, "a")
    assert [e.loadable for e in p.playlist.entries] == ["a", "b"]
    assert "the library is not there" in lib.warning


def test_removing_an_entry_keeps_what_is_on_air_and_armed(tmp_path):
    p, _lib = _real_list(tmp_path / "before", ("a", 10.0), ("b", 10.0), ("c", 10.0))
    _on_air(p, 1)                                  # b on air, c next
    assert p.remove(0, "a")
    assert p.playlist.entries[p.at].loadable == "b"
    assert p.playlist.entries[p.next % 2].loadable == "c"

    p, lib = _real_list(tmp_path / "armed", ("a", 10.0), ("b", 10.0), ("c", 77.0, 3.0), ("d", 5.0, 1.0))
    p.on, p.at = True, 1
    p.fade_at = p.load_at = -1.0
    p.tick(0.0)                                    # next is 0: a loads; say c instead
    p.next = 2
    p.armed = None
    p.tick(0.0)
    assert p.armed.loadable == "c"
    assert p.remove(0, "a")
    p.tick(1.0)
    assert p.meta.fades[-1] == 3.0 and p.fade_at == 78.0   # c's fade, c's dwell
    assert "c, 2 of 3" in lib.status

    # removing what is on air or armed lets it go
    p, _lib = _real_list(tmp_path / "air", ("a", 10.0), ("b", 10.0), ("c", 10.0))
    _on_air(p, 1)
    assert p.remove(1, "b")
    assert p.at is None and p.playlist.entries[p.next].loadable == "c"
    p, _lib = _real_list(tmp_path / "lit", ("a", 10.0), ("b", 10.0), ("c", 10.0))
    p.on, p.next = True, 1
    p.tick(0.0)
    assert p.armed.loadable == "b"
    assert p.remove(1, "b")
    assert p.armed is None and p.playlist.entries[p.next].loadable == "c"


def test_the_panel_popup_edits_the_file(tmp_path, monkeypatch):
    first = tmp_path / "popup"
    first.mkdir()
    with build_rig(first) as r:
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        meta = StandInMeta()
        p = r.panel.playing = Playing(meta, r.panel.library)
        playlist.register(r.reg, p)
        playlist.save(r.panel.library, Playlist("A long name for a cart", [
            Entry("a-loadable-patch-with-rather-a-long-name", 300.0), Entry("party/b", 60.0)]))
        assert p.select("A long name for a cart")
        d.run(d.wait(2))
        assert "playlist.pick" not in d.rects                  # shut until the chip is clicked
        d.run(d.click("graph.playlist", frames=3), d.wait(2))
        mine = {k for k in d.rects if k.startswith(("playlist.", "chip.playlist."))}
        assert {"playlist.pick", "chip.playlist.play", "playlist.out.1"} <= mine
        d.run(d.click("chip.playlist.play", frames=3))
        assert p.on and r.reg["playlist.play"].get()
        d.run(d.click("playlist.out.1", frames=3))
        assert [e.loadable for e in p.playlist.entries] == ["a-loadable-patch-with-rather-a-long-name"]
        assert [e.loadable for e in playlist.read(r.panel.library, p.playlist.name).entries] == [
            "a-loadable-patch-with-rather-a-long-name"]
        d.run(d.move("playlist.next", frames=2))
        assert ui_pane.where(r.panel) == ui_playlist.UNDER      # no undo stack here
        d.run(d.click("playlist.next", frames=3))
        d.run(d.click("chip.playlist.play", frames=3))
        assert not p.on

    # a dwell typed and then the popup dismissed is kept: a click outside shuts the popup
    # before the dwell field can report it was left
    second = tmp_path / "dismissed"
    second.mkdir()
    with build_rig(second) as r:
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        p = r.panel.playing = Playing(StandInMeta(), r.panel.library)
        playlist.register(r.reg, p)
        playlist.save(r.panel.library, Playlist("cart", [Entry("a", 60.0), Entry("b", 60.0)]))
        assert p.select("cart")
        d.run(d.wait(2), d.click("graph.playlist", frames=3), d.wait(2))
        d.run(d.click("playlist.dwell.0", frames=2), d.wait(1))
        d.run(d.key(imgui.Key.a, d.ctrl), d.type("90"), d.wait(2))
        assert "playlist.pick" in d.rects
        d.run(d.click((5.0, 1500.0), frames=2), d.wait(3))     # far outside: the popup shuts
        d.rects.clear()
        d.run(d.wait(2))
        assert "playlist.pick" not in d.rects
        assert [e.dwell_s for e in playlist.read(r.panel.library, "cart").entries] == [90.0, 60.0]
        assert p.playlist.entries[0].dwell_s == 90.0


@pytest.mark.parametrize("samples", [0, 4])
def test_a_scene_target_releases_every_gl_object_it_made(samples):
    made = []

    class Res:
        repeat_x = repeat_y = False

        def __init__(self):
            self.released = 0
            made.append(self)

        def release(self):
            self.released += 1

    def make(*_a, **_k):
        return Res()

    ctx = NS(texture=make, framebuffer=make, renderbuffer=make, depth_renderbuffer=make,
             depth_texture=make)
    target = SceneTarget(ctx)
    for size in ((64, 36), (128, 72), (64, 36)):
        target.ensure(size, samples)
    target.release()
    assert made and [r.released for r in made] == [1] * len(made)
