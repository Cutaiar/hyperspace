"""The playlist (plan 44 D6, rows 705–709): for installs, with no guards against the operator.

D6a: the file, and `Playing.tick` over stand-in decks and a stand-in meta controller.
D6b: the same over the real two decks, the triggers and the frame.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from test_ui_pane import _st, _tall_driver
from test_ui_shell import build_rig

from hyperspace import app, hotreload, playlist, ui_pane, ui_playlist
from hyperspace.library import PLAYLISTS, Library, LibraryError, group_folder
from hyperspace.params import is_shared_meta_id
from hyperspace.playlist import LEAD_S, Entry, Playing, Playlist
from hyperspace.render import SceneTarget
from hyperspace.routing import meta_refusal
from hyperspace.ui import PAGE_KEYS

ROOT = Path(app.__file__).resolve().parents[1]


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


# ------------------------------------------------------------------ the file


def test_a_save_goes_over_the_file_the_name_resolves_to(tmp_path):
    """One file for one name (as `Library.save_as`), and never `<slug>.json` beside it."""
    lib = Library(tmp_path / "home", period=0.0)
    folder = tmp_path / "home" / "playlists"
    folder.mkdir(parents=True)
    named = folder / "my cart v2.json"
    named.write_text(json.dumps(lst("a", name="Cart").to_doc()))
    playlist.save(lib, lst("b", name="Cart"))
    assert [f.name for f in folder.glob("*.json")] == ["my cart v2.json"]
    assert playlist.read(lib, "Cart").entries[0].loadable == "b"


def test_a_save_by_the_key_keeps_a_conflict_copy_itself(tmp_path):
    lib = Library(tmp_path / "home", period=0.0)
    folder = tmp_path / "home" / "playlists"
    folder.mkdir(parents=True)
    (folder / "cart.json").write_text(json.dumps(lst("real").to_doc()))
    copy = "cart (Dan's conflicted copy)"
    (folder / f"{copy}.json").write_text(json.dumps(lst("theirs").to_doc()))
    listed = next(n for n in lib.list(PLAYLISTS) if n != "cart")
    pl = playlist.read(lib, listed)
    playlist.save(lib, Playlist(pl.name, [Entry("edited")]), listed)
    assert playlist.read(lib, "cart").entries[0].loadable == "real"
    assert playlist.read(lib, listed).entries[0].loadable == "edited"


def test_a_playlist_is_never_landed_and_says_so(tmp_path):
    lib = Library(tmp_path / "home", period=0.0)
    playlist.save(lib, lst("a"))
    with pytest.raises(LibraryError, match="played, not loaded"):
        lib.load(PLAYLISTS, "cart")
    assert group_folder(PLAYLISTS, lib.kinds) == "playlists"     # not under patches/


def test_a_file_of_another_kind_or_a_newer_build_is_refused(tmp_path):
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


@pytest.mark.parametrize(("row", "words"), [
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
])
def test_a_bad_row_is_left_out_and_said_and_the_rest_plays(row, words):
    """A file that says `"fade_s": 1e999` must not fade for ever, or hang a cart in `mixing`."""
    doc = {"schema": playlist.SCHEMA, "name": "bad",
           "entries": [row, {"loadable": "good", "dwell_s": 9}]}
    pl = Playlist.from_doc(doc)
    assert [e.loadable for e in pl.entries] == ["good"]
    assert len(pl.skipped) == 1 and pl.skipped[0].startswith("entry 1: ") and words in pl.skipped[0]
    lib = StandInLib(doc)
    p = Playing(StandInMeta(), lib)
    assert p.select("bad")
    assert [w for w in lib.warnings if words in w and "left out entry 1" in w]
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    assert p.meta.off_air.loads == ["good"] and len(lib.warnings) == 1     # said once


def test_it_cannot_write_what_it_will_not_read():
    for bad in ({"dwell_s": math.inf}, {"dwell_s": 0.0}, {"fade_s": 1e999}, {"fade_s": 31.0}):
        with pytest.raises(ValueError, match="must be seconds"):
            Entry("a", **bad)
    with pytest.raises(ValueError, match="names no"):
        Entry("")


def test_a_huge_number_in_a_real_file_is_only_a_row_left_out(tmp_path):
    lib = Library(tmp_path / "home", period=0.0)
    folder = tmp_path / "home" / "playlists"
    folder.mkdir(parents=True)
    (folder / "big.json").write_text('{"schema": "hyperspace.playlist/1", "name": "big", "entries": ['
                                     '{"loadable": "a", "fade_s": 1e999}, {"loadable": "b", "dwell_s": 1' +
                                     "0" * 400 + '}, {"loadable": "c"}]}')
    assert [e.loadable for e in playlist.read(lib, "big").entries] == ["c"]


def test_its_top_fade_is_the_crossfaders_own():
    from hyperspace.deck import Mix, register_xfade
    from hyperspace.params import Registry
    reg = Registry()
    register_xfade(reg, Mix())
    assert reg["output.xfade_s"].hi == playlist.FADE_MAX_S


def test_no_patchs_row_may_press_one_on_this_head_too():
    """The module's docstring says so: true by the group, before any param is made."""
    assert meta_refusal("playlist.next") is not None and is_shared_meta_id("playlist.play")


