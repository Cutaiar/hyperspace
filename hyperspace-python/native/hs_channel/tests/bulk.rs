//! Pictures and sound from a source to an engine's intake, in shared memory and in pieces.

use std::time::{Duration, Instant};

use hs_channel::intake::Intake;
use hs_channel::link::Limits;
use hs_channel::now;
use hs_channel::port::{Element, Kind, Port};
use hs_channel::signals::GONE;
use hs_channel::source::Source;

const LIMITS: Limits = Limits {
    event_hwm: 1000, feed_hwm: 4, fed_hwm: 16, heartbeat_ms: 1000, heartbeat_timeout_ms: 5000,
    most_request: 1 << 20, most_fed: 1 << 16,
};
const SECOND: Duration = Duration::from_secs(1);
const DEPTH: u16 = 0;
const SMALL: u16 = 1;
const MIC: u16 = 2;
const SIZE: usize = 640 * 480 * 2;

fn open(at: &str, apart: bool) -> Intake {
    let any = "tcp://127.0.0.1:*";
    let intake = Intake::open([at, any, any, any], &LIMITS).unwrap();
    intake.admit(vec!["t".into()]);
    if apart {
        intake.apart();
    }
    intake
}

fn source(at: &str) -> Source {
    let s = Source::connect(at, "kinect:0", "t").unwrap();
    s.port(Port::new("depth", Kind::Frame { element: Element::U16, shape: [480, 640, 1] }));
    s.port(Port::new("small", Kind::Frame { element: Element::U8, shape: [10, 1, 1] }));
    s.port(Port::new("mic", Kind::Audio { rate: 48_000, channels: 2 }));
    s
}

#[track_caller]
fn until(mut done: impl FnMut() -> bool) {
    let end = Instant::now() + 15 * SECOND;
    while !done() {
        assert!(Instant::now() < end, "it never came");
        std::thread::sleep(Duration::from_millis(1));
    }
}

#[track_caller]
fn whose(intake: &Intake) -> Vec<u8> {
    let mut who = vec![];
    until(|| {
        for (w, s) in intake.take(9, 9).unwrap().sources {
            if s.open && s.ports.len() == 3 {
                who = w;
            }
        }
        !who.is_empty()
    });
    who
}

fn draw(s: &Source, port: u16, with: u8) -> bool {
    match s.picture(port).unwrap() {
        Some(mut slot) => {
            slot.fill(with);
            slot.send(now());
            true
        }
        None => false,
    }
}

fn pictures_arrive_whole_and_only_while_they_are_wanted(apart: bool) {
    let e = open("tcp://127.0.0.1:*", apart);
    let s = source(&e.at[0]);
    let w = whose(&e);
    assert!(!draw(&s, DEPTH, 1) && s.wanted(DEPTH) == 0.0);
    e.set(&w, DEPTH, &[1000.0]);
    until(|| s.wanted(DEPTH) > 0.0);
    for n in 1..=50u8 {
        until(|| draw(&s, DEPTH, n));
        let before = now();
        let got = e.shelf.picture(&w, DEPTH, 5 * SECOND).expect("it came");
        assert!(got.len() == SIZE && got.iter().all(|&b| b == n), "picture {n}");
        assert!(got.at <= now() && got.at + 1_000_000 > before);
    }
    assert!(e.shelf.picture(&w, DEPTH, Duration::ZERO).is_none(), "each is had once");
    e.set(&w, DEPTH, &[0.0]);
    until(|| s.wanted(DEPTH) == 0.0);
    assert!(!draw(&s, DEPTH, 9) && e.shelf.picture(&w, DEPTH, SECOND / 20).is_none());
}

#[test]
fn pictures_in_shared_memory() {
    pictures_arrive_whole_and_only_while_they_are_wanted(false);
}

#[test]
fn pictures_in_pieces() {
    pictures_arrive_whole_and_only_while_they_are_wanted(true);
}

/// Two ports drawn as fast as they go, read slowly.
fn the_newest_is_what_is_read(apart: bool) {
    let e = open("tcp://127.0.0.1:*", apart);
    let s = source(&e.at[0]);
    let w = whose(&e);
    e.set(&w, DEPTH, &[1e6]);
    e.set(&w, SMALL, &[1e6]);
    until(|| s.wanted(SMALL) > 0.0 && s.wanted(DEPTH) > 0.0);
    std::thread::scope(|all| {
        let (say, stop) = std::sync::mpsc::channel::<()>();
        let s = &s;
        all.spawn(move || {
            let mut n = 0u8;
            while stop.try_recv().is_err() {
                n = n.wrapping_add(1);
                draw(s, DEPTH, n);
                draw(s, SMALL, n);
                std::thread::sleep(Duration::from_micros(500));
            }
        });
        let mut last = 0;
        for _ in 0..40 {
            for port in [DEPTH, SMALL] {
                let got = e.shelf.picture(&w, port, 5 * SECOND).expect("one comes");
                assert!(got.iter().all(|&b| b == got[0]), "written while it was read");
                if port == DEPTH {
                    assert!(got.at > last, "an older one after a newer");
                    last = got.at;
                }
                std::thread::sleep(Duration::from_millis(3));
            }
        }
        assert!(now() - last < 500_000, "what is read is old");
        say.send(()).unwrap();
    });
}

