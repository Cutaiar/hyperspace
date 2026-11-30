"""A section the build cannot read raises `GraphError` with a reason and
fills nothing in; a load of one lands black with a note."""

from __future__ import annotations

import pytest
from support.graph_json import Stub
from support.loadable import boot, put

from hyperspace import graph as G
from hyperspace import loadable
from hyperspace.library import LOADABLE

RUN = {"from": "pattern", "to": "output.all.image"}


def _wired(*nodes, wires=()):
    return {"frame": "wired", "nodes": list(nodes), "wires": list(wires)}


def _echo(index):
    return _wired({"kind": "echo", "index": index})


UNREADABLE = [
    pytest.param([], id="not-an-object"),
    pytest.param({"nodes": {"kind": "hands"}}, id="nodes-not-a-list"),
    pytest.param(_wired("hands"), id="entry-names-no-kind"),
    pytest.param(_wired({"kind": "teapot"}), id="unknown-kind"),
    pytest.param(_wired({"kind": "delay"}, {"kind": "delay"}), id="two-delays"),
    pytest.param(_wired({"kind": "resize", "instance": 2}, {"kind": "resize", "instance": 2}),
                 id="two-resizes"),
    pytest.param(_wired({"kind": "echo", "index": 3}, {"kind": "echo", "index": 3}),
                 id="two-echoes"),
    pytest.param(_wired({"kind": "effect", "file": "dream"}, {"kind": "effect", "file": "dream"}),
                 id="two-effects"),
    pytest.param(_wired({"kind": "hands", "laid": "add"},
                  {"kind": "hands", "instance": 2, "laid": "add"}),
                 id="two-hands-laid"),
    pytest.param(_wired({"kind": "hands", "into": "scene", "laid": "add"}),
                 id="laid-on-a-non-layer-hands"),
    pytest.param(_wired({"kind": "hands", "laid": "multiply"}), id="bad-laid"),
    pytest.param(_wired({"kind": "hands"}, {"kind": "hands"}), id="two-hands-of-instance-1"),
    pytest.param(_wired({"kind": "hands", "instance": 0}), id="hands-instance-0"),
    pytest.param(_wired({"kind": "hands", "alpha": 0.5}), id="hands-unknown-key"),
    pytest.param(_wired({"kind": "effect", "file": "acid", "instance": 0}),
                 id="effect-instance-0"),
    pytest.param(_wired({"kind": "effect", "file": "Acid!", "instance": 2}),
                 id="effect-file-not-snake-case"),
    pytest.param(_wired({"kind": "effect", "instance": 2}), id="effect-names-no-file"),
    pytest.param({"frame": "wired", "nodes": [], "values": {}}, id="section-unknown-key"),
    *[pytest.param(_wired({"kind": "backdrop", "instance": n}), id=f"backdrop-instance-{n!r}")
      for n in (0, -1, True, "2")],
    *[pytest.param(_echo(n), id=f"echo-index-{n!r}") for n in (0, 33, "3")],
    pytest.param(_wired({"kind": "echo"}), id="echo-index-missing"),
    pytest.param({"nodes": [{"kind": "scene"}]}, id="scene-outside-a-wired-frame"),
    pytest.param({"nodes": [{"kind": "lookback"}]}, id="lookback-outside-a-wired-frame"),
    pytest.param({"nodes": [{"kind": "copy", "of": "acid"}]}, id="copy-outside-a-wired-frame"),
    *[pytest.param(_wired(wires=[{"from": "line", "to": "wave.amount", "depth": d}]),
                   id=f"depth-{d!r}") for d in ("2", None, float("nan"), True)],
]


@pytest.mark.parametrize("section", UNREADABLE)
def test_an_unreadable_section_raises_graph_error_with_a_reason(section):
    with pytest.raises(G.GraphError) as err:
        G.read_graph(section, effects={"wave"})
    assert str(err.value)


def test_an_unknown_node_kind_lands_black_with_a_note_and_the_file_is_kept(tmp_path):
    rig = boot(tmp_path)
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    section = {"nodes": [{"kind": "teapot", "spout": 3}, {"kind": "hands", "into": "scene"}]}
    put(rig.home, "Odd", values={"view.bright": 3.0}, graph=section)
    rig.lib.load(LOADABLE, "Odd")
    assert rig.reg["view.bright"].value == 3.0
    assert stub.wiring == G.EMPTY and rig.loaded_patch.graph.spec is None
    note = rig.loaded_patch.notes[0]
    assert note.startswith("graph: unknown node kind 'teapot'") and \
        note.endswith("; not read — black")
    assert rig.loaded_patch.document("Odd")[loadable.GRAPH_KEY] == section
    assert not rig.lib.is_dirty(LOADABLE)
