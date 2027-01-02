//! Pictures and sound: what is too large to wait its turn behind a knob, or to be kept until it
//! has landed. Each goes on a connection of its own beside a source's signals, only while the
//! engine wants it, and may be lost: a newer picture is worth more than an older one, and sound
//! past its time is worth nothing. Knows nothing of sockets.
//!
//! **A picture** is offered: which slot of the source's segment it is in (`segment`), and when it
//! was made. An engine that can open the segment is on the same machine and reads it where it
//! lies; it is tried, never configured. One that can't says so (`Looked`), and the source packs
//! its pictures from then on (`pack`); the engine asks for each in pieces (`Pull`), each answered
//! by one (`Piece`), and it is made whole by who reads it.
//!
//! **The window is the engine's, one for each machine.** So many pieces (`window`) are asked for
//! and not there yet, all that machine's sources together, so at most that much is ever ahead of a
//! knob on the link they share. Sources take turns by the piece.
//!
//! **Who may send.** These messages say nobody's name: the connection they come by is named after
//! the source's own, a number only it and the engine know, and is heard while that is open.

use std::collections::{HashMap, VecDeque};
use std::ops::Deref;
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::time::{Duration, Instant};

use crate::link::machine;
use crate::pack::unpack;
use crate::port::{Kind as PortKind, Port, PortId};
use crate::segment::Segment;
use crate::window::Window;
use crate::wire::{Bad, Read};
use crate::{Micros, Whose};

pub const PIECE: usize = 32 * 1024;
/// A piece asked for that has not come after this long is not coming.
const LOST: Micros = 1_000_000;
/// Sound that waits to be read, at most.
const MOST_SOUND: u64 = 2;          // seconds

/// A picture there is to take.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Offer {
    pub port: PortId,
    pub no: u64,
    pub at: Micros,
    /// The segment's, which its name is made of.
    pub key: u64,
    pub slots: u8,
    pub slot: u8,
    /// How many bytes it is, packed; 0, it is whole.
    pub packed: u32,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Message<'a> {
    Offer(Offer),
    /// Part `index` of picture `no`; empty when that gave way to a newer one.
    Piece { port: PortId, no: u64, index: u32, bytes: &'a [u8] },
    /// Sound: its first sample's place since the source began, and `f32`s, every channel's in turn.
    Block { port: PortId, first: u64, at: Micros, bytes: &'a [u8] },
    /// The engine has looked for the segment: its name is not needed any more. It is `here`, or
    /// pictures are to go in pieces.
    Looked { key: u64, here: bool },
    Pull { port: PortId, no: u64, index: u32 },
}

// (none is a byte a JSON text may start with, or one of `wire::Kind`'s)
const OFFER: u8 = 14;
const PIECES: u8 = 15;
const BLOCK: u8 = 16;
const LOOKED: u8 = 17;
const PULL: u8 = 18;

pub fn ours(message: &[u8]) -> bool {
    message.first().is_some_and(|b| (OFFER..=PULL).contains(b))
}

impl Message<'_> {
    pub fn write(&self) -> Vec<u8> {
        let mut to = Vec::with_capacity(48);
        match *self {
            Message::Offer(ref o) => {
                to.extend([OFFER, o.slots, o.slot]);
                to.extend(o.port.to_le_bytes());
                for n in [o.no, o.at, o.key] {
                    to.extend(n.to_le_bytes());
                }
                to.extend(o.packed.to_le_bytes());
            }
            Message::Piece { port, no, index, bytes } => {
                to.push(PIECES);
                to.extend(port.to_le_bytes());
                to.extend(no.to_le_bytes());
                to.extend(index.to_le_bytes());
                to.extend(bytes);
            }
            Message::Block { port, first, at, bytes } => {
                to.push(BLOCK);
                to.extend(port.to_le_bytes());
                to.extend(first.to_le_bytes());
                to.extend(at.to_le_bytes());
                to.extend(bytes);
            }
            Message::Looked { key, here } => {
                to.extend([LOOKED, here as u8]);
                to.extend(key.to_le_bytes());
            }
            Message::Pull { port, no, index } => {
                to.push(PULL);
                to.extend(port.to_le_bytes());
                to.extend(no.to_le_bytes());
                to.extend(index.to_le_bytes());
            }
        }
        to
    }

    pub fn read(message: &[u8]) -> Result<Message<'_>, Bad> {
        let mut r = Read(message);
        let got = match r.u8()? {
            OFFER => {
                let (slots, slot) = (r.u8()?, r.u8()?);
                Message::Offer(Offer { port: r.u16()?, no: r.u64()?, at: r.u64()?, key: r.u64()?, slots, slot, packed: r.u32()? })
            }
            PIECES => {
                return Ok(Message::Piece { port: r.u16()?, no: r.u64()?, index: r.u32()?, bytes: r.0 });
            }
            BLOCK => {
                return Ok(Message::Block { port: r.u16()?, first: r.u64()?, at: r.u64()?, bytes: r.0 });
            }
            LOOKED => {
                let here = r.u8()? != 0;
                Message::Looked { key: r.u64()?, here }
            }
            PULL => Message::Pull { port: r.u16()?, no: r.u64()?, index: r.u32()? },
            _ => return Err(Bad),
        };
        r.end(got)
    }
}