#[test]
fn the_newest_in_shared_memory() {
    the_newest_is_what_is_read(false);
}

#[test]
fn the_newest_in_pieces() {
    the_newest_is_what_is_read(true);
}

#[test]
fn a_reader_that_keeps_every_picture_stops_the_source_and_not_the_engine() {
    let e = open("tcp://127.0.0.1:*", false);
    let s = source(&e.at[0]);
    let w = whose(&e);
    e.set(&w, SMALL, &[1e6]);
    until(|| s.wanted(SMALL) > 0.0);
    let mut kept = vec![];
    until(|| {
        draw(&s, SMALL, kept.len() as u8 + 1);
        kept.extend(e.shelf.picture(&w, SMALL, SECOND / 20));
        kept.len() == 8
    });
    assert!(!draw(&s, SMALL, 99) && s.given_up() > 0);
    drop((s, e));
    for (i, k) in kept.iter().enumerate() {
        assert!(k.iter().all(|&b| b == i as u8 + 1), "what is held stays as it was when both ends have gone");
    }
}

#[test]
fn an_engine_that_starts_again_is_given_nothing_until_it_asks_and_then_all() {
    let e = open("tcp://127.0.0.1:*", false);
    let (at, s) = (e.at[0].clone(), source(&e.at[0]));
    let w = whose(&e);
    e.set(&w, SMALL, &[1e6]);
    until(|| draw(&s, SMALL, 1));
    drop(e);
    until(|| s.wanted(SMALL) == 0.0);
    let e = open(&at, false);
    let w = whose(&e);
    std::thread::sleep(Duration::from_micros(GONE / 4));
    assert!(s.wanted(SMALL) == 0.0, "the one before wanted it");
    e.set(&w, SMALL, &[1e6]);
    until(|| {
        draw(&s, SMALL, 2);
        e.shelf.picture(&w, SMALL, SECOND / 20).is_some_and(|p| p[0] == 2)
    });
}

#[test]
fn a_rate_is_kept_to() {
    let e = open("tcp://127.0.0.1:*", false);
    let s = source(&e.at[0]);
    let w = whose(&e);
    e.set(&w, SMALL, &[20.0]);
    until(|| s.wanted(SMALL) > 0.0);
    let (from, mut n) = (Instant::now(), 0);
    while from.elapsed() < SECOND {
        n += draw(&s, SMALL, 1) as u32;
        std::thread::sleep(Duration::from_millis(1));
    }
    assert!((15..=24).contains(&n), "{n} in a second");
}

#[test]
fn sound_arrives_in_order_and_says_what_it_lost() {
    let e = open("tcp://127.0.0.1:*", false);
    let s = source(&e.at[0]);
    let w = whose(&e);
    let block = |n: u32| -> Vec<f32> { (0..256).map(|i| (n * 256 + i) as f32).collect() };
    s.sound(MIC, &block(0), now()).unwrap();                // nobody wants it yet
    e.set(&w, MIC, &[1.0]);
    until(|| s.wanted(MIC) > 0.0);
    let mut all = vec![];
    for n in 1..200 {
        s.sound(MIC, &block(n), now()).unwrap();
        std::thread::sleep(Duration::from_micros(200));
    }
    until(|| {
        if let Some(got) = e.shelf.sound(&w, MIC, SECOND) {
            assert_eq!(got.missed, 0);
            all.extend(got.as_chunks::<4>().0.iter().map(|b| f32::from_le_bytes(*b)));
        }
        all.len() >= 199 * 256
    });
    assert!(all.iter().enumerate().all(|(i, &x)| x == (256 + i) as f32));
    // nobody reads for longer than is kept: the oldest goes, and is counted
    for n in 0..1000 {
        s.sound(MIC, &block(n), now()).unwrap();
        std::thread::sleep(Duration::from_micros(100));
    }
    std::thread::sleep(SECOND / 5);
    let got = e.shelf.sound(&w, MIC, SECOND).unwrap();
    let samples = got.len() as u64 / 8;
    assert!(samples <= 96_000 && samples > 95_000 && got.missed + samples == 128_000, "{samples} {}", got.missed);
    assert!(s.sound(DEPTH, &[0.0; 2], now()).is_err() && s.sound(MIC, &[0.0; 3], now()).is_err());
}
