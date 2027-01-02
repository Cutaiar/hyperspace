//! The C interface, which `hyperspace/channelnative.py` loads. Python is known here alone.
//!
//! The functions of the engine's end start with `hc_` and take the intake `hc_open` made; those of
//! a source's start with `hs_` and take the source `hs_connect` made. A count or 0 is returned, `FAILED` for a fault
//! in here, which never crosses as a panic and whose words `hc_why` says, and `REFUSED` for
//! arguments that can't be worked on. None of them ever waits for a socket but `reach`, `hc_afar`, `hs_pair` and
//! `hc_close`, and none takes the interpreter's lock.

use std::cell::RefCell;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice::from_raw_parts;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use crate::bulk::{Held, Shelf};
use crate::intake::{self, Intake};
use crate::link::{Keys, Limits};
use crate::pair::{self, Card};
use crate::port::{Element, Kind, Port};
use crate::signals::{Got, Heard, Refused};
use crate::source::Source;
use crate::{now, Micros};

/// Moved with any change to a signature or a struct here (`channelnative.ABI`).
pub const ABI: i32 = 5;
pub const FAILED: i64 = -1;
pub const REFUSED: i64 = -2;

thread_local! {
    static WHY: RefCell<String> = const { RefCell::new(String::new()) };
}

pub struct Handle {
    intake: Intake,
    /// What the last `hc_take` handed over, end to end, and where each part ends.
    bytes: Vec<u8>,
    ends: Vec<u64>,
}

/// What `hc_take` hands over: `bytes` holds, end to end, each request's client and message, each
/// message fed, each client gone, each source that changed and how it stands (`standing`), and each
/// source that said something and what (`said`); `ends` says where each ends. They stay until the
/// next.
#[repr(C)]
pub struct Taken {
    bytes: *const u8,
    ends: *const u64,
    requests: u64,
    fed: u64,
    gone: u64,
    sources: u64,
    heard: u64,
    not_sent: u64,
}

fn guard(f: impl FnOnce() -> Option<Result<i64, String>>) -> i64 {
    let why = match catch_unwind(AssertUnwindSafe(f)) {
        Ok(None) => return REFUSED,
        Ok(Some(Ok(n))) => return n,
        Ok(Some(Err(why))) => why,
        Err(_) => "it failed: the message is on stderr".into(),
    };
    WHY.with_borrow_mut(|w| *w = why);
    FAILED
}

/// # Safety
/// `at` holds `n` bytes, or `n` is 0.
unsafe fn slice<'a>(at: *const u8, n: usize) -> Option<&'a [u8]> {
    if n == 0 {
        Some(&[])
    } else {
        (!at.is_null()).then(|| from_raw_parts(at, n))
    }
}

#[no_mangle]
pub extern "C" fn hc_abi() -> i32 {
    ABI
}

/// The time now on the clock that what is heard is timed by, in microseconds.
#[no_mangle]
pub extern "C" fn hc_now() -> i64 {
    crate::now() as i64
}

/// The words of this thread's last `FAILED`: at most `n` bytes into `to`, and how many there are.
///
/// # Safety
/// `to` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hc_why(to: *mut u8, n: usize) -> i64 {
    WHY.with_borrow(|w| {
        std::ptr::copy_nonoverlapping(w.as_ptr(), to, n.min(w.len()));
        w.len() as i64
    })
}

/// Open a door on four addresses, one a line (`Door::open`'s order), into `*to`.
///
/// # Safety
/// `addresses` holds `n` bytes, `limits` and `to` are what they say.
#[no_mangle]
pub unsafe extern "C" fn hc_open(addresses: *const u8, n: usize, limits: *const Limits, to: *mut *mut Handle) -> i64 {
    guard(|| {
        let text = std::str::from_utf8(slice(addresses, n)?).ok()?;
        let addresses: [&str; 4] = text.split('\n').collect::<Vec<_>>().try_into().ok()?;
        let (limits, to) = (limits.as_ref()?, to.as_mut()?);
        Some(Intake::open(addresses, limits).map(|intake| {
            *to = Box::into_raw(Box::new(Handle { intake, bytes: vec![], ends: vec![] }));
            0
        }))
    })
}

