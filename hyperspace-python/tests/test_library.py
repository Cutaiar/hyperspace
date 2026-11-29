"""The loadable patch & project library: files, dirty state, live edits.

Every test builds its library on tmp_path (or points HYPERSPACE_HOME at
one) — nothing here may touch ~/Hyperspace.
"""

import json
import os
from types import SimpleNamespace

import pytest
from conftest import (
    opened_last,
)

from hyperspace import config, library, params, patches, routing
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.bands import BANDS
from hyperspace.control import SCENES, SCENES_DIR, Control
from hyperspace.library import Library, LibraryError, migrate_doc, scene_doc, slug
from hyperspace.loadable import LoadedPatch
from hyperspace.params import build_registry
from hyperspace.routing import Bindings as _Bindings
from hyperspace.routing import Router as _Router
from hyperspace.view import ViewState

_clock = [1_000_000_000.0]


def touch(path):
    """Bump a file's mtime past anything the watcher has seen."""
    _clock[0] += 2
    os.utime(path, (_clock[0], _clock[0]))


def edit(path, fn):
    doc = json.loads(path.read_text())
    fn(doc)
    path.write_text(json.dumps(doc))
    touch(path)


def make(home, show: str | None = None):
    """A library over `home`, the registry attached and a loader: the home
    opens `show` last when one is named, else whatever it marks."""
    if show:
        opened_last(home, show)
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    view = ViewState()
    lib = Library(home, period=0.0)
    reg = build_registry(view, control, audio, lib.install)
    lib.attach(reg)
    loaded_patch = LoadedPatch(lib, reg, _Router(reg, _Bindings()))    # the bank's loader, as app.py builds it
    return SimpleNamespace(lib=lib, reg=reg, view=view, control=control, chain=chain,
                           loaded_patch=loaded_patch)


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def band(home, *names: str) -> None:
    """The band scenes `names` (code data since the library went one-tier,
    hyperspace/scenes/band/) as band presets of the user's in `home` —
    what the strip's list held while the build shipped them."""
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    for name in names:
        doc = scene_doc(SCENES_DIR / f"{slug(name)}.json")
        (home / "patches" / "band" / f"{slug(name)}.json").write_text(json.dumps(doc))


# ---------------------------------------------------------------- home

def test_home_resolves_env_then_default(monkeypatch, tmp_path):
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "lib"))
    assert library.home() == tmp_path / "lib"
    monkeypatch.delenv("HYPERSPACE_HOME")
    assert library.home() == library.DEFAULT_HOME.expanduser()


def test_first_run_migrates_working_directory_files(tmp_path, monkeypatch, capsys):
    cwd, home = tmp_path / "cwd", tmp_path / "home"
    cwd.mkdir()
    (cwd / "config.toml").write_text('[midi]\nport = "X"\n')
    (cwd / "midi_map.json").write_text('{"version": 1, "bindings": []}')
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    cfg = config.load()
    assert cfg["midi"]["port"] == "X"
    assert cfg["midi"]["map"] == str(home / "midi_map.json")   # resolved into the home
    assert (home / "config.toml").read_text() == (cwd / "config.toml").read_text()
    assert (cwd / "config.toml").exists()                       # originals stay
    err = capsys.readouterr().err
    assert "config.toml" in err and "midi_map.json" in err
    # second run: nothing to do, nothing said (migrate itself; ensure_home is memoised)
    assert library.migrate(home, cwd) == []
    library.ensure_home(home, cwd)
    assert capsys.readouterr().err == ""


