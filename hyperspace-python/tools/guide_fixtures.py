"""Write the TESTING-GUIDE's start fixtures (tests/fixtures/presets/) from
hands-glass-only.json, each loaded and saved through hyperspace.headless.resave
(the app's own load and save), and check each reads back with no load notes.

    uv run python tools/guide_fixtures.py tests/fixtures/presets
"""
import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hyperspace import headless
from hyperspace.graph import read_graph

BASE = json.loads((ROOT / "tests/fixtures/presets/hands-glass-only.json").read_text())
OUT = Path(sys.argv[1])

# the shared chain: the scene, the trail group, composite.1 adds it, acid.1
CHAIN_NODES = [
  {"kind": "hands"},
  {"kind": "composite", "blend": "add"},
  {"kind": "effect", "file": "fade"}, {"kind": "resize"}, {"kind": "delay"},
  {"kind": "effect", "file": "trail"}, {"kind": "matte"}, {"kind": "cut"},
  {"kind": "cut", "instance": 2}, {"kind": "camera"},
]
CHAIN_WIRES = [
  ("scene", "fade.1.slot.1.image"), ("fade.1.slot.1", "resize.1.image"),
  ("resize.1", "delay.1.image"), ("delay.1", "trail.1.slot.1.stack"),
  ("trail.1.slot.1", "cut.1.image"), ("scene", "matte.1.image"),
  ("matte.1", "cut.1.mask"), ("cut.1", "cut.2.image"), ("scene.cover", "cut.2.mask"),
  ("camera.1", "scene.camera"), ("shape.1", "scene.geometry"),
  ("scene", "composite.1.under"), ("cut.2", "composite.1.over"),
  ("composite.1", "acid.1.slot.1.image"), ("pattern.1", "shape.1.faces"),
]
TRAIL_GROUP = {"id": "group.1", "name": "trail", "nodes": ["render:fade.1", "render:resize.1",
  "render:delay.1", "render:trail.1", "render:matte.1", "render:cut.1", "render:cut.2"], "open": False}

def base_values(drop=("composite.3.", "composite.4.", "hands.2.")):
    v = {k: x for k, x in BASE["values"].items() if not k.startswith(drop)}
    return v

def doc(name, note, values, nodes, wires, groups=(), keys=("fade.1.slot.1",)):
    d = {"schema": BASE["schema"], "name": name, "note": note, "values": values,
         "routes": [], "macros": {}, "units": dict(BASE["units"]),
         "groups": [copy.deepcopy(TRAIL_GROUP), *groups],
         "graph": {"frame": "wired", "nodes": nodes,
                   "wires": [{"from": a, "to": b} for a, b in wires], "keys": list(keys)}}
    return d

GUIDE = [("hands.1", "hands.1.guide.hands"), ("camera.1", "hands.1.guide.camera"),
         ("hands.1.guide", "composite.2.over")]
HANDS_IN_SCENE = [("hands.1", "scene.geometry")]
F = {}

# hands 1 drawn in the scene as lines; the guide over All outputs
v = base_values(); v["hands.1.draw"] = 1
F["hands-lines"] = doc("hands-lines",
  "A test fixture: hands 1 drawn in the scene as lines, bent by the acid with the scene and trailing with it; its guide laid over All outputs' picture.",
  v, CHAIN_NODES + [{"kind": "composite", "instance": 2}],
  CHAIN_WIRES[:10] + HANDS_IN_SCENE + CHAIN_WIRES[10:] + [("acid.1.slot.1", "composite.2.under")] + GUIDE + [("composite.2", "output.all.image")],
  groups=[{"id": "group.2", "name": "hands overlay", "nodes": ["render:composite.2"], "open": False}])

# the same, drawn solid
d = copy.deepcopy(F["hands-lines"]); d["name"] = "hands-solid"; d["values"]["hands.1.draw"] = 0
d["note"] = "A test fixture: hands 1 drawn solid in the scene, bent by the acid with the scene and trailing with it; its guide laid over All outputs' picture."
F["hands-solid"] = d

# a second acid after the first
d = copy.deepcopy(F["hands-lines"]); d["name"] = "two-acids"
d["note"] = "A test fixture: hands-lines with a second acid after the first, its own twist."
d["values"].update({"acid.2.on": True, "acid.2.twist": 0.3})
w = d["graph"]["wires"]
for x in w:
    if x["from"] == "acid.1.slot.1": x["from"] = "acid.2.slot.1"