/// Where the door's sockets are, one a line: at most `n` bytes into `to`, and how many there are.
///
/// # Safety
/// `h` is open and `to` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hc_at(h: *const Handle, to: *mut u8, n: usize) -> i64 {
    guard(|| {
        let at = h.as_ref()?.intake.at.join("\n");
        std::ptr::copy_nonoverlapping(at.as_ptr(), to, n.min(at.len()));
        Some(Ok(at.len() as i64))
    })
}

/// Send what was given, close the sockets and free the intake: `h` is not to be used again.
///
/// # Safety
/// `h` is open, and nothing else uses it.
#[no_mangle]
pub unsafe extern "C" fn hc_close(h: *mut Handle) -> i64 {
    guard(|| {
        if h.is_null() {
            return None;
        }
        drop(Box::from_raw(h));
        Some(Ok(0))
    })
}

/// `Intake::take`.
///
/// # Safety
/// `h` is open, and no other call that takes is running; `to` is a `Taken`.
#[no_mangle]
pub unsafe extern "C" fn hc_take(h: *mut Handle, requests: usize, fed: usize, to: *mut Taken) -> i64 {
    guard(|| {
        let (h, to) = (h.as_mut()?, to.as_mut()?);
        Some(h.intake.take(requests, fed).map(|got| {
            h.bytes.clear();
            h.ends.clear();
            let requests = got.requests.iter().flat_map(|(whose, bytes)| [whose, bytes]);
            for part in requests.chain(&got.fed).chain(&got.gone) {
                h.bytes.extend_from_slice(part);
                h.ends.push(h.bytes.len() as u64);
            }
            let sources = got.sources.iter().map(|(whose, s)| (whose, standing(s)));
            for (whose, what) in sources.chain(got.heard.iter().map(|(whose, got)| (whose, said(got)))) {
                for part in [&whose[..], &what[..]] {
                    h.bytes.extend_from_slice(part);
                    h.ends.push(h.bytes.len() as u64);
                }
            }
            *to = Taken {
                bytes: h.bytes.as_ptr(), ends: h.ends.as_ptr(), requests: got.requests.len() as u64,
                fed: got.fed.len() as u64, gone: got.gone.len() as u64,
                sources: got.sources.len() as u64, heard: got.heard.len() as u64, not_sent: got.not_sent,
            };
            h.ends.len() as i64
        }))
    })
}

/// `Intake::waiting`: the requests, or with `fed` the messages fed.
///
/// # Safety
/// `h` is open.
#[no_mangle]
pub unsafe extern "C" fn hc_waiting(h: *const Handle, fed: i32) -> i64 {
    guard(|| {
        let (requests, messages) = h.as_ref()?.intake.waiting();
        Some(Ok(if fed != 0 { messages } else { requests } as i64))
    })
}

/// `Intake::answer`, `reach`, `event`, `feed`, `forget`, `set`, `say` and `apart`, by `how` from 0. The
/// client, topic or source is `to`'s, where there is one. `reach` returns 1 when the client is
/// there. The bytes of `set` and `say` start with the port, 2 bytes; a value's numbers are `f32`s.
///
/// # Safety
/// `h` is open, `to` holds `n` bytes and `bytes` `len`.
#[no_mangle]
pub unsafe extern "C" fn hc_send(h: *const Handle, how: i32, to: *const u8, n: usize, bytes: *const u8, len: usize) -> i64 {
    guard(|| {
        let intake = &h.as_ref()?.intake;
        let (to, bytes) = (slice(to, n)?, slice(bytes, len)?);
        match how {
            0 => intake.answer(to, bytes),
            1 => return Some(Ok(intake.reach(to, bytes) as i64)),
            2 => intake.event(bytes),
            3 => intake.feed(to, bytes),
            4 => intake.forget(to),
            5 | 6 => {
                let (port, rest) = bytes.split_first_chunk::<2>()?;
                let port = u16::from_ne_bytes(*port);
                if how == 5 { intake.set(to, port, &numbers(rest)?) } else { intake.say(to, port, rest) }
            }
            7 => intake.apart(),
            _ => return None,
        }
        Some(Ok(0))
    })
}