def test_config_explicit_path_keeps_working(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("[output]\nbg = 0.5\n")
    cfg = config.load(p)
    assert cfg["output"]["bg"] == 0.5 and cfg["midi"]["enabled"] is True
    assert cfg["midi"]["map"] == str(tmp_path / "midi_map.json")


# ---------------------------------------------------------------- files

def test_the_band_scenes_ship_in_the_package():
    """Nothing of the library ships with the app (one tier, 2026-10-28);
    the analyzer's eleven scenes do, as code data under
    hyperspace/scenes/band/, read by control.py without a library."""
    names = {json.loads(p.read_text())["name"] for p in SCENES_DIR.glob("*.json")}
    assert names == set(SCENES)
    doc = json.loads((SCENES_DIR / "balanced.json").read_text())
    assert doc["schema"] == "hyperspace.patch/3" and doc["group"] == "band"
    # (plan 50: read as a patch of the band group, through the one ladder)
    assert scene_doc(SCENES_DIR / "balanced.json") == patches.forward(doc)
    assert patches.forward(doc)["schema"] == "hyperspace.patch/3"     # (plan 89)
    with pytest.raises(LibraryError, match="no scene file"):
        scene_doc(SCENES_DIR / "no-such.json")
    # the analyzer contract: a layout next to the flat band.{i}.* values
    assert [b["curve"] for b in doc["layout"]["bands"]] == ["rect"] * 6
    assert doc["layout"]["bands"][0]["f"] == pytest.approx((20 * 60) ** 0.5)
    assert doc["layout"]["bands"][0]["q"] == pytest.approx((20 * 60) ** 0.5 / 40)
    assert doc["values"]["band.1.atk"] == 0.015
    # plan 11 (A1): the layout carries the band names, so a load keeps them
    assert [b["name"] for b in doc["layout"]["bands"]] == [b.id for b in BANDS]


def test_slug():
    assert slug("Kick & Sizzle") == "kick-sizzle"
    assert slug("  Slow Bass / Fast Air ") == "slow-bass-fast-air"
    assert slug("***") == "untitled"


def test_macros_are_patch_state(rig, tmp_path):
    """Plan 13 WP1 / WP2: the macros are performance state. A loadable patch
    carries them and a project (the meta controller) does not; the module strips
    still list no `macro` group (a macro's meaning is its subscribers,
    which live in the loadable patch). The live table keeps them too until plan
    13 WP5 (test_routing)."""
    lib, reg = rig.lib, rig.reg
    assert "macro" not in lib.groups() and "view" in lib.groups()
    m = reg["macro.2"]
    m.set_value(0.3)
    lib.install.save_slot(0)
    assert lib.read("loadable", lib.install.bank[0])["values"]["macro.2"] == pytest.approx(0.3)
    m.set_value(0.7)
    assert lib.is_dirty("loadable")                   # the loaded patch tracks it
    lib.install.load_slot(0)
    assert m.value == pytest.approx(0.3)             # the loadable patch brought it back
    path = lib.install.save("Show")
    doc = json.loads(path.read_text())
    assert "macro.2" not in doc["tuning"] and "values" not in doc
    assert "macro" not in doc["modules"]
    m.set_value(0.1)
    assert not lib.install.is_dirty()                # not the meta controller's


# ---------------------------------------------------------------- loadable patches

def test_load_fills_missing_ids_from_the_default_loadable(rig, tmp_path):
    lib = rig.lib
    band(tmp_path, "Balanced", "Kick & Sizzle")
    (tmp_path / "patches" / "band" / "sparse.json").write_text(json.dumps({
        "schema": "hyperspace.preset/1", "group": "band", "name": "Sparse",
        "values": {"band.3.atk": 0.9, "band.9.atk": 1.0},
    }))
    lib.load("band", "Kick & Sizzle")
    assert rig.chain.params[0].fn == 12
    missing = lib.load("band", "Sparse")
    assert missing == ["band.9.atk"] and "band.9.atk" in lib.warning
    assert rig.chain.params[3].atk == 0.9
    assert rig.chain.params[0].fn == 1               # Balanced, not Kick & Sizzle
    assert lib.current("band") == "Sparse" and not lib.is_dirty("band")


def test_dirty_save_as_overwrite_reset(rig, tmp_path):
    lib, reg = rig.lib, rig.reg
    assert lib.current("view") is None and not lib.is_dirty("view")
    reg["view.bright"].set_value(2.0)
    assert lib.is_dirty("view")
    path = lib.save_as("view", "Loud One")
    assert path == tmp_path / "patches" / "view" / "loud-one.json"
    assert lib.current("view") == "Loud One" and not lib.is_dirty("view")
    assert lib.list("view") == ["Loud One"]
    doc = json.loads(path.read_text())
    assert doc["group"] == "view" and doc["values"]["view.bright"] == 2.0
    assert set(doc["values"]) == {p.id for p in reg.group("view") if p.persist}

    reg["view.shape"].set(9)
    assert lib.is_dirty("view")
    assert lib.overwrite("view") == path
    assert not lib.is_dirty("view")
    assert json.loads(path.read_text())["values"]["view.shape"] == 9

    assert lib.reset("view") is None                 # view has no default preset: fresh
    assert rig.view.bright == 1.0 and rig.view.shape == 3
    assert lib.current("view") is None
    # band resets to Balanced by name (DEFAULT_NAMES) when the library holds one
    reg["band.0.atk"].set(0.7)
    assert lib.reset("band") is None and rig.chain.params[0].atk == 0.25
    band(tmp_path, "Balanced")
    reg["band.0.atk"].set(0.7)
    assert lib.reset("band") == "Balanced"
    assert rig.chain.params[0].atk == 0.25 and lib.current("band") == "Balanced"
    reg["band.0.atk"].set(0.7)
    assert lib.overwrite("band") == tmp_path / "patches" / "band" / "balanced.json"
    assert json.loads((tmp_path / "patches" / "band" / "balanced.json").read_text())["values"]["band.0.atk"] == 0.7


def test_a_band_preset_saved_from_the_strip_carries_its_layout(rig, tmp_path):
    """Audit A2: save_as fills the group's `extra` from its hook, so an
    eight-band preset restores eight bands — names included — onto a
    six-band analyzer instead of six and two missing ids."""
    lib, reg, control, chain = rig.lib, rig.reg, rig.control, rig.chain
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})
    control.add_band()
    control.add_band()
    chain.set_band(6, name="HIGH")
    reg["band.7.atk"].set_value(0.333)
    assert chain.n == 8
    path = lib.save_as("band", "Eight")
    doc = json.loads(path.read_text())
    assert len(doc["layout"]["bands"]) == 8 and doc["layout"]["bands"][6]["name"] == "HIGH"
    assert "band.7.atk" in doc["values"]
    assert lib.overwrite("band") == path             # the save chip takes the same road
    assert len(json.loads(path.read_text())["layout"]["bands"]) == 8

    other = make(tmp_path)                            # a fresh six-band rig, same home
    other.lib.on_layout("band", other.control.apply_layout)
    assert other.chain.n == 6
    assert other.lib.load("band", "Eight") == []      # nothing missing
    assert other.chain.n == 8 and other.chain.band_names[6] == "HIGH"
    assert other.chain.params[7].atk == chain.params[7].atk
    assert other.lib.current("band") == "Eight" and not other.lib.is_dirty("band")


