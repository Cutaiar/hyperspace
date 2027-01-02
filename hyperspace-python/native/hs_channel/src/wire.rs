//! The messages of the signals connection, as bytes. Little-endian; knows nothing of sockets.
//!
//! Every message starts with a header of 16 bytes:
//!
//! | Bytes | |
//! |---|---|
//! | 1 | what it is (`Kind`) |
//! | 1 | flags: an acknowledgement follows the header (4 bytes); say hello again |
//! | 6 | the engine's time, µs |
//! | 4 | the epoch |
//! | 4 | its number in the epoch; of one that is not numbered, the last number its sender used |
//!
//! `Standing` and `Changes` then hold changes one after another: the port (2 bytes), the time
//! after the header's in units of `TICK` (2 bytes), and the change, whose length the port's
//! declaration gives. A knob's is 4 bytes, so it takes 8 and a message with one takes 24.

use crate::port::{Change, Element, Kind as PortKind, Port, PortId, Press, What};
use crate::Micros;

pub const HEADER: usize = 16;
/// The unit a change's time is sent in, µs.
pub const TICK: Micros = 100;
/// How far apart in time two changes of one message can be.
const SPAN: Micros = u16::MAX as Micros * TICK;
/// A message is closed once it holds this many bytes; one change larger goes alone.
const FULL: usize = 16 * 1024;
const TIME: u64 = (1 << 48) - 1;

const ACK: u8 = 1;
const AGAIN: u8 = 2;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub enum Kind {
    Hello = 1,
    Welcome = 2,
    Declare = 3,
    Standing = 4,
    Changes = 5,
    Ping = 6,
    Pong = 7,
    Ack = 8,
    /// The last a source says: it closes.
    Bye = 9,
}

impl Kind {
    fn read(b: u8) -> Option<Kind> {
        use Kind::*;
        [Hello, Welcome, Declare, Standing, Changes, Ping, Pong, Ack, Bye].into_iter().find(|k| *k as u8 == b)
    }

