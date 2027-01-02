//! The two ends of the connection values, events and messages travel on, as state machines:
//! bytes and the time go in, bytes come out. Whatever the link does to the bytes (loses them,
//! sends them twice, brings some late, breaks off) each event and message lands once and in
//! order, and each total comes out exact.
//!
//! **Epochs.** An epoch is a stretch in which nothing was lost, and only a source starts one. It
//! says hello with the epoch's number; the engine answers how far it took what the source sent
//! before; and only then does anything else travel, numbered from 1. The source counts what the
//! engine took as landed (`Standing`), and what it did not take goes again: in order, with the
//! values between events merged anew. The engine does the same for what goes back. A message of
//! any other epoch, however late, is not taken, so merging anew never gives one number two
//! contents.
//!
//! **Starting anew.** An epoch ends at the first sign that something is missing: a number
//! skipped, a last number said that never came (`Kind::Ping` and its answer carry it, so the
//! last press before a silence is missed too), or no answer at all for `GONE`. The next begins
//! with the ports, then where everything stands, then what has not landed. That is the same
//! whether the link broke, the engine restarted or the source did: an engine that never met this
//! source is told where things stand and gets what the engine before it never acknowledged.
//!
//! **What stands is not a move.** A value or a button held that an end is told at the start of
//! an epoch is said as such (`Heard::Value`'s `standing`, `Heard::Held`). A total is where
//! counting starts.
//!
//! **Gone.** A source that closes says so (`Kind::Bye`), and the engine lets go of what it held.
//! So it does of one it hears nothing from for `GONE`: that one's end said nothing, or its link
//! broke. A press made while the link was down still lands when it is back.

use std::collections::{HashMap, VecDeque};

use crate::clock::Clock;
use crate::port::{kept_bytes, Change, Kind as PortKind, Port, PortId, Press, Standing, Waiting, What};
use crate::wire::{self, Bad, Header, Hello, Kind, Taken, Welcome};
use crate::Micros;

/// How often a source asks the engine the time, which is also how each knows the other is there.
pub const PING: Micros = 250_000;
/// An end that has said nothing for this long is gone.
pub const GONE: Micros = 1_000_000;
/// A hello with no answer is said again after this long.
const HELLO_AGAIN: Micros = 250_000;
/// Two epochs begin at least this far apart, so two ends that can't agree don't fill the link.
const APART: Micros = 100_000;
/// Messages sent and not acknowledged, at most. What is behind them waits here, where a newer
/// value takes the older's place, and not in the link.
pub const IN_FLIGHT: usize = 64;
/// Messages taken before saying so by itself, with nothing else to say it on.
const ACK_AFTER: u32 = 16;
/// Events and messages kept for an end that is not there, in bytes. Past it one is refused.
pub const MOST_KEPT: usize = 4 << 20;

/// Why something was not taken to be sent.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Refused {
    /// `MOST_KEPT` bytes of events and messages wait already.
    Full,
    /// There is no such port, or it does not carry that, or not that way.
    Port,
}

/// What an end hears on a port.
#[derive(Clone, Debug, PartialEq)]
pub enum Heard {
    /// `standing`: where it is, told at the start of an epoch, and not a move made now.
    Value { value: Box<[f32]>, standing: bool },
    /// How far each total has moved.
    Moved(Box<[i32]>),
    Down(f32),
    Up,
    /// It is down, and was not pressed now.
    Held(f32),
    Message(Vec<u8>),
}

#[derive(Clone, Debug, PartialEq)]
pub struct Got {
    pub port: PortId,
    /// When it happened, on the clock of the end that hears it.
    pub at: Micros,
    pub heard: Heard,
}

/// What was heard and waits to be taken: a value newer than one that waits takes its place, and
/// moves add up, but never across a press, a release or a message.
#[derive(Default)]
pub struct Inbox {
    got: Vec<Got>,
    since: HashMap<PortId, usize>,
}

impl Inbox {
    pub fn push(&mut self, new: Got) {
        if !matches!(new.heard, Heard::Value { .. } | Heard::Moved(_)) {
            self.since.clear();
            self.got.push(new);
            return;
        }
        let Some(&i) = self.since.get(&new.port) else {
            self.since.insert(new.port, self.got.len());
            self.got.push(new);
            return;
        };
        let was = &mut self.got[i];
        match (&mut was.heard, new.heard) {
            (Heard::Moved(sum), Heard::Moved(by)) => {
                sum.iter_mut().zip(by.iter()).for_each(|(s, b)| *s = s.wrapping_add(*b));
            }
            // where it stood, then moved: a move
            (was, heard) => *was = heard,
        }
        was.at = new.at;
    }

