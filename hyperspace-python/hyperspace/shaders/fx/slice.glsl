// @label Slice
// @family generators
// @blend mix
// @speed 1
// @takes image none
// @clock u_sweep_t sweep 4
// @clock u_spin_t spin 1
// @tip A generator: a flat cut through a fractal solid — what is left where a plane
// @tip passes through a Menger sponge, a Sierpinski tetrahedron, a Mosely snowflake, a
// @tip 3D Vicsek cross or a 4D Menger sponge. Facing corner cuts square to the long
// @tip diagonal: Slice moves the plane from one corner to the other, a triangle, then a
// @tip hexagon of six-pointed stars, then a triangle again. Sweep moves it on its own.

uniform int u_solid;     // @param choice [menger sponge|sierpinski tetrahedron|mosely snowflake|vicsek cross|menger 4D] 0 "Solid" The fractal the plane cuts through.
uniform float u_depth;   // @param 0 7 4 "Depth" How many times the solid is carved; between two whole numbers the next carving's holes fade in.
uniform float u_slice;   // @param -1 1 0 bipolar "Slice" Where the plane is: −1 and 1 just touch the solid at either end, 0 is through its middle.
uniform float u_sweep;   // @param -1 1 0 bipolar "Sweep" Moves the plane on its own, end to end and back, in slices a second (a whole pass is 4).
uniform int u_facing;    // @param choice [corner|edge|face] 0 "Facing" What the plane is square to before Tilt and Turn: a corner (the long diagonal), an edge, or a face.
uniform float u_tilt;    // @param -90 90 0 bipolar "Tilt" Degrees the solid is tipped about the picture's horizontal, away from Facing.
uniform float u_turn;    // @param -180 180 0 wrap bipolar "Turn" Degrees the solid is turned about the picture's vertical, away from Facing.
uniform float u_spin;    // @param -1 1 0 bipolar "Spin" Turns a second of the cut in its own plane; 0 holds it.
uniform float u_w;       // @param -1 1 0 bipolar "W" The 4D Menger sponge only: where the cut is along the fourth axis, −1 to 1 end to end.
uniform float u_fold;    // @param 0 90 0 unipolar "Into 4D" The 4D Menger sponge only: degrees the plane is tipped into the fourth axis.
uniform float u_zoom;    // @param 0.25 8 1 log "Zoom" How large the solid is: 1 fits its widest cut in the picture's shorter side.
uniform int u_style;     // @param choice [solid|by depth|holes] 0 "Style" Solid: what the plane cuts white, the rest black. By depth: the holes coloured by the carving that made them. Holes: the holes white, what is left black.
uniform float u_colours; // @param 0 1 0.14 unipolar "Colours" The way round the colour wheel from one carving to the next (By depth).

const int LEVELS = 8;           // > the most Depth, so its fraction has a level to fade
const float FIT = 1.6;          // solid units across the picture's shorter side at zoom 1
const float ROOT3 = 1.7320508;
const float ROOT2 = 1.4142136;

// the turn that puts the facing direction on the picture's normal (rows: the
// picture's right, its up, its normal, each in the solid's coordinates)
mat3 facing(int f) {
    if (f == 0) {
        vec3 n = vec3(1.0) / ROOT3, r = vec3(1.0, -1.0, 0.0) / ROOT2;
        return transpose(mat3(r, cross(n, r), n));
    }
    if (f == 1) {
        vec3 n = vec3(1.0, 1.0, 0.0) / ROOT2, r = vec3(1.0, -1.0, 0.0) / ROOT2;
        return transpose(mat3(r, cross(n, r), n));
    }
    return mat3(1.0);
}

mat3 about_x(float a) { float c = cos(a), s = sin(a); return mat3(1, 0, 0, 0, c, s, 0, -s, c); }
mat3 about_y(float a) { float c = cos(a), s = sin(a); return mat3(c, 0, -s, 0, 1, 0, s, 0, c); }
mat3 about_z(float a) { float c = cos(a), s = sin(a); return mat3(c, s, 0, -s, c, 0, 0, 0, 1); }

// a reflection of x into [−1, 1]: up, back down, every 4
float fold(float x) { return 1.0 - abs(mod(x + 1.0, 4.0) - 2.0); }

// the regular tetrahedron in the cube [−½, ½]³, by its corners
const vec3 TA = vec3(0.5, 0.5, 0.5);
const vec3 TB = vec3(0.5, -0.5, -0.5);
const vec3 TC = vec3(-0.5, 0.5, -0.5);
const vec3 TD = vec3(-0.5, -0.5, 0.5);