w.append({"from": "acid.1.slot.1", "to": "acid.2.slot.1.image"})
d["graph"]["nodes"].append({"kind": "effect", "file": "acid", "instance": 2})
F["two-acids"] = d

# hands in a scene of their own, laid over the picture depth-aware
v = base_values(); v["hands.1.draw"] = 0
F["hands-depth"] = doc("hands-depth",
  "A test fixture: hands 1 in a scene of their own (scene 2), laid over the acid's picture by a depth-aware composite that reads the shape's scene depth; the guide over that.",
  v, CHAIN_NODES + [{"kind": "composite", "instance": 2}, {"kind": "composite", "instance": 3, "blend": "depth"},
                    {"kind": "scene", "instance": 2}],
  CHAIN_WIRES + [("hands.1", "scene.2.geometry"), ("camera.1", "scene.2.camera"),
                 ("acid.1.slot.1", "composite.3.under"), ("scene.2", "composite.3.over"),
                 ("scene.depth", "composite.3.depth"),
                 ("composite.3", "composite.2.under")] + GUIDE + [("composite.2", "output.all.image")],
  groups=[{"id": "group.2", "name": "hands overlay", "nodes": ["render:hands.1", "render:scene.2", "render:composite.3"], "open": False},
          {"id": "group.3", "name": "hands overlay", "nodes": ["render:composite.2"], "open": False}])

# the palette on the hands only: hands in a scene of their own, recoloured, laid over
v = base_values(); v["hands.1.draw"] = 0
v.update({"palette.1.on": True, "palette.1.mix": 1.0, "palette.1.hue_from": 170.0, "palette.1.hue_to": 230.0})
F["palette-hands"] = doc("palette-hands",
  "A test fixture: hands 1 in a scene of their own (scene 2) recoloured by the palette to blue-cyan, laid over the acid's picture; the shape keeps its colours; the guide over that.",
  v, CHAIN_NODES + [{"kind": "composite", "instance": 2}, {"kind": "composite", "instance": 3},
                    {"kind": "scene", "instance": 2}, {"kind": "effect", "file": "palette"}],
  CHAIN_WIRES + [("hands.1", "scene.2.geometry"), ("camera.1", "scene.2.camera"),
                 ("scene.2", "palette.1.slot.1.image"),
                 ("acid.1.slot.1", "composite.3.under"), ("palette.1.slot.1", "composite.3.over"),
                 ("composite.3", "composite.2.under")] + GUIDE + [("composite.2", "output.all.image")],
  groups=[{"id": "group.2", "name": "hands overlay", "nodes": ["render:hands.1", "render:scene.2", "render:palette.1", "render:composite.3"], "open": False},
          {"id": "group.3", "name": "hands overlay", "nodes": ["render:composite.2"], "open": False}])

# the palette on output 2 only
d = copy.deepcopy(F["hands-lines"]); d["name"] = "palette-glass"
d["note"] = "A test fixture: hands-lines with the palette folding output 2's picture to blue-cyan; All outputs (output 1) keeps its colours."
d["values"].update({"palette.1.on": True, "palette.1.mix": 1.0, "palette.1.hue_from": 170.0, "palette.1.hue_to": 230.0})
d["graph"]["nodes"].append({"kind": "effect", "file": "palette"})
d["graph"]["wires"] += [{"from": "composite.2", "to": "palette.1.slot.1.image"},
                        {"from": "palette.1.slot.1", "to": "output.2.image"}]
F["palette-glass"] = d

# two palettes, one per output
d = copy.deepcopy(F["palette-glass"]); d["name"] = "two-palettes"
d["note"] = "A test fixture: two palettes after the guide, palette 1 (blue-cyan) into output 1, palette 2 (orange-red) into output 2."
d["values"].update({"palette.2.on": True, "palette.2.mix": 1.0, "palette.2.hue_from": 0.0, "palette.2.hue_to": 60.0})
d["graph"]["nodes"].append({"kind": "effect", "file": "palette", "instance": 2})
d["graph"]["wires"] = [x for x in d["graph"]["wires"] if x["to"] != "output.2.image"] + [
    {"from": "palette.1.slot.1", "to": "output.1.image"},
    {"from": "composite.2", "to": "palette.2.slot.1.image"},
    {"from": "palette.2.slot.1", "to": "output.2.image"}]
F["two-palettes"] = d