def test_a_missing_dwell_is_five_minutes():
    assert Playlist.from_doc({"entries": [{"loadable": "a"}]}).entries[0].dwell_s == 300.0


def test_the_library_lists_playlists_as_a_kind_and_never_as_a_module_group(tmp_path):
    lib = Library(tmp_path / "home", period=0.0)
    playlist.save(lib, lst("a"))
    assert PLAYLISTS in lib.kinds
    assert not (tmp_path / "home" / "patches" / "playlists").exists()
    lib.poll(1.0)                                 # the file watch reads the folder, lands nothing
    assert not lib.is_dirty(PLAYLISTS)


def _tool():
    spec = importlib.util.spec_from_file_location("migrate_library_playlist",
                                                  ROOT / "tools" / "migrate_library.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool            # (its dataclasses ask for their module)
    spec.loader.exec_module(tool)
    return tool


def test_library_tool_ignores_playlists(tmp_path):
    tool = _tool()
    root = tmp_path / "library"
    (root / PLAYLISTS).mkdir(parents=True)
    (root / PLAYLISTS / "cart.json").write_text(json.dumps(lst("a").to_doc()))
    assert tool.group_plan(root) == ([], [])


# ------------------------------------------------------------------ an advance

def test_play_lands_the_entry_on_the_deck_off_air_and_fades():
    p, meta, _ = playing("a", "b")
    p.play()
    p.tick(100.0)
    assert meta.decks[1].loads == ["a"] and meta.decks[0].loads == [] and meta.fades == []
    p.tick(100.1)                                 # a frame later: warm is done
    assert meta.fades == [None]                   # `output.xfade_s`, read by the meta controller
    assert p.at == 0


def test_the_next_look_loads_lead_seconds_before_its_fade_and_the_dwell_runs_fade_to_fade():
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


def test_it_wraps_and_runs_on_through_many_advances():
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


def test_fade_seconds_come_from_the_entry_and_zero_is_a_cut():
    p, meta, _ = playing(("a", 5.0, 8.0), ("b", 5.0, 0.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    p.tick(5.0)
    p.tick(5.0)
    assert meta.fades == [8.0, 0.0]


def test_no_guard_a_deck_with_an_open_step_is_written_over():
    """Overrules plan 44 §6's "never written with an open step": the owner, 2026-11-04,
    "it needs no guards against the operator"."""
    p, meta, _ = playing("a")
    assert meta.off_air.undo.open
    p.play()
    p.tick(0.0)
    assert meta.off_air.loads == ["a"]


def test_a_missing_patch_is_skipped_and_said_and_the_next_plays():
    p, meta, lib = playing("gone", "b", gone=("gone",))
    p.play()
    p.tick(0.0)
    assert meta.off_air.loads == ["b"]
    assert any("skipped gone: patch: no patch 'gone'" in w for w in lib.warnings)
    p.tick(0.0)
    assert p.at == 1 and p.on


def test_a_bad_file_is_skipped_too():
    p, meta, lib = playing("bad", "b", broken=("bad",))
    p.play()
    p.tick(0.0)
    assert meta.off_air.loads == ["b"] and any("skipped bad" in w for w in lib.warnings)


def test_every_entry_missing_stays_on_says_once_and_plays_when_they_are_back():
    """Drive offline: an install runs on. It never stops itself."""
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
    meta.gone = ()                                # …and Drive is back
    p.tick(80.0)
    p.tick(80.0)
    assert meta.off_air.loads and len(meta.fades) == 1 and not p.lost
    p.meta.across()
    meta.gone = ("x", "y")                        # lost again: said again
    p.tick(200.0)
    assert len([w for w in lib.warnings if "none of its 2" in w]) == 2


def test_an_empty_list_stays_on_and_plays_when_it_has_something():
    p, meta, lib = playing(("a", 10.0))
    lib.doc = lst().to_doc()
    p.play()
    p.tick(0.0)
    assert p.on and "it has nothing in it" in lib.warnings[-1]
    lib.doc = lst(("a", 10.0)).to_doc()
    p.tick(300.0)
    assert meta.off_air.loads == ["a"]


def test_an_advance_waits_for_a_fade_or_a_fader_between_its_ends():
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


def test_a_hand_across_to_the_look_armed_has_played_it_and_it_moves_on():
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
    assert meta.decks[0].loads == ["b"]           # …and on to the next


def test_step_goes_on_or_back_now():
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


def test_two_quick_steps_back_go_back_two():
    p, meta = _on_b()
    p.step(-1)
    p.step(-1)
    p.tick(2.0)
    assert meta.off_air.loads[-1] == "d"          # b, a, d


def test_two_quick_steps_on_go_on_two():
    p, meta = _on_b()
    p.step(1)
    p.step(1)
    p.tick(2.0)
    assert meta.off_air.loads[-1] == "d"          # b, c, d


def test_a_step_when_a_look_is_armed_fades_to_it_and_a_second_goes_past():
    p, meta = _on_b()
    p.tick(100.0 - LEAD_S + 1.0)                  # c armed
    armed = meta.off_air.loads[-1]
    assert armed == "c"
    count = len(meta.off_air.loads)
    p.step(1)
    p.tick(100.0)
    assert len(meta.off_air.loads) == count and p.at == 2


def test_a_step_while_stopped_moves_where_play_goes_on_from():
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


def test_an_edit_to_the_file_lands_at_the_next_load():
    p, meta, lib = playing(("a", 10.0), ("b", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    lib.doc = lst(("a", 10.0), ("z", 10.0)).to_doc()
    p.tick(10.0 - LEAD_S)
    assert meta.off_air.loads == ["z"]


def test_it_reads_again_by_the_name_it_was_chosen_by_not_the_name_inside():
    """A Drive conflict copy holds the name `cart`: reading by that would swap files."""
    lib = StandInLib(lst(("a", 10.0), ("b", 10.0), name="cart").to_doc())
    p = Playing(StandInMeta(), lib)
    assert p.select("cart (Dan's conflicted copy)")
    p.play()
    p.tick(0.0)
    assert set(lib.asked) == {"cart (Dan's conflicted copy)"}


def test_a_file_that_has_gone_keeps_the_last_list_and_says_so():
    p, meta, lib = playing(("a", 10.0), ("b", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    lib.doc = None
    p.tick(10.0 - LEAD_S)
    assert meta.off_air.loads == ["b"] and any("as it last read" in w for w in lib.warnings)


def test_stop_stops_and_play_goes_on():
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


def test_play_with_nothing_chosen_says_so():
    lib = StandInLib()
    p = Playing(StandInMeta(), lib)
    p.play()
    assert not p.on and "choose one" in lib.warnings[-1]
    assert not p.select("nothing here") and lib.warnings[-1] == "no playlist nothing here"


def test_the_warm_draw_is_waited_for_and_a_look_that_will_not_draw_is_skipped():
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


# ------------------------------------------------------------------ the real fader


# ------------------------------------------------------------------ what it is not

def _source() -> ast.Module:
    return ast.parse(Path(playlist.__file__).read_text())


def test_an_advance_is_one_mix_pass():
    """No second fade road, no draw and no worker: it asks `MetaController.crossfade` and
    `Fade`'s warm draw, and imports nothing that could do either itself (DQ8)."""
    tree = _source()
    imports = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level}
    imports |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert imports == {"library", "math"}
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    for road in ("xfade", "timed", "TimedFade", "mix_pass", "_write_fader", "draw", "draw_outputs",
                 "dreamer", "dream", "lend", "Renderer", "Thread", "follow_fader"):
        assert road not in names, road


def test_it_is_a_watched_module_after_the_library():
    assert hotreload.MODULES.index("library") < hotreload.MODULES.index("playlist")


# ------------------------------------------------------------------ the real decks (D6b)


# ------------------------------------------------------------------ the popup (D6b)

def test_the_playlist_is_no_section_of_the_pane():
    """A playlist is the meta controller's (row 858): no pane chip, no menu row. Its
    `PAGE_KEYS` slot stays, so saved bindings keep their indices; it shows the selection."""
    assert "playlist" not in ui_pane.KEYS and "playlist" not in ui_pane.TABS
    assert ui_pane.section_of("playlist") == ui_pane.SELECTION
    assert "playlist" in PAGE_KEYS


def test_the_chip_opens_the_popup_and_it_works(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        r.panel.page = PAGE_KEYS.index("graph")
        d = _tall_driver(r, monkeypatch)
        meta = StandInMeta()
        p = r.panel.playing = Playing(meta, r.panel.library)
        playlist.register(r.reg, p)
        playlist.save(r.panel.library, Playlist("A long name for a cart", [
            Entry("a-loadable-patch-with-rather-a-long-name", 300.0), Entry("party/b", 60.0)]))
        assert p.select("A long name for a cart")
        assert ui_playlist.label(p) == "playlist: A long name for a…"
        d.run(d.wait(2))
        st = _st(r)
        assert "playlist.pick" not in d.rects                  # shut until the chip is clicked
        d.run(d.click("graph.playlist", frames=3), d.wait(2))
        x0, y0, x1, y1 = st["playlist_rect"]
        assert x1 - x0 == pytest.approx(ui_playlist.WIDTH)
        chip = d.rects["graph.playlist"]
        assert y0 >= chip[3] and x0 == pytest.approx(chip[0])  # under its chip, never over it
        mine = {k: v for k, v in d.rects.items() if k.startswith(("playlist.", "chip.playlist."))}
        assert {"playlist.pick", "chip.playlist.play", "playlist.out.1"} <= set(mine)
        for k, (a0, b0, a1, b1) in mine.items():                # nothing passes the popup's edge
            assert x0 - 1 <= a0 and a1 <= x1 + 1 and y0 - 1 <= b0 and b1 <= y1 + 1, k
        d.run(d.click("chip.playlist.play", frames=3))
        assert p.on and r.reg["playlist.play"].get()
        d.run(d.click("playlist.out.1", frames=3))
        assert [e.loadable for e in p.playlist.entries] == ["a-loadable-patch-with-rather-a-long-name"]
        assert [e.loadable for e in playlist.read(r.panel.library, p.playlist.name).entries] == [
            "a-loadable-patch-with-rather-a-long-name"]
        d.run(d.move("playlist.next", frames=2))
        assert ui_pane.where(r.panel) == ui_playlist.UNDER      # ⌘Z here: no stack (row 709)
        d.run(d.click("playlist.next", frames=3))
        d.run(d.click("chip.playlist.play", frames=3))
        assert not p.on


def test_a_new_list_named_like_one_there_empties_nothing(tmp_path):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        p = r.panel.playing = Playing(StandInMeta(), lib)
        playlist.save(lib, lst("a"))
        ui_playlist._new(r.panel, p, {"name": "CART!"})    # its slug is cart's
        assert playlist.read(lib, "cart").entries[0].loadable == "a"
        assert "already a list called CART!" in lib.warning
        st = {"name": "second"}
        ui_playlist._new(r.panel, p, st)
        assert p.playlist.name == "second" and st["name"] == "" and p.key == "second"


def _real_list(tmp_path, *entries):
    """A real library and a `Playing` on a list of `entries`, over stand-in decks."""
    lib = Library(tmp_path / "home", period=0.0)
    playlist.save(lib, lst(*entries))
    p = Playing(StandInMeta(), lib)
    assert p.select("cart")
    return p, lib


def _on_air(p, k):
    """Entry `k` on air, the next loaded nowhere yet."""
    p.at, p.next, p.on = k, k + 1, True


def test_removing_an_entry_before_the_place_keeps_the_place(tmp_path):
    p, _lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0), ("c", 10.0))
    _on_air(p, 1)                                  # b on air, c next
    assert p.remove(0, "a")
    assert p.playlist.entries[p.at].loadable == "b"
    assert p.playlist.entries[p.next % 2].loadable == "c"


def test_removing_an_entry_keeps_what_is_armed_and_says_the_right_one(tmp_path):
    p, lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0), ("c", 77.0, 3.0), ("d", 5.0, 1.0))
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


def test_removing_what_is_on_air_or_armed_lets_it_go(tmp_path):
    p, _lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0), ("c", 10.0))
    _on_air(p, 1)
    assert p.remove(1, "b")
    assert p.at is None and p.playlist.entries[p.next].loadable == "c"
    p, _lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0), ("c", 10.0))
    p.on, p.next = True, 1
    p.tick(0.0)
    assert p.armed.loadable == "b"
    assert p.remove(1, "b")
    assert p.armed is None and p.playlist.entries[p.next].loadable == "c"


