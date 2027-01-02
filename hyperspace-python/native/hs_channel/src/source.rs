//! A source's end: a program that reads hardware makes one, declares its ports and says what
//! moved. No call waits: a thread keeps the connection, finds the engine again when it is gone,
//! and sends what is newest as soon as the link takes it.

use std::collections::{HashMap, VecDeque};
use std::hash::{BuildHasher, RandomState};
use std::ops::{Deref, DerefMut};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::JoinHandle;

use crate::bulk::{Message, Offer, PIECE};
use crate::link::{Bell, Keys, Lane, Line, LANES};
use crate::pack::pack;
use crate::port::{Deadline, Kind, Port, PortId};
use crate::segment::Segment;
use crate::signals::{Got, Inbox, Refused, SourceEnd};
use crate::{now, Micros};

/// Slots of a port's segment: one being written, one waiting, and the rest for who reads them,
/// who may keep a few.
const SLOTS: usize = 8;
/// Sound that has waited this long to go is not sent.
const LATE: Micros = 250_000;
/// An engine on another machine that has not answered for this long is connected to anew.
const AGAIN: Micros = 3_000_000;
/// A source that closes waits at most this long for what it last said to fit on the link, and as
/// long again for it to go.
const LAST: Micros = 100_000;

/// A port of pictures, as it goes out.
struct Pictures {
    segment: Arc<Segment>,
    key: u64,
    /// The epoch the segment was made in: each meets the engine with a new one.
    epoch: u32,
    no: u64,
    offer: Option<Offer>,
    /// The engine can't read the segment: pictures are packed, and the newest of them.
    apart: bool,
    packed: Option<(u64, Arc<Vec<u8>>)>,
    /// The picture that goes in pieces.
    going: Option<(u64, Going)>,
    /// When the last was asked for.
    last: Micros,
}

enum Going {
    Slot(usize),
    Packed(Arc<Vec<u8>>),
}

struct Shared {
    end: SourceEnd,
    heard: Inbox,
    pictures: HashMap<PortId, Pictures>,
    /// Pictures given up because a newer one came, or nothing was left to write one in.
    given_up: u64,
    /// Where each port's sound is, in samples of a channel since its first.
    places: HashMap<PortId, u64>,
    sound: Deadline<Vec<u8>>,
    /// Answers to be sent on the pictures' lane.
    pieces: VecDeque<(PortId, u64, u32)>,
    stop: bool,
}

pub struct Source {
    shared: Arc<Mutex<Shared>>,
    bell: Arc<Mutex<Bell>>,
    thread: Option<JoinHandle<()>>,
}

/// A picture to be written: its bytes, where the engine will read them. Dropped unsent, it is none.
pub struct Slot {
    shared: Arc<Mutex<Shared>>,
    bell: Arc<Mutex<Bell>>,
    segment: Arc<Segment>,
    port: PortId,
    slot: usize,
    sent: bool,
}

impl Slot {
    /// It is whole, and was made at `at`. Packs it first for an engine on another machine, which
    /// takes about a millisecond.
    pub fn send(mut self, at: Micros) {
        let kind = {
            let s = &*lock(&self.shared);
            let apart = s.pictures.get(&self.port).is_some_and(|p| p.apart);
            s.end.ports().get(self.port as usize).filter(|_| apart).map(|p| p.kind.clone())
        };
        let packed = kind.and_then(|k| pack(&k, &self)).map(Arc::new);
        {
            let s = &mut *lock(&self.shared);
            let engines = s.end.clock.engine(at);
            let Some(p) = s.pictures.get_mut(&self.port).filter(|p| Arc::ptr_eq(&p.segment, &self.segment)) else {
                return;                                     // the engine it was for has gone
            };
            p.no += 1;
            let size = packed.as_ref().map_or(0, |b| b.len() as u32);
            if packed.is_none() {
                self.segment.ready(self.slot, p.no);
                self.sent = true;
            }
            p.packed = packed.map(|b| (p.no, b));
            p.offer = Some(Offer {
                port: self.port, no: p.no, at: engines, key: p.key, slots: SLOTS as u8, slot: self.slot as u8, packed: size,
            });
        }
        ring(&self.bell);
    }
}

