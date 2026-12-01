# ruff: noqa: F811 — `shell_rig` is taken from support.ui_shell as each test's fixture argument
"""What the panel calls the analyzer, and the saved band ids that stay."""

import json

import pytest
from support.ui_shell import page_frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, patches, routing, ui, ui_desk, ui_loadable, ui_pane
from hyperspace.groupwords import group_part, group_title, group_word
from hyperspace.library import PATCHES, Library, LibraryError
from hyperspace.routing import Binding


def _word_record(shell_rig, monkeypatch):
    assert (group_word("band"), group_title("band"), group_part("band")) == (
        "analyzer", "analyzer tuning", "band")
    assert (group_word("view"), group_title("view"), group_part("view")) == ("view",) * 3
    assert group_word("") == ""
    assert shell_rig.reg.group_word("band") == "analyzer"       # undo.py's road: a leaf


def _refusal(shell_rig, monkeypatch):
    assert "(analyzer)" in patches.check({"schema": patches.SCHEMA, "group": "band",
                                          "routes": []})[0]


def _section_head(shell_rig, monkeypatch):
    panel, seen = shell_rig.panel, []
    drawn = panel._section
    monkeypatch.setattr(panel, "_section", lambda *a, **k: (seen.append(a), drawn(*a, **k)))
    page_frame(panel, "analyzer")
    assert ("analyzer tuning", "band") in seen


def _graph_node(shell_rig, monkeypatch):
    added = []
    n = graphview._group_node({}, "band", lambda v: added.append(v) or v)
    assert (n.id, n.kind, n.label) == ("group:band", "group", "analyzer tuning")
    other = graphview._group_node({}, "tempo", lambda v: v)
    assert other.label == "tempo"


def _route_row(shell_rig, monkeypatch):
    assert routing.row_words("lane:0") == "analyzer 1"
    assert graphview.NOUNS["lane"] == "the analyzer"


def _desk(shell_rig, monkeypatch):
    reg = shell_rig.reg
    name = reg["band.select"].names[0]
    assert ui_desk.text(reg, Binding("note:0:51", "band.select", "set", 0.0)) == f"analyzer {name}"
    assert ui_desk.text(reg, Binding("note:0:97", "band.select", "step", 1.0)) == "Band +1"
    assert ui_desk.text(reg, Binding("note:0:81", "scene.reset_all", "toggle")) == (
        "Reset analyzer (again: undo)")


def _trash_row(shell_rig, monkeypatch):
    class Item:
        group, old = "band", True
    assert ui_loadable.trash_tag(Item) == "analyzer · library"


@pytest.mark.parametrize("surface", [_word_record, _refusal, _section_head, _graph_node,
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


def test_the_saved_band_ids_and_section_keys_stay(shell_rig):
    reg = shell_rig.reg
    assert reg["band.select"].group == "band"
    assert "band.0.atk" in reg and "band.0.post" in reg
    assert "band" in shell_rig.lib.groups()
    assert "analyzer" in ui.PAGE_KEYS and "analyzer" in ui_pane.KEYS
    assert ("analyzer", "analyzer", ("band",)) == next(s[:3] for s in ui_pane.SECTIONS
                                                       if s[0] == "analyzer")
