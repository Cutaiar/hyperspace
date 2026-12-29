//! What can be said without the Python: known figures and pictures, on whatever chip this is built
//! for. That it answers as `skeleton.py` does is `tests/devices/test_body_native.py`'s.

use hs_body::*;

const HEIGHT: f64 = 1.75;
/// Pelvis, neck, head, then shoulder–elbow–wrist and hip–knee–ankle, left before right.
const REST: Pose = [
    [0.0, 0.545, 0.0], [0.0, 0.870, 0.0], [0.0, 0.935, 0.005],
    [0.100, 0.818, 0.0], [0.165, 0.640, 0.0], [0.225, 0.510, 0.010],
    [-0.100, 0.818, 0.0], [-0.165, 0.640, 0.0], [-0.225, 0.510, 0.010],
    [0.055, 0.530, 0.0], [0.055, 0.285, 0.005], [0.055, 0.040, 0.0],
    [-0.055, 0.530, 0.0], [-0.055, 0.285, 0.005], [-0.055, 0.040, 0.0],
];
/// `bodyspec.TUBES`' ends.
const A: [i32; NT] = [0, 1, 3, 3, 6, 9, 3, 4, 6, 7, 9, 10, 12, 13];
const B: [i32; NT] = [1, 2, 6, 9, 12, 12, 4, 5, 7, 8, 10, 11, 13, 14];
const VIEW: View = View { focal: 140.0, width: 160.0, height: 120.0, centre: 2.0, mirror: 0 };

fn rules() -> Rules {
    // the tubes, and neck to shoulders and pelvis to hips, over again to fill the table
    let braces = [(1, 3), (1, 6), (0, 9), (0, 12), (3, 12), (6, 9)];
    let link = |i: usize| if i < NT { (A[i], B[i]) } else { braces[(i - NT) % braces.len()] };
    let length = |i: usize| {
        let (a, b) = (REST[link(i).0 as usize], REST[link(i).1 as usize]);
        (0..3).map(|k| (a[k] - b[k]).powi(2)).sum::<f64>().sqrt()
    };
    Rules {
        jump: 0.03, jump_z2: 0.015, ramp: 0.10, ramp_z2: 0.01, area_min: 0.08, front: 0.5,
        room_rim: 0.4, search_near: 0.035, search_inside: 0.02, search_air: 0.07, search_empty: 1.5,
        search_stay: 2.0, search_rest: 2.0, search_bent: 1e-3, data_n: 400.0, centroids_sigma: 0.04,
        coverage_sigma: 0.12, coverage_slack: 0.015, coverage_gain: 1.5, free_margin: 0.04,
        free_reach: 0.25, free_sigma: 0.15, fold_most: -0.866, limits_slack: 0.01, limits_cone: 0.5,
        limits_gain: 3.0, collisions_touch: 0.9, collisions_gain: 3.0, match_far: 0.3,
        match_good: 0.015, match_span: 0.06, match_near: 0.06, limb_weak: 0.5, limb_stray: 0.02,
        stray_gap: 0.06, tube_samples: [0.125, 0.375, 0.625, 0.875],
        free_samples: [0.0, 0.2, 0.4, 0.6, 0.8, 1.0], link_k: [1.0; LINKS],
        link_len: std::array::from_fn(length), speed: [5.0; NJ], rest: REST, tube_a: A, tube_b: B,
        link_a: std::array::from_fn(|i| link(i).0), link_b: std::array::from_fn(|i| link(i).1),
        // each forearm against the spine
        collide: std::array::from_fn(|i| [if i % 2 == 0 { 7 } else { 9 }, 0]),
        limbs: [[3, 4, 5, 6, 7], [6, 7, 8, 8, 9], [9, 10, 11, 10, 11], [12, 13, 14, 12, 13]],
        core: [0, 1, 2, 3, 4, 5], rest_joints: [2, 4, 5, 7, 8, 10, 11, 13, 14], pelvis: 0, neck: 1,
        head: 2, head_tube: 1, fringe: 2, search_keep: 6,
    }
}

