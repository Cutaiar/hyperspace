//! Points, tubes and the view: what the search, the terms and the match share.

pub const NJ: usize = 15;
pub const NT: usize = 14;

pub type V3 = [f64; 3];
/// The joints' positions, `bodyspec.JOINTS` order.
pub type Pose = [V3; NJ];

#[inline(always)]
pub fn add(a: V3, b: V3) -> V3 {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}

#[inline(always)]
pub fn sub(a: V3, b: V3) -> V3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

#[inline(always)]
pub fn mul(a: V3, k: f64) -> V3 {
    [a[0] * k, a[1] * k, a[2] * k]
}

#[inline(always)]
pub fn div(a: V3, k: f64) -> V3 {
    [a[0] / k, a[1] / k, a[2] / k]
}

#[inline(always)]
pub fn dot(a: V3, b: V3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[inline(always)]
pub fn norm(a: V3) -> f64 {
    dot(a, a).sqrt()
}

pub fn cross(a: V3, b: V3) -> V3 {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

/// `x`, or `lo` when it is less. A NaN stays one, as in `np.maximum` (not in `f64::max`).
#[inline(always)]
pub fn floor_at(x: f64, lo: f64) -> f64 {
    if x < lo { lo } else { x }
}

/// `x` within [0, 1]. A NaN stays one.
#[inline(always)]
pub fn unit(x: f64) -> f64 {
    let x = if x < 0.0 { 0.0 } else { x };
    if x > 1.0 { 1.0 } else { x }
}

/// The first of the greatest, or the first NaN: `np.argmax`. None of none.
pub fn argmax(xs: impl IntoIterator<Item = f64>) -> Option<usize> {
    let mut best = None;
    for (i, x) in xs.into_iter().enumerate() {
        if x.is_nan() {
            return Some(i);
        }
        if best.is_none_or(|(_, b)| x > b) {
            best = Some((i, x));
        }
    }
    best.map(|(i, _)| i)
}

/// How a cloud was made from its depth picture (`skeleton.View`).
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct View {
    pub focal: f64,
    pub width: f64,
    pub height: f64,
    pub centre: f64,
    pub mirror: i32,
}

impl View {
    /// A cloud-frame point's pixel column, row and depth.
    #[inline(always)]
    pub fn pixel(&self, p: V3) -> V3 {
        let x = if self.mirror != 0 { -p[0] } else { p[0] };
        let z = self.centre - p[2];
        let k = self.focal / if z > 1e-6 { z } else { 1e-6 };
        [x * k + self.width / 2.0, self.height / 2.0 - p[1] * k, z]
    }

    pub fn seen(&self, p: V3) -> bool {
        let [u, w, z] = self.pixel(p);
        z > 0.1 && u >= 0.0 && u < self.width && w >= 0.0 && w < self.height
    }
}

/// A segment a→b, for the distance to it from many points.
#[derive(Clone, Copy)]
pub struct Segment {
    a: V3,
    ab: V3,
    along: f64,
    length2: f64,
}

impl Segment {
    pub fn new(a: V3, b: V3) -> Segment {
        let ab = sub(b, a);
        Segment { a, ab, along: dot(a, ab), length2: floor_at(dot(ab, ab), 1e-12) }
    }

    /// The parameter in [0, 1] of the segment's point nearest `c`.
    #[inline(always)]
    pub fn param(&self, c: V3) -> f64 {
        unit((dot(c, self.ab) - self.along) / self.length2)
    }

    #[inline(always)]
    pub fn at(&self, t: f64) -> V3 {
        add(self.a, mul(self.ab, t))
    }

    #[inline(always)]
    pub fn distance(&self, c: V3) -> f64 {
        norm(sub(c, self.at(self.param(c))))
    }
}

/// The torso's own axes from a pose, as rows: left, up, forward (`skeleton.body_axes`).
pub fn body_axes(r: &crate::Rules, p: &Pose, hand: f64) -> [V3; 3] {
    let root = |k: usize| p[r.limbs[k][0] as usize];
    let left = sub(add(root(0), root(2)), add(root(1), root(3)));
    let up = sub(p[r.neck as usize], p[r.pelvis as usize]);
    let up = div(up, floor_at(norm(up), 1e-9));
    let left = sub(left, mul(up, dot(left, up)));
    let left = div(left, floor_at(norm(left), 1e-9));
    [left, up, mul(cross(left, up), hand)]
}

/// A row vector times a basis whose rows are axes: from the body's frame to the cloud's.
pub fn turned(v: V3, basis: &[V3; 3]) -> V3 {
    add(add(mul(basis[0], v[0]), mul(basis[1], v[1])), mul(basis[2], v[2]))
}