def test_a_projects_inline_band_copy_carries_the_layout(rig, tmp_path):
    """Code review of PR #44 (A2): every band document the library writes
    is built by Library.document, so a band preset that has no file when
    the project is saved is copied inline with its layout. (Applying a
    module's layout on project load is a separate, older gap: Install._apply
    never ran the layout hook; filed for plan 11's library sweep.)"""
    lib, control, chain = rig.lib, rig.control, rig.chain
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})
    control.add_band()
    chain.set_band(6, name="HIGH")
    lib.save_as("band", "Gone")
    (tmp_path / "patches" / "band" / "gone.json").unlink()        # current, but no file anywhere
    lib._sync(tmp_path / "patches" / "band" / "gone.json")
    assert lib.current("band") == "Gone" and lib.path_of("band", "Gone") is None
    lib.install.save("P")
    inline = json.loads((tmp_path / "installs" / "p.json").read_text())["modules"]["band"]
    assert inline["name"] == "Gone" and "schema" not in inline and "group" not in inline
    assert [b.get("name") for b in inline["layout"]["bands"]][6] == "HIGH"
    assert len(inline["layout"]["bands"]) == 7 and "band.6.atk" in inline["values"]


def test_delete_and_rename(rig, tmp_path):
    """Audit L5: `rename` had no caller and went; delete deletes any file
    (False only when there is no such loadable patch). Plan 19 WP4 brings a rename
    back with a caller (the preset list), for the loadable patches' group — and
    plan 40 the patches' (`RENAMABLE`): a module preset is named by shows
    and scenes."""
    lib = rig.lib
    lib.save_as("camera", "Wide")
    assert lib.list("camera") == ["Wide"] and lib.current("camera") == "Wide"
    with pytest.raises(LibraryError, match="only a loadable patch can be renamed"):
        lib.rename("camera", "Wide", "Tall")
    assert library.RENAMABLE == ("loadable", "patches")
    assert not lib.delete("band", "Percussive")             # no such loadable patch
    assert not lib.delete("camera", "never was")
    assert lib.delete("camera", "Wide")
    assert lib.list("camera") == [] and lib.current("camera") is None


