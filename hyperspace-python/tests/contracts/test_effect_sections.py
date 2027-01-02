"""A file's `@section` lines set its strip out: every param in exactly one, knobs
side by side, a choice and a square each a row of its own."""

from __future__ import annotations

from hyperspace import fx


def test_every_param_of_a_sectioned_effect_is_in_a_section():
    laid = 0
    for path in sorted(fx.FX_DIR.glob("*.glsl")):
        if "// @section" not in path.read_text():
            continue
        spec = fx.parse(path.stem, path.read_text())
        titles = [s["title"] for s in fx.sections(spec)]
        assert titles and fx.MORE not in titles, path.stem
        laid += 1
    assert laid > 10


SOURCE = """// @label Probe
// @section "Play" folded amount size look x y
// @pair u_x u_y "Place"
uniform float u_amount; // @param 0 1 0 knob "Amount" A.
uniform float u_size;   // @param 0 1 0 knob "Size" B.
uniform float u_x;      // @param -1 1 0 "X" An axis.
uniform float u_y;      // @param -1 1 0 "Y" An axis.
uniform int   u_look;   // @param choice [a|b] 0 radio "Look" C.
vec4 effect(vec2 uv) { return src(uv); }
"""


def test_a_section_rows_knobs_together_and_gives_a_choice_and_a_square_their_own():
    (got,) = fx.sections(fx.parse("probe", SOURCE))
    assert got["title"] == "Play" and got["folded"]
    assert got["rows"] == [["amount", "size"], ["look"], [{"keys": ["x", "y"], "label": "Place"}]]
