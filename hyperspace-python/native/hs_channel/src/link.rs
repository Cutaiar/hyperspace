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
//! Two more are open only when asked for, and are for other machines:
//!
//! - the **network** (`Door::listen`): a ROUTER like `requests`, encrypted and authenticated by
//!   ZeroMQ's own CURVE. Only a machine whose public key is listed gets a connection, and each
//!   message says whose key it came under, so its name here starts with that (`machine`). One whose
//!   key has been taken off the list is not heard from then on, connection or no.
//! - **pairing** (`Door::pairing`): a plain ROUTER for what `pair` says.
//!
//! Every socket is used by one thread. Another wakes it through a `Bell`.

use std::ffi::c_int;
use std::time::{Duration, Instant};

use zmq::{Context, CurveKeyPair, Message, PollEvents, Socket, SocketType, DONTWAIT, POLLIN};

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

/// How long a key is, as the text it is kept as.
pub const KEY: usize = 40;
/// What the name of one on another machine starts with, before its key. None on this one does.
const AFAR: u8 = b'@';
/// A network's own heartbeats: how often, and how long with none before it is connected again.
const BEAT_MS: i32 = 1000;
const QUIET_MS: i32 = 3000;
/// The longest message taken from another machine.
const MOST_AFAR: i64 = 1 << 20;

/// The machine `whose` is on, by its key; empty for this one.
pub fn machine(whose: &[u8]) -> &[u8] {
    match whose.split_at_checked(1 + KEY) {
        Some((at, _)) if at[0] == AFAR => &at[1..],
        _ => b"",
    }
}

/// A machine's own pair of keys, as text. The secret one is told to nobody.
#[derive(Clone, PartialEq, Eq)]
pub struct Keys {
    pub public: String,
    pub secret: String,
}

impl Keys {
    pub fn new() -> Result<Keys, zmq::Error> {
        let pair = CurveKeyPair::new()?;
        let text = |key: &[u8]| zmq::z85_encode(key).map_err(|_| zmq::Error::EINVAL);
        Ok(Keys { public: text(&pair.public_key)?, secret: text(&pair.secret_key)? })
    }
}

fn key(text: &str) -> Result<Vec<u8>, zmq::Error> {
    zmq::z85_decode(text).ok().filter(|k| k.len() == 32).ok_or(zmq::Error::EINVAL)
}

pub struct Door {
    ctx: Context,
    requests: Socket,
    events: Socket,
    feeds: Socket,
    fed: Socket,
    bell: Socket,
    /// Who ZeroMQ asks whether a key is let in.
    porter: Socket,
    network: Option<Socket>,
    pairing: Option<Socket>,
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
    /// Something at the network's door, or someone at the pairing's, or a key to let in or not.
    pub network: bool,
    pub pairing: bool,
    pub porter: bool,
}

const FREED: Duration = Duration::from_millis(100);