def test_a_group_registered_after_attach_has_a_default_too(rig):
    """Audit L6: the overlay's output.* registered after attach(), so reset
    and the dirty dot ignored them until a loadable patch saved them. Now a group's
    fresh values are adopted the first time anyone asks about it."""
    lib, reg = rig.lib, rig.reg
    late = SimpleNamespace(alpha=1.0)
    reg.continuous("late.alpha", "Alpha", lambda: late.alpha,
                   lambda v: setattr(late, "alpha", v), lo=0.0, hi=1.0, group="late")
    assert not lib.is_dirty("late")
    reg["late.alpha"].set_value(0.25)
    assert lib.is_dirty("late")
    assert lib.reset("late") is None and late.alpha == 1.0 and not lib.is_dirty("late")
    reg["late.alpha"].set_value(0.5)
    lib.install.new()                                  # a fresh project: fresh values everywhere
    assert late.alpha == 1.0


def test_the_home_is_ensured_once_per_process(tmp_path, monkeypatch):
    """Audit L5: config.load and Library() both ensure the home; the
    working-directory migration scan runs once."""
    home = tmp_path / "once"
    calls = []
    real = library.migrate
    monkeypatch.setattr(library, "migrate", lambda root, cwd=None: calls.append(root) or real(root, cwd))
    library.ensure_home(home)
    library.ensure_home(home)
    Library(home)
    assert calls == [home]


def test_a_project_restores_a_modules_layout(rig, tmp_path):
    """Audit L8: a project saved on eight bands comes back with eight —
    `Install._apply` takes the same road a strip load does, layout first."""
    lib, control, chain = rig.lib, rig.control, rig.chain
    band(tmp_path, "Balanced")
    lib.on_layout("band", control.apply_layout)
    lib.extra("band", lambda: {"layout": chain.layout()})      # six bands: the fresh layout
    control.add_band()
    control.add_band()
    chain.set_band(7, name="TOP")
    lib.save_as("band", "Eight")                         # by name in the library…
    p = lib.install.save("Wide")
    lib.load("band", "Balanced")
    assert chain.n == 6
    assert lib.install.load("Wide") == []
    assert chain.n == 8 and chain.band_names[7] == "TOP" and lib.current("band") == "Eight"
    assert not lib.is_dirty("band")
    # an edit saved with the project comes back as an edit — dirty against
    # "Eight" — and the band the layout made has its build value as fresh
    rig.reg["band.7.atk"].set_value(0.9)
    edited = chain.params[7].atk                         # as detented by the taper
    lib.install.save("Wide")
    lib.load("band", "Balanced")
    lib.install.load("Wide")
    assert chain.params[7].atk == edited and lib.is_dirty("band")
    assert lib.defaults("band")["band.7.atk"] != edited
    # a new project goes back to the layout the app started with
    lib.install.new()
    assert chain.n == 6 and lib.current("band") is None         # a blank show: no module
    # …and the module as an inline copy, when its file is gone
    lib.install.load("Wide")
    (tmp_path / "patches" / "band" / "eight.json").unlink()
    lib._sync(tmp_path / "patches" / "band" / "eight.json")
    lib.install.save("Wide")
    lib.load("band", "Balanced")
    assert chain.n == 6
    assert lib.install.load(p) == []
    assert chain.n == 8 and chain.band_names[7] == "TOP"


# --------------------------------------------------------- document kinds


def test_next_prev_cycle_by_name(rig, tmp_path):
    lib = rig.lib
    band(tmp_path, "Balanced", "Kick & Sizzle", "Percussive")
    names = lib.list("band")
    assert names == ["Balanced", "Kick & Sizzle", "Percussive"]
    assert lib.next("band") == names[0]
    assert lib.next("band") == names[1]
    assert lib.prev("band") == names[0]
    assert lib.prev("band") == names[-1]              # wraps
    assert lib.next("view") is None                   # nothing to cycle