def test_a_save_from_the_other_mac_keeps_the_place_too():
    p, meta, lib = playing(("a", 10.0), ("b", 10.0), ("c", 10.0))
    p.play()
    p.tick(0.0)
    p.tick(0.0)
    meta.across()
    assert p.at == 0
    lib.doc = lst(("new", 10.0), ("a", 10.0), ("b", 10.0), ("c", 10.0)).to_doc()
    p.tick(10.0 - LEAD_S)
    assert meta.off_air.loads == ["b"] and p.playlist.entries[p.at].loadable == "a"


def test_an_edit_is_over_the_file_as_it_is_now(tmp_path):
    """The other Mac's save stands, and a row that moved is found by what it is."""
    p, lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0))
    path = lib.path_of(PLAYLISTS, "cart")
    path.write_text(json.dumps(lst(("theirs", 10.0), ("a", 10.0), ("b", 10.0)).to_doc()))
    lib._docs.pop(path, None)
    assert p.remove(0, "a")                        # the panel still shows a at row 0
    assert [e.loadable for e in playlist.read(lib, "cart").entries] == ["theirs", "b"]
    assert [e.loadable for e in p.playlist.entries] == ["theirs", "b"]


def test_a_row_gone_from_the_file_is_said_and_nothing_changes(tmp_path):
    p, lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0))
    path = lib.path_of(PLAYLISTS, "cart")
    path.write_text(json.dumps(lst(("b", 10.0)).to_doc()))
    lib._docs.pop(path, None)
    assert not p.remove(0, "a")
    assert "a is no longer in the file" in lib.warning
    assert [e.loadable for e in playlist.read(lib, "cart").entries] == ["b"]