/// Let in the sources that say one of the tokens in `tokens`, one a line.
///
/// # Safety
/// `h` is open and `tokens` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hc_admit(h: *const Handle, tokens: *const u8, n: usize) -> i64 {
    guard(|| {
        let text = std::str::from_utf8(slice(tokens, n)?).ok()?;
        h.as_ref()?.intake.admit(text.lines().filter(|t| !t.is_empty()).map(Into::into).collect());
        Some(Ok(0))
    })
}

/// At most `n` bytes of `words` into `to`, and how many there are.
///
/// # Safety
/// `to` holds `n` bytes.
unsafe fn write(words: &str, to: *mut u8, n: usize) -> i64 {
    std::ptr::copy_nonoverlapping(words.as_ptr(), to, n.min(words.len()));
    words.len() as i64
}

/// A machine, as a line: its key, a space, its name.
fn card(line: &str) -> Option<Card> {
    let (key, name) = line.split_once(' ')?;
    Some(Card { key: key.into(), name: name.into() })
}

/// A new pair of keys, public and secret, a line each: at most `n` bytes into `to`, and how many
/// there are.
///
/// # Safety
/// `to` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hc_keys(to: *mut u8, n: usize) -> i64 {
    guard(|| Some(Keys::new().map(|k| write(&format!("{}\n{}", k.public, k.secret), to, n)).map_err(|e| e.to_string())))
}

/// What concerns other machines, by `how` from 0: `Intake::listen` (the address and the secret key,
/// a line each, or nothing), `admit_machines` (a `card` a line), `pair` (the address, the code and
/// this machine's `card`, a line each, or nothing) and `pairing`. What it says goes into `to`, at most
/// `most` bytes, and how many there are is returned: where a door came to be; of `pairing` whether
/// the code is good (1 or 0), how many wrong ones were tried, and the guest's `card`, a line each.
///
/// # Safety
/// `h` is open, `words` holds `n` bytes and `to` holds `most`.
#[no_mangle]
pub unsafe extern "C" fn hc_afar(h: *const Handle, how: i32, words: *const u8, n: usize, to: *mut u8, most: usize) -> i64 {
    guard(|| {
        let (intake, text) = (&h.as_ref()?.intake, std::str::from_utf8(slice(words, n)?).ok()?);
        let mut lines = text.lines();
        let said = match how {
            0 if text.is_empty() => intake.listen(None),
            0 => intake.listen(Some((lines.next()?, lines.next()?))),
            1 => {
                intake.admit_machines(lines.map(card).collect::<Option<_>>()?);
                Ok(String::new())
            }
            2 if text.is_empty() => intake.pair(None),
            2 => intake.pair(Some((lines.next()?, lines.next()?, card(lines.next()?)?))),
            3 => {
                let p = intake.pairing();
                let guest = p.guest.map_or_else(String::new, |c| format!("{} {}", c.key, c.name));
                Ok(format!("{}\n{}\n{guest}", p.open as u8, p.wrong))
            }
            _ => return None,
        };
        Some(said.map(|s| write(&s, to, most)))
    })
}

/// Pair with the engine at an address that shows a code: the address, the code and this machine's
/// `card`, a line each. Its `card` goes into `to`, at most `most` bytes. Waits for it.
///
/// # Safety
/// `words` holds `n` bytes and `to` holds `most`.
#[no_mangle]
pub unsafe extern "C" fn hs_pair(words: *const u8, n: usize, to: *mut u8, most: usize) -> i64 {
    guard(|| {
        let text = std::str::from_utf8(slice(words, n)?).ok()?;
        let [address, code, me]: [&str; 3] = text.split('\n').collect::<Vec<_>>().try_into().ok()?;
        Some(pair::with(address, code, card(me)?).map(|c| write(&format!("{} {}", c.key, c.name), to, most)))
    })
}

// ---- what crosses for a source: this machine's own byte order ----

/// `f32`s that lie anywhere.
fn numbers(bytes: &[u8]) -> Option<Vec<f32>> {
    let (all, rest) = bytes.as_chunks::<4>();
    rest.is_empty().then(|| all.iter().map(|b| f32::from_ne_bytes(*b)).collect())
}

