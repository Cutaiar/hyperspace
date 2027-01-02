// @label Accumulate
// @order 35
// @family field
// @makes field
// @takes image field
// @hook accumulate
// @tip A field that builds up: what comes in is added, every 1/60 s, to what it already
// @tip holds, so a steady push becomes a growing speed. Gravity: force-fall into it and it
// @tip into a Mosh, and things fall faster and faster. Keep is how much of what it holds
// @tip stays each 1/60 s: 1 builds up for ever, below 1 it settles at a top speed (rain,
// @tip not a stone). Limit caps it. Carry moves what it holds along itself, as a fluid's
// @tip speed moves with it. Mode freeze holds it as it is; empty clears it (wire a pad).

// The Python half (`hyperspace/accumhook.py`) steps what it holds once a chain frame,
// in float32 at the input's size, and binds it on unit 2. A vector field in is held
// as a pair, a scalar as its value; this pass hands on what is held, as the input's kind
uniform int   u_mode;    // @param choice [build|freeze|empty] 0 radio "Mode" Build: adds what comes in. Freeze: holds what it has, adding nothing. Empty: holds nothing.
uniform float u_keep;    // @param 0 1 0.95 knob "Keep" How much of what it holds stays each 1/60 s: 1 builds up for ever, 0.95 settles at 20 times the push, 0 holds nothing.
uniform float u_limit;   // @param 0 1 0 knob "Limit" The most it may hold, frame heights per 1/60 s for a vector: longer is scaled down to it. 0: no limit.
uniform float u_carry;   // @param 0 1 0 knob "Carry" Moves what it holds along itself each 1/60 s, this share of the way: 1 as a fluid's speed moves with it, 0 not at all. Each pixel looks back along its own speed, so where it holds none nothing arrives: it carries what rides on a flow, not a lone patch into still field.

// set by accumhook.py each pass, never params
uniform sampler2D u_held;   // what it holds (unit 2)
uniform int u_held_on;      // 1 once it holds anything

vec4 effect(vec2 uv) {
    vec4 f = field_in(uv);
    vec4 h = u_held_on != 0 ? field_at(u_held, uv) : vec4(0.0);
    return f.a > 0.5 ? as_vector(h.xy) : as_scalar(h.x);
}
