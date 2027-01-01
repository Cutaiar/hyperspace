// @label Style
// @order 82
// @family glow and texture
// @blend mix
// @mix 1
// @hook style
// @tip Redraws the picture in the look of a second one: the footage into image, a patch
// @tip into aux. The patch's shapes go into the picture's small and medium features; its
// @tip largest ones never change, and nothing of the patch's own layout shows.
// @tip Bold patches with strong light against dark that fill the frame work best; thin
// @tip lines and small shapes on black give little.
// @tip It runs in a process of its own, a few frames late (needs torch). The first use
// @tip downloads its network, 600 MB, once.

// `hyperspace/stylehook.py` hands both pictures to the style worker, and binds its
// newest answer beside the picture it was drawn from, so the two always match.
// Colour, Light and Reach are done here: they move at once, whatever the
// worker's rate. The other knobs go with the next picture.

uniform float u_marks;   // @param 0.75 2.2 1 log knob "Mark size" How large the marks are: low draws thin, dense lines, high draws bold shapes.
uniform float u_reach;   // @param 0 1 0.5 knob "Reach" Where it shows: 0 only on strong detail, 1 everywhere, an open sky too.
uniform float u_medium;  // @param 0 1.5 1 knob "Medium" How much the picture's medium features change: 0 leaves them, 1 all the way, above it harder.
uniform float u_fine;    // @param 0 1.5 1 knob "Fine" How much the picture's small features change: 0 leaves them, 1 all the way, above it harder.
uniform float u_colour;  // @param 0 1 1 knob "Colour" 0 keeps the picture's own colours, 1 takes the patch's.
uniform float u_light;   // @param 0 1 1 knob "Light" 0 keeps the picture's own light and shade, so its edges stay sharp; 1 takes the patch's.
uniform float u_steady;  // @param 0 0.9 0.5 knob "Steady" How much of the last result stays, moved as the picture moves: up is calmer, and slower to follow.
uniform int   u_freeze;  // @param choice [off|on] 0 "Freeze" On keeps the look the patch has now while the picture plays on.
uniform int   u_quality; // @param choice [low|normal|high] 1 "Quality" The size it draws at, so its rate. It changes the marks too: choose it before a show.

// set by stylehook.py each pass, never params
uniform sampler2D u_styled;     // the worker's answer: the colour, and in alpha how much detail is there (unit 2)
uniform sampler2D u_base;       // the picture that answer was drawn from, at its own size (unit 4)
uniform int u_styled_on;        // 1 while there is one
uniform float u_detail_full;    // the detail alpha 1 stands for

vec4 effect(vec2 uv) {
    if (u_styled_on == 0) return src(uv);
    vec4 b = texture(u_base, uv);
    vec4 s = texture(u_styled, uv);
    // the detail the worker's smaller size could not hold, half of it put back
    vec2 px = 0.5 / vec2(textureSize(u_styled, 0));
    vec3 soft = 0.25 * (texture(u_base, uv + px).rgb + texture(u_base, uv - px).rgb
                        + texture(u_base, uv + vec2(px.x, -px.y)).rgb
                        + texture(u_base, uv + vec2(-px.x, px.y)).rgb);
    vec3 drawn = s.rgb + 0.5 * (b.rgb - soft);
    float lb = luma(b.rgb), ls = luma(drawn);
    vec3 c = vec3(mix(lb, ls, u_light)) + mix(b.rgb - lb, drawn - ls, u_colour);
    float near = 1.0 - u_reach;
    float at = 0.08 * near * near;
    float there = u_reach >= 1.0 ? 1.0
        : clamp((s.a * s.a * u_detail_full - 0.35 * at) / (0.65 * at), 0.0, 1.0);
    c = mix(b.rgb, c, there);
    return vec4(clamp(c, 0.0, b.a), b.a);     // premultiplied: no colour past the coverage
}
