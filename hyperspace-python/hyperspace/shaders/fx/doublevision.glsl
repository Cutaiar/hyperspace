// @label Double vision
// @order 30
// @blend mix
// @speed 0.5
// @cycle 12.566370614
// @tip Noita's drunk double vision (drugged_doublevision_amount): a ghost of the frame
// @tip blended over it, offset along a slow circle.

uniform float u_amount;  // @param 0 12 0.5 amount knob "Amount" The ghosts' offset, in half-percents of the frame: 1 is 0.5% of its width across and of its height up and down (Noita's drunk stage).
uniform float u_ghost;   // @param 0 1 0.5 knob "Ghost" The ghost's weight; Noita blends half and half.
uniform int u_copies;    // @param 1 4 1 knob "Copies" Ghosts spaced around the circle.

vec4 effect(vec2 uv) {
    vec4 c = src(uv);
    vec4 g = vec4(0.0);
    for (int k = 0; k < u_copies; k++) {
        float a = u_phase * 0.5 + float(k) * TAU / float(u_copies);
        g += src(uv + 0.005 * vec2(cos(a), sin(a)) * u_amount);
    }
    return mix(c, g / float(u_copies), u_ghost);
}
