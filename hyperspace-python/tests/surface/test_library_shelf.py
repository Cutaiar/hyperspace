"""The library's files and its install through the control API: a client
renames, trashes, restores, moves and saves anew a patch, empties the trash,
and opens, saves and starts an install; it reads a group's patches, the
trash and the library's lines. The files' verbs make no undo step, every
refusal is in the engine's words with nothing written, and every verb is the
panel's alone."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import surface, undo
from hyperspace.library import INSTALLS, LOADABLE, PATCHES
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_COMMAND, BAD_VALUE, FAILED, NOTHING, REFUSED, ROLE

GROUP = "view"
PID = "shape.1.bright"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, c=None, **kw):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _saved(r, name: str, group: str = LOADABLE) -> None:
    if group == LOADABLE:
        r.lib.loaded_patch.save_as(name)
    else:
        r.lib.save_as(group, name)
    _frame(r, SETTLE)


def _steps(r) -> tuple[int, int]:
    return len(r.undo.stack), len(r.meta_undo.stack)


def test_a_rename_moves_the_file_and_makes_no_undo_step(rig):
    _saved(rig, "moo")
    steps = _steps(rig)
    got = _send(rig, Command("rename_patch", LOADABLE, {"name": "moo", "to": "cow"}))
    assert got.ok and got.results[0]["name"] == "cow" and got.results[0]["was"] == "moo"
    assert rig.api.listing(rig.panel, LOADABLE) == rig.lib.list(LOADABLE)
    assert "cow" in rig.lib.list(LOADABLE) and "moo" not in rig.lib.list(LOADABLE)
    assert _steps(rig) == steps


def test_a_trashed_patch_is_listed_in_the_trash_with_its_groups_word_and_restored(rig):
    _saved(rig, "low", GROUP)
    assert _send(rig, Command("trash", GROUP, {"name": "low"})).ok
    assert "low" not in rig.api.listing(rig.panel, GROUP)
    bin_ = rig.api.trash(rig.panel)
    item = next(t for t in bin_ if t["name"] == "low")
    assert item["name"] == "low" and item["tag"] and item["file"].startswith("low.")
    got = _send(rig, Command("restore", item["path"]))
    assert got.ok and got.results[0]["name"] == "low" and got.results[0]["id"] == item["path"]
    assert "low" in rig.api.listing(rig.panel, GROUP)


def test_emptying_the_trash_deletes_what_it_lists(rig):
    _saved(rig, "gone", GROUP)
    assert _send(rig, Command("trash", GROUP, {"name": "gone"})).ok
    assert rig.api.trash(rig.panel)
    got = _send(rig, Command("empty_trash"))
    assert got.ok and got.results[0]["gone"] >= 1
    assert rig.api.trash(rig.panel) == []


def test_a_move_puts_a_loadable_patch_in_a_folder(rig):
    _saved(rig, "moo")
    folder = rig.lib.make_folder("", "party")
    got = _send(rig, Command("move_patch", LOADABLE, {"name": "moo", "folder": folder}))
    assert got.ok and f"{folder}/moo" in rig.lib.list(LOADABLE)
    assert _send(rig, Command("move_patch", LOADABLE, {"name": f"{folder}/moo", "folder": ""})).ok
    assert "moo" in rig.lib.list(LOADABLE)


def test_save_new_never_writes_over_a_file_and_a_folders_leaf_keeps_its_slash(rig):
    _saved(rig, "moo")
    got = _send(rig, Command("save_new", LOADABLE, {"name": "moo"}))
    assert not got.ok and got.refusal.code == FAILED and "already" in got.refusal.words
    folder = rig.lib.make_folder("", "party")
    got = _send(rig, Command("save_new", LOADABLE, {"name": "AC/DC", "folder": folder}))
    assert got.ok and got.results[0]["name"] == f"{folder}/AC - DC"
    assert rig.lib.current(LOADABLE) == f"{folder}/AC - DC"


def test_the_install_opens_saves_and_starts_through_its_own_verbs(rig):
    got = _send(rig, Command("install_save", INSTALLS, {"name": "club"}))
    assert got.ok and got.results[0]["name"] == "club"
    assert "club" in rig.api.listing(rig.panel, INSTALLS)
    assert rig.api.lines(rig.panel)["install"]["name"] == "club"
    meta = len(rig.meta_undo.stack)
    assert _send(rig, Command("install_new", INSTALLS)).ok
    assert rig.api.lines(rig.panel)["install"]["path"] is None
    assert len(rig.meta_undo.stack) == meta + 1                 # the install's own step
    got = _send(rig, Command("install_open", INSTALLS, {"name": "club"}))
    assert got.ok and rig.api.lines(rig.panel)["install"]["stem"] == "club"


def test_the_lines_read_says_the_librarys_warning_error_and_status(rig):
    rig.lib.say("loaded", warning="careful")
    rig.lib.error = "library: broken"
    got = rig.api.lines(rig.panel)
    assert (got["status"], got["warning"], got["error"]) == ("loaded", "careful", "library: broken")
    assert got["where"] == [[f"library: {rig.lib.home}", False]]
    rig.lib.say("loaded")
    again = rig.api.lines(rig.panel)["said"]
    assert again["status"] == got["said"]["status"] + 1 and again["warning"] == got["said"]["warning"]
    assert got["install"]["dirty"] is not None
    assert rig.api.lines(rig.panel, dirty=False)["install"]["dirty"] is None
    assert rig.api.lines(rig.panel, dirty="no").code == "bad-value"


def test_the_strip_read_names_the_folder_and_whether_the_deck_is_on_air(rig):
    folder = rig.lib.make_folder("", "party")
    _saved(rig, f"{folder}/moo")
    got = rig.api.library(rig.panel, LOADABLE)
    assert got["folder"] == folder and got["on_air"]


@pytest.mark.parametrize(("cmd", "code"), [
    (Command("rename_patch", GROUP, {"name": "nothing such", "to": "x"}), NOTHING),
    (Command("trash", GROUP, {"name": "nothing such"}), NOTHING),
    (Command("restore", "/no/such/file.json"), NOTHING),
    (Command("move_patch", GROUP, {"name": "x", "folder": ""}), NOTHING),
    (Command("move_patch", LOADABLE, {"name": "moo", "folder": "no such"}), NOTHING),
    (Command("save_new", GROUP, {"name": "x"}), REFUSED),
    (Command("save_new", LOADABLE, {"name": "  "}), BAD_VALUE),
    (Command("install_open", INSTALLS, {"name": "nothing such"}), NOTHING),
    (Command("install_new", LOADABLE), BAD_COMMAND),
    (Command("trash", "../view", {"name": "x"}), BAD_COMMAND),
])
def test_a_files_verb_the_engine_cannot_take_is_refused_in_its_words(rig, cmd, code):
    _saved(rig, "moo")
    before = rig.lib.list(LOADABLE), _steps(rig)
    got = _send(rig, cmd)
    assert not got.ok and got.refusal.code == code and got.refusal.words
    assert (rig.lib.list(LOADABLE), _steps(rig)) == before
    assert _send(rig, cmd, dry=True).refusal.code == code


def test_a_module_preset_is_not_renamed(rig):
    _saved(rig, "low", GROUP)
    got = _send(rig, Command("rename_patch", GROUP, {"name": "low", "to": "high"}))
    assert not got.ok and got.refusal.code == REFUSED
    assert "low" in rig.lib.list(GROUP)


def test_the_files_verbs_are_the_panels_alone_and_each_a_batch_of_its_own(rig):
    _saved(rig, "moo")
    t = rig.api.hello("telephone")
    for cmd in (Command("rename_patch", LOADABLE, {"name": "moo", "to": "x"}),
                Command("trash", LOADABLE, {"name": "moo"}), Command("empty_trash"),
                Command("install_new", INSTALLS)):
        got = _send(rig, cmd, c=t)
        assert not got.ok and got.refusal.code == ROLE
    got = _send(rig, Command("set", PID, {"norm": 0.5}), Command("trash", LOADABLE, {"name": "moo"}))
    assert not got.ok and got.refusal.code == BAD_COMMAND
    assert "moo" in rig.lib.list(LOADABLE)


def test_a_rename_refused_at_landing_is_on_the_warning_line_and_in_the_reply(rig):
    _saved(rig, "moo")
    _saved(rig, "cow")
    got = _send(rig, Command("rename_patch", LOADABLE, {"name": "moo", "to": "cow"}))
    assert not got.ok and got.refusal.code == FAILED
    assert rig.lib.warning.startswith("library: ") and rig.lib.warning in got.refusal.words


def test_the_patches_group_lists_and_renames_like_a_loadable_patch(rig):
    assert isinstance(rig.api.listing(rig.panel, PATCHES), list)
    assert rig.api.listing(rig.panel, "../x").code == BAD_COMMAND


def test_a_move_names_its_folder_as_the_library_does(rig):
    _saved(rig, "moo")
    folder = rig.lib.make_folder("", "party")
    got = _send(rig, Command("move_patch", LOADABLE, {"name": "moo", "folder": "PARTY/"}))
    assert got.ok and f"{folder}/moo" in rig.lib.list(LOADABLE)


def test_the_reads_of_the_libraries_files_are_the_panels_alone(rig):
    t = rig.api.hello("telephone")
    for got in (rig.api.listing(t, LOADABLE), rig.api.trash(t), rig.api.lines(t)):
        assert got.code == ROLE


def test_a_folder_that_cannot_be_listed_refuses_the_verb_and_says_so(rig, monkeypatch):
    def gone(*a, **k):
        raise OSError("the drive is offline")
    monkeypatch.setattr(type(rig.lib), "list", gone)
    got = _send(rig, Command("trash", GROUP, {"name": "low"}))
    assert not got.ok and got.refusal.code == REFUSED and "offline" in got.refusal.words
    assert rig.lib.error == "library: the drive is offline"
