//! The sockets. ZeroMQ is known here alone.
//!
//! The engine's end is a **door** of four sockets, each on an address of its own:
//!
//! - `requests` (ROUTER): what each client sends and is answered. A client that is gone, or whose
//!   queue is full, is known as it is answered (`Reached`).
//! - `events` (PUB): what every client hears.
//! - `feeds` (XPUB): a topic for each client. It says who joins a topic, and refuses a message a
//!   full queue would otherwise drop unsaid.
//! - `fed` (PULL): what clients feed as fast as it moves.
//!
//! Every socket is used by one thread. Another wakes it through a `Bell`.

use std::ffi::c_int;

use zmq::{Context, PollEvents, Socket, SocketType, DONTWAIT, POLLIN};

/// How much each socket holds and how long a silent client is waited for: the caller's numbers.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Limits {
    pub event_hwm: i32,
    pub feed_hwm: i32,
    pub fed_hwm: i32,
    pub heartbeat_ms: i32,
    pub heartbeat_timeout_ms: i32,
    pub most_request: i64,
    pub most_fed: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Reached {
    Sent,
    Full,
    Gone,
}

pub struct Door {
    requests: Socket,
    events: Socket,
    feeds: Socket,
    fed: Socket,
    bell: Socket,
}

/// Wakes the thread that waits at a door. For one thread at a time.
pub struct Bell(Socket);

impl Bell {
    pub fn ring(&self) {
        let _ = self.0.send(&b""[..], DONTWAIT);      // (full: it is ringing already)
    }
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Ready {
    pub requests: bool,
    pub joins: bool,
    pub fed: bool,
}

const BELL: &str = "inproc://bell";

impl Door {
    /// A door on `addresses` (requests, events, feeds, fed), where each came to be, and its bell.
    pub fn open(addresses: [&str; 4], limits: &Limits) -> Result<(Door, Bell, [String; 4]), zmq::Error> {
        let ctx = Context::new();
        let socket = |kind| -> Result<Socket, zmq::Error> {
            let s = ctx.socket(kind)?;
            s.set_linger(0)?;
            Ok(s)
        };
        let requests = socket(SocketType::ROUTER)?;
        requests.set_router_mandatory(true)?;
        requests.set_router_handover(true)?;            // a source whose link broke is itself again
        requests.set_maxmsgsize(limits.most_request)?;
        requests.set_heartbeat_ivl(limits.heartbeat_ms)?;
        requests.set_heartbeat_timeout(limits.heartbeat_timeout_ms)?;
        let events = socket(SocketType::PUB)?;
        events.set_sndhwm(limits.event_hwm)?;
        let mut feeds = socket(SocketType::XPUB)?;
        feeds.set_sndhwm(limits.feed_hwm)?;
        feeds.set_xpub_verbose(true)?;
        never_drop(&mut feeds)?;
        let fed = socket(SocketType::PULL)?;
        fed.set_rcvhwm(limits.fed_hwm)?;
        fed.set_maxmsgsize(limits.most_fed)?;

        let mut at: [String; 4] = Default::default();
        for ((s, address), at) in [&requests, &events, &feeds, &fed].into_iter().zip(addresses).zip(&mut at) {
            s.bind(address)?;
            *at = s.get_last_endpoint()?.unwrap_or_default();
        }
        let (bell, rings) = (socket(SocketType::PAIR)?, socket(SocketType::PAIR)?);
        bell.bind(BELL)?;
        rings.connect(BELL)?;
        Ok((Door { requests, events, feeds, fed, bell }, Bell(rings), at))
    }

    /// Wait until something comes, the bell rings or `ms` have passed (-1: however long). What is
    /// not `wanted` is left where it is, and its senders wait once their queues are full.
    pub fn wait(&self, wanted: Ready, ms: i64) -> Result<Ready, zmq::Error> {
        let of = |wanted: bool| if wanted { POLLIN } else { PollEvents::empty() };
        let mut items = [
            self.bell.as_poll_item(POLLIN), self.requests.as_poll_item(of(wanted.requests)),
            self.feeds.as_poll_item(of(wanted.joins)), self.fed.as_poll_item(of(wanted.fed)),
        ];
        match zmq::poll(&mut items, ms) {
            Err(zmq::Error::EINTR) => return Ok(Ready::default()),
            got => got?,
        };
        let [bell, requests, joins, fed] = items.map(|i| i.is_readable());
        if bell {
            while self.bell.recv_bytes(DONTWAIT).is_ok() {}
        }
        Ok(Ready { requests, joins, fed })
    }