    /// Numbered, so acknowledged and in order.
    pub fn numbered(self) -> bool {
        matches!(self, Kind::Declare | Kind::Standing | Kind::Changes)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Header {
    pub kind: Kind,
    pub at: Micros,
    pub epoch: u32,
    pub seq: u32,
    pub ack: Option<u32>,
    pub again: bool,
}

/// A message that can't be read.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Bad;

/// How far an end had taken the other's messages: the epoch and the number in it.
pub type Taken = Option<(u32, u32)>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Hello {
    pub name: String,
    /// What the engine gave this user's programs to be let in by.
    pub token: String,
    pub taken: Taken,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Welcome {
    pub taken: Taken,
    /// The hello's time on the source's clock, and when it came on the engine's.
    pub asked: Micros,
    pub reached: Micros,
}

// ---- writing ----

impl Header {
    pub fn write(&self) -> Vec<u8> {
        let mut to = Vec::with_capacity(64);
        let flags = if self.ack.is_some() { ACK } else { 0 } | if self.again { AGAIN } else { 0 };
        to.extend([self.kind as u8, flags]);
        to.extend(&self.at.min(TIME).to_le_bytes()[..6]);
        to.extend(self.epoch.to_le_bytes());
        to.extend(self.seq.to_le_bytes());
        if let Some(ack) = self.ack {
            to.extend(ack.to_le_bytes());
        }
        to
    }
}

fn write_text(to: &mut Vec<u8>, text: &str) {
    to.extend((text.len() as u16).to_le_bytes());
    to.extend(text.as_bytes());
}

fn write_taken(to: &mut Vec<u8>, taken: Taken) {
    to.push(taken.is_some() as u8);
    let (epoch, seq) = taken.unwrap_or_default();
    to.extend(epoch.to_le_bytes());
    to.extend(seq.to_le_bytes());
}

pub fn write_hello(to: &mut Vec<u8>, hello: &Hello) {
    write_taken(to, hello.taken);
    write_text(to, &hello.name);
    write_text(to, &hello.token);
}

pub fn write_welcome(to: &mut Vec<u8>, welcome: &Welcome) {
    write_taken(to, welcome.taken);
    to.extend(welcome.asked.to_le_bytes());
    to.extend(welcome.reached.to_le_bytes());
}

/// When a ping was asked, on the clock of the end that asked, and when it came on the other's.
pub fn write_pong(to: &mut Vec<u8>, asked: Micros, reached: Micros) {
    to.extend(asked.to_le_bytes());
    to.extend(reached.to_le_bytes());
}

/// The ports from number `first` on.
pub fn write_ports(to: &mut Vec<u8>, first: PortId, ports: &[Port]) {
    to.extend(first.to_le_bytes());
    for port in ports {
        let (kind, a, b, c, d) = match port.kind {
            PortKind::Value(n) => (0u8, n as u32, 0, 0, 0),
            PortKind::Total(n) => (1, n as u32, 0, 0, 0),
            PortKind::Event => (2, 0, 0, 0, 0),
            PortKind::Message => (3, 0, 0, 0, 0),
            PortKind::Frame { element, shape: [x, y, z] } => (4, element as u32, x, y, z),
            PortKind::Audio { rate, channels } => (5, rate, channels as u32, 0, 0),
        };
        to.extend([kind, port.out as u8]);
        for n in [a, b, c, d] {
            to.extend(n.to_le_bytes());
        }
        write_text(to, &port.name);
    }
}

fn length(what: &What) -> usize {
    4 + match what {
        What::Value(v) => 4 * v.len(),
        What::Total(t) => 4 * t.len(),
        What::Event(_) => 4,
        What::Message(b) => 4 + b.len(),
    }
}

/// How many of `changes`, from the first, one message holds, and the time its header says: the
/// earliest of theirs.
pub fn fits<'a>(changes: impl Iterator<Item = &'a Change>) -> (usize, Micros) {
    let (mut n, mut bytes, mut from, mut to) = (0, 0, Micros::MAX, 0);
    for change in changes {
        let (a, b) = (from.min(change.at), to.max(change.at));
        bytes += length(&change.what);
        if n > 0 && (bytes > FULL || b - a > SPAN) {
            break;
        }
        (from, to, n) = (a, b, n + 1);
    }
    (n, from)
}

/// `changes`, none of them before `from`.
pub fn write_changes(to: &mut Vec<u8>, from: Micros, changes: &[Change]) {
    for change in changes {
        to.extend(change.port.to_le_bytes());
        to.extend((((change.at - from) / TICK) as u16).to_le_bytes());
        match &change.what {
            What::Value(v) => v.iter().for_each(|x| to.extend(x.to_le_bytes())),
            What::Total(t) => t.iter().for_each(|x| to.extend(x.to_le_bytes())),
            // how hard; held has its sign bit set, and up is no number
            What::Event(Press::Up) => to.extend(f32::NAN.to_le_bytes()),
            What::Event(Press::Down(v)) => to.extend(v.max(0.0).abs().to_le_bytes()),
            What::Event(Press::Held(v)) => to.extend((-v.max(0.0).abs()).to_le_bytes()),
            What::Message(b) => {
                to.extend((b.len() as u32).to_le_bytes());
                to.extend(b);
            }
        }
    }
}

// ---- reading ----

pub(crate) struct Read<'a>(pub(crate) &'a [u8]);

impl<'a> Read<'a> {
    fn bytes(&mut self, n: usize) -> Result<&'a [u8], Bad> {
        if n > self.0.len() {
            return Err(Bad);
        }
        let (got, rest) = self.0.split_at(n);
        self.0 = rest;
        Ok(got)
    }

    fn array<const N: usize>(&mut self) -> Result<[u8; N], Bad> {
        Ok(self.bytes(N)?.try_into().expect("as many as asked for"))
    }

    pub(crate) fn u8(&mut self) -> Result<u8, Bad> {
        Ok(self.array::<1>()?[0])
    }

    pub(crate) fn u16(&mut self) -> Result<u16, Bad> {
        Ok(u16::from_le_bytes(self.array()?))
    }

    pub(crate) fn u32(&mut self) -> Result<u32, Bad> {
        Ok(u32::from_le_bytes(self.array()?))
    }

    pub(crate) fn u64(&mut self) -> Result<u64, Bad> {
        Ok(u64::from_le_bytes(self.array()?))
    }

    fn f32(&mut self) -> Result<f32, Bad> {
        Ok(f32::from_le_bytes(self.array()?))
    }

    fn text(&mut self) -> Result<String, Bad> {
        let n = self.u16()? as usize;
        Ok(std::str::from_utf8(self.bytes(n)?).map_err(|_| Bad)?.into())
    }

    fn taken(&mut self) -> Result<Taken, Bad> {
        let some = self.u8()? != 0;
        let taken = (self.u32()?, self.u32()?);
        Ok(some.then_some(taken))
    }