def test_layout_hook_runs_before_values(rig, tmp_path):
    band(tmp_path, "Kick & Sizzle")
    seen = []
    rig.lib.on_layout("band", lambda layout: seen.append((len(layout["bands"]),
                                                          rig.chain.params[0].fn)))
    rig.lib.load("band", "Kick & Sizzle")
    assert seen == [(6, 1)]                           # six bands; values not yet applied


def test_bad_files_are_reported_not_fatal(rig, tmp_path):
    lib = rig.lib
    d = tmp_path / "patches" / "view"
    d.mkdir(parents=True)
    (d / "broken.json").write_text("{not json")
    (d / "future.json").write_text(json.dumps({"schema": "hyperspace.preset/11", "name": "F",
                                               "group": "view", "values": {}}))
    (d / "other.json").write_text(json.dumps({"schema": "hyperspace.preset/1", "name": "O",
                                              "group": "camera", "values": {}}))
    assert lib.list("view") == ["broken", "F", "O"]  # listed by name, or by file
    with pytest.raises(LibraryError, match="broken.json"):
        lib.load("view", "broken")
    with pytest.raises(LibraryError, match="newer"):
        lib.load("view", "F")
    with pytest.raises(LibraryError, match="a patch of the camera group, not a patch of the view"):
        lib.load("view", "O")
    with pytest.raises(LibraryError, match="no patch"):
        lib.load("view", "nope")


def test_schema_migration_table():
    """The shows' ladder (plan 50: the only one `migrate_doc` serves — a
    loadable patch's is `graphmigrate.forward`, a fragment's `patches.forward`)."""
    with pytest.raises(LibraryError, match="no schema"):
        migrate_doc({}, "hyperspace.project")
    with pytest.raises(LibraryError, match="not a hyperspace.project"):
        migrate_doc({"schema": "hyperspace.preset/1"}, "hyperspace.project")
    with pytest.raises(LibraryError, match="no ladder for hyperspace.preset"):
        migrate_doc({"schema": "hyperspace.preset/1"}, "hyperspace.preset")
    assert set(library.CURRENT) == {"hyperspace.project"}
    library.MIGRATIONS[("hyperspace.project", 0)] = lambda d: {"schema": d["schema"], "v": 1}
    library.MIGRATIONS[("hyperspace.project", 1)] = lambda d: {**d, "w": 2}
    try:
        out = migrate_doc({"schema": "hyperspace.project/0"}, "hyperspace.project")
        assert out["schema"] == "hyperspace.project/3" and out["v"] == 1 and out["w"] == 2
    finally:
        del library.MIGRATIONS[("hyperspace.project", 0)]
        del library.MIGRATIONS[("hyperspace.project", 1)]
    with pytest.raises(LibraryError, match="no migration"):
        migrate_doc({"schema": "hyperspace.project/0"}, "hyperspace.project")


# ---------------------------------------------------------------- projects


def test_project_unknown_ids_and_a_short_bank(rig, tmp_path):
    p = tmp_path / "installs" / "odd.json"
    p.write_text(json.dumps({"schema": "hyperspace.project/2", "name": "Odd",
                             "session": {"master.gain": 2.0, "warp.core": 1},
                             "bank": ["ONE"]}))
    assert rig.lib.install.load("odd") == ["warp.core"]
    assert rig.chain.gain == 2.0
    # a short bank is padded with empty slots; nothing is seeded any more
    assert rig.lib.install.bank == ["ONE"] + [None] * (library.SLOTS - 1)
    assert rig.lib.install.name == "Odd" and rig.lib.install.path == p


# ---------------------------------------------------------------- live editing

