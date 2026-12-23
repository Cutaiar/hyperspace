//! How well a pose matches its frame (`skeleton._confidence`, `_weak_limbs`).

use crate::geometry::{argmax, dot, floor_at, norm, sub, Segment};
use crate::{Pose, Rules, Scene, NJ, NT, SAMPLES, V3};

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Match {
    /// 0 to 1.
    pub overall: f64,
    /// Each joint's, 0 to 1.
    pub joint: [f64; NJ],
    /// The centroids' rms distance from the nearest surface, metres.
    pub rms: f64,
}

pub fn tubes(r: &Rules, p: &Pose) -> [Segment; NT] {
    std::array::from_fn(|i| Segment::new(p[r.tube_a[i] as usize], p[r.tube_b[i] as usize]))
}

/// Which of `points` lie within `reach` of some tube's surface, into `out`.
pub fn near_tubes(r: &Rules, points: &[V3], p: &Pose, sizes: &[f64; NT], reach: f64, out: &mut [u8]) {
    let tubes = tubes(r, p);
    for (o, &c) in out.iter_mut().zip(points) {
        *o = tubes.iter().zip(sizes).any(|(tube, &size)| tube.distance(c) - size < reach) as u8;
    }
}

/// How well `p` matches a frame that has centroids.
pub fn confidence(r: &Rules, s: &Scene, p: &Pose) -> Match {
    let tubes = tubes(r, p);
    let total: f64 = s.counts.iter().sum();
    let mut squares = 0.0;
    for (&c, &n) in s.centroids.iter().zip(s.counts) {
        let mut gap = f64::INFINITY;
        for (tube, &size) in tubes.iter().zip(s.sizes) {
            let g = (tube.distance(c) - size).abs();
            gap = if g < gap { g } else { gap };
        }
        let gap = if gap > r.match_far { r.match_far } else { gap };
        squares += n / total * (gap * gap);
    }
    let rms = squares.sqrt();
    let (mut covered, mut seen) = ([0.0; NT], 0);
    let mut sum = 0.0;
    for (i, tube) in tubes.iter().enumerate() {
        let (mut looked, mut hits) = (0, 0);
        let reach = s.sizes[i] + r.match_near;
        for k in 0..SAMPLES {
            let q = tube.at(r.tube_samples[k]);
            if s.view.is_none_or(|v| v.seen(q)) {
                looked += 1;
                let near = s.centroids.iter().map(|&c| { let d = sub(q, c); dot(d, d) })
                    .fold(f64::INFINITY, |a, b| if b < a { b } else { a });
                hits += (near.sqrt() < reach) as i32;
            }
        }
        covered[i] = hits as f64 / looked.max(1) as f64;
        if looked > 0 {
            sum += covered[i];
            seen += 1;
        }
    }
    let fit = 1.0 - (rms - r.match_good) / r.match_span;
    let fit = floor_at(if fit < 1.0 { fit } else { 1.0 }, 0.0);
    let mean = if seen > 0 { sum / seen as f64 } else { 0.0 };
    let (mut joint, mut ends) = ([0.0; NJ], [0.0; NJ]);
    for i in 0..NT {
        for j in [r.tube_a[i] as usize, r.tube_b[i] as usize] {
            joint[j] += covered[i];
            ends[j] += 1.0;
        }
    }
    for (per, n) in joint.iter_mut().zip(ends) {
        *per = fit * *per / floor_at(n, 1.0);
    }
    Match { overall: fit * mean.sqrt(), joint, rms }
}

/// The limbs worth searching afresh, a bit each: an end joint that lost its points while the limb is
/// in the picture, or points left unexplained nearest its root.
pub fn weak_limbs(r: &Rules, s: &Scene, p: &Pose, joint: &[f64; NJ]) -> i64 {
    let mut weak = 0;
    for (i, l) in r.limbs.iter().enumerate() {
        let (mid, end) = (l[1] as usize, l[2] as usize);
        let least = if joint[end] < joint[mid] { joint[end] } else { joint[mid] };
        let unseen = |j: usize| s.view.is_some_and(|v| !v.seen(p[j]));
        if least < r.limb_weak && !(unseen(mid) && unseen(end)) {
            weak |= 1 << i;
        }
    }
    let tubes = tubes(r, p);
    let (mut mass, mut total) = ([0.0; crate::LIMBS], 0.0);
    for (&c, &n) in s.centroids.iter().zip(s.counts) {
        total += n;
        if tubes.iter().zip(s.sizes).all(|(tube, &size)| tube.distance(c) - size > r.stray_gap) {
            // the nearest root, the first of equals
            if let Some(k) = argmax(r.limbs.iter().map(|l| -norm(sub(c, p[l[0] as usize])))) {
                mass[k] += n;
            }
        }
    }
    for (i, m) in mass.iter().enumerate() {
        if m / total > r.limb_stray {
            weak |= 1 << i;
        }
    }
    weak
}

