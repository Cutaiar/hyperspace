"""config.toml seeds the shared device list once per Mac, a config.toml that did not read seeds
nothing, and a controller's on or off is each Mac's own, kept in its `devices.here.json`."""

import json
from types import SimpleNamespace

import pytest
from support.devicelist import LISTED, XBOX, on_disk, roles, toml

from devices._13 import LIST, broken, lands, macs, opened  # noqa: F401
from hyperspace import config, devicelist, devices, ui_players
from hyperspace.deck import MetaController
from hyperspace.devicelist import COPY, FILE, HERE, DeviceList
from hyperspace.pads import models
from hyperspace.players import Players


def _config_toml_is_read_once_and_then_says_nothing(macs):  # noqa: F811
    root, one, _ = macs
    cfg = toml(one, LISTED.format(root=root))
    opened(cfg, one)
    assert roles(on_disk(root)) == ["pad", "launch"]
    assert {e["role"]: e["enabled"] for e in config.devices(cfg)} == {"pad": True, "launch": True}
    assert any("made from" in n for n in cfg["notes"])
    # an edit to config.toml afterwards lands nowhere, and is told so
    cfg = toml(one, LISTED.format(root=root) + '\n[[devices]]\nrole = "later"\nkind = "gamepad"\n')
    opened(cfg, one)
    assert roles(on_disk(root)) == ["pad", "launch"]
    assert [e["role"] for e in config.devices(cfg)] == ["pad", "launch"]
    assert any("is not read" in n for n in cfg["notes"])


def _config_toml_disagreeing_later_is_said_and_the_board_stands(macs):  # noqa: F811
    root, one, _ = macs
    opened(toml(one, f'[library]\npath = "{root}"\n'), one)
    cfg = toml(one, f'[library]\npath = "{root}"\n[hands]\nenabled = false\n')
    opened(cfg, one)
    assert not any("leap" in n and "otherwise" in n for n in cfg["notes"]), "it agrees"
    (one / HERE).write_text(json.dumps({"schema": devicelist.HERE_SCHEMA, "on": {"leap": True}}))
    cfg = toml(one, f'[library]\npath = "{root}"\n[hands]\nenabled = false\n')
    opened(cfg, one)
    assert any("leap" in n and "otherwise" in n for n in cfg["notes"])
    assert next(e for e in config.devices(cfg) if e["role"] == "leap")["enabled"] is True


def _the_seed_is_held_as_it_was_written_and_a_bad_entry_stays_out(macs):  # noqa: F811
    root, one, _ = macs
    cfg = toml(one, LISTED.format(root=root) + '\nlight = "#00ff00"\n[[devices]]\nrole = "no:colon"\nkind = "gamepad"\n')
    opened(cfg, one)
    assert on_disk(root) == [{"role": "pad", "kind": "gamepad"},
                             {"role": "launch", "kind": "midi", "profile": "generic",
                              "port": "Launch Control", "light": "#00ff00"}]


SEEDS = [_config_toml_is_read_once_and_then_says_nothing,
         _config_toml_disagreeing_later_is_said_and_the_board_stands,
         _the_seed_is_held_as_it_was_written_and_a_bad_entry_stays_out]


@pytest.mark.parametrize("scenario", SEEDS, ids=lambda f: f.__name__.strip("_"))
def test_config_toml_seeds_the_list_once_and_then_says_nothing(macs, scenario):  # noqa: F811
    scenario(macs)


def _the_other_mac_adds_only_what_the_list_lacks_and_only_once(macs):  # noqa: F811
    root, one, two = macs
    opened(toml(one, LISTED.format(root=root)), one)
    second = LISTED.format(root=root).replace('"Launch Control"', '"Other"') + (
        '\n[[devices]]\nrole = "joy"\nkind = "gamepad"\ncontroller = "joycon-l"\n')
    cfg = toml(two, second)
    opened(cfg, two)
    got = on_disk(root)
    assert roles(got) == ["pad", "launch", "joy"]
    assert next(e for e in got if e["role"] == "launch")["port"] == "Launch Control", "the file's stands"
    assert any("says otherwise of launch" in n for n in cfg["notes"])
    assert (two / COPY).exists() and (two / HERE).exists()
    # it was read once on this Mac: gone from the list by hand, it stays gone
    lands(root, [e for e in got if e["role"] != "joy"])
    opened(toml(two, second), two)
    assert roles(on_disk(root)) == ["pad", "launch"]