    pub fn len(&self) -> usize {
        self.got.len()
    }

    pub fn is_empty(&self) -> bool {
        self.got.is_empty()
    }

    pub fn take(&mut self) -> Vec<Got> {
        self.since.clear();
        std::mem::take(&mut self.got)
    }
}

// ---- one direction ----

struct Sent {
    seq: u32,
    changes: Vec<Change>,
}

/// What one end sends: where things stood at the last message the other took, the messages it
/// has not said it took, and what waits behind them.
#[derive(Default)]
struct Sender {
    landed: Standing,
    sent: VecDeque<Sent>,
    waiting: Waiting,
    /// The epoch the numbers in `sent` are of.
    epoch: u32,
    last: u32,
    sent_bytes: usize,
    /// Ports said in this epoch.
    declared: usize,
    said_standing: bool,
}

impl Sender {
    fn push(&mut self, change: Change) -> Result<(), Refused> {
        if self.sent_bytes + self.waiting.kept_bytes() + kept_bytes(std::slice::from_ref(&change)) > MOST_KEPT {
            return Err(Refused::Full);
        }
        self.waiting.push(change);
        Ok(())
    }

    /// The other end took everything up to `taken`.
    fn took(&mut self, taken: Taken) {
        let Some((epoch, seq)) = taken else { return };
        while epoch == self.epoch && self.sent.front().is_some_and(|s| s.seq <= seq) {
            let sent = self.sent.pop_front().expect("there is a front");
            self.sent_bytes -= kept_bytes(&sent.changes);
            sent.changes.iter().for_each(|c| self.landed.take(c));
        }
    }

    /// Everything not known to have landed waits again, ahead of what waited already.
    fn begin(&mut self, epoch: u32) {
        let mut waiting = std::mem::take(&mut self.waiting);
        let waited = waiting.take(waiting.len());
        let sent = std::mem::take(&mut self.sent).into_iter().flat_map(|s| s.changes);
        sent.chain(waited).for_each(|c| self.waiting.push(c));
        (self.epoch, self.last, self.sent_bytes) = (epoch, 0, 0);
        (self.declared, self.said_standing) = (0, false);
    }

    /// The next numbered message, if there is one to send and room for it. `declares` are the
    /// ports to say; `engine` makes the engine's time of this end's; `from` is what this end
    /// takes, whose acknowledgement rides along.
    fn next(&mut self, declares: &[Port], from: &mut Receiver, now: Micros,
            engine: impl Fn(Micros) -> Micros) -> Option<Vec<u8>> {
        let ports = self.declared < declares.len();
        if self.sent.len() >= IN_FLIGHT || !ports && self.said_standing && self.waiting.is_empty() {
            return None;
        }
        self.last += 1;
        let (epoch, seq, ack) = (self.epoch, self.last, from.news());
        let header = |kind, at| Header { kind, at: engine(at), epoch, seq, ack, again: false }.write();
        let (message, changes) = if ports {
            let mut m = header(Kind::Declare, now);
            wire::write_ports(&mut m, self.declared as PortId, &declares[self.declared..]);
            self.declared = declares.len();
            (m, vec![])
        } else if !self.said_standing {
            let mut m = header(Kind::Standing, now);
            wire::write_changes(&mut m, now, &self.landed.changes(now));
            self.said_standing = true;
            (m, vec![])
        } else {
            let (n, first) = wire::fits(self.waiting.iter());
            let mut m = header(Kind::Changes, first);
            let changes = self.waiting.take(n);
            wire::write_changes(&mut m, first, &changes);
            (m, changes)
        };
        self.sent_bytes += kept_bytes(&changes);
        self.sent.push_back(Sent { seq, changes });
        Some(message)
    }

    /// A message with no number of its own: it says the last one used, and always acknowledges.
    fn plain(&self, kind: Kind, from: &mut Receiver, at: Micros, again: bool) -> Vec<u8> {
        from.told = from.taken;
        Header { kind, at, epoch: from.epoch, seq: self.last, ack: Some(from.taken), again }.write()
    }
}

