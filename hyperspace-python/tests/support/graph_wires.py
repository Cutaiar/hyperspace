"""Rigs for the graph-wire tests: a preset fixture's document and a headless
rig with an Edit over its graph section."""

import json
from pathlib import Path

from hyperspace import graphview
from support.graph_json import Stub
from support.loadable import boot

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "presets"


def _fixture(slug: str) -> dict:
    return json.loads((FIXTURES / f"{slug}.json").read_text())


def _edit_rig(tmp_path, **kw):
    """A headless rig over a scratch library, the graph section attached to
    a stub renderer, an Edit on it whose undo steps are counted."""
    rig = boot(tmp_path, **kw)
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    pushed: list[str] = []
    edit = graphview.Edit(graph=rig.loaded_patch.graph, push=pushed.append)
    return rig, stub, edit, pushed
