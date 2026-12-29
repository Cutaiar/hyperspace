//! Limbs placed afresh (`skeleton.search_limbs`).

use crate::geometry::{add, argmax, body_axes, div, dot, floor_at, mul, norm, sub, turned, Segment};
use crate::{Pose, Rules, Scene, NT, SAMPLES, V3};

/// The blob's centroids by axis, so a tube's distance from them all is vector work.
struct Points<'a> {
    x: Vec<f64>,
    y: Vec<f64>,
    z: Vec<f64>,
    weight: &'a [f64],
}

impl<'a> Points<'a> {
    fn of(s: &Scene<'a>) -> Points<'a> {
        let axis = |k: usize| s.centroids.iter().map(|c| c[k]).collect();
        Points { x: axis(0), y: axis(1), z: axis(2), weight: s.counts }
    }

    fn each(&self) -> impl Iterator<Item = V3> + '_ {
        self.x.iter().zip(&self.y).zip(&self.z).map(|((&x, &y), &z)| [x, y, z])
    }

    /// Each point's distance from the capsule a→b of radius `r` (`skeleton._gaps`), outside > 0.
    fn gaps(&self, a: V3, b: V3, r: f64, out: &mut Vec<f64>) {
        let tube = Segment::new(a, b);
        out.clear();
        out.extend(self.each().map(|c| tube.distance(c) - r));
    }

    /// Whether some point is within `reach` of `q`.
    fn any_near(&self, q: V3, reach: f64) -> bool {
        const BLOCK: usize = 32;
        let most = reach * reach;
        self.x.chunks(BLOCK).zip(self.y.chunks(BLOCK)).zip(self.z.chunks(BLOCK)).any(|((xs, ys), zs)| {
            xs.iter().zip(ys).zip(zs).fold(false, |any, ((&x, &y), &z)| {
                let d = sub([x, y, z], q);
                any | (dot(d, d) <= most)
            })
        })
    }
}

/// How many of a bone's samples hang in empty air: inside the picture, and further from every
/// centroid than the tube's radius and `search_air`.
fn air(r: &Rules, s: &Scene, points: &Points, a: V3, b: V3, radius: f64) -> f64 {
    (0..SAMPLES)
        .map(|k| add(a, mul(sub(b, a), r.tube_samples[k])))
        .filter(|&q| s.view.is_none_or(|v| v.seen(q)) && !points.any_near(q, radius + r.search_air))
        .count() as f64
}

struct Limb {
    root: usize,
    mid: usize,
    end: usize,
    upper: usize,
    lower: usize,
}

fn limb(r: &Rules, k: usize) -> Limb {
    let [root, mid, end, upper, lower] = r.limbs[k].map(|i| i as usize);
    Limb { root, mid, end, upper, lower }
}

fn least(gap: &mut [f64], other: &[f64]) {
    for (g, &o) in gap.iter_mut().zip(other) {
        *g = if o < *g { o } else { *g };
    }
}

/// The pose with each limb in `limbs` placed afresh, in turn, over `directions`.
pub fn search_limbs(r: &Rules, s: &Scene, directions: &[V3], limbs: &[usize], from: &Pose) -> Pose {
    let mut p = *from;
    let (points, rad) = (Points::of(s), s.sizes);
    let n = s.counts.len();
    let total: f64 = s.counts.iter().sum();
    let empty = total / n as f64 * r.search_empty;
    let (mut gap, mut one) = (vec![f64::INFINITY; n], Vec::with_capacity(n));
    let mut explain = |p: &Pose, tube: usize| {
        let (a, b) = (r.tube_a[tube] as usize, r.tube_b[tube] as usize);
        points.gaps(p[a], p[b], rad[tube], &mut one);
        least(&mut gap, &one);
    };
    for &tube in &r.core {
        explain(&p, tube as usize);
    }
    for other in (0..r.limbs.len()).filter(|k| !limbs.contains(k)) {
        let l = limb(r, other);
        explain(&p, l.upper);
        explain(&p, l.lower);
    }
    let mut free: Vec<bool> = gap.iter().map(|&g| g > r.search_near).collect();
    let basis = body_axes(r, &p, s.hand);
    for &k in limbs {
        let (l, twin) = (limb(r, k), limb(r, k ^ 1).root);
        let ok: Vec<bool> = points.each().zip(&free)
            .map(|(c, &free)| free && norm(sub(c, p[l.root])) <= norm(sub(c, p[twin]))).collect();
        let hang = sub(r.rest[l.mid], r.rest[r.pelvis as usize]);
        let hang = add(p[r.pelvis as usize], turned(mul(hang, s.height), &basis));
        let got = place(r, s, &points, directions, &ok, &l, &p, hang, empty, rad);
        let Some((mid, end)) = got else { continue };
        (p[l.mid], p[l.end]) = (mid, end);
        for (a, b, tube) in [(l.root, l.mid, l.upper), (l.mid, l.end, l.lower)] {
            points.gaps(p[a], p[b], rad[tube], &mut one);
            for (free, &g) in free.iter_mut().zip(&one) {
                *free &= g > r.search_near;
            }
        }
    }
    p
}

