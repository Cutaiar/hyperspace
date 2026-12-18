"""No disk on the frame thread: every touch of the shared folder is on a worker of its own, so a
stalled or unmounted drive stalls nothing the show draws, and a quit writes this Mac's own files."""

import itertools

import pytest
from support.devicelist import LISTED, XBOX, on_disk, roles, toml

from devices._13 import (
    EDGE,
    LIST,
    WAIT_S,
    BusyHome,
    Clock,
    Stalled,
    broken,
    frames,
    homes,
    lands,
    looked,
    macs,  # noqa: F401
    opened,
)
from hyperspace import devicelist, devices
from hyperspace.devicelist import COPY, FILE, HERE, DeviceList


def test_a_stalled_drive_never_touches_the_frame_thread(macs, monkeypatch):  # noqa: F811
    root, home, _ = macs
    lands(root, LIST)
    monkeypatch.setattr(devicelist, "LAUNCH_S", 0.05)
    clock = Clock()
    disk = Stalled(monkeypatch, root, home)
    store = DeviceList(root, home, seed=LIST, clock=clock)
    assert "isn't answering" in store.said, "the launch went on, with its first read still out"
    assert disk.touched.wait(WAIT_S)
    frames(store, clock, disk)
    assert disk.on_frame == []
    assert disk.touches == 1, "one cycle out at a time, however long it takes"
    assert roles(store.raw)[-1] == "xbox", "the adopt stands"
    assert store._local.wait(WAIT_S)
    assert "xbox" in (home / COPY).read_text(), "and this Mac's own file isn't held up"
    disk.free.set()
    store.sync()
    assert "xbox" in roles(on_disk(root))
    assert store.said == ""


def test_a_launch_that_gave_up_on_the_first_read_takes_the_file_when_it_answers(macs, monkeypatch):  # noqa: F811
    root, home, _ = macs
    lands(root, [*LIST, EDGE])
    monkeypatch.setattr(devicelist, "LAUNCH_S", 0.05)
    disk = Stalled(monkeypatch, root, home)
    store = DeviceList(root, home, seed=LIST)
    assert store.raw == LIST
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(), store=store)
    disk.free.set()
    store.sync()
    assert reg.watch()
    assert "edge" in [d.role for d in reg]


def test_an_unmounted_library_starts_on_the_last_copy_or_seed_and_creates_nothing(tmp_path):
    # no folder, no copy: this Mac's seed, said, and nothing made
    seeded = tmp_path / "seeded"
    seeded.mkdir()
    root, home = seeded / "Drive", seeded / "home"
    home.mkdir()
    notes: list[str] = []
    store = DeviceList(root, home, seed=LIST, listed=True, notes=notes)
    assert store.raw == LIST and not root.exists()
    assert "isn't there" in store.said and "this Mac's config" in store.said
    assert any("isn't there" in n for n in notes)
    # the folder gone after a launch that saw a list: the last copy
    last = tmp_path / "last"
    last.mkdir()
    root, home, _ = homes(last)
    lands(root, LIST)
    DeviceList(root, home, seed=[]).sync()
    (root / FILE).unlink()
    root.rmdir()
    store = DeviceList(root, home, seed=[{"role": "other", "kind": "gamepad"}])
    assert store.raw == LIST
    assert "last list" in store.said and not root.exists()
    # the drive going mid-run leaves the list as it is, and says so
    mid = tmp_path / "mid"
    mid.mkdir()
    root, home, _ = homes(mid)
    store = DeviceList(root, home, seed=LIST)
    (root / FILE).unlink()
    root.rmdir()
    assert not looked(store)
    assert store.raw == LIST and "isn't there" in store.said