fn standing() -> Pose {
    REST.map(|j| j.map(|v| v * HEIGHT))
}

/// Points round every tube of `p`, on its surface.
fn surface(p: &Pose, size: f64) -> Vec<V3> {
    let mut out = Vec::new();
    for (&a, &b) in A.iter().zip(&B) {
        let (a, b) = (p[a as usize], p[b as usize]);
        let d: V3 = std::array::from_fn(|k| b[k] - a[k]);
        // two axes across it
        let across = if d[1].abs() > d[0].abs() { [d[1], -d[0], 0.0] } else { [-d[1], d[0], 0.0] };
        let long = (across[0].powi(2) + across[1].powi(2)).sqrt();
        for i in 0..12 {
            for s in 0..8 {
                let (sin, cos) = (s as f64 * std::f64::consts::FRAC_PI_4).sin_cos();
                let t = i as f64 / 11.0;
                out.push([a[0] + t * d[0] + size * cos * across[0] / long,
                          a[1] + t * d[1] + size * cos * across[1] / long, a[2] + t * d[2] + size * sin]);
            }
        }
    }
    out
}

struct Frame {
    points: Vec<V3>,
    counts: Vec<f64>,
    truth: Pose,
}

const SIZES: [f64; NT] = [0.05; NT];

impl Frame {
    fn of(truth: Pose) -> Frame {
        let points = surface(&truth, SIZES[0]);
        Frame { counts: vec![1.0; points.len()], points, truth }
    }

    fn scene(&self) -> Scene<'_> {
        Scene { centroids: &self.points, counts: &self.counts, depth: None, view: None, sizes: &SIZES,
                predicted: &self.truth, previous: &self.truth, dt: 1.0 / 30.0, height: HEIGHT, hand: 1.0 }
    }
}

fn furthest(a: &Pose, b: &Pose) -> f64 {
    a.iter().zip(b).map(|(a, b)| (0..3).map(|k| (a[k] - b[k]).powi(2)).sum::<f64>().sqrt()).fold(0.0, f64::max)
}

#[test]
fn a_pose_beside_its_points_settles_onto_them() {
    let frame = Frame::of(standing());
    let from = frame.truth.map(|j| [j[0] + 0.03, j[1] - 0.02, j[2] + 0.03]);
    let weights = [1.0, 0.6, 0.5, 400.0, 30.0, 30.0, 0.0, 0.0, 0.0];
    let (got, costs) = settle(&rules(), &frame.scene(), &weights, 10, 1e-3, 0.15, &from);
    assert!(furthest(&got, &frame.truth) < 0.02, "{}", furthest(&got, &frame.truth));
    assert!(costs[3] < 1e-2 && costs[6] == 0.0, "{costs:?}");
}

#[test]
fn a_step_is_no_longer_than_allowed_and_no_steps_move_nothing() {
    let frame = Frame::of(standing());
    let from = frame.truth.map(|j| [j[0] + 1.0, j[1], j[2]]);
    let weights = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0];
    let (got, _) = settle(&rules(), &frame.scene(), &weights, 1, 0.0, 0.15, &from);
    assert!((furthest(&got, &from) - 0.15).abs() < 1e-12);
    assert_eq!(settle(&rules(), &frame.scene(), &weights, 0, 0.0, 0.15, &from).0, from);
    // nothing pulls and nothing damps: 45 equations that say nothing
    assert_eq!(settle(&rules(), &frame.scene(), &[0.0; TERMS], 3, 0.0, 0.15, &from).0, from);
}

