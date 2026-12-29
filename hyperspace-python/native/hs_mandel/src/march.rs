//! A landmark followed as the terms move: to given terms (`follow`), and out along each
//! term as far as it goes (`march`).

use crate::lanes::{C, V, Z};
use crate::newton::{newton, turn, Mark, Said, Solve, Terms};
use crate::Rules;

/// Whether `got` is `was` moved, and not a neighbour with the same cycle, by its multiplier.
fn same(rules: &Rules, was: C, got: C) -> bool {
    (got - was).abs() <= rules.hold_turn * was.abs()
}

/// `mandel.follow`, for terms of one Power.
pub fn follow(rules: &Rules, mark: Mark, from: &Terms, to: &Terms, most: i32) -> Option<Mark> {
    let (mut here, mut t, mut step, mut tries) = (mark, 0.0f64, 1.0f64, 0);
    let least = 0.5f64.powi(rules.hold_split);
    while t < 1.0 {
        tries += 1;
        let next = (t + step).min(1.0);
        let mut there = *to;
        if next < 1.0 {
            for (x, (a, b)) in there.at.iter_mut().zip(from.at.iter().zip(to.at)) {
                *x = a + (b - a) * next;
            }
        }
        match newton(rules, here.at, here.cycle, &there, true) {
            Some(got) if same(rules, here.by, got.by) => {
                (here, t, step) = (got, next, step * 2.0);
            }
            _ => {
                step *= 0.5;
                if step < least || tries >= most {
                    return None;
                }
            }
        }
    }
    Some(here)
}

/// What a range is measured for: `slack` the plane units a landmark may slide, `hold`
/// the share of its move the lock takes, and, where that is any, the `cap` on the Steps it may need
/// to `zoom`.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct View {
    pub slack: f64,
    pub hold: f64,
    pub cap: f64,
    pub zoom: f64,
}

/// One way along one term: which (`mandel.TERM_KEYS`), the param's end that way, the first step.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Ray {
    pub term: i32,
    pub end: f64,
    pub first: f64,
}

/// How far a ray got and what stopped it: `END`, `WALL` or `DRIFT`.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Reached {
    pub far: f64,
    pub why: i32,
}

pub const END: i32 = 0;
pub const WALL: i32 = 1;
pub const DRIFT: i32 = 2;

/// Registers a lane set of rays takes: four rays at once.
const M: usize = 2;
const LANES: usize = V::<M>::LANES;

/// A ray under way: the landmark as far out as it is followed, and the step being tried.
struct Walk {
    ray: usize,
    term: usize,
    from: f64,
    way: f64,
    room: f64,
    end: f64,
    at: C,
    by: C,
    gone: f64,
    step: f64,
    grow: f64,
    to: f64,
    tries: i32,
    solve: Solve,
}

impl Walk {
    fn new(ray: usize, r: &Ray, mark: &Mark, terms: &Terms) -> Self {
        let from = terms.at[r.term as usize];
        let room = (r.end - from).abs();
        Walk {
            ray, term: r.term as usize, from, way: (r.end - from).signum(), room, end: r.end,
            at: mark.at, by: mark.by, gone: 0.0, step: r.first.min(room), grow: 8.0, to: 0.0,
            tries: 0, solve: Solve::default(),
        }
    }

    /// The term's value at the next step out, or how the ray ended.
    fn next(&mut self, rules: &Rules) -> Result<f64, Reached> {
        if self.gone >= self.room {
            return Err(Reached { far: self.room, why: END });
        }
        if self.tries >= rules.reach_most {
            return Err(Reached { far: self.gone, why: WALL });
        }
        self.tries += 1;
        self.to = (self.gone + self.step).min(self.room);
        self.solve = Solve::from(self.at);
        Ok(if self.to >= self.room { self.end } else { self.from + self.way * self.to })
    }

    /// Take the answer to the step tried; how the ray ended, if it did.
    fn answer(&mut self, got: Option<Mark>, mark: &Mark, view: &View, rules: &Rules) -> Option<Reached> {
        let why = match got {
            Some(m) if same(rules, self.by, m.by)
                && !(view.hold > 0.0 && m.steps_at(view.zoom) > view.cap) =>
            {
                if (1.0 - view.hold) * (m.at - mark.at).abs() <= view.slack {
                    (self.at, self.by, self.gone) = (m.at, m.by, self.to);
                    self.step *= self.grow;
                    return None;
                }
                DRIFT
            }
            _ => WALL,
        };
        if self.step <= (rules.reach_fine * self.gone).max(rules.reach_tiny) {
            return Some(Reached { far: self.gone, why });
        }
        self.step /= 4.0;
        self.grow = 2.0;
        None
    }
}

/// `mandel._march` along every one of `rays`, a lane each: a lane whose ray ends takes the next.
pub fn march(rules: &Rules, mark: Mark, terms: &Terms, view: &View, rays: &[Ray], out: &mut [Reached]) {
    let mut lanes: [Option<Walk>; LANES] = [const { None }; LANES];
    let mut at = [terms.at; LANES];
    let mut waiting = rays.iter().enumerate();
    loop {
        for (lane, at) in lanes.iter_mut().zip(&mut at) {
            while lane.is_none() {
                let Some((i, r)) = waiting.next() else { break };
                *at = terms.at;
                let mut walk = Walk::new(i, r, &mark, terms);
                match walk.next(rules) {
                    Ok(x) => {
                        at[walk.term] = x;
                        *lane = Some(walk);
                    }
                    Err(done) => out[i] = done,
                }
            }
        }
        if lanes.iter().all(Option::is_none) {
            return;
        }
        // an idle lane runs the landmark itself
        let from = |j: usize| lanes[j].as_ref().map_or(mark.at, |w| w.solve.q);
        let q = Z::<M> { re: V::of(|j| from(j).re), im: V::of(|j| from(j).im) };
        let v: [V<M>; 5] = std::array::from_fn(|k| V::of(|j| at[j][k]));
        let t = turn(q, &v, terms.power as usize, mark.cycle);
        for (j, (lane, at)) in lanes.iter_mut().zip(&mut at).enumerate() {
            let Some(walk) = lane else { continue };
            let got = match walk.solve.take(&t, j, true, rules) {
                Said::More => continue,
                Said::None => None,
                Said::Found(at, by) => Some(Mark { at, by, cycle: mark.cycle }),
            };
            let done = walk.answer(got, &mark, view, rules).or_else(|| match walk.next(rules) {
                Ok(x) => {
                    at[walk.term] = x;
                    None
                }
                Err(done) => Some(done),
            });
            if let Some(done) = done {
                out[walk.ray] = done;
                *lane = None;
            }
        }
    }
}