    pub(crate) fn end<T>(self, got: T) -> Result<T, Bad> {
        if self.0.is_empty() { Ok(got) } else { Err(Bad) }
    }
}

/// Is this one of these messages? Not one is a JSON text, whose first byte is none of `Kind`'s.
pub fn ours(message: &[u8]) -> bool {
    message.first().is_some_and(|&b| Kind::read(b).is_some())
}

/// The header, and what follows it.
pub fn read(message: &[u8]) -> Result<(Header, &[u8]), Bad> {
    let mut r = Read(message);
    let kind = Kind::read(r.u8()?).ok_or(Bad)?;
    let flags = r.u8()?;
    let mut time = [0; 8];
    time[..6].copy_from_slice(r.bytes(6)?);
    let (at, epoch, seq) = (u64::from_le_bytes(time), r.u32()?, r.u32()?);
    let ack = if flags & ACK != 0 { Some(r.u32()?) } else { None };
    Ok((Header { kind, at, epoch, seq, ack, again: flags & AGAIN != 0 }, r.0))
}

pub fn read_hello(body: &[u8]) -> Result<Hello, Bad> {
    let mut r = Read(body);
    let (taken, name, token) = (r.taken()?, r.text()?, r.text()?);
    r.end(Hello { name, token, taken })
}

pub fn read_welcome(body: &[u8]) -> Result<Welcome, Bad> {
    let mut r = Read(body);
    let got = Welcome { taken: r.taken()?, asked: r.u64()?, reached: r.u64()? };
    r.end(got)
}

pub fn read_pong(body: &[u8]) -> Result<(Micros, Micros), Bad> {
    let mut r = Read(body);
    let got = (r.u64()?, r.u64()?);
    r.end(got)
}

pub fn read_ports(body: &[u8]) -> Result<(PortId, Vec<Port>), Bad> {
    let mut r = Read(body);
    let first = r.u16()?;
    let mut ports = Vec::new();
    while !r.0.is_empty() {
        let (kind, out) = (r.u8()?, r.u8()? != 0);
        let (a, b, c, d) = (r.u32()?, r.u32()?, r.u32()?, r.u32()?);
        let few = |n: u32| u16::try_from(n).map_err(|_| Bad);
        let kind = match kind {
            0 => PortKind::Value(few(a)?),
            1 => PortKind::Total(few(a)?),
            2 => PortKind::Event,
            3 => PortKind::Message,
            4 => {
                let elements = [Element::U8, Element::U16, Element::F32];
                PortKind::Frame { element: *elements.get(a as usize).ok_or(Bad)?, shape: [b, c, d] }
            }
            5 => PortKind::Audio { rate: a, channels: few(b)? },
            _ => return Err(Bad),
        };
        ports.push(Port { name: r.text()?, kind, out });
    }
    if first as usize + ports.len() > PortId::MAX as usize + 1 {
        return Err(Bad);
    }
    Ok((first, ports))
}

