//! The body fit's heavy parts, compiled: the person cut out of a depth picture, the
//! cloud averaged into voxels, the limb search, the settle over the terms, and how well
//! a pose matches.
//!
//! `hyperspace/skeleton.py` holds the same work in Python, says what each rule is, and is
//! what the fit runs where this library is not built. The two answer alike
//! (`tests/devices/test_body_native.py`), so a change to a rule is made in both. Every
//! constant a rule turns on is the caller's (`Rules`), so there is one copy.
//!
//! The functions of the C ABI start with `hb_`. Each returns a count or 0, `REFUSED` for
//! arguments it can't work on (a null pointer), and `FAILED` for a fault in here, which
//! never crosses into the caller as a panic.

mod foreground;
mod geometry;
mod matching;
mod search;
mod settle;
mod voxels;

pub use foreground::{foreground, Grid};
pub use geometry::{Pose, View, NJ, NT, V3};
pub use matching::{confidence, near_tubes, weak_limbs, Match};
pub use search::search_limbs;
pub use settle::settle;
pub use voxels::{voxels, Voxels};

use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice::{from_raw_parts, from_raw_parts_mut};

/// Moved with any change to a signature or a struct here (`bodynative.ABI`).
pub const ABI: i32 = 1;
pub const FAILED: i64 = -1;
pub const REFUSED: i64 = -2;

pub const LINKS: usize = 26;
pub const PAIRS: usize = 27;
pub const LIMBS: usize = 4;
pub const TERMS: usize = 9;
/// Samples along a tube: the data terms' and the free-space term's.
pub const SAMPLES: usize = 4;
pub const FREE_SAMPLES: usize = 6;

/// `skeleton.py`'s constants, by the names they have there (a term's own are its class's).
#[repr(C)]
#[derive(Clone, Debug)]
pub struct Rules {
    pub jump: f64,
    pub jump_z2: f64,
    pub ramp: f64,
    pub ramp_z2: f64,
    pub area_min: f64,
    pub front: f64,
    pub room_rim: f64,
    pub search_near: f64,
    pub search_inside: f64,
    pub search_air: f64,
    pub search_empty: f64,
    pub search_stay: f64,
    pub search_rest: f64,
    pub search_bent: f64,
    pub data_n: f64,
    pub centroids_sigma: f64,
    pub coverage_sigma: f64,
    pub coverage_slack: f64,
    pub coverage_gain: f64,
    pub free_margin: f64,
    pub free_reach: f64,
    pub free_sigma: f64,
    pub fold_most: f64,
    pub limits_slack: f64,
    pub limits_cone: f64,
    pub limits_gain: f64,
    pub collisions_touch: f64,
    pub collisions_gain: f64,
    pub match_far: f64,
    pub match_good: f64,
    pub match_span: f64,
    pub match_near: f64,
    pub limb_weak: f64,
    pub limb_stray: f64,
    pub stray_gap: f64,
    pub tube_samples: [f64; SAMPLES],
    pub free_samples: [f64; FREE_SAMPLES],
    pub link_k: [f64; LINKS],
    pub link_len: [f64; LINKS],
    pub speed: [f64; NJ],
    pub rest: Pose,
    pub tube_a: [i32; NT],
    pub tube_b: [i32; NT],
    pub link_a: [i32; LINKS],
    pub link_b: [i32; LINKS],
    pub collide: [[i32; 2]; PAIRS],
    /// Root, middle and end joint, upper and lower tube: left then right arm, left then right leg.
    pub limbs: [[i32; 5]; LIMBS],
    pub core: [i32; 6],
    pub rest_joints: [i32; 9],
    pub pelvis: i32,
    pub neck: i32,
    pub head: i32,
    pub head_tube: i32,
    pub fringe: i32,
    pub search_keep: i32,
}

