//! Sources of another machine: paired by a code, let in by a key, encrypted, in pieces.

use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::mpsc;
use std::time::{Duration, Instant};

use hs_channel::intake::{Intake, Source as Standing};
use hs_channel::link::{machine, Keys, Limits};
use hs_channel::now;
use hs_channel::pair::{self, Card};
use hs_channel::port::{Element, Kind, Port};
use hs_channel::signals::Heard;
use hs_channel::source::Source;

const LIMITS: Limits = Limits {
    event_hwm: 1000, feed_hwm: 4, fed_hwm: 16, heartbeat_ms: 1000, heartbeat_timeout_ms: 5000,
    most_request: 1 << 20, most_fed: 1 << 16,
};
const SECOND: Duration = Duration::from_secs(1);
const ANY: &str = "tcp://127.0.0.1:*";
const KNOB: u16 = 0;
const DEPTH: u16 = 1;
const MIC: u16 = 2;
const SIZE: usize = 640 * 480 * 2;

fn engine() -> (Intake, Keys) {
    let intake = Intake::open([ANY; 4], &LIMITS).unwrap();
    intake.admit(vec!["t".into()]);
    (intake, Keys::new().unwrap())
}

fn source(at: &str, engine: &Keys, own: &Keys) -> Source {
    let s = Source::afar(at, "kinect:0", &engine.public, own.clone()).unwrap();
    s.port(Port::new("knob", Kind::Value(1)));
    s.port(Port::new("depth", Kind::Frame { element: Element::U16, shape: [480, 640, 1] }));
    s.port(Port::new("mic", Kind::Audio { rate: 48_000, channels: 1 }));
    s
}

fn card(keys: &Keys, name: &str) -> Card {
    Card { key: keys.public.clone(), name: name.into() }
}

#[track_caller]
fn until<T>(mut one: impl FnMut() -> Option<T>) -> T {
    let end = Instant::now() + 15 * SECOND;
    loop {
        if let Some(got) = one() {
            return got;
        }
        assert!(Instant::now() < end, "it never came");
        std::thread::sleep(Duration::from_millis(1));
    }
}

#[track_caller]
fn comes(intake: &Intake, open: bool) -> (Vec<u8>, Standing) {
    until(|| intake.take(9, 9).unwrap().sources.into_iter().find(|(_, s)| s.open == open && s.ports.len() == 3))
}

/// A depth picture that is a room, and differs by `n`.
fn room(n: u32) -> Vec<u8> {
    (0..480 * 640u32).flat_map(|i| (3000 + i / 640 + (i * 7 + n) % 5 + n).to_le_bytes()[..2].to_vec()).collect()
}

/// One that does not pack.
fn noise(n: u64) -> Vec<u8> {
    let mut x = n + 1;
    (0..SIZE).map(|_| {
        x = x.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
        (x >> 50) as u8
    }).collect()
}

fn draw(s: &Source, whole: &[u8]) -> bool {
    let Some(mut slot) = s.picture(DEPTH).unwrap() else { return false };
    slot.copy_from_slice(whole);
    slot.send(now());
    true
}

#[test]
fn a_machine_paired_by_its_code_sends_what_its_hardware_says() {
    let (e, keys) = engine();
    let own = Keys::new().unwrap();
    let at = e.pair(Some((ANY, "482913", card(&keys, "stage")))).unwrap();
    assert!(e.pairing().open);
    assert!(pair::with(&at, "482914", card(&own, "studio")).unwrap_err().contains("not the code"));
    assert_eq!(pair::with(&at, "482 913", card(&own, "studio")).unwrap(), card(&keys, "stage"));
    let how = e.pairing();
    assert!(!how.open && how.wrong == 1);
    let guest = how.guest.unwrap();
    assert_eq!(guest, card(&own, "studio"));
    assert_eq!(e.pair(None).unwrap(), "");
    e.admit_machines(vec![guest]);
    let at = e.listen(Some((ANY, &keys.secret))).unwrap();

    let s = source(&at, &keys, &own);
    let (whose, standing) = comes(&e, true);
    assert_eq!((&standing.name[..], &standing.machine[..], machine(&whose)), ("kinect:0", "studio", own.public.as_bytes()));
    s.set(KNOB, &[0.25]).unwrap();
    until(|| e.take(9, 9).unwrap().heard.into_iter().flat_map(|(_, got)| got)
        .find(|g| matches!(&g.heard, Heard::Value { value, .. } if value[..] == [0.25])));

    e.set(&whose, DEPTH, &[1000.0]);
    until(|| (s.wanted(DEPTH) > 0.0).then_some(()));
    for n in 0..30 {
        let whole = if n % 3 == 2 { noise(n) } else { room(n as u32) };
        until(|| draw(&s, &whole).then_some(()));
        let got = e.shelf.picture(&whose, DEPTH, 5 * SECOND).expect("it came");
        assert!(got[..] == whole[..], "picture {n}");
    }
    e.set(&whose, MIC, &[1.0]);
    until(|| (s.wanted(MIC) > 0.0).then_some(()));
    s.sound(MIC, &[0.5; 480], now()).unwrap();
    assert_eq!(e.shelf.sound(&whose, MIC, 5 * SECOND).unwrap().len(), 4 * 480);
}

