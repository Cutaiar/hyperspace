"""This Mac's one preference file: a namespace per owner, read leniently, written whole and
under a lock, another schema never written over."""

from __future__ import annotations

import json
import threading

import pytest

from hyperspace import machinestore, placement
from hyperspace.library import Library
from hyperspace.machinestore import FILE, LIBRARY, PANEL, SCHEMA, WINDOWS, StoreError


def _doc(home) -> dict:
    return json.loads((home / FILE).read_text())


def test_each_owner_writes_its_own_keys_and_every_other_stays(tmp_path):
    assert machinestore.read(tmp_path, LIBRARY) == {} and not (tmp_path / FILE).exists()
    assert machinestore.write(tmp_path, LIBRARY, {"launch_opens": "latest"}) is True
    assert machinestore.write(tmp_path, PANEL, {"graph": {"side_w": 300.0}}) is True
    assert machinestore.write(tmp_path, LIBRARY, {"last_install": "rig"}) is True
    assert _doc(tmp_path) == {
        "schema": SCHEMA,
        "library": {"launch_opens": "latest", "last_install": "rig"},
        "panel": {"graph": {"side_w": 300.0}}}
    assert machinestore.read(tmp_path, PANEL) == {"graph": {"side_w": 300.0}}
    assert machinestore.read(tmp_path, WINDOWS) == {}
    # what the file already says is not written again
    before = (tmp_path / FILE).stat().st_mtime_ns
    assert machinestore.write(tmp_path, LIBRARY, {"last_install": "rig"}) is False
    assert (tmp_path / FILE).stat().st_mtime_ns == before
    assert [p.name for p in tmp_path.iterdir()] == [FILE]            # no temporary file left
    with pytest.raises(ValueError, match="no namespace 'pads'"):
        machinestore.read(tmp_path, "pads")
    with pytest.raises(ValueError, match="no namespace 'pads'"):
        machinestore.write(tmp_path, "pads", {"x": 1})


@pytest.mark.parametrize("text", [
    "not json {", "[1, 2]", '"machine"', json.dumps({"schema": SCHEMA, "library": ["rig"]})])
def test_a_file_that_holds_nothing_readable_reads_as_empty_and_is_replaced(tmp_path, text):
    (tmp_path / FILE).write_text(text)
    assert machinestore.read(tmp_path, LIBRARY) == {}
    assert machinestore.write(tmp_path, LIBRARY, {"last_install": "rig"})
    assert machinestore.read(tmp_path, LIBRARY) == {"last_install": "rig"}


def test_a_file_of_another_schema_reads_as_empty_and_is_never_written_over(tmp_path, capsys):
    newer = json.dumps({"schema": "hyperspace.machine/2", "library": {"last_install": "rig"}})
    (tmp_path / FILE).write_text(newer)
    assert machinestore.read(tmp_path, LIBRARY) == {}
    with pytest.raises(StoreError, match="tools/migrate_library.py"):
        machinestore.write(tmp_path, LIBRARY, {"last_install": "other"})
    assert machinestore.keep(tmp_path, LIBRARY, {"last_install": "other"}) is False
    assert "library: machine.json is 'hyperspace.machine/2'" in capsys.readouterr().err
    assert (tmp_path / FILE).read_text() == newer
    lib = Library(tmp_path, period=0.0)
    lib.remember("other")                                            # costs only the memory
    assert lib.last_install() is None and (tmp_path / FILE).read_text() == newer


def test_a_write_that_fails_raises_in_words_and_keep_only_says_so(tmp_path, capsys):
    gone = tmp_path / "no-such-folder"
    with pytest.raises(StoreError, match="machine.json not written"):
        machinestore.write(gone, PANEL, {"x": 1})
    assert not gone.exists()                                         # the home is never made here
    with pytest.raises(StoreError, match="machine.json not written"):
        machinestore.write(tmp_path, PANEL, {"x": {1, 2}})           # not JSON
    assert not list(tmp_path.iterdir())
    assert machinestore.keep(gone, PANEL, {"x": 1}) is False
    assert "panel: machine.json not written" in capsys.readouterr().err


def test_writers_on_many_threads_all_land(tmp_path):
    def work(owner: str, k: int) -> None:
        for i in range(20):
            machinestore.write(tmp_path, owner, {f"k{k}.{i}": i})
    threads = [threading.Thread(target=work, args=(owner, k))
               for k, owner in enumerate((LIBRARY, PANEL, WINDOWS, LIBRARY, PANEL))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    doc = _doc(tmp_path)
    assert {o: len(doc[o]) for o in (LIBRARY, PANEL, WINDOWS)} == {
        LIBRARY: 40, PANEL: 40, WINDOWS: 20}
    assert [p.name for p in tmp_path.iterdir()] == [FILE]


def test_the_library_the_panel_and_the_windows_share_the_one_file(tmp_path):
    from hyperspace import ui_graph

    lib = Library(tmp_path, period=0.0)
    lib.remember("rig")
    lib.note_recent("ALPHA")
    lib.set_launch("latest")
    ui_graph.write_side(tmp_path, 280.0)
    placement.save(tmp_path, (300, 90, 960, 900), [(40, 60, 800, 500)],
                   [placement.Screen("Built-in", 0, 0, 1728, 1117, (0, 38, 1728, 1079))])
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == [FILE]
    doc = _doc(tmp_path)
    assert doc["library"] == {"last_install": "rig", "recent_patches": ["ALPHA"],
                              "launch_opens": "latest"}
    assert doc["panel"] == {"graph": {"side_w": 280.0}}
    assert doc["windows"]["control"]["x"] == 300
    again = Library(tmp_path, period=0.0)
    assert (again.last_install(), again.recent_held(), again.launch) == (
        "rig", ["ALPHA"], "latest")
    assert ui_graph.read_side(tmp_path) == 280.0
