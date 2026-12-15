"""Helpers the graph edit tests share with other test modules."""

import frame_runs

from hyperspace import graphview, ui_client, undo
from hyperspace.library import LOADABLE
from hyperspace.surface import graphread, nodes
from support import encoded
from support.graph_json import Stub
from support.loadable import boot, put


def _section(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def free_rig(tmp_path, *pairs, nodes=(), undo_rig=False):
    """A headless rig over a scratch library with loadable patch "Free" loaded —
    its graph section the wired frame of wires `pairs` and entries `nodes`
    as a save writes it (`frame_runs.as_saved`) — the section attached to a stub renderer, and an Edit on
    it whose undo steps are counted (`undo_rig`: support.undo's boot, its Undo
    real)."""
    if undo_rig:
        from support.undo import boot as undo_boot
        from support.undo import settle
        rig = undo_boot(tmp_path / "home")
        settle(rig)
    else:
        rig = boot(tmp_path)
    put(rig.home, "Free", graph=frame_runs.as_saved(_section(*pairs, nodes=nodes)))
    rig.lib.load(LOADABLE, "Free")
    assert not [n for n in rig.loaded_patch.notes if n.startswith("graph")], rig.loaded_patch.notes
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    pushed: list[str] = []
    if undo_rig:
        settle(rig)
        rig.undo.clear()

        def push(label):
            pushed.append(label)
            undo.push(label, load=True)
    else:
        push = pushed.append
    return rig, graphview.Edit(graph=rig.loaded_patch.graph, push=push), pushed


# the scene's camera (`frame_runs.cameras`)
CAMERA = ("camera.1", "scene.camera")


def wired_wires(rig) -> set[tuple[str, str]]:
    """The section's wires, less the scene's camera."""
    return {(w.src, w.dst) for w in rig.loaded_patch.graph.spec.wires} - {CAMERA}


def panel_edit(panel, *, step=True):
    """The edit layer's `Edit` over the deck panel `panel`'s client lands on,
    as a node verb's (`surface.nodes.edit_on`), over the view the client's
    last graph read was made from (`graphread.live`, its cables' and nodes'
    ids the read's): what a test sets the graph up with or checks it by, in
    place. `step`: each landing pushes one undo step carrying the library's
    marks, as the engine's graph verbs do."""
    client = ui_client.of(panel)
    api, by = encoded.inner(client.api), client.me
    deck = api.deck_of(by)
    e = nodes.edit_on(api, deck, False)
    e.view = graphread.live(api, by, deck)
    e.render = getattr(getattr(deck, "renderer", None), "_graph", None)
    e.push = (lambda label: undo.push(label, load=True)) if step else None
    client.forget_graph()
    return e