#[test]
fn a_true_pose_matches_and_a_raised_arm_is_weak_until_searched() {
    let (r, hanging) = (rules(), standing());
    let mut raised = hanging;
    raised[4] = [hanging[3][0] + 0.33, hanging[3][1] + 0.02, 0.0];
    raised[5] = [hanging[3][0] + 0.58, hanging[3][1] + 0.04, 0.0];
    let frame = Frame::of(raised);
    let there = confidence(&r, &frame.scene(), &raised);
    assert!(there.overall > 0.99 && there.rms < 1e-3, "{there:?}");
    assert_eq!(weak_limbs(&r, &frame.scene(), &raised, &there.joint), 0);
    let off = confidence(&r, &frame.scene(), &hanging);
    assert!(off.overall < there.overall);
    assert_eq!(weak_limbs(&r, &frame.scene(), &hanging, &off.joint) & 1, 1);

    let directions: Vec<V3> = (0..64).map(|i| {
        let y = 1.0 - (2.0 * i as f64 + 1.0) / 64.0;
        let turn = i as f64 * 2.399963;
        [turn.cos() * (1.0 - y * y).sqrt(), y, turn.sin() * (1.0 - y * y).sqrt()]
    }).collect();
    let got = search_limbs(&r, &frame.scene(), &directions, &[0], &hanging);
    let from = |p: &Pose| furthest(&{ let mut q = raised; q[5] = p[5]; q }, &raised);
    assert!(from(&got) < 0.2 && from(&hanging) > 0.5, "{} {}", from(&got), from(&hanging));
    assert_eq!(got[8], hanging[8]);
}

/// A slab 2 m away in front of a wall 4 m away: a point per pixel, and which are the slab's.
fn slab() -> (Vec<f64>, Vec<V3>, Vec<u8>) {
    let (mut depth, mut points, mut slab) = (Vec::new(), Vec::new(), Vec::new());
    for y in 0..120 {
        for x in 0..160 {
            let on = (30..90).contains(&y) && (50..100).contains(&x);
            let z = if on { 2.0 } else { 4.0 };
            depth.push(z);
            slab.push(on as u8);
            points.push([(x as f64 - 80.0) * z / 140.0, (60.0 - y as f64) * z / 140.0, 2.0 - z]);
        }
    }
    (depth, points, slab)
}

#[test]
fn what_stands_in_front_is_kept_and_a_wall_alone_is_nothing() {
    let (depth, points, slab) = slab();
    let grid = Grid { depth: &depth, h: 120, w: 160, scale: 1.0, step: 1.0, edge: 5 };
    let mut out = vec![9; points.len()];
    foreground(&rules(), &VIEW, &grid, &points, None, &mut out);
    assert_eq!(out, slab);
    let floor: Vec<u8> = (0..points.len()).map(|i| (i / 160 >= 80) as u8).collect();
    foreground(&rules(), &VIEW, &grid, &points, Some(&floor), &mut out);
    let above: Vec<u8> = slab.iter().zip(&floor).map(|(s, f)| s & (1 - f)).collect();
    assert_eq!(out, above);
    foreground(&rules(), &VIEW, &Grid { depth: &vec![4.0; depth.len()], ..grid }, &points, None, &mut out);
    assert_eq!(out.iter().sum::<u8>(), 0);
}

#[test]
fn a_point_that_is_no_number_is_no_fault() {
    let (depth, mut points, _) = slab();
    points[0] = [f64::NAN; 3];
    points[1] = [f64::INFINITY, -1e300, 1e300];
    let grid = Grid { depth: &depth, h: 120, w: 160, scale: 1.0, step: 1.0, edge: 500 };
    foreground(&rules(), &VIEW, &grid, &points, None, &mut vec![0; points.len()]);
    assert_eq!(voxels(&points[..2], 0.1).counts.iter().sum::<f64>(), 2.0);
}

#[test]
fn voxels_are_means_in_order() {
    let got = voxels(&[[0.31, 0.0, 0.0], [0.01, 0.0, 0.0], [-0.01, 0.0, 0.0], [0.03, 0.02, 0.0]], 0.1);
    assert_eq!(got.counts, [1.0, 2.0, 1.0]);
    assert_eq!(got.centroids, [[-0.01, 0.0, 0.0], [0.02, 0.01, 0.0], [0.31, 0.0, 0.0]]);
    assert!(voxels(&[], 0.1).counts.is_empty());
}
