// @label Blocks
// @order 28
// @blend mix
// @speed 1
// @clock u_drift_t drift 4096
// @tip The frame cut into a grid of cells, each moved by a number its rule hands it.
// @tip Rule is how the number runs over the grid (row by row, column by column, on the
// @tip diagonal, in square rings from the middle, or at random); Shape and Drift are how
// @tip it changes in time; Action is what a cell does with it — shift sideways, zoom,
// @tip stretch along one way until it streaks, turn, bulge like a lens, or trade places
// @tip with the block beside it. Group hands one number to a whole block of cells, so 4 is
// @tip "4 × 4 blocks of 16-px units, each block doing its own thing".

// @section "Move" amount action angle drift split
// @section "Pattern" rule shape spread
// @section "Grid" folded cell aspect group
uniform float u_amount; // @param 0 4 0.5 amount knob "Amount" How much a cell does at its number's peak — shift: cells moved; zoom, stretch and bulge: doublings of size; turn: quarter turns; swap: trades at the peak, none at the trough (1 is a block and the one beside it trading places and back as the number swings).
uniform float u_cell;   // @param 4 512 48 log knob "Cell" One cell's height, px.
uniform float u_aspect; // @param 0.0625 16 1 log knob "Aspect" A cell's width over its height: 16 is long strips across, 1/16 tall slats.
uniform int u_group;    // @param 1 8 1 knob "Group" Cells on a side that share one number: 4 moves the grid in 4 × 4 blocks.
uniform int u_action;   // @param choice [shift|zoom|stretch|turn|bulge|swap] 0 radio "Action" What a cell does with its number.
uniform int u_rule;     // @param choice [rows|columns|diagonal|rings|random] 4 radio "Rule" How the number runs over the grid.
uniform int u_shape;    // @param choice [sine|triangle|square|saw|noise] 0 radio "Shape" How a cell's number moves in time: swinging, snapping between two ends (square), sliding and wrapping (saw), or wandering (noise).
uniform float u_spread; // @param 0 1 0.5 knob "Spread" How far out of step one block is with the next along its rule: 0.5 on rows is every other row the other way.
uniform float u_angle;  // @param 0 6.2832 0 wrap knob "Angle" Shift and stretch: the way they go, radians (0 across). Swap: blocks trade across or up and down, whichever the angle is nearer.
uniform float u_drift;  // @param 0 8 0.25 knob "Drift" Cycles a second. 0 holds the grid still.
uniform float u_split;  // @param 0 1 0 knob "Split" Parts the colours along each cell's move: red this much further, blue this much less.

vec4 effect(vec2 uv) {
    vec2 cs = vec2(u_cell * u_aspect, u_cell);          // a cell, px
    // a cell sits on the frame's centre; `l` this pixel within its cell, −½ … ½,
    // `id` its block: _lib.glsl's `cell_of`, as Measure's cells
    Cell k = cell_of((uv - 0.5) * u_res / cs + 0.5, u_group);
    vec2 l = k.l, id = k.id;
    vec2 dir = vec2(cos(u_angle), sin(u_angle));
    // swap: blocks pair off along whichever of across and up the angle is
    // nearer, and the pair shares one number, so the two agree to trade
    vec2 ax = abs(dir.x) >= abs(dir.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
    float first = 0.0;                                  // +1 the pair's first block, −1 its second
    if (u_action == 5) first = cell_pair(id, ax);
    // the block's place along the rule: _lib.glsl's `measure_cells`;
    // Spread 0 is every block in step, random included
    float c = measure_cells(id, u_rule, u_spread);
    // a quarter cycle on: at rest (Drift 0) a sine sits on its crest, not its zero
    float a = wave(u_shape, c - u_drift_t + 0.25) * u_amount;
    vec2 dl;                                            // how far it reads, in cells
    if (u_action == 1) {
        dl = l * (exp2(a) - 1.0);
    } else if (u_action == 2) {
        vec2 lp = l * cs;
        dl = dir * dot(lp, dir) * (exp2(a) - 1.0) / cs;
    } else if (u_action == 3) {
        vec2 lp = l * cs;
        dl = (rot(a * 0.5 * PI) * lp - lp) / cs;
    } else if (u_action == 4) {
        // a lens inside the cell's inscribed circle (measured in px, so it
        // is a circle in a cell of any Aspect), still at its rim, so the
        // picture stays joined across cells
        vec2 lp = l * cs;
        float rr = length(lp) * 2.0 / min(cs.x, cs.y);
        dl = rr < 1.0 ? l * (pow(max(rr, 1e-4), exp2(a) - 1.0) - 1.0) : vec2(0.0);
    } else if (u_action == 5) {
        // the pair's number counts trades, none at its trough and Amount at
        // its peak (so a square wave trades and trades back); an odd count
        // is a trade, an even one is none. Each block of a pair reads the
        // other, so every cell is shown once
        float n = floor(0.5 * (a + u_amount) + 0.5);
        dl = mod(n, 2.0) > 0.5 ? ax * first * float(u_group) : vec2(0.0);
    } else {
        dl = dir * a;
    }
    return pushed(uv, dl * cs / u_res.y, u_split);
}
