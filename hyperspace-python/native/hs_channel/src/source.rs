//! A source's end: a program that reads hardware makes one, declares its ports and says what
//! moved. No call waits: a thread keeps the connection, finds the engine again when it is gone,
//! and sends what is newest as soon as the link takes it.

use std::hash::{BuildHasher, RandomState};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::JoinHandle;

use crate::link::{Bell, Line};
use crate::port::{Port, PortId};
use crate::signals::{Got, Inbox, Refused, SourceEnd};
use crate::{now, Micros};

struct Shared {
    end: SourceEnd,
    heard: Inbox,
    stop: bool,
}

pub struct Source {
    shared: Arc<Mutex<Shared>>,
    bell: Mutex<Bell>,
    thread: Option<JoinHandle<()>>,
}

fn random() -> u64 {
    RandomState::new().hash_one(std::process::id())
}

impl Source {
    /// A source of the engine at `address` (its `requests`), let in by `token`. The engine need
    /// not be there yet.
    pub fn connect(address: &str, name: &str, token: &str) -> Result<Source, String> {
        let whose = format!("hs-{:016x}", random());
        let (line, bell) = Line::open(address, whose.as_bytes()).map_err(|e| e.to_string())?;
        let end = SourceEnd::new(name, token, random() as u32);
        let shared = Arc::new(Mutex::new(Shared { end, heard: Inbox::default(), stop: false }));
        let mine = shared.clone();
        let thread = std::thread::Builder::new().name("hs-source".into()).spawn(move || keep(&line, &mine))
            .map_err(|e| e.to_string())?;
        Ok(Source { shared, bell: Mutex::new(bell), thread: Some(thread) })
    }

    fn with<T>(&self, f: impl FnOnce(&mut SourceEnd) -> T) -> T {
        let got = f(&mut lock(&self.shared).end);
        self.bell.lock().unwrap_or_else(|e| e.into_inner()).ring();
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

    /// The engine answers.
    pub fn open(&self) -> bool {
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
        self.bell.lock().unwrap_or_else(|e| e.into_inner()).ring();
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn lock(shared: &Mutex<Shared>) -> MutexGuard<'_, Shared> {
    shared.lock().unwrap_or_else(|e| e.into_inner())
}

fn keep(line: &Line, shared: &Mutex<Shared>) {
    let mut stuck = false;                  // there may be something to send, and no room
    loop {
        let due = lock(shared).end.due();
        // (a link that is not there takes nothing: look again a few times a second)
        let ms = if stuck { 100 } else { due.saturating_sub(now()).div_ceil(1000) as i64 };
        let Ok(heard) = line.wait(stuck, ms) else { return };
        if heard {
            while let Some(message) = line.heard() {
                let (s, mut got) = (&mut *lock(shared), vec![]);
                s.end.hear(&message, now(), &mut got);
                got.into_iter().for_each(|g| s.heard.push(g));
            }
        }
        if lock(shared).stop {
            return;
        }
        stuck = loop {
            if !line.room() {
                break true;
            }
            let Some(message) = lock(shared).end.next(now()) else { break false };
            if !line.send(&message) {
                break true;                 // (found missing at the next ping)
            }
        };
    }
}