def test_a_refused_save_leaves_memory_as_the_disk_has_it(tmp_path, monkeypatch):
    p, lib = _real_list(tmp_path, ("a", 10.0), ("b", 10.0))

    def refuse(*_a, **_k):
        raise LibraryError("the library is not there")
    monkeypatch.setattr(lib, "save_playlist", refuse)
    assert not p.remove(0, "a")
    assert [e.loadable for e in p.playlist.entries] == ["a", "b"]
    assert "the library is not there" in lib.warning


@pytest.mark.parametrize(("typed", "landed"), [(math.inf, playlist.MAX_DWELL_S), (1e39, playlist.MAX_DWELL_S),
                                               (0.0, playlist.MIN_DWELL_S), (math.nan, playlist.MIN_DWELL_S),
                                               (42.0, 42.0)])
def test_a_typed_dwell_is_brought_into_range_and_the_line_can_say_it(tmp_path, typed, landed):
    p, lib = _real_list(tmp_path, ("a", 10.0))
    assert p.set_dwell(0, "a", typed)
    assert playlist.read(lib, "cart").entries[0].dwell_s == landed
    p.on, p.at, p.fade_at, p.last = True, 0, p.playlist.entries[0].dwell_s, 0.0
    assert ui_playlist.where(p)                    # no OverflowError in the panel's draw


