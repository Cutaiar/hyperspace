//! The settle: damped Gauss–Newton steps over the sum of the terms (`skeleton.settle`, and the
//! `Term` classes there, one function each here).

use crate::geometry::{add, body_axes, div, dot, floor_at, mul, norm, sub, turned, unit};
use crate::matching::tubes;
use crate::{Pose, Rules, Scene, FREE_SAMPLES, NJ, NT, SAMPLES, TERMS, V3};

const N: usize = 3 * NJ;

/// Where a term's rows go: each a residual and its slope at the joints it turns on (a joint may be
/// named twice; its slopes add).
trait Rows {
    fn row(&mut self, residual: f64, slope: &[(usize, V3)]);
}

/// JᵀJ and Jᵀr, summed over the terms.
struct Normal {
    hh: [[f64; N]; N],
    g: [f64; N],
    weight: f64,
}

impl Rows for Normal {
    fn row(&mut self, residual: f64, slope: &[(usize, V3)]) {
        for &(a, va) in slope {
            for i in 0..3 {
                let left = self.weight * va[i];
                self.g[3 * a + i] += left * residual;
                for &(b, vb) in slope {
                    for k in 0..3 {
                        self.hh[3 * a + i][3 * b + k] += left * vb[k];
                    }
                }
            }
        }
    }
}

/// Σ r².
struct Squares(f64);

impl Rows for Squares {
    fn row(&mut self, residual: f64, _: &[(usize, V3)]) {
        self.0 += residual * residual;
    }
}

/// IRLS's square-root weight for a Cauchy loss.
fn cauchy(e: f64, sigma: f64) -> f64 {
    let x = e / sigma;
    1.0 / (1.0 + x * x).sqrt()
}

fn centroids(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    let tubes = tubes(r, p);
    let total = floor_at(s.counts.iter().sum(), 1e-9);
    for (&c, &n) in s.centroids.iter().zip(s.counts) {
        // the tube whose surface is nearest, the first of equals
        let (mut best, mut least) = ((0, 0.0, [0.0; 3], 0.0, 0.0), f64::INFINITY);
        for (i, tube) in tubes.iter().enumerate() {
            let t = tube.param(c);
            let off = sub(c, tube.at(t));
            let d = norm(off);
            let e = d - s.sizes[i];
            if i == 0 || e.abs() < least {
                (best, least) = ((i, t, off, d, e), e.abs());
            }
        }
        let (i, t, off, d, e) = best;
        let wt = (n / total * r.data_n).sqrt() * cauchy(e, r.centroids_sigma);
        let u = mul(div(off, floor_at(d, 1e-9)), wt);
        to.row(e * wt, &[(r.tube_a[i] as usize, mul(u, -(1.0 - t))), (r.tube_b[i] as usize, mul(u, -t))]);
    }
}

fn coverage(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    if s.centroids.is_empty() {
        return;
    }
    let scale = (r.data_n / (NT * SAMPLES) as f64).sqrt() * r.coverage_gain;
    for i in 0..NT {
        let (a, b) = (r.tube_a[i] as usize, r.tube_b[i] as usize);
        for &t in &r.tube_samples {
            let q = add(p[a], mul(sub(p[b], p[a]), t));
            if s.view.is_some_and(|v| !v.seen(q)) {
                continue;
            }
            // the nearest centroid, the first of equals
            let (mut off, mut least) = ([0.0; 3], f64::INFINITY);
            for (k, &c) in s.centroids.iter().enumerate() {
                let x = sub(q, c);
                let d2 = dot(x, x);
                if k == 0 || d2 < least {
                    (off, least) = (x, d2);
                }
            }
            let d = least.sqrt();
            let e = floor_at(d - s.sizes[i] - r.coverage_slack, 0.0);
            if e > 0.0 {
                let wt = cauchy(e, r.coverage_sigma) * scale;
                let u = div(off, floor_at(d, 1e-9));
                to.row(e * wt, &[(a, mul(u, (1.0 - t) * wt)), (b, mul(u, t * wt))]);
            }
        }
    }
}

