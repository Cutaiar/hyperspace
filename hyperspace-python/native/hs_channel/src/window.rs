//! How many pieces of pictures may be on their way from one machine at a time.
//!
//! What is on its way beyond what the link holds by itself waits in a queue, and a knob waits
//! behind it. So the window follows the round trip: a piece that took no longer than the quickest
//! met no queue. From the two, how many pieces were queued is known, and the window is kept where
//! that is one or two. That is `LEAST` on a cable, and as many more as a longer round trip holds.
//!
//! The quickest round trip has to be met again now and then, since a path changes: with nothing
//! that quick for `STALE`, one round is asked for at `LEAST`, which leaves no queue of its own.

use crate::Micros;

pub const LEAST: usize = 2;
pub const MOST: usize = 64;
const STALE: Micros = 10_000_000;

#[derive(Clone, Debug)]
pub struct Window {
    size: usize,
    /// The quickest round trip lately, and when it was met.
    quickest: Micros,
    met: Micros,
    /// The quickest of this round, whose end is once `size` pieces have come, and of those in it
    /// that had the rest of the window ahead of them; and whether that ever held anything back.
    round: Micros,
    behind: Micros,
    came: usize,
    held: bool,
    /// The size to go back to after a round at `LEAST`.
    after: Option<usize>,
}

impl Default for Window {
    fn default() -> Window {
        Window { size: LEAST, quickest: Micros::MAX, met: 0, round: Micros::MAX, behind: Micros::MAX, came: 0, held: false, after: None }
    }
}

impl Window {
    pub fn size(&self) -> usize {
        self.size
    }

    /// The quickest round trip a piece has made lately.
    pub fn trip(&self) -> Option<Micros> {
        (self.quickest != Micros::MAX).then_some(self.quickest)
    }

    /// There was more to ask for than it let.
    pub fn held_back(&mut self) {
        self.held = true;
    }

    /// A piece came, `trip` after it was asked for as the last the window let (`full`) or not.
    pub fn came(&mut self, trip: Micros, full: bool, now: Micros) {
        self.round = self.round.min(trip.max(1));
        if full {
            self.behind = self.behind.min(trip.max(1));
        }
        self.came += 1;
        if self.came < self.size {
            return;
        }
        let (round, behind, held) = (self.round, self.behind, self.held);
        (self.round, self.behind, self.came, self.held) = (Micros::MAX, Micros::MAX, 0, false);
        if let Some(size) = self.after.take() {
            (self.quickest, self.met, self.size) = (round, now, size);
            return;
        }
        if round <= self.quickest {
            (self.quickest, self.met) = (round, now);
        } else if now.saturating_sub(self.met) > STALE {
            (self.after, self.size) = (Some(self.size), LEAST);
            return;
        }
        if behind == Micros::MAX {
            return;
        }
        let queued = self.size as f64 * (1.0 - self.quickest as f64 / behind as f64);
        if queued < 1.0 && held {
            self.size = MOST.min(self.size + 1);
        } else if queued > 2.0 {
            self.size = LEAST.max(self.size - 1);
        }
    }

    /// A piece never came: nothing is known of the link any more.
    pub fn lost(&mut self) {
        *self = Window::default();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    /// A link that takes `each` to carry a piece and `away` there and back, always asked for more,
    /// for so long: the pieces that came, and the most that were ever queued once it had settled.
    fn link(w: &mut Window, each: Micros, away: Micros, from: Micros, long: Micros) -> (u64, usize) {
        let (mut now, mut free, mut pieces, mut queued) = (from, from, 0, 0);
        let mut going: VecDeque<(Micros, Micros, bool)> = VecDeque::new();
        while now < from + long {
            while going.len() < w.size() {
                free = free.max(now + away / 2) + each;
                going.push_back((now, free + away / 2, going.len() + 1 >= w.size()));
                if now > from + long / 2 {
                    queued = queued.max(((free - now - away / 2) / each) as usize);
                }
            }
            w.held_back();
            let (asked, came, full) = going.pop_front().unwrap();
            now = came;
            pieces += 1;
            w.came(came - asked, full, now);
        }
        (pieces, queued)
    }

    #[test]
    fn a_cable_keeps_it_small_and_a_long_way_fills_the_link_without_a_queue() {
        // 32 KB at 1 Gbit/s, with no way to speak of, and with 3 and 20 ms there and back
        for (away, at_least, at_most) in [(0, 2, 3), (100, 2, 4), (3_000, 11, 15), (10_000, 35, 45)] {
            let mut w = Window::default();
            let (pieces, queued) = link(&mut w, 262, away, 1, 8_000_000);
            assert!((at_least..=at_most).contains(&w.size()), "{away} µs: {}", w.size());
            assert!(pieces * 262 > 7_000_000 && queued <= 4, "{away} µs: {pieces} pieces, {queued} queued");
        }
    }

    #[test]
    fn a_path_that_changes_is_found_out() {
        let mut w = Window::default();
        link(&mut w, 262, 6_000, 1, 3_000_000);
        let wide = w.size();
        assert!(wide > 20);
        link(&mut w, 262, 200, 3_000_001, 3_000_000);
        assert!(w.size() <= 5, "{}", w.size());
        // longer again: what was quickest is too quick to be met, until a round finds the new one
        link(&mut w, 262, 6_000, 6_000_001, 30_000_000);
        assert!(w.size().abs_diff(wide) <= 4, "{} and {wide}", w.size());
        w.lost();
        assert!(w.size() == LEAST && w.trip().is_none());
    }

    #[test]
    fn one_that_is_never_full_does_not_grow() {
        let mut w = Window::default();
        for n in 1..1000 {
            w.came(3_000, n % 2 == 0, n * 33_000);
        }
        assert!(w.size() == LEAST && w.trip() == Some(3_000));
    }
}
