"""A Wave look as a patch of primitives — the mapping the proof
(`tests/graph/test_knob_fields.py`) and the field example use.

    point.1 ─▶ <along>.1.field, <along>.2.field      (Centre X / Y)
    <along>.1 (Line, Rings or Spokes; a value)  ─▶ waveform.1 ─▶ combine.1.field
    <along>.2 (the same; the push's way)        ─▶ combine.1.image
    combine.1 (multiply) ─▶ displace.1.field;  the picture ─▶ displace.1.image

Wave's push is a way (the measure's direction: squeeze; a quarter turn on:
slide) scaled by the waveform's value, then Amount, then the split. The Point
is always wired: a measure with none counts from the middle by other
arithmetic (`centred`), an ulp apart from wave.glsl's `from_point`."""

from __future__ import annotations

ALONG = ("line", "rings", "spokes")      # Wave's Along → the measure's file


def nodes(v: dict) -> list[dict]:
    m = ALONG[v["along"]]
    return [{"kind": "effect", "file": "point"},
            {"kind": "effect", "file": m},
            {"kind": "effect", "file": m, "instance": 2},
            {"kind": "effect", "file": "waveform"},
            {"kind": "effect", "file": "combine"},
            {"kind": "effect", "file": "displace"}]


def wires(v: dict) -> list[dict]:
    m = ALONG[v["along"]]
    return [{"from": "point.1.slot.1", "to": f"{m}.1.slot.1.field"},
            {"from": "point.1.slot.1", "to": f"{m}.2.slot.1.field"},
            {"from": f"{m}.1.slot.1", "to": "waveform.1.slot.1.image"},
            {"from": f"{m}.2.slot.1", "to": "combine.1.slot.1.image"},
            {"from": "waveform.1.slot.1", "to": "combine.1.slot.1.field"},
            {"from": "combine.1.slot.1", "to": "displace.1.slot.1.field"}]


def wave_patch(v: dict) -> dict[str, dict]:
    """Wave's values (`wave.1.<key>` without the prefix) → each node's."""
    m, on = ALONG[v["along"]], v.get("on", True)
    place = {"scale": 1.0, "on": on, **({"angle": v["angle"]} if m == "line" else {})}
    return {
        "point": {"x": v["cx"], "y": v["cy"], "on": on},
        m: {**place, "out": 0},
        f"{m}.2": {**place, "out": 1 if v["push"] == 1 else 2},   # squeeze: along; slide: across
        "waveform": {"waves": v["waves"], "shape": v["shape"], "round": 1 if v["along"] == 2 else 0,
                     "drift": v["drift"], "steps": v["steps"], "speed": v["speed"], "on": on},
        "combine": {"how": 1, "on": on},
        "displace": {"amount": v["amount"], "split": v["split"], "mix": v["mix"],
                     "blend": v["blend"], "on": on},
    }