def test_an_edit_in_the_section_stays_in_the_file_it_was_chosen_from(tmp_path):
    """A conflict copy holds the name inside its twin's: read and written by its own key."""
    lib = Library(tmp_path / "home", period=0.0)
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


def test_the_section_says_when_nothing_will_play():
    p, _meta, _lib = playing(("x", 20.0), gone=("x",))
    p.play()
    p.tick(0.0)
    assert p.on and "nothing will play now" in ui_playlist.where(p) and "0:20" in ui_playlist.where(p)


def test_the_section_says_where_it_has_got_to():
    lib = StandInLib(lst(("a", 300.0), ("b", 10.0)).to_doc())
    p = Playing(StandInMeta(), lib)
    p.select("cart")
    assert ui_playlist.where(p) == "cart: stopped · 2 entries"
    p.play()
    assert ui_playlist.where(p) == "cart: starting"
    p.tick(0.0)
    p.tick(0.0)
    p.tick(55.0)
    assert ui_playlist.where(p) == "cart: 1 of 2, a · next in 4:05"


# ------------------------------------------------------------------ a cart left running (D6b)

@pytest.mark.parametrize("samples", [0, 4])
def test_a_scene_target_lets_go_of_all_it_made(samples):
    """Row 709. The colour renderbuffer was never kept, so never released: one a fade's rest,
    10–15 MB each on the Mac, a leak since 2026-09 that a playlist's fades made a cart's end."""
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


def test_a_dwell_typed_and_then_the_popup_dismissed_is_kept(tmp_path, monkeypatch):
    """Review of #445: a click outside shuts the popup before the dwell field can
    report it was left, so the typed value is kept pending and written as it shuts."""
    with build_rig(tmp_path) as r:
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