fn free_space(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    let (Some(pic), Some(v)) = (s.depth, s.view) else { return };
    let scale = (r.data_n / (NT * FREE_SAMPLES) as f64).sqrt();
    let (sx, sy) = (pic.w as f64 / v.width, pic.h as f64 / v.height);
    for i in 0..NT {
        let (a, b) = (r.tube_a[i] as usize, r.tube_b[i] as usize);
        for &t in &r.free_samples {
            let [u, w, z] = v.pixel(add(p[a], mul(sub(p[b], p[a]), t)));
            let (col, row) = ((u * sx).round_ties_even(), (w * sy).round_ties_even());
            let inside = col >= 0.0 && col < pic.w as f64 && row >= 0.0 && row < pic.h as f64;
            if !(inside && z > 0.1) {
                continue;
            }
            let read = pic.mm[row as usize * pic.w + col as usize] as f64 * 0.001;
            let e = read - r.free_margin - (z - s.sizes[i]);
            if read > 0.0 && e > 0.0 && e < r.free_reach {
                let wt = cauchy(e, r.free_sigma) * scale;
                to.row(e * wt, &[(a, [0.0, 0.0, (1.0 - t) * wt]), (b, [0.0, 0.0, t * wt])]);
            }
        }
    }
}

fn bones(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    for i in 0..r.link_k.len() {
        let (a, b) = (r.link_a[i] as usize, r.link_b[i] as usize);
        let d = sub(p[b], p[a]);
        let (long, k) = (norm(d), r.link_k[i].sqrt());
        let u = mul(div(d, floor_at(long, 1e-9)), k);
        to.row((long - r.link_len[i] * s.height) * k, &[(a, mul(u, -1.0)), (b, u)]);
    }
}

fn limits(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    let [_, up, fwd] = body_axes(r, p, s.hand);
    let gain = r.limits_gain;
    let limb = |k: usize| [r.limbs[k][0] as usize, r.limbs[k][1] as usize, r.limbs[k][2] as usize];
    for leg in [2, 3] {
        let [h, k, a] = limb(leg);
        let off = dot(sub(p[k], mul(add(p[h], p[a]), 0.5)), fwd) + r.limits_slack * s.height;
        if off < 0.0 {
            let (whole, half) = (mul(fwd, gain), mul(fwd, -gain / 2.0));
            to.row(off * gain, &[(k, whole), (h, half), (a, half)]);
        }
    }
    for k in 0..r.limbs.len() {
        let [a, m, b] = limb(k);
        let (u, v) = (sub(p[m], p[a]), sub(p[b], p[m]));
        let long = floor_at(norm(u) * norm(v), 1e-9);
        let fold = dot(u, v) / long - r.fold_most;
        if fold < 0.0 {
            let k = s.height / long * gain;
            to.row(fold * s.height * gain, &[(a, mul(v, -k)), (b, mul(u, k)), (m, mul(sub(v, u), k))]);
        }
    }
    let (hd, nk) = (r.head as usize, r.neck as usize);
    let cone = dot(sub(p[hd], p[nk]), up)
        - r.limits_cone * (r.link_len[r.head_tube as usize] * s.height);
    if cone < 0.0 {
        to.row(cone * gain, &[(hd, mul(up, gain)), (nk, mul(up, -gain))]);
    }
}

/// Where two segments come closest: each one's parameter there (`skeleton._segment_pairs`).
fn closest(a1: V3, b1: V3, a2: V3, b2: V3) -> (f64, f64) {
    let (d1, d2, r) = (sub(b1, a1), sub(b2, a2), sub(a1, a2));
    let (aa, ee, ff) = (dot(d1, d1), dot(d2, d2), dot(d2, r));
    let (cc, bb) = (dot(d1, r), dot(d1, d2));
    let den = aa * ee - bb * bb;
    let s = if den > 1e-12 { unit((bb * ff - cc * ee) / den) } else { 0.0 };
    let t = (bb * s + ff) / floor_at(ee, 1e-12);
    let s = if t < 0.0 {
        unit(-cc / floor_at(aa, 1e-12))
    } else if t > 1.0 {
        unit((bb - cc) / floor_at(aa, 1e-12))
    } else {
        s
    };
    (s, unit(t))
}

fn collisions(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    let gain = r.collisions_gain;
    for pair in &r.collide {
        let [i, k] = pair.map(|t| t as usize);
        let (a1, b1) = (r.tube_a[i] as usize, r.tube_b[i] as usize);
        let (a2, b2) = (r.tube_a[k] as usize, r.tube_b[k] as usize);
        let (sp, tp) = closest(p[a1], p[b1], p[a2], p[b2]);
        let off = sub(add(p[a1], mul(sub(p[b1], p[a1]), sp)), add(p[a2], mul(sub(p[b2], p[a2]), tp)));
        let d = norm(off);
        let e = d - (s.sizes[i] + s.sizes[k]) * r.collisions_touch;
        if e < 0.0 {
            let u = mul(div(off, floor_at(d, 1e-9)), gain);
            to.row(e * gain, &[(a1, mul(u, 1.0 - sp)), (b1, mul(u, sp)),
                               (a2, mul(u, tp - 1.0)), (b2, mul(u, -tp))]);
        }
    }
}

