// @label Plate
// @family field
// @makes field
// @takes image none
// @speed 1
// @clock u_shimmer_t shimmer 1
// @pair u_drive_x u_drive_y "Drive"
// @tip A field: how a metal plate shaken at one frequency moves at every pixel — the
// @tip standing wave Cymatics scatters sand on, −1 … 1, 0 on its still lines and off the
// @tip plate. Wire it into a Waveform (its contours as rings), a Displace (the picture
// @tip pushed by the plate) or any knob that takes a field. Swing moves it up and down.

uniform int u_shape;      // @param choice [square|rectangle|circle] 0 "Shape" The plate: a square, a rectangle (Aspect says how long) or a circle.
uniform float u_hz;       // @param 20 8000 833 log "Frequency" How fast it is shaken, Hz. The plate answers only near its own frequencies.
uniform float u_size;     // @param 5 100 24 log "Size" The plate across, cm (a rectangle's long side). A teaching plate is 24.
uniform float u_aspect;   // @param 0.2 1 0.6 unipolar "Aspect" Rectangle only: its short side over its long side.
uniform float u_thick;    // @param 0.2 5 1 log "Thickness" mm. A thicker plate is stiffer and rings higher.
uniform int u_material;   // @param choice [steel|aluminium|brass|glass] 0 "Material" Steel, aluminium and glass ring about alike; brass a third lower.
uniform float u_q;        // @param 2 300 30 log "Ring" How sharply each frequency rings (the Q): high, a pattern only right on it; low, neighbours blend.
uniform float u_drive_x;  // @param -1 1 0 bipolar "Drive X" Where it is shaken, across: −1 one edge, 0 the middle, 1 the other.
uniform float u_drive_y;  // @param -1 1 0 bipolar "Drive Y" Where it is shaken, up and down. Off the middle, modes the middle keeps still ring too.
uniform int u_out;        // @param choice [swing|amplitude] 0 "Out" Swing: where the plate is now, signed, moving at Shimmer. Amplitude: how far it swings, 0 … 1, still.
uniform float u_shimmer;  // @param 0 4 0 unipolar "Shimmer" Swing: the plate's swing slowed to this many a second (it really swings at Frequency); 0 holds it at its height.
uniform float u_zoom;     // @param 0.25 4 0.9 log "Zoom" 1 fits the plate's long side in the frame's height.

// the same plate as Cymatics, knob for knob (`plate_motion`, `_lib.glsl`)
vec4 effect(vec2 uv) {
    float a = 0.01 * u_size;
    float b = u_shape == PLATE_RECTANGLE ? a * u_aspect : a;
    vec2 p = centred(uv) * a / u_zoom;
    if (!on_plate(p, u_shape, a, b)) return as_scalar(0.0);
    vec2 d = vec2(u_drive_x * 0.5 * a, u_drive_y * 0.5 * b);
    float c = 0.001 * u_thick * plate_stiffness(u_material);
    vec2 slope, ringing;
    float u = plate_motion(p, d, u_shape, a, b, c, u_hz, u_q, slope, ringing);
    return as_scalar(u_out == 1 ? abs(u) : u * cos(TAU * u_shimmer_t));
}
