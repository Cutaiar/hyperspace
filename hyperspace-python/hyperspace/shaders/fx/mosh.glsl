// @label Mosh
// @family past
// @blend mix
// @mix 1
// @takes field field
// @takes stack stack
// @tip Datamosh without a codec: what it showed last frame is dragged along the motion on
// @tip its field port (a Flow's) and only partly made new from its input each frame. Wire
// @tip the source into its input, a Flow of the source into its field, and its own output
// @tip through a Delay into its stack: what was there keeps moving with whatever moves now.
// @tip A Flow of another picture moves this one by that one's motion. Refresh is how much
// @tip of the source comes back each 1/60 s (0: never, the mosh runs on; 1: clean), and it
// @tip takes a field, so a mask or a brightness can choose where. Gate moshes only where
// @tip things move, or only where they are still. Block moves the picture in squares of
// @tip that many pixels, whole pixels at a time, as a codec's blocks move.

// The canvas is the newest frame on the stack port (its own last output, through a
// delay); the source is the input; the motion is the field port's vector, frame
// heights per 1/60 s, x with the aspect (Flow's Out motion). Each pixel reads the
// canvas where its content was a frame ago, `uv − motion × frames`, and takes
// Refresh of the source over it. `frames` is this frame's interval in sixtieths of a
// second (u_dt × 60), so motion, Refresh and Threshold mean the same at any frame
// rate. While the stack holds nothing (its first frame, or
// no delay wired) the source shows as it is.

// @section "Smear" refresh motion turn split
// @section "Gate" gate threshold soft
// @section "Blocks" folded block heal
uniform float u_refresh;   // @param 0 1 0.02 amount knob "Refresh" How much of the source replaces the moving picture each 1/60 s: 0 never (the mosh runs on), 1 always (no mosh). Takes a field: a mask or a picture's brightness says where it is made new.
uniform float u_motion;    // @param -4 4 1 bipolar knob "Motion" Multiplies the motion it drags the picture by: 1 follows it, more overshoots, below 0 runs against it.
uniform float u_turn;      // @param 0 6.2832 0 wrap knob "Turn" Turns the motion, radians: a quarter turn drags everything sideways to the way it moves.
uniform int   u_gate;      // @param choice [everywhere|moving|still] 0 radio "Gate" Where it moshes: everywhere, only where the motion is over Threshold (the still parts stay clean), or only where it is under it.
uniform float u_threshold; // @param 0 0.05 0.004 knob "Threshold" The Gate's speed, in frame heights per 1/60 s (Flow's Out motion: 0.004 is about four pixels at 1080 lines a sixtieth of a second).
uniform float u_soft;      // @param 0 1 0.5 knob "Soft" How gradually the Gate opens about its Threshold: 0 a hard edge.
uniform int   u_block;     // @param 1 64 1 knob "Block" Moves the picture in squares this many pixels across, each by its middle's motion rounded to whole pixels, and gates it square by square: a codec's blocky look. 1: smooth.
uniform int   u_heal;      // @param choice [cells|fade] 0 radio "Heal" How Refresh brings the source back. Cells: each 1/60 s that share of squares (Block across, 8 px at least) is replaced outright, at random, as a codec's refresh blocks are; both stay sharp. Fade: every pixel blends that much of the source in, which softens the moving picture toward grey.
uniform float u_split;     // @param 0 1 0 knob "Split" Parts the colours along the drag: red is dragged this much further, blue this much less.

// where a pixel reads its motion and its gate: its own place, or its block's middle
vec2 block_at(vec2 uv) {
    if (u_block <= 1) return uv;
    vec2 b = vec2(float(u_block));
    return (floor(uv * u_res / b) + 0.5) * b / u_res;
}

// the canvas at uv, mirrored past the edges as `src` is. Read through a
// Catmull-Rom filter, not bilinear: the canvas is read again every frame, and
// a bilinear read's blur compounds into grey within a second or two
vec4 canvas(vec2 uv) {
    vec2 s = stack_uv(1.0 - abs(1.0 - mod(uv, 2.0)));
    if (u_block > 1) return texture(u_stack, vec3(s, u_stack_layer[0]));
    vec2 n = u_stack_size.x > 0.0 ? u_stack_size : u_res;
    vec2 p = s * n - 0.5, i = floor(p), f = p - i;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 wx[4] = vec2[4](w0, w1, w2, w3);
    vec4 c = vec4(0.0);
    for (int j = 0; j < 4; j++)
        for (int k = 0; k < 4; k++) {
            vec2 at = (i + vec2(k - 1, j - 1) + 0.5) / n;
            c += texture(u_stack, vec3(at, u_stack_layer[0])) * wx[k].x * wx[j].y;
        }
    return max(c, vec4(0.0));
}

vec4 effect(vec2 uv) {
    if (u_stack_n <= 0) return src(uv);
    vec2 at = block_at(uv);
    vec2 m = field_vector(field_port(at), 0.0);
    float speed = length(m);
    float frames = u_dt * 60.0;
    vec2 drag = rot(u_turn) * m * u_motion * frames;
    // frame heights → 0 … 1 across, and whole pixels in blocks
    vec2 o = drag * vec2(u_res.y / u_res.x, 1.0);
    if (u_block > 1) o = floor(o * u_res + 0.5) / u_res;
    vec4 moved;
    if (u_split <= 0.0) {
        moved = canvas(uv - o);
    } else {
        vec4 R = canvas(uv - o * (1.0 + u_split)), G = canvas(uv - o), B = canvas(uv - o * (1.0 - u_split));
        moved = vec4(R.r, G.g, B.b, max(R.a, max(G.a, B.a)));
    }
    // w: how much this pixel moshes, by the Gate
    float w = 1.0;
    if (u_gate != 0) {
        float lo = u_threshold * (1.0 - u_soft), hi = u_threshold * (1.0 + u_soft) + 1e-6;
        w = smoothstep(lo, hi, speed);
        if (u_gate == 2) w = 1.0 - w;
    }
    // Refresh's share per 1/60 s, as the share this frame's interval takes
    float r = 1.0 - w * (1.0 - clamp(u_refresh, 0.0, 1.0));
    r = 1.0 - pow(1.0 - r, frames);
    if (u_heal == 0) {
        // a new draw for each cell each frame
        vec2 cell = floor(uv * u_res / float(max(u_block, 8)));
        r = hash21(cell + vec2(float(u_frame % 4096) * 0.618, 0.0)) < r ? 1.0 : 0.0;
    }
    return mix(moved, src(uv), r);
}
