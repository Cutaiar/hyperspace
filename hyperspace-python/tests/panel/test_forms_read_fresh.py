"""A form that copies values into fields it lets the user edit reads them
afresh when it opens: a panel in its own process answers a read asked
before from its mirror, and a mirror's answer from before a save, seeded
into a form and saved again untouched, would write the old value back.
Under ``HYPERSPACE_WIRE=1`` the panel reaches the engine over the real
transport, as a panel in its own process does."""

from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest
from support.graph_groups import save_as_patch, spawned
from support.patches import ACID_WASH
from support.ui_shell import frame, landed
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.wire import heard

from hyperspace import ui_client, ui_graph, ui_loadable
from hyperspace.library import LOADABLE, PATCHES
from hyperspace.surface.wire import remote


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    shutil.copy(ACID_WASH, shell_rig.lib.home / PATCHES / "acid-wash.json")
    return shell_rig


@pytest.fixture()
def still(monkeypatch):
    """The mirror's clock held still: every read was asked within `LAPSE_S`."""
    monkeypatch.setattr(remote, "_clock", lambda: 100.0)


def _past_lapse_frames(panel) -> None:
    for _ in range(remote.LAPSE_FRAMES + 2):
        ui_client.frame(panel)


def test_the_update_patch_form_opens_on_the_note_last_saved(rig, still):
    panel = rig.panel
    frame(panel, "graph")
    assert spawned(rig, keep=True) is None
    for _ in range(3):
        landed(panel)
        frame(panel, "graph")
    gid = rig.lib.loaded_patch.groups[0]["id"]
    assert save_as_patch(panel, gid, "my wash", "soft") is None
    g = SimpleNamespace(id=gid, name="the group", patch="my-wash")

    ui_graph.open_patch_form(panel, g, update=True)
    form = ui_graph._state(panel)["patch_form"]
    assert form == [gid, "my wash", "soft"]
    for _ in range(2):                      # the note typed over a few frames
        ui_client.frame(panel)
    assert save_as_patch(panel, gid, form[1], "loud") is None
    _past_lapse_frames(panel)

    ui_graph.open_patch_form(panel, g, update=True)
    form = ui_graph._state(panel)["patch_form"]
    assert form == [gid, "my wash", "loud"]
    assert save_as_patch(panel, gid, form[1], form[2]) is None
    doc = json.loads((rig.lib.home / PATCHES / "my-wash.json").read_text())
    assert doc["note"] == "loud"


def test_the_save_as_field_opens_on_the_patch_loaded_now(rig, still):
    panel, lib = rig.panel, rig.lib
    lib.loaded_patch.save_as("boo")
    lib.loaded_patch.save_as("moo")
    lib.load(LOADABLE, "moo")
    client = ui_client.of(panel)
    assert heard(client, lambda: client.library(LOADABLE, dirty=False))["current"] == "moo"
    for _ in range(2):
        ui_client.frame(panel)
    lib.load(LOADABLE, "boo")                      # another client's load
    _past_lapse_frames(panel)

    said = client.library(LOADABLE, dirty=False)   # what ⌘⇧S finds this frame
    ui_loadable._begin_save_as(panel, LOADABLE, said)
    assert ui_loadable._state(panel)["buf"] == "boo"
