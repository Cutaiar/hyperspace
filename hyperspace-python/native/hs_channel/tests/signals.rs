//! The signals connection against a link that loses messages, sends them twice, brings them late
//! and breaks, and against either end starting again, at every message of a run and in random
//! mixtures. No socket and no clock: time is a number here, so a run is the same each time.
//!
//! A source turns a knob and a wheel, presses and holds buttons and sends messages, noting at
//! each press and message where the knob and the wheel stood and what was held. What the engine
//! heard must then say the same: each press and message once, in order, with everything else
//! where it was. (A release says no number of its own, so a message follows it.)

use std::collections::{BTreeMap, BTreeSet};

use hs_channel::port::{Kind, Port, PortId};
use hs_channel::signals::{EngineEnd, Got, Heard, Refused, SourceEnd, GONE, IN_FLIGHT, MOST_KEPT, PING};
use hs_channel::Micros;

const MS: Micros = 1_000;
const TICK: Micros = 5 * MS;
/// The source's clock is this far ahead of the engine's.
const AHEAD: Micros = 77_000 * MS;
const WAY: Micros = 2 * MS;
const KNOB: PortId = 0;
const WHEEL: PortId = 1;
const FINE: PortId = 2;
const PAD: PortId = 3;
const SAY: PortId = 4;
const LIGHT: PortId = 5;
const REPLY: PortId = 6;

struct Random(u64);

impl Random {
    fn below(&mut self, n: u64) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ z >> 30).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ z >> 27).wrapping_mul(0x94d0_49bb_1331_11eb);
        (z ^ z >> 31) % n
    }
}

#[derive(Clone, Copy, Debug)]
enum Fault {
    Lose,
    /// It comes at once and again much later.
    Twice,
    /// The link breaks for so long, and what was on it is lost.
    Break(Micros),
    /// The same, and what was on it comes after all, once the link is back.
    BreakLate(Micros),
    EngineAgain,
    SourceAgain,
}

/// How things stood at a press or a message, and when it was made.
struct Note {
    knob: f32,
    wheel: i64,
    held: BTreeSet<PortId>,
    at: Micros,
}

struct Source {
    end: SourceEnd,
    notes: Vec<Note>,
    knob: f32,
    wheel: i64,
    held: BTreeSet<PortId>,
    got: Vec<Got>,
}

impl Source {
    fn new(run: u32) -> Source {
        let mut end = SourceEnd::new("desk", "", 1000 * run);
        for (name, kind) in [("knob", Kind::Value(1)), ("wheel", Kind::Total(1)), ("fine", Kind::Event),
                             ("pad", Kind::Event), ("say", Kind::Message)] {
            end.port(Port::new(name, kind));
        }
        end.port(Port::new("light", Kind::Value(1)).out());
        end.port(Port::new("reply", Kind::Message).out());
        Source { end, notes: vec![], knob: 0.0, wheel: 0, held: BTreeSet::new(), got: vec![] }
    }

    fn act(&mut self, r: &mut Random, now: Micros) {
        let at = now + AHEAD;
        match r.below(10) {
            0..=3 => {
                self.knob = r.below(1000) as f32;
                self.end.set(KNOB, &[self.knob], at).unwrap();
            }
            4..=6 => {
                let by = r.below(7) as i64 - 3;
                self.wheel += by;
                self.end.add(WHEEL, &[by as i32], at).unwrap();
            }
            n => {
                let port = [FINE, PAD, SAY][n as usize - 7];
                let press = port != SAY && self.held.insert(port);
                if port != SAY && !press {
                    self.held.remove(&port);
                    self.end.up(port, at).unwrap();
                }
                let id = self.notes.len();
                self.notes.push(Note { knob: self.knob, wheel: self.wheel, held: self.held.clone(), at: now });
                if press {
                    self.end.down(port, id as f32, at).unwrap();
                } else {
                    self.end.say(SAY, (id as u32).to_le_bytes().to_vec(), at).unwrap();
                }
            }
        }
    }
}

fn number(message: &[u8]) -> u32 {
    u32::from_le_bytes(message.try_into().unwrap())
}

struct Run {
    now: Micros,
    engines: usize,
    sources: Vec<Source>,
    /// (which engine, which source) → its end and what it heard.
    ends: BTreeMap<(usize, usize), (EngineEnd, Vec<Got>)>,
    /// When it comes, whether to the engine, whose, the bytes.
    link: Vec<(Micros, bool, usize, Vec<u8>)>,
    down_until: Micros,
    /// How much longer than the way back a message of this run may have been on its way: the
    /// clocks are then known to half of it.
    late: Micros,
    faults: BTreeMap<usize, Fault>,
    sent: usize,
    replies: u32,
    light: f32,
}

