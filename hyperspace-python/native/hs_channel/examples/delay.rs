//! How long a knob takes to reach the engine's intake, beside pictures or alone: one end of the
//! measurement `tools/channel_delay.py` runs. Both ends are on one machine, whose clock says when
//! each change was made.
//!
//!     delay keys                              two pairs of keys, a line each
//!     delay engine <seconds> <its secret> <the other's public>        prints one line of JSON
//!     delay source <address> <seconds> <none|whole|room|noise> <the engine's public> <its public> <its secret>
//!
//! The knob is a source's of another machine (`Source::afar`) and an engine's (`Intake::listen`), as
//! the app has them. The pictures are two a frame at 30 Hz, 614 KB and 922 KB: the channel's own, in
//! pieces, of a room that packs or of noise that does not; or, to compare, sent whole on a plain
//! connection of their own.

use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use hs_channel::intake::Intake;
use hs_channel::link::{Keys, Limits};
use hs_channel::now;
use hs_channel::pair::Card;
use hs_channel::port::{Element, Kind, Port};
use hs_channel::signals::Heard;
use hs_channel::source::Source;

const PORTS: [u16; 2] = [7100, 7101];
const PICTURES: [usize; 2] = [640 * 480 * 2, 640 * 480 * 3];
const DEPTH: u16 = 1;
const COLOUR: u16 = 2;
const HALF: u64 = 1 << 20;             // a time is two whole numbers an f32 holds exactly

fn wall() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_micros() as u64 % (HALF * HALF)
}

fn pictures(kind: zmq::SocketType) -> zmq::Socket {
    let s = zmq::Context::new().socket(kind).unwrap();
    s.set_linger(0).unwrap();
    s
}

fn engine(long: Duration, secret: &str, other: &str) {
    let limits = Limits {
        event_hwm: 1000, feed_hwm: 4, fed_hwm: 16, heartbeat_ms: 1000, heartbeat_timeout_ms: 5000,
        most_request: 1 << 20, most_fed: 1 << 16,
    };
    let at = PORTS.map(|p| format!("tcp://0.0.0.0:{p}"));
    let any = "tcp://127.0.0.1:*";
    let intake = Intake::open([any; 4], &limits).unwrap();
    intake.admit_machines(vec![Card { key: other.into(), name: "b".into() }]);
    intake.listen(Some((&at[0], secret))).unwrap();
    let address = at[1].clone();
    let (say, bytes) = std::sync::mpsc::channel::<usize>();
    std::thread::spawn(move || {
        let s = pictures(zmq::ROUTER);
        s.bind(&address).unwrap();
        while let Ok(parts) = s.recv_multipart(0) {
            let n = parts[1].len();
            let _ = s.send_multipart([&parts[0][..], &(n as u32).to_le_bytes()], zmq::DONTWAIT);
            if say.send(n).is_err() {
                return;
            }
        }
    });
    let (mut delays, mut clock_off, mut began) = (vec![], vec![], None::<Instant>);
    let had: Arc<[AtomicU32; 2]> = Arc::default();
    while began.is_none_or(|b| b.elapsed() < long) {
        let taken = intake.take(9, 9).unwrap();
        for (whose, _) in taken.sources.iter().filter(|(_, s)| s.open && s.ports.len() == 3) {
            for (i, port) in [DEPTH, COLOUR].into_iter().enumerate() {
                intake.set(whose, port, &[1000.0]);
                let (shelf, whose, had) = (intake.shelf.clone(), whose.clone(), had.clone());
                std::thread::spawn(move || loop {
                    if shelf.picture(&whose, port, Duration::from_secs(1)).is_some() {
                        had[i].fetch_add(1, Ordering::Relaxed);
                    }
                });
            }
        }
        for (_, got) in taken.heard {
            for g in got {
                let Heard::Value { value, standing: false } = g.heard else { continue };
                if value[0] < 0.0 {
                    continue;
                }
                let delay = wall().saturating_sub(value[0] as u64 * HALF + value[1] as u64);
                let start = *began.get_or_insert_with(|| { 
                    while bytes.try_recv().is_ok() {}
                    had.iter().for_each(|n| n.store(0, Ordering::Relaxed));
                    Instant::now()
                });
                if start.elapsed().as_millis() > 500 {              // (both under way)
                    delays.push(delay);
                    clock_off.push((now() - g.at).abs_diff(delay));
                }
            }
        }
        std::thread::sleep(Duration::from_micros(20));
    }
    let whole = bytes.try_iter().count() as f64;
    let ours = had.iter().map(|n| n.load(Ordering::Relaxed)).sum::<u32>() as f64;
    let fps = (whole + ours) / 2.0 / long.as_secs_f64();
    let ms = |v: &mut Vec<u64>, p: f64| -> f64 {
        v.sort_unstable();
        v.get(((v.len() as f64 - 1.0) * p) as usize).map_or(f64::NAN, |&x| x as f64 / 1000.0)
    };
    println!("{{\"n\": {}, \"p50\": {}, \"p99\": {}, \"max\": {}, \"clock_p99\": {}, \"fps\": {:.1}}}", delays.len(),
             ms(&mut delays, 0.5), ms(&mut delays, 0.99), ms(&mut delays, 1.0), ms(&mut clock_off, 0.99), fps);
}

