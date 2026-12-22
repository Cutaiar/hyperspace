"""Loadable patches and shows built in code, for the tests that need a library
with something in it. A fresh test home is empty (`conftest.boot_home` seeds
nothing); a test writes what it needs with `put` and `put_show`.

Each builder's docstring lists exactly what the patch holds, and a test
asserts only on that. Every builder writes the current schema
(`loadable.SAVE_SCHEMA`) and leaves every value it does not name at the
library's default.
"""

from __future__ import annotations

import json
from pathlib import Path

from hyperspace import loadable, machinestore
from hyperspace.library import group_folder

# the six analyzer bands, lanes 0-5, each pushing one rotation plane
BAND_PLANES = ("ZW", "XW", "YW", "XY", "XZ", "YZ")


def patch(name: str, *, graph: dict | None = None, values: dict | None = None,
          routes: list | None = None, desk: list | None = None,
          macros: dict | None = None) -> dict:
    """A loadable patch document named `name`, holding only what is given."""
    doc: dict = {"schema": loadable.SAVE_SCHEMA, "name": name,
                 "graph": graph if graph is not None else {"frame": "wired"},
                 "values": dict(values or {})}
    if routes is not None:
        doc["routes"] = list(routes)
    if desk is not None:
        doc["desk"] = list(desk)
    if macros is not None:
        doc["macros"] = dict(macros)
    return doc


def plain(name: str = "PLAIN") -> dict:
    """The shape into the scene into All outputs, the hands in a scene of
    their own laid over: no effect, no route, no desk row, no macro."""
    return patch(name, graph={"frame": "wired",
                              "nodes": [{"kind": "hands"}, {"kind": "scene", "instance": 2}],
                              "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                        {"from": "scene", "to": "composite.1.under"},
                                        {"from": "hands.1", "to": "scene.2.geometry"},
                                        {"from": "scene.2", "to": "composite.1.over"},
                                        {"from": "composite.1", "to": "output.all.image"}]})


def modulated(name: str = "MODULATED") -> dict:
    """A patch with a little of everything the GRAPH and ROUTING pages draw:

    - the graph: the shape into the scene, the scene through acid then palette
      into All outputs, the pattern onto the faces, the hands laid over;
      acid and palette on;
    - routes: each band lane 0-5 pushes its rotation plane (`BAND_PLANES`,
      ±0.0625, scaled by the analyzer's drive, `band.analyzer.gain`) and `pattern.1.mod.<k>` (0.35); LFO 1
      pushes `shape.1.speed` (0.25);
    - LFO 1 at depth 1 (`lfo.1.depth`);
    - two desk rows: knob `cc:0:48` absolute onto `shape.1.bright`, `cc:0:49`
      onto `shape.1.speed`.
    """
    wires = [{"from": "shape.1", "to": "scene.geometry"},
             {"from": "scene", "to": "acid.1.slot.1.image"},
             {"from": "acid.1.slot.1", "to": "palette.1.slot.1.image"},
             {"from": "palette.1.slot.1", "to": "composite.1.under"},
             {"from": "pattern.1", "to": "shape.1.faces"},
             {"from": "hands.1", "to": "scene.2.geometry"},
             {"from": "scene.2", "to": "composite.1.over"},
             {"from": "composite.1", "to": "output.all.image"}]
    routes = [{"source": f"lane@analyzer:{k}", "target": f"shape.1.rate.{p}", "op": "push",
               "value": 0.0625 if k % 2 == 0 else -0.0625, "scale": "band.analyzer.gain"}
              for k, p in enumerate(BAND_PLANES)]
    routes += [{"source": f"lane@analyzer:{k}", "target": f"pattern.1.mod.{k}", "op": "push",
                "value": 0.35}
               for k in range(len(BAND_PLANES))]
    routes.append({"source": "lfo:1", "target": "shape.1.speed", "op": "push", "value": 0.25})
    desk = [{"source": "cc:0:48", "target": "shape.1.bright", "op": "abs", "feedback": "ring"},
            {"source": "cc:0:49", "target": "shape.1.speed", "op": "abs", "feedback": "ring"}]
    return patch(name, graph={"frame": "wired",
                              "nodes": [{"kind": "hands"}, {"kind": "scene", "instance": 2}],
                              "wires": wires},
                 values={"acid.1.on": True, "palette.1.on": True, "lfo.1.depth": 1.0},
                 routes=routes, desk=desk)


def put(home: Path, *docs: dict, folder: str | None = None) -> list[Path]:
    """Write each patch document into `home`'s library as `<name>.json`
    (under `folder` if given); returns the paths."""
    out = []
    base = Path(home) / group_folder("loadable")
    if folder:
        base = base / folder
    base.mkdir(parents=True, exist_ok=True)
    for doc in docs:
        p = base / f"{doc['name']}.json"
        p.write_text(json.dumps(doc, indent=1) + "\n")
        out.append(p)
    return out


def meta(bank: list[str | None], startup: str | None = None) -> dict:
    """The meta controller's state as its store holds it: `bank` its slots in
    order (None for an empty one), `startup` the patch a launch and Home bring up."""
    return {"bank": list(bank), "startup": startup}


def put_meta(home: Path, state: dict) -> Path:
    """Write the meta controller's `state` into `home`'s store, as a launch reads it."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    machinestore.write(home, machinestore.META, state)
    return home / machinestore.FILE