const BELL: &str = "inproc://bell";
/// Where ZeroMQ looks for who it is to ask (its RFC 27, ZAP).
const PORTER: &str = "inproc://zeromq.zap.01";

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
        let porter = socket(SocketType::REP)?;
        porter.bind(PORTER)?;
        Ok((Door { ctx, requests, events, feeds, fed, bell, porter, network: None, pairing: None }, Bell(rings), at))
    }

    /// Hear sources on other machines at `address`, as the one whose secret key is `secret`: where
    /// that came to be. None: no more.
    pub fn listen(&mut self, to: Option<(&str, &str)>) -> Result<String, zmq::Error> {
        shut(self.network.take());
        let Some((address, secret)) = to else { return Ok(String::new()) };
        let s = self.ctx.socket(SocketType::ROUTER)?;
        s.set_linger(0)?;
        s.set_router_mandatory(true)?;
        s.set_router_handover(true)?;
        s.set_maxmsgsize(MOST_AFAR)?;
        s.set_heartbeat_ivl(BEAT_MS)?;
        s.set_heartbeat_timeout(QUIET_MS)?;
        s.set_zap_domain("hyperspace")?;
        s.set_curve_server(true)?;
        s.set_curve_secretkey(&key(secret)?)?;
        bind(&s, address)?;
        let at = s.get_last_endpoint()?.unwrap_or_default();
        self.network = Some(s);
        Ok(at)
    }

    /// Hear guests (`pair`) at `address`: where that came to be. None: no more.
    pub fn pairing(&mut self, address: Option<&str>) -> Result<String, zmq::Error> {
        shut(self.pairing.take());
        let Some(address) = address else { return Ok(String::new()) };
        let s = self.ctx.socket(SocketType::ROUTER)?;
        s.set_linger(1000)?;                // the last answer goes as it closes
        s.set_maxmsgsize(1024)?;
        bind(&s, address)?;
        let at = s.get_last_endpoint()?.unwrap_or_default();
        self.pairing = Some(s);
        Ok(at)
    }

    /// Let in the machines whose keys `known` says are, and no other.
    pub fn let_in(&self, known: impl Fn(&str) -> bool) {
        while let Ok(asked) = self.porter.recv_multipart(DONTWAIT) {
            // (version, request, domain, address, identity, mechanism, key)
            let text = asked.get(6).filter(|k| k.len() == 32 && asked[5] == b"CURVE").and_then(|k| zmq::z85_encode(k).ok());
            let text = text.filter(|k| known(k)).unwrap_or_default();
            let (code, why) = if text.is_empty() { ("400", "not paired") } else { ("200", "") };
            let id = asked.get(1).map_or(&b""[..], |id| id);
            let _ = self.porter.send_multipart([&b"1.0"[..], id, code.as_bytes(), why.as_bytes(), text.as_bytes(), b""], 0);
        }
    }

    /// The next message from another machine: whose, and its bytes.
    pub fn afar(&self) -> Option<(Vec<u8>, Vec<u8>)> {
        let s = self.network.as_ref()?;
        loop {
            let who = s.recv_msg(DONTWAIT).ok()?;
            let (mut last, mut parts) = (Message::new(), 0);
            while s.get_rcvmore().ok()? {
                last = s.recv_msg(DONTWAIT).ok()?;
                parts += 1;
            }
            let key = last.gets("User-Id").unwrap_or_default();
            if parts == 1 && key.len() == KEY {
                let whose = [&[AFAR], key.as_bytes(), &who[..]].concat();
                return Some((whose, last.to_vec()));
            }
        }
    }

    /// The next thing a guest says.
    pub fn guest(&self) -> Option<(Vec<u8>, Vec<u8>)> {
        next(self.pairing.as_ref()?)
    }

    pub fn answer_guest(&self, whose: &[u8], bytes: &[u8]) {
        if let Some(s) = &self.pairing {
            let _ = s.send_multipart([whose, bytes], DONTWAIT);
        }
    }

    /// Wait until something comes, the bell rings or `ms` have passed (-1: however long). What is
    /// not `wanted` is left where it is, and its senders wait once their queues are full.
    pub fn wait(&self, wanted: Ready, ms: i64) -> Result<Ready, zmq::Error> {
        let of = |wanted: bool| if wanted { POLLIN } else { PollEvents::empty() };
        let mut items = vec![
            self.bell.as_poll_item(POLLIN), self.requests.as_poll_item(of(wanted.requests)),
            self.feeds.as_poll_item(of(wanted.joins)), self.fed.as_poll_item(of(wanted.fed)),
            self.porter.as_poll_item(POLLIN),
        ];
        items.extend(self.network.as_ref().map(|s| s.as_poll_item(of(wanted.requests))));
        items.extend(self.pairing.as_ref().map(|s| s.as_poll_item(POLLIN)));
        match zmq::poll(&mut items, ms) {
            Err(zmq::Error::EINTR) => return Ok(Ready::default()),
            got => got?,
        };
        let mut came = items.iter().map(|i| i.is_readable());
        let mut next = || came.next().unwrap_or(false);
        let (bell, requests, joins, fed, porter) = (next(), next(), next(), next(), next());
        let network = self.network.is_some() && next();
        let pairing = self.pairing.is_some() && next();
        if bell {
            while self.bell.recv_bytes(DONTWAIT).is_ok() {}
        }
        Ok(Ready { requests, joins, fed, network, pairing, porter })
    }

    /// The next request that has come: whose, and its bytes. One that is not of one part is passed
    /// over, and one whose name is another machine's.
    pub fn request(&self) -> Option<(Vec<u8>, Vec<u8>)> {
        loop {
            let got = next(&self.requests)?;
            if got.0.first() != Some(&AFAR) {
                return Some(got);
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
        let (to, whose) = match (machine(whose).is_empty(), &self.network) {
            (true, _) => (&self.requests, whose),
            (false, Some(network)) => (network, &whose[1 + KEY..]),
            (false, None) => return Reached::Gone,
        };
        match to.send_multipart([whose, bytes], DONTWAIT) {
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

/// The next message of a ROUTER's: whose, and its bytes. One that is not of one part is passed over.
fn next(from: &Socket) -> Option<(Vec<u8>, Vec<u8>)> {
    loop {
        let mut parts = from.recv_multipart(DONTWAIT).ok()?.into_iter();
        if let (Some(whose), Some(bytes), None) = (parts.next(), parts.next(), parts.next()) {
            return Some((whose, bytes));
        }
    }
}

/// Close a socket so that its address is soon free.
fn shut(s: Option<Socket>) {
    if let Some(s) = s {
        if let Ok(Ok(at)) = s.get_last_endpoint() {
            let _ = s.unbind(&at);
        }
    }
}

/// Bind `s`. ZeroMQ's own thread may not have let go yet of the address of one just `shut`, so one
/// in use is waited for, `FREED` at most.
fn bind(s: &Socket, address: &str) -> Result<(), zmq::Error> {
    let end = Instant::now() + FREED;
    loop {
        match s.bind(address) {
            Err(zmq::Error::EADDRINUSE) if Instant::now() < end => std::thread::sleep(Duration::from_millis(1)),
            done => return done,
        }
    }
}

/// A guest's connection to an engine's `pairing`.
pub struct Call(Socket);

impl Call {
    pub fn open(address: &str) -> Result<Call, zmq::Error> {
        let s = Context::new().socket(SocketType::DEALER)?;
        s.set_linger(0)?;
        s.connect(address)?;
        Ok(Call(s))
    }

    /// `bytes` sent, and what came back in so long.
    pub fn ask(&self, bytes: &[u8], wait: Duration) -> Option<Vec<u8>> {
        self.0.send(bytes, DONTWAIT).ok()?;
        self.0.poll(POLLIN, wait.as_millis() as i64).ok().filter(|&n| n > 0)?;
        self.0.recv_bytes(DONTWAIT).ok()
    }
}

/// The connections of a source, each of its own: what is behind a picture on one waits for it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Lane {
    Signals,
    Pictures,
    Sound,
}

pub const LANES: [Lane; 3] = [Lane::Signals, Lane::Pictures, Lane::Sound];

impl Lane {
    /// What its name at the door ends in, after the source's.
    fn suffix(self) -> &'static [u8] {
        match self {
            Lane::Signals => b"",
            Lane::Pictures => b"/p",
            Lane::Sound => b"/s",
        }
    }

    /// The name of the source `whose` on this lane.
    pub fn of(self, whose: &[u8]) -> Vec<u8> {
        [whose, self.suffix()].concat()
    }

    /// The source a name of another lane than its signals' is of.
    pub fn source(name: &[u8]) -> Option<&[u8]> {
        name.strip_suffix(Lane::Pictures.suffix()).or_else(|| name.strip_suffix(Lane::Sound.suffix()))
    }
}

/// A source's connections to a door's `requests`.
pub struct Line {
    ctx: Context,
    address: String,
    /// Of an engine on another machine: its public key, and this machine's own.
    keys: Option<(String, Keys)>,
    whose: Vec<u8>,
    lanes: [Option<Socket>; 3],
    bell: Socket,
}

impl Line {
    /// `whose` names this end at the door whatever its link does; it does not start with a 0.
    /// With `keys`, the engine is on another machine and that is its public key, and ours.
    pub fn open(address: &str, whose: &[u8], keys: Option<(String, Keys)>) -> Result<(Line, Bell), zmq::Error> {
        let ctx = Context::new();
        let (bell, rings) = (ctx.socket(SocketType::PAIR)?, ctx.socket(SocketType::PAIR)?);
        for s in [&bell, &rings] {
            s.set_linger(0)?;
        }
        bell.bind(BELL)?;
        rings.connect(BELL)?;
        let mut line = Line { ctx, address: address.into(), keys, whose: whose.into(), lanes: [None, None, None], bell };
        line.lane(Lane::Signals)?;
        Ok((line, Bell(rings)))
    }

    /// Connect `lane`, if it is not.
    pub fn lane(&mut self, lane: Lane) -> Result<(), zmq::Error> {
        if self.lanes[lane as usize].is_some() {
            return Ok(());
        }
        let s = self.ctx.socket(SocketType::DEALER)?;
        s.set_linger(0)?;
        s.set_identity(&lane.of(&self.whose))?;
        s.set_sndhwm(1)?;               // what can't go yet waits where it can still be merged
        s.set_immediate(true)?;         // and nothing waits for a link that isn't there
        if let Some((engine, own)) = &self.keys {
            s.set_curve_serverkey(&key(engine)?)?;
            s.set_curve_publickey(&key(&own.public)?)?;
            s.set_curve_secretkey(&key(&own.secret)?)?;
            s.set_heartbeat_ivl(BEAT_MS)?;
            s.set_heartbeat_timeout(QUIET_MS)?;
            s.set_connect_timeout(QUIET_MS)?;
            s.set_reconnect_ivl(100)?;
            s.set_reconnect_ivl_max(1000)?;
        }
        s.connect(&self.address)?;
        self.lanes[lane as usize] = Some(s);
        Ok(())
    }

    pub fn afar(&self) -> bool {
        self.keys.is_some()
    }

    /// Connect anew. ZeroMQ tries a link that broke again by itself, but not one whose key was
    /// refused, which an engine may take later.
    pub fn again(&mut self) -> Result<(), zmq::Error> {
        self.lanes = [None, None, None];
        self.lane(Lane::Signals)
    }

    /// Wait until something comes, the bell rings, `ms` have passed or a message can go on a lane
    /// that is `wanted`.
    pub fn wait(&self, wanted: [bool; 3], ms: i64) -> Result<(), zmq::Error> {
        let mut items = vec![self.bell.as_poll_item(POLLIN)];
        for (lane, out) in self.lanes.iter().zip(wanted) {
            items.extend(lane.as_ref().map(|s| s.as_poll_item(if out { POLLIN | zmq::POLLOUT } else { POLLIN })));
        }
        match zmq::poll(&mut items, ms) {
            Err(zmq::Error::EINTR) => return Ok(()),
            got => got?,
        };
        if items[0].is_readable() {
            while self.bell.recv_bytes(DONTWAIT).is_ok() {}
        }
        Ok(())
    }

    /// What was sent on `lane` may take this long to go, once this is dropped.
    pub fn linger(&self, lane: Lane, ms: i32) {
        if let Some(s) = &self.lanes[lane as usize] {
            let _ = s.set_linger(ms);
        }
    }

    pub fn room(&self, lane: Lane) -> bool {
        self.lanes[lane as usize].as_ref().is_some_and(|s| s.poll(zmq::POLLOUT, 0).is_ok_and(|n| n > 0))
    }

    pub fn send(&self, lane: Lane, bytes: &[u8]) -> bool {
        self.lanes[lane as usize].as_ref().is_some_and(|s| s.send(bytes, DONTWAIT).is_ok())
    }

    pub fn heard(&self, lane: Lane) -> Option<Vec<u8>> {
        self.lanes[lane as usize].as_ref()?.recv_bytes(DONTWAIT).ok()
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