/// A kind's number and how many numbers it has; then, of pictures, what each element is (by
/// `ELEMENTS`) and the shape, and of sound the rate.
fn kind(k: &Kind) -> (u8, u16, [u32; 4]) {
    match *k {
        Kind::Value(n) => (0, n, [0; 4]),
        Kind::Total(n) => (1, n, [0; 4]),
        Kind::Event => (2, 0, [0; 4]),
        Kind::Message => (3, 0, [0; 4]),
        Kind::Frame { element, shape: [x, y, z] } => (4, 0, [element as u32, x, y, z]),
        Kind::Audio { rate, channels } => (5, channels, [rate, 0, 0, 0]),
    }
}

const ELEMENTS: [Element; 3] = [Element::U8, Element::U16, Element::F32];

/// A source: whether it is open (1 byte), its name, its machine's, then each port: its kind and whether it goes
/// out (a byte each), how many numbers (2 bytes), the rest of its kind (4 times 4), its name. A name has its length before it, 2 bytes.
fn standing(s: &intake::Source) -> Vec<u8> {
    let name = |to: &mut Vec<u8>, name: &str| {
        to.extend((name.len() as u16).to_ne_bytes());
        to.extend(name.as_bytes());
    };
    let mut to = vec![s.open as u8];
    name(&mut to, &s.name);
    name(&mut to, &s.machine);
    for port in &s.ports {
        let (k, n, more) = kind(&port.kind);
        to.extend([k, port.out as u8]);
        to.extend(n.to_ne_bytes());
        more.iter().for_each(|x| to.extend(x.to_ne_bytes()));
        name(&mut to, &port.name);
    }
    to
}

/// Things heard, one after another: when (8 bytes), the port (2), what (1: a value, one standing,
/// moves, down, up, held, a message), a byte of nothing, how many bytes follow (4), and those.
fn said(got: &[Got]) -> Vec<u8> {
    let mut to = Vec::with_capacity(got.len() * 20);
    for g in got {
        let floats = |v: &[f32]| v.iter().flat_map(|x| x.to_ne_bytes()).collect::<Vec<u8>>();
        let (what, bytes) = match &g.heard {
            Heard::Value { value, standing } => (*standing as u8, floats(value)),
            Heard::Moved(by) => (2, by.iter().flat_map(|x| x.to_ne_bytes()).collect()),
            Heard::Down(v) => (3, floats(&[*v])),
            Heard::Up => (4, vec![]),
            Heard::Held(v) => (5, floats(&[*v])),
            Heard::Message(b) => (6, b.clone()),
        };
        to.extend(g.at.to_ne_bytes());
        to.extend(g.port.to_ne_bytes());
        to.extend([what, 0]);
        to.extend((bytes.len() as u32).to_ne_bytes());
        to.extend(bytes);
    }
    to
}

// ---- pictures and sound, as the engine reads them ----

/// One that was taken: its bytes stay where they are until `hc_release` is given `held`.
#[repr(C)]
pub struct Read {
    held: *mut Held,
    bytes: *const u8,
    len: u64,
    /// How long ago it was made, µs.
    age: u64,
    missed: u64,
}

/// The intake's shelf, into `*to`. It may be used from any thread, and after the intake is closed.
///
/// # Safety
/// `h` is open and `to` is a pointer's place.
#[no_mangle]
pub unsafe extern "C" fn hc_shelf(h: *const Handle, to: *mut *mut Arc<Shelf>) -> i64 {
    guard(|| {
        let (h, to) = (h.as_ref()?, to.as_mut()?);
        *to = Box::into_raw(Box::new(h.intake.shelf.clone()));
        Some(Ok(0))
    })
}

