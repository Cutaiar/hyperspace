//! Landmarks looked for: the one a view is centred on, and the one that stands out in it.

use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashSet};

use crate::lanes::{C, V, Z};
use crate::newton::{laid, meets, newton, Cycle, Mark, Terms, SLICE};
use crate::Rules;

/// |z|² from here on has escaped, for a search.
const OUT: f64 = 16.0;

/// `mandel.centred`: the landmark within `near` of `here`, of several the one that repeats soonest.
pub fn centred(rules: &Rules, here: C, near: f64, terms: &Terms) -> Option<Mark> {
    let p = terms.power as usize;
    let at = terms.at.map(V::<1>::all);
    let s = terms.at[SLICE];
    let (c, mut z) = laid(Z::<1>::all(here.re, here.im), &at);
    let mut d = Z::all(s, 0.0);
    let mut orbit = Vec::with_capacity(rules.hold_orbit as usize);
    for n in 0..rules.hold_orbit as usize {
        orbit.push((z, d));
        if z.norm().below(V::all(OUT)) & 1 == 0 {
            return None;
        }
        for period in 1..=n.min(rules.snap_period as usize) {
            let start = n - period;
            if start == 0 && s == 0.0 {
                continue; // z₀ is no point of the plane here
            }
            let (g, dg) = if start > 0 {
                let ((a, da), (b, db)) = (orbit[start - 1], orbit[n - 1]);
                meets(a, da, b, db, p)
            } else {
                (z - orbit[0].0, d - orbit[0].1)
            };
            if g.get(0).abs() <= near * dg.get(0).abs() {
                let cycle = Cycle { start: start as i32, period: period as i32 };
                if let Some(got) = newton(rules, here, cycle, terms, false) {
                    if (got.at - here).abs() <= near {
                        return Some(got);
                    }
                }
            }
        }
        (z, d) = stepped(z, d, c, V::all(1.0 - s), p);
    }
    None
}

#[inline(always)]
fn stepped<const M: usize>(z: Z<M>, d: Z<M>, c: Z<M>, own: V<M>, p: usize) -> (Z<M>, Z<M>) {
    let w = z.pow(p - 1);
    let mut d = (w * d).scale(V::all(p as f64));
    d.re = d.re + own;
    (w * z + c, d)
}

/// A view looked over (`mandel._snap_in`): its centre and height, the points a side it starts
/// from, how far each one's orbit is followed.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Look {
    pub here: C,
    pub height: f64,
    pub side: i32,
    pub far: i32,
}

/// A place a landmark may be. The heap gives the best first and, of equals, the one the
/// Python search reads first, so a view with a mirror line has one answer in both.
struct Guess {
    score: f64,
    at: C,
    cycle: Cycle,
    from: usize,
}

impl Guess {
    fn order(&self) -> (i32, i32, usize) {
        (self.cycle.period, self.cycle.start, self.from)
    }
}
impl Ord for Guess {
    fn cmp(&self, b: &Self) -> Ordering {
        self.score.total_cmp(&b.score).then_with(|| b.order().cmp(&self.order()))
    }
}
impl PartialOrd for Guess {
    fn partial_cmp(&self, b: &Self) -> Option<Ordering> {
        Some(self.cmp(b))
    }
}
impl PartialEq for Guess {
    fn eq(&self, b: &Self) -> bool {
        self.cmp(b) == Ordering::Equal
    }
}
impl Eq for Guess {}

/// Registers a lane set of starting points takes: two at once. More go no faster, since every
/// step of each orbit is kept and read back, and that is memory's work.
const M: usize = 1;
const LANES: usize = V::<M>::LANES;

/// `mandel._snap_in`: the landmark that stands out most near the middle of a view.
pub fn search(rules: &Rules, look: &Look, terms: &Terms) -> Option<Mark> {
    let guesses = match terms.power {
        2 => guessed(rules, look, terms, 2),
        3 => guessed(rules, look, terms, 3),
        p => guessed(rules, look, terms, p as usize),
    };
    best(rules, look, terms, guesses)
}

