//! The engine's end of the channel: one thread that keeps the door, and what waits between it
//! and the frame. The thread takes what comes as it comes; the frame asks once for all of it
//! (`Intake::take`) and never waits for a socket.
//!
//! **What waits is bounded, by who sent it.** Once one client has `MOST` requests waiting, or
//! `MOST_BYTES`, the thread leaves the socket alone until the frame has taken some: what more
//! comes waits in the socket, whose queues are each client's own and are read in turn. `take`
//! takes from each client in turn too, so one that floods holds up no other.
//!
//! **A feed is only ever its newest.** Each topic keeps the last message given for it. It goes
//! when someone has joined the topic and it has not gone since: at once, when they join, or as
//! soon as their full queue takes it.
//!
//! **Sources come in by the same door.** A request that is a message of `wire`'s is a source's
//! signal, and its thread answers it here, so a frame that is late delays no acknowledgement and
//! no clock. What it brought waits for the frame merged (`signals::Inbox`). A source is let in by
//! a token (`admit`), and is told nothing without one. The frame is told what each declared and
//! when one comes or goes (`Source`), and sets what goes back to it (`set`, `say`).
//!
//! **Other machines** have a door of their own (`listen`), by which only sources come: what is no
//! message of a source's is passed over, so a paired machine feeds what it reads and commands
//! nothing. Its key lets it in, so its sources need no token. A machine is paired while a code is
//! shown (`pair`), and the frame looks how that went (`pairing`) and keeps the card.
//!
//! **Pictures and sound** (`bulk`) do not wait for the frame: whoever reads them waits at the
//! `shelf`, on any thread, and is woken as one comes.

use std::collections::{HashMap, VecDeque};
use std::sync::mpsc;
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::Duration;

use crate::bulk::{self, Bulk, Shelf};
use crate::link::{machine, Bell, Door, Lane, Limits, Reached, Ready};
use crate::pair::{Card, Host};
use crate::port::{Port, PortId};
use crate::signals::{EngineEnd, Got, Inbox};
use crate::{now, wire, Whose};

/// Requests of one client that wait for the frame, and their bytes, before no more are read.
const MOST: usize = 256;
const MOST_BYTES: usize = 4 << 20;
/// Messages fed that wait for the frame, everyone's together.
const MOST_FED: usize = 256;
/// Requests read from the socket before the thread looks at what is to be sent.
const AT_ONCE: usize = 64;
/// A feed a full queue refused is tried again after this long.
const RETRY_MS: i64 = 5;
/// How long `reach`, `listen` and `pair` wait for the thread to say.
const REACH: Duration = Duration::from_secs(1);
/// Topics joined that nothing was given for, at most.
const MOST_TOPICS: usize = 4096;

/// Things heard from one source that wait for the frame, before no more is read.
const MOST_HEARD: usize = 1 << 16;
/// Sources remembered. Past it the one gone longest is forgotten, and what it sends again after
/// that may land twice.
const MOST_SOURCES: usize = 1024;

enum Send {
    Answer(Whose, Vec<u8>),
    Reach(Whose, Vec<u8>, mpsc::Sender<bool>),
    Event(Vec<u8>),
    /// A topic's length, and the message, which starts with the topic.
    Feed(usize, Vec<u8>),
    Forget(Vec<u8>),
    /// A value, or a message, on a port that goes out to a source.
    Set(Whose, PortId, Box<[f32]>),
    Say(Whose, PortId, Vec<u8>),
    Apart,
    Listen(Option<(String, String)>, mpsc::Sender<Result<String, String>>),
    Pair(Option<(String, Host)>, mpsc::Sender<Result<String, String>>),
    Stop,
}

/// How a pairing goes: whether the code is still good, how many wrong ones were tried, and who
/// gave the right one.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Pairing {
    pub open: bool,
    pub wrong: u32,
    pub guest: Option<Card>,
}

#[derive(Default)]
struct From {
    waiting: VecDeque<Vec<u8>>,
    bytes: usize,
}