// ---- what the engine reads ----

/// A picture, or a stretch of sound, to read. One in shared memory keeps its slot until dropped.
pub struct Held {
    /// When it was made, on the engine's clock.
    pub at: Micros,
    /// Sound: the samples of each channel lost before these.
    pub missed: u64,
    data: Data,
}

enum Data {
    Shared(Arc<Segment>, usize),
    Own(Vec<u8>),
    /// Packed, and what of: made whole as it is taken.
    Packed(PortKind, Vec<u8>),
}

impl Deref for Held {
    type Target = [u8];

    fn deref(&self) -> &[u8] {
        match &self.data {
            // SAFETY: held since it was taken, until this is dropped
            Data::Shared(segment, slot) => unsafe { segment.bytes(*slot) },
            Data::Own(bytes) | Data::Packed(_, bytes) => bytes,
        }
    }
}

impl Drop for Held {
    fn drop(&mut self) {
        if let Data::Shared(segment, slot) = &self.data {
            segment.release(*slot);
        }
    }
}

#[derive(Default)]
struct Sound {
    blocks: VecDeque<(Micros, Vec<u8>)>,
    bytes: usize,
    missed: u64,
    next: Option<u64>,
}

type At = (Whose, PortId);

#[derive(Default)]
struct Waiting {
    pictures: HashMap<At, Held>,
    sounds: HashMap<At, Sound>,
}

/// What waits to be read: of each port the newest picture, or its sound in order. Any thread may
/// read, and wait for more.
#[derive(Default)]
pub struct Shelf {
    waiting: Mutex<Waiting>,
    came: Condvar,
}

impl Shelf {
    fn lock(&self) -> MutexGuard<'_, Waiting> {
        self.waiting.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn take<T>(&self, wait: Duration, mut one: impl FnMut(&mut Waiting) -> Option<T>) -> Option<T> {
        let until = Instant::now() + wait;
        let mut w = self.lock();
        loop {
            let got = one(&mut w);
            let left = until.saturating_duration_since(Instant::now());
            if got.is_some() || left.is_zero() {
                return got;
            }
            w = self.came.wait_timeout(w, left).unwrap_or_else(|e| e.into_inner()).0;
        }
    }

    /// The newest picture not yet taken, waited for at most so long.
    pub fn picture(&self, whose: &[u8], port: PortId, wait: Duration) -> Option<Held> {
        let at = (whose.to_vec(), port);
        let mut got = self.take(wait, |w| w.pictures.remove(&at))?;
        if let Data::Packed(kind, bytes) = &got.data {
            got.data = Data::Own(unpack(kind, bytes)?);
        }
        Some(got)
    }