#[inline(always)]
fn guessed(rules: &Rules, look: &Look, terms: &Terms, p: usize) -> Vec<Guess> {
    let (side, far, height) = (look.side as usize, look.far as usize, look.height);
    let along = |i: usize| (-0.4 + 0.8 * i as f64 / (side - 1).max(1) as f64) * height;
    let starts: Vec<C> = (0..side * side)
        .map(|i| look.here + C { re: along(i % side), im: along(i / side) })
        .collect();
    let at = terms.at.map(V::<M>::all);
    let (s, own) = (terms.at[SLICE], V::all(1.0 - terms.at[SLICE]));
    let trust = V::<M>::all((rules.snap_trust * height).powi(2));
    let first = if s != 0.0 { 0 } else { 1 };
    let mut orbit = vec![(Z::<M>::all(0.0, 0.0), Z::<M>::all(0.0, 0.0)); far + 1];
    let mut out = Vec::new();
    for (chunk, group) in starts.chunks(LANES).enumerate() {
        // (a group short of a lane set repeats its last, unread)
        let start = |j: usize| group[j.min(group.len() - 1)];
        let q = Z::<M> { re: V::of(|j| start(j).re), im: V::of(|j| start(j).im) };
        let (c, mut z) = laid(q, &at);
        let mut d = Z::all(s, 0.0);
        orbit[0] = (z, d);
        // each lane's steps before it escaped; 0 for one that does not. Its orbit closes on
        // its own cycle, which does not repel, so it is not read
        let mut inside = [0usize; LANES];
        let mut longest = 0;
        for (n, kept) in orbit.iter_mut().enumerate().skip(1) {
            (z, d) = stepped(z, d, c, own, p);
            *kept = (z, d);
            let mut left = z.norm().below(V::all(OUT));
            if left != (1 << LANES) - 1 {
                for (j, inside) in inside.iter_mut().enumerate() {
                    if *inside == 0 && left >> j & 1 == 0 {
                        (*inside, longest) = (n, n);
                    }
                    left |= ((*inside > 0) as u32) << j;
                }
                if left == (1 << LANES) - 1 && inside.iter().all(|&n| n > 0) {
                    break;
                }
            }
        }
        for period in 1..=(rules.snap_period as usize).min(longest) {
            for begin in first..=longest - period {
                let (g, dg) = if begin > 0 {
                    let ((a, da), (b, db)) = (orbit[begin - 1], orbit[begin + period - 1]);
                    meets(a, da, b, db, p)
                } else {
                    (orbit[period].0 - orbit[0].0, orbit[period].1 - orbit[0].1)
                };
                let hit = g.norm().below(dg.norm() * trust);
                if hit == 0 {
                    continue;
                }
                for j in 0..group.len() {
                    // from its first step a cycle is read at the step itself, past it a step before
                    let last = if begin > 0 { inside[j] } else { inside[j].saturating_sub(1) };
                    if hit >> j & 1 == 0 || begin + period > last {
                        continue;
                    }
                    let slope = dg.get(j);
                    let at = group[j] - g.get(j).over(slope);
                    let off = (at - look.here).abs();
                    if off < height / 2.0 {
                        // how big its surroundings are, capped at the view, over how far off it is
                        let score = (1.0 / slope.abs()).min(height) / (off + height / 8.0);
                        let cycle = Cycle { start: begin as i32, period: period as i32 };
                        out.push(Guess { score, at, cycle, from: chunk * LANES + j });
                    }
                }
            }
        }
    }
    out
}

fn best(rules: &Rules, look: &Look, terms: &Terms, guesses: Vec<Guess>) -> Option<Mark> {
    let (mut best, mut top) = (None, 0.0);
    let mut seen = HashSet::new();
    let mut heap = BinaryHeap::from(guesses);
    let tenth = |x: f64| (x / look.height * 10.0).round_ties_even() as i64;
    while let Some(Guess { mut score, at, cycle, .. }) = heap.pop() {
        if !seen.insert((cycle.start, cycle.period, tenth(at.re), tenth(at.im))) {
            continue;
        }
        if seen.len() > rules.snap_tries as usize || score <= top {
            break;
        }
        let Some(got) = newton(rules, at, cycle, terms, false) else { continue };
        if (got.at - look.here).abs() > look.height / 2.0 {
            continue;
        }
        let bare = got.by.abs().powf(1.0 / cycle.period as f64) > 1.1 * terms.power as f64;
        if bare || got.steps_at(rules.deepest) > rules.snap_steps_max as f64 {
            score *= rules.snap_faint;
        }
        if score > top {
            (best, top) = (Some(got), score);
        }
    }
    best
}