def test_editing_the_loaded_loadable_reflects_in_the_app(rig, tmp_path):
    lib = rig.lib
    assert not lib.poll(now=1.0)                      # quiet tree
    path = lib.save_as("view", "Live")
    assert not lib.poll(now=2.0)                      # our own write is not an edit
    edit(path, lambda d: d["values"].__setitem__("view.bright", 3.0))
    assert lib.poll(now=3.0)
    assert rig.view.bright == 3.0 and "view/Live" in lib.status
    # a file for a loadable patch that is not loaded changes nothing but the listing
    other = tmp_path / "patches" / "view" / "other.json"
    other.write_text(json.dumps({"schema": "hyperspace.preset/1", "group": "view",
                                 "name": "Other", "values": {"view.bright": 0.1}}))
    touch(other)
    assert lib.poll(now=4.0)
    assert rig.view.bright == 3.0 and lib.list("view") == ["Live", "Other"]
    # a half-written save is reported and the last good state stays
    path.write_text("{")
    touch(path)
    assert not lib.poll(now=5.0)
    assert "live.json" in lib.error and rig.view.bright == 3.0
    edit(other, lambda d: d.__setitem__("name", "Renamed"))
    assert lib.poll(now=6.0)
    assert lib.list("view") == ["live", "Renamed"] and lib.error == ""   # still broken: by file


def test_editing_the_open_project_reloads_it(rig, tmp_path):
    lib = rig.lib
    p = lib.install.save("Set")
    lib.poll(now=1.0)
    rig.view.shape = 3                                 # the performance, the loadable patch's
    edit(p, lambda d: (d["tuning"].__setitem__("master.gain", 4.0),
                       d["bank"].__setitem__(0, "RENAMED")))
    assert lib.poll(now=2.0)
    assert rig.chain.gain == 4.0 and lib.install.bank[0] == "RENAMED"
    assert rig.view.shape == 3                         # an edit re-reads; no startup load


def test_a_band_presets_normalisation_switch_round_trips(rig):
    """Audit A10: `band.{i}.norm` is a persisted scene setting, never a
    performer's — saved with a band preset, restored by it, not ownable."""
    lib, reg, chain = rig.lib, rig.reg, rig.chain
    assert not reg["band.3.norm"].modulatable and reg["band.3.norm"].persist
    assert reg["band.sel.norm"].alias
    reg["band.3.norm"].set(1)
    assert chain.params[3].norm == 1
    path = lib.save_as("band", "Manual mid")
    assert json.loads(path.read_text())["values"]["band.3.norm"] == 1
    reg["band.3.norm"].set(0)
    assert lib.load("band", "Manual mid") == []
    assert chain.params[3].norm == 1


# ------------------------------------------------ plan 15 WP1: the trash

def trash(home, group) -> list:
    # (plan 50: a group's patches sit under patches/<group>/, and so in the trash)
    d = home / library.TRASH / (group if group in ("loadable", "installs", "patches")
                                else f"patches/{group}")
    return sorted(d.iterdir()) if d.is_dir() else []


def test_a_delete_keeps_the_file_in_the_trash_or_does_not_delete(rig, tmp_path, monkeypatch,
                                                                 capsys):
    """A delete copies the file to the trash first; when the copy cannot
    be made the delete is refused (`LibraryError`, which the strip shows)
    and the file stays."""
    lib = rig.lib
    path = lib.save_as("camera", "Wide")
    body = path.read_bytes()
    assert lib.delete("camera", "Wide") and not path.exists()
    (kept,) = trash(tmp_path, "camera")
    assert kept.read_bytes() == body and lib.list("camera") == []
    assert not lib.delete("band", "Percussive") and trash(tmp_path, "band") == []   # no such
    # the copy fails (the trash is a file, say): nothing is deleted
    path = lib.save_as("camera", "Tall")
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    (blocked / library.TRASH).write_text("not a folder")
    assert library.to_trash(path, blocked) is None
    assert "not copied to the trash" in capsys.readouterr().err
    monkeypatch.setattr(library, "to_trash", lambda path, root, origin=None: None)
    with pytest.raises(LibraryError, match="not deleted"):
        lib.delete("camera", "Tall")
    assert path.exists() and lib.list("camera") == ["Tall"] and lib.current("camera") == "Tall"


def test_a_save_that_changes_nothing_trashes_nothing(rig, tmp_path):
    """Fork 6 (b): Save on an unchanged loadable patch leaves the trash alone."""
    lib, reg = rig.lib, rig.reg
    lib.save_as("view", "Same")
    for _ in range(3):
        lib.overwrite("view")
        lib.save_as("view", "Same")
    assert trash(tmp_path, "view") == [] and not (tmp_path / library.TRASH).exists()
    rig.loaded_patch.save_as("LOOK")
    rig.loaded_patch.save_as("LOOK")
    assert not (tmp_path / library.TRASH).exists()
    reg["view.bright"].set_value(1.5)
    lib.overwrite("view")
    assert len(trash(tmp_path, "view")) == 1