    /// All the sound there is, one stretch.
    pub fn sound(&self, whose: &[u8], port: PortId, wait: Duration) -> Option<Held> {
        let at = (whose.to_vec(), port);
        self.take(wait, |w| {
            let s = w.sounds.get_mut(&at).filter(|s| !s.blocks.is_empty())?;
            let (first, mut all) = s.blocks.pop_front()?;
            s.blocks.drain(..).for_each(|(_, b)| all.extend(b));
            s.bytes = 0;
            Some(Held { at: first, missed: std::mem::take(&mut s.missed), data: Data::Own(all) })
        })
    }

    fn put(&self, at: At, picture: Held) {
        let old = self.lock().pictures.insert(at, picture);
        self.came.notify_all();
        drop(old);
    }

    fn hear(&self, at: At, first: u64, when: Micros, bytes: &[u8], rate: u32, channels: u16) {
        let frame = 4 * channels as usize;
        let mut w = self.lock();
        let s = w.sounds.entry(at).or_default();
        if s.next.is_some_and(|next| first < next) {
            return;                                         // had already
        }
        s.missed += first - s.next.unwrap_or(first);
        s.next = Some(first + (bytes.len() / frame) as u64);
        s.bytes += bytes.len();
        s.blocks.push_back((when, bytes.into()));
        while s.bytes > (MOST_SOUND * rate as u64) as usize * frame && s.blocks.len() > 1 {
            let (_, old) = s.blocks.pop_front().expect("more than one");
            s.bytes -= old.len();
            s.missed += (old.len() / frame) as u64;
        }
        self.came.notify_all();
    }

    fn clear(&self, of: impl Fn(&At) -> bool) {
        let mut w = self.lock();
        w.pictures.retain(|at, _| !of(at));
        w.sounds.retain(|at, _| !of(at));
    }
}

// ---- the engine's end ----

struct Pulling {
    no: u64,
    at: Micros,
    to: Vec<u8>,
    size: usize,
    packed: bool,
    /// Pieces asked for, and had.
    asked: usize,
    had: usize,
}

impl Pulling {
    fn pieces(&self) -> usize {
        self.size.div_ceil(PIECE)
    }
}

struct Feed {
    kind: PortKind,
    size: usize,
    key: u64,
    /// The source's segment, where it is on this machine.
    segment: Option<Arc<Segment>>,
    /// The newest there is to pull.
    offer: Option<Offer>,
    pulling: Option<Pulling>,
}

struct Asked {
    at: At,
    no: u64,
    index: u32,
    when: Micros,
    /// It took the last place of the window.
    full: bool,
}

/// The engine's end of every source's pictures and sound.
#[derive(Default)]
pub struct Bulk {
    pub shelf: Arc<Shelf>,
    /// No segment is looked for.
    pub apart: bool,
    wanted: HashMap<At, ()>,
    feeds: HashMap<At, Feed>,
    asked: Vec<Asked>,
    windows: HashMap<Whose, Window>,
    /// Whose turn it is to have a piece asked for.
    turns: VecDeque<At>,
}

impl Bulk {
    /// Whether the port is wanted from now on.
    pub fn want(&mut self, whose: &[u8], port: PortId, wanted: bool) {
        let at = (whose.to_vec(), port);
        if wanted {
            self.wanted.insert(at, ());
        } else {
            self.drop_feeds(|a| *a == at);
        }
    }

    /// A source that is gone.
    pub fn gone(&mut self, whose: &[u8]) {
        self.feeds.retain(|(w, _), _| w != whose);
        self.asked.retain(|a| a.at.0 != whose);
        self.turns.retain(|(w, _)| w != whose);
        self.windows.retain(|m, _| self.feeds.keys().any(|(w, _)| machine(w) == m));
        self.shelf.clear(|(w, _)| w == whose);
    }

