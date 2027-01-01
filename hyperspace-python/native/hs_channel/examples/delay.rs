//! How long a knob takes to reach the engine's intake, beside pictures or alone: one end of the
//! measurement `tools/channel_delay.py` runs. Both ends are on one machine, whose clock says when
//! each change was made.
//!
//!     delay engine <seconds>                  prints one line of JSON
//!     delay source <address> <seconds> <none|whole|pieces>
//!
//! The knob is a source's (`Source`) and an engine's (`Intake`), as the app has them. The pictures
//! are this file's: two a frame at 30 Hz, 614 KB and 922 KB, on a connection of their own, sent
//! whole or in pieces of 32 KB with at most 64 KB not acknowledged.

use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use hs_channel::intake::Intake;
use hs_channel::link::Limits;
use hs_channel::now;
use hs_channel::port::{Kind, Port};
use hs_channel::signals::Heard;
use hs_channel::source::Source;

const PORTS: [u16; 5] = [7100, 7101, 7102, 7103, 7104];
const PICTURES: [usize; 2] = [640 * 480 * 2, 640 * 480 * 3];
const PIECE: usize = 32 * 1024;
const WINDOW: usize = 64 * 1024;
const TOKEN: &str = "delay";
const HALF: u64 = 1 << 20;             // a time is two whole numbers an f32 holds exactly

fn wall() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_micros() as u64 % (HALF * HALF)
}

fn pictures(kind: zmq::SocketType) -> zmq::Socket {
    let s = zmq::Context::new().socket(kind).unwrap();
    s.set_linger(0).unwrap();
    s
}

fn engine(long: Duration) {
    let limits = Limits {
        event_hwm: 1000, feed_hwm: 4, fed_hwm: 16, heartbeat_ms: 1000, heartbeat_timeout_ms: 5000,
        most_request: 1 << 20, most_fed: 1 << 16,
    };
    let at = PORTS.map(|p| format!("tcp://0.0.0.0:{p}"));
    let intake = Intake::open([&at[0], &at[1], &at[2], &at[3]].map(|s| s.as_str()), &limits).unwrap();
    intake.admit(vec![TOKEN.into()]);
    let address = at[4].clone();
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
    while began.is_none_or(|b| b.elapsed() < long) {
        for (_, got) in intake.take(9, 9).unwrap().heard {
            for g in got {
                let Heard::Value { value, standing: false } = g.heard else { continue };
                if value[0] < 0.0 {
                    continue;
                }
                let delay = wall().saturating_sub(value[0] as u64 * HALF + value[1] as u64);
                let start = *began.get_or_insert_with(|| { while bytes.try_recv().is_ok() {} Instant::now() });
                if start.elapsed().as_millis() > 500 {              // (both under way)
                    delays.push(delay);
                    clock_off.push((now() - g.at).abs_diff(delay));
                }
            }
        }
        std::thread::sleep(Duration::from_micros(20));
    }
    let mbit = bytes.try_iter().sum::<usize>() as f64 * 8.0 / 1e6 / long.as_secs_f64();
    let ms = |v: &mut Vec<u64>, p: f64| -> f64 {
        v.sort_unstable();
        v.get(((v.len() as f64 - 1.0) * p) as usize).map_or(f64::NAN, |&x| x as f64 / 1000.0)
    };
    println!("{{\"n\": {}, \"p50\": {}, \"p99\": {}, \"max\": {}, \"clock_p99\": {}, \"mbit\": {:.0}}}", delays.len(),
             ms(&mut delays, 0.5), ms(&mut delays, 0.99), ms(&mut delays, 1.0), ms(&mut clock_off, 0.99), mbit);
}

fn send_pictures(address: String, whole: bool) {
    let s = pictures(zmq::DEALER);
    s.set_sndhwm(if whole { 4 } else { 1000 }).unwrap();
    s.connect(&address).unwrap();
    let (mut next, mut on_the_way) = (Instant::now(), 0);
    loop {
        for size in PICTURES {
            let picture = vec![7u8; size];
            for piece in picture.chunks(if whole { size } else { PIECE }) {
                while !whole && on_the_way + piece.len() > WINDOW {
                    on_the_way -= u32::from_le_bytes(s.recv_bytes(0).unwrap()[..].try_into().unwrap()) as usize;
                }
                s.send(piece, 0).unwrap();
                on_the_way += piece.len();
            }
            while whole && s.recv_bytes(zmq::DONTWAIT).is_ok() {}
        }
        next = (next + Duration::from_micros(33_333)).max(Instant::now());
        std::thread::sleep(next.saturating_duration_since(Instant::now()));
    }
}

fn source(host: &str, long: Duration, how: &str) {
    let source = Source::connect(&format!("tcp://{host}:{}", PORTS[0]), "knob", TOKEN).unwrap();
    let knob = source.port(Port::new("knob", Kind::Value(2)));
    while !source.answered() {
        std::thread::sleep(Duration::from_millis(1));
    }
    if how != "none" {
        let (address, whole) = (format!("tcp://{host}:{}", PORTS[4]), how == "whole");
        std::thread::spawn(move || send_pictures(address, whole));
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
        ["engine", long] => engine(secs(long)),
        ["source", host, long, how @ ("none" | "whole" | "pieces")] => source(host, secs(long), how),
        _ => panic!("delay engine <seconds> | delay source <address> <seconds> <none|whole|pieces>"),
    }
}