def test_two_trashings_in_one_second_do_not_collide(rig, tmp_path, monkeypatch):
    """A name taken in the same second gets -2, -3, …; the copy is made
    exclusively, so nothing in the trash is ever overwritten."""
    monkeypatch.setattr(library.time, "strftime", lambda fmt, *a: "20261004-120000")
    src = tmp_path / "view" / "x.json"
    src.parent.mkdir(parents=True)
    made = []
    for k in range(4):
        src.write_text(f"version {k}")
        made.append(library.to_trash(src, tmp_path))
    assert [p.name for p in made] == ["x.20261004-120000.json", "x.20261004-120000-2.json",
                                      "x.20261004-120000-3.json", "x.20261004-120000-4.json"]
    assert [p.read_text() for p in made] == [f"version {k}" for k in range(4)]
    assert all(p.parent == tmp_path / library.TRASH / "view" for p in made)
    assert library.to_trash(tmp_path / "view" / "gone.json", tmp_path) is None   # no source


def test_the_trash_is_no_group_and_is_never_watched(rig, tmp_path):
    """`trash` is listed as no group, its files as no loadable patches, and the file
    watch never sees them: editing or adding a trashed file re-applies
    nothing."""
    lib, reg = rig.lib, rig.reg
    path = lib.save_as("view", "Keeper")
    reg["view.bright"].set_value(2.0)
    lib.overwrite("view")
    (kept,) = trash(tmp_path, "view")
    assert library.TRASH not in lib.groups() and "view" in lib.groups()
    assert lib.list("view") == ["Keeper"] and lib.list(library.TRASH) == []
    assert lib.path_of("view", kept.stem) is None
    lib.poll(now=1.0)
    assert not any(library.TRASH in p.parts for p in lib._mtimes)
    edit(kept, lambda d: d["values"].update({"view.bright": 9.0}))
    (kept.parent / "keeper.json").write_text(kept.read_text())     # a look-alike in the trash
    assert lib.poll(now=2.0) is False
    assert reg["view.bright"].value == 2.0 and lib.current("view") == "Keeper"
    assert json.loads(path.read_text())["values"]["view.bright"] == 2.0


# ------------------------------------------- plan 15 WP4: save-as's name and slot

def test_next_name_counts_on_from_a_trailing_number():
    """`next_name(base, taken)`: the first "<stem> <n>" whose slug is free.
    A base ending in a number after a stem counts on from it; any other
    base is its own stem and starts at 2; no base is PRESET, from 1."""
    nn = library.next_name
    assert nn("TRIP", set()) == "TRIP 2"
    assert nn("TRIP 2", set()) == "TRIP 3"
    assert nn("TRIP 2", {"trip-3"}) == "TRIP 4"                # a gap is skipped…
    assert nn("TRIP", {"trip-2", "trip-3", "trip-5"}) == "TRIP 4"
    assert nn("TRIP 2", {"trip-2"}) == "TRIP 3"                # …and the base's own number never reused
    assert nn("2001", set()) == "2001 2"                       # a number alone is a name
    assert nn("2001 2", set()) == "2001 3"
    assert nn("BIG BLUE WAVE", set()) == "BIG BLUE WAVE 2"
    assert nn("BIG BLUE WAVE 9", set()) == "BIG BLUE WAVE 10"
    assert nn("TRIP2", set()) == "TRIP2 2"                     # no space: not a count
    assert nn("TRIP  7", set()) == "TRIP 8"                    # any whitespace before it is
    assert nn("ACID (2)", set()) == "ACID (2) 2"
    for none in (None, "", "   "):
        assert nn(none, set()) == "PATCH 1"
    assert nn(None, {"patch-1", "patch-2"}) == "PATCH 3"
    # `taken` is slugs: a name that differs only in case or punctuation is taken
    assert nn("Trip", {slug("TRIP 2")}) == "Trip 3"
    assert nn("TRIP", {"trip-2"}) != nn("TRIP", set())


# ------------------------------------------- plan 19 WP1: a bank of twenty-four