    /// The next request that has come: whose, and its bytes. One that is not of one part is passed over.
    pub fn request(&self) -> Option<(Vec<u8>, Vec<u8>)> {
        loop {
            let mut parts = self.requests.recv_multipart(DONTWAIT).ok()?.into_iter();
            if let (Some(whose), Some(bytes), None) = (parts.next(), parts.next(), parts.next()) {
                return Some((whose, bytes));
            }
        }
    }

    /// The next one to join a topic (true) or leave it.
    pub fn join(&self) -> Option<(bool, Vec<u8>)> {
        loop {
            let said = self.feeds.recv_bytes(DONTWAIT).ok()?;
            if let Some((&how @ (0 | 1), topic)) = said.split_first() {
                return Some((how == 1, topic.into()));
            }
        }
    }

    pub fn fed(&self) -> Option<Vec<u8>> {
        self.fed.recv_bytes(DONTWAIT).ok()
    }

    pub fn answer(&self, whose: &[u8], bytes: &[u8]) -> Reached {
        match self.requests.send_multipart([whose, bytes], DONTWAIT) {
            Ok(()) => Reached::Sent,
            Err(zmq::Error::EAGAIN) => Reached::Full,
            Err(_) => Reached::Gone,
        }
    }

    pub fn event(&self, bytes: &[u8]) -> bool {
        self.events.send(bytes, DONTWAIT).is_ok()
    }

    /// `bytes`, the topic first; false when a queue is full, and then it was sent to no one.
    pub fn feed(&self, bytes: &[u8]) -> bool {
        self.feeds.send(bytes, DONTWAIT).is_ok()
    }
}

/// A source's connection to a door's `requests`.
pub struct Line {
    line: Socket,
    bell: Socket,
}

impl Line {
    /// `whose` names this end at the door whatever its link does; it does not start with a 0.
    pub fn open(address: &str, whose: &[u8]) -> Result<(Line, Bell), zmq::Error> {
        let ctx = Context::new();
        let (line, bell, rings) = (ctx.socket(SocketType::DEALER)?, ctx.socket(SocketType::PAIR)?, ctx.socket(SocketType::PAIR)?);
        for s in [&line, &bell, &rings] {
            s.set_linger(0)?;
        }
        line.set_identity(whose)?;
        line.set_sndhwm(1)?;            // what can't go yet waits where it can still be merged
        line.set_immediate(true)?;      // and nothing waits for a link that isn't there
        line.connect(address)?;
        bell.bind(BELL)?;
        rings.connect(BELL)?;
        Ok((Line { line, bell }, Bell(rings)))
    }

    /// Wait until something comes, the bell rings, `ms` have passed or, when that is `wanted`, a
    /// message can go: whether one has come.
    pub fn wait(&self, wanted: bool, ms: i64) -> Result<bool, zmq::Error> {
        let mut items = [
            self.bell.as_poll_item(POLLIN),
            self.line.as_poll_item(if wanted { POLLIN | zmq::POLLOUT } else { POLLIN }),
        ];
        match zmq::poll(&mut items, ms) {
            Err(zmq::Error::EINTR) => return Ok(false),
            got => got?,
        };
        let [bell, line] = items.map(|i| i.is_readable());
        if bell {
            while self.bell.recv_bytes(DONTWAIT).is_ok() {}
        }
        Ok(line)
    }

    pub fn room(&self) -> bool {
        self.line.poll(zmq::POLLOUT, 0).is_ok_and(|n| n > 0)
    }

    pub fn send(&self, bytes: &[u8]) -> bool {
        self.line.send(bytes, DONTWAIT).is_ok()
    }

    pub fn heard(&self) -> Option<Vec<u8>> {
        self.line.recv_bytes(DONTWAIT).ok()
    }
}

/// An XPUB refuses a message that a full queue would drop.
fn never_drop(feeds: &mut Socket) -> Result<(), zmq::Error> {
    let on: c_int = 1;
    // SAFETY: the socket is open, and the option reads one int
    let said = unsafe {
        zmq_sys::zmq_setsockopt(feeds.as_mut_ptr(), zmq_sys::ZMQ_XPUB_NODROP as c_int,
                                (&on as *const c_int).cast(), size_of::<c_int>())
    };
    // SAFETY: reads this thread's last error
    if said == 0 { Ok(()) } else { Err(zmq::Error::from_raw(unsafe { zmq_sys::zmq_errno() })) }
}