// The carving of point p (the solid's coordinates, the bounding cube
// [−½, ½]³ or ⁴): x how much of it is left (1 kept, 0 carved away, between at
// the fading level), y the carving that took it (0 the first; −1 kept, −2
// outside the solid altogether).
vec2 carve(vec4 p, float depth) {
    int whole = int(floor(depth));
    float part = depth - float(whole);
    if (u_solid == 1) {
        // the tetrahedron's corner simplex: x, y, z ≥ 0 and x + y + z ≤ 1;
        // each level keeps the four corner halves and drops the octahedron
        vec3 q = p.xyz - TA;
        float s = -(q.x + q.y + q.z) * 0.5;
        vec3 x = s + q;
        if (min(x.x, min(x.y, x.z)) < 0.0 || s > 1.0) return vec2(0.0, -2.0);
        for (int i = 0; i < LEVELS; i++) {
            if (i > whole) break;
            x *= 2.0;
            vec3 d = floor(x);
            x -= d;
            // a corner half has at most one coordinate past ½ and its own
            // corner simplex; the rest is the octahedron
            if (d.x + d.y + d.z > 1.5 || x.x + x.y + x.z > 1.0) {
                return vec2(i == whole ? 1.0 - part : 0.0, float(i));
            }
        }
        return vec2(1.0, -1.0);
    }
    vec4 x = p + 0.5;
    int dims = u_solid == 4 ? 4 : 3;
    if (dims == 3) x.w = 0.5;
    if (min(min(x.x, x.y), min(x.z, x.w)) < 0.0 || max(max(x.x, x.y), max(x.z, x.w)) > 1.0)
        return vec2(0.0, -2.0);
    for (int i = 0; i < LEVELS; i++) {
        if (i > whole) break;
        x *= 3.0;
        vec4 d = floor(x);
        x -= d;
        vec4 mid = vec4(equal(d, vec4(1.0)));
        float ones = mid.x + mid.y + mid.z + (dims == 4 ? mid.w : 0.0);
        bool gone = u_solid == 2 ? ones < 0.5 || ones > 2.5   // mosely: the corners and the centre
                  : u_solid == 3 ? ones < 1.5          // vicsek: the centre and its arms
                  : ones > 1.5;                        // menger: two middles or more
        if (gone) return vec2(i == whole ? 1.0 - part : 0.0, float(i));
    }
    return vec2(1.0, -1.0);
}

// the solid's half-extent and centre along unit direction n (its coordinates),
// `depth` carvings deep. A carving keeps copies × ⅓ about its kept cells'
// centres c, so its reach h obeys h' = h / 3 + max(c · n): from the cube's
// h₀ it closes on the carved limit h∞ = 1.5 max(c · n), h_d = h∞ + 3⁻ᵈ (h₀ − h∞).
// A Menger sponge keeps its corner cells, so its reach is the cube's; a Mosely
// snowflake's farthest kept cells are on its edges, a Vicsek cross's on its faces
vec2 extent(vec4 n, float depth) {
    if (u_solid == 1) {
        vec4 t = vec4(dot(n.xyz, TA), dot(n.xyz, TB), dot(n.xyz, TC), dot(n.xyz, TD));
        float hi = max(max(t.x, t.y), max(t.z, t.w)), lo = min(min(t.x, t.y), min(t.z, t.w));
        return vec2(0.5 * (hi - lo), 0.5 * (hi + lo));
    }
    vec4 a = abs(n);
    if (u_solid != 4) a.w = 0.0;
    float big = max(max(a.x, a.y), max(a.z, a.w));
    float least = min(min(a.x, a.y), a.z);
    float whole = 0.5 * (a.x + a.y + a.z + a.w);
    float most = u_solid == 2 ? 0.5 * (a.x + a.y + a.z - least)     // mosely: an edge's
               : u_solid == 3 ? 0.5 * big                           // vicsek: a face's
               : whole;
    return vec2(most + pow(3.0, -depth) * (whole - most), 0.0);
}

vec4 effect(vec2 uv) {
    vec2 p = centred(uv);
    float px = 1.0 / u_res.y;
    float depth = clamp(u_depth, 0.0, float(LEVELS - 1));

    // picture → solid: the picture's right, up and normal (x, y, z) and the
    // fourth axis (w), turned into the solid's coordinates
    mat3 R = about_z(TAU * u_spin_t) * about_x(radians(u_tilt)) * about_y(radians(u_turn))
           * facing(u_facing);
    mat3 to_solid = transpose(R);
    bool four = u_solid == 4;
    float fa = four ? radians(u_fold) : 0.0;
    // the plane's normal and the fourth axis after the tip into 4D
    vec4 normal = vec4(to_solid * vec3(0.0, 0.0, cos(fa)), sin(fa));
    vec4 fourth = vec4(to_solid * vec3(0.0, 0.0, -sin(fa)), cos(fa));
    vec4 right = vec4(to_solid[0], 0.0), up = vec4(to_solid[1], 0.0);

    vec2 ext = extent(normal, depth);
    float s = fold(u_slice + u_sweep_t);
    vec4 origin = normal * (ext.y + s * ext.x);
    if (four) origin += fourth * (u_w * extent(fourth, depth).x);

    // zoom 1 fits the widest cut to the picture's shorter side
    float scale = FIT / u_zoom / min(1.0, u_res.x / u_res.y);
    vec3 col = vec3(0.0);
    float cover = 0.0;
    // four samples a pixel: a carving's edge is sharp at every depth
    for (int k = 0; k < 4; k++) {
        vec2 o = (vec2(float(k & 1), float(k >> 1)) - 0.5) * 0.5 * px;
        vec2 q = (p + o) * scale;
        vec4 x = origin + q.x * right + q.y * up;
        vec2 c = carve(x, depth);
        if (c.y < -1.5) continue;                       // outside the solid
        float kept = c.x, gone = 1.0 - c.x;
        if (u_style == 0) {
            col += vec3(kept);
            cover += kept;
        } else if (u_style == 2) {
            col += vec3(gone);
            cover += gone;
        } else {
            vec3 hole = c.y < -0.5 ? vec3(0.0) : hsv(fract(c.y * u_colours), 0.75, 0.85);
            col += kept + gone * hole;
            cover += 1.0;
        }
    }
    return vec4(col, cover) * 0.25;
}