const AXES: [V3; 3] = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];

fn prediction(_: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    for j in 0..NJ {
        for (e, axis) in sub(p[j], s.predicted[j]).into_iter().zip(AXES) {
            to.row(e, &[(j, axis)]);
        }
    }
}

fn rest(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    let basis = body_axes(r, p, s.hand);
    let pelvis = r.pelvis as usize;
    for &j in &r.rest_joints {
        let j = j as usize;
        let hang = mul(sub(r.rest[j], r.rest[pelvis]), s.height);
        let want = add(p[pelvis], turned(hang, &basis));
        for (e, axis) in sub(p[j], want).into_iter().zip(AXES) {
            to.row(e, &[(j, axis)]);
        }
    }
}

fn speed(r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    for j in 0..NJ {
        let d = sub(p[j], s.previous[j]);
        let long = norm(d);
        let e = long - r.speed[j] * floor_at(s.dt, 1e-3);
        if e > 0.0 {
            to.row(e, &[(j, div(d, floor_at(long, 1e-9)))]);
        }
    }
}

/// `skeleton.TERMS`, by place.
fn term(k: usize, r: &Rules, s: &Scene, p: &Pose, to: &mut impl Rows) {
    match k {
        0 => centroids(r, s, p, to),
        1 => coverage(r, s, p, to),
        2 => free_space(r, s, p, to),
        3 => bones(r, s, p, to),
        4 => limits(r, s, p, to),
        5 => collisions(r, s, p, to),
        6 => prediction(r, s, p, to),
        7 => rest(r, s, p, to),
        _ => speed(r, s, p, to),
    }
}

/// `x` with `a x = b`, by elimination with partial pivoting; None for a singular `a`.
fn solve(a: &mut [[f64; N]; N], mut b: [f64; N]) -> Option<[f64; N]> {
    for k in 0..N {
        let mut pivot = k;
        for i in k + 1..N {
            if a[i][k].abs() > a[pivot][k].abs() {
                pivot = i;
            }
        }
        if a[pivot][k] == 0.0 {
            return None;
        }
        a.swap(k, pivot);
        b.swap(k, pivot);
        let (above, below) = a.split_at_mut(k + 1);
        let top = &above[k];
        for (row, i) in below.iter_mut().zip(k + 1..) {
            let f = row[k] / top[k];
            for (x, t) in row[k + 1..].iter_mut().zip(&top[k + 1..]) {
                *x -= f * t;
            }
            b[i] -= f * b[k];
        }
    }
    for k in (0..N).rev() {
        let known: f64 = a[k][k + 1..].iter().zip(&b[k + 1..]).map(|(x, y)| x * y).sum();
        b[k] = (b[k] - known) / a[k][k];
    }
    Some(b)
}

/// The pose from `from` after `iterations` steps, none moving a joint further than `max_step`, and
/// each term's cost there (0 for one of no weight).
pub fn settle(
    r: &Rules, s: &Scene, weights: &[f64; TERMS], iterations: i32, damping: f64, max_step: f64,
    from: &Pose,
) -> (Pose, [f64; TERMS]) {
    let mut p = *from;
    for _ in 0..iterations {
        let mut sum = Normal { hh: [[0.0; N]; N], g: [0.0; N], weight: 0.0 };
        for (k, &w) in weights.iter().enumerate().filter(|(_, &w)| w > 0.0) {
            sum.weight = w;
            term(k, r, s, &p, &mut sum);
        }
        for i in 0..N {
            sum.hh[i][i] += damping * (1.0 + sum.hh[i][i]);
        }
        let Some(x) = solve(&mut sum.hh, sum.g) else { break };
        for (j, at) in p.iter_mut().enumerate() {
            let step = [-x[3 * j], -x[3 * j + 1], -x[3 * j + 2]];
            let share = max_step / floor_at(norm(step), 1e-12);
            *at = add(*at, mul(step, if share > 1.0 { 1.0 } else { share }));
        }
    }
    let mut costs = [0.0; TERMS];
    for (k, &w) in weights.iter().enumerate().filter(|(_, &w)| w > 0.0) {
        let mut squares = Squares(0.0);
        term(k, r, s, &p, &mut squares);
        costs[k] = 0.5 * w * squares.0;
    }
    (p, costs)
}