/// What one end takes of the other's.
#[derive(Default)]
struct Receiver {
    epoch: u32,
    taken: u32,
    /// How far the epoch before was taken.
    before: Taken,
    told: u32,
    standing: Standing,
}

/// Why this epoch can't go on.
#[derive(PartialEq)]
enum Lost {
    Missed,
    Unread,
}

impl From<Bad> for Lost {
    fn from(_: Bad) -> Lost {
        Lost::Unread
    }
}

enum Order {
    Next,
    Had,
    Missed,
}

impl Receiver {
    fn begin(&mut self, epoch: u32) {
        self.before = Some((self.epoch, self.taken));
        (self.epoch, self.taken, self.told) = (epoch, 0, 0);
    }

    fn order(&self, h: &Header) -> Order {
        match (h.kind.numbered(), h.seq) {
            (true, seq) if seq == self.taken + 1 => Order::Next,
            (_, seq) if seq > self.taken => Order::Missed,
            _ => Order::Had,
        }
    }

    /// What to acknowledge, where the other end was not told it.
    fn news(&mut self) -> Option<u32> {
        let news = self.taken != self.told;
        self.told = self.taken;
        news.then_some(self.taken)
    }

    /// Take a message of this epoch. `ports` are the source's and `out` which way these came;
    /// `ours` makes this end's time of the engine's. An error: something is missing.
    fn take(&mut self, h: &Header, body: &[u8], ports: &[Port], out: bool,
            ours: impl Fn(Micros) -> Micros, got: &mut Vec<Got>) -> Result<(), Lost> {
        match self.order(h) {
            Order::Missed => return Err(Lost::Missed),
            Order::Had => return Ok(()),
            Order::Next => {}
        }
        if h.kind != Kind::Declare {
            let changes = wire::read_changes(body, h.at, ports)?;
            if changes.iter().any(|c| ports[c.port as usize].signal().1 != out) {
                return Err(Lost::Unread);
            }
            for change in changes {
                let at = ours(change.at);
                self.hear(Change { at, ..change }, h.kind == Kind::Standing, got);
            }
        }
        self.taken = h.seq;
        Ok(())
    }

    fn hear(&mut self, change: Change, standing: bool, got: &mut Vec<Got>) {
        let Change { port, at, ref what } = change;
        let heard = match what {
            What::Value(v) if standing && self.standing.values.get(&port) == Some(v) => None,
            What::Value(v) => Some(Heard::Value { value: v.clone(), standing }),
            What::Total(t) => self.standing.totals.get(&port).filter(|_| !standing)
                .map(|was| t.iter().zip(was.iter()).map(|(a, b)| a.wrapping_sub(*b)).collect())
                // a total nothing stood for starts at 0, as its source's did
                .or_else(|| (!standing).then(|| t.clone()))
                .map(Heard::Moved).filter(|h| !matches!(h, Heard::Moved(by) if by.iter().all(|&b| b == 0))),
            What::Event(Press::Held(_)) if self.standing.held.contains_key(&port) => None,
            What::Event(Press::Held(v)) => Some(Heard::Held(*v)),
            What::Event(Press::Down(v)) => Some(Heard::Down(*v)),
            // (one it was let go for already)
            What::Event(Press::Up) if !self.standing.held.contains_key(&port) => None,
            What::Event(Press::Up) => Some(Heard::Up),
            What::Message(b) => Some(Heard::Message(b.clone())),
        };
        self.standing.take(&change);
        got.extend(heard.map(|heard| Got { port, at, heard }));
    }

    fn let_go(&mut self, now: Micros, got: &mut Vec<Got>) {
        let held = std::mem::take(&mut self.standing.held);
        got.extend(held.into_keys().map(|port| Got { port, at: now, heard: Heard::Up }));
    }
}

// ---- the source's end ----

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Link {
    /// Nothing travels; the next epoch begins as soon as it may.
    Shut,
    /// Said hello, at this time last.
    Asked(Micros),
    Open,
}

/// The source's end. Its times are the source's own clock's.
pub struct SourceEnd {
    name: String,
    token: String,
    ports: Vec<Port>,
    totals: HashMap<PortId, Box<[i32]>>,
    to: Sender,
    from: Receiver,
    link: Link,
    epoch: u32,
    began: Option<Micros>,
    heard: Micros,
    pinged: Micros,
    pub clock: Clock,
    /// Messages that could not be read.
    pub unread: u64,
}

