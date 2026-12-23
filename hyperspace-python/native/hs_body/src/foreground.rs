//! The person cut out of a depth picture (`skeleton.foreground`): the picture split into parts at
//! depth jumps, and the nearest part that stands in front of its surroundings kept.

use crate::{Rules, View, V3};

/// The depth picture at one pixel a cloud point.
pub struct Grid<'a> {
    /// `h` rows of `w` metres, 0 where nothing is read.
    pub depth: &'a [f64],
    pub h: usize,
    pub w: usize,
    /// The picture's columns a column of the view's.
    pub scale: f64,
    /// The picture's columns a column of the grid.
    pub step: f64,
    /// How many of the grid's pixels deep its edges are.
    pub edge: usize,
}

#[repr(C)]
pub struct RawGrid {
    pub depth: *const f64,
    pub h: usize,
    pub w: usize,
    pub scale: f64,
    pub step: f64,
    pub edge: usize,
}

/// An edge of the grid between two valid pixels.
const JOINS: u8 = 1;
/// …the two are parts of two things: by their own step or by the ramp across them.
const CUT: u8 = 2;
/// …by their own step alone.
const STEP: u8 = 4;

struct Edges {
    /// Per pixel, its edge to the next column and to the next row; 0 for none.
    flags: Vec<[u8; 2]>,
    /// How far on the other end of each is.
    ahead: [usize; 2],
}

impl Edges {
    /// Each edge between valid pixels: its near and far end's index, and its flags.
    fn each(&self, mut f: impl FnMut(usize, usize, u8)) {
        for (i, two) in self.flags.iter().enumerate() {
            for (&flag, ahead) in two.iter().zip(self.ahead) {
                if flag != 0 {
                    f(i, i + ahead, flag);
                }
            }
        }
    }
}

fn root(parent: &mut [u32], mut i: usize) -> usize {
    while parent[i] as usize != i {
        parent[i] = parent[parent[i] as usize];
        i = parent[i] as usize;
    }
    i
}

/// The grid's parts (`skeleton._components`): each pixel's part, by the smallest pixel index in it,
/// and the edges.
fn components(r: &Rules, valid: &[bool], d: &[f64], h: usize, w: usize) -> (Vec<u32>, Edges) {
    let mut parent: Vec<u32> = (0..d.len() as u32).collect();
    let mut flags = vec![[0u8; 2]; d.len()];
    for y in 0..h {
        for x in 0..w {
            let i = y * w + x;
            if !valid[i] {
                continue;
            }
            for (way, s, at, size) in [(0, 1, x, w), (1, w, y, h)] {
                let j = i + s;
                if at + 1 >= size || !valid[j] {
                    continue;
                }
                let (a, b) = (d[i], d[j]);
                // the pixel before the edge and the one after, each end's own where that reads nothing
                let before = if at > 0 && valid[i - s] { d[i - s] } else { a };
                let after = if at + 2 < size && valid[j + s] { d[j + s] } else { b };
                let z = if b < a { b } else { a };
                let step = (a - b).abs() > r.jump + r.jump_z2 * z * z;
                let cut = step || (after - before).abs() > r.ramp + r.ramp_z2 * z * z;
                flags[i][way] = JOINS | if cut { CUT } else { 0 } | if step { STEP } else { 0 };
                if !cut {
                    let (p, q) = (root(&mut parent, i), root(&mut parent, j));
                    parent[p.max(q)] = p.min(q) as u32;
                }
            }
        }
    }
    for i in 0..parent.len() {
        parent[i] = parent[parent[i] as usize]; // a parent is never after its child
    }
    (parent, Edges { flags, ahead: [1, w] })
}

/// How far each part runs along the picture's border, in border pixels, and whether it touches both
/// the left and the right side.
fn borders(lab: &[u32], valid: &[bool], g: &Grid) -> (Vec<f64>, Vec<bool>) {
    let (h, w) = (g.h, g.w);
    let mut along = vec![0.0; lab.len()];
    let mut touches = vec![0u8; lab.len()];
    // the last border pixel each part was counted at
    let mut last = vec![usize::MAX; lab.len()];
    let (ew, eh) = (g.edge.min(w), g.edge.min(h));
    let mut mark = 0;
    for side in 0..4 {
        let (length, deep) = if side < 2 { (h, ew) } else { (w, eh) };
        for pos in 0..length {
            for k in 0..deep {
                let i = match side {
                    0 => pos * w + k,
                    1 => pos * w + w - deep + k,
                    2 => k * w + pos,
                    _ => (h - deep + k) * w + pos,
                };
                let part = lab[i] as usize;
                if valid[i] && last[part] != mark {
                    last[part] = mark;
                    along[part] += 1.0;
                    if side < 2 {
                        touches[part] |= 1 << side;
                    }
                }
            }
            mark += 1;
        }
    }
    (along, touches.iter().map(|&t| t == 3).collect())
}