def _a_second_mac_on_the_old_tables_adds_what_it_said_and_no_defaults(macs):  # noqa: F811
    root, _, two = macs
    lands(root, [{"role": "edge", "kind": "gamepad", "controller": "edge"}])
    cfg = toml(two, f'[library]\npath = "{root}"\n[midi]\nprofile = "generic"\nport = "Box"\n')
    opened(cfg, two)
    got = roles(on_disk(root))
    assert "generic" in got, "what its table said"
    assert "pad" not in got and "leap" not in got, "a default isn't saying anything"


@pytest.mark.parametrize("scenario", [_the_other_mac_adds_only_what_the_list_lacks_and_only_once,
                                      _a_second_mac_on_the_old_tables_adds_what_it_said_and_no_defaults],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_second_mac_adds_only_what_the_list_lacks_and_no_defaults(macs, scenario):  # noqa: F811
    scenario(macs)


def _a_config_that_did_not_read_seeds_nothing_and_spends_nothing(macs):  # noqa: F811
    root, home, _ = macs
    broken_text = LISTED.format(root=root).replace('[library]\npath = "', '[library\npath = "')
    cfg = toml(home, broken_text)
    assert cfg.get("error") and "device_seed" not in cfg
    # (it can't read [library] path either, so give it the library as the home's: the worst case)
    cfg["library"]["path"] = str(root)
    store = opened(cfg, home)
    assert "didn't read" in store.said and any("didn't read" in n for n in cfg["notes"])
    assert not (root / FILE).exists(), "defaults aren't written for both Macs"
    assert not (home / HERE).exists(), "and the read isn't spent"
    # the typo fixed: its list is read after all
    opened(toml(home, LISTED.format(root=root)), home)
    assert roles(on_disk(root)) == ["pad", "launch"]
    assert (home / HERE).exists()


def _a_config_that_did_not_read_starts_on_the_list_there_is(macs):  # noqa: F811
    root, home, _ = macs
    lands(root, LIST)
    cfg = toml(home, "[library")
    cfg["library"]["path"] = str(root)
    store = opened(cfg, home)
    assert store.raw == LIST and [e["role"] for e in config.devices(cfg)] == roles(LIST)


def _an_adopt_with_a_config_that_did_not_read_makes_no_file_of_defaults(macs):  # noqa: F811
    root, home, _ = macs
    store = broken(root, home)
    assert store.adopt(XBOX) == "xbox"
    store.sync()
    assert not (root / FILE).exists(), "third pass: it would bring pad and apc40 for both Macs"
    assert "xbox" in roles(store.raw) and "didn't read" in store.said, "it stands for this run"
    # the typo fixed: this Mac's own list, and the adopt
    opened(toml(home, LISTED.format(root=root)), home)
    assert roles(on_disk(root)) == ["pad", "launch", "xbox"]
    assert (home / HERE).exists()


def _an_adopt_survives_two_launches_that_did_not_read(macs):  # noqa: F811
    root, home, _ = macs
    first = broken(root, home)
    first.adopt(XBOX)
    first.sync()        # (that launch's own file down, as a quit leaves it)
    store = broken(root, home)
    store.sync()
    assert "xbox" in roles(store.raw) and "pad" in roles(store.raw)
    assert not (root / FILE).exists()
    opened(toml(home, LISTED.format(root=root)), home)
    assert roles(on_disk(root)) == ["pad", "launch", "xbox"]


def _an_old_tables_seed_is_not_lost_to_a_broken_launchs_copy(macs):  # noqa: F811
    root, home, _ = macs
    broken(root, home).sync()
    text = f'[library]\npath = "{root}"\n[midi]\nprofile = "generic"\nport = "Box"\n'
    opened(toml(home, text), home)
    assert "generic" in roles(on_disk(root))


def _an_adopt_with_a_config_that_did_not_read_lands_in_a_list_that_is_there(macs):  # noqa: F811
    root, home, _ = macs
    lands(root, LIST)
    store = broken(root, home)
    store.adopt(XBOX)
    store.sync()
    assert roles(on_disk(root)) == [*roles(LIST), "xbox"], "no defaults to bring: it's the file's list"
    assert "didn't read" in store.said


def _on_or_off_with_a_config_that_did_not_read_spends_no_read(macs):  # noqa: F811
    """The file is the mark of that read, so the chip stands for the run alone."""
    root, home, _ = macs
    store = broken(root, home)
    store.set_here("leap", True)
    assert store.is_on("leap")
    store.close()
    assert not (home / HERE).exists()
    opened(toml(home, LISTED.format(root=root)), home)
    assert roles(on_disk(root)) == ["pad", "launch"], "config.toml's list is read after all"


BROKEN = [_a_config_that_did_not_read_seeds_nothing_and_spends_nothing,
          _a_config_that_did_not_read_starts_on_the_list_there_is,
          _an_adopt_with_a_config_that_did_not_read_makes_no_file_of_defaults,
          _an_adopt_survives_two_launches_that_did_not_read,
          _an_old_tables_seed_is_not_lost_to_a_broken_launchs_copy,
          _an_adopt_with_a_config_that_did_not_read_lands_in_a_list_that_is_there,
          _on_or_off_with_a_config_that_did_not_read_spends_no_read]


@pytest.mark.parametrize("scenario", BROKEN, ids=lambda f: f.__name__.strip("_"))
def test_a_config_that_did_not_read_seeds_nothing_and_spends_nothing(macs, scenario):  # noqa: F811
    scenario(macs)


def _on_or_off_is_each_macs_whatever_the_list_says(macs):  # noqa: F811
    root, one, two = macs
    cfg = toml(one, f'[library]\npath = "{root}"\n')
    a = opened(cfg, one)
    assert not next(e for e in config.devices(cfg) if e["role"] == "leap")["enabled"]
    cfg = toml(two, f'[library]\npath = "{root}"\n[hands]\nenabled = true\n')
    b = opened(cfg, two)
    assert next(e for e in config.devices(cfg) if e["role"] == "leap")["enabled"], "B has a Leap"
    assert not a.is_on("leap") and b.is_on("leap")
    assert next(e for e in on_disk(root) if e["role"] == "leap")["enabled"] is False, "the file didn't move"


def _the_board_is_the_door_and_it_outlives_a_restart(macs):  # noqa: F811
    root, one, _ = macs
    cfg = toml(one, f'[library]\npath = "{root}"\n')
    store = opened(cfg, one)
    before = (root / FILE).read_text()
    store.set_here("leap", True)
    assert next(e for e in store.checked()[0] if e["role"] == "leap")["enabled"] is True
    store.sync()
    assert (root / FILE).read_text() == before, "on this Mac alone"
    cfg = toml(one, f'[library]\npath = "{root}"\n')
    opened(cfg, one)
    assert next(e for e in config.devices(cfg) if e["role"] == "leap")["enabled"] is True


def _on_or_off_at_a_quit_is_saved_too(macs):  # noqa: F811
    root, home, _ = macs
    store = opened(toml(home, f'[library]\npath = "{root}"\n'), home)
    store.set_here("leap", True)
    store.close()
    assert json.loads((home / HERE).read_text())["on"]["leap"] is True


@pytest.mark.parametrize("scenario", [_on_or_off_is_each_macs_whatever_the_list_says,
                                      _the_board_is_the_door_and_it_outlives_a_restart,
                                      _on_or_off_at_a_quit_is_saved_too],
                         ids=lambda f: f.__name__.strip("_"))
def test_on_or_off_is_each_macs_and_outlives_a_restart(macs, scenario):  # noqa: F811
    scenario(macs)


def test_plugging_a_controller_in_adopts_nothing_until_it_is_dragged_to_a_player(macs, tmp_path, monkeypatch):  # noqa: F811
    root, home, _ = macs
    lands(root, [])
    store = DeviceList(root, home, seed=[])
    store.sync()
    monkeypatch.setattr("hyperspace.deck.meta_stack", lambda first, moves=None: SimpleNamespace())
    monkeypatch.setattr("hyperspace.deck.undos.install_meta", lambda u: None)
    meta = MetaController(SimpleNamespace(name="one", undo=SimpleNamespace()),
                          SimpleNamespace(name="two", undo=SimpleNamespace()),
                          Players.load(tmp_path))
    ctx = devices.Context(players=meta.players)
    regs = devices.DeviceRegistry(store.checked()[0], ctx, store=store)
    panel = SimpleNamespace(meta=meta, devices=regs)
    hub = SimpleNamespace(readers={}, held={})
    ctx.pads = SimpleNamespace(taken={}, hub=hub)
    assert ui_players.loose(panel) == []
    before = (root / FILE).read_text()
    # a controller appears: it waits in the tray, and nothing is listed
    hub.readers["a"] = SimpleNamespace(name="DualSense", model=models.MODELS["dualsense"])
    tray = ui_players.loose(panel)
    assert [h.role for h in tray] == ["DualSense"]
    regs.watch()
    store.sync()
    assert (root / FILE).read_text() == before and on_disk(root) == [] and store.raw == []
    # dragged to a player: it is adopted, with a role, and that player holds it
    ui_players.adopt(panel, tray[0], 2)
    store.sync()
    role = roles(on_disk(root))[0]
    assert roles(on_disk(root)) == [role] and roles(store.raw) == [role]
    assert on_disk(root)[0]["kind"] == "gamepad"
    assert meta.players.player_of(role).number == 2