impl Run {
    fn new(faults: BTreeMap<usize, Fault>) -> Run {
        let ends = BTreeMap::from([((0, 0), (EngineEnd::default(), vec![]))]);
        Run { now: 0, engines: 1, sources: vec![Source::new(1)], ends, link: vec![], down_until: 0,
              late: 0, faults, sent: 0, replies: 0, light: 0.0 }
    }

    fn send(&mut self, up: bool, whose: usize, bytes: Vec<u8>) {
        let fault = self.faults.get(&self.sent).copied();
        self.sent += 1;
        self.link.push((self.now + WAY, up, whose, bytes.clone()));
        match fault {
            None => {}
            Some(Fault::Lose) => {
                self.link.pop();
            }
            Some(Fault::Twice) => self.link.push((self.now + 1_300 * MS, up, whose, bytes)),
            Some(Fault::Break(long)) => {
                self.link.clear();
                self.down_until = self.now + long;
            }
            Some(Fault::BreakLate(long)) => {
                self.late += long + 40 * MS;
                self.link.iter_mut().for_each(|m| m.0 += long + 40 * MS);
                self.down_until = self.now + long;
            }
            Some(Fault::EngineAgain) => {
                self.link.clear();
                let whose = self.sources.len() - 1;
                self.ends.insert((self.engines, whose), (EngineEnd::default(), vec![]));
                self.engines += 1;
            }
            Some(Fault::SourceAgain) => {
                self.link.clear();
                let run = self.sources.len();
                self.sources.push(Source::new(run as u32 + 1));
                self.ends.insert((self.engines - 1, run), (EngineEnd::default(), vec![]));
            }
        }
    }

    fn step(&mut self, act: Option<&mut Random>) {
        self.now += TICK;
        let now = self.now;
        if let Some(r) = act {
            self.sources.last_mut().unwrap().act(r, now);
            if r.below(4) == 0 {
                let whose = self.sources.len() - 1;
                let (end, _) = self.ends.get_mut(&(self.engines - 1, whose)).unwrap();
                let light = r.below(100) as f32;
                let id = ((self.engines as u32) << 16 | self.replies).to_le_bytes().to_vec();
                if end.set(LIGHT, &[light], now).is_ok() {     // (refused before the ports are declared)
                    self.light = light;
                    end.say(REPLY, id, now).unwrap();
                    self.replies += 1;
                }
            }
        }
        {
            let (come, later): (Vec<_>, Vec<_>) = std::mem::take(&mut self.link).into_iter().partition(|m| m.0 <= now);
            self.link = later;
            for (_, up, whose, bytes) in come {
                if up {
                    let Some((end, got)) = self.ends.get_mut(&(self.engines - 1, whose)) else { continue };
                    end.hear(&bytes, now, got);
                } else if whose == self.sources.len() - 1 {
                    let s = &mut self.sources[whose];
                    s.end.hear(&bytes, now + AHEAD, &mut s.got);
                }
            }
        }
        for ((engine, _), (end, got)) in &mut self.ends {
            if *engine == self.engines - 1 {
                end.watch(now, got);
            }
        }
        if now >= self.down_until {
            let whose = self.sources.len() - 1;
            while let Some(m) = self.sources[whose].end.next(now + AHEAD) {
                self.send(true, whose, m);
                if self.sources.len() - 1 != whose || self.now < self.down_until {
                    return;
                }
            }
            for whose in 0..self.sources.len() {
                while let Some(m) = self.ends.get_mut(&(self.engines - 1, whose)).and_then(|e| e.0.next(now)) {
                    self.send(false, whose, m);
                    if self.now < self.down_until {
                        return;
                    }
                }
            }
        }
    }