impl SourceEnd {
    /// `epoch`: a random number, so that nothing sent by a run before can pass for this one's.
    pub fn new(name: &str, token: &str, epoch: u32) -> SourceEnd {
        SourceEnd {
            name: name.into(), token: token.into(), ports: vec![], totals: HashMap::new(), to: Sender::default(),
            from: Receiver::default(), link: Link::Shut, epoch, began: None, heard: 0, pinged: 0,
            clock: Clock::default(), unread: 0,
        }
    }

    pub fn port(&mut self, port: Port) -> PortId {
        assert!(self.ports.len() <= PortId::MAX as usize, "a source has at most 65536 ports");
        assert!(port.name.len() <= u16::MAX as usize, "a port's name is at most 65535 bytes");
        self.ports.push(port);
        (self.ports.len() - 1) as PortId
    }

    /// The engine answers.
    pub fn open(&self) -> bool {
        self.link == Link::Open
    }

    pub fn ports(&self) -> &[Port] {
        &self.ports
    }

    /// How often the engine wants a picture of this port, or its sound: times a second, 0 for not
    /// at all, nor while it does not answer.
    pub fn wanted(&self, port: PortId) -> f32 {
        let bulk = |p: &Port| matches!(p.kind, PortKind::Frame { .. } | PortKind::Audio { .. });
        let said = || self.from.standing.values.get(&port).map_or(0.0, |v| v[0]);
        if self.open() && self.ports.get(port as usize).is_some_and(bulk) { said() } else { 0.0 }
    }

    /// Moves whenever the two ends begin anew.
    pub fn epoch(&self) -> u32 {
        self.epoch
    }