/// Take the newest picture of port `port` of the source `whose`, or with `sound` all its sound,
/// into `*to`, waiting at most `ms` for one: 1, or 0 when there is none.
///
/// # Safety
/// `shelf` is one `hc_shelf` made, `whose` holds `n` bytes and `to` is a `Read`.
#[no_mangle]
pub unsafe extern "C" fn hc_read(shelf: *const Arc<Shelf>, whose: *const u8, n: usize, port: u16, sound: i32, ms: u32,
                                 to: *mut Read) -> i64 {
    guard(|| {
        let (shelf, whose, to) = (shelf.as_ref()?, slice(whose, n)?, to.as_mut()?);
        let wait = Duration::from_millis(ms as u64);
        let got = if sound != 0 { shelf.sound(whose, port, wait) } else { shelf.picture(whose, port, wait) };
        let Some(held) = got else { return Some(Ok(0)) };
        let (bytes, len) = (held.as_ptr(), held.len() as u64);
        let (age, missed) = (now().saturating_sub(held.at), held.missed);
        *to = Read { held: Box::into_raw(Box::new(held)), bytes, len, age, missed };
        Some(Ok(1))
    })
}

/// Let go of what `hc_read` took, or with `shelf` of what `hc_shelf` made.
///
/// # Safety
/// `it` is one of those, not let go of yet, and nothing uses it.
#[no_mangle]
pub unsafe extern "C" fn hc_release(it: *mut u8, shelf: i32) -> i64 {
    guard(|| {
        if it.is_null() {
            return None;
        }
        if shelf != 0 { drop(Box::from_raw(it.cast::<Arc<Shelf>>())) } else { drop(Box::from_raw(it.cast::<Held>())) }
        Some(Ok(0))
    })
}

// ---- a source ----

pub struct SourceHandle {
    source: Source,
    said: Mutex<Vec<u8>>,
}

/// `Source::connect`, into `*to`: the address, the name and the token, one a line. Or `Source::afar`:
/// the address, the name, the engine's public key and this machine's public and secret ones.
///
/// # Safety
/// `words` holds `n` bytes and `to` is a pointer's place.
#[no_mangle]
pub unsafe extern "C" fn hs_connect(words: *const u8, n: usize, to: *mut *mut SourceHandle) -> i64 {
    guard(|| {
        let text = std::str::from_utf8(slice(words, n)?).ok()?;
        let source = match text.split('\n').collect::<Vec<_>>()[..] {
            [address, name, token] => Source::connect(address, name, token),
            [address, name, engine, public, secret] => {
                Source::afar(address, name, engine, Keys { public: public.into(), secret: secret.into() })
            }
            _ => return None,
        };
        let to = to.as_mut()?;
        Some(source.map(|source| {
            *to = Box::into_raw(Box::new(SourceHandle { source, said: Mutex::default() }));
            0
        }))
    })
}

/// Declare a port, by `kind`'s numbers: its own number, returned.
///
/// # Safety
/// `h` is open, `more` holds 4 numbers and `name` `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hs_port(h: *const SourceHandle, kind: i32, width: u16, out: i32, more: *const [u32; 4],
                                 name: *const u8, n: usize) -> i64 {
    guard(|| {
        let name = std::str::from_utf8(slice(name, n)?).ok()?;
        let &[a, x, y, z] = more.as_ref()?;
        let kind = match kind {
            0 => Kind::Value(width),
            1 => Kind::Total(width),
            2 => Kind::Event,
            3 => Kind::Message,
            4 if out == 0 => Kind::Frame { element: *ELEMENTS.get(a as usize)?, shape: [x, y, z] },
            5 if out == 0 && width > 0 && a > 0 => Kind::Audio { rate: a, channels: width },
            _ => return None,
        };
        let port = Port::new(name, kind);
        Some(Ok(h.as_ref()?.source.port(if out != 0 { port.out() } else { port }) as i64))
    })
}