    pub fn forget(&mut self, whose: &[u8]) {
        self.drop_feeds(|(w, _)| w == whose);
    }

    fn drop_feeds(&mut self, of: impl Fn(&At) -> bool) {
        self.wanted.retain(|at, _| !of(at));
        self.feeds.retain(|at, _| !of(at));
        self.asked.retain(|a| !of(&a.at));
        self.turns.retain(|at| !of(at));
        self.shelf.clear(of);
    }

    /// A message of the source `whose`, which declared `ports`: what to send back to whom.
    pub fn hear(&mut self, whose: &[u8], ports: &[Port], message: &[u8], now: Micros) -> Vec<(Whose, Vec<u8>)> {
        let mut back = vec![];
        let Ok(message) = Message::read(message) else { return back };
        let of = |port: PortId| ((whose.to_vec(), port), ports.get(port as usize).map(|p| &p.kind));
        match message {
            Message::Offer(offer) => {
                let (at, Some(kind @ PortKind::Frame { .. })) = of(offer.port) else { return back };
                if let (Some(size), true) = (kind.bytes(), self.wanted.contains_key(&at)) {
                    back.extend(self.offered(at, offer, kind, size, now));
                }
            }
            Message::Piece { port, no, index, bytes } => self.piece(of(port).0, no, index, bytes, now),
            Message::Block { port, first, at: when, bytes } => {
                let (at, Some(&PortKind::Audio { rate, channels })) = of(port) else { return back };
                if self.wanted.contains_key(&at) && channels > 0 && bytes.len().is_multiple_of(4 * channels as usize) {
                    self.shelf.hear(at, first, when.min(now), bytes, rate, channels);
                }
            }
            Message::Looked { .. } | Message::Pull { .. } => {}
        }
        self.ask(now, &mut back);
        back
    }

    fn offered(&mut self, at: At, offer: Offer, kind: &PortKind, size: usize, now: Micros) -> Option<(Whose, Vec<u8>)> {
        let mut looked = None;
        if self.feeds.get(&at).is_none_or(|f| f.key != offer.key) {
            let apart = self.apart || !machine(&at.0).is_empty();
            let segment = if apart { None } else { Segment::open(offer.key, offer.slots as usize, size) };
            looked = Some((at.0.clone(), Message::Looked { key: offer.key, here: segment.is_some() }.write()));
            let segment = segment.map(Arc::new);
            self.feeds.insert(at.clone(), Feed { kind: kind.clone(), size, key: offer.key, segment, offer: None, pulling: None });
            self.asked.retain(|a| a.at != at);
        }
        let feed = self.feeds.get_mut(&at)?;
        if let Some(segment) = &feed.segment {
            if segment.hold(offer.slot as usize, offer.no) {
                let data = Data::Shared(segment.clone(), offer.slot as usize);
                self.shelf.put(at, Held { at: offer.at.min(now), missed: 0, data });
            }
        } else if offer.packed as usize <= size {
            feed.offer = Some(offer);
            if !self.turns.contains(&at) {
                self.turns.push_back(at);
            }
        }
        looked
    }

    fn piece(&mut self, at: At, no: u64, index: u32, bytes: &[u8], now: Micros) {
        let Some(i) = self.asked.iter().position(|a| a.at == at && a.no == no && a.index == index) else { return };
        let asked = self.asked.swap_remove(i);
        if let Some(window) = self.windows.get_mut(machine(&at.0)) {
            window.came(now.saturating_sub(asked.when), asked.full, now);
        }
        let Some(feed) = self.feeds.get_mut(&at) else { return };
        let Some(p) = feed.pulling.as_mut().filter(|p| p.no == no) else { return };
        let from = index as usize * PIECE;
        let Some(to) = p.to.get_mut(from..p.size.min(from + PIECE)).filter(|to| to.len() == bytes.len()) else {
            feed.pulling = None;                            // it gave way, or is not what was asked for
            return;
        };
        to.copy_from_slice(bytes);
        p.had += 1;
        if p.had == p.pieces() {
            let Some(p) = feed.pulling.take() else { return };
            let data = if p.packed { Data::Packed(feed.kind.clone(), p.to) } else { Data::Own(p.to) };
            self.shelf.put(at, Held { at: p.at, missed: 0, data });
        }
    }