    pub fn set(&mut self, port: PortId, value: &[f32], at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Value(value.len() as u16), false)?;
        self.to.push(Change { port, at, what: What::Value(value.into()) })
    }

    /// Move a total by so many whole steps.
    pub fn add(&mut self, port: PortId, by: &[i32], at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Total(by.len() as u16), false)?;
        let total = self.totals.entry(port).or_insert_with(|| vec![0; by.len()].into());
        total.iter_mut().zip(by).for_each(|(t, b)| *t = t.wrapping_add(*b));
        let what = What::Total(total.clone());
        self.to.push(Change { port, at, what })
    }

    pub fn down(&mut self, port: PortId, how_hard: f32, at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Event, false)?;
        self.to.push(Change { port, at, what: What::Event(Press::Down(how_hard)) })
    }

    pub fn up(&mut self, port: PortId, at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Event, false)?;
        self.to.push(Change { port, at, what: What::Event(Press::Up) })
    }

    pub fn say(&mut self, port: PortId, message: Vec<u8>, at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Message, false)?;
        self.to.push(Change { port, at, what: What::Message(message) })
    }

    /// An engine that has said nothing for `GONE` is not there. Ask whatever the link takes.
    pub fn watch(&mut self, now: Micros) {
        if self.link == Link::Open && now.saturating_sub(self.heard) > GONE {
            self.link = Link::Shut;
        }
    }

    /// The next message to send, None when there is none to send now. Ask while the link takes
    /// them, and again after something was set or heard, or `PING` has passed.
    pub fn next(&mut self, now: Micros) -> Option<Vec<u8>> {
        self.watch(now);
        match self.link {
            Link::Shut if self.began.is_none_or(|b| now.saturating_sub(b) >= APART) => {
                self.epoch = self.epoch.wrapping_add(1);
                self.from.begin(self.epoch);
                self.began = Some(now);
                Some(self.hello(now))
            }
            Link::Shut => None,
            Link::Asked(at) if now.saturating_sub(at) >= HELLO_AGAIN => Some(self.hello(now)),
            Link::Asked(_) => None,
            Link::Open if now.saturating_sub(self.pinged) >= PING => {
                self.pinged = now;
                Some(self.to.plain(Kind::Ping, &mut self.from, now, false))
            }
            Link::Open => {
                let clock = &self.clock;
                self.to.next(&self.ports, &mut self.from, now, |t| clock.engine(t)).or_else(|| {
                    (self.from.taken - self.from.told >= ACK_AFTER)
                        .then(|| self.to.plain(Kind::Ack, &mut self.from, now, false))
                })
            }
        }
    }

    /// The last message, of a source that closes: None to an engine that does not answer.
    pub fn bye(&mut self, now: Micros) -> Option<Vec<u8>> {
        let open = std::mem::replace(&mut self.link, Link::Shut) == Link::Open;
        open.then(|| self.to.plain(Kind::Bye, &mut self.from, now, false))
    }

    /// When `next` may have something to send though nothing was set or heard.
    pub fn due(&self) -> Micros {
        match self.link {
            Link::Shut => self.began.map_or(0, |b| b + APART),
            Link::Asked(at) => at + HELLO_AGAIN,
            Link::Open => self.pinged + PING,
        }
    }

    fn hello(&mut self, now: Micros) -> Vec<u8> {
        self.link = Link::Asked(now);
        let header = Header { kind: Kind::Hello, at: now, epoch: self.epoch, seq: 0, ack: None, again: false };
        let mut m = header.write();
        wire::write_hello(&mut m, &Hello { name: self.name.clone(), token: self.token.clone(), taken: self.from.before });
        m
    }

    /// A message from the engine: what it brought goes into `got`.
    pub fn hear(&mut self, message: &[u8], now: Micros, got: &mut Vec<Got>) {
        let Ok((h, body)) = wire::read(message) else {
            self.unread += 1;
            return;
        };
        if h.epoch != self.epoch {
            return;                             // of an epoch that is over
        }
        match (self.link, h.kind) {
            (Link::Asked(_), Kind::Welcome) => match wire::read_welcome(body) {
                Ok(welcome) => self.welcomed(&h, &welcome, now),
                Err(Bad) => self.unread += 1,
            },
            (Link::Open, Kind::Hello | Kind::Welcome | Kind::Declare) | (Link::Shut | Link::Asked(_), _) => {}
            (Link::Open, _) => {
                self.heard = now;
                self.to.took(h.ack.map(|seq| (h.epoch, seq)));
                if let (Kind::Pong, Ok((asked, reached))) = (h.kind, wire::read_pong(body)) {
                    self.clock.answered(asked, reached, h.at, now);
                }
                let clock = &self.clock;
                let took = self.from.take(&h, body, &self.ports, true, |t| clock.ours(t), got);
                self.unread += (took == Err(Lost::Unread)) as u64;
                if h.again || took.is_err() {
                    self.link = Link::Shut;
                }
            }
        }
    }

    fn welcomed(&mut self, h: &Header, welcome: &Welcome, now: Micros) {
        self.clock.answered(welcome.asked, welcome.reached, h.at, now);
        self.to.took(welcome.taken);
        self.to.begin(self.epoch);
        // what this engine wants it says anew: it may be another than the one before
        let ports = &self.ports;
        self.from.standing.values.retain(|&p, _| ports[p as usize].out);
        (self.heard, self.pinged, self.link) = (now, now, Link::Open);
    }
}

// ---- the engine's end ----

/// The engine's end of one source: one run of it, whatever its link does. A source that starts
/// again is another. Its times are the engine's.
#[derive(Default)]
pub struct EngineEnd {
    pub name: String,
    ports: Vec<Port>,
    to: Sender,
    from: Receiver,
    /// The source is there, in the epoch `from` says.
    open: bool,
    met: bool,
    heard: Micros,
    /// Answers owed: a hello's and a ping's time and when each came, and to a message of an
    /// epoch that is over, its epoch.
    welcome: Option<(Micros, Micros)>,
    pong: Option<(Micros, Micros)>,
    again: Option<u32>,
    /// Messages that could not be read.
    pub unread: u64,
    /// How many times it has declared ports.
    pub declarations: u32,
}

impl EngineEnd {
    pub fn open(&self) -> bool {
        self.open
    }

    /// When it was last heard.
    pub fn heard(&self) -> Micros {
        self.heard
    }

    /// What the source has declared; a port's number is its place.
    pub fn ports(&self) -> &[Port] {
        &self.ports
    }