/// Each picture sent at once, as a program without the channel would.
fn send_whole(address: String) {
    let s = pictures(zmq::DEALER);
    s.set_sndhwm(4).unwrap();
    s.connect(&address).unwrap();
    every_frame(|| {
        for size in PICTURES {
            s.send(vec![7u8; size], 0).unwrap();
            while s.recv_bytes(zmq::DONTWAIT).is_ok() {}
        }
    });
}

/// The pictures by the channel: a room, which packs, or noise, which does not.
fn send_ours(s: Arc<Source>, noise: bool) {
    let mut x = 1u32;
    let mut any = || {
        x = x.wrapping_mul(1664525).wrapping_add(1013904223);
        x >> 16
    };
    let depth: Vec<u8> = (0..480 * 640u32)
        .flat_map(|i| (if noise { any() as u16 } else { 1500 + (i / 640 * 3 + any() % 8) as u16 }).to_le_bytes()).collect();
    let colour: Vec<u8> = (0..480 * 640 * 3u32)
        .map(|i| if noise { any() as u8 } else { (60 + i / 640 / 12 + any() % 12) as u8 }).collect();
    every_frame(|| {
        for (port, whole) in [(DEPTH, &depth), (COLOUR, &colour)] {
            if let Some(mut slot) = s.picture(port).unwrap() {
                slot.copy_from_slice(whole);
                slot.send(now());
            }
        }
    });
}

fn every_frame(mut f: impl FnMut()) {
    let mut next = Instant::now();
    loop {
        f();
        next = (next + Duration::from_micros(33_333)).max(Instant::now());
        std::thread::sleep(next.saturating_duration_since(Instant::now()));
    }
}

fn source(host: &str, long: Duration, how: &str, engine: &str, own: Keys) {
    let source = Arc::new(Source::afar(&format!("tcp://{host}:{}", PORTS[0]), "knob", engine, own).unwrap());
    let knob = source.port(Port::new("knob", Kind::Value(2)));
    source.port(Port::new("depth", Kind::Frame { element: Element::U16, shape: [480, 640, 1] }));
    source.port(Port::new("colour", Kind::Frame { element: Element::U8, shape: [480, 640, 3] }));
    while !source.answered() {
        std::thread::sleep(Duration::from_millis(1));
    }
    if how != "none" {
        let (address, ours, noise) = (format!("tcp://{host}:{}", PORTS[1]), source.clone(), how == "noise");
        if how == "whole" {
            std::thread::spawn(move || send_whole(address));
        } else {
            std::thread::spawn(move || send_ours(ours, noise));
        }
        std::thread::sleep(Duration::from_millis(300));
    }
    let start = Instant::now();
    for i in 1.. {
        let t = wall();
        source.set(knob, &[(t / HALF) as f32, (t % HALF) as f32]).unwrap();
        if start.elapsed() > long + Duration::from_secs(1) {
            return;
        }
        std::thread::sleep((start + Duration::from_millis(5) * i).saturating_duration_since(Instant::now()));
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let secs = |s: &str| Duration::from_secs_f64(s.parse().expect("seconds"));
    match args[..] {
        ["keys"] => (0..2).for_each(|_| {
            let k = Keys::new().unwrap();
            println!("{} {}", k.public, k.secret);
        }),
        ["engine", long, secret, other] => engine(secs(long), secret, other),
        ["source", host, long, how @ ("none" | "whole" | "room" | "noise"), key, public, secret] => {
            source(host, secs(long), how, key, Keys { public: public.into(), secret: secret.into() })
        }
        _ => panic!("what it takes is said at its top"),
    }
}