/// What waits between the thread and the frame.
#[derive(Default)]
struct Between {
    requests: HashMap<Whose, From>,
    /// The clients with something waiting, whose turn it is first.
    turns: VecDeque<Whose>,
    fed: VecDeque<Vec<u8>>,
    gone: Vec<Whose>,
    not_sent: u64,
    to_send: VecDeque<Send>,
    /// The thread waits to be woken: there was no room for more.
    full: bool,
    fault: Option<String>,
    tokens: Vec<String>,
    /// The machines let in by the network's door.
    paired: Vec<Card>,
    pairing: Pairing,
    /// What each source said that the frame has not taken.
    heard: HashMap<Whose, Inbox>,
    /// Each source that came, went or declared ports since the frame last took.
    news: HashMap<Whose, Source>,
}

impl Between {
    fn room(&self) -> bool {
        self.requests.values().all(|f| f.waiting.len() < MOST && f.bytes < MOST_BYTES)
            && self.heard.values().all(|i| i.len() < MOST_HEARD)
    }

    fn request(&mut self, whose: Whose, bytes: Vec<u8>) {
        let from = self.requests.entry(whose.clone()).or_default();
        if from.waiting.is_empty() {
            self.turns.push_back(whose);
        }
        from.bytes += bytes.len();
        from.waiting.push_back(bytes);
    }

    fn next(&mut self) -> Option<(Whose, Vec<u8>)> {
        let whose = self.turns.pop_front()?;
        let from = self.requests.get_mut(&whose).expect("a turn is a client with something waiting");
        let bytes = from.waiting.pop_front().expect("something waits");
        from.bytes -= bytes.len();
        if from.waiting.is_empty() {
            self.requests.remove(&whose);
        } else {
            self.turns.push_back(whose.clone());
        }
        Some((whose, bytes))
    }
}

/// A source as it stands: a port's number is its place.
#[derive(Clone, Debug, PartialEq)]
pub struct Source {
    pub name: String,
    /// The machine it is on, by the name that was paired under; empty for this one.
    pub machine: String,
    /// It is there. One that is not has let go of what it held.
    pub open: bool,
    pub ports: Vec<Port>,
}

/// What a frame takes.
#[derive(Default)]
pub struct Taken {
    pub requests: Vec<(Vec<u8>, Vec<u8>)>,
    pub fed: Vec<Vec<u8>>,
    /// Clients found gone as they were answered.
    pub gone: Vec<Vec<u8>>,
    /// Answers and events not sent since the door opened: the client was gone, or its queue full.
    pub not_sent: u64,
    /// The sources that came, went or declared ports.
    pub sources: Vec<(Vec<u8>, Source)>,
    /// What each source that said something said, in its order.
    pub heard: Vec<(Vec<u8>, Vec<Got>)>,
}

pub struct Intake {
    between: Arc<Mutex<Between>>,
    bell: Mutex<Bell>,
    thread: Option<JoinHandle<()>>,
    /// Where each socket is, in `Door::open`'s order.
    pub at: [String; 4],
    pub shelf: Arc<Shelf>,
}

