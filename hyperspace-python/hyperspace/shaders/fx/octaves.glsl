// @label Octaves
// @order 34
// @family field
// @speed 1
// @clock u_drift_t drift*scale
// DEBT: noise-drift-precision
// @makes field
// @takes image none
// @takes field field
// @tip Perlin noise in octaves, summed: rounded lumps, bumps and valleys, each octave
// @tip twice as fine as the one before and Roughness times as strong. Scale is the
// @tip biggest lumps to a frame height; Octaves how many finer layers ride on them.
// @tip Out value is about −1 … 1, as tall whatever the count; Out flow is two of it as a vector,
// @tip for Displace. Laid from the Point on its field port (the middle with none), as
// @tip Noise is; Drift slides it under the frame.

// Octave k is Noise at Scale × 2^k, read from the point shifted by OFFSET × k
// noise cells of its own, weighted Roughness^k over the root of the weights'
// squares, so the octaves, which are uncorrelated, sum to one octave's spread
// whatever the count. With the
// shift a point on one octave's lattice is off every other's, so no grid of
// zeros runs through the sum. The clock is the coarsest octave's (Noise's own),
// and every octave reads it × 2^k, a constant, so only Drift and Scale are rates
uniform float u_scale;      // @param 0.0625 64 2 log knob "Scale" The biggest lumps to a frame height.
uniform int u_octaves;      // @param 1 8 5 knob "Octaves" How many layers, each twice as fine as the last. 1 is Noise's Out value; Out flow is this node's own, not Noise's.
uniform float u_roughness;  // @param 0 1 0.5 knob "Roughness" How strong each finer octave is against the one before: 0 the biggest lumps alone, 0.5 the classic rounded terrain, 1 every octave as strong (gritty).
uniform int u_out;          // @param choice [value|flow] 0 radio "Out" Value: a scalar field, about −1 … 1. Flow: two of it as a vector, x and y each about −1 … 1.
uniform float u_drift;      // @param 0 8 0 knob "Drift" How fast the noise slides under the frame; 0 holds it still. A step changes the speed, never where the noise is.

const int MAX_OCTAVES = 8;

// octave k's shift, in its own noise cells: k × irrationals, so no two
// octaves' lattices meet, and 0 for the first, so one octave is Noise's
const vec2 OFFSET = vec2(0.618034, 0.414214);

vec4 effect(vec2 uv) {
    vec2 q = from_field_point(uv) * u_scale + vec2(u_drift_t) * 0.1;
    vec2 sum = vec2(0.0);
    float weight = 1.0, total = 0.0, freq = 1.0;
    for (int k = 0; k < MAX_OCTAVES; ++k) {
        if (k >= u_octaves) break;
        vec2 p = q * freq + OFFSET * float(k);
        sum += weight * (u_out == 1 ? perlin2(p) : vec2(perlin(p), 0.0));
        total += weight * weight;
        weight *= u_roughness;
        freq *= 2.0;
    }
    sum *= 2.0 / sqrt(total);
    return u_out == 1 ? as_vector(sum) : as_scalar(sum.x);
}
