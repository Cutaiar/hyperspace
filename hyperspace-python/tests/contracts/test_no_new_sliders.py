"""No effect gains a slider: a new continuous control is a knob.

The strip draws a continuous param as a slider when its `@param` line says
nothing, so a missing `knob` flag is easy to miss and easy to copy. A param is
a slider here unless it has the flag, is an axis of a square or a volume
(`@pair`, `@volume`), or is named in the sections its effect's Python half sets
out, which draw knobs. ENGINEERING §6 "Choosing a control" says which control
suits which value.

`KNOWN` is how many sliders each older effect file still has, for the DEBT
entry `sliders-in-older-strips`. A count may fall, never rise, and one that
fell fails until its number here is lowered, so the list only shrinks. A file
that is not in it may have none.
"""

from __future__ import annotations

from hyperspace import fx

KNOWN: dict[str, int] = {
    "accumulate": 3, "acid": 4, "blend": 2, "blocks": 7, "bloom": 6, "cellaction": 1,
    "cells": 4, "colour": 1, "curve": 1, "deconverge": 2, "displace": 2, "doublevision": 3,
    "drape": 5, "dream": 4, "edges": 2, "fade": 1, "flow": 1, "fractals": 5, "glimmer": 5,
    "grain": 7, "grow": 6, "hueturn": 2, "kaleido": 3, "line": 1, "mosh": 5, "nest": 6,
    "noise": 2, "octaves": 4, "oilslick": 8, "palette": 21, "plasma": 4, "prism": 5, "read": 1,
    "rings": 1, "scale": 2, "shake": 5, "spokes": 1, "swirl": 5, "testcard": 5, "trail": 2,
    "tripcolour": 2, "warp": 3, "wave": 5, "waveform": 4, "wavetable": 11, "wobble": 3,
    "zoomblur": 2,
}


def _in_sections(spec: fx.EffectSpec) -> set[str]:
    laid = getattr(fx.HOOKS.get(spec.hook), "SECTIONS", ())
    cells = [cell for section in laid for row in section["rows"] for cell in row]
    return {key for cell in cells for key in ((cell,) if isinstance(cell, str) else cell[:2])}


def sliders(spec: fx.EffectSpec) -> list[str]:
    """The keys of `spec`'s params that the strip draws as sliders."""
    other = _in_sections(spec) | {key for pad in spec.pads for key in pad.keys}
    return [p.key for p in spec.params if not (p.choices or p.knob or p.key in other)]


def _found() -> dict[str, list[str]]:
    files = sorted(p for p in fx.FX_DIR.glob("*.glsl") if not p.name.startswith("_"))
    return {p.stem: got for p in files if (got := sliders(fx.parse(p.stem, p.read_text())))}


def test_no_effect_gains_a_slider():
    more = {name: keys for name, keys in _found().items() if len(keys) > KNOWN.get(name, 0)}
    assert not more, (
        "a new continuous control is a knob: add the `knob` flag to its @param line, or choose "
        f"the control its value asks for (ENGINEERING §6, Choosing a control). Sliders in: {more}")


def test_the_list_of_older_sliders_only_shrinks():
    found = _found()
    fewer = {name: len(found.get(name, ())) for name, n in KNOWN.items() if len(found.get(name, ())) < n}
    assert not fewer, f"lower these in KNOWN (drop a file at 0): {fewer}"


SOURCE = """// @label Probe
uniform float u_plain;  // @param 0 1 0 "Plain" A slider.
uniform float u_round;  // @param 0 1 0 knob "Round" A knob.
uniform float u_x;      // @param -1 1 0 "X" An axis.
uniform float u_y;      // @param -1 1 0 "Y" An axis.
uniform int   u_lit;    // @param choice [off|on] 0 "Lit" A switch.
// @pair u_x u_y "Place"
vec4 effect(vec2 uv) { return src(uv); }
"""


def test_a_slider_is_told_from_a_knob_a_square_and_a_switch():
    assert sliders(fx.parse("probe", SOURCE)) == ["plain"]
