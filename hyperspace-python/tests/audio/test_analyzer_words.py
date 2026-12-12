# ruff: noqa: F811 — `shell_rig` is taken from support.ui_shell as each test's fixture argument
"""What the panel calls the analyzer, and the saved band ids that stay."""

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, patches, routing, ui, ui_desk, ui_loadable, ui_pane
from hyperspace.groupwords import group_part, group_title, group_word
from hyperspace.library import PATCHES, Library, LibraryError, Trashed
from hyperspace.routing import Binding
from hyperspace.surface import library as surface_library


def _word_record(shell_rig, monkeypatch):
    assert (group_word("band"), group_title("band"), group_part("band")) == (
        "analyzer", "analyzer tuning", "band")
    assert (group_word("view"), group_title("view"), group_part("view")) == ("view",) * 3
    assert group_word("") == ""
    assert shell_rig.reg.group_word("band") == "analyzer"       # undo.py's road: a leaf


def _refusal(shell_rig, monkeypatch):
    assert "(analyzer)" in patches.check({"schema": patches.SCHEMA, "group": "band",
                                          "routes": []})[0]


def _graph_node(shell_rig, monkeypatch):
    added = []
    n = graphview._group_node({}, "band", lambda v: added.append(v) or v)
    assert (n.id, n.kind, n.label) == ("group:band", "group", "analyzer tuning")
    other = graphview._group_node({}, "tempo", lambda v: v)
    assert other.label == "tempo"


def _route_row(shell_rig, monkeypatch):
    assert routing.row_words("lane@analyzer:0") == "analyzer 1"
    assert graphview.NOUNS["lane"] == "an analyzer"


def _desk(shell_rig, monkeypatch):
    reg = shell_rig.reg
    name = reg["band.select"].names[0]
    assert ui_desk.text(reg, Binding("note:0:51", "band.select", "set", 0.0)) == f"analyzer {name}"
    assert ui_desk.text(reg, Binding("note:0:97", "band.select", "step", 1.0)) == "Band +1"
    assert ui_desk.text(reg, Binding("note:0:81", "band.reload", "toggle")) == (
        "Reload analyzer patch")


def _trash_row(shell_rig, monkeypatch):
    item = Trashed(Path("x.20260101-000000.json"), "band", "x", "")
    lib = NS(trash=lambda: [item])
    api = NS(deck_of=lambda by: NS(loaded_patch=NS(lib=lib)), words=lambda deck: "the deck")
    read = surface_library.trash(api, NS(role="panel"))
    assert ui_loadable.trash_tag(read[0]) == "analyzer"


@pytest.mark.parametrize("surface", [_word_record, _refusal, _graph_node,
                                     _route_row, _desk, _trash_row])
def test_the_band_group_is_called_the_analyzer_and_any_other_group_by_its_key(
        shell_rig, monkeypatch, surface):
    surface(shell_rig, monkeypatch)


def test_a_group_that_is_not_text_never_raises_and_is_refused_in_words(tmp_path):
    for bad in ([], {}, 3, None):
        assert group_word(bad) == group_title(bad) == group_part(bad) == str(bad)

    lib = Library(tmp_path)
    for i, bad in enumerate(([], {}, 3)):
        doc = {"schema": patches.SCHEMA, "name": f"odd{i}", "group": bad}
        assert patches.check(doc) == [patches.GROUP_EMPTY_WORDS.format(value=bad)]
        (tmp_path / PATCHES).mkdir(exist_ok=True)
        (tmp_path / PATCHES / f"odd{i}.json").write_text(json.dumps(doc))
        with pytest.raises(LibraryError):
            lib.read_patch(f"odd{i}")


def test_the_band_group_and_the_analyzer_page_slot_stay(shell_rig):
    reg = shell_rig.reg
    assert reg["band.select"].group == "band"
    assert "band.analyzer.0.atk" in reg and "band.analyzer.0.post" in reg
    assert "band.ctl.0.atk" in reg and reg["band.ctl.0.atk"].group == "band"
    assert "analyzer" in shell_rig.lib.groups(), "an analyzer device's params are saved"
    assert "analyzer" in ui.PAGE_KEYS, "a retired slot keeps its index"
    assert "analyzer" not in ui_pane.KEYS