/// One upper bone tried: what it scores, and per centroid what it explains and swallows.
struct Upper {
    joint: V3,
    way: V3,
    air: f64,
    score: f64,
    mine: Vec<bool>,
    inside: Vec<bool>,
}

/// Where the limb's middle and end joints go: the pair of directions that explains the most.
#[allow(clippy::too_many_arguments)]
fn place(
    r: &Rules, s: &Scene, points: &Points, directions: &[V3], ok: &[bool], l: &Limb, p: &Pose,
    hang: V3, empty: f64, rad: &[f64; NT],
) -> Option<(V3, V3)> {
    let (root, was_mid, was_end) = (p[l.root], p[l.mid], p[l.end]);
    let (l1, l2) = (norm(sub(was_mid, root)), norm(sub(was_end, was_mid)));
    let mut gap = Vec::with_capacity(ok.len());
    let mut uppers: Vec<Upper> = directions.iter().map(|&way| {
        let joint = add(root, mul(way, l1));
        points.gaps(root, joint, rad[l.upper], &mut gap);
        let inside: Vec<bool> = gap.iter().map(|&g| g < -r.search_inside).collect();
        let mine: Vec<bool> = gap.iter().zip(ok)
            .map(|(&g, &ok)| g < r.search_near && g >= -r.search_inside && ok).collect();
        let mut got = 0.0;
        for ((&w, &mine), &inside) in points.weight.iter().zip(&mine).zip(&inside) {
            got += w * (mine as i32 - inside as i32) as f64;
        }
        let air = air(r, s, points, root, joint, rad[l.upper]);
        let score = got - empty * (air + r.search_rest * norm(sub(joint, hang)));
        Upper { joint, way, air, score, mine, inside }
    }).collect();
    // stable, the greatest first and any NaN last, as `np.argsort(-score, kind="stable")`
    uppers.sort_by(|a, b| match (a.score.is_nan(), b.score.is_nan()) {
        (false, false) => b.score.partial_cmp(&a.score).unwrap(),
        (a, b) => a.cmp(&b),
    });
    uppers.truncate(floor_at(r.search_keep as f64, 0.0) as usize);
    let mut tried: Vec<(f64, V3, V3)> = Vec::with_capacity(uppers.len() * directions.len());
    for u in &uppers {
        for &way in directions {
            let end = add(u.joint, mul(way, l2));
            points.gaps(u.joint, end, rad[l.lower], &mut gap);
            let mut got = 0.0;
            for i in 0..gap.len() {
                let g = gap[i];
                let mine = (g < r.search_near) & (g >= -r.search_inside) & ok[i] | u.mine[i];
                let inside = (g < -r.search_inside) | u.inside[i];
                got += points.weight[i] * (mine as i32 - inside as i32) as f64;
            }
            let air = air(r, s, points, u.joint, end, rad[l.lower]);
            let bent = dot(div(sub(end, u.joint), l2), u.way);
            let moved = norm(sub(end, was_end)) + norm(sub(u.joint, was_mid));
            let mut score = got - empty * (air + u.air);
            score += r.search_bent * empty * bent;
            score -= r.search_stay * empty * moved;
            score -= r.search_rest * empty * norm(sub(u.joint, hang));
            tried.push((score, u.joint, end));
        }
    }
    argmax(tried.iter().map(|t| t.0)).map(|i| (tried[i].1, tried[i].2))
}