impl Deref for Slot {
    type Target = [u8];

    fn deref(&self) -> &[u8] {
        // SAFETY: claimed for this slot alone, until it is sent or dropped
        unsafe { self.segment.bytes(self.slot) }
    }
}

impl DerefMut for Slot {
    fn deref_mut(&mut self) -> &mut [u8] {
        // SAFETY: as above
        unsafe { self.segment.bytes_mut(self.slot) }
    }
}

impl Drop for Slot {
    fn drop(&mut self) {
        if !self.sent {
            self.segment.release(self.slot);
        }
    }
}

fn ring(bell: &Mutex<Bell>) {
    bell.lock().unwrap_or_else(|e| e.into_inner()).ring();
}

fn random() -> u64 {
    RandomState::new().hash_one(std::process::id())
}

impl Source {
    /// A source of the engine at `address` (its `requests`), let in by `token`. The engine need
    /// not be there yet.
    pub fn connect(address: &str, name: &str, token: &str) -> Result<Source, String> {
        Source::open(address, name, token, None)
    }

    /// A source of an engine on another machine, at `address` (where it listens), which is paired
    /// with this one: `engine` is its public key and `own` this machine's.
    pub fn afar(address: &str, name: &str, engine: &str, own: Keys) -> Result<Source, String> {
        Source::open(address, name, "", Some((engine.into(), own)))
    }

    fn open(address: &str, name: &str, token: &str, keys: Option<(String, Keys)>) -> Result<Source, String> {
        let whose = format!("hs-{:016x}", random());
        let (line, bell) = Line::open(address, whose.as_bytes(), keys).map_err(|e| e.to_string())?;
        let end = SourceEnd::new(name, token, random() as u32);
        let shared = Arc::new(Mutex::new(Shared {
            end, heard: Inbox::default(), pictures: HashMap::new(), given_up: 0, places: HashMap::new(),
            sound: Deadline::new(LATE), pieces: VecDeque::new(), stop: false,
        }));
        let mine = shared.clone();
        let thread = std::thread::Builder::new().name("hs-source".into()).spawn(move || keep(line, &mine))
            .map_err(|e| e.to_string())?;
        Ok(Source { shared, bell: Arc::new(Mutex::new(bell)), thread: Some(thread) })
    }

    fn with<T>(&self, f: impl FnOnce(&mut SourceEnd) -> T) -> T {
        let got = f(&mut lock(&self.shared).end);
        ring(&self.bell);
        got
    }

    pub fn port(&self, port: Port) -> PortId {
        self.with(|e| e.port(port))
    }

    pub fn set(&self, port: PortId, value: &[f32]) -> Result<(), Refused> {
        self.with(|e| e.set(port, value, now()))
    }

    pub fn add(&self, port: PortId, by: &[i32]) -> Result<(), Refused> {
        self.with(|e| e.add(port, by, now()))
    }

    pub fn down(&self, port: PortId, how_hard: f32) -> Result<(), Refused> {
        self.with(|e| e.down(port, how_hard, now()))
    }

    pub fn up(&self, port: PortId) -> Result<(), Refused> {
        self.with(|e| e.up(port, now()))
    }

    pub fn say(&self, port: PortId, message: Vec<u8>) -> Result<(), Refused> {
        self.with(|e| e.say(port, message, now()))
    }

    /// How often the engine wants a picture of `port`, or its sound: times a second, 0 for not now.
    pub fn wanted(&self, port: PortId) -> f32 {
        lock(&self.shared).end.wanted(port)
    }

