"""An older ``bindings.json`` whose rows move the panel, end to end: the app
refuses it untouched, the migration tool backs it up and lifts it, the
engine's rows to ``hyperspace.bindings/18`` and the navigation rows to the
panel's table, whose differences from the factory's are its own
``navigation.json``, and both read back as they were meant."""

from __future__ import annotations

import json
from pathlib import Path

from hyperspace import apc40, navtable, ui, ui_nav
from hyperspace.routing import FILE, Binding, Bindings
from tools.migration import bindings as M

from ._3 import meta_rows

OLD = "hyperspace.bindings/16"
DEVICE_ON = f"note:0:{apc40.N_DEVICE_ON}"
ROUTING = ui.PAGE_KEYS.index("routing")


def _old_home(home, *more):
    rows = [b.to_json() for b in meta_rows()]
    rows += [{"source": "key:H", "target": "ui.panel", "op": "toggle"},
             {"source": DEVICE_ON, "target": "ui.panel", "op": "toggle", "feedback": "led"},
             # a global-layer button the owner put on a section: an index into PAGE_KEYS
             {"source": "note:0:52", "target": "ui.page", "op": "set", "value": ROUTING,
              "feedback": "led", "layer": "global"},
             {"source": "pad:MENU", "target": "ui.cheatsheet", "op": "momentary"},
             {"source": "key:SLASH", "target": "ui.cheatsheet", "op": "toggle"},
             {"source": "key:1", "target": "shape.1.plane.XY", "op": "toggle"},
             *more]
    home.mkdir(parents=True, exist_ok=True)
    path = (Path(home) / FILE)
    path.write_text(json.dumps({"schema": OLD, "profile": "apc40", "bindings": rows}))
    return path


class Panel:
    def __init__(self):
        self.open, self.cheatsheet, self.desk, self.pad_diagram = True, False, False, False
        self.pad_view, self.page = 0, 0


def test_an_old_tables_navigation_rows_move_to_the_panels_file(tmp_path):
    path = _old_home(tmp_path)
    before = path.read_bytes()
    refused = Bindings.load(path)
    assert refused.refused and "run tools/migrate_library.py" in refused.error
    assert path.read_bytes() == before and not (tmp_path / navtable.FILE).exists()

    move, said, problems = M.survey(tmp_path)
    assert move is not None and not problems
    assert said[0].startswith(f"bindings.json: bindings.json (16) → {M.SCHEMA} and {navtable.FILE}")
    assert "moved key:H → ui.panel to the panel's table" in move.notes
    assert any(n.startswith("dropped pad:MENU → ui.cheatsheet (momentary)") for n in move.notes)
    assert "dropped key:SLASH → ui.cheatsheet (the key is unassigned)" in move.notes
    assert not M.write(move)
    assert (tmp_path / "bindings.json.bak-v16").read_bytes() == before
    # the panel's file holds the differences alone: the owner's button, and the factory
    # rows the old table was without or holds the key of, switched off
    wrote = json.loads((tmp_path / navtable.FILE).read_text())["bindings"]
    assert [(d["source"], d["target"], d.get("enabled", True)) for d in wrote] == [
        ("note:0:52", "ui.page", True), ("key:1", "ui.tab.0", False),
        (f"note:0:{apc40.N_DETAIL}", "ui.cheatsheet", False)]
    assert sum("switched off the panel's factory" in n for n in move.notes) == 2

    # the engine reads its rows, and none of the panel's
    t = Bindings.load(path)
    assert not t.refused and t.error == ""
    assert not [b for b in t.bindings if b.target.startswith("ui.") and b.target in navtable.TARGETS]
    assert [b.target for b in t.bindings if b.source == "key:1"] == ["shape.1.plane.XY"]
    # the panel reads its own, as the old table had them
    nav = navtable.Table.load(tmp_path / navtable.FILE)
    assert nav.said == ""
    got = {r.source: (r.target, r.op, r.layer, r.feedback) for r in nav.rows if r.enabled}
    assert got["key:H"] == ("ui.panel", "toggle", None, None)
    assert got[DEVICE_ON] == ("ui.panel", "toggle", None, "led")
    assert got["note:0:52"] == ("ui.page", "set", "global", "led")
    assert "key:1" not in got and got["key:2"] == ("ui.tab.1", "fire", None, None)
    assert "pad:MENU" not in got and "key:SLASH" not in got

    # a press of the owner's button shows the section its index names, on its layer only
    p = Panel()
    p.nav = nav
    sent = []
    p.client = type("C", (), {"take_presses": lambda self: presses,
                              "send": lambda self, *c, label="": sent.extend(c)})()
    presses = [("note:0:52", "preset")]
    ui_nav.frame(p)
    assert p.page == 0
    presses = [("note:0:52", "global"), (DEVICE_ON, "preset")]
    ui_nav.frame(p)
    assert ui.PAGE_KEYS[p.page] == "routing" and p.open is False

    # lifted once: the tool has nothing more to do
    assert M.plan(tmp_path) is None