def _an_adopt_with_no_drive_stands_survives_a_restart_and_lands_when_it_is_back(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()
    store = DeviceList(root, home, seed=LIST)
    assert store.adopt(XBOX) == "xbox"
    assert roles(store.raw)[-1] == "xbox" and not root.exists()
    assert not looked(store), "still not there"
    assert store.said
    again = DeviceList(root, home, seed=LIST)
    assert roles(again.raw)[-1] == "xbox", "kept in this Mac's copy"
    # the Drive mounts, with the other Mac's list in it, and no restart
    root.mkdir()
    lands(root, [*LIST, EDGE])
    assert looked(again)
    assert roles(on_disk(root)) == [*roles(LIST), "edge", "xbox"]
    assert again.said == "" and roles(again.raw) == [*roles(LIST), "edge", "xbox"]


def _an_adopt_stays_an_adopt_across_a_restart(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()
    store = DeviceList(root, home, seed=[])
    store.adopt(XBOX)
    store.sync()
    again = DeviceList(root, home, seed=[])
    root.mkdir()
    lands(root, [{"role": "xbox", "kind": "midi", "profile": "generic", "port": "Other"}])
    again.sync()
    assert roles(on_disk(root)) == ["xbox", "xbox-2"], "a different controller: it takes a free name"


def _a_seed_entry_stays_a_seed_across_a_restart_with_no_drive(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()
    seed = [{"role": "pad", "kind": "gamepad", "controller": "edge"}]
    DeviceList(root, home, seed=seed, listed=True).sync()
    again = DeviceList(root, home, seed=seed, listed=True)
    root.mkdir()
    lands(root, [{"role": "pad", "kind": "gamepad", "controller": "any"}])
    again.sync()
    assert roles(on_disk(root)) == ["pad"], "the file's stands: no pad-2 for a seed"


def _this_macs_seed_still_reaches_the_list_after_a_first_launch_with_no_drive(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()
    DeviceList(root, home, seed=[{"role": "mine", "kind": "gamepad"}], listed=True).sync()
    root.mkdir()
    lands(root, LIST)
    store = DeviceList(root, home, seed=[{"role": "mine", "kind": "gamepad"}], listed=True)
    store.sync()
    assert roles(store.raw) == [*roles(LIST), "mine"]
    assert roles(on_disk(root)) == [*roles(LIST), "mine"]


ADOPTS = [_an_adopt_with_no_drive_stands_survives_a_restart_and_lands_when_it_is_back,
          _an_adopt_stays_an_adopt_across_a_restart,
          _a_seed_entry_stays_a_seed_across_a_restart_with_no_drive,
          _this_macs_seed_still_reaches_the_list_after_a_first_launch_with_no_drive]


@pytest.mark.parametrize("scenario", ADOPTS, ids=lambda f: f.__name__.strip("_"))
def test_an_adopt_made_with_no_drive_lands_when_it_returns(tmp_path, scenario):
    scenario(tmp_path)


def test_what_fails_is_tried_less_and_less_often(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()
    clock = Clock()
    store = DeviceList(root, home, seed=[], clock=clock)
    store.adopt(XBOX)
    given = []
    real = store._give
    store._give = lambda: (given.append(clock.t), real())
    assert store._shared.wait(WAIT_S)
    for _ in range(600):
        clock.t += 0.5
        store.look()
        assert store._shared.wait(WAIT_S)
    gaps = [b - a for a, b in itertools.pairwise(given)]
    assert len(given) < 25, "five minutes unmounted: not 600 tries"
    assert gaps[-1] <= devicelist.RETRY_MAX_S + 1 and gaps[-1] > gaps[0]
    root.mkdir()
    clock.t += devicelist.RETRY_MAX_S + 1
    store.look()
    store.sync()
    assert roles(on_disk(root)) == ["xbox"], "and it still lands"


def _a_quit_saves_an_adopt_itself_though_the_home_is_busy(bound, macs, monkeypatch, capsys):  # noqa: F811
    """A config that didn't read and no list: the adopt lives only in the copy. The
    worker's write is stuck, and `close` doesn't lean on it, however short its bound."""
    root, home, _ = macs
    monkeypatch.setattr(devicelist, "CLOSE_S", bound)
    store = broken(root, home)
    busy = BusyHome(monkeypatch)
    store.adopt(XBOX)
    assert busy.reached.wait(WAIT_S)
    store.close()
    assert not busy.gate.is_set()
    assert "xbox" in (home / COPY).read_text(), "written by the quit itself"
    busy.gate.set()
    assert store._local.wait(WAIT_S)
    assert "xbox" in (home / COPY).read_text(), "and the stuck write doesn't land over it"
    assert "xbox" in roles(broken(root, home).raw), "so the next launch has it"
    opened(toml(home, LISTED.format(root=root)), home)
    assert roles(on_disk(root)) == ["pad", "launch", "xbox"]


def _a_quit_says_when_it_could_not_save(macs, monkeypatch, capsys):  # noqa: F811
    root, home, _ = macs
    store = broken(root, home)
    store.adopt(XBOX)
    assert store._local.wait(WAIT_S)
    real = devicelist._put

    def refused(path, text, tmp=None, **more):
        if path.name == COPY:
            raise OSError("disk full")
        real(path, text, tmp, **more)
    monkeypatch.setattr(devicelist, "_put", refused)
    store.close()
    assert "not saved at quit (disk full)" in capsys.readouterr().err
    assert any("not saved at quit" in n for n in store.notes)


def _a_quit_with_the_library_in_the_home_writes_the_file(macs, monkeypatch, capsys):  # noqa: F811
    """No copy to hold it, so what's unwritten goes to the file itself."""
    _, home, _ = macs
    store = DeviceList(home, home, seed=LIST)
    busy = BusyHome(monkeypatch)
    store.adopt(XBOX)
    assert busy.reached.wait(WAIT_S)
    store.close()
    assert "xbox" in roles(on_disk(home))
    busy.gate.set()


QUITS = [pytest.param(lambda *a: _a_quit_saves_an_adopt_itself_though_the_home_is_busy(devicelist.CLOSE_S, *a),
                      id="saves_an_adopt_itself_within_its_bound"),
         pytest.param(lambda *a: _a_quit_saves_an_adopt_itself_though_the_home_is_busy(0.0, *a),
                      id="saves_an_adopt_itself_with_no_bound"),
         pytest.param(_a_quit_says_when_it_could_not_save, id="says_when_it_could_not_save"),
         pytest.param(_a_quit_with_the_library_in_the_home_writes_the_file, id="library_in_the_home")]


@pytest.mark.slow
@pytest.mark.parametrize("scenario", QUITS)
def test_quit_writes_this_macs_files_and_says_if_one_could_not_be_saved(macs, monkeypatch, capsys, scenario):  # noqa: F811
    scenario(macs, monkeypatch, capsys)


def test_this_macs_own_files_stay_in_its_home(macs):  # noqa: F811
    root, home, _ = macs
    DeviceList(root, home, seed=LIST).sync()
    DeviceList(root, home, seed=LIST).sync()        # (a relaunch adds nothing)
    assert sorted(p.name for p in home.iterdir()) == sorted([COPY, HERE])
    assert sorted(p.name for p in root.iterdir()) == [FILE]


def test_a_stalled_drive_is_said_on_the_board_after_stall_s(macs, monkeypatch):  # noqa: F811
    root, home, _ = macs
    lands(root, LIST)
    monkeypatch.setattr(devicelist, "LAUNCH_S", 0.05)
    clock = Clock()
    disk = Stalled(monkeypatch, root, home)
    store = DeviceList(root, home, seed=LIST, clock=clock)
    # the launch came back with the worker still out on the stalled folder, saying so
    assert disk.touched.wait(WAIT_S) and not disk.free.is_set()
    assert "isn't answering: controllers from" in store.said
    launched = store.said
    # the player board shows `store.said`: nothing new before STALL_S has passed
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(), store=store)
    clock.t += devicelist.STALL_S - 0.5
    store.look()
    assert reg.store.said == launched
    clock.t += 1.0
    store.look()
    assert "isn't answering: controllers as they are" in reg.store.said
    assert any("isn't answering" in n for n in store.notes)
    disk.free.set()
    store.sync()
    assert store.said == ""

