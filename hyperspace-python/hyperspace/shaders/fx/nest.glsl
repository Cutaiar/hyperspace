// @label Nest
// @family generators
// @blend mix
// @speed 1
// @takes image none
// @clock u_dive_t dive 2
// @clock u_turn_t dive*twist 360
// @clock u_spin_t spin 1
// @clock u_carry_t u_spin_t down u_dive_t
// @tip A generator: a shape inside a shape inside a shape, zoomed for ever. Each level is
// @tip the Shape (or, every other level, the one it alternates with), turned by Twist
// @tip from its parent and shrunk until it fits inside it. Twist 60 on a triangle is the
// @tip triangle in a triangle; 45 on a square the square in a square; a few degrees a
// @tip whirl. Dive zooms in or out without end. Spin turns the levels as one, against
// @tip each other, or each a step more than the last.

// @section "Shapes" shape other fit slack
// @section "Motion" twist dive spins spin
// @section "Lines" style line colours
uniform int u_shape;     // @param choice [triangle|square|pentagon|hexagon|octagon|pentagram|circle] 0 radio "Shape" The shape of every level, or of every other one when it alternates.
uniform int u_other;     // @param choice [itself|triangle|square|pentagon|hexagon|octagon|pentagram|circle] 0 radio "Alternates with" The shape of the levels between: itself for one shape all the way down.
uniform float u_twist;   // @param -180 180 60 bipolar knob "Twist" Degrees each level is turned from its parent. Half a side's angle (60 a triangle, 45 a square) puts each corner on the middle of a parent's edge; a few degrees makes a whirl.
uniform int u_fit;       // @param choice [touching|incircle] 0 radio "Fit" Touching: each level is as large as fits its parent, corners on the parent's edges, so its size follows the twist and the spin. Incircle: each level fits the circle inside its parent, one size whatever the turn.
uniform float u_slack;   // @param 0.5 1 1 unipolar knob "Slack" Each level's size against the largest that fits: below 1 leaves a gap all round.
uniform float u_dive;    // @param -4 4 0.5 bipolar knob "Dive" Levels a second: above 0 dives in, below 0 backs out, 0 holds.
uniform int u_spins;     // @param choice [together|counter|incremented] 0 radio "Spins" How Spin turns the levels. Together: all as one. Counter: every other level the other way. Incremented: each level a step more than the one outside it.
uniform float u_spin;    // @param -1 1 0 bipolar knob "Spin" Turns a second; 0 holds every level where Twist puts it.
uniform int u_style;     // @param choice [lines|two tone|by depth] 1 radio "Style" Lines: each level's outline. Two tone: levels filled white and black in turn. By depth: each level filled with a colour that moves round the wheel as it grows.
uniform float u_line;    // @param 0.0005 0.05 0.004 log knob "Line" The outline's width, in frame heights (Lines).
uniform float u_colours; // @param 0 1 0.08 unipolar knob "Colours" The way round the colour wheel from one level to the next (By depth).

// Level j is counted from the root, the level the dive stands on: K0 its
// number (0 or 1: only its parity is kept) and F how far the dive is toward
// the next. Every level's shape, turn and size is a function of j, K0 and the
// clocks alone, and the picture a whole level further in is the same picture.

const int LEVELS = 48;          // the most levels one pixel can lie between the circles of
const float R_MOST = 0.985;     // a level's size against its parent's, at most: ln 0.5 / ln R_MOST < LEVELS
const float R_LEAST = 0.02;
const float ROOT = 0.5;         // the root's circumradius at F = 0, in frame heights

// A shape about the origin with unit circumradius: `n` edge lines (0: a
// circle), their normals `first + i TAU / n` round from its first corner, each
// `apothem` out. A pentagram's five lines are its inner pentagon's sides, run
// on to the points.
struct Shape { float n; float first; float apothem; bool star; };

Shape shape_of(int id) {
    if (id == 6) return Shape(0.0, 0.0, 1.0, false);
    if (id == 5) return Shape(5.0, 0.0, cos(TAU / 5.0), true);
    float n = id == 4 ? 8.0 : float(id + 3);
    return Shape(n, PI / n, cos(PI / n), false);
}

// what a child must stay inside: the shape itself, a pentagram's inner pentagon
float within(Shape s) { return s.n == 0.0 ? 1.0 : s.apothem; }

// the angle of direction `a` from the nearest edge normal of `s` turned by `turn`
float from_normal(Shape s, float turn, float a) {
    float step = TAU / s.n;
    return mod(a - turn - s.first + 0.5 * step, step) - 0.5 * step;
}