    /// Every rule, for each engine and each source there was.
    fn check(&self, why: &str) {
        for (&(engine, source), (end, got)) in &self.ends {
            let (last, s) = (source == self.sources.len() - 1 && engine == self.engines - 1, &self.sources[source]);
            let who = format!("engine {engine}, source {source}, {why}");
            assert_eq!((end.unread, s.end.unread), (0, 0), "unread: {who}");
            let (mut knob, mut wheel, mut held) = (0.0, 0i64, BTreeSet::new());
            let mut next: Option<usize> = None;              // the note after the last heard
            for g in got {
                let id = match &g.heard {
                    Heard::Value { value, .. } => { knob = value[0]; continue }
                    Heard::Moved(by) => { wheel += by[0] as i64; continue }
                    Heard::Held(_) => { assert!(held.insert(g.port), "held twice: {who}"); continue }
                    Heard::Up => { assert!(held.remove(&g.port), "up, and was not down: {who}"); continue }
                    Heard::Down(id) => { held.insert(g.port); *id as usize }
                    Heard::Message(b) => number(b) as usize,
                };
                let note = &s.notes[id];
                match next {
                    Some(n) => {
                        assert_eq!(id, n, "each once, in order: {who}");
                        assert_eq!(wheel, note.wheel - s.notes[n - 1].wheel, "the wheel at {id}: {who}");
                    }
                    None => assert!(engine > 0 || id == 0 && wheel == note.wheel, "begins at {id}: {who}"),
                }
                assert_eq!((knob, &held), (note.knob, &note.held), "at {id}: {who}");
                assert!(g.at.abs_diff(note.at) <= MS + self.late / 2, "{id} was made at {}, not {}: {who}", note.at, g.at);
                (next, wheel) = (Some(id + 1), 0);
            }
            if last {
                assert!(s.end.open() && end.open(), "apart: {who}");
                assert_eq!(next.unwrap_or(s.notes.len()), s.notes.len(), "all of them: {who}");
                if let (Some(n), Some(last)) = (next, s.notes.last()) {
                    assert_eq!((n, wheel), (s.notes.len(), s.wheel - last.wheel), "the wheel at rest: {who}");
                }
                assert_eq!(knob, s.knob, "the knob at rest: {who}");
                assert_eq!(held, s.held, "what is held: {who}");
            } else if engine == self.engines - 1 {
                assert!(held.is_empty(), "a source that is gone holds {held:?}: {who}");
            }
        }
        // each note of the last source reached one engine or another
        let (s, whose) = (self.sources.last().unwrap(), self.sources.len() - 1);
        let mut reached = BTreeSet::new();
        for ((_, source), (_, got)) in &self.ends {
            reached.extend(got.iter().filter(|_| *source == whose).filter_map(|g| match &g.heard {
                Heard::Down(id) => Some(*id as usize),
                Heard::Message(b) => Some(number(b) as usize),
                _ => None,
            }));
        }
        assert!(reached.into_iter().eq(0..s.notes.len()), "some reached no engine: {why}");
        // what came back: each engine's replies in order, all of the last one's
        let replies: Vec<u32> = s.got.iter().filter_map(|g| match &g.heard {
            Heard::Message(b) => Some(number(b)),
            _ => None,
        }).collect();
        for w in replies.windows(2) {
            assert!(w[1] == w[0] + 1 || w[1] >> 16 > w[0] >> 16, "replies {w:?}: {why}");
        }
        let light = s.got.iter().rev().find_map(|g| match &g.heard {
            Heard::Value { value, .. } => Some(value[0]),
            _ => None,
        });
        if self.engines == 1 && self.sources.len() == 1 {
            assert_eq!(replies.len() as u32, self.replies, "all replies: {why}");
            assert_eq!(light.unwrap_or(0.0), self.light, "the light: {why}");
        }
    }
}

/// A run of `acts` acts, then quiet. How many messages were sent while it acted.
fn run(seed: u64, acts: usize, faults: BTreeMap<usize, Fault>) -> usize {
    let why = format!("seed {seed}, {faults:?}");
    let (mut run, mut r) = (Run::new(faults), Random(seed));
    for _ in 0..acts {
        run.step(Some(&mut r));
    }
    let sent = run.sent;
    // quiet until each thing has gone wrong and the link has been whole for a while
    let mut whole = run.now;
    while run.now < whole + 3_000 * MS {
        run.step(None);
        if !run.link.iter().all(|m| m.0 <= run.now + WAY) || run.faults.keys().any(|&at| at >= run.sent) {
            whole = run.now;
        }
        whole = whole.max(run.down_until);
    }
    run.check(&why);
    sent
}

const FAULTS: [Fault; 8] = [
    Fault::Lose, Fault::Twice, Fault::Break(30 * MS), Fault::Break(2_000 * MS), Fault::BreakLate(30 * MS),
    Fault::BreakLate(1_500 * MS), Fault::EngineAgain, Fault::SourceAgain,
];

#[test]
fn a_run_with_nothing_wrong() {
    for seed in 0..50 {
        run(seed, 200, BTreeMap::new());
    }
}

#[test]
fn one_thing_wrong_at_every_message() {
    for seed in 0..3 {
        let sent = run(seed, 90, BTreeMap::new());
        assert!(sent > 90);
        for at in 0..sent + 20 {
            for fault in FAULTS {
                run(seed, 90, BTreeMap::from([(at, fault)]));
            }
        }
    }
}