/// The changes after a header that says `from`, on these `ports`.
pub fn read_changes(body: &[u8], from: Micros, ports: &[Port]) -> Result<Vec<Change>, Bad> {
    let mut r = Read(body);
    let mut got = Vec::new();
    while !r.0.is_empty() {
        let port = r.u16()?;
        let at = from + r.u16()? as Micros * TICK;
        let what = match ports.get(port as usize).ok_or(Bad)?.signal().0 {
            PortKind::Value(n) => {
                What::Value((0..n).map(|_| r.f32()).collect::<Result<_, _>>()?)
            }
            PortKind::Total(n) => {
                What::Total((0..n).map(|_| r.u32().map(|x| x as i32)).collect::<Result<_, _>>()?)
            }
            PortKind::Event => What::Event(match r.f32()? {
                v if v.is_nan() => Press::Up,
                v if v.is_sign_negative() => Press::Held(-v),
                v => Press::Down(v),
            }),
            PortKind::Message => {
                let n = r.u32()? as usize;
                What::Message(r.bytes(n)?.into())
            }
            PortKind::Frame { .. } | PortKind::Audio { .. } => return Err(Bad),
        };
        got.push(Change { port, at, what });
    }
    Ok(got)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn header(kind: Kind) -> Header {
        Header { kind, at: 0x1234_5678_9abc, epoch: 0xdead_beef, seq: 7, ack: None, again: false }
    }

    fn ports() -> Vec<Port> {
        vec![
            Port::new("knob/1", Kind2::Value(1)), Port::new("hand", Kind2::Value(3)),
            Port::new("jog", Kind2::Total(2)), Port::new("pad/1", Kind2::Event),
            Port::new("commands", Kind2::Message), Port::new("light/1", Kind2::Value(1)).out(),
            Port::new("depth", Kind2::Frame { element: Element::U16, shape: [480, 640, 1] }),
            Port::new("mic é", Kind2::Audio { rate: 48_000, channels: 18 }),
        ]
    }
    use PortKind as Kind2;

    fn changes() -> Vec<Change> {
        let one = |port, at, what| Change { port, at, what };
        vec![
            one(0, 1_000, What::Value([0.42].into())), one(1, 1_200, What::Value([1.0, -2.0, f32::MAX].into())),
            one(2, 900, What::Total([i32::MIN, 5].into())), one(3, 1_300, What::Event(Press::Down(0.0))),
            one(3, 1_400, What::Event(Press::Up)), one(3, 1_500, What::Event(Press::Held(0.8))),
            one(3, 1_600, What::Event(Press::Held(0.0))),
            one(4, 1_700, What::Message(b"{}".to_vec())), one(4, 1_800, What::Message(vec![])),
        ]
    }

    #[test]
    fn a_knobs_change_is_24_bytes() {
        let knob = &changes()[..1];
        let (n, from) = fits(knob.iter());
        let mut m = header(Kind::Changes).write();
        write_changes(&mut m, from, knob);
        assert_eq!((n, m.len()), (1, 24));
    }

    #[test]
    fn every_message_reads_back_as_written() {
        for (ack, again) in [(None, false), (Some(9), true)] {
            let h = Header { ack, again, ..header(Kind::Ping) };
            assert_eq!(read(&h.write()), Ok((h, &[][..])));
        }
        let mut b = Vec::new();
        let hello = Hello { name: "apc40".into(), token: "f00".into(), taken: Some((3, 4)) };
        write_hello(&mut b, &hello);
        assert_eq!(read_hello(&b), Ok(hello));
        let mut b = Vec::new();
        let welcome = Welcome { taken: None, asked: 5, reached: 6 };
        write_welcome(&mut b, &welcome);
        assert_eq!(read_welcome(&b), Ok(welcome));
        let mut b = Vec::new();
        write_pong(&mut b, 1, 2);
        assert_eq!(read_pong(&b), Ok((1, 2)));
        let mut b = Vec::new();
        write_ports(&mut b, 3, &ports());
        assert_eq!(read_ports(&b), Ok((3, ports())));
        let mut b = Vec::new();
        let (n, from) = fits(changes().iter());
        write_changes(&mut b, from, &changes());
        assert_eq!((n, from), (9, 900));
        assert_eq!(read_changes(&b, from, &ports()), Ok(changes()));
    }

    #[test]
    fn a_message_closes_when_it_is_full_or_too_long_in_time() {
        let at = |at| Change { port: 0, at, what: What::Value([0.0].into()) };
        let day = [at(0), at(SPAN), at(SPAN + 1)];
        assert_eq!(fits(day.iter()).0, 2);
        assert_eq!(fits([at(SPAN + 1), at(0)].iter()).0, 1);
        let big = |n| Change { port: 4, at: 0, what: What::Message(vec![0; n]) };
        assert_eq!(fits([big(10 * FULL), big(1)].iter()).0, 1);
        assert_eq!(fits([big(FULL / 2), big(FULL / 4), big(FULL / 2)].iter()).0, 2);
        assert_eq!(fits([].iter()).0, 0);
    }

    #[test]
    fn a_message_cut_short_or_scrambled_is_refused_and_never_a_panic() {
        let mut whole = Vec::new();
        write_changes(&mut whole, 900, &changes());
        let ends: Vec<usize> = (0..=changes().len())
            .map(|n| changes()[..n].iter().map(|c| length(&c.what)).sum()).collect();
        for n in 0..whole.len() {
            assert_eq!(read_changes(&whole[..n], 0, &ports()).is_ok(), ends.contains(&n), "cut at {n}");
        }
        let mut random = 1u64;
        for _ in 0..200_000 {
            let mut b = [0u8; 40];
            for x in &mut b {
                random = random.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
                *x = (random >> 56) as u8 % if random >> 40 & 1 == 0 { 9 } else { 255 };
            }
            if let Ok((_, body)) = read(&b) {
                let _ = (read_hello(body), read_welcome(body), read_pong(body), read_ports(body));
                let _ = read_changes(body, 0, &ports());
            }
        }
    }
}
