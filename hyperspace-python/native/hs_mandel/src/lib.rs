//! The Mandelbrot effect's landmarks, compiled: finding them, following one as the
//! terms move, and how far each term may go before a wall.
//!
//! `hyperspace/mandel.py` holds the same work in Python, says what a landmark and a
//! wall are, and is what the app runs where this library is not built. The two answer
//! alike (`tests/render/test_mandel_native.py`), so a change to a rule is made in both.
//! Every constant a rule turns on is the caller's (`Rules`), so there is one copy.
//!
//! The functions of the C ABI start with `hm_`. Each returns 1 for an answer, 0 for none
//! and `FAILED` for a fault in here, which never crosses into the caller as a panic.

mod lanes;
mod march;
mod newton;
mod search;

pub use lanes::C;
pub use march::{follow, march, Ray, Reached, View};
pub use newton::{newton, Cycle, Mark, Terms};
pub use search::{centred, search, Look};

use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice::{from_raw_parts, from_raw_parts_mut};

/// Moved with any change to a signature or a struct here (`mandelnative.ABI`).
pub const ABI: i32 = 1;
pub const FAILED: i32 = -1;

/// `mandel.py`'s constants of the same names.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Rules {
    pub snap_trust: f64,
    pub snap_faint: f64,
    pub hold_shrink: f64,
    pub hold_turn: f64,
    pub reach_fine: f64,
    pub reach_tiny: f64,
    pub deepest: f64,
    pub snap_period: i32,
    pub snap_tries: i32,
    pub snap_steps_max: i32,
    pub hold_split: i32,
    pub hold_orbit: i32,
    pub reach_most: i32,
}

fn guard(work: impl FnOnce() -> bool) -> i32 {
    match catch_unwind(AssertUnwindSafe(work)) {
        Ok(found) => found as i32,
        Err(_) => FAILED,
    }
}

/// Write `got` to `out`, and whether there was one.
///
/// # Safety
/// `out` is valid for a write.
unsafe fn give(got: Option<Mark>, out: *mut Mark) -> bool {
    if let Some(mark) = got {
        *out = mark;
    }
    got.is_some()
}

#[no_mangle]
pub extern "C" fn hm_abi() -> i32 {
    ABI
}

/// # Safety
/// Every pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hm_follow(
    rules: *const Rules, mark: *const Mark, from: *const Terms, to: *const Terms, most: i32,
    out: *mut Mark,
) -> i32 {
    guard(|| give(follow(&*rules, *mark, &*from, &*to, most), out))
}

/// # Safety
/// Every pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hm_centred(
    rules: *const Rules, here: *const C, near: f64, terms: *const Terms, out: *mut Mark,
) -> i32 {
    guard(|| give(centred(&*rules, *here, near, &*terms), out))
}

/// # Safety
/// Every pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hm_search(
    rules: *const Rules, look: *const Look, terms: *const Terms, out: *mut Mark,
) -> i32 {
    guard(|| give(search(&*rules, &*look, &*terms), out))
}

/// # Safety
/// `rays` and `out` hold `count` each; every other pointer is valid for what it points to.
#[no_mangle]
pub unsafe extern "C" fn hm_march(
    rules: *const Rules, mark: *const Mark, terms: *const Terms, view: *const View,
    rays: *const Ray, count: usize, out: *mut Reached,
) -> i32 {
    guard(|| {
        march(&*rules, *mark, &*terms, &*view, from_raw_parts(rays, count),
              from_raw_parts_mut(out, count));
        true
    })
}
