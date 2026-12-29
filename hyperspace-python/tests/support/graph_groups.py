"""Helpers the graph groups tests share with other test modules."""

import pytest

from hyperspace import patches, ui_client, ui_graph, undo
from hyperspace.library import Marks
from support.ui_shell import answered
from support.wire import heard


@pytest.fixture()
def rig(shell_rig):
    return shell_rig


def watch(rig):
    """The app's undo, with the library's marks, installed for the test."""
    u = undo.Undo(rig.reg, rig.router.table, marks=Marks(rig.lib))
    undo.install(u)
    u.tick(1.0)
    u.tick(2.0)
    return u


def save_as_patch(panel, gid: str, name: str, note: str = "") -> str | None:
    """GRAPH's save as patch on group `gid`, sent and landed in the panel's
    next frame's slot: the head's refusal, or None once it landed."""
    assert ui_graph.save_patch(panel, gid, name, note)
    ui_client.frame(panel)
    return ui_graph._state(panel)["note"] or None


def wires(rig) -> list[tuple[str, str]]:
    return [(w.src, w.dst) for w in rig.lib.loaded_patch.graph.spec.wires]


def state(rig) -> tuple:
    """Everything a spawn may add, as it stands."""
    pre, table = rig.lib.loaded_patch, rig.router.table
    return (pre.signature(), dict(pre.layout), [dict(g) for g in pre.groups],
            pre.graph.spec.to_json(), [b.to_json() for b in table.bindings],
            table.modifiers_doc(rig.reg), table.macros_doc())


def spawned(rig, slug="acid-wash", at=(100.0, 50.0), keep=False, splice=None):
    """Spawn `slug` and answer the sheet: every row the patch's, or (`keep`)
    every row the loadable patch's."""
    from hyperspace import ui_routing
    assert answered(rig.panel, ui_graph.spawn(rig.panel, slug, at, splice=splice)) is None
    if heard(ui_client.of(rig.panel), lambda: ui_routing.sheet(rig.panel)) is not None:
        if keep:
            ui_routing.keep_all(rig.panel)
        return answered(rig.panel, ui_routing.settle_sheet(rig.panel, True))
    return None


BREATH = {"schema": patches.SCHEMA, "name": "breath", "note": "",
          "nodes": [{"kind": "effect", "file": "acid"}], "wires": [],
          "values": {"acid.1.on": True, "lfo.1.rate": 0.3}, "modifiers": [],
          "routes": [{"source": "lfo:0", "target": "acid.1.speed", "op": "push", "value": 0.2}],
          "desk": [],
          "macros": {"macro.3": {"label": "wash", "subs": [
              {"base": "acid.1.speed", "from": 0.1, "to": 0.9}]}},
          "lfos": [1], "envs": [], "ports": [],
          "layout": {"render:acid.1": [0, 0], "lfo.1": [0, 200]}}
