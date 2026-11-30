"""A free graph's run, migrated to the wired frame."""

from __future__ import annotations

from pathlib import Path

from hyperspace import fx
from tools.migration import graphmigrate as M

ROOT = Path(__file__).resolve().parents[2] / "hyperspace"
EFFECTS = {p.stem: fx.parse(p.stem, p.read_text())
           for p in [*(ROOT / "shaders" / "fx").glob("*.glsl"),
                     *(ROOT / "shaders" / "fx" / "retired").glob("*.glsl")]
           if not p.stem.startswith("_")}
SPECS = {n: (s.order, s.mix) for n, s in EFFECTS.items()}


def wires_of(section: dict) -> set[tuple[str, str]]:
    return {(w["from"], w["to"]) for w in section.get("wires", [])}


def test_a_free_graph_run_becomes_wires_to_all_outputs():
    doc = {"values": {"fx.acid.on": True},
           "graph": {"nodes": [], "wires": [{"from": "frame", "to": "acid.image"},
                                            {"from": "acid", "to": "fx.image"}]}}
    out, _ = M.migrate(doc, SPECS)
    got = wires_of(out["graph"])
    assert {("lookback", "acid.image"), ("acid", "output.all.image")} <= got
    assert not any(x in ("frame", "fx") for a, b in got for x in (a, b.rpartition(".")[0]))
