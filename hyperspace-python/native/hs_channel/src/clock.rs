//! The engine's time from a source's clock.
//!
//! A source asks the engine the time and notes when it asked and when the answer came. The
//! engine's clock is then known to within half the round trip, less what the engine took to
//! answer. The clocks also drift apart, so an old answer is worth less each second (`DRIFT`).
//! The answer known best now is the one used: one that met no queue, taken lately.
//!
//! A path slower one way than the other hides in the error and cannot be measured from here.

use std::collections::VecDeque;

use crate::Micros;

/// How far two machines' clocks may drift apart, in parts of a million: crystals are good to
/// about 50 each.
const DRIFT: u64 = 100;
const KEPT: usize = 16;

#[derive(Clone, Copy, Debug)]
struct Answer {
    /// The engine's clock less ours.
    offset: i64,
    /// How wrong that can have been when it came.
    error: u64,
    came: Micros,
}

impl Answer {
    fn error_at(&self, now: Micros) -> u64 {
        self.error + now.saturating_sub(self.came) * DRIFT / 1_000_000
    }
}

#[derive(Debug, Default)]
pub struct Clock {
    answers: VecDeque<Answer>,
    offset: i64,
}

impl Clock {
    /// Asked at `asked` and answered at `came` on our clock; it reached the engine at `reached`
    /// and left it at `left` on the engine's.
    pub fn answered(&mut self, asked: Micros, reached: Micros, left: Micros, came: Micros) {
        let away = came.saturating_sub(asked);
        let trip = away.saturating_sub(left.saturating_sub(reached));
        let offset = ((reached as i64 - asked as i64) + (left as i64 - came as i64)) / 2;
        let new = Answer { offset, error: trip / 2 + 1, came };
        // an answer that cannot be true beside this one is from before a clock jumped
        self.answers.retain(|a| a.offset.abs_diff(offset) <= a.error_at(came) + new.error);
        if self.answers.len() == KEPT {
            self.answers.pop_front();
        }
        self.answers.push_back(new);
        let best = self.answers.iter().min_by_key(|a| a.error_at(came));
        self.offset = best.map_or(0, |a| a.offset);
    }

    pub fn known(&self) -> bool {
        !self.answers.is_empty()
    }

    /// How far off `engine` can be at `now`, on a path as slow one way as the other.
    pub fn error(&self, now: Micros) -> Option<Micros> {
        self.answers.iter().map(|a| a.error_at(now)).min()
    }

    /// The engine's time when our clock said `ours`.
    pub fn engine(&self, ours: Micros) -> Micros {
        ours.saturating_add_signed(self.offset)
    }

    /// Our time when the engine's clock said `engines`.
    pub fn ours(&self, engines: Micros) -> Micros {
        engines.saturating_add_signed(-self.offset)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Ask at `asked` of an engine whose clock is `offset` ahead, `out` and `back` on the way.
    fn ask(c: &mut Clock, asked: Micros, offset: i64, out: Micros, back: Micros) {
        let reached = (asked + out).saturating_add_signed(offset);
        c.answered(asked, reached, reached + 40, asked + out + 40 + back);
    }

    #[test]
    fn a_queue_on_the_way_does_not_move_the_time() {
        let mut c = Clock::default();
        let offset = -7_000_000_000;
        let t0 = 9_000_000_000;
        for i in 0..200 {
            // most answers wait behind a picture one way or the other; a few go straight through
            let (out, back) = match i % 8 { 0 => (150, 150), 1..=4 => (9_000, 150), _ => (150, 6_000) };
            ask(&mut c, t0 + i * 250_000, offset, out, back);
            let at = t0 + i * 250_000;
            assert!(c.engine(at).abs_diff(at.saturating_add_signed(offset)) <= 300, "ask {i}");
        }
        assert_eq!(c.ours(c.engine(t0)), t0);
    }

    #[test]
    fn it_follows_a_clock_that_drifts_and_says_how_far_off_it_can_be() {
        let mut c = Clock::default();
        for i in 0..2_000u64 {
            let at = i * 250_000;
            let offset = 5_000_000 + (at * 80 / 1_000_000) as i64;
            ask(&mut c, at, offset, if i % 5 == 0 { 100 } else { 3_000 }, 100);
            let off = c.engine(at).abs_diff(at.saturating_add_signed(offset));
            assert!(off <= c.error(at + 3_200).unwrap(), "{off} at ask {i}");
            assert!(off < 1_600);
        }
    }

    #[test]
    fn a_clock_that_jumped_is_believed_at_once() {
        let mut c = Clock::default();
        for i in 0..10 {
            ask(&mut c, i * 250_000, 1_000, 100, 100);
        }
        ask(&mut c, 3_000_000, 90_000_000, 5_000, 5_000);      // a poor answer, and still the only true one
        assert!(c.engine(3_000_000).abs_diff(93_000_000) < 10);
    }
}
