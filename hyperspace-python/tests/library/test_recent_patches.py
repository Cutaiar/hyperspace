"""This Mac's recent loadable patches: every load by name and every save is the newest, a
rename and a move carry a name along, and a launch opens the latest where the Mac asks."""

import pytest

from hyperspace import library, machinestore
from hyperspace.library import (
    LAUNCH,
    LAUNCH_LATEST,
    LAUNCH_SCREEN,
    LAUNCH_STARTUP,
    LOADABLE,
    RECENT,
    Library,
    LibraryError,
)

from ._2 import make, make_shared


def _kept(home) -> dict:
    return machinestore.read(home, machinestore.LIBRARY)


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def test_a_load_and_a_save_are_each_the_newest_and_a_module_preset_is_none(rig, tmp_path):
    lib = rig.lib
    assert lib.recent() == [] and RECENT not in _kept(tmp_path)
    for name in ("ALPHA", "party/BETA", "GAMMA"):
        rig.loaded_patch.save_as(name)
    assert lib.recent() == ["GAMMA", "party/BETA", "ALPHA"]
    rig.loaded_patch.load("ALPHA")
    assert lib.recent() == ["ALPHA", "GAMMA", "party/BETA"]         # once, at the front
    lib.overwrite(LOADABLE)
    lib.save_as("view", "Wide")
    lib.load("view", "Wide")
    assert lib.recent() == ["ALPHA", "GAMMA", "party/BETA"]
    assert _kept(tmp_path)[RECENT] == ["ALPHA", "GAMMA", "party/BETA"]


def test_filled_the_rest_of_the_library_follows_by_the_file_written_last(rig, tmp_path):
    import os
    lib = rig.lib
    paths = {n: rig.loaded_patch.save_as(n) for n in ("OLD", "party/NEW", "MID")}
    for k, n in enumerate(("OLD", "MID", "party/NEW")):
        os.utime(paths[n], (1_000_000 + k, 1_000_000 + k))
    machinestore.write(tmp_path, machinestore.LIBRARY, {RECENT: []})   # a Mac that loaded none
    assert lib.recent() == [] and lib.recent(fill=True) == ["party/NEW", "MID", "OLD"]
    rig.loaded_patch.load("OLD")
    assert lib.recent() == ["OLD"] and lib.recent(fill=True) == ["OLD", "party/NEW", "MID"]
    lib.launch = LAUNCH_LATEST                                      # the latest is never a filled one
    lib.keep_recent([])
    lib.meta_state.startup = "MID"
    assert lib.meta_state.load_launch() is True and lib.current(LOADABLE) == "MID"


def test_only_the_last_few_are_kept(rig):
    for k in range(library.RECENT_KEPT + 3):
        rig.loaded_patch.save_as(f"N{k:02d}")
    got = rig.lib.recent()
    assert len(got) == library.RECENT_KEPT and got[0] == f"N{library.RECENT_KEPT + 2:02d}"
    assert "N02" not in got and "N03" in got


def test_a_rename_and_a_move_carry_the_name_and_a_trashed_patch_is_not_listed(rig):
    lib = rig.lib
    for name in ("ALPHA", "BETA", "GAMMA"):
        rig.loaded_patch.save_as(name)
    lib.rename(LOADABLE, "BETA", "DELTA")
    assert lib.recent() == ["GAMMA", "DELTA", "ALPHA"]
    lib.make_folder("", "party")
    lib.move("ALPHA", "party")
    assert lib.recent() == ["GAMMA", "DELTA", "party/ALPHA"]
    lib.delete(LOADABLE, "DELTA")
    assert lib.recent() == ["GAMMA", "party/ALPHA"]
    assert "DELTA" in lib.recent_held()                             # back if it is restored


def test_the_recent_patches_are_this_macs_not_the_shared_librarys(tmp_path):
    shared, home = tmp_path / "drive", tmp_path / "home"
    shared.mkdir(), home.mkdir()
    r = make_shared(shared, home)
    r.loaded_patch.save_as("ALPHA")
    assert _kept(home)[RECENT] == ["ALPHA"] and not (shared / machinestore.FILE).exists()


def test_what_a_launch_opens_is_kept_on_this_mac_and_read_at_the_next_launch(tmp_path):
    shared, home = tmp_path / "drive", tmp_path / "home"
    shared.mkdir(), home.mkdir()
    lib = Library(shared, machine=home, period=0.0)
    assert lib.launch == LAUNCH_STARTUP and LAUNCH not in _kept(home)
    assert lib.set_launch(LAUNCH_SCREEN) == LAUNCH_SCREEN and lib.launch == LAUNCH_SCREEN
    assert _kept(home)[LAUNCH] == "screen" and not (shared / machinestore.FILE).exists()
    assert Library(shared, machine=home, period=0.0).launch == LAUNCH_SCREEN
    with pytest.raises(LibraryError, match="one of startup, latest, screen"):
        lib.set_launch("newest")
    assert lib.launch == LAUNCH_SCREEN and _kept(home)[LAUNCH] == "screen"
    machinestore.write(home, machinestore.LIBRARY, {LAUNCH: "newest"})   # words it does not know
    assert Library(shared, machine=home, period=0.0).launch == LAUNCH_STARTUP


def test_a_launch_opens_the_latest_where_the_mac_asks_else_the_startup_patch(rig):
    lib = rig.lib
    for name in ("HOME", "ALPHA", "BETA"):
        rig.loaded_patch.save_as(name)
    lib.meta_state.startup = "HOME"
    held = lib.recent_held()
    assert lib.meta_state.load_launch() is True
    assert lib.current(LOADABLE) == "HOME"
    assert lib.recent_held() == held                                # a launch's load is no recent
    lib.launch = LAUNCH_LATEST
    assert lib.meta_state.load_launch() is True
    assert lib.current(LOADABLE) == "BETA" and lib.recent_held() == held


def test_the_latest_that_will_not_load_gives_way_to_the_one_before_then_the_startup(rig):
    lib = rig.lib
    for name in ("HOME", "ALPHA", "BETA"):
        rig.loaded_patch.save_as(name)
    lib.meta_state.startup = "HOME"
    lib.launch = LAUNCH_LATEST
    lib.path_of(LOADABLE, "BETA").write_text("{ not json")
    lib._sync()
    assert lib.meta_state.load_launch() is True
    assert lib.current(LOADABLE) == "ALPHA" and lib.error == ""
    lib.keep_recent(["gone"])
    assert lib.meta_state.load_launch() is True and lib.current(LOADABLE) == "HOME"
    lib.keep_recent([])
    lib.meta_state.startup = None
    assert lib.meta_state.load_launch() is None                        # the host's default patch