/// `skeleton.Suggestions` as it crosses. No `depth` or no `view` is a null pointer.
#[repr(C)]
pub struct RawScene {
    centroids: *const V3,
    counts: *const f64,
    count: usize,
    depth: *const u16,
    depth_h: usize,
    depth_w: usize,
    view: *const View,
    sizes: [f64; NT],
    predicted: Pose,
    previous: Pose,
    dt: f64,
    height: f64,
    hand: f64,
}

/// What a frame offers the fit (`skeleton.Suggestions`).
#[derive(Clone, Copy)]
pub struct Scene<'a> {
    pub centroids: &'a [V3],
    pub counts: &'a [f64],
    pub depth: Option<Picture<'a>>,
    pub view: Option<&'a View>,
    pub sizes: &'a [f64; NT],
    pub predicted: &'a Pose,
    pub previous: &'a Pose,
    pub dt: f64,
    pub height: f64,
    pub hand: f64,
}

/// A depth picture, `h` rows of `w` millimetres.
#[derive(Clone, Copy)]
pub struct Picture<'a> {
    pub mm: &'a [u16],
    pub h: usize,
    pub w: usize,
}

impl RawScene {
    /// # Safety
    /// `centroids` and `counts` hold `count` each, `depth` `depth_h * depth_w`.
    unsafe fn read(&self) -> Option<Scene<'_>> {
        let depth = match slice(self.depth, self.depth_h.checked_mul(self.depth_w)?) {
            Some(mm) if !self.depth.is_null() => Some(Picture { mm, h: self.depth_h, w: self.depth_w }),
            _ => None,
        };
        Some(Scene {
            centroids: slice(self.centroids, self.count)?,
            counts: slice(self.counts, self.count)?,
            depth,
            view: self.view.as_ref(),
            sizes: &self.sizes,
            predicted: &self.predicted,
            previous: &self.previous,
            dt: self.dt,
            height: self.height,
            hand: self.hand,
        })
    }
}

/// The `n` values at `p`; None for a null pointer to more than none.
unsafe fn slice<'a, T>(p: *const T, n: usize) -> Option<&'a [T]> {
    match (p.is_null(), n) {
        (_, 0) => Some(&[]),
        (true, _) => None,
        _ => Some(from_raw_parts(p, n)),
    }
}

unsafe fn slice_mut<'a, T>(p: *mut T, n: usize) -> Option<&'a mut [T]> {
    match (p.is_null(), n) {
        (_, 0) => Some(&mut []),
        (true, _) => None,
        _ => Some(from_raw_parts_mut(p, n)),
    }
}

fn guard(work: impl FnOnce() -> Option<i64>) -> i64 {
    match catch_unwind(AssertUnwindSafe(work)) {
        Ok(got) => got.unwrap_or(REFUSED),
        Err(_) => FAILED,
    }
}

#[no_mangle]
pub extern "C" fn hb_abi() -> i32 {
    ABI
}

/// The size of `Rules`, which the caller's own layout must have.
#[no_mangle]
pub extern "C" fn hb_rules_size() -> usize {
    std::mem::size_of::<Rules>()
}

/// `skeleton.foreground`: which of `points` are the person, 0 or 1 each in `out`. Returns how many.
///
/// # Safety
/// `points`, `drop` (or null) and `out` hold `count` each, `grid.depth` its `h * w`.
#[no_mangle]
pub unsafe extern "C" fn hb_foreground(
    rules: *const Rules, view: *const View, grid: *const foreground::RawGrid, points: *const V3,
    drop: *const u8, count: usize, out: *mut u8,
) -> i64 {
    guard(|| {
        let raw = grid.as_ref()?;
        let grid = Grid {
            depth: slice(raw.depth, raw.h.checked_mul(raw.w)?)?,
            h: raw.h,
            w: raw.w,
            scale: raw.scale,
            step: raw.step,
            edge: raw.edge,
        };
        let drop = if drop.is_null() { None } else { slice(drop, count) };
        let out = slice_mut(out, count)?;
        foreground(rules.as_ref()?, view.as_ref()?, &grid, slice(points, count)?, drop, out);
        Some(out.iter().map(|&m| m as i64).sum())
    })
}