/// `Source::set`, `add`, `down`, `up` and `say`, by `how` from 0. 0, or 1 when it was not taken: so
/// much waits already that nothing more is kept.
///
/// # Safety
/// `h` is open and `bytes` holds `n`.
#[no_mangle]
pub unsafe extern "C" fn hs_send(h: *const SourceHandle, how: i32, port: u16, bytes: *const u8, n: usize) -> i64 {
    guard(|| {
        let (s, bytes) = (&h.as_ref()?.source, slice(bytes, n)?);
        let said = match how {
            0 => s.set(port, &numbers(bytes)?),
            1 => {
                let (all, rest) = bytes.as_chunks::<4>();
                s.add(port, &rest.is_empty().then(|| all.iter().map(|b| i32::from_ne_bytes(*b)).collect::<Vec<_>>())?)
            }
            2 => s.down(port, *numbers(bytes)?.first()?),
            3 => s.up(port),
            4 => s.say(port, bytes.into()),
            _ => return None,
        };
        match said {
            Ok(()) => Some(Ok(0)),
            Err(Refused::Full) => Some(Ok(1)),
            Err(Refused::Port) => None,
        }
    })
}

/// What the engine has said since, as `said` writes it: how many bytes, at `*at` until the next.
///
/// # Safety
/// `h` is open, and no other call of this one is running; `at` is a pointer's place.
#[no_mangle]
pub unsafe extern "C" fn hs_received(h: *const SourceHandle, at: *mut *const u8) -> i64 {
    guard(|| {
        let (h, at) = (h.as_ref()?, at.as_mut()?);
        let mut kept = h.said.lock().unwrap_or_else(|e| e.into_inner());
        *kept = said(&h.source.received());
        *at = kept.as_ptr();
        Some(Ok(kept.len() as i64))
    })
}

/// 1 while the engine answers.
///
/// # Safety
/// `h` is open.
#[no_mangle]
pub unsafe extern "C" fn hs_answered(h: *const SourceHandle) -> i64 {
    guard(|| Some(Ok(h.as_ref()?.source.answered() as i64)))
}

/// How often the engine wants port `port` of pictures or sound, in a thousand seconds; 0, not now.
///
/// # Safety
/// `h` is open.
#[no_mangle]
pub unsafe extern "C" fn hs_wanted(h: *const SourceHandle, port: u16) -> i64 {
    guard(|| Some(Ok((h.as_ref()?.source.wanted(port) as f64 * 1000.0).ceil() as i64)))
}

/// Send the picture of `n` bytes at `bytes`, made `age` µs ago: 1 when it goes, 0 when it is not
/// wanted now.
///
/// # Safety
/// `h` is open and `bytes` holds `n` bytes.
#[no_mangle]
pub unsafe extern "C" fn hs_picture(h: *const SourceHandle, port: u16, bytes: *const u8, n: usize, age: u64) -> i64 {
    guard(|| {
        let (source, bytes) = (&h.as_ref()?.source, slice(bytes, n)?);
        let mut slot = match source.picture(port) {
            Ok(Some(slot)) => slot,
            Ok(None) => return Some(Ok(0)),
            Err(why) => return Some(Err(why)),
        };
        if slot.len() != n {
            return None;
        }
        slot.copy_from_slice(bytes);
        slot.send(ago(age));
        Some(Ok(1))
    })
}

/// Sound that goes on from the last, `n` numbers, its first sample made `age` µs ago.
///
/// # Safety
/// `h` is open and `samples` holds `n` `f32`s, aligned.
#[no_mangle]
pub unsafe extern "C" fn hs_sound(h: *const SourceHandle, port: u16, samples: *const f32, n: usize, age: u64) -> i64 {
    guard(|| {
        if samples.is_null() || !samples.is_aligned() {
            return None;
        }
        h.as_ref()?.source.sound(port, from_raw_parts(samples, n), ago(age)).ok().map(|_| Ok(0))
    })
}

fn ago(age: u64) -> Micros {
    now().saturating_sub(age)
}

/// Pictures and blocks of sound given up since the source began.
///
/// # Safety
/// `h` is open.
#[no_mangle]
pub unsafe extern "C" fn hs_given_up(h: *const SourceHandle) -> i64 {
    guard(|| Some(Ok(h.as_ref()?.source.given_up() as i64)))
}

/// Close the connection and free the source: `h` is not to be used again.
///
/// # Safety
/// `h` is open, and nothing else uses it.
#[no_mangle]
pub unsafe extern "C" fn hs_close(h: *mut SourceHandle) -> i64 {
    guard(|| {
        if h.is_null() {
            return None;
        }
        drop(Box::from_raw(h));
        Some(Ok(0))
    })
}