impl Intake {
    pub fn open(addresses: [&str; 4], limits: &Limits) -> Result<Intake, String> {
        let (door, bell, at) = Door::open(addresses, limits).map_err(|e| e.to_string())?;
        let between = Arc::new(Mutex::new(Between::default()));
        let (shared, bulk) = (between.clone(), Bulk::default());
        let shelf = bulk.shelf.clone();
        let keep = move || {
            let said = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| Keeper::new(door, &shared, bulk).keep()));
            let fault = match said {
                Ok(Ok(())) => return,
                Ok(Err(e)) => e.to_string(),
                Err(_) => "its thread failed: the message is on stderr".into(),
            };
            shared.lock().unwrap_or_else(|e| e.into_inner()).fault = Some(fault);
        };
        let thread = std::thread::Builder::new().name("hs-channel".into()).spawn(keep).map_err(|e| e.to_string())?;
        Ok(Intake { between, bell: Mutex::new(bell), thread: Some(thread), at, shelf })
    }

    fn between(&self) -> MutexGuard<'_, Between> {
        self.between.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn ring(&self) {
        self.bell.lock().unwrap_or_else(|e| e.into_inner()).ring();
    }

    fn send(&self, what: Send) {
        let first = {
            let mut b = self.between();
            b.to_send.push_back(what);
            b.to_send.len() == 1
        };
        if first {                          // (behind another, the bell has rung)
            self.ring();
        }
    }

    /// What has come, at most so many of each; an error when the thread has stopped.
    pub fn take(&self, requests: usize, fed: usize) -> Result<Taken, String> {
        let mut b = self.between();
        if let Some(fault) = &b.fault {
            return Err(fault.clone());
        }
        let mut taken = Taken { not_sent: b.not_sent, gone: std::mem::take(&mut b.gone), ..Taken::default() };
        taken.sources.extend(b.news.drain());
        taken.heard.extend(b.heard.iter_mut().filter(|(_, i)| !i.is_empty()).map(|(w, i)| (w.clone(), i.take())));
        while taken.requests.len() < requests {
            let Some(one) = b.next() else { break };
            taken.requests.push(one);
        }
        let n = fed.min(b.fed.len());
        taken.fed.extend(b.fed.drain(..n));
        let room = std::mem::take(&mut b.full);
        drop(b);
        if room {
            self.ring();
        }
        Ok(taken)
    }

    /// Let in a source that says one of these.
    pub fn admit(&self, tokens: Vec<String>) {
        self.between().tokens = tokens;
    }

    /// Set a value the source `whose` hears; one it did not declare so is passed over. Of a port of
    /// pictures or sound, how often one is wanted: times a second, 0 for not at all.
    pub fn set(&self, whose: &[u8], port: PortId, value: &[f32]) {
        self.send(Send::Set(whose.into(), port, value.into()));
    }

    /// Say a message to the source `whose` on a port it declared to go out.
    pub fn say(&self, whose: &[u8], port: PortId, message: &[u8]) {
        self.send(Send::Say(whose.into(), port, message.into()));
    }

    /// From now on read pictures as if every source were on another machine: in pieces.
    pub fn apart(&self) {
        self.send(Send::Apart);
    }

    /// Hear the sources of `paired` machines at `address`, as the one whose secret key is `secret`:
    /// where that came to be. None: of none. To change only who is paired, `admit_machines`.
    pub fn listen(&self, to: Option<(&str, &str)>) -> Result<String, String> {
        self.ask(|say| Send::Listen(to.map(|(a, s)| (a.into(), s.into())), say))
    }

    /// Let in these machines by the network's door, and no other. One that is taken off is gone.
    pub fn admit_machines(&self, paired: Vec<Card>) {
        self.between().paired = paired;
        self.ring();
    }

    /// Take a guest that knows `code`, at `address`, as the machine `me`: where that came to be.
    /// None: none any more.
    pub fn pair(&self, to: Option<(&str, &str, Card)>) -> Result<String, String> {
        self.ask(|say| Send::Pair(to.map(|(a, code, me)| (a.into(), Host::new(code, me))), say))
    }

    pub fn pairing(&self) -> Pairing {
        self.between().pairing.clone()
    }

    fn ask(&self, what: impl FnOnce(mpsc::Sender<Result<String, String>>) -> Send) -> Result<String, String> {
        let (say, said) = mpsc::channel();
        self.send(what(say));
        said.recv_timeout(REACH).unwrap_or_else(|_| Err("its thread did not answer".into()))
    }

    /// How many requests and messages fed wait.
    pub fn waiting(&self) -> (usize, usize) {
        let b = self.between();
        (b.requests.values().map(|f| f.waiting.len()).sum(), b.fed.len())
    }

    pub fn answer(&self, whose: &[u8], bytes: &[u8]) {
        self.send(Send::Answer(whose.into(), bytes.into()));
    }

    /// Send `bytes` and wait to hear whether the client is there.
    pub fn reach(&self, whose: &[u8], bytes: &[u8]) -> bool {
        let (say, said) = mpsc::channel();
        self.send(Send::Reach(whose.into(), bytes.into(), say));
        said.recv_timeout(REACH).unwrap_or(false)
    }

    pub fn event(&self, bytes: &[u8]) {
        self.send(Send::Event(bytes.into()));
    }

    /// The newest message for `topic`, which goes to whoever joins it.
    pub fn feed(&self, topic: &[u8], bytes: &[u8]) {
        self.send(Send::Feed(topic.len(), [topic, bytes].concat()));
    }

    /// Nothing is to be said on `topic` until something is given for it again.
    pub fn forget(&self, topic: &[u8]) {
        self.send(Send::Forget(topic.into()));
    }
}