// (signed distance to the shape's edge, inside negative; distance to its
// outline) of point `p` for shape `s` with circumradius `r`, turned by `turn`
vec2 measure(Shape s, float r, float turn, vec2 p) {
    float rho = length(p);
    if (s.n == 0.0) return vec2(rho - r, abs(rho - r));
    float u = from_normal(s, turn, atan(p.y, p.x));
    float d = rho * cos(u) - r * s.apothem;
    if (!s.star) return vec2(d, abs(d));
    // inside the star is inside the nearer of the two lines either side of
    // the nearest; each line is drawn only as far as the points it joins
    float step = TAU / s.n, half_len = r * sin(step);
    float line = abs(d), inside = -1e9;
    for (int side = -1; side <= 1; side += 2) {
        float w = u - float(side) * step;
        float dn = rho * cos(w) - r * s.apothem;
        float along = abs(rho * sin(w)) - half_len;
        line = min(line, along > 0.0 ? length(vec2(dn, along)) : abs(dn));
        inside = max(inside, dn);
    }
    return vec2(inside, line);
}

int k0;         // the root's parity
float f;        // the dive's way from the root to the next level, 0 … 1

Shape level_shape(int parity) {
    return shape_of(parity == 1 && u_other != 0 ? u_other - 1 : u_shape);
}

int parity_of(int j) { return int(mod(float(k0 + j), 2.0)); }

// level j's turn, radians, anticlockwise, its first corner up at 0
float level_turn(int j) {
    float a = radians((float(j) - f) * u_twist + u_turn_t);
    if (u_spins == 0) a += TAU * u_spin_t;
    else if (u_spins == 1) a += (parity_of(j) == 1 ? -TAU : TAU) * u_spin_t;
    else a += TAU * (float(j) * u_spin_t + u_carry_t);
    return a + 0.5 * PI;
}

// the log of level j + 1's size against level j's
float log_ratio(int j) {
    Shape parent = level_shape(parity_of(j)), child = level_shape(parity_of(j + 1));
    float r = within(parent);
    if (u_fit == 0 && child.n > 0.0 && parent.n > 0.0) {
        // the largest child whose every corner is inside the parent
        float pt = level_turn(j), ct = level_turn(j + 1);
        r = 1e9;
        for (int i = 0; i < 8; i++) {
            if (float(i) >= child.n) break;
            float u = from_normal(parent, pt, ct + float(i) * TAU / child.n);
            r = min(r, parent.apothem / cos(u));
        }
    }
    return log(clamp(r * u_slack, R_LEAST, R_MOST));
}

vec3 level_colour(int j) {
    if (u_style == 1) return vec3(parity_of(j) == 0 ? 1.0 : 0.0);
    float lit = parity_of(j) == 0 ? 1.0 : 0.72;
    return hsv(fract((float(j) - f) * u_colours), 0.8, lit);
}

vec4 effect(vec2 uv) {
    vec2 p = centred(uv);
    float px = 1.0 / u_res.y;
    k0 = int(floor(mod(u_dive_t, 2.0)));
    f = fract(u_dive_t);

    // the two ratios a nest has, by the parent's place from the root, and the
    // log size of level j against the root: two levels on are `pair` smaller
    float lr0 = log_ratio(0), lr1 = log_ratio(1), pair = lr0 + lr1;
    float zoom = log(ROOT) - f * lr0;

    // the deepest level whose circumcircle still holds this pixel
    float lam = log(max(length(p), 1e-6)) - zoom;
    float m = clamp(floor(lam / pair), -1e4, 1e4);
    int j = 2 * int(m) + (m * pair + lr0 >= lam ? 1 : 0);

    vec3 col = vec3(0.0);
    float cover = 0.0;
    for (int i = 0; i < LEVELS; i++) {
        float half_j = floor(float(j) * 0.5);
        float size = exp(zoom + half_j * pair + (float(j) - 2.0 * half_j) * lr0);
        Shape s = level_shape(parity_of(j));
        vec2 d = measure(s, size, level_turn(j), p);
        if (u_style == 0) {
            cover = max(cover, clamp(0.5 + (0.5 * u_line - d.y) / px, 0.0, 1.0));
        } else {
            float a = clamp(0.5 - d.x / px, 0.0, 1.0) * (1.0 - cover);
            col += a * level_colour(j);
            cover += a;
            if (cover > 0.999) break;
        }
        // well inside this level's inner circle no outline further out is near
        if (length(p) < size * within(s) - u_line - px) break;
        j -= 1;
    }
    if (u_style == 0) return vec4(vec3(cover), cover);
    return vec4(col, cover);
}