# a second acid between the scene and the trail
v = base_values(); v["hands.1.draw"] = 1
v.update({"acid.2.on": True, "acid.2.bend": 0.2, "acid.2.twist": 0.3, "acid.2.reach": 10.0, "acid.2.breathe": 0.35})
cw = [(("acid.2.slot.1", b) if a == "scene" and b in ("fade.1.slot.1.image",) else (a, b)) for a, b in CHAIN_WIRES]
F["acid-scene"] = doc("acid-scene",
  "A test fixture: a second acid between the scene and the trail, so the trail holds the heaved shape; hands 1 in the scene as lines; the guide over All outputs.",
  v, CHAIN_NODES + [{"kind": "composite", "instance": 2}, {"kind": "effect", "file": "acid", "instance": 2}],
  [("scene", "acid.2.slot.1.image")] + cw[:10] + HANDS_IN_SCENE + cw[10:] + [("acid.1.slot.1", "composite.2.under")] + GUIDE + [("composite.2", "output.all.image")],
  groups=[{"id": "group.2", "name": "hands overlay", "nodes": ["render:composite.2"], "open": False}])

# two outputs by wires: output 2 shows the scene through a second acid only
d = copy.deepcopy(F["palette-glass"]); d["name"] = "wired-outputs"
d["note"] = "A test fixture: output 1 shows the acid look folded to blue-cyan by the palette; output 2 shows the shape's scene through a second acid alone, no trail, no palette, no hands."
d["values"].update({"acid.2.on": True, "acid.2.twist": 0.3, "acid.2.bend": 0.04, "acid.2.reach": 10.0, "acid.2.breathe": 0.35})
d["graph"]["nodes"] = [n for n in d["graph"]["nodes"]] + [{"kind": "effect", "file": "acid", "instance": 2}, {"kind": "scene", "instance": 2}]
d["graph"]["wires"] = [x for x in d["graph"]["wires"] if x["to"] != "output.2.image"] + [
    {"from": "palette.1.slot.1", "to": "output.1.image"},
    {"from": "shape.1", "to": "scene.2.geometry"}, {"from": "camera.1", "to": "scene.2.camera"},
    {"from": "scene.2", "to": "acid.2.slot.1.image"},
    {"from": "acid.2.slot.1", "to": "output.2.image"}]
F["wired-outputs"] = d

OUT.mkdir(parents=True, exist_ok=True)
for name, d in F.items():
    read_graph(d["graph"])
    src = Path(tempfile.mkdtemp()) / f"{name}.json"
    src.write_text(json.dumps(d))
    data, notes, loaded, unknown = headless.resave(src, Path(tempfile.mkdtemp()))
    (OUT / f"{name}.json").write_bytes(data)
    # read back: a second resave is a fixed point
    data2, notes2, _, unknown2 = headless.resave(OUT / f"{name}.json", Path(tempfile.mkdtemp()))
    print(name, len(data), "notes:", notes, "unknown:", unknown, "fixed:", data == data2, notes2, unknown2)

# hands-split: output 2 (the projector) the chain with hands 1 solid in the shape;
# output 1 (the glass) hands 1 alone in a scene of their own, on black
d = copy.deepcopy(F["hands-solid"]); d["name"] = "hands-split"
d["note"] = "A test fixture: output 2 shows the shape with hands 1 solid inside it, bent by the acid; output 1 shows hands 1 alone in a scene of their own, unbent, on black."
d["graph"]["nodes"].append({"kind": "scene", "instance": 2})
d["graph"]["wires"] = [x for x in d["graph"]["wires"] if x["to"] != "output.all.image"] + [
    {"from": "composite.2", "to": "output.2.image"},
    {"from": "hands.1", "to": "scene.2.geometry"}, {"from": "camera.1", "to": "scene.2.camera"},
    {"from": "scene.2", "to": "output.1.image"}]
F2 = {"hands-split": d}
for name, d in F2.items():
    read_graph(d["graph"])
    src = Path(tempfile.mkdtemp()) / f"{name}.json"
    src.write_text(json.dumps(d))
    data, notes, loaded, unknown = headless.resave(src, Path(tempfile.mkdtemp()))
    (OUT / f"{name}.json").write_bytes(data)
    data2, notes2, _, unknown2 = headless.resave(OUT / f"{name}.json", Path(tempfile.mkdtemp()))
    print(name, len(data), "notes:", notes, "unknown:", unknown, "fixed:", data == data2, notes2, unknown2)