    /// Ask for as many pieces as each machine's window has room for, each feed's in turn.
    fn ask(&mut self, now: Micros, back: &mut Vec<(Whose, Vec<u8>)>) {
        let mut full: Vec<Whose> = vec![];
        loop {
            let next = self.turns.iter().position(|at| self.more(at) && !full.iter().any(|m| m == machine(&at.0)));
            let Some(i) = next else { return };
            let of = machine(&self.turns[i].0);
            let window = self.windows.entry(of.to_vec()).or_default();
            let going = self.asked.iter().filter(|a| machine(&a.at.0) == of).count();
            let last = going + 1 >= window.size();
            if going >= window.size() {
                window.held_back();
                full.push(of.to_vec());
                continue;
            }
            let at = self.turns.remove(i).expect("it is there");
            let feed = self.feeds.get_mut(&at).expect("it has more");
            let p = feed.pulling.get_or_insert_with(|| {
                let o = feed.offer.take().expect("it has more");
                let size = if o.packed > 0 { o.packed as usize } else { feed.size };
                Pulling { no: o.no, at: o.at.min(now), to: vec![0; size], size, packed: o.packed > 0, asked: 0, had: 0 }
            });
            let index = p.asked as u32;
            p.asked += 1;
            back.push((at.0.clone(), Message::Pull { port: at.1, no: p.no, index }.write()));
            self.asked.push(Asked { at: at.clone(), no: p.no, index, when: now, full: last });
            self.turns.push_back(at);
        }
    }

    /// There is a piece of this feed to ask for.
    fn more(&self, at: &At) -> bool {
        self.feeds.get(at).is_some_and(|f| f.pulling.as_ref().map_or(f.offer.is_some(), |p| p.asked < p.pieces()))
    }

    pub fn due(&self) -> Option<Micros> {
        self.asked.iter().map(|a| a.when + LOST).min()
    }