    /// A picture of `port` to write into, when the engine wants one now: None when it does not, or
    /// it has had as many as it asked for, or reads so many that nothing is left to write one in.
    pub fn picture(&self, port: PortId) -> Result<Option<Slot>, String> {
        let s = &mut *lock(&self.shared);
        let (often, epoch, now) = (s.end.wanted(port), s.end.epoch(), now());
        let size = s.end.ports().get(port as usize).and_then(|p| p.kind.bytes()).ok_or("no port of pictures")?;
        if often <= 0.0 {
            return Ok(None);
        }
        if s.pictures.get(&port).is_none_or(|p| p.epoch != epoch) {
            let key = random();
            let segment = Arc::new(Segment::create(key, SLOTS, size).map_err(|e| format!("shared memory: {e}"))?);
            s.pictures.insert(port, Pictures { segment, key, epoch, no: 0, offer: None, apart: false, packed: None, going: None, last: 0 });
        }
        let p = s.pictures.get_mut(&port).expect("there is one now");
        let apart = (1e6 / often as f64) as Micros;
        if now < p.last + apart - apart / 8 {
            return Ok(None);
        }
        let Some((slot, gave)) = p.segment.claim() else {
            s.given_up += 1;
            return Ok(None);
        };
        s.given_up += gave as u64;
        p.last = now;
        let (shared, bell, segment) = (self.shared.clone(), self.bell.clone(), p.segment.clone());
        Ok(Some(Slot { shared, bell, segment, port, slot, sent: false }))
    }

    /// Sound that goes on from the last: every channel's sample in turn, the first made at `at`.
    /// What nobody wants is passed over, and counted.
    pub fn sound(&self, port: PortId, samples: &[f32], at: Micros) -> Result<(), Refused> {
        {
            let s = &mut *lock(&self.shared);
            let Some(Kind::Audio { channels, .. }) = s.end.ports().get(port as usize).map(|p| p.kind.clone()) else {
                return Err(Refused::Port);
            };
            if channels == 0 || !samples.len().is_multiple_of(channels as usize) {
                return Err(Refused::Port);
            }
            let place = s.places.entry(port).or_default();
            let first = *place;
            *place += (samples.len() / channels as usize) as u64;
            if s.end.wanted(port) <= 0.0 {
                return Ok(());
            }
            let bytes: Vec<u8> = samples.iter().flat_map(|x| x.to_le_bytes()).collect();
            let m = Message::Block { port, first, at: s.end.clock.engine(at), bytes: &bytes }.write();
            s.sound.put(at, m);
        }
        ring(&self.bell);
        Ok(())
    }

    /// Pictures and blocks of sound given up since it began.
    pub fn given_up(&self) -> u64 {
        let s = lock(&self.shared);
        s.given_up + s.sound.given_up
    }

    /// The engine answers.
    pub fn answered(&self) -> bool {
        lock(&self.shared).end.open()
    }

    /// How far off this end can be about the engine's time.
    pub fn clock_error(&self) -> Option<Micros> {
        lock(&self.shared).end.clock.error(now())
    }

    /// What the engine has said on the ports that go out.
    pub fn received(&self) -> Vec<Got> {
        lock(&self.shared).heard.take()
    }
}