impl Drop for Intake {
    /// Everything given is handed to its socket first; what the socket has not put on its way by
    /// the time it closes is lost.
    fn drop(&mut self) {
        self.send(Send::Stop);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

// ---- the thread ----

#[derive(Default)]
struct Topic {
    newest: Option<Vec<u8>>,
    joined: bool,
    told: bool,
}

struct Keeper<'a> {
    door: Door,
    between: &'a Mutex<Between>,
    topics: HashMap<Vec<u8>, Topic>,
    sources: HashMap<Whose, EngineEnd>,
    /// The name each source's machine was paired under, which it goes by as that is forgotten too.
    machines: HashMap<Whose, String>,
    bulk: Bulk,
    host: Option<Host>,
}

impl Keeper<'_> {
    fn new(door: Door, between: &Mutex<Between>, bulk: Bulk) -> Keeper<'_> {
        Keeper { door, between, topics: HashMap::new(), sources: HashMap::new(), machines: HashMap::new(), bulk, host: None }
    }

    fn between(&self) -> MutexGuard<'_, Between> {
        self.between.lock().unwrap_or_else(|e| e.into_inner())
    }

    fn keep(&mut self) -> Result<(), zmq::Error> {
        loop {
            let wanted = {
                let mut b = self.between();
                let wanted = Ready { requests: b.room(), joins: true, fed: b.fed.len() < MOST_FED, ..Ready::default() };
                b.full = !(wanted.requests && wanted.fed);
                wanted
            };
            let untold = self.topics.values().any(|t| t.joined && !t.told && t.newest.is_some());
            let due = self.sources.values().filter_map(EngineEnd::due).chain(self.bulk.due()).min();
            let due = due.map_or(-1, |at| at.saturating_sub(now()).div_ceil(1000) as i64);
            let ready = self.door.wait(wanted, match (untold, due) {
                (true, -1) => RETRY_MS,
                (true, due) => due.min(RETRY_MS),
                (false, due) => due,
            })?;
            if ready.requests {
                for _ in 0..AT_ONCE {
                    let Some((whose, bytes)) = self.door.request() else { break };
                    if wire::ours(&bytes) {
                        self.signal(whose, &bytes);
                        continue;
                    }
                    if bulk::ours(&bytes) {
                        self.bulk(&whose, &bytes);
                        continue;
                    }
                    let mut b = self.between();
                    b.request(whose, bytes);
                    if !b.room() {
                        break;
                    }
                }
            }
            if ready.porter {
                let b = self.between();
                self.door.let_in(|key| b.paired.iter().any(|c| c.key == key));
            }
            if ready.network {
                for _ in 0..AT_ONCE {
                    let Some((whose, bytes)) = self.door.afar() else { break };
                    if self.paired(&whose).is_none() {
                        continue;
                    }
                    if wire::ours(&bytes) {
                        self.signal(whose, &bytes);
                    } else if bulk::ours(&bytes) {
                        self.bulk(&whose, &bytes);
                    }
                }
            }
            if ready.pairing {
                while let Some((whose, bytes)) = self.door.guest() {
                    let Some(host) = &mut self.host else { break };
                    if let Some(answer) = host.hear(&whose, &bytes) {
                        self.door.answer_guest(&whose, &answer);
                    }
                    let now = Pairing { open: host.open(), wrong: host.wrong, guest: host.guest.clone() };
                    self.between().pairing = now;
                }
            }
            if ready.fed {
                while self.between().fed.len() < MOST_FED {
                    let Some(bytes) = self.door.fed() else { break };
                    self.between().fed.push_back(bytes);
                }
            }
            if ready.joins {
                while let Some((joined, topic)) = self.door.join() {
                    self.joined(joined, topic);
                }
            }
            self.watch();
            let to_send = std::mem::take(&mut self.between().to_send);
            for what in to_send {
                if !self.send(what) {
                    return Ok(());
                }
            }
            for topic in self.topics.values_mut() {
                if let (true, false, Some(newest)) = (topic.joined, topic.told, &topic.newest) {
                    topic.told = self.door.feed(newest);
                }
            }
        }
    }

    /// The name of the machine `whose` is on, if it is paired.
    fn paired(&self, whose: &[u8]) -> Option<String> {
        let key = machine(whose);
        self.between().paired.iter().find(|c| c.key.as_bytes() == key).map(|c| c.name.clone())
    }

    /// A source's message heard, and answered.
    fn signal(&mut self, whose: Whose, bytes: &[u8]) {
        if !self.sources.contains_key(&whose) {
            let hello = match wire::read(bytes) {
                Ok((h, body)) if h.kind == wire::Kind::Hello => wire::read_hello(body).ok(),
                _ => None,
            };
            // (one this run has not met is asked for its hello; one without the token hears nothing)
            if let Some(hello) = hello {
                if machine(&whose).is_empty() && !self.between().tokens.iter().any(|t| same(t, &hello.token)) {
                    return;
                }
                if self.sources.len() >= MOST_SOURCES {
                    self.forget_one();
                }
            } else {
                let mut stranger = EngineEnd::default();
                stranger.hear(bytes, now(), &mut vec![]);
                while let Some(m) = stranger.next(now()) {
                    self.door.answer(&whose, &m);
                }
                return;
            }
        }
        let source = self.sources.entry(whose.clone()).or_default();
        let (was, mut got) = ((source.declarations, source.open()), vec![]);
        source.hear(bytes, now(), &mut got);
        let now = (source.declarations, source.open());
        if now != was {
            self.tell(&whose);
        }
        if was.1 && !now.1 {
            self.bulk.gone(&whose);
        }
        self.answer(&whose);
        self.keep_heard(whose, got);
    }

    /// A picture or sound, or part of one, on a lane of a source that is there.
    fn bulk(&mut self, name: &[u8], bytes: &[u8]) {
        let Some(whose) = Lane::source(name) else { return };
        let Some(source) = self.sources.get(whose).filter(|s| s.open()) else { return };
        let back = self.bulk.hear(whose, source.ports(), bytes, now());
        self.send_back(back);
    }

    fn send_back(&self, back: Vec<(Whose, Vec<u8>)>) {
        for (whose, m) in back {
            self.door.answer(&Lane::Pictures.of(&whose), &m);      // (one that is lost is asked for again)
        }
    }

    /// What the source `whose` is to be sent, sent.
    fn answer(&mut self, whose: &[u8]) {
        let Some(source) = self.sources.get_mut(whose) else { return };
        while let Some(m) = source.next(now()) {
            if self.door.answer(whose, &m) != Reached::Sent {
                break;                      // (found missing at the next ping)
            }
        }
    }

    /// The frame is told how the source `whose` stands now.
    fn tell(&mut self, whose: &[u8]) {
        if let Some(name) = self.paired(whose) {
            self.machines.insert(whose.into(), name);
        }
        if let Some(s) = self.sources.get(whose) {
            let machine = self.machines.get(whose).cloned().unwrap_or_default();
            let now = Source { name: s.name.clone(), machine, open: s.open(), ports: s.ports().to_vec() };
            self.between().news.insert(whose.into(), now);
        }
    }

    fn keep_heard(&self, whose: Whose, got: Vec<Got>) {
        if !got.is_empty() {
            let mut b = self.between();
            let inbox = b.heard.entry(whose).or_default();
            got.into_iter().for_each(|g| inbox.push(g));
        }
    }

    /// What a source that is gone held, let go.
    fn watch(&mut self) {
        let mut let_go = vec![];
        for (whose, source) in &mut self.sources {
            let mut got = vec![];
            let was = source.open();
            source.watch(now(), &mut got);
            let_go.push((whose.clone(), got, was && !source.open()));
        }
        for (whose, got, went) in let_go {
            if went {
                self.tell(&whose);
                self.bulk.gone(&whose);
            }
            self.keep_heard(whose, got);
        }
        let back = self.bulk.watch(now());
        self.send_back(back);
    }

    fn forget_one(&mut self) {
        let oldest = self.sources.iter().min_by_key(|(_, s)| (s.open(), s.heard())).map(|(w, _)| w.clone());
        if let Some(whose) = oldest {
            self.sources.remove(&whose);
            self.machines.remove(&whose);
            self.bulk.forget(&whose);
            let mut b = self.between();
            b.news.remove(&whose);
            b.heard.remove(&whose);
        }
    }

    fn joined(&mut self, joined: bool, name: Vec<u8>) {
        if !self.topics.contains_key(&name) && (!joined || self.topics.len() >= MOST_TOPICS) {
            return;
        }
        let topic = self.topics.entry(name).or_default();
        (topic.joined, topic.told) = (joined, false);
        self.topics.retain(|_, t| t.joined || t.newest.is_some());
    }

    /// False: that was the last.
    fn send(&mut self, what: Send) -> bool {
        match what {
            Send::Answer(whose, bytes) => {
                self.reach(whose, &bytes);
            }
            Send::Reach(whose, bytes, say) => {
                let _ = say.send(self.reach(whose, &bytes));
            }
            Send::Event(bytes) => {
                if !self.door.event(&bytes) {
                    self.between().not_sent += 1;
                }
            }
            Send::Feed(n, bytes) => {
                let topic = self.topics.entry(bytes[..n].into()).or_default();
                (topic.newest, topic.told) = (Some(bytes), false);
            }
            Send::Forget(name) => {
                if let Some(topic) = self.topics.get_mut(&name) {
                    topic.newest = None;
                }
                self.topics.retain(|_, t| t.joined || t.newest.is_some());
            }
            Send::Set(whose, port, value) => {
                let Some(source) = self.sources.get_mut(&whose) else { return true };
                if source.set(port, &value, now()).is_ok() {
                    if !source.ports()[port as usize].out {
                        self.bulk.want(&whose, port, value[0] > 0.0);
                    }
                    self.answer(&whose);
                }
            }
            Send::Say(whose, port, message) => {
                if self.sources.get_mut(&whose).is_some_and(|s| s.say(port, message, now()).is_ok()) {
                    self.answer(&whose);
                }
            }
            Send::Apart => self.bulk.apart = true,
            Send::Listen(to, say) => {
                let to = to.as_ref().map(|(address, secret)| (&address[..], &secret[..]));
                let _ = say.send(self.door.listen(to).map_err(|e| e.to_string()));
            }
            Send::Pair(to, say) => {
                let (address, host) = to.unzip();
                let said = self.door.pairing(address.as_deref());
                self.host = host.filter(|_| said.is_ok());
                self.between().pairing = Pairing { open: self.host.is_some(), ..Pairing::default() };
                let _ = say.send(said.map_err(|e| e.to_string()));
            }
            Send::Stop => return false,
        }
        true
    }

    fn reach(&mut self, whose: Whose, bytes: &[u8]) -> bool {
        let reached = self.door.answer(&whose, bytes);
        if reached != Reached::Sent {
            let mut b = self.between();
            b.not_sent += 1;
            if reached == Reached::Gone {
                b.gone.push(whose);
            }
        }
        reached != Reached::Gone
    }
}

/// Whether two tokens are the same, in a time that does not say how far they agree.
fn same(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0, |d, (x, y)| d | (x ^ y)) == 0
}
