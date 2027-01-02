// @label Swirl
// @family field
// @speed 1
// @clock u_drift_t drift*scale
// DEBT: noise-drift-precision
// @makes field
// @takes image field
// @pair u_cx u_cy "Centre"
// @tip Bends a motion: a vector field in (a Flow's), the same field out with a turn, a
// @tip whirl and a wander added, for the motion a Mosh drags by. Curl turns every vector.
// @tip Swirl adds a push round the Centre, strongest within Radius of it; below 0 it
// @tip turns clockwise. Noise adds a smooth random push, Scale blobs to a frame height,
// @tip that Drift slides under the frame. Each is off at 0, and with all three off the
// @tip field passes through as it came. Pushes are in frame heights per 1/60 s, as a
// @tip Flow's motion is.

// A scalar field in is read as a push along x (`field_vector`); out is always a
// vector unless every knob is off, when the field is returned untouched
// @section "Curl" curl swirl radius cx cy
// @section "Noise" noise scale drift
uniform float u_curl;   // @param -3.1416 3.1416 0 bipolar knob "Curl" Turns every vector of the field by this angle, radians: a quarter turn sends the motion across the way it went.
uniform float u_swirl;  // @param -0.05 0.05 0 bipolar knob "Swirl" A push round the Centre, frame heights per 1/60 s at its strongest: above 0 anticlockwise, below 0 clockwise.
uniform float u_radius; // @param 0.02 2 0.4 log knob "Radius" How far from the Centre the swirl reaches, frame heights: it fades to nothing past about twice this.
uniform float u_cx;     // @param -1 1 0 "Centre X" Where the swirl turns about: −1 the left edge … +1 the right.
uniform float u_cy;     // @param -1 1 0 "Centre Y" Where the swirl turns about: −1 the bottom … +1 the top.
uniform float u_noise;  // @param 0 0.05 0 knob "Noise" A smooth random push added everywhere, frame heights per 1/60 s at most.
uniform float u_scale;  // @param 0.25 32 2 log knob "Scale" The noise's blobs to a frame height.
uniform float u_drift;  // @param 0 8 0.5 knob "Drift" How fast the noise slides under the frame; 0 holds it still. A step changes the speed, never where the noise is.

vec4 effect(vec2 uv) {
    vec4 f = field_in(uv);
    if (u_curl == 0.0 && u_swirl == 0.0 && u_noise == 0.0) return f;
    vec2 v = rot(u_curl) * field_vector(f, 0.0);
    vec2 d = from_point(uv, u_cx, u_cy);
    float r = length(d);
    if (r > 1e-5) {
        float k = r / max(u_radius, 1e-3);
        v += u_swirl * exp(-k * k) * vec2(-d.y, d.x) / r;
    }
    vec2 p = centred(uv) * u_scale + vec2(u_drift_t) * 0.1;
    v += u_noise * 2.0 * perlin2(p);
    return vec4(v, f.a > 0.5 ? f.z : 0.0, 1.0);
}
