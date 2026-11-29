"""Helpers the graph wires tests share with other test modules."""

from __future__ import annotations

import json
from pathlib import Path

from hyperspace import graphview
from support.graph_json import Stub
from support.loadable import boot

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "presets"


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