/// Which of `points` are the person, into `out`; those flagged in `drop` (the floor) are no part's.
pub fn foreground(
    r: &Rules, view: &View, g: &Grid, points: &[V3], drop: Option<&[u8]>, out: &mut [u8],
) {
    let (d, n) = (g.depth, g.h * g.w);
    out.fill(0);
    if points.is_empty() || n == 0 {
        return;
    }
    let place = |v: f64, size: usize| {
        ((v * g.scale / g.step).round_ties_even() as i64).clamp(0, size as i64 - 1) as usize
    };
    let cell: Vec<u32> = points.iter().map(|&p| {
        let [u, w, _] = view.pixel(p);
        (place(w, g.h) * g.w + place(u, g.w)) as u32
    }).collect();
    let mut valid: Vec<bool> = d.iter().map(|&z| z > 0.0).collect();
    if let Some(drop) = drop {
        for (&c, &off) in cell.iter().zip(drop) {
            if off != 0 {
                valid[c as usize] = false;
            }
        }
    }
    let (lab, edges) = components(r, &valid, d, g.h, g.w);

    let (mut area, mut far, mut size) = (vec![0.0; n], vec![0.0; n], vec![0.0; n]);
    for i in (0..n).filter(|&i| valid[i]) {
        let (part, side) = (lab[i] as usize, d[i] * g.step / g.scale / view.focal);
        area[part] += side * side;
        far[part] += d[i];
        size[part] += 1.0;
    }

    // every cut edge as its nearer end's part and its further's (equal depths: the far end's is nearer)
    let mut cuts: Vec<(usize, usize)> = Vec::new();
    let (mut front, mut behind) = (vec![0.0; n], vec![0.0; n]);
    edges.each(|i, j, flag| {
        if flag & CUT != 0 {
            let (near, away) = if d[i] < d[j] { (i, j) } else { (j, i) };
            let (near, away) = (lab[near] as usize, lab[away] as usize);
            cuts.push((near, away));
            // only borders with parts of some size count
            if area[away] >= r.area_min {
                front[near] += 1.0;
            }
            if area[near] >= r.area_min {
                behind[away] += 1.0;
            }
        }
    });
    let stands: Vec<bool> = (0..n)
        .map(|p| (front[p] + 1.0) / (front[p] + behind[p] + 1.0) >= r.front).collect();
    let (along, across) = borders(&lab, &valid, g);
    let rim = r.room_rim * 2.0 * (g.h + g.w) as f64;
    let room: Vec<bool> = (0..n).map(|p| across[p] || along[p] > rim).collect();

    let mut nearest: Option<(usize, f64)> = None;
    for p in 0..n {
        if area[p] >= r.area_min && stands[p] && !room[p] {
            let z = far[p] / f64::max(size[p], 1.0);
            if nearest.is_none_or(|(_, best)| z < best) {
                nearest = Some((p, z));
            }
        }
    }
    let Some((person, _)) = nearest else { return };
    let mut keep = vec![false; n];
    keep[person] = true;
    let mut kept_area = area[person];
    for _ in 0..3 {
        // the parts touching the kept ones across a cut: how much of it they are nearer along
        let mut lead = vec![0i64; n];
        for &(near, away) in &cuts {
            match (keep[near], keep[away]) {
                (false, true) => lead[near] += 1,
                (true, false) => lead[away] -= 1,
                _ => {}
            }
        }
        let more: Vec<usize> = (0..n)
            .filter(|&p| lead[p] > 0 && stands[p] && !keep[p] && !room[p] && area[p] < kept_area)
            .collect();
        if more.is_empty() {
            break;
        }
        for p in more {
            keep[p] = true;
            kept_area += area[p];
        }
    }

    // grown back over its own silhouette, by steps alone
    let mut mine: Vec<bool> = (0..n).map(|i| valid[i] && keep[lab[i] as usize]).collect();
    let mut grown = Vec::new();
    for _ in 0..r.fringe {
        edges.each(|i, j, flag| {
            if flag & STEP == 0 && mine[i] != mine[j] {
                grown.push(if mine[i] { j } else { i });
            }
        });
        for i in grown.drain(..) {
            mine[i] = true;
        }
    }
    for (o, (k, &c)) in out.iter_mut().zip(cell.iter().enumerate()) {
        *o = (mine[c as usize] && drop.is_none_or(|drop| drop[k] == 0)) as u8;
    }
}
