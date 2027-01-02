//! Ports, and what waits to go on them. Knows nothing of the wire.
//!
//! | Kind | While it waits | For |
//! |---|---|---|
//! | `Value` | a newer value takes the older's place | knobs, sticks, joints |
//! | `Total` | what was added since adds up | encoders, a wheel, a mouse |
//! | `Event`, `Message` | kept, in order | buttons, notes, commands |
//! | `Frame` | an unsent frame gives way to a newer one (`segment`) | pictures, depth |
//! | `Audio` | in order; a block past its time is dropped (`Deadline`) | sound |

use std::collections::{BTreeMap, HashMap, VecDeque};

use crate::Micros;

/// What travels on a port. How it gives way follows from it, so no port can be declared with a
/// rule its data can't bear.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Kind {
    /// So many numbers, set together.
    Value(u16),
    /// So many running totals of whole steps, moved together.
    Total(u16),
    /// A button: down, up.
    Event,
    /// Bytes the channel does not read.
    Message,
    Frame { element: Element, shape: [u32; 3] },
    Audio { rate: u32, channels: u16 },
}

impl Kind {
    /// The bytes of one picture, where there is such a thing.
    pub fn bytes(&self) -> Option<usize> {
        let Kind::Frame { element, shape } = self else { return None };
        let each = match element { Element::U8 => 1, Element::U16 => 2, Element::F32 => 4 };
        shape.iter().try_fold(each, |n: usize, &d| n.checked_mul(d as usize)).filter(|&n| n > 0)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Element {
    U8,
    U16,
    F32,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Port {
    pub name: String,
    pub kind: Kind,
    /// From the engine to the source: a light, a reply.
    pub out: bool,
}

impl Port {
    pub fn new(name: &str, kind: Kind) -> Port {
        Port { name: name.into(), kind, out: false }
    }

    /// What it carries among the signals, and whether from the engine. Of pictures and sound that
    /// is how often the engine wants one: times a second, 0 for not at all.
    pub fn signal(&self) -> (Kind, bool) {
        match self.kind {
            Kind::Frame { .. } | Kind::Audio { .. } => (Kind::Value(1), true),
            ref kind => (kind.clone(), self.out),
        }
    }

    pub fn out(mut self) -> Port {
        self.out = true;
        self
    }
}

/// A port's number: where it stands in the order its source declared them.
pub type PortId = u16;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Press {
    /// Pressed, how hard (0 or more).
    Down(f32),
    Up,
    /// It is down, and was not pressed now: what an end that has just met the source is told.
    Held(f32),
}

#[derive(Clone, Debug, PartialEq)]
pub enum What {
    Value(Box<[f32]>),
    /// The running totals, which wrap: only the difference between two means anything.
    Total(Box<[i32]>),
    Event(Press),
    Message(Vec<u8>),
}

impl What {
    /// The bytes it holds, about: what a full outbox is measured by.
    fn size(&self) -> usize {
        match self {
            What::Value(v) => 4 * v.len(),
            What::Total(v) => 4 * v.len(),
            What::Event(_) => 4,
            What::Message(b) => b.len(),
        }
    }

    /// Kept in order and never given up, so nothing merges across it.
    fn kept(&self) -> bool {
        matches!(self, What::Event(_) | What::Message(_))
    }
}

/// Something that happened on a port, and when.
#[derive(Clone, Debug, PartialEq)]
pub struct Change {
    pub port: PortId,
    pub at: Micros,
    pub what: What,
}

/// Changes waiting to go. Between two kept ones a port has at most one value or total, its
/// newest; none merges across a kept one, so a knob turned while a button is held stays
/// between the press and the release.
#[derive(Default)]
pub struct Waiting {
    changes: VecDeque<Change>,
    /// Where each port's value or total stands since the last kept change.
    since: HashMap<PortId, usize>,
    kept_bytes: usize,
}

impl Waiting {
    pub fn push(&mut self, change: Change) {
        if change.what.kept() {
            self.since.clear();
            self.kept_bytes += change.what.size();
        } else if let Some(&i) = self.since.get(&change.port) {
            self.changes[i] = change;
            return;
        } else {
            self.since.insert(change.port, self.changes.len());
        }
        self.changes.push_back(change);
    }

    pub fn iter(&self) -> impl Iterator<Item = &Change> {
        self.changes.iter()
    }

    pub fn is_empty(&self) -> bool {
        self.changes.is_empty()
    }

    pub fn len(&self) -> usize {
        self.changes.len()
    }

    /// The bytes of the kept changes, which nothing can take the place of.
    pub fn kept_bytes(&self) -> usize {
        self.kept_bytes
    }

    /// The first `n` out, in order.
    pub fn take(&mut self, n: usize) -> Vec<Change> {
        let out: Vec<Change> = self.changes.drain(..n).collect();
        self.kept_bytes -= kept_bytes(&out);
        self.since.retain(|_, i| {
            let stays = *i >= n;
            *i = i.wrapping_sub(n);
            stays
        });
        out
    }
}

pub fn kept_bytes(changes: &[Change]) -> usize {
    changes.iter().filter(|c| c.what.kept()).map(|c| c.what.size()).sum()
}

/// Where everything on the ports stands: each value, each total, each button held.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Standing {
    pub values: BTreeMap<PortId, Box<[f32]>>,
    pub totals: BTreeMap<PortId, Box<[i32]>>,
    pub held: BTreeMap<PortId, f32>,
}

impl Standing {
    pub fn take(&mut self, change: &Change) {
        match &change.what {
            What::Value(v) => {
                self.values.insert(change.port, v.clone());
            }
            What::Total(t) => {
                self.totals.insert(change.port, t.clone());
            }
            What::Event(Press::Down(v) | Press::Held(v)) => {
                self.held.insert(change.port, *v);
            }
            What::Event(Press::Up) => {
                self.held.remove(&change.port);
            }
            What::Message(_) => {}
        }
    }

    /// It as changes, a button that is down as `Held`.
    pub fn changes(&self, at: Micros) -> Vec<Change> {
        let one = |port: &PortId, what| Change { port: *port, at, what };
        let values = self.values.iter().map(|(p, v)| one(p, What::Value(v.clone())));
        let totals = self.totals.iter().map(|(p, t)| one(p, What::Total(t.clone())));
        let held = self.held.iter().map(|(p, v)| one(p, What::Event(Press::Held(*v))));
        values.chain(totals).chain(held).collect()
    }
}

/// Blocks waiting in order, each worth sending only until `late` after it was made.
#[derive(Debug)]
pub struct Deadline<T> {
    waiting: VecDeque<(Micros, T)>,
    late: Micros,
    pub given_up: u64,
}

impl<T> Deadline<T> {
    pub fn new(late: Micros) -> Self {
        Deadline { waiting: VecDeque::new(), late, given_up: 0 }
    }

    pub fn put(&mut self, at: Micros, block: T) {
        self.waiting.push_back((at, block));
    }

    pub fn is_empty(&self) -> bool {
        self.waiting.is_empty()
    }

    /// The oldest block still in time.
    pub fn take(&mut self, now: Micros) -> Option<(Micros, T)> {
        while let Some((at, block)) = self.waiting.pop_front() {
            if now.saturating_sub(at) <= self.late {
                return Some((at, block));
            }
            self.given_up += 1;
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn value(port: PortId, at: Micros, v: f32) -> Change {
        Change { port, at, what: What::Value([v].into()) }
    }

    fn event(port: PortId, at: Micros, press: Press) -> Change {
        Change { port, at, what: What::Event(press) }
    }

    #[test]
    fn a_newer_value_takes_the_olders_place_but_never_across_an_event() {
        let mut w = Waiting::default();
        for c in [value(0, 1, 0.1), value(1, 2, 0.5), value(0, 3, 0.2), event(9, 4, Press::Down(1.0)),
                  value(0, 5, 0.3), value(0, 6, 0.4), event(9, 7, Press::Up), value(0, 8, 0.5)] {
            w.push(c);
        }
        let got: Vec<Change> = w.take(w.len());
        assert_eq!(got, [value(0, 3, 0.2), value(1, 2, 0.5), event(9, 4, Press::Down(1.0)),
                         value(0, 6, 0.4), event(9, 7, Press::Up), value(0, 8, 0.5)]);
    }

    #[test]
    fn what_is_left_after_some_went_still_merges_where_it_stands() {
        let mut w = Waiting::default();
        for c in [value(0, 1, 0.1), value(1, 2, 0.5), value(2, 3, 0.7)] {
            w.push(c);
        }
        assert_eq!(w.take(1), [value(0, 1, 0.1)]);
        w.push(value(2, 4, 0.8));        // still waiting: replaced
        w.push(value(0, 5, 0.2));        // gone already: a change of its own
        assert_eq!(w.take(3), [value(1, 2, 0.5), value(2, 4, 0.8), value(0, 5, 0.2)]);
        assert!(w.is_empty());
    }

    #[test]
    fn a_knob_turned_all_day_with_nobody_listening_takes_one_place() {
        let mut w = Waiting::default();
        w.push(event(1, 0, Press::Down(1.0)));
        for i in 0..100_000 {
            w.push(value(0, i, i as f32));
        }
        assert_eq!((w.len(), w.kept_bytes()), (2, 4));
        w.take(2);
        assert_eq!(w.kept_bytes(), 0);
    }

    #[test]
    fn where_things_stand_says_a_button_is_held_not_pressed() {
        let mut s = Standing::default();
        for c in [value(0, 1, 0.3), event(1, 2, Press::Down(0.8)), event(2, 3, Press::Down(1.0)),
                  event(2, 4, Press::Up), Change { port: 3, at: 5, what: What::Total([7].into()) }] {
            s.take(&c);
        }
        assert_eq!(s.changes(9), [value(0, 9, 0.3),
                                  Change { port: 3, at: 9, what: What::Total([7].into()) },
                                  event(1, 9, Press::Held(0.8))]);
    }

    #[test]
    fn a_late_block_is_dropped() {
        let mut a = Deadline::new(10);
        for at in [0, 5, 20] {
            a.put(at, at);
        }
        assert_eq!((a.take(15), a.take(15), a.take(15)), (Some((5, 5)), Some((20, 20)), None));
        assert_eq!(a.given_up, 1);
    }
}