def test_the_bank_is_twenty_four_and_the_f_keys_eight(tmp_path):
    """One size for the bank, one for the F-keys: `library.SLOTS` slots,
    the first `F_KEYS` of them a function key's — the number `routing` and
    `params` hold too (neither may import `library`)."""
    assert library.SLOTS == 24
    assert library.F_KEYS == 8 == routing.F_KEYS == params.F_KEYS
    assert len(make(tmp_path).lib.install.bank) == 24
    assert len(library.Install(SimpleNamespace()).bank) == 24
    assert [library.slot_key(k) for k in (0, 7, 8, 11, 23)] == ["F1", "F8", "slot 9", "slot 12",
                                                                 "slot 24"]


def test_a_bank_is_written_as_far_as_its_last_filled_slot():
    """`bank_doc`: trailing empty slots left off, never fewer than eight
    entries, and a hole before a far slot kept — so slot k is entry k."""
    doc = library.bank_doc
    assert doc([None] * 24) == [None] * 8
    assert doc(["A", None, "C"] + [None] * 21) == ["A", None, "C"] + [None] * 5
    assert doc(["A"] * 8 + [None] * 16) == ["A"] * 8
    assert doc(["A"] * 8 + [None, None, "K"] + [None] * 13) == ["A"] * 8 + [None, None, "K"]
    assert doc(["A"] * 24) == ["A"] * 24
    assert doc(["A", "B"]) == ["A", "B"] + [None] * 6       # a short list is padded to eight
    bank = ["A"] * 8 + [None] * 16
    assert doc(bank) is not bank and len(bank) == 24        # a copy: the bank is not cut


# ------------------------------------------- plan 19 WP4: rename, the trash


# ------------------------------------------- the stick spring's knobs (2026-10-29)

def _bare(home):
    """A library over an empty home with the desk's shared meta params — the
    pad's feel among them (routing._register_pad_feel, through the Router)."""
    chain = Analyzer(Analyser())
    lib = Library(home, period=0.0)
    reg = build_registry(ViewState(), Control(chain), SimpleNamespace(chain=chain), lib.install)
    table = _Bindings()
    _Router(reg, table)
    lib.attach(reg)
    return lib, table


def spring_baks(show):
    return sorted(show.parent.glob(f"{show.name}.bak-v{library.SPRING_BACKUP}*"))


def test_an_old_shows_stick_spring_opens_as_it_was_and_is_kept_before_a_save_drops_it(tmp_path):
    """A show saved before the stick spring's knobs became duration and
    bounce holds `desk.pad.hz` / `.damp`: it opens with no unknown ids and
    the same spring, and the first save keeps the old file beside it,
    `<file>.bak-v2-spring`, before writing today's ids — once. No backup,
    no write."""
    lib, table = _bare(tmp_path)
    pr = lib.install
    pr.save("old")
    show = pr.path
    doc = json.loads(show.read_text())
    doc = {**doc, "schema": "hyperspace.project/3", "session": doc.pop("tuning")}
    for k in ("desk.pad.duration", "desk.pad.bounce"):
        doc["session"].pop(k)
    doc["session"].update({"desk.pad.hz": 4.0, "desk.pad.damp": 0.3, "desk.pad.feel": 2})
    show.write_text(json.dumps(doc))
    old = show.read_bytes()
    lib.warning = ""
    assert pr.load(show) == [] and lib.warning == ""
    m = table.pad_feel
    assert m.mode == "spring" and (m.hz, m.damp) == pytest.approx((4.0, 0.3))
    assert not pr.is_dirty() and show.read_bytes() == old    # opening rewrites nothing
    # no backup, no write
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(routing, "backup", lambda path, schema: None)
        with pytest.raises(LibraryError, match="no backup of the show"):
            pr.save()
    assert show.read_bytes() == old and spring_baks(show) == []
    pr.save()
    assert [p.read_bytes() for p in spring_baks(show)] == [old]
    session = json.loads(show.read_text())["tuning"]
    assert "desk.pad.hz" not in session and "desk.pad.damp" not in session
    assert (session["desk.pad.duration"], session["desk.pad.bounce"]) == pytest.approx((0.25, 0.7))
    pr.save()                                                 # today's file on disk: no second copy
    assert len(spring_baks(show)) == 1
