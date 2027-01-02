// @label Flow
// @family field
// @makes field
// @hook flow
// @tip The motion in the picture wired in, as a field: at every pixel, how far what is
// @tip there moves in a sixtieth of a second, in frame heights (Out motion, a vector), or
// @tip how fast (Out speed, a scalar), the same at any frame rate. Wire it into Mosh's field port to drag a picture along
// @tip the motion, into Displace's, or into any knob. Estimated on a small copy of the
// @tip picture (Size px across), coarse to fine; flat areas take the motion around them.
// @tip Hold keeps the motion it had: 1 freezes it, so a held motion streams on and on.
// @tip Flows on one picture with the same Size, Levels, Window, Steps and Detail share
// @tip one estimate.

// The Python half (`hyperspace/flowhook.py`) keeps the last frame, estimates the
// motion between it and this one, and binds the result on unit 2: for each pixel of
// the small copy, the offset (0 … 1 across the frame) back to where it was 1/60 s
// ago, at the rate it moved since the last frame. The motion is that offset turned
// round, in frame heights per 1/60 s, x with the aspect, as `pushed` and Displace
// read one.

// @section "Read" out gain hold
// @section "Tracking" folded size levels window steps detail spread
uniform int   u_out;     // @param choice [motion|speed] 0 radio "Out" Motion: a vector field, how far each pixel's content moves in 1/60 s (frame heights). Speed: a scalar field, how far, whichever way.
uniform float u_gain;    // @param -4 4 1 bipolar knob "Gain" Multiplies what it makes; below 0 the motion runs backwards.
uniform float u_hold;    // @param 0 1 0 knob "Hold" How much of the motion it had it keeps each 1/60 s: 0 follows the picture, 1 freezes the motion it has.
uniform int   u_size;    // @param 32 640 192 knob "Size" How many pixels across the copy the motion is estimated on: more finds finer motion and costs more.
uniform int   u_levels;  // @param 1 6 4 knob "Levels" How many halvings it starts from: more catches faster motion, coarser.
uniform int   u_window;  // @param 1 5 2 knob "Window" The radius, in pixels of each level, it matches over: larger is steadier and blurrier.
uniform int   u_steps;   // @param 1 8 3 knob "Steps" Refinements at each level: more is closer, slower.
uniform float u_detail;  // @param 0.000001 0.01 0.0001 log knob "Detail" How much texture a pixel needs for its own estimate; below it, it keeps the coarser level's motion.
uniform int   u_spread;  // @param 0 8 2 knob "Spread" Smooths the motion over this many pixels of the copy, the confident pixels weighted most: flat areas move with their surroundings.

// set by flowhook.py each pass, never params
uniform sampler2D u_flow;   // the offset back over 1/60 s, 0 … 1 across (unit 2)
uniform int u_flow_on;      // 1 once an estimate has been made for this instance

vec4 effect(vec2 uv) {
    vec2 back = u_flow_on != 0 ? texture(u_flow, uv).xy : vec2(0.0);
    vec2 m = -back * vec2(u_res.x / u_res.y, 1.0) * u_gain;
    if (u_out == 1) return as_scalar(length(m));
    return as_vector(m);
}
