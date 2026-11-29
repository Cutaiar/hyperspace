"""The acid-wash example patch and a loadable patch's parts, shared by the patch tests."""

import json
from pathlib import Path

from hyperspace import graph as G
from hyperspace.routing import Binding, Bindings

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "patches"
ACID_WASH = FIXTURES / "acid-wash.json"


def example() -> dict:
    return json.loads(ACID_WASH.read_text())


def parts(doc: dict):
    """A loadable patch's parts as the app holds them once it has landed: the
    section read, the table (its routes, its patch-layer desk, modifiers
    and macros), the performance values (a modifier's params among them, as
    the registry's snapshot has them) and the GRAPH layout."""
    spec = G.read_graph(doc["graph"])
    rows = [Binding.from_json(r) for r in doc.get("routes") or ()]
    desk = [Binding.from_json({**r, "layer": "preset"}) for r in doc.get("desk") or ()]
    table = Bindings([*rows, *desk])
    table.set_macros(doc.get("macros"))
    table.set_modifiers(doc.get("modifiers"))
    values = dict(doc.get("values") or {})
    for m in table.modifiers_doc():
        for k, v in m.items():
            if k not in ("id", "kind", "in"):
                values[f"{m['id']}.{k}"] = v
    return spec, table, values, dict(doc.get("layout") or {})
