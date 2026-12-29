//! Newton's method for the point whose orbit falls onto a cycle, several at once.

use crate::lanes::{C, V, Z};
use crate::Rules;

/// What moves the landmarks (`mandel.TERM_KEYS`).
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Terms {
    /// z₀, c and Slice, in `TERM_KEYS`' order
    pub at: [f64; 5],
    pub power: i32,
}

pub const SLICE: usize = 4;

/// A cycle and the way onto it: `start` steps, then a repeat every `period`.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Cycle {
    pub start: i32,
    pub period: i32,
}

impl Cycle {
    fn len(self) -> usize {
        (self.start + self.period) as usize
    }
}

/// A landmark (`mandel.Snap`): where it is, its cycle's multiplier, its cycle.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Mark {
    pub at: C,
    pub by: C,
    pub cycle: Cycle,
}

impl Mark {
    /// `mandel.Snap.steps_at`
    pub fn steps_at(&self, zoom: f64) -> f64 {
        let grows = zoom.max(1.0).ln() / self.by.abs().ln();
        (1.5 * (self.cycle.start as f64 + self.cycle.period as f64 * grows)).trunc() + 128.0
    }
}

/// The most turns one solve takes, and the step it may still end on then.
const TURNS: u32 = 32;
const LOOSE: f64 = 1e-14;
const TIGHT: f64 = 4e-16;
/// |z|² past this has run off.
const OFF: f64 = 1e6;
/// A cycle whose multiplier is not past this does not repel.
const REPELS: f64 = 1.001;

/// (g, g′) for two steps of an orbit whose next steps agree (`mandel._meets`).
#[inline(always)]
pub fn meets<const M: usize>(a: Z<M>, da: Z<M>, b: Z<M>, db: Z<M>, p: usize) -> (Z<M>, Z<M>) {
    if p == 2 {
        return (a + b, da + db);
    }
    let (mut g, mut dg) = (Z::all(0.0, 0.0), Z::all(0.0, 0.0));
    for j in 0..p {
        let i = p - 1 - j;
        g = g + a.pow(i) * b.pow(j);
        if i > 0 {
            dg = dg + (a.pow(i - 1) * b.pow(j) * da).scale(V::all(i as f64));
        }
        if j > 0 {
            dg = dg + (a.pow(i) * b.pow(j - 1) * db).scale(V::all(j as f64));
        }
    }
    (g, dg)
}

/// The two terms a point `q` of the plane is laid into (`mandel.terms`): c, then the start.
#[inline(always)]
pub fn laid<const M: usize>(q: Z<M>, at: &[V<M>; 5]) -> (Z<M>, Z<M>) {
    let z0 = Z { re: at[0], im: at[1] };
    let c = Z { re: at[2], im: at[3] };
    (q + (c - q).scale(at[SLICE]), z0 + (q - z0).scale(at[SLICE]))
}

/// One turn of the method: a step a lane, and the cycle's multiplier at the point stepped from.
/// The lanes share a cycle and have terms of their own.
pub struct Turn<const M: usize> {
    step: Z<M>,
    off: u32,
    by: Z<M>,
}

#[inline(always)]
fn turn_at<const M: usize>(q: Z<M>, at: &[V<M>; 5], p: usize, cycle: Cycle) -> Turn<M> {
    let (start, len) = (cycle.start as usize, cycle.len());
    let (c, z0) = laid(q, at);
    let (own, power) = (V::all(1.0) - at[SLICE], V::all(p as f64));
    let mut z = z0;
    let mut d = Z { re: at[SLICE], im: V::all(0.0) };
    let d0 = d;
    let (mut a, mut da, mut b, mut db) = (z, d, z, d);
    let mut by = Z::all(1.0, 0.0);
    let mut inside = u32::MAX;
    for n in 0..len {
        if n + 1 == start {
            (a, da) = (z, d);
        }
        if n + 1 == len {
            (b, db) = (z, d);
        }
        let w = z.pow(p - 1);
        let slope = w.scale(power);
        if n >= start {
            by = by * slope;
        }
        d = slope * d;
        d.re = d.re + own;
        z = w * z + c;
        inside &= z.norm().below(V::all(OFF));
    }
    let (g, dg) = if start > 0 { meets(a, da, b, db, p) } else { (z - z0, d - d0) };
    let lanes: [C; 8] = std::array::from_fn(|j| {
        if j < V::<M>::LANES { g.get(j).over(dg.get(j)) } else { C::default() }
    });
    Turn { step: Z { re: V::of(|j| lanes[j].re), im: V::of(|j| lanes[j].im) }, off: !inside, by }
}

/// `turn_at`, compiled apart for the powers most played.
#[inline(always)]
pub fn turn<const M: usize>(q: Z<M>, at: &[V<M>; 5], p: usize, cycle: Cycle) -> Turn<M> {
    match p {
        2 => turn_at(q, at, 2, cycle),
        3 => turn_at(q, at, 3, cycle),
        _ => turn_at(q, at, p, cycle),
    }
}

/// One lane's solve between turns.
#[derive(Clone, Copy, Default)]
pub struct Solve {
    pub q: C,
    turns: u32,
    first: f64,
}

pub enum Said {
    More,
    None,
    Found(C, C),
}

impl Solve {
    pub fn from(q: C) -> Self {
        Solve { q, turns: 0, first: 0.0 }
    }

    /// Take lane `lane` of a turn; `sure` as `mandel._newton`'s.
    pub fn take<const M: usize>(&mut self, t: &Turn<M>, lane: usize, sure: bool, rules: &Rules) -> Said {
        let step = t.step.get(lane);
        let far = step.abs();
        if t.off >> lane & 1 == 1 || !far.is_finite() {
            return Said::None;
        }
        self.q = self.q - step;
        self.turns += 1;
        if self.turns == 1 {
            self.first = far;
        } else if self.turns == 2 && sure && far > (rules.hold_shrink * self.first).max(LOOSE) {
            return Said::None;
        }
        let last = self.turns == TURNS;
        if far <= TIGHT * self.q.abs().max(1.0) || (last && far <= LOOSE) {
            let by = t.by.get(lane);
            return if by.abs() > REPELS { Said::Found(self.q, by) } else { Said::None };
        }
        if last { Said::None } else { Said::More }
    }
}

/// The landmark near `q` with cycle `cycle` (`mandel._newton`).
pub fn newton(rules: &Rules, q: C, cycle: Cycle, terms: &Terms, sure: bool) -> Option<Mark> {
    let at = terms.at.map(V::<1>::all);
    let mut one = Solve::from(q);
    loop {
        let t = turn(Z::<1>::all(one.q.re, one.q.im), &at, terms.power as usize, cycle);
        match one.take(&t, 0, sure, rules) {
            Said::More => {}
            Said::None => return None,
            Said::Found(at, by) => return Some(Mark { at, by, cycle }),
        }
    }
}
