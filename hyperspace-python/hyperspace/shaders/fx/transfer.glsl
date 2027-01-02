// @label Transfer
// @order 83
// @family glow and texture
// @blend mix
// @mix 1
// @hook transfer
// @tip Redraws footage with a diffusion network, and a live patch decides how: the
// @tip footage's channel into image, the patch into aux. The patch's light and dark become
// @tip things in the scene's own materials, and the scene keeps its layout.
// @tip Say what the footage shows in Prompt, and turn on Prepare to make a clip ready
// @tip ahead: until then each new frame takes several times as long.
// @tip It runs in a process of its own, a few pictures a second at best (needs torch). The
// @tip first use downloads its network, 3.7 GB, once.

// `hyperspace/transferhook.py` hands both pictures to the transfer's worker, and binds
// its newest answer. Every knob is the worker's: none is read here but by it.

uniform float u_amount;    // @param 0 1 0.5 knob "Amount" How hard the patch's light and dark push the scene. 0 is the footage as it is.
uniform float u_smoothing; // @param 0 0.95 0.5 knob "Smoothing" How much of the last push stays: up is calmer, and slower to follow.
uniform float u_scale;     // @param 0.33 2 1 log knob "Scale" The patch's size against the frame: 1 is one whole copy, above it zooms in, under it mirrored copies fill the frame.
uniform float u_detail;    // @param 0 1 0.5 knob "Detail" Which of the patch's shapes count: 0 its broad ones too, 1 only its finest.
uniform float u_material;  // @param 0 1 0.6 knob "Material" How much of what appears is made of the footage: low draws the patch more literally, high keeps the scene's own surfaces and colours.
uniform float u_follow;    // @param 0 1 0.25 knob "Follow" How far the patch bends with the footage's light and dark.
uniform float u_freedom;   // @param 0 1 0.45 knob "Freedom" How much the network may reinvent: low is light and haze, high is solid new things. The footage is prepared again.
uniform int   u_quality;   // @param choice [fast|normal] 1 "Quality" Fast draws smaller, in two passes instead of three. The footage is prepared again.

// set by transferhook.py each pass, never params
uniform sampler2D u_drawn;      // the worker's answer (unit 2)
uniform int u_drawn_on;         // 1 while it is shown

vec4 effect(vec2 uv) {
    vec4 b = src(uv);
    if (u_drawn_on == 0) return b;
    return vec4(min(texture(u_drawn, uv).rgb, b.a), b.a);     // premultiplied: no colour past the coverage
}
