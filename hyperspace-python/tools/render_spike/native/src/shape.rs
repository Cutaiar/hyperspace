//! `render.Renderer.pose_shape`'s arithmetic for a fixed shape's edges and points: the 4D
//! turn, the divide to 3D, the painter sort, the depth cue, the vertices.

use crate::State;

pub struct Shape {
    pub v: Vec<[f64; 4]>,
    pub e: Vec<[u32; 2]>,
    /// how many of `v`, from the first, are dotted
    pub dots: usize,
    pub flat: bool,
}

type Quat = [f64; 4];

fn mul(a: Quat, b: Quat) -> Quat {
    let ([ax, ay, az, aw], [bx, by, bz, bw]) = (a, b);
    [
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ]
}

fn exp(r: [f64; 3]) -> Quat {
    let th = (r[0] * r[0] + r[1] * r[1] + r[2] * r[2]).sqrt();
    let s = if th < 1e-9 { 0.5 } else { (0.5 * th).sin() / th };
    [r[0] * s, r[1] * s, r[2] * s, (0.5 * th).cos()]
}

/// `world.PLANE_GENERATORS`: what each plane's angle adds to the left and right rotation vectors.
const LEFT: [[f64; 3]; 6] =
    [[0., 0., 1.], [0., -1., 0.], [1., 0., 0.], [-1., 0., 0.], [0., -1., 0.], [0., 0., -1.]];
const RIGHT: [[f64; 3]; 6] =
    [[0., 0., 1.], [0., -1., 0.], [1., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]];

/// The published spin carried on for `dt` seconds at the published plane rates.
pub fn carried(s: &State, dt: f64) -> (Quat, Quat) {
    let (mut l, mut r) = ([0.0; 3], [0.0; 3]);
    for p in 0..6 {
        for k in 0..3 {
            l[k] += s.rates[p] * dt * LEFT[p][k];
            r[k] += s.rates[p] * dt * RIGHT[p][k];
        }
    }
    (mul(exp(l), s.ql), mul(exp(r), s.qr))
}

/// `v` turned by the pair: qL · v · conj(qR).
fn turn(v: [f64; 4], ql: Quat, qr: Quat) -> [f64; 4] {
    mul(mul(ql, v), [-qr[0], -qr[1], -qr[2], qr[3]])
}

const EDGE: [[f32; 2]; 6] = [[0., 1.], [0., -1.], [1., 1.], [0., -1.], [1., -1.], [1., 1.]];
const POINT: [[f32; 2]; 6] = [[-1., -1.], [1., -1.], [-1., 1.], [1., -1.], [1., 1.], [-1., 1.]];
const RED: [f32; 3] = [1.0, (43.0f64 / 255.0) as f32, (43.0f64 / 255.0) as f32];
const DEPTH_FLOOR: f64 = 0.05;

#[derive(Default)]
pub struct Posed {
    pub lines: Vec<f32>,
    pub points: Vec<f32>,
    pub l_top: f64,
    pub p_top: f64,
    p: Vec<[f64; 3]>,
    pd: Vec<f64>,
    order: Vec<(f64, u32)>,
}

impl Posed {
    /// Allocates nothing once its buffers have reached the shape's size.
    pub fn pose(&mut self, sh: &Shape, s: &State, ql: Quat, qr: Quat, dpr: f64) {
        self.p.clear();
        self.pd.clear();
        for &v in &sh.v {
            let t = turn(v, ql, qr);
            let k = s.depth4 / (s.depth4 - t[3]);
            let q = [t[0] * k, t[1] * k, t[2] * k];
            let m = &s.turn;
            let at = |r: usize| m[r * 3] * q[0] + m[r * 3 + 1] * q[1] + m[r * 3 + 2] * q[2];
            let q = [at(0), at(1), at(2)];
            self.p.push(q);
            self.pd.push(if sh.flat { q[2] } else { t[3] });
        }
        let mut near = self.pd.iter().copied().fold(f64::INFINITY, f64::min);
        let far = self.pd.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let mut span = (far - near).max(1e-6);
        if span < DEPTH_FLOOR {
            (near, span) = (far - DEPTH_FLOOR, DEPTH_FLOOR);
        }
        let m = sh.e.len() as f64;
        let dens = (340.0 / m.max(1.0)).clamp(0.42, 1.0);
        let heavy = m > 500.0;
        let sz = s.zoom.max(1e-3);
        let wscale = (0.75 + 0.35 * s.bright).clamp(0.6, 1.35);

        self.order.clear();
        let pd = &self.pd;
        self.order.extend(sh.e.iter().enumerate().map(|(i, e)| {
            ((pd[e[0] as usize] + pd[e[1] as usize]) * 0.5, i as u32)
        }));
        self.order.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        self.lines.clear();
        self.l_top = 0.0;
        for &(d, i) in &self.order {
            let t = (d - near) / span;
            let alpha = ((0.10 + 0.90 * t * t) * (s.bright * dens)).clamp(0.015, 1.0) * s.lines_alpha;
            let width = (if heavy { 0.35 + 0.85 * t } else { 0.5 + 1.5 * t }) * wscale * sz;
            self.l_top = self.l_top.max(alpha);
            let [a, b] = sh.e[i as usize].map(|k| self.p[k as usize].map(|x| x as f32));
            for c in EDGE {
                self.lines.extend_from_slice(&[a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1],
                                               width as f32, alpha as f32, 1.0, 1.0, 1.0]);
            }
        }

        self.order.clear();
        self.order.extend(pd.iter().take(sh.dots).enumerate().map(|(i, &d)| (d, i as u32)));
        self.order.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        self.points.clear();
        self.p_top = 0.0;
        let pb = s.bright * (dens * 1.5).clamp(0.55, 1.0);
        for &(d, i) in &self.order {
            let t = (d - near) / span;
            let r = ((if heavy { 1.0 } else { 1.7 }) + 2.3 * t * t) * dpr * sz;
            let a = ((0.32 + 0.68 * t) * pb).clamp(0.05, 1.0) * s.points_alpha;
            self.p_top = self.p_top.max(a);
            let q = self.p[i as usize].map(|x| x as f32);
            for c in POINT {
                self.points.extend_from_slice(&[q[0], q[1], q[2], c[0], c[1], r as f32, a as f32,
                                                RED[0], RED[1], RED[2]]);
            }
        }
    }
}