/// `skeleton.voxels`: `points` averaged into cells of `cell`, `centroids` and `counts` in the
/// cells' order. Returns how many cells.
///
/// # Safety
/// `points`, `centroids` and `counts` hold `count` each.
#[no_mangle]
pub unsafe extern "C" fn hb_voxels(
    points: *const V3, count: usize, cell: f64, centroids: *mut V3, counts: *mut f64,
) -> i64 {
    guard(|| {
        let (to, n) = (slice_mut(centroids, count)?, slice_mut(counts, count)?);
        let got = voxels(slice(points, count)?, cell);
        to[..got.centroids.len()].copy_from_slice(&got.centroids);
        n[..got.counts.len()].copy_from_slice(&got.counts);
        Some(got.counts.len() as i64)
    })
}

/// `skeleton._near_tubes`: which of `points` lie within `reach` of the surface of a tube of `pose`,
/// 0 or 1 each in `out`. Returns how many.
///
/// # Safety
/// `points` and `out` hold `count` each; every other pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hb_near_tubes(
    rules: *const Rules, points: *const V3, count: usize, pose: *const Pose,
    sizes: *const [f64; NT], reach: f64, out: *mut u8,
) -> i64 {
    guard(|| {
        let (points, out) = (slice(points, count)?, slice_mut(out, count)?);
        near_tubes(rules.as_ref()?, points, pose.as_ref()?, sizes.as_ref()?, reach, out);
        Some(out.iter().map(|&m| m as i64).sum())
    })
}

/// `skeleton.search_limbs` over the limbs whose bit is set in `limbs`, `pose` moved in place.
///
/// # Safety
/// `directions` holds `count`; every other pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hb_search_limbs(
    rules: *const Rules, scene: *const RawScene, directions: *const V3, count: usize,
    limbs: *const i32, limb_count: usize, pose: *mut Pose,
) -> i64 {
    guard(|| {
        let scene = scene.as_ref()?.read()?;
        let limbs: Vec<usize> = slice(limbs, limb_count)?.iter().map(|&k| k as usize).collect();
        let pose = pose.as_mut()?;
        *pose = search_limbs(rules.as_ref()?, &scene, slice(directions, count)?, &limbs, pose);
        Some(0)
    })
}

/// `skeleton.settle` over the terms in `TERMS`' order, `pose` moved in place; a term of no
/// weight costs 0 in `costs`.
///
/// # Safety
/// Every pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hb_settle(
    rules: *const Rules, scene: *const RawScene, weights: *const [f64; TERMS], iterations: i32,
    damping: f64, max_step: f64, pose: *mut Pose, costs: *mut [f64; TERMS],
) -> i64 {
    guard(|| {
        let (scene, pose, costs) = (scene.as_ref()?.read()?, pose.as_mut()?, costs.as_mut()?);
        (*pose, *costs) =
            settle(rules.as_ref()?, &scene, weights.as_ref()?, iterations, damping, max_step, pose);
        Some(0)
    })
}

/// `skeleton._confidence`: how well `pose` matches.
///
/// # Safety
/// Every pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hb_confidence(
    rules: *const Rules, scene: *const RawScene, pose: *const Pose, out: *mut Match,
) -> i64 {
    guard(|| {
        let scene = scene.as_ref()?.read()?;
        *out.as_mut()? = confidence(rules.as_ref()?, &scene, pose.as_ref()?);
        Some(0)
    })
}

/// `skeleton._weak_limbs`: a bit for each limb worth searching afresh.
///
/// # Safety
/// Every pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hb_weak_limbs(
    rules: *const Rules, scene: *const RawScene, pose: *const Pose, joint: *const [f64; NJ],
) -> i64 {
    guard(|| {
        let scene = scene.as_ref()?.read()?;
        Some(weak_limbs(rules.as_ref()?, &scene, pose.as_ref()?, joint.as_ref()?))
    })
}