impl Drop for Source {
    fn drop(&mut self) {
        lock(&self.shared).stop = true;
        ring(&self.bell);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn lock(shared: &Mutex<Shared>) -> MutexGuard<'_, Shared> {
    shared.lock().unwrap_or_else(|e| e.into_inner())
}

fn keep(mut line: Line, shared: &Mutex<Shared>) {
    let mut stuck = [false; 3];             // there may be something to send on it, and no room
    let mut heard = now();
    loop {
        if line.afar() {
            if lock(shared).end.open() {
                heard = now();
            } else if now().saturating_sub(heard) > AGAIN {
                heard = now();
                if line.again().is_err() {
                    return;
                }
            }
        }
        let due = lock(shared).end.due();
        // (a link that is not there takes nothing: look again a few times a second)
        let ms = if stuck[0] { 100 } else { due.saturating_sub(now()).div_ceil(1000) as i64 };
        if line.wait(stuck, ms).is_err() {
            return;
        }
        hear(&line, shared);
        while let Some(message) = line.heard(Lane::Pictures) {
            lock(shared).answered(&message);
        }
        {
            let mut s = lock(shared);
            s.end.watch(now());
            if s.stop {
                drop(s);
                return close(&line, shared);
            }
        }
        for lane in LANES {
            stuck[lane as usize] = loop {
                if !lock(shared).has(lane) {
                    break false;
                }
                if line.lane(lane).is_err() {
                    return;
                }
                if !line.room(lane) {
                    break true;
                }
                let Some(message) = lock(shared).next(lane, now()) else { break false };
                if !line.send(lane, &message) {
                    break true;                 // (a signal found missing at the next ping)
                }
            };
        }
    }
}

fn hear(line: &Line, shared: &Mutex<Shared>) {
    while let Some(message) = line.heard(Lane::Signals) {
        let (s, mut got) = (&mut *lock(shared), vec![]);
        s.end.hear(&message, now(), &mut got);
        got.into_iter().for_each(|g| s.heard.push(g));
    }
}

/// Send what is still to be said, and that this was the last.
fn close(line: &Line, shared: &Mutex<Shared>) {
    let end = now() + LAST;
    while lock(shared).end.open() && now() < end {
        if !line.room(Lane::Signals) {
            if line.wait([true, false, false], 10).is_err() {
                return;
            }
            hear(line, shared);
            continue;
        }
        let message = {
            let end = &mut lock(shared).end;
            end.next(now()).or_else(|| end.bye(now()))
        };
        if let Some(message) = message {
            line.send(Lane::Signals, &message);
        }
    }
    line.linger(Lane::Signals, (LAST / 1000) as i32);
}

impl Shared {
    /// There may be something to send on `lane`.
    fn has(&self, lane: Lane) -> bool {
        match lane {
            Lane::Signals => true,
            Lane::Pictures => !self.pieces.is_empty() || self.pictures.values().any(|p| p.offer.is_some()),
            Lane::Sound => !self.sound.is_empty(),
        }
    }

    fn next(&mut self, lane: Lane, now: Micros) -> Option<Vec<u8>> {
        match lane {
            Lane::Signals => self.end.next(now),
            Lane::Pictures => match self.pieces.pop_front() {
                Some((port, no, index)) => Some(self.piece(port, no, index)),
                None => self.pictures.values_mut().find_map(|p| p.offer.take()).map(|o| Message::Offer(o).write()),
            },
            Lane::Sound => self.sound.take(now).map(|(_, block)| block),
        }
    }

    fn answered(&mut self, message: &[u8]) {
        match Message::read(message) {
            Ok(Message::Looked { key, here }) => {
                for p in self.pictures.values_mut().filter(|p| p.key == key) {
                    p.segment.unname();
                    p.apart = !here;
                }
            }
            Ok(Message::Pull { port, no, index }) => self.pieces.push_back((port, no, index)),
            _ => {}
        }
    }

    /// Part `index` of picture `no`, which is held from its first part to its last; empty when the
    /// picture has given way.
    fn piece(&mut self, port: PortId, no: u64, index: u32) -> Vec<u8> {
        let empty = Message::Piece { port, no, index, bytes: &[] };
        let Some(p) = self.pictures.get_mut(&port) else { return empty.write() };
        if p.going.as_ref().is_none_or(|(going, _)| *going != no) {
            if let Some((_, Going::Slot(slot))) = p.going.take() {
                p.segment.release(slot);
            }
            let packed = p.packed.as_ref().filter(|(n, _)| *n == no).map(|(_, all)| Going::Packed(all.clone()));
            let slot = || p.segment.find(no).filter(|&slot| p.segment.hold(slot, no)).map(Going::Slot);
            p.going = packed.or_else(slot).map(|g| (no, g));
        }
        let all: &[u8] = match &p.going {
            None => return empty.write(),
            // SAFETY: held since its first part was asked for
            Some((_, Going::Slot(slot))) => unsafe { p.segment.bytes(*slot) },
            Some((_, Going::Packed(all))) => all,
        };
        let from = (index as usize * PIECE).min(all.len());
        let to = all.len().min(from + PIECE);
        let message = Message::Piece { port, no, index, bytes: &all[from..to] }.write();
        if to == all.len() {
            if let Some((_, Going::Slot(slot))) = p.going.take() {
                p.segment.release(slot);
            }
        }
        message
    }
}