#[test]
fn one_that_is_not_paired_says_nothing_until_it_is_and_nothing_once_it_is_not() {
    let (e, keys) = engine();
    let (own, other) = (Keys::new().unwrap(), Keys::new().unwrap());
    e.admit_machines(vec![card(&other, "other")]);
    let at = e.listen(Some((ANY, &keys.secret))).unwrap();
    let s = source(&at, &keys, &own);
    // (one that takes another for the engine, and one that says who it is in the clear)
    let fooled = source(&at, &other, &other);
    let plain = Source::connect(&at, "kinect:9", "t").unwrap();
    std::thread::sleep(SECOND);
    assert!(e.take(9, 9).unwrap().sources.is_empty() && !s.answered() && !fooled.answered() && !plain.answered());

    e.admit_machines(vec![card(&own, "studio")]);
    let (whose, standing) = comes(&e, true);
    assert_eq!(standing.machine, "studio");
    until(|| s.answered().then_some(()));

    e.admit_machines(vec![]);
    let (gone, standing) = comes(&e, false);
    assert!(gone == whose && standing.machine == "studio", "it is still that machine's");
    until(|| (!s.answered()).then_some(()));
    assert_eq!(e.listen(None).unwrap(), "");
    assert!(e.listen(Some((&at, &keys.secret))).is_ok(), "its address is free again");
}

#[test]
fn another_machine_commands_nothing_and_nobody_here_passes_for_one() {
    let (e, keys) = engine();
    let own = Keys::new().unwrap();
    e.admit_machines(vec![card(&own, "studio")]);
    let at = e.listen(Some((ANY, &keys.secret))).unwrap();
    let ctx = zmq::Context::new();
    let far = ctx.socket(zmq::DEALER).unwrap();
    far.set_linger(0).unwrap();
    far.set_curve_serverkey(&zmq::z85_decode(&keys.public).unwrap()).unwrap();
    far.set_curve_publickey(&zmq::z85_decode(&own.public).unwrap()).unwrap();
    far.set_curve_secretkey(&zmq::z85_decode(&own.secret).unwrap()).unwrap();
    far.connect(&at).unwrap();
    far.send("{\"op\": \"hello\"}", 0).unwrap();
    let near = ctx.socket(zmq::DEALER).unwrap();
    near.set_linger(0).unwrap();
    near.set_identity(format!("@{}hs", own.public).as_bytes()).unwrap();
    near.connect(&e.at[0]).unwrap();
    near.send("{\"op\": \"hello\"}", 0).unwrap();
    let honest = ctx.socket(zmq::DEALER).unwrap();
    honest.set_linger(0).unwrap();
    honest.connect(&e.at[0]).unwrap();
    std::thread::sleep(SECOND / 2);
    honest.send("{}", 0).unwrap();
    let got = until(|| Some(e.take(9, 9).unwrap().requests).filter(|r| !r.is_empty()));
    assert!(got.len() == 1 && got[0].1 == b"{}");
}

/// A way to `to` that takes `away` each way longer: where it starts.
fn longer(to: &str, away: Duration) -> String {
    let to = to.strip_prefix("tcp://").unwrap().to_string();
    let door = TcpListener::bind("127.0.0.1:0").unwrap();
    let at = format!("tcp://{}", door.local_addr().unwrap());
    let carry = move |mut from: TcpStream, mut to: TcpStream| {
        let (give, take) = mpsc::channel::<(Instant, Vec<u8>)>();
        std::thread::spawn(move || {
            for (due, bytes) in take {
                std::thread::sleep(due.saturating_duration_since(Instant::now()));
                if to.write_all(&bytes).is_err() {
                    return;
                }
            }
        });
        std::thread::spawn(move || {
            let mut bytes = vec![0; 1 << 16];
            while let Ok(n @ 1..) = from.read(&mut bytes) {
                if give.send((Instant::now() + away, bytes[..n].to_vec())).is_err() {
                    return;
                }
            }
        });
    };
    std::thread::spawn(move || {
        while let Ok((near, _)) = door.accept() {
            let far = TcpStream::connect(&to).unwrap();
            for s in [&near, &far] {
                s.set_nodelay(true).unwrap();
            }
            carry(near.try_clone().unwrap(), far.try_clone().unwrap());
            carry(far, near);
        }
    });
    at
}

#[test]
fn a_long_way_still_carries_every_picture() {
    let (e, keys) = engine();
    let own = Keys::new().unwrap();
    e.admit_machines(vec![card(&own, "studio")]);
    let at = e.listen(Some((ANY, &keys.secret))).unwrap();
    // 10 ms there and back: two pieces a round trip would be 6 MB/s, ten of these pictures a second
    let s = source(&longer(&at, SECOND / 200), &keys, &own);
    let (whose, _) = comes(&e, true);
    e.set(&whose, DEPTH, &[30.0]);
    until(|| (s.wanted(DEPTH) > 0.0).then_some(()));
    let whole = noise(3);
    let (from, mut had) = (Instant::now(), 0);
    std::thread::scope(|all| {
        let (say, stop) = mpsc::channel::<()>();
        let (s, whole) = (&s, &whole);
        all.spawn(move || {
            while stop.try_recv().is_err() {
                draw(s, whole);
                std::thread::sleep(Duration::from_millis(1));
            }
        });
        while from.elapsed() < 4 * SECOND {
            let got = e.shelf.picture(&whose, DEPTH, SECOND / 10);
            had += (got.is_some() && from.elapsed() > 2 * SECOND) as u32;
        }
        say.send(()).unwrap();
    });
    assert!(had >= 45, "{had} in the last 2 s");
}
