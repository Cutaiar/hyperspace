// @label Cymatics
// @family generators
// @blend mix
// @speed 1
// @takes image none
// @clock u_shimmer_t shimmer 1
// @pair u_drive_x u_drive_y "Drive"
// @tip A generator: a metal plate shaken at one frequency, as Chladni showed it. At a
// @tip plate's own frequencies it rings in a standing wave, and sand scattered on it is
// @tip thrown off where it moves and gathers on the still lines between. Sweep Frequency
// @tip and the pattern forms, breaks up and forms again; between them the sand lies where
// @tip it fell. A bigger, thinner or softer plate rings lower. Plate is its field.

uniform int u_shape;      // @param choice [square|rectangle|circle] 0 "Shape" The plate: a square, a rectangle (Aspect says how long) or a circle.
uniform float u_hz;       // @param 20 8000 833 log "Frequency" How fast it is shaken, Hz. The plate answers only near its own frequencies.
uniform float u_size;     // @param 5 100 24 log "Size" The plate across, cm (a rectangle's long side). A teaching plate is 24.
uniform float u_aspect;   // @param 0.2 1 0.6 unipolar "Aspect" Rectangle only: its short side over its long side.
uniform float u_thick;    // @param 0.2 5 1 log "Thickness" mm. A thicker plate is stiffer and rings higher.
uniform int u_material;   // @param choice [steel|aluminium|brass|glass] 0 "Material" Steel, aluminium and glass ring about alike; brass a third lower.
uniform float u_q;        // @param 2 300 30 log "Ring" How sharply each frequency rings (the Q): high, a pattern only right on it; low, neighbours blend.
uniform float u_power;    // @param 0 16 8 unipolar "Power" How hard it is shaken. Below 1 no sand moves; higher, it clears more and the lines thin.
uniform float u_drive_x;  // @param -1 1 0 bipolar "Drive X" Where it is shaken, across: −1 one edge, 0 the middle, 1 the other.
uniform float u_drive_y;  // @param -1 1 0 bipolar "Drive Y" Where it is shaken, up and down. Off the middle, modes the middle keeps still ring too.
uniform int u_look;       // @param choice [sand|water|lines] 0 "Look" Sand: grains on the still lines. Water: the moving surface, lit. Lines: just the still lines.
uniform float u_grain;    // @param 50 800 300 log "Grain" Sand: grains across the plate.
uniform float u_shimmer;  // @param 0 4 0.5 unipolar "Shimmer" Water: the plate's swing slowed to this many a second (it really swings at Frequency).
uniform float u_zoom;     // @param 0.25 4 0.9 log "Zoom" 1 fits the plate's long side in the frame's height.

// `plate_motion` (`_lib.glsl`) is the physics; this file draws it, white on
// black so a key or a palette downstream reads it
vec4 effect(vec2 uv) {
    float a = 0.01 * u_size;                                    // m
    float b = u_shape == PLATE_RECTANGLE ? a * u_aspect : a;
    vec2 p = centred(uv) * a / u_zoom;
    vec2 d = vec2(u_drive_x * 0.5 * a, u_drive_y * 0.5 * b);
    float c = 0.001 * u_thick * plate_stiffness(u_material);   // m²/s
    vec2 slope, ringing;
    float u = plate_motion(p, d, u_shape, a, b, c, u_hz, u_q, slope, ringing);
    float frame = a / u_zoom;                                   // m in a frame height
    bool on = on_plate(p, u_shape, a, b);
    float v;
    if (u_look == 1) {
        // the surface u cos ωt, its slope per frame height, lit from the top left
        float swing = cos(TAU * u_shimmer_t) * max(u_power, 0.25);
        vec3 n = normalize(vec3(-slope * swing * frame * 0.03, 1.0));
        vec3 sun = normalize(vec3(-0.5, 0.6, 0.65));
        v = 0.08 + 0.45 * max(dot(n, sun), 0.0)
            + 0.7 * pow(max(dot(reflect(-sun, n), vec3(0, 0, 1)), 0.0), 16.0);
    } else if (u_look == 2) {
        // a plate that does not ring has no still lines, only stillness
        // pixels to the line, by the modes' slope, or by the step to the next
        // pixel where the motion changes sign across it: a knob that varies
        // across the frame moves the plate under the pixels, which only the
        // step sees, and a step with no change of sign is no still line
        vec2 step_ = vec2(dFdx(u), dFdy(u));
        bool crosses = u * (u + step_.x) < 0.0 || u * (u - step_.x) < 0.0
                    || u * (u + step_.y) < 0.0 || u * (u - step_.y) < 0.0;
        float per_px = max(length(slope) * frame / u_res.y, crosses ? length(step_) : 0.0);
        float px = abs(u) / max(per_px, 1e-9);
        v = (1.0 - smoothstep(0.75, 1.75, px)) * step(1e-6, ringing.x);
    } else {
        // sand leaves where the plate's swing throws it (acceleration past
        // gravity, at Power 1 its peak) and heaps up on the still lines beside
        // where it is thrown. The wave's height here, u² + (slope / k)² (a
        // sine's crest, wherever on it), says how hard the plate swings round
        // a still line, where u is 0
        float swing = u_power * abs(u);
        float stays = 1.0 - smoothstep(1.0, 1.3, swing);
        float crest = length(vec2(u, length(slope) / max(ringing.y, 1e-3)));
        float thrown = smoothstep(1.0, 2.4, u_power * crest);
        float heaped = thrown * pow(1.0 - smoothstep(0.0, 0.8, swing), 2.0);
        float density = stays * (0.35 + 0.65 * heaped);
        vec2 q = p / a * u_grain;
        vec2 cell = floor(q);
        vec2 at = hash22(cell) * 0.5 + 0.25;                    // the grain's place in its cell
        float grain = 1.0 - smoothstep(0.3, 0.45, length(fract(q) - at));
        v = step(hash21(cell + 17.0), density) * grain * (0.75 + 0.25 * hash21(cell + 3.0));
    }
    v = on ? clamp(v, 0.0, 1.0) : 0.0;
    return vec4(vec3(v), 1.0);
}