#[test]
fn many_things_wrong_at_random() {
    for seed in 0..20_000 {
        let mut r = Random(!seed);
        let many = 1 + r.below(12);
        let faults = (0..many).map(|_| (r.below(260) as usize, FAULTS[r.below(8) as usize])).collect();
        run(seed, 150, faults);
    }
}

// ---- what each promise looks like by itself ----

/// The two ends and a link that takes no time.
struct Pair {
    now: Micros,
    source: SourceEnd,
    engine: EngineEnd,
    up: bool,
    heard: Vec<Got>,
    back: Vec<Got>,
    bytes: usize,
}

impl Pair {
    fn new() -> Pair {
        let source = Source::new(1).end;
        let mut p = Pair { now: 0, source, engine: EngineEnd::default(), up: true, heard: vec![], back: vec![], bytes: 0 };
        p.wait(MS);
        assert!(p.source.open() && p.engine.open());
        p.heard.clear();
        p
    }

    fn wait(&mut self, long: Micros) {
        let until = self.now + long;
        while self.now < until {
            self.now += MS;
            while self.up {
                let up = self.source.next(self.now);
                up.iter().for_each(|m| self.engine.hear(m, self.now, &mut self.heard));
                let down = self.engine.next(self.now);
                down.iter().for_each(|m| self.source.hear(m, self.now, &mut self.back));
                self.bytes += up.iter().chain(&down).map(Vec::len).sum::<usize>();
                if up.is_none() && down.is_none() {
                    break;
                }
            }
            self.engine.watch(self.now, &mut self.heard);
        }
    }

    fn take(&mut self) -> Vec<Heard> {
        self.heard.drain(..).map(|g| g.heard).collect()
    }
}

fn value(value: f32, standing: bool) -> Heard {
    Heard::Value { value: [value].into(), standing }
}

#[test]
fn a_button_held_is_let_go_when_the_source_is_gone_and_a_press_made_meanwhile_still_lands() {
    let mut p = Pair::new();
    p.source.down(FINE, 0.5, p.now).unwrap();
    p.wait(MS);
    assert_eq!(p.take(), [Heard::Down(0.5)]);
    p.up = false;
    p.wait(GONE + 2 * MS);
    assert_eq!(p.take(), [Heard::Up]);

    let made = p.now;
    p.source.down(PAD, 1.0, made).unwrap();
    p.source.up(PAD, made + MS).unwrap();
    p.wait(3_600_000 * MS);                              // an hour
    p.source.set(KNOB, &[0.7], p.now).unwrap();
    p.up = true;
    p.wait(PING);
    let times: Vec<Micros> = p.heard.iter().map(|g| g.at).collect();
    assert_eq!(p.take(), [Heard::Held(0.5), Heard::Down(1.0), Heard::Up, value(0.7, false)]);
    assert_eq!(times[1..3], [made, made + MS]);
}

#[test]
fn a_source_that_says_it_closes_is_let_go_of_at_once_and_one_not_answered_says_nothing() {
    let mut p = Pair::new();
    p.source.down(FINE, 0.5, p.now).unwrap();
    p.wait(MS);
    assert_eq!(p.take(), [Heard::Down(0.5)]);
    let bye = p.source.bye(p.now).unwrap();
    p.engine.hear(&bye, p.now, &mut p.heard);
    assert!(!p.engine.open() && p.engine.due().is_none());
    assert_eq!(p.take(), [Heard::Up]);
    p.engine.hear(&bye, p.now, &mut p.heard);
    assert_eq!(p.take(), []);
    assert_eq!(p.source.bye(p.now), None);
}

#[test]
fn an_engine_that_starts_again_is_told_where_things_stand_and_hears_no_press() {
    let mut p = Pair::new();
    p.source.set(KNOB, &[0.3], p.now).unwrap();
    p.source.add(WHEEL, &[40], p.now).unwrap();
    p.source.down(FINE, 1.0, p.now).unwrap();
    p.wait(2 * PING);
    assert_eq!(p.take(), [value(0.3, false), Heard::Moved([40].into()), Heard::Down(1.0)]);

    p.engine = EngineEnd::default();
    p.wait(2 * PING);
    assert_eq!(p.take(), [value(0.3, true), Heard::Held(1.0)]);
    p.source.add(WHEEL, &[2], p.now).unwrap();
    p.wait(MS);
    assert_eq!(p.take(), [Heard::Moved([2].into())]);
}