    /// Set a value the source hears: a light.
    pub fn set(&mut self, port: PortId, value: &[f32], at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Value(value.len() as u16), true)?;
        self.to.push(Change { port, at, what: What::Value(value.into()) })
    }

    pub fn say(&mut self, port: PortId, message: Vec<u8>, at: Micros) -> Result<(), Refused> {
        carries(&self.ports, port, PortKind::Message, true)?;
        self.to.push(Change { port, at, what: What::Message(message) })
    }

    /// The next message to send, None when there is none to send now.
    pub fn next(&mut self, now: Micros) -> Option<Vec<u8>> {
        if let Some((asked, reached)) = self.welcome.take() {
            let header = Header { kind: Kind::Welcome, at: now, epoch: self.from.epoch, seq: 0, ack: None, again: false };
            let mut m = header.write();
            let welcome = Welcome { taken: self.from.before, asked, reached };
            wire::write_welcome(&mut m, &welcome);
            return Some(m);
        }
        if let Some(epoch) = self.again.take() {
            return Some(Header { kind: Kind::Ack, at: now, epoch, seq: 0, ack: None, again: true }.write());
        }
        if !self.open {
            return None;
        }
        if let Some((asked, reached)) = self.pong.take() {
            let mut m = self.to.plain(Kind::Pong, &mut self.from, now, false);
            wire::write_pong(&mut m, asked, reached);
            return Some(m);
        }
        self.to.next(&[], &mut self.from, now, |t| t).or_else(|| {
            (self.from.taken - self.from.told >= ACK_AFTER)
                .then(|| self.to.plain(Kind::Ack, &mut self.from, now, false))
        })
    }

    /// When `watch` is to be asked next.
    pub fn due(&self) -> Option<Micros> {
        self.open.then_some(self.heard + GONE + 1)
    }

    /// Let go of what a source held that has said nothing for `GONE`. Ask when it is `due`.
    pub fn watch(&mut self, now: Micros, got: &mut Vec<Got>) {
        if self.open && now.saturating_sub(self.heard) > GONE {
            self.gone(now, got);
        }
    }

    fn gone(&mut self, now: Micros, got: &mut Vec<Got>) {
        self.open = false;
        self.pong = None;
        self.from.let_go(now, got);
    }

    /// A message from the source: what it brought goes into `got`.
    pub fn hear(&mut self, message: &[u8], now: Micros, got: &mut Vec<Got>) {
        let Ok((h, body)) = wire::read(message) else {
            self.unread += 1;
            return;
        };
        if h.kind == Kind::Hello {
            match wire::read_hello(body) {
                Ok(hello) => self.greeted(&h, hello, now),
                Err(Bad) => self.unread += 1,
            }
            return;
        }
        if !self.open || h.epoch != self.from.epoch {
            self.again = Some(h.epoch);
            return;
        }
        self.heard = now;
        self.to.took(h.ack.map(|seq| (h.epoch, seq)));
        if h.kind == Kind::Bye {
            return self.gone(now, got);
        }
        let mut took = self.from.take(&h, body, &self.ports, false, |t| t.min(now), got);
        if let (Kind::Declare, true) = (h.kind, took.is_ok()) {
            took = self.declared(body);
        }
        if h.kind == Kind::Ping {
            self.pong = Some((h.at, now));
        }
        self.unread += (took == Err(Lost::Unread)) as u64;
        if took.is_err() {
            self.again = Some(h.epoch);
        }
    }

    fn greeted(&mut self, h: &Header, hello: Hello, now: Micros) {
        let newer = h.epoch.wrapping_sub(self.from.epoch) as i32 > 0;
        if !self.met || newer {
            self.met = true;
            self.name = hello.name;
            self.from.begin(h.epoch);
            self.to.took(hello.taken);
            self.to.begin(h.epoch);
            self.pong = None;
        } else if h.epoch != self.from.epoch || self.from.taken > 0 {
            return;                             // one that is over, or has begun
        }
        (self.open, self.heard, self.welcome) = (true, now, Some((h.at, now)));
    }

    fn declared(&mut self, body: &[u8]) -> Result<(), Lost> {
        let (first, ports) = wire::read_ports(body)?;
        if first as usize > self.ports.len() {
            return Err(Lost::Unread);
        }
        self.ports.truncate(first as usize);
        self.ports.extend(ports);
        self.declarations = self.declarations.wrapping_add(1);
        Ok(())
    }
}

fn carries(ports: &[Port], port: PortId, kind: PortKind, out: bool) -> Result<(), Refused> {
    match ports.get(port as usize) {
        Some(p) if p.signal() == (kind, out) => Ok(()),
        _ => Err(Refused::Port),
    }
}