def test_a_panel_file_already_there_keeps_its_rows_and_is_backed_up(tmp_path):
    _old_home(tmp_path)
    there = tmp_path / navtable.FILE
    mine = navtable.dumps([navtable.Row("key:H", "ui.cheatsheet", "toggle")])
    there.write_text(mine)
    move = M.plan(tmp_path)
    assert move is not None and "kept navigation.json's own row on key:H over ui.panel" in move.notes
    assert not M.write(move)
    assert (tmp_path / f"{navtable.FILE}.bak-v1").read_text() == mine
    rows = navtable.Table.load(there).rows
    assert rows[0] == navtable.Row("key:H", "ui.cheatsheet", "toggle")
    assert [r for r in rows if r.source == DEVICE_ON]
    assert DEVICE_ON not in there.read_text()          # the factory's own: not written


def test_a_table_whose_navigation_rows_are_the_factorys_makes_no_panel_file(tmp_path):
    path = _old_home(tmp_path)
    doc = json.loads(path.read_text())
    doc["bindings"] = [d for d in doc["bindings"] if d["source"] not in ("note:0:52", "key:1")]
    doc["bindings"].append({"source": f"note:0:{apc40.N_DETAIL}", "target": "ui.cheatsheet",
                            "op": "toggle", "feedback": "led"})
    path.write_text(json.dumps(doc))
    move, said, problems = M.survey(tmp_path)
    assert move is not None and not problems and move.nav_text is None
    assert navtable.FILE not in said[0]
    assert not M.write(move) and not (tmp_path / navtable.FILE).exists()
    assert navtable.Table.load(tmp_path / navtable.FILE).rows == navtable.factory()


def test_an_old_midi_map_machine_gets_the_panels_factory_keys(tmp_path):
    (tmp_path / "midi_map.json").write_text(json.dumps({"bindings": [
        {"kind": "note", "channel": 0, "number": apc40.N_DEVICE_ON, "param": "ui.panel",
         "mode": "trigger"}]}))
    move = M.plan(tmp_path)
    assert move is not None and not M.write(move)
    rows = {r.source: r.target for r in navtable.Table.load(tmp_path / navtable.FILE).rows
            if r.enabled}
    assert rows["key:H"] == "ui.panel" and rows[DEVICE_ON] == "ui.panel"
    assert rows["key:0"] == "ui.tab.9"
    assert not Bindings.load(Path(tmp_path) / FILE).refused


def test_a_current_tables_row_on_a_navigation_id_is_left_where_it_is():
    doc = {"schema": M.SCHEMA, "profile": "apc40",
           "bindings": [Binding("key:J", "ui.panel", "toggle").to_json()]}
    out, nav, _notes = M.lift(doc)
    assert nav == [] and out["bindings"] == doc["bindings"]