#[test]
fn after_a_stall_the_knob_is_where_it_is_and_not_where_it_has_been() {
    let mut p = Pair::new();
    // the link takes what it is given and brings nothing: only so much is ever on it
    let mut on_the_link = 0;
    for i in 0..10_000u32 {
        p.source.set(KNOB, &[i as f32], p.now + i as Micros).unwrap();
        on_the_link += p.source.next(p.now).is_some() as usize;
    }
    assert!((1..=IN_FLIGHT).contains(&on_the_link), "{on_the_link}");
    p.wait(PING * 2);
    assert_eq!(p.take(), [value(9_999.0, false)]);
}

#[test]
fn a_press_lost_with_nothing_after_it_is_missed_by_the_next_ping() {
    let mut p = Pair::new();
    p.source.down(PAD, 1.0, p.now).unwrap();
    assert!(p.source.next(p.now).is_some());             // …and it never comes
    p.wait(PING + 200 * MS);
    assert_eq!(p.take(), [Heard::Down(1.0)]);
}

#[test]
fn an_epoch_that_is_over_brings_nothing_when_all_of_it_comes_again() {
    let mut p = Pair::new();
    let mut old = vec![];
    for run in 0..2 {
        // an epoch from its hello on, seen on the way
        p.up = false;
        p.wait(2 * GONE);
        p.take();
        p.source.down(PAD, 1.0 + run as f32, p.now).unwrap();
        p.source.up(PAD, p.now).unwrap();
        for _ in 0..200 {
            p.now += MS;
            while let Some(m) = p.source.next(p.now) {
                p.engine.hear(&m, p.now, &mut p.heard);
                if run == 0 {
                    old.push(m);
                }
            }
            while let Some(m) = p.engine.next(p.now) {
                p.source.hear(&m, p.now, &mut p.back);
            }
        }
        assert_eq!(p.take(), [Heard::Down(1.0 + run as f32), Heard::Up]);
    }
    for m in &old {
        p.engine.hear(m, p.now, &mut p.heard);
    }
    p.up = true;
    p.source.down(PAD, 3.0, p.now).unwrap();
    p.wait(2 * GONE);
    assert_eq!(p.take(), [Heard::Down(3.0)]);
}

#[test]
fn a_press_every_millisecond_waits_for_no_acknowledgement() {
    let mut p = Pair::new();
    for i in 0..1_000 {
        let made = p.now;
        p.source.say(SAY, vec![], made).unwrap();
        p.wait(MS);
        assert_eq!(p.take(), [Heard::Message(vec![])], "message {i}");
    }
}

#[test]
fn what_cannot_be_kept_is_refused_and_said_so() {
    let mut p = Pair::new();
    p.up = false;
    let big = vec![0u8; 1 << 20];
    for _ in 0..MOST_KEPT >> 20 {
        p.source.say(SAY, big.clone(), p.now).unwrap();
    }
    assert_eq!(p.source.say(SAY, big, p.now), Err(Refused::Full));
    assert_eq!(p.source.down(PAD, 1.0, p.now), Err(Refused::Full));
    p.source.set(KNOB, &[0.5], p.now).unwrap();          // a value takes no more room
    p.up = true;
    p.wait(2 * GONE);
    assert_eq!(p.take().len(), (MOST_KEPT >> 20) + 1);
    p.source.down(PAD, 1.0, p.now).unwrap();
}

#[test]
fn a_port_carries_only_what_it_was_declared_for() {
    let mut p = Pair::new();
    assert_eq!(p.source.set(PAD, &[1.0], 0), Err(Refused::Port));
    assert_eq!(p.source.set(KNOB, &[1.0, 2.0], 0), Err(Refused::Port));
    assert_eq!(p.source.set(LIGHT, &[1.0], 0), Err(Refused::Port));
    assert_eq!(p.source.set(99, &[1.0], 0), Err(Refused::Port));
    assert_eq!(p.engine.set(KNOB, &[1.0], 0), Err(Refused::Port));
    let late = p.source.port(Port::new("knob/2", Kind::Value(2)));
    p.source.set(late, &[1.0, 2.0], p.now).unwrap();
    p.wait(MS);
    assert_eq!(p.engine.ports()[late as usize].name, "knob/2");
    assert_eq!(p.take(), [Heard::Value { value: [1.0, 2.0].into(), standing: false }]);
    p.engine.set(LIGHT, &[0.5], p.now).unwrap();
    p.wait(MS);
    assert_eq!(p.back.pop().unwrap().heard, value(0.5, false));
}

#[test]
fn a_source_at_rest_costs_little() {
    let mut p = Pair::new();
    (p.bytes, p.now) = (0, 0);
    p.wait(10_000 * MS);
    assert!(p.bytes < 10 * 300, "{} bytes in 10 s", p.bytes);
}
