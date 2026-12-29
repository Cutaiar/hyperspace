//! What can be said without the Python: known landmarks, on whatever chip this is built for. That it
//! answers as `mandel.py` does is `tests/render/test_mandel_native.py`'s.

use hs_mandel::*;

const RULES: Rules = Rules {
    snap_trust: 0.05, snap_faint: 0.1, hold_shrink: 0.1, hold_turn: 0.2, reach_fine: 1.0 / 128.0,
    reach_tiny: 1e-15, deepest: 1e13, snap_period: 6, snap_tries: 48, snap_steps_max: 4096,
    hold_split: 10, hold_orbit: 256, reach_most: 200,
};

fn near(a: C, re: f64, im: f64) -> bool {
    (a - C { re, im }).abs() < 1e-14
}

fn julia(c: C) -> Terms {
    Terms { at: [0.0, 0.0, c.re, c.im, 1.0], power: 2 }
}

/// c = i: 0 → i → i − 1 → −i → i − 1, a cycle of two with the multiplier 4(1 + i).
#[test]
fn the_mandelbrot_sets_own_point_at_i() {
    let set = Terms { at: [0.0; 5], power: 2 };
    let got = centred(&RULES, C { re: 1e-6, im: 1.0 }, 1e-4, &set).unwrap();
    assert!(near(got.at, 0.0, 1.0), "{got:?}");
    assert_eq!(got.cycle, Cycle { start: 2, period: 2 });
    assert!((got.by - C { re: 4.0, im: 4.0 }).abs() < 1e-12);
}

/// The Julia set of −2 is the segment [−2, 2]: its fixed points are 2 and −1.
#[test]
fn a_julia_sets_fixed_point_is_found_and_followed() {
    let from = julia(C { re: -2.0, im: 0.0 });
    let got = centred(&RULES, C { re: 2.0 + 1e-6, im: 0.0 }, 1e-4, &from).unwrap();
    assert!(near(got.at, 2.0, 0.0), "{got:?}");
    // z² + c = z at (1 + √(1 − 4c)) / 2
    let to = julia(C { re: -1.0, im: 0.0 });
    let moved = follow(&RULES, got, &from, &to, 300).unwrap();
    assert!(near(moved.at, (1.0 + 5f64.sqrt()) / 2.0, 0.0), "{moved:?}");
}

/// Every point of that set is on the segment, and a search finds one of them in view.
#[test]
fn a_search_finds_a_point_of_the_set() {
    let look = Look { here: C { re: 1.3, im: 0.01 }, height: 0.2, side: 5, far: 256 };
    let got = search(&RULES, &look, &julia(C { re: -2.0, im: 0.0 })).unwrap();
    assert!(got.at.im.abs() < 1e-14 && (got.at.re - 1.3).abs() <= 0.1, "{got:?}");
}

/// That fixed point stops repelling at c = ¼, 2¼ from −2, and does so nowhere the other way.
#[test]
fn a_range_stops_short_of_the_wall_and_runs_to_the_params_end() {
    let from = julia(C { re: -2.0, im: 0.0 });
    let mark = centred(&RULES, C { re: 2.0, im: 0.0 }, 1e-4, &from).unwrap();
    let view = View { slack: 1.0, hold: 1.0, cap: 4096.0, zoom: 1e13 };
    let rays = [Ray { term: 2, end: 2.0, first: 0.25 }, Ray { term: 2, end: -4.0, first: 0.25 }];
    let mut out = [Reached::default(); 2];
    march(&RULES, mark, &from, &view, &rays, &mut out);
    assert_eq!((out[0].why, out[1].why), (1, 0));
    assert!(out[0].far > 2.1 && out[0].far < 2.25, "{out:?}");
    assert_eq!(out[1].far, 2.0);
}
