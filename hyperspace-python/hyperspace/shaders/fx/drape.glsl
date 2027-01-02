// @label Drape
// @blend mix
// @tip Drapes the picture over the shape: wire the scene's relief (scene.relief) into its aux,
// @tip and the picture is bent over the shape's surface, lit by it, and cut to its outline.
// @tip Height is how tall the relief stands, Smooth how far its facets are rounded off,
// @tip Bend how far the picture slides over a slope. Nothing in the aux passes the picture
// @tip through as it is.

// The aux is the relief (`render.ReliefTarget`): each pixel the height of
// the nearest face toward the eye, 0..1, as grey, alpha 1 where a face is.
// The slope at a pixel is a least-squares plane through two rings of eight
// taps (radius Smooth and half of it) about it — a ring of N taps at
// radius r about p gives grad ≈ 2 / (N r²) · Σ (h_i − h_p) o_i — so one pass
// both smooths and differentiates. A tap off the shape reads as level with
// the pixel, so the outline is no cliff; near the outline, where the
// surface turns away and few taps land on it, the slope eases off by the
// share that do and is held under SLOPE_MOST. The bend is gentler again:
// it saturates, s / (1 + |s|), and fades out before the lighting does
// (BEND_ON), since a steep slope that changes fast between pixels sends
// neighbours to far-apart parts of the picture and tears it into stripes.
// Heights and offsets are in frame heights: x is scaled by the aspect on
// its way into uv.
// @section "Surface" height smooth bend
// @section "Light" light shade shine
uniform float u_height;  // @param 0 1 0.35 knob "Height" The relief's depth range: how far the shape's nearest point stands in front of its middle, in frame heights. Up exaggerates the relief (steeper slopes, deeper light and shade, more bend); down flattens it, 0 flat.
uniform float u_smooth;  // @param 0 0.1 0.02 knob "Smooth" How far the slopes are read around each pixel, in frame heights: 0 keeps every facet's edge sharp; more rounds the shape off like cloth.
uniform float u_bend;    // @param 0 0.2 0.025 knob "Bend" How far the picture slides over a slope, in frame heights for a slope of one.
uniform float u_light;   // @param 0 6.2832 2.25 wrap knob "Light" The direction the light comes from across the frame, radians (0 from the right, a quarter turn from above).
uniform float u_shade;   // @param 0 1 1 knob "Shade" How much the surface's light and shade show: 0 the picture only bent.
uniform float u_shine;   // @param 0 1 0.35 knob "Shine" The highlight where the surface faces between the light and the eye.

const float SLOPE_MOST = 2.0;
// the share of the slope's taps on the shape below which the bend is gone,
// and from which it is whole
const vec2 BEND_ON = vec2(0.75, 1.0);

// the relief's height at uv, or `level` off the shape; `on` counts the taps
// that land on it
float relief_at(vec2 uv, float level, inout float on) {
    vec4 a = aux(uv);
    if (a.a <= 0.5) return level;
    on += 1.0;
    return a.r / a.a;
}

// the slope of the relief's height (frame heights per frame height) at uv;
// `on` the share of its taps that landed on the shape
vec2 slope(vec2 uv, float h, out float on) {
    float r = max(u_smooth, 1.5 / u_res.y);
    vec2 to_uv = vec2(u_res.y / u_res.x, 1.0);
    vec2 g = vec2(0.0);
    on = 0.0;
    for (int ring = 1; ring <= 2; ring++) {
        float rr = r * float(ring) * 0.5;
        vec2 s = vec2(0.0);
        for (int i = 0; i < 8; i++) {
            float a = TAU * (float(i) + 0.5 * float(ring - 1)) / 8.0;
            vec2 o = rr * vec2(cos(a), sin(a));
            s += (relief_at(uv + o * to_uv, h, on) - h) * o;
        }
        g += s * (2.0 / (8.0 * rr * rr));
    }
    on /= 16.0;
    g *= 0.5 * u_height * smoothstep(0.5, 1.0, on);
    float m = length(g);
    return m > SLOPE_MOST ? g * (SLOPE_MOST / m) : g;
}

vec4 effect(vec2 uv) {
    if (u_aux_on == 0)
        return src(uv);
    vec4 here = aux(uv);
    if (here.a <= 0.5)
        return vec4(0.0);
    float h = here.r / here.a;
    float on;
    vec2 s = slope(uv, h, on);
    vec2 push = s / (1.0 + length(s)) * smoothstep(BEND_ON.x, BEND_ON.y, on);
    vec4 c = src(uv - push * u_bend * vec2(u_res.y / u_res.x, 1.0));
    vec3 n = normalize(vec3(-s, 1.0));
    vec3 l = normalize(vec3(0.71 * cos(u_light), 0.71 * sin(u_light), 0.7));
    float lit = 0.35 + 0.75 * max(dot(n, l), 0.0);
    float spec = pow(max(dot(n, normalize(l + vec3(0.0, 0.0, 1.0))), 0.0), 40.0);
    vec3 rgb = c.rgb * mix(1.0, lit, u_shade) + u_shine * spec * c.a;
    return vec4(rgb, c.a);
}