    /// Pieces that are not coming are given up, and their pictures: what to ask for instead. Ask
    /// when it is `due`.
    pub fn watch(&mut self, now: Micros) -> Vec<(Whose, Vec<u8>)> {
        let mut back = vec![];
        if self.due().is_some_and(|by| by <= now) {
            for a in std::mem::take(&mut self.asked) {
                if a.when + LOST > now {
                    self.asked.push(a);
                    continue;
                }
                if let Some(window) = self.windows.get_mut(machine(&a.at.0)) {
                    window.lost();
                }
                if let Some(feed) = self.feeds.get_mut(&a.at) {
                    feed.pulling = None;
                }
            }
            self.ask(now, &mut back);
        }
        back
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn messages() -> Vec<Vec<u8>> {
        let offer = Offer { port: 3, no: 1 << 40, at: 77, key: u64::MAX, slots: 8, slot: 7, packed: 9 };
        [
            Message::Offer(offer), Message::Piece { port: 1, no: 2, index: 3, bytes: b"abc" },
            Message::Piece { port: 1, no: 2, index: 3, bytes: b"" },
            Message::Block { port: 1, first: 9, at: 5, bytes: &[0; 8] },
            Message::Looked { key: 5, here: true }, Message::Pull { port: 9, no: 8, index: 7 },
        ].iter().map(|m| {
            let bytes = m.write();
            assert_eq!(Message::read(&bytes).as_ref(), Ok(m));
            bytes
        }).collect()
    }

    #[test]
    fn a_message_reads_as_it_was_written_and_one_cut_short_or_scrambled_harms_nothing() {
        let ports = [Port::new("a", PortKind::Frame { element: crate::port::Element::U8, shape: [70_000, 1, 1] }),
                     Port::new("b", PortKind::Audio { rate: 10, channels: 2 })];
        let mut b = Bulk::default();
        b.want(b"s", 0, true);
        b.want(b"s", 1, true);
        let mut random = 1u64;
        for m in messages() {
            assert!(ours(&m) && !crate::wire::ours(&m));
            for n in 0..m.len() {
                let _ = b.hear(b"s", &ports, &m[..n], n as Micros);
            }
        }
        for now in 0..100_000 {
            let mut m = messages().swap_remove(now as usize % 6);
            for _ in 0..3 {
                random = random.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                let i = (random >> 33) as usize % m.len().min(40);
                m[i.max(1)] = (random >> 56) as u8 % 9;
            }
            let _ = (b.hear(b"s", &ports, &m, now), b.watch(now));
            assert!(b.asked.len() <= crate::window::MOST);
        }
    }

    #[test]
    fn a_window_is_shared_by_all_of_a_machine_and_a_piece_that_is_lost_stops_nobody() {
        let ports = [Port::new("a", PortKind::Frame { element: crate::port::Element::U8, shape: [3 * PIECE as u32, 1, 1] })];
        let mut b = Bulk { apart: true, ..Bulk::default() };
        let pulls = |back: Vec<(Whose, Vec<u8>)>| -> Vec<(Whose, u64, u32)> {
            back.into_iter().filter_map(|(w, m)| match Message::read(&m) {
                Ok(Message::Pull { no, index, .. }) => Some((w, no, index)),
                _ => None,
            }).collect()
        };
        let offer = |no| Message::Offer(Offer { port: 0, no, at: 0, key: 1, slots: 8, slot: 0, packed: 0 }).write();
        for who in [b"x", b"y"] {
            b.want(who, 0, true);
        }
        assert_eq!(pulls(b.hear(b"x", &ports, &offer(1), 0)), [(b"x".to_vec(), 1, 0), (b"x".to_vec(), 1, 1)]);
        assert_eq!(pulls(b.hear(b"y", &ports, &offer(5), 0)), []);
        let piece = |no, index| Message::Piece { port: 0, no, index, bytes: &[3; PIECE] }.write();
        // by turns, from who was there first; each takes the link as long as the one before
        assert_eq!(pulls(b.hear(b"x", &ports, &piece(1, 0), 10)), [(b"x".to_vec(), 1, 2)]);
        assert_eq!(pulls(b.hear(b"x", &ports, &piece(1, 1), 20)), [(b"y".to_vec(), 5, 0)]);
        b.hear(b"x", &ports, &piece(1, 2), 30);
        assert!(b.shelf.picture(b"x", 0, Duration::ZERO).is_some_and(|p| p.len() == 3 * PIECE));
        // nothing of y's comes: its picture is given up, and the next one offered is asked for
        b.hear(b"y", &ports, &offer(6), 40);
        assert_eq!(b.watch(LOST / 2), vec![]);
        assert_eq!(pulls(b.watch(2 * LOST)), [(b"y".to_vec(), 6, 0), (b"y".to_vec(), 6, 1)]);
        // it gave way in the meantime
        let gone = Message::Piece { port: 0, no: 6, index: 0, bytes: &[] }.write();
        b.hear(b"y", &ports, &gone, 2 * LOST);
        assert_eq!(pulls(b.hear(b"y", &ports, &offer(9), 2 * LOST))[0], (b"y".to_vec(), 9, 0));
        // what another machine sends waits for none of it
        let afar = [&b"@"[..], &[b'k'; 40], b"z"].concat();
        b.want(&afar, 0, true);
        assert_eq!(pulls(b.hear(&afar, &ports, &offer(1), 2 * LOST)), [(afar.clone(), 1, 0), (afar.clone(), 1, 1)]);
    }
}
